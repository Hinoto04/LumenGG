"""덱 준비(손패·사이드 조정) 제한 시간.

방·퀵 매치로 만난 사람끼리의 자동 판정 대전에만 건다. 그런 세션은 문서에 ``preparation_seconds``가 있고,
게임마다 준비가 시작될 때 ``preparation.deadline``을 새로 정한다. AI 대전·훈련장·대회에는 없다.

준비 완료·철회로는 마감이 바뀌지 않는다. 다음 게임에서 덱을 바꾸면 상대가 배치를 다시 볼 수 있게
마감까지 ``DECK_CHANGE_SECONDS``를 보장하되, 게임마다 한 사람당 한 번뿐이다(끝없이 늘릴 수 없다).

마감이 지나면 읽기 경계(``settle_automatic_session``)에서 준비를 마치지 않은 사람의 마지막 저장 구성으로
시작한다. 시작 배치가 규칙에 맞지 않으면 손패·리스트 장수를 채우고, 구성 자체가 맞지 않으면 등록 덱으로 되돌린다.
"""

import copy
import logging
from datetime import timedelta
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import LumenSimulatorSession

logger = logging.getLogger(__name__)

PREPARATION_SECONDS = 90
# 매칭 뒤 대전 화면이 열리는 시간. 화면에는 PREPARATION_SECONDS까지만 보인다.
PREPARATION_LOAD_SECONDS = 5
# 표시가 0초가 된 뒤 화면이 편집 중이던 구성을 보내는 시간
PREPARATION_GRACE_SECONDS = 3
DECK_CHANGE_SECONDS = 30


def enable_preparation_timer(session):
    """방·퀵 매치로 막 만든 세션에 준비 제한 시간을 켠다. 레디 제한이 없는 방은 준비도 제한하지 않는다."""
    document = session.document or {}
    preparation = document.get('preparation') or {}
    settings = document.get('pending_settings') or {}
    if (
        session.mode != LumenSimulatorSession.MODE_AUTOMATIC
        or preparation.get('status') != 'editing'
        or not settings.get('ready_timeout_seconds')
    ):
        return session
    document['preparation_seconds'] = PREPARATION_SECONDS
    arm_preparation(document, preparation)
    session.document = document
    session.save(update_fields=['document', 'updated_at'])
    return session


def arm_preparation(document, preparation, *, now=None):
    """이 게임의 준비 마감을 정한다. 제한 시간이 없는 대전이면 그대로 둔다."""
    seconds = document.get('preparation_seconds')
    if not seconds or preparation.get('status') != 'editing':
        return
    now = now or timezone.now()
    preparation['duration_seconds'] = seconds
    preparation['deadline'] = (now + timedelta(seconds=seconds + PREPARATION_LOAD_SECONDS)).isoformat()


def extend_for_deck_change(preparation, side, *, now=None):
    deadline = parse_datetime(str(preparation.get('deadline') or ''))
    extended = preparation.get('extended') or []
    if deadline is None or side in extended:
        return
    now = now or timezone.now()
    preparation['extended'] = [*extended, side]
    preparation['deadline'] = max(deadline, now + timedelta(seconds=DECK_CHANGE_SECONDS)).isoformat()


def preparation_clock(preparation, *, now=None):
    """화면용 준비 제한 시간. 없으면 None."""
    if (preparation or {}).get('status') != 'editing':
        return None
    deadline = parse_datetime(str(preparation.get('deadline') or ''))
    if deadline is None:
        return None
    remaining = (deadline - (now or timezone.now())).total_seconds()
    return {
        'duration_seconds': preparation.get('duration_seconds') or PREPARATION_SECONDS,
        'remaining_ms': max(0, int(remaining * 1000)),
        'grace_seconds': PREPARATION_GRACE_SECONDS,
    }


def _expired(document, now):
    preparation = (document or {}).get('preparation') or {}
    if preparation.get('status') != 'editing':
        return False
    deadline = parse_datetime(str(preparation.get('deadline') or ''))
    return deadline is not None and now >= deadline + timedelta(seconds=PREPARATION_GRACE_SECONDS)


def _left_after_game(session, document):
    """이어 할 의무가 없는 대전(무한·방)에서, 지난 게임 뒤 떠난 사람이 있는가.

    떠난 사람을 상대로 새 게임을 시작하면 그 사람에게 패배만 쌓인다. 매치(3판 2선승) 도중이면
    준비 화면에서 버티지 못하도록 그대로 시작한다.
    """
    from .play_match import MATCH_ENDLESS
    from .presence import simulator_presence_counts

    preparation = document['preparation']
    if (preparation.get('game_number') or 1) < 2:
        return False
    if (document.get('match') or {}).get('format') not in (None, MATCH_ENDLESS):
        return False
    counts = simulator_presence_counts(session.view_token)
    return any(
        not player['ready'] and not counts.get(side)
        for side, player in preparation['players'].items()
    )


