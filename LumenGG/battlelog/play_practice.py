"""훈련장: 한 사람이 양쪽 카드를 모두 조작해 자동 판정을 시험하는 대전(docs/PLAY_PROTOCOL.md "훈련장").

흐름
1. ``start_practice_session``: 내 덱·상대 덱으로 수동 모드 세션을 만든다. 양쪽 자리 모두 만든 계정이고
   덱 준비 단계는 건너뛴다(기본 배치로 시작). 훈련장 자리는 모든 카드를 공개로 본다.
2. 배치(stage ``arrange``): 수동 모드의 카드 이동(``move_card``)·HP/FP 조정으로 양쪽 카드의 영역을 정한다.
   수동 행동은 원래 어느 자리에서든 양쪽 카드를 옮길 수 있다.
3. ``start_practice_battle``: 양쪽 배틀 존에 기술이 1장씩 있으면 같은 세션을 자동 모드로 바꿔
   배틀 페이즈부터 판정한다(``initialize_automatic_scenario_document``).
4. 판정 중(stage ``battle``): 한 자리의 화면이 양쪽 행동을 모두 받는다(``merge_practice_observation``).
   상대 쪽 행동은 ``seat``가 상대이고, 명령에 ``act_as``로 그 자리를 적어 보낸다.
5. ``return_to_arrangement``: 지금 상태(또는 판정 직전 배치)로 수동 배치에 돌아간다.

게임 바깥(``practice.outside``): 그 캐릭터가 덱에 넣을 수 있는 카드(규칙 릴리스에 있는 기술·얼티밋)를
같은 이름 제한 장수만큼 미리 만들어 둔 영역이다. 배치 중에 ``take_outside_card``로 꺼내 원하는 영역에
놓고, ``put_back_outside_card``로 되돌린다. 엔진의 영역이 아니라 훈련장 문서에 두므로 판정에는 끼지 않는다.
"게임 시작 시" 효과가 만드는 토큰(뉴 싱글 10장, 개러지 3장)도 게임 바깥에서 꺼낸다(``practice.tokens``).
배치는 게임 시작 효과를 거치지 않기 때문이다. 토큰은 종류와 최대 장수만 적어 두고, 남은 장수는 보드에 있는
장수를 빼서 구한다. 그래서 판정 중에 소멸했거나 브레이크 존으로 옮겨 사라진 토큰도 다시 꺼낼 수 있다.

세트(``set_practice_card``): 판정은 배틀 페이즈부터 시작하므로 잼 데이의 배치(루멘 페이즈)·세트(레디)를 거치지
않는다. CMYK 기술을 배치에서 미리 세트해 두면 레디까지 마친 상태와 같게 판정을 시작한다.
"""

import copy

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import LumenSimulatorSession

PRACTICE_SIDES = ('p1', 'p2')
STAGE_ARRANGE = 'arrange'
STAGE_BATTLE = 'battle'
TECHNIQUE_LABELS = ('공격', '수비', '특수')
# 대전 전체에 대한 행동은 조작하는 자리의 것만 보낸다(상대 자리로 기권·일시 정지하지 않는다).
SEAT_ONLY_ACTIONS = frozenset({
    'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind',
})
# 게임 바깥에서 꺼낸 카드를 놓을 수 있는 영역(캐릭터·패시브 존 제외)
OUTSIDE_TAKE_ZONES = ('hand', 'battle', 'side', 'list', 'lumen', 'break', 'ultimate')
# 토큰을 꺼낼 수 있는 영역. 다른 곳의 토큰은 소멸한다(Q-AUTO-029). 패에서 기술로 취급되는 토큰은 패에도 놓는다.
TOKEN_TAKE_ZONES = ('lumen', 'list')
HAND_TOKEN_TAKE_ZONES = ('lumen', 'hand', 'list')

# 잼 데이: 레디한 기술에 CMYK 기술을 3장까지 세트한다.
SET_LIMIT = 3
SET_FIELDS = ('attached_to', 'attachment_expires', 'return_to_hand_on_attachment_expiry', 'set_order')
# 배틀 존에 세트할 기술이 아직 없을 때의 attached_to. 판정을 시작할 때 그 자리의 기술로 바꾼다.
PENDING_HOST = 'practice-set'


