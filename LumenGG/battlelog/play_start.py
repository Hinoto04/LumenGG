"""Shared entry for creating simulator sessions.

Used by the legacy start page (form), the game client lobby (JSON) and the
mobile API (JWT), so deck permission and trait checks stay identical.
"""

import random
from urllib.parse import urlencode

from django.urls import reverse

from deck.models import Deck

from .models import LumenSimulatorSession, SimulatorAIDeck
from .simulator_services import can_view_deck_for_simulator, create_simulator_session

DECK_NOT_FOUND = '덱 ID를 확인해주세요.'
AI_DECK_NOT_FOUND = 'AI 덱을 찾을 수 없습니다.'
# 로비의 "랜덤 캐릭터": AI 덱 id 대신 이 값을 보내면 서버가 상대를 뽑는다.
RANDOM_AI_DECK = 'random'


def active_ai_decks():
    return (
        SimulatorAIDeck.objects.filter(is_active=True, deck__deleted=False)
        .select_related('deck', 'deck__character', 'deck__author')
    )


def _load_ai_deck(ai_deck_id):
    try:
        return active_ai_decks().get(id=int(ai_deck_id))
    except (SimulatorAIDeck.DoesNotExist, ValueError, TypeError):
        raise ValueError(AI_DECK_NOT_FOUND) from None


def random_ai_deck(player1_deck, regulation_version=None):
    """등록된 AI 덱 가운데 무작위 하나. 캐릭터를 먼저 뽑아 덱이 많은 캐릭터가 더 자주 나오지 않게 한다.

    설정 오류가 있는 AI(로비 목록에도 없다)와 ``player1_deck``과 규정이 맞지 않아 대전을 만들 수 없는 AI는
    건너뛴다. 맞는 AI가 하나도 없으면 아무거나 돌려주고, 이유는 대전을 만드는 쪽이 알린다.
    """
    from .game.ai_profile import ProfileError

    by_character = {}
    for ai_deck in active_ai_decks():
        try:
            ai_deck.profile()
        except ProfileError:
            continue
        by_character.setdefault(ai_deck.deck.character_id, []).append(ai_deck)
    if not by_character:
        raise ValueError(AI_DECK_NOT_FOUND)
    groups = list(by_character.values())
    random.shuffle(groups)
    player1_valid = {}
    first = None
    for group in groups:
        random.shuffle(group)
        for ai_deck in group:
            first = first or ai_deck
            if _regulations_fit(player1_deck, ai_deck.deck, regulation_version, player1_valid):
                return ai_deck
    return first


def _regulations_fit(player1_deck, ai_deck, chosen, player1_valid):
    """``create_simulator_session``과 같은 방법으로 규정을 정했을 때 두 덱이 모두 통과하는지."""
    from deck.validation import snapshot_deck, validate

    mine, theirs = player1_deck.regulation_version, ai_deck.regulation_version
    if chosen is None and mine and theirs and mine.pk != theirs.pk:
        return False
    version = chosen or mine or theirs
    if version is None:
        return True
    if version.pk not in player1_valid:
        player1_valid[version.pk] = validate(snapshot_deck(player1_deck, version))['is_valid']
    return player1_valid[version.pk] and validate(snapshot_deck(ai_deck, version))['is_valid']


def _load_deck(deck_id):
    try:
        return Deck.objects.select_related('character', 'author').get(id=int(deck_id), deleted=False)
    except (Deck.DoesNotExist, ValueError, TypeError):
        raise ValueError(DECK_NOT_FOUND) from None


