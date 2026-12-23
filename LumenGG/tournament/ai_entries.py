"""온라인 대회 시험용 AI 참가자.

운영자가 등록된 AI 덱(``battlelog.SimulatorAIDeck``)으로 참가자를 넣는다. 참가자는 사람처럼 계정이 있어야 하므로
AI 참가자마다 로그인할 수 없는 전용 계정을 만든다(비활성, 비밀번호 없음). 참가자를 빼면 그 계정도 지운다.

- 제출 덱은 AI 덱의 덱 하나다. 요구 덱 리스트 수가 2개 이상이어도 AI는 한 덱으로 참가한다.
- 대전에서 AI 좌석은 그 AI 덱의 성향 설정으로 둔다(``battlelog.tournament_online``).
  AI끼리 붙은 매치는 서버가 끝까지 진행한다(``battlelog.tournament_ai``).
"""

import secrets

from django.contrib.auth.models import User
from django.db import transaction

from .models import Tournament, TournamentDeckSubmission, TournamentParticipant

MAX_AI_PER_REQUEST = 32
AI_USERNAME_PREFIX = 'lumen-ai-'


class AIEntryError(ValueError):
    """화면에 그대로 보이는 메시지."""


def _bot_user(tournament):
    while True:
        username = f'{AI_USERNAME_PREFIX}t{tournament.id}-{secrets.token_hex(4)}'
        if not User.objects.filter(username=username).exists():
            break
    user = User(username=username, is_active=False)
    user.set_unusable_password()
    user.save()
    return user


def _unique_name(base, taken):
    base = base[:36]
    if base not in taken:
        return base
    number = 2
    while f'{base} {number}' in taken:
        number += 1
    return f'{base} {number}'


def add_ai_participants(tournament, ai_deck, count=1, display_name=''):
    """AI 참가자를 ``count``명 넣고 목록을 돌려준다."""
    from deck.validation import snapshot_deck

    if not tournament.is_online:
        raise AIEntryError('AI 참가자는 온라인(시뮬레이터) 대회에만 넣을 수 있습니다.')
    if tournament.status != Tournament.STATUS_REGISTRATION:
        raise AIEntryError('참가 접수 중인 대회에만 AI 참가자를 넣을 수 있습니다.')
    if not ai_deck.is_active or ai_deck.deck.deleted:
        raise AIEntryError('쓸 수 없는 AI 덱입니다.')
    try:
        count = int(count)
    except (TypeError, ValueError):
        raise AIEntryError('AI 참가자 수를 확인해주세요.') from None
    if not 1 <= count <= MAX_AI_PER_REQUEST:
        raise AIEntryError(f'AI 참가자는 한 번에 1~{MAX_AI_PER_REQUEST}명까지 넣을 수 있습니다.')
    active = tournament.participants.filter(dropped=False)
    if tournament.max_players and active.count() + count > tournament.max_players:
        raise AIEntryError('최대 참가 인원을 넘습니다.')
    base = (display_name or '').strip() or f'{ai_deck.name} (AI)'
    created = []
    with transaction.atomic():
        taken = {participant.name for participant in tournament.participants.select_related('user__data')}
        for _ in range(count):
            name = _unique_name(base, taken)
            taken.add(name)
            participant = TournamentParticipant.objects.create(
                tournament=tournament,
                user=_bot_user(tournament),
                display_name=name,
                deck=ai_deck.deck,
                ai_deck=ai_deck,
            )
            TournamentDeckSubmission.objects.create(
                participant=participant,
                deck=ai_deck.deck,
                slot=1,
                snapshot=snapshot_deck(ai_deck.deck, tournament.regulation_version),
            )
            created.append(participant)
    return created


def remove_ai_participant(tournament, participant):
    if not participant.is_ai or participant.tournament_id != tournament.id:
        raise AIEntryError('AI 참가자가 아닙니다.')
    if tournament.status != Tournament.STATUS_REGISTRATION:
        raise AIEntryError('대회가 시작된 뒤에는 AI 참가자를 뺄 수 없습니다.')
    user = participant.user
    with transaction.atomic():
        participant.delete()
        if user.username.startswith(AI_USERNAME_PREFIX) and not user.is_active:
            user.delete()