def practice_enabled(document):
    return bool(((document or {}).get('practice') or {}).get('enabled'))


def is_practice_session(session):
    return practice_enabled(getattr(session, 'document', None))


def _other(side):
    return 'p2' if side == 'p1' else 'p1'


def _user_id(user):
    return user.id if user is not None and getattr(user, 'is_authenticated', False) else None


# ---------------------------------------------------------------------------
# 만들기


def start_practice_session(user, *, player1_deck_id, player2_deck_id):
    """훈련장 세션을 만든다. 오류는 ValueError(PermissionError: 덱 권한)로 알린다."""
    from deck.game_validation import unreleased_card_message, unreleased_cards

    from .automatic_services import automatic_mode_release
    from .play_start import start_session

    release = automatic_mode_release()
    if not release:
        raise ValueError('검증된 카드 규칙 릴리스가 없어 훈련장을 열 수 없습니다.')
    session = start_session(
        user,
        player1_deck_id=player1_deck_id,
        player2_deck_id=player2_deck_id,
        mode=LumenSimulatorSession.MODE_MANUAL,
        opponent='human',
        player2_user=user,
    )
    from deck.models import Deck

    for deck_id in (player1_deck_id, player2_deck_id):
        deck = Deck.objects.get(pk=int(deck_id))
        missing = unreleased_cards(deck, release.snapshot)
        if missing:
            session.delete()
            raise ValueError(unreleased_card_message(missing))
    document = copy.deepcopy(session.document or {})
    _skip_preparation(session, document)
    document['practice'] = {
        'enabled': True,
        'stage': STAGE_ARRANGE,
        'created_by_id': _user_id(user),
        'created_at': timezone.now().isoformat(),
        'arrangement': None,
    }
    document['practice']['outside'] = {
        side: build_outside_pool(Deck.objects.select_related('character', 'trait_card').get(pk=int(deck_id)), release.snapshot, side)
        for side, deck_id in (('p1', player1_deck_id), ('p2', player2_deck_id))
    }
    document['practice']['tokens'] = {
        side: start_tokens(Deck.objects.select_related('character', 'trait_card').get(pk=int(deck_id)), release.snapshot, side)
        for side, deck_id in (('p1', player1_deck_id), ('p2', player2_deck_id))
    }
    owner = _user_id(user)
    if owner:
        document['seat_users'] = {'p1': owner, 'p2': owner}
    session.document = document
    session.ruleset_release = release
    session.save(update_fields=['document', 'ruleset_release', 'updated_at'])
    return session


def _skip_preparation(session, document):
    """덱 준비(사이드·시작 손패 고르기)를 기본 배치로 확정한다. 훈련장은 배치를 직접 정한다."""
    preparation = document.get('preparation')
    if not preparation or preparation.get('status') != 'editing':
        return
    from .preparation_services import state_from_preparation

    updated = copy.deepcopy(preparation)
    for player in updated['players'].values():
        player['ready'] = True
    updated['status'] = 'playing'
    updated['version'] = int(updated.get('version') or 1) + 1
    state = state_from_preparation(updated, {'p1': session.player1_name, 'p2': session.player2_name})
    document.update(initial_state=copy.deepcopy(state), state=state, events=[], preparation=updated)


# ---------------------------------------------------------------------------
# 게임 바깥