def start_session(
    user,
    *,
    player1_deck_id,
    player2_deck_id,
    mode='manual',
    opponent='human',
    player1_name='',
    player2_name='',
    ready_timeout_seconds='30',
    effect_timeout_seconds='60',
    regulation_version_id=None,
    player2_user=None,
    ai_deck_id=None,
    match_format=None,
    ai_difficulty=None,
):
    """Create a session or raise ValueError with a user-facing (Korean) message.

    ``ai_difficulty``: AI 대전의 난이도(auto/easy/normal/hard, 없으면 auto). auto는 로그인한 플레이어의 최근
    AI 상대 전적으로 실력을 어림해 같은 세기의 AI를 고르고(``game.ai_difficulty``), 이어 두는 게임마다 다시 고른다.

    ``player2_user`` is the second human's own account (rooms and quick match:
    each player picks only their own deck, so each deck is checked against the
    player who chose it). Without it both decks are checked against ``user``.

    ``ai_deck_id`` picks a registered AI opponent (``SimulatorAIDeck``): its
    deck becomes player 2's deck without a view check, since operators chose
    it. Without it an AI game still accepts any visible deck (older app
    versions and the legacy start page) and uses the deck's registered
    profile when there is one. ``RANDOM_AI_DECK`` lets the server draw one of
    the registered opponents (``random_ai_deck``).

    ``match_format`` (``play_match.MATCH_FORMATS``) limits how many games the
    same players continue with ``next_game``; quick match sets it.

    Errors that concern one deck are joined with spaces, matching the order the
    legacy start page reported them.
    """
    from deck.regulations import accessible_versions
    from deck.traits import trait_choices

    ai_deck = None
    random_ai = opponent == 'ai' and ai_deck_id == RANDOM_AI_DECK
    if random_ai:
        player2_deck = None  # 내 덱을 확인한 뒤에 뽑는다.
    elif opponent == 'ai' and ai_deck_id not in (None, ''):
        ai_deck = _load_ai_deck(ai_deck_id)
        player2_deck = ai_deck.deck
    else:
        player2_deck = _load_deck(player2_deck_id)
    player1_deck = _load_deck(player1_deck_id)
    errors = []
    if not can_view_deck_for_simulator(user, player1_deck):
        errors.append('플레이어1 덱을 볼 권한이 없습니다.')
    if player2_deck and not ai_deck and not can_view_deck_for_simulator(player2_user if player2_user is not None else user, player2_deck):
        errors.append('플레이어2 덱을 볼 권한이 없습니다.')
    if errors:
        raise PermissionError(errors)

    regulation_version = None
    if regulation_version_id:
        regulation_version = accessible_versions(user).filter(pk=regulation_version_id).first()
        if not regulation_version:
            raise ValueError('선택할 수 없는 규정입니다.')
    if random_ai:
        ai_deck = random_ai_deck(player1_deck, regulation_version)
        player2_deck = ai_deck.deck
    for deck in (player1_deck, player2_deck):
        if not deck.trait_card_id and trait_choices(deck.character_id).count() > 1:
            raise ValueError('덱 작성 화면에서 사용할 특성을 선택해주세요.')
    player2_controller = (
        LumenSimulatorSession.CONTROLLER_AI if opponent == 'ai' else LumenSimulatorSession.CONTROLLER_HUMAN
    )
    if opponent == 'ai' and not ai_deck:
        ai_deck = active_ai_decks().filter(deck=player2_deck).first()
    difficulty = None
    if opponent == 'ai':
        from .game.ai_difficulty import AUTO, resolve_difficulty

        requested = ai_difficulty or AUTO
        difficulty = resolve_difficulty(requested, player_ai_games(_user_id(user)) if requested == AUTO else None)
    return create_simulator_session(
        player1_name,
        player2_name,
        player1_deck,
        player2_deck,
        mode=mode,
        regulation_version=regulation_version,
        player2_controller=player2_controller,
        ready_timeout_seconds=ready_timeout_seconds,
        effect_timeout_seconds=effect_timeout_seconds,
        ai_deck=ai_deck,
        ai_difficulty=difficulty,
        match_format=match_format,
        seat_users={
            'p1': _user_id(user),
            # 한 계정이 양쪽 덱을 고른 대전(예전 시작 화면)은 두 자리 모두 그 계정이다.
            'p2': None if opponent == 'ai' else _user_id(player2_user if player2_user is not None else user),
        },
    )


def _user_id(user):
    return user.id if user is not None and getattr(user, 'is_authenticated', False) else None