def _is_special(card):
    return '특수' in str(card.get('type') or '')


def _setup_sizes(registered, active, ruleset):
    """시작 손패·리스트 장수(캐릭터·카드의 덱 규칙 포함)."""
    from deck.game_validation import _card_definition, _character_deck_rules, merge_deck_rules

    catalog = registered['catalog']
    trait = catalog.get(str(active.get('trait_card_id')))
    deck = SimpleNamespace(
        character_id=registered['character_id'], character=SimpleNamespace(**registered['character']),
        schema_version=2, trait_card=SimpleNamespace(**trait) if trait else None,
    )
    rules = merge_deck_rules(
        _character_deck_rules(deck, ruleset),
        *(
            (_card_definition(SimpleNamespace(**catalog[str(row['card_id'])]), ruleset) or {}).get(
                'deck_rules_when_included',
            ) or {}
            for row in active.get('cards') or []
        ),
    )
    return int(rules.get('opening_hand_size', 5)), int(rules.get('opening_list_size', 9))


def fill_setup(registered, active, ruleset=None):
    """고른 배치를 되도록 지키면서 손패·리스트 장수를 규칙에 맞춘 구성."""
    result = copy.deepcopy(active)
    catalog = registered['catalog']
    hand_size, list_size = _setup_sizes(registered, result, ruleset)
    rows = []
    for row in result.get('cards') or []:
        card = catalog[str(row['card_id'])]
        if card.get('ultimate'):
            row.update(hand=0, side=0)
        elif _is_special(card):
            row.update(hand=0, side=row['count'])
        else:
            row['hand'] = min(row['count'], int(row.get('hand') or 0))
            row['side'] = min(row['count'] - row['hand'], int(row.get('side') or 0))
            rows.append(row)

    def in_list(row):
        return row['count'] - row['hand'] - row['side']

    extra = sum(row['hand'] for row in rows) - hand_size
    for row in reversed(rows):
        moved = min(max(extra, 0), row['hand'])
        row['hand'] -= moved
        extra -= moved
    # 모자란 손패는 리스트에서 먼저, 없으면 사이드에서 채운다.
    missing = hand_size - sum(row['hand'] for row in rows)
    for source in ('list', 'side'):
        for row in rows:
            moved = min(max(missing, 0), in_list(row) if source == 'list' else row['side'])
            row['hand'] += moved
            if source == 'side':
                row['side'] -= moved
            missing -= moved
    difference = sum(in_list(row) for row in rows) - list_size
    for row in reversed(rows):
        if difference > 0:
            moved = min(difference, in_list(row))
        else:
            moved = -min(-difference, row['side'])
        row['side'] += moved
        difference -= moved
    return result


def _final_active(player, ruleset):
    """시간이 지난 플레이어가 쓸 구성. 시작할 수 있는 구성을 만들지 못하면 None."""
    from deck.validation import baseline, validate

    registered = player['registered']
    for candidate in (player.get('active'), baseline(registered)):
        if not candidate:
            continue
        if validate(registered, stage='setup', active=candidate, ruleset=ruleset)['is_valid']:
            return copy.deepcopy(candidate)
        try:
            filled = fill_setup(registered, candidate, ruleset)
        except (KeyError, TypeError, ValueError):
            continue
        if validate(registered, stage='setup', active=filled, ruleset=ruleset)['is_valid']:
            return filled
    return None


def expire_preparation(session, *, now=None):
    """준비 제한 시간이 지났으면 게임을 시작하고 새 세션을 돌려준다. 아니면 받은 세션 그대로."""
    now = now or timezone.now()
    if not _expired(session.document, now):
        return session
    from .preparation_services import _store_preparation

    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(pk=session.pk)
        document = copy.deepcopy(locked.document or {})
        if not _expired(document, now) or _left_after_game(locked, document):
            return locked
        preparation = document['preparation']
        ruleset = locked.ruleset_release.snapshot if locked.ruleset_release_id else None
        updated = copy.deepcopy(preparation)
        start = True
        for side, player in updated['players'].items():
            if player['ready']:
                continue
            active = _final_active(player, ruleset)
            if active is None:
                logger.warning('준비 시간 초과: 시작할 수 있는 구성을 만들지 못했습니다. session=%s side=%s', locked.pk, side)
                start = False
                break
            player.update(active=active, ready=True)
        if not start:
            # 직접 고쳐야 하는 덱이다. 되풀이해 정산하지 않도록 이 게임의 제한만 푼다.
            updated = copy.deepcopy(preparation)
            updated.pop('deadline', None)
        else:
            updated['status'] = 'playing'
        updated['version'] += 1
        return _store_preparation(locked, document, preparation, updated, start)