def build_outside_pool(deck, ruleset, side):
    """그 캐릭터가 덱에 넣을 수 있는 카드를 같은 이름 제한 장수만큼 만든다(얼티밋 포함, 특성 제외).

    규칙 릴리스에 없는 카드는 자동 판정할 수 없으므로 넣지 않는다. 다른 캐릭터 기술을 들여오는
    특성(키메라 등)의 타 캐릭터 카드는 넣지 않는다.
    """
    from card.models import Card
    from deck.game_validation import (
        NEUTRAL_CHARACTER_ID, _card_rule_payload, _card_same_name_limit,
        _character_deck_rules, _is_attack, _is_defense, _is_special,
    )

    from .game.card_identity import is_passive_card
    from .game.effects import card_matches
    from .simulator_services import _card_payload

    released = (ruleset or {}).get('cards') or {}
    rules = _character_deck_rules(deck, ruleset)
    same_name_limit = int(rules.get('same_name_limit', 1))
    supplements = rules.get('supplements') or []
    allowed = list(rules.get('allowed_character_ids') or [deck.character_id, NEUTRAL_CHARACTER_ID])
    cards = Card.objects.filter(character_id__in=allowed).order_by('character_id', 'type', 'code')
    pool, seen_names, index = [], set(), 0
    # 자기 캐릭터 카드를 먼저, 중립 카드를 뒤에 둔다.
    for card in sorted(cards, key=lambda item: item.character_id != deck.character_id):
        if str(card.code or '') not in released or is_passive_card(card) or card.name in seen_names:
            continue
        payload = _card_rule_payload(card, ruleset)
        non_technique_ok = any(
            supplement.get('allow_non_technique') and card_matches(payload, supplement.get('where'))
            for supplement in supplements
        )
        if not (card.ultimate or _is_attack(card) or _is_defense(card) or _is_special(card) or non_technique_ok):
            continue
        seen_names.add(card.name)
        count = 1 if card.ultimate else _card_same_name_limit(
            card, same_name_limit, ruleset=ruleset, supplements=supplements,
        )
        for _ in range(max(1, int(count))):
            index += 1
            pool.append(_card_payload(card, side, f'{side}-outside-{index}', face_up=True))
    return pool


def _created_tokens(effects):
    for effect in effects or []:
        if effect.get('op') == 'create_token':
            yield effect
        yield from _created_tokens(effect.get('then'))


def start_tokens(deck, ruleset, side):
    """그 캐릭터의 카드가 "게임 시작 시" 만드는 토큰과 최대 장수. ``[{card, limit}]``.

    그 카드가 덱에 없어도 게임 바깥에서 꺼낼 수 있으므로 토큰도 덱과 상관없이 준비한다.
    """
    from card.models import Card
    from deck.game_validation import NEUTRAL_CHARACTER_ID, _character_deck_rules

    from .simulator_services import _card_payload

    released = (ruleset or {}).get('cards') or {}
    rules = _character_deck_rules(deck, ruleset)
    allowed = set(rules.get('allowed_character_ids') or [deck.character_id, NEUTRAL_CHARACTER_ID])
    definitions = {code: (card or {}).get('effect_definition') or {} for code, card in released.items()}
    codes_by_key = {
        (definition.get('token_key') or (definition.get('card_form') or {}).get('token_key')): code
        for code, definition in definitions.items() if '토큰' in str((released[code] or {}).get('type') or '')
    }
    limits = {}
    for code, definition in definitions.items():
        if (released[code] or {}).get('character_id') not in allowed:
            continue
        for ability in definition.get('abilities') or []:
            trigger = ability.get('trigger')
            if not isinstance(trigger, dict) or trigger.get('event') != 'game_start':
                continue
            for effect in _created_tokens(ability.get('effects')):
                token_key = (effect.get('card') or {}).get('token_key')
                token_code = effect.get('code') or codes_by_key.get(token_key)
                if token_code in released:
                    limit = (token_key, int(effect.get('repeat') or 1))
                    limits[token_code] = max(limits.get(token_code, limit), limit, key=lambda item: item[1])
    tokens = []
    for card in Card.objects.filter(code__in=limits).order_by('code'):
        token_key, limit = limits[card.code]
        payload = _card_payload(card, side, f'{side}-outside-token-{card.code}', face_up=True, kind='token')
        tokens.append({'card': {**payload, 'token_key': token_key}, 'limit': limit})
    return tokens


def _token_take_zones(card):
    from .game.engine import HAND_TECHNIQUE_TOKEN_KEYS

    return HAND_TOKEN_TAKE_ZONES if card.get('token_key') in HAND_TECHNIQUE_TOKEN_KEYS else TOKEN_TAKE_ZONES