def player_ai_games(user_id):
    """플레이어가 최근 AI를 상대한 판들: 오래된 것부터 (그때 AI의 세기, 플레이어가 이겼는지). 로그인하지 않았으면 ``None``."""
    from django.db.models import Q

    from .game.ai_difficulty import AUTO_WINDOW, past_rating
    from .models import SimulatorGameRecord

    if not user_id:
        return None
    rows = (
        SimulatorGameRecord.objects.filter(status='finished', winner__in=('p1', 'p2'))
        .filter(
            Q(player1_user_id=user_id, player1_controller='human', player2_controller='ai')
            | Q(player2_user_id=user_id, player2_controller='human', player1_controller='ai')
        )
        .order_by('-started_at')
        .values_list('player1_user_id', 'player1_controller', 'winner', 'ai_level', 'ai_rating', 'started_at')[:AUTO_WINDOW]
    )
    games = []
    for p1_user, p1_controller, winner, level, rating, started_at in rows:
        side = 'p1' if p1_user == user_id and p1_controller == 'human' else 'p2'
        games.append((past_rating(level, started_at) if rating is None else rating, winner == side))
    return games[::-1]


def next_ai_difficulty(session, document):
    """이어 두는 다음 게임의 AI 난이도. ``document``의 ``state``는 방금 끝난 게임이어야 한다."""
    from .game.ai_difficulty import next_difficulty
    from .play_match import game_winner

    side = 'p2' if session.player1_controller == LumenSimulatorSession.CONTROLLER_AI else 'p1'
    winner = game_winner(document.get('state'))
    difficulty = document.get('ai_difficulty')
    if winner is None or not isinstance(difficulty, dict) or difficulty.get('requested') != 'auto':
        return difficulty
    return next_difficulty(difficulty, player_ai_games((document.get('seat_users') or {}).get(side)), winner == side)


# Passive panels the game client renders itself (play/src/components/
# CharacterPassive.tsx and the configurable controls in Manual.tsx). Matched
# against the panel HTML the server sends, like the client does.
GAME_CLIENT_PASSIVE_MARKERS = (
    'data-config-passive-panel', 'data-nia-panel', 'data-cmyk-panel',
    'data-yohan-panel', 'data-tao-panel',
)


def uses_custom_passive_ui(session):
    """Whether a seat's character needs a passive panel only the legacy simulator has.

    Configurable passives (``options.controls``) and the ported character
    panels (Nia, CMYK, Yohan, Tao) work in the game client. A new
    character-specific template keeps opening the legacy page until it is
    ported too.
    """
    from types import SimpleNamespace

    from card.models import Character
    from deck.traits import setup_character

    from .services import _passive_ui

    state = (session.document or {}).get('state') or {}
    for player in (state.get('players') or {}).values():
        selected = player.get('character') or {}
        character = Character.objects.filter(pk=selected.get('id')).first()
        if not character:
            continue
        if selected.get('trait_card_id'):
            character = setup_character(character, SimpleNamespace(
                id=selected['trait_card_id'], trait_config=selected.get('trait_config', {}),
            ))
        ui = _passive_ui(character, context='simulator') or {}
        if (ui.get('options') or {}).get('controls'):
            continue
        html = str(ui.get('html') or '')
        if not html and not ui.get('js'):
            continue
        if not any(marker in html for marker in GAME_CLIENT_PASSIVE_MARKERS):
            return True
    return False


def opens_in_game_client(session, *, legacy=False):
    """Automatic sessions always; manual ones unless the legacy page is needed or asked for."""
    if session.mode == LumenSimulatorSession.MODE_AUTOMATIC:
        return True
    return not legacy and not uses_custom_passive_ui(session)


def play_url(view_token, seat='', seat_token=''):
    """Address of the game client (play/) for an automatic session."""
    query = {'game': view_token}
    # judge/judge-hidden: 온라인 대회 운영자 관전(tournament_online.judge_watch_url)
    if seat in ('p1', 'p2', 'judge', 'judge-hidden') and seat_token:
        query.update(seat=seat, token=seat_token)
    return f'{reverse("battlelog:play")}?{urlencode(query)}'


def session_links(session):
    """Seat and spectator links of a new automatic session, for the creator only."""
    links = {
        'view_token': session.view_token,
        'seats': {'p1': session.player1_token},
        'urls': {
            'p1': play_url(session.view_token, 'p1', session.player1_token),
            'viewer': play_url(session.view_token),
        },
    }
    if session.player2_controller == LumenSimulatorSession.CONTROLLER_HUMAN:
        links['seats']['p2'] = session.player2_token
        links['urls']['p2'] = play_url(session.view_token, 'p2', session.player2_token)
    return links