def token_groups(document, side):
    """게임 바깥에 남은 토큰. ``outside_groups``와 같은 모양에 놓을 수 있는 영역(``zones``)을 더한다."""
    players = ((document or {}).get('state') or {}).get('players') or {}
    board = [
        card for player in players.values() for cards in (player.get('zones') or {}).values() for card in cards
    ]
    used_ids = {card.get('instance_id') for card in board}
    groups = []
    for token in (((document or {}).get('practice') or {}).get('tokens') or {}).get(side) or []:
        card = token['card']
        placed = sum(
            1 for item in board
            if item.get('code') == card['code'] and item.get('owner') == side and not item.get('token_supply')
        )
        if placed >= token['limit']:
            continue
        index = next(n for n in range(1, len(board) + 2) if f'{card["instance_id"]}-{n}' not in used_ids)
        groups.append({
            **card, 'instance_id': f'{card["instance_id"]}-{index}',
            'count': token['limit'] - placed, 'zones': list(_token_take_zones(card)),
        })
    return groups


def _outside_token(document, side, card_instance_id):
    """게임 바깥에서 다음에 꺼낼 토큰이면 새 카드를 만든다."""
    for group in token_groups(document, side):
        if group['instance_id'] == card_instance_id:
            return {key: copy.deepcopy(value) for key, value in group.items() if key not in ('count', 'zones')}
    return None


def _is_start_token(document, side, card):
    tokens = ((document.get('practice') or {}).get('tokens') or {}).get(side) or []
    return any(token['card']['code'] == card.get('code') for token in tokens)


def outside_groups(cards):
    """화면용: 같은 카드끼리 묶어 남은 장수와 다음에 꺼낼 카드를 알려 준다."""
    groups = {}
    for card in cards or []:
        key = str(card.get('card_id') or card.get('code') or card.get('instance_id'))
        group = groups.get(key)
        if group is None:
            groups[key] = {**card, 'count': 1}
        else:
            group['count'] += 1
    return list(groups.values())


def _locked_arrangement(session, seat, token):
    locked = LumenSimulatorSession.objects.select_for_update().get(pk=session.pk)
    _require_practice_player(locked, seat, token)
    if locked.mode != LumenSimulatorSession.MODE_MANUAL:
        raise ValueError('게임 바깥 카드는 배치 중에만 옮길 수 있습니다. 배치로 돌아간 뒤 다시 시도해주세요.')
    document = copy.deepcopy(locked.document or {})
    outside = (document.get('practice') or {}).get('outside')
    if not isinstance(outside, dict):
        raise ValueError('이 훈련장에는 게임 바깥 영역이 없습니다. 새 훈련장을 열어주세요.')
    return locked, document, outside


def _save_arrangement(locked, document):
    from .simulator_services import simulator_session_expires_at

    # 수동 모드의 상태는 initial_state에 events를 다시 적용한 결과다(되돌리기). 게임 바깥 이동은
    # 수동 이벤트가 아니므로 지금 상태를 새 기준점으로 삼는다. 그 전 행동은 되돌릴 수 없다.
    document['archived_event_count'] = _total_events(document)
    document['initial_state'] = copy.deepcopy(document.get('state') or {})
    document['events'] = []
    locked.document = document
    locked.version += 1
    locked.expires_at = simulator_session_expires_at()
    locked.save(update_fields=['document', 'version', 'expires_at', 'updated_at'])
    return locked


def take_outside_card(session, seat, token, *, card_instance_id, to_zone):
    """게임 바깥의 카드 한 장을 그 카드 주인의 ``to_zone``에 놓는다."""
    if to_zone not in OUTSIDE_TAKE_ZONES:
        raise ValueError('카드를 놓을 영역이 올바르지 않습니다.')
    with transaction.atomic():
        locked, document, outside = _locked_arrangement(session, seat, token)
        for side in PRACTICE_SIDES:
            token = _outside_token(document, side, card_instance_id)
            if token is not None:
                if to_zone not in _token_take_zones(token):
                    raise ValueError('이 토큰은 그 영역에 놓을 수 없습니다.')
                document['state']['players'][side]['zones'].setdefault(to_zone, []).append(token)
                return _save_arrangement(locked, document)
            cards = outside.get(side) or []
            index = next((i for i, card in enumerate(cards) if card.get('instance_id') == card_instance_id), None)
            if index is None:
                continue
            card = cards.pop(index)
            card['face_up'] = True
            card['hidden'] = False
            document['state']['players'][side]['zones'].setdefault(to_zone, []).append(card)
            return _save_arrangement(locked, document)
        raise ValueError('게임 바깥에서 그 카드를 찾을 수 없습니다.')


def put_back_outside_card(session, seat, token, *, card_instance_id):
    """영역에 있는 카드를 게임 바깥으로 되돌린다(덱에 있던 카드도 넣을 수 있다)."""
    with transaction.atomic():
        locked, document, outside = _locked_arrangement(session, seat, token)
        for side in PRACTICE_SIDES:
            zones = (((document.get('state') or {}).get('players') or {}).get(side) or {}).get('zones') or {}
            for zone in OUTSIDE_TAKE_ZONES:
                cards = zones.get(zone) or []
                index = next((i for i, card in enumerate(cards) if card.get('instance_id') == card_instance_id), None)
                if index is None:
                    continue
                card = cards.pop(index)
                for key in (*SET_FIELDS, 'attachments'):
                    card.pop(key, None)
                card['face_up'] = True
                owner = card.get('owner') if card.get('owner') in PRACTICE_SIDES else side
                # 게임 시작 토큰은 보드에서 빼기만 하면 남은 장수가 늘어난다(token_groups).
                if not _is_start_token(document, owner, card):
                    outside.setdefault(owner, []).append(card)
                return _save_arrangement(locked, document)
        raise ValueError('되돌릴 카드를 찾을 수 없습니다.')


# ---------------------------------------------------------------------------
# 세트(CMYK 잼 데이)


def can_set_card(state, side, card):
    """그 자리가 배치에서 세트할 수 있는 카드인가(CMYK가 가진 CMYK 기술).

    패에서 CMYK 기술로 취급되는 뉴 싱글 토큰도 세트할 수 있다.
    """
    from .game.engine import HAND_TECHNIQUE_TOKEN_KEYS
    from .simulator_services import _card_character_id, _is_technique_card

    character = (((state or {}).get('players') or {}).get(side) or {}).get('character') or {}
    return (
        str(character.get('name') or '').casefold() == 'cmyk'
        and bool(character.get('id'))
        and card.get('kind') != 'character'
        and not card.get('ultimate')
        and (_is_technique_card(card) or card.get('token_key') in HAND_TECHNIQUE_TOKEN_KEYS)
        and _card_character_id(card) == character['id']
    )


def _set_cards(state, side):
    """배틀 존의 세트 카드. 세트한 순서대로."""
    zones = (((state or {}).get('players') or {}).get(side) or {}).get('zones') or {}
    return sorted(
        (card for card in zones.get('battle') or [] if card.get('attached_to')),
        key=lambda card: int(card.get('set_order') or 0),
    )


def _attach_for_battle(card, host_id, order):
    # 레디 때 잼 데이가 붙이는 값과 같다(engine.attach_card). 배틀이 끝나면 패로 돌아간다.
    card.update(
        attached_to=host_id, attachment_expires='battle',
        return_to_hand_on_attachment_expiry=True, set_order=order, face_up=False,
    )


def _host_set_cards(state):
    """세트 카드를 지금 배틀 존에 있는 기술에 붙인다.

    세트한 뒤에 기술을 바꿨거나 기술보다 세트를 먼저 했어도 판정에서는 그 기술에 세트된다. 배틀 도중에
    배치로 돌아오면서 리스트 등에 남은 지난 배틀의 세트는 지운다.
    """
    for side in PRACTICE_SIDES:
        if str((state['players'][side].get('character') or {}).get('name') or '').casefold() != 'cmyk':
            continue
        for zone, cards in state['players'][side]['zones'].items():
            for card in cards:
                if zone != 'battle' and card.get('attachment_expires') == 'battle':
                    for key in SET_FIELDS:
                        card.pop(key, None)
        host = battle_candidates(state, side)[0]
        for order, card in enumerate(_set_cards(state, side), start=1):
            _attach_for_battle(card, host['instance_id'], order)


def set_practice_card(session, seat, token, *, card_instance_id, attached=True):
    """카드를 그 주인의 배틀 존 기술에 세트하거나(``attached``), 세트를 풀어 배틀 존에 그대로 둔다.

    어느 영역에 있든(게임 바깥 포함) 배틀 존으로 옮기면서 세트한다.
    """
    with transaction.atomic():
        locked, document, outside = _locked_arrangement(session, seat, token)
        state = document['state']
        for side in PRACTICE_SIDES:
            zones = state['players'][side]['zones']
            sources = [zones.get(zone) or [] for zone in OUTSIDE_TAKE_ZONES] + [outside.get(side) or []]
            token = _outside_token(document, side, card_instance_id)
            if token is not None:
                sources.append([token])
            for cards in sources:
                card = next((item for item in cards if item.get('instance_id') == card_instance_id), None)
                if card is None:
                    continue
                if not attached:
                    for key in SET_FIELDS:
                        card.pop(key, None)
                    return _save_arrangement(locked, document)
                if not can_set_card(state, side, card) or card.get('owner', side) != side:
                    raise ValueError('CMYK의 기술만 세트할 수 있습니다.')
                already = [item for item in _set_cards(state, side) if item is not card]
                if len(already) >= SET_LIMIT:
                    raise ValueError(f'기술은 {SET_LIMIT}장까지만 세트할 수 있습니다.')
                cards.remove(card)
                hosts = battle_candidates(state, side)
                order = max([int(item.get('set_order') or 0) for item in already] or [0]) + 1
                _attach_for_battle(card, hosts[0]['instance_id'] if hosts else PENDING_HOST, order)
                card['hidden'] = False
                zones.setdefault('battle', []).append(card)
                return _save_arrangement(locked, document)
        raise ValueError('세트할 카드를 찾을 수 없습니다.')


def _settable_ids(document):
    """화면이 "세트"를 보여 줄 카드(게임 바깥은 묶음마다 다음에 꺼낼 카드)."""
    state, outside = document['state'], document['practice']['outside']
    return [
        card['instance_id']
        for side in PRACTICE_SIDES
        for cards in [
            *(state['players'][side]['zones'].get(zone) or [] for zone in OUTSIDE_TAKE_ZONES),
            outside_groups(outside.get(side)),
            token_groups(document, side),
        ]
        for card in cards
        if card.get('instance_id') and card.get('owner', side) == side and can_set_card(state, side, card)
    ]


# ---------------------------------------------------------------------------
# 화면에 보내는 훈련장 정보


def battle_candidates(state, side):
    """배틀 존에서 판정에 쓸 기술(세트 카드도 토큰도 아닌 공격·수비·특수 기술)."""
    zones = (((state or {}).get('players') or {}).get(side) or {}).get('zones') or {}
    return [
        card for card in zones.get('battle') or []
        if not card.get('attached_to')
        and card.get('kind') != 'token'
        and any(label in str(card.get('type') or '') for label in TECHNIQUE_LABELS)
    ]


def start_issues(state):
    """자동 판정을 시작할 수 없는 이유(비어 있으면 시작할 수 있다)."""
    issues = []
    for side in PRACTICE_SIDES:
        count = len(battle_candidates(state, side))
        if count != 1:
            issues.append(
                f'{side.upper()} 배틀 존에 기술이 1장 있어야 합니다(지금 {count}장).'
            )
    return issues


def hide_token_counters(document, state):
    """보내는 state에서 게임 시작 토큰의 수동 카운터(델피 "개러지 토큰")를 뺀다.

    엔진은 루멘 존의 토큰 카드만 세므로, 훈련장에서 이 숫자를 올려도 판정에 반영되지 않는다.
    """
    for side, tokens in ((document.get('practice') or {}).get('tokens') or {}).items():
        keys = {f'{token["card"].get("token_key")}_token' for token in tokens}
        character = ((state.get('players') or {}).get(side) or {}).get('character') or {}
        ui = character.get('passive_ui') or {}
        options = ui.get('options') or {}
        controls = options.get('controls') or []
        kept = [control for control in controls if control.get('key') not in keys]
        if len(kept) != len(controls):
            character['passive_ui'] = {**ui, 'options': {**options, 'controls': kept}}


def practice_view(session, document, role):
    """envelope의 ``practice`` 필드(필드 추가). 훈련장 자리에만 보낸다."""
    practice = (document or {}).get('practice') or {}
    if not practice.get('enabled') or role not in PRACTICE_SIDES:
        return None
    stage = STAGE_BATTLE if session.mode == LumenSimulatorSession.MODE_AUTOMATIC else STAGE_ARRANGE
    issues = start_issues((document or {}).get('state')) if stage == STAGE_ARRANGE else []
    return {
        'enabled': True,
        'stage': stage,
        'can_start': stage == STAGE_ARRANGE and not issues,
        'start_issues': issues,
        'has_arrangement': bool(practice.get('arrangement')),
        # 게임 바깥: 같은 카드끼리 묶은 목록. 예전 훈련장에는 없다(null).
        'outside': (
            {side: outside_groups(cards) + token_groups(document, side) for side, cards in practice['outside'].items()}
            if isinstance(practice.get('outside'), dict) else None
        ),
        # 배치에서 세트할 수 있는 카드의 instance_id(CMYK 기술).
        'settable': (
            _settable_ids(document)
            if stage == STAGE_ARRANGE and isinstance(practice.get('outside'), dict) else []
        ),
    }


def merge_practice_observation(session, observation, role):
    """훈련장: 상대 자리의 행동과 상대가 고르는 선택을 이 자리의 observation에 합친다.

    행동마다 ``seat``(그 행동을 낼 자리)를 붙인다. 같은 행동이 양쪽에 있어 action_id가 겹칠 수
    있으므로 클라이언트는 seat와 action_id를 함께 쓴다.
    """
    from .automatic_services import automatic_observation

    other = _other(role)
    other_observation = automatic_observation(session, other, include_state=False)
    actions = [{**action, 'seat': role} for action in observation.get('legal_actions') or []]
    actions += [
        {**action, 'seat': other}
        for action in (other_observation or {}).get('legal_actions') or []
        if action.get('type') not in SEAT_ONLY_ACTIONS
    ]
    observation['legal_actions'] = actions
    decision = observation.get('pending_decision') or {}
    if decision.get('owner') == other:
        observation['pending_decision'] = (other_observation or {}).get('pending_decision')
    return observation


def command_role(session, seat, body):
    """훈련장 명령은 ``act_as``로 다른 자리의 행동을 낼 수 있다."""
    act_as = str((body or {}).get('act_as') or '')
    if act_as in PRACTICE_SIDES and act_as != seat and is_practice_session(session):
        return act_as
    return seat


# ---------------------------------------------------------------------------
# 판정 시작 · 배치로 돌아가기


def _require_practice_player(session, seat, token):
    from .simulator_services import role_for_token, simulator_session_is_expired

    if not is_practice_session(session) or simulator_session_is_expired(session):
        raise PermissionDenied()
    if role_for_token(session, seat, token) not in PRACTICE_SIDES:
        raise PermissionDenied()


def _total_events(document):
    from .simulator_services import _archived_event_count

    return _archived_event_count(document) + len(document.get('events') or [])


def _manual_state(state):
    from .simulator_services import _initial_counter_revisions, _initial_turn_changes

    value = copy.deepcopy(state or {})
    value.setdefault('turn_changes', _initial_turn_changes())
    value.setdefault('counter_revisions', _initial_counter_revisions())
    value.pop('engine', None)
    value.pop('random_seed', None)
    value['timer'] = {'started_at': None, 'duration_seconds': 10}
    value['status'] = {side: {'requested': False, 'done': False} for side in PRACTICE_SIDES}
    return value


KEPT_DOCUMENT_KEYS = ('practice', 'seat_users', 'player_cards', 'preparation', 'match')


def start_practice_battle(session, seat, token, *, priority_player='p1'):
    """지금 배치로 배틀 페이즈 자동 판정을 시작한다(같은 세션을 자동 모드로 바꾼다)."""
    from .automatic_services import initialize_automatic_scenario_document

    if priority_player not in PRACTICE_SIDES:
        raise ValueError('우선권 플레이어가 올바르지 않습니다.')
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().select_related('ruleset_release').get(pk=session.pk)
        _require_practice_player(locked, seat, token)
        if locked.mode != LumenSimulatorSession.MODE_MANUAL:
            raise ValueError('이미 자동 판정 중입니다. 배치로 돌아간 뒤 다시 시작해주세요.')
        if not locked.ruleset_release_id:
            raise ValueError('훈련장에 고정된 규칙 릴리스가 없습니다.')
        document = copy.deepcopy(locked.document or {})
        state = copy.deepcopy(document.get('state') or {})
        issues = start_issues(state)
        if issues:
            raise ValueError(' '.join(issues))
        arrangement = _manual_state(state)
        _host_set_cards(state)
        initialized = initialize_automatic_scenario_document(
            state, locked.ruleset_release,
            seed=f'practice:{locked.view_token}:{locked.version}',
            phase='battle', priority_player=priority_player,
            # 되감기 대신 "판정 전 배치로"를 쓴다. 되감기는 상대 자리의 동의가 필요해 한 사람이 쓰기 번거롭다.
            settings={'rewind_enabled': False, 'combo_research': True},
        )
        initialized['archived_event_count'] = _total_events(document)
        for key in KEPT_DOCUMENT_KEYS:
            if key in document:
                initialized[key] = document[key]
        practice = initialized.setdefault('practice', {'enabled': True})
        practice.update(
            stage=STAGE_BATTLE, arrangement=arrangement, priority_player=priority_player,
            arrangement_outside=copy.deepcopy(practice.get('outside')),
        )
        locked.document = initialized
        locked.mode = LumenSimulatorSession.MODE_AUTOMATIC
        locked.automation_failure = {}
        locked.version += 1
        from .simulator_services import simulator_session_expires_at

        locked.expires_at = simulator_session_expires_at()
        locked.save(update_fields=['document', 'mode', 'automation_failure', 'version', 'expires_at', 'updated_at'])
        return locked


def return_to_arrangement(session, seat, token, *, restore=False):
    """수동 배치로 돌아간다. ``restore``면 판정을 시작하기 직전 배치로, 아니면 지금 상태 그대로."""
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(pk=session.pk)
        _require_practice_player(locked, seat, token)
        document = copy.deepcopy(locked.document or {})
        practice = document.get('practice') or {}
        if restore:
            if not practice.get('arrangement'):
                raise ValueError('되돌아갈 판정 전 배치가 없습니다.')
            state = copy.deepcopy(practice['arrangement'])
        elif locked.mode == LumenSimulatorSession.MODE_MANUAL:
            raise ValueError('이미 배치 중입니다.')
        else:
            state = _manual_state(document.get('state'))
        result = {
            'initial_state': copy.deepcopy(state),
            'state': state,
            'events': [],
            'archived_event_count': _total_events(document),
        }
        for key in KEPT_DOCUMENT_KEYS:
            if key in document:
                result[key] = document[key]
        result['practice'] = {**practice, 'stage': STAGE_ARRANGE}
        if restore and isinstance(practice.get('arrangement_outside'), dict):
            # 판정 전 배치로 돌아가면 게임 바깥도 그때로 돌린다(그 뒤 꺼낸 카드가 사라지지 않게).
            result['practice']['outside'] = copy.deepcopy(practice['arrangement_outside'])
        locked.document = result
        locked.mode = LumenSimulatorSession.MODE_MANUAL
        locked.automation_failure = {}
        locked.version += 1
        from .simulator_services import simulator_session_expires_at

        locked.expires_at = simulator_session_expires_at()
        locked.save(update_fields=['document', 'mode', 'automation_failure', 'version', 'expires_at', 'updated_at'])
        return locked
