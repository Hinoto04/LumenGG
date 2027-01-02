"""Pure, deterministic automatic-game state machine.

The engine owns no database objects.  A caller supplies a copied state and an
immutable ruleset snapshot, then persists the returned state and events in one
transaction.  Browser clients and future AI players use the same legal-action
contract.
"""

import hashlib
import json
import random
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as datetime_timezone

from .effects import EffectResolver, EffectResolutionError, card_matches, condition_matches, resolve_value
from .card_identity import PASSIVE_CARD_TYPE, is_passive_card, normalize_passive_card
from .fastcopy import deepcopy as fast_deepcopy, scratch_copy
from .spec import (
    ALL_ZONES,
    DEFAULT_EFFECT_CHOICE_SECONDS,
    DEFAULT_READY_SECONDS,
    ENGINE_SCHEMA_VERSION,
    MAX_RESOLUTION_STEPS,
    PHASES,
    PLAYER_SIDES,
)


class EngineError(ValueError):
    """Base class for automatic engine failures."""


# 제한 시간이 0이 된 뒤에도 이만큼은 행동을 받아 준다(통신 지연 여유).
CLOCK_GRACE_SECONDS = 2
# 레디는 끝나기 직전에 내는 일이 잦다. 화면의 마감은 서버보다 받는 지연만큼 늦게 잡히고
# 명령은 다시 보내는 지연만큼 늦게 도착하므로, 화면에서 0이 되기 전에 낸 레디는
# 느린 모바일 연결에서도 받아 주도록 넉넉히 기다린다.
READY_CLOCK_GRACE_SECONDS = 6
# 두 플레이어가 함께 진행하는 페이즈. 한쪽만 스킵하면 그 플레이어만 처리를 건너뛴다.
PER_PLAYER_SKIP_PHASES = frozenset({'lumen', 'recovery'})
# 디펜스 오버 연속 횟수를 0으로 되돌릴 수 있는 이벤트. 실제로 되돌리는지는
# AutomaticGameEngine._breaks_defense_over가 정한다.
DEFENSE_OVER_RESET_EVENTS = frozenset({'damage_dealt', 'hp_changed', 'fp_changed', 'effect_resolved'})
# 배틀 속도 계산에 쓴 FP를 0으로 돌리는 것은 FP 보정이라 디펜스 오버를 막지 않는다.
DEFENSE_OVER_FP_CORRECTION_SOURCES = frozenset({'battle_speed'})
# 서든 데스(룰 5.2): 체력 1000으로 새 게임을 시작해 3턴 동안 겨룬다.
SUDDEN_DEATH_HP = 1000
# 보통 준비의 시작 패(5장)와 리스트(9장)를 더한 장수
OPENING_HAND_AND_LIST = 14
SUDDEN_DEATH_TURNS = 3
# 제한 시간은 그 차례의 플레이어 화면에 표시된 뒤(clock_seen)부터 흐른다.
# 화면이 알려 오지 않으면(연결 끊김·AI) 이만큼 더 기다렸다가 정산한다.
CLOCK_ACK_WAIT_SECONDS = 15
# 레디가 아닌 행동(콤보·캐치·페이즈 종료·획득·시작 패 확인)의 제한 시간 종류
ACTION_CLOCK_SYSTEM_TYPES = {
    'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind', 'concede',
}
# 콤보를 확정하기 전에 첫 카드를 놓거나 되돌리는 행동. 몇 번이든 되풀이할 수 있으므로
# 제한 시간을 새로 세지 않고 이어 쓴다.
COMBO_STAGING_TYPES = {'select_combo_first', 'cancel_combo_first'}


def _clock_grace_seconds(kind):
    """마감이 지난 뒤에도 행동을 받아 주는 시간(초)."""
    return READY_CLOCK_GRACE_SECONDS if kind == 'ready' else CLOCK_GRACE_SECONDS


def acknowledge_clock(engine_state, role, clock_id, now):
    """차례인 플레이어 화면이 제한 시간을 표시했다. 그때부터 제한 시간을 센다.

    처음 한 번만 적용하고, 원래 마감(시작 + 제한 + 대기 여유)보다 늦추지는 않는다.
    바뀌었으면 True.
    """
    clock = (engine_state or {}).get('clock') or {}
    if not clock or clock.get('seen', True) or clock.get('paused'):
        return False
    if clock_id and clock.get('id') and clock.get('id') != clock_id:
        return False
    if clock.get('owner') not in (role, 'both'):
        return False
    deadline = _as_datetime(clock.get('deadline'))
    now = _as_datetime(now) or _utc_now()
    seen_deadline = now + timedelta(seconds=_number(clock.get('duration_seconds')))
    if deadline is None or seen_deadline < deadline:
        deadline = seen_deadline
    clock['deadline'] = deadline.isoformat()
    clock['seen'] = True
    return True


class IllegalAction(EngineError):
    """The submitted action is not in the current legal-action set."""


class StaleState(EngineError):
    """The command was created for an older session version."""


PASSIVE_STATE_KEY_ALIASES = {
    # The manual calculator predates the automatic engine's semantic keys.
    # Normalize its stored keys so both modes update the same state value.
    'root_charge': 'charge',
    'notice': 'advance_notice',
    'silver_counter': 'hidden_bond',
    'yang_counter': 'yang',
    'yin_counter': 'yin',
    'foresight_counter': 'foresight',
    'ember_token': 'ember',
    'howling_counter': 'howling',
}


# Presentation contract for game clients (docs/PLAY_PROTOCOL.md).  ``observe``
# attaches ``ui`` hints from this table; ``action_id`` hashing ignores them.
#   card      - bound to one or more board cards; triggered by touching them
#   primary   - the single progress button (End phase / End combo ...)
#   secondary - a smaller companion button next to the primary one
#   decision  - opens the pending-decision chooser
#   system    - menu or system dialog (timer, rewind, concede)
ACTION_UI_KINDS = {
    'ready_card': 'card',
    'select_get_card': 'card',
    'select_ultimate': 'card',
    'play_catch_card': 'card',
    'play_combo_card': 'card',
    'play_combo_pair': 'card',
    'play_combo_sequence': 'card',
    'select_combo_first': 'card',
    'select_combo_followup': 'card',
    'pass_phase': 'primary',
    'confirm_opening_review': 'primary',
    'end_combo': 'primary',
    'decline_catch': 'primary',
    'declare_no_response': 'primary',
    'cancel_combo_first': 'secondary',
    'submit_decision': 'decision',
    'pause_clock': 'system',
    'resume_clock': 'system',
    'request_rewind': 'system',
    'answer_rewind': 'system',
    'concede': 'system',
}
ACTION_UI_DEFAULT_KIND = 'secondary'

# 효과가 "사이드 덱에서" 고르는 토큰(이제벨 거미, 검은 깃털 단검)의 생성 대기분.
# 토큰은 사이드 덱에서 꺼내는 것이 아니라 생성해서 쓰고 매수 제한도 없다(Q-AUTO-012).
# 기존 정의가 사이드 덱 선택으로 되어 있어, 엔진이 선택지로 쓸 생성 대기 토큰을
# 사이드 존 끝에 숨겨 두고 매 단계 이 수만큼 다시 채운다. 대기분은 사이드 덱의
# 카드가 아니므로 화면·장 수·다른 사이드 덱 선택에서 빠지고(token_supply),
# 꺼내지는 순간 생성(token_created)되며, 사이드 덱으로 돌아온 토큰은 소멸한다.
TOKEN_SUPPLY_SIZE = 8

# 거미·단검처럼 쌓이는 토큰은 루멘 존 카드 대신 플레이어 상태의 개수로 보여 준다
# (Q-AUTO-012). token_key → 플레이어 상태 키(수동 계산기와 같은 키).
PLAYER_STATE_TOKEN_KEYS = {'spider': 'spider_token', 'dagger': 'dagger_token'}
# 패에서 기술로 취급되는 토큰("패의 [[token:new_single]] 토큰은 <1속도 CMYK 공격 기술>로 취급한다").
# card_form이 없는 예전 릴리스·검수 표본에서도 소멸 대상(Q-AUTO-029)에서 빼기 위한 목록이다.
HAND_TECHNIQUE_TOKEN_KEYS = frozenset({'new_single'})


def project_player_state_tokens(state):
    """화면용 상태(사본)에서 쌓이는 토큰을 플레이어 상태의 개수로 바꿔 보여 준다(Q-AUTO-012).

    - 생성 대기 토큰(token_supply)은 사이드 덱의 카드가 아니므로 모든 존에서 뺀다.
      엔진이 내려보내는 카드 위치(_ui_card_ref)도 이 토큰을 빼고 센다.
    - 엔진은 거미·단검을 루멘 존의 카드로 계속 다룬다(효과가 세고 브레이크한다).
      화면에는 루멘 존 대신 플레이어 상태에 개수로 보이도록 ``state_counter_token`` 표식과
      파생 카운터(derived)를 붙인다. 표시 전용이며 넘겨받은 상태를 그대로 고친다.
    """
    for side, player in ((state or {}).get('players') or {}).items():
        if not isinstance(player, dict):
            continue
        zones = player.get('zones') or {}
        supplied = [
            card for card in zones.get('side') or []
            if isinstance(card, dict) and card.get('token_supply')
        ]
        for zone_name, cards in zones.items():
            if any(isinstance(card, dict) and card.get('token_supply') for card in cards or []):
                zones[zone_name] = [card for card in cards if not card.get('token_supply')]
        lumen = zones.get('lumen') or []
        for token_key, state_key in PLAYER_STATE_TOKEN_KEYS.items():
            tokens = [card for card in lumen if card.get('token_key') == token_key]
            waiting = [card for card in supplied if card.get('token_key') == token_key]
            if not tokens and not waiting:
                continue
            for card in tokens:
                card['state_counter_token'] = state_key
            passive_state = player.setdefault('passive_state', {})
            existing = passive_state.get(state_key)
            existing = existing if isinstance(existing, dict) else {}
            name = str(([*tokens, *waiting][0]).get('name') or '').strip('「」 ')
            passive_state[state_key] = {
                **existing,
                'count': len(tokens),
                'label': existing.get('label') or f'{name or token_key} 토큰',
                'visibility': 'public', 'owner': side, 'derived': True,
                'token_key': token_key, 'zone': 'lumen',
            }
    return state


# 콤보 루트 연구(설정 ``combo_research``, 훈련장): 이 이벤트가 나올 때 그 플레이어 상태를 남긴다.
RESEARCH_SNAPSHOT_EVENTS = frozenset({'battle_judged', 'catch_started', 'combo_started'})
# 판정 1번에 남는 스냅숏이 최대 4개(판정 양쪽·캐치·콤보)다. 최근 판정 10번쯤을 남긴다.
RESEARCH_SNAPSHOT_LIMIT = 40

# AI 관측 기억에 넣는 상대의 최근 레디 카드 수
RECENT_READY_MEMORY = 6
BATTLE_HISTORY_MEMORY = 12


class _ComboPairFound(Exception):
    """_combo_actions(first_pair_only=True)가 첫 2장 조합을 찾았다."""

    def __init__(self, action):
        super().__init__()
        self.action = action


def opponent(side):
    return 'p2' if side == 'p1' else 'p1'


def _utc_now():
    return datetime.now(datetime_timezone.utc)


def _as_datetime(value):
    if isinstance(value, datetime):
        result = value
    elif value:
        try:
            result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except (TypeError, ValueError):
            return None
    else:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=datetime_timezone.utc)
    return result.astimezone(datetime_timezone.utc)


def _number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_special(card):
    return (
        not (card or {}).get('non_technique_while_face_down')
        and '특수' in str((card or {}).get('type') or '')
    )


def _is_attack(card):
    return (
        not (card or {}).get('non_technique_while_face_down')
        and '공격' in str((card or {}).get('type') or '')
    )


def _is_defense(card):
    return (
        not (card or {}).get('non_technique_while_face_down')
        and '수비' in str((card or {}).get('type') or '')
    )


def _has_grab(card):
    return '그랩' in str((card or {}).get('special') or '')


_SPECIAL_SPEED_BOUND = re.compile(r'(\d+)\s*속도\s*(이하|이상)')


def _special_result(card, position, opponent_speed=None):
    """Return an attack card's dodge/clash keyword against a position.

    효과로 덧붙인 특수 판정(호버 부스터 "9속도 이하 하단 회피")은 그 판정에 적힌
    속도 조건을 만족하는 상대 기술에만 적용한다.
    """
    text = (
        str((card or {}).get('special') or '')
        .replace('•', '·').replace('ㆍ', '·')
    )
    if not position:
        return ''
    results = set()
    for segment in re.split(r'\s+·\s+', text):
        bounds = _SPECIAL_SPEED_BOUND.findall(segment)
        if bounds and opponent_speed is not None:
            speed = _number(opponent_speed)
            if any(
                (kind == '이하' and speed > _number(limit))
                or (kind == '이상' and speed < _number(limit))
                for limit, kind in bounds
            ):
                continue
        covers_all_positions = '상·중·하단' in segment
        if not (position in segment or covers_all_positions):
            continue
        if '회피' in segment:
            results.add('dodge')
        elif '상쇄' in segment:
            results.add('clash')
    if 'dodge' in results:
        return 'dodge'
    if 'clash' in results:
        return 'clash'
    return ''


def prevents_opponent_guard(definition):
    """An unconditional ability of the definition forbids the opponent's guard."""
    for ability in (definition or {}).get('abilities') or []:
        if not isinstance(ability, dict) or ability.get('condition'):
            continue
        for effect in ability.get('effects') or []:
            if (
                isinstance(effect, dict) and effect.get('op') == 'prevent'
                and effect.get('kind') == 'guard'
                and (effect.get('player') or {}).get('opponent')
            ):
                return True
    return False


def _mark_card_rules(value, unguardable):
    """Flag observed cards whose code is in ``unguardable`` (in place)."""
    if not unguardable:
        return
    if isinstance(value, dict):
        if value.get('code') in unguardable:
            value['unguardable'] = True
        for item in value.values():
            if isinstance(item, (dict, list)):
                _mark_card_rules(item, unguardable)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                _mark_card_rules(item, unguardable)


# 설정 · 편의성 항목(화면의 세부 설정 키)과 그 힌트를 주는 카드
CONVENIENCE_RULES = {
    'CRS-AT-020': 'pandora_box',
    'CB01-AT-025': 'mujin_skip',
    'CB02-AT-002': 'providence_auto',
}

# 편의성 · 귀섬 연속 캐치로 이어서 캐치할 수 있는 카드(귀섬)
CATCH_CHAIN_CODES = {'RFS-AT-002'}


def _guard_result(card, position):
    key = {'상단': 'g_top', '중단': 'g_mid', '하단': 'g_bot'}.get(position)
    value = str((card or {}).get(key) or '') if key else ''
    if '회피' in value:
        return 'dodge'
    if '방어' in value:
        return 'guard'
    if '상쇄' in value:
        return 'clash'
    return 'hit'


def _broken_card_info(card):
    """브레이크 보충 결정에 붙일 브레이크된 카드 요약."""
    if not isinstance(card, dict):
        return None
    return {
        'instance_id': card.get('instance_id'),
        'code': card.get('code'),
        'name': card.get('name'),
    }


def _replenish_entry(entry):
    """보충 대기열 항목 → (owner, broken). 예전 상태의 owner 문자열도 받는다."""
    if isinstance(entry, dict):
        return entry.get('owner'), entry.get('broken')
    return entry, None


def _decision_source(continuation):
    """``{'ability_id', 'card_code'}`` of the effect that asked a decision."""
    continuation = continuation or {}
    item = continuation.get('item') if isinstance(continuation.get('item'), dict) else {}
    context = continuation.get('context') or item.get('context') or {}
    if not isinstance(context, dict):
        context = {}
    ability_id = (item.get('ability') or {}).get('id') or context.get('ability_id')
    card_code = (
        item.get('card_code')
        or (context.get('source_card') or {}).get('code')
        or context.get('source_card_code')
    )
    source = {}
    if ability_id:
        source['ability_id'] = str(ability_id)
    if card_code:
        source['card_code'] = str(card_code)
    return source


def _fp_value(value):
    text = str(value or '').strip()
    if text.lstrip('+-').isdigit():
        return int(text)
    return 0



def _source_card_payload(context):
    """HP·FP 변화 이벤트에 원인 카드를 붙인다(대전 화면이 그 카드 자리에서 숫자를 띄운다)."""
    instance_id = (context or {}).get('source_card_instance_id')
    return {'source_card_instance_id': instance_id} if instance_id else {}

class AutomaticGameEngine:
    """Ruleset-pinned automatic simulator engine."""

    def __init__(self, state, ruleset, *, version=1, now=None, events=None, seed='', share_history=False):
        # ``share_history``: 수읽기처럼 쓰고 버릴 엔진(fastcopy.scratch_copy)
        self.state = scratch_copy(state) if share_history else fast_deepcopy(state or {})
        # Published cached rulesets are immutable snapshots. Ad-hoc rulesets
        # remain defensively copied because tests/editors may mutate them.
        self.ruleset = (
            ruleset
            if getattr(ruleset, '_automatic_immutable_ruleset', False)
            else fast_deepcopy(ruleset or {})
        )
        self.version = int(version or 1)
        self.now = _as_datetime(now) or _utc_now()
        self.events = fast_deepcopy(events or [])
        self.seed = str(self.state.get('random_seed') or seed or 'lumen-automatic')
        # 서든 데스의 패·사이드 덱을 플레이어가 준비 화면에서 고르는 대전(battlelog/sudden_death.py)만 켠다.
        # 끄면(수읽기·학습·검수) 엔진이 바로 덱을 나눠 서든 데스를 시작한다.
        self.sudden_death_by_players = False
        self._ensure_state()
        self.resolver = EffectResolver(self)

    @classmethod
    def initialize(
        cls, base_state, ruleset, *, now=None, seed='', settings=None,
        run_startup=True,
    ):
        """Turn the existing simulator zones/HP/FP payload into automatic state."""
        state = fast_deepcopy(base_state or {})
        state['turn'] = max(1, _number(state.get('turn'), 1))
        state['phase'] = 'lumen'
        first = state.get('priority_player')
        if first not in PLAYER_SIDES:
            digest = hashlib.sha256(str(seed or 'lumen-automatic').encode()).digest()
            first = PLAYER_SIDES[digest[0] % 2]
        state['priority_player'] = first
        state['random_seed'] = str(seed or 'lumen-automatic')
        state['engine'] = cls._initial_engine_state(state.get('players') or {}, settings)
        engine = cls(state, ruleset, version=1, now=now, seed=seed)
        engine._reconcile_trait_states()
        engine._replenish_token_supplies()
        if run_startup:
            engine._emit_setup_completed()
            engine.emit('automatic_game_started', 'system', {
                'ruleset_version': ruleset.get('version') or ruleset.get('content_hash'),
                'priority_player': first,
            })
            if (settings or {}).get('opening_review'):
                # Both players inspect each other's revealed opening hand
                # before any game-start effect (e.g. a hand selection) runs.
                engine.engine_state['startup_stage'] = 'opening_review'
                engine.engine_state['opening_review'] = {'confirmed': []}
                engine.emit('opening_review_started', 'system', {})
            else:
                engine._fire('game_start', {'turn': 1})
            engine._continue()
        else:
            # Scenario sessions import a board which already represents the
            # result of setup/game-start timings. Replaying those timings
            # would mutate the deliberately arranged HP, counters and zones.
            engine.engine_state.pop('startup_stage', None)
        return engine

    def _emit_setup_completed(self):
        """시작 배치를 기록한다. 최종 시작 패는 서로에게 공개된다."""
        self.emit('setup_completed', 'system', {
            side: {
                'character': [card.get('character_id') for card in self._zone(side, 'character')],
                'passives': [card.get('code') for card in self._zone(side, 'passive')],
                'ultimate': [card.get('code') for card in self._zone(side, 'ultimate')],
                # The rulebook requires the final five-card hand to be shown
                # after exchange; the live zone becomes private immediately.
                'revealed_hand': [card.get('code') for card in self._zone(side, 'hand')],
                # 기록 창이 카드 그림·이름을 보여 줄 수 있게(공개된 최종 손패)
                'revealed_hand_cards': [
                    {key: card.get(key) for key in ('card_id', 'code', 'name')}
                    for card in self._zone(side, 'hand')
                ],
                'list': [card.get('code') for card in self._zone(side, 'list')],
            }
            for side in PLAYER_SIDES
        })

    @staticmethod
    def _initial_engine_state(players, settings):
        """새 게임(서든 데스 포함)을 시작할 때의 엔진 상태."""
        return {
            'schema_version': ENGINE_SCHEMA_VERSION,
            'status': 'running',
            'step': 'phase_actions',
            'phase_passes': [],
            'ready_cards': {},
            'resolution_queue': [],
            'resolution_order_groups': {},
            'deferred_effects': [],
            'domain_queue': [],
            'resolution_steps': 0,
            'modifiers': [],
            'replacements': [],
            'shields': {side: [] for side in PLAYER_SIDES},
            'scheduled': [],
            'state_expirations': [],
            'usage': {},
            'card_use_history': [],
            'ability_resolution_history': [],
            'battle_result_history': [],
            'turn_damage_received': {side: 0 for side in PLAYER_SIDES},
            'effect_damage_counts': {},
            'skip_phases': {},
            'no_response': {side: 0 for side in PLAYER_SIDES},
            'hand_adjustment_queue': [],
            'deferred_hand_adjustments': [],
            'pending_decision': None,
            'clock': None,
            'rewind_request': None,
            'pipeline': None,
            'battle': {},
            'combo': None,
            'catch': None,
            'winner': None,
            'reason': '',
            'settings': fast_deepcopy(settings or {}),
            'initial_passive_states': {
                side: fast_deepcopy((players.get(side) or {}).get('passive_state') or {})
                for side in PLAYER_SIDES
            },
            'command_count': 0,
            'random_counter': 0,
            'id_counter': 0,
            # Game-start, turn-start, and the first Lumen phase are distinct
            # timing windows.  Keep the latter two behind this small startup
            # pipeline so a choice in an earlier window cannot cause a later
            # trigger to be collected against stale state.
            'startup_stage': 'after_game_start',
        }

    def _ensure_state(self):
        self.state.setdefault('players', {})
        for side in PLAYER_SIDES:
            player = self.state['players'].setdefault(side, {})
            player['hp'] = _number(player.get('hp'))
            player['fp'] = _number(player.get('fp'))
            player.setdefault('passive_state', {})
            self._normalize_passive_state_keys(player['passive_state'])
            zones = player.setdefault('zones', {})
            for zone in ('character', 'passive', 'battle', 'list', 'hand', 'side', 'break', 'lumen', 'ultimate'):
                zones.setdefault(zone, [])
                for card in zones[zone]:
                    released_card = (
                        (self.ruleset.get('cards') or {}).get(str(card.get('code') or '')) or {}
                    )
                    definition = (
                        released_card.get('effect_definition') or {}
                    )
                    if definition.get('token_key'):
                        card['token_key'] = definition['token_key']
                    if definition.get('token_usage'):
                        card['token_usage'] = fast_deepcopy(
                            definition['token_usage']
                        )
                    self._apply_card_form(card, zone, definition=definition)
                    character_id = card.get('character_id', released_card.get('character_id'))
                    released_character = (
                        (self.ruleset.get('characters') or {}).get(str(character_id)) or {}
                    )
                    if released_character.get('key'):
                        card['character_key'] = released_character['key']
        self._normalize_passive_zone_cards()
        for side in PLAYER_SIDES:
            for cards in (self.state['players'][side].get('zones') or {}).values():
                for card in cards:
                    self._apply_owner_deck_rules(card)
        engine = self.state.setdefault('engine', {})
        defaults = {
            'schema_version': ENGINE_SCHEMA_VERSION,
            'status': 'running',
            'step': 'phase_actions',
            'phase_passes': [],
            'ready_cards': {},
            'resolution_queue': [],
            'resolution_order_groups': {},
            'deferred_effects': [],
            'domain_queue': [],
            'resolution_steps': 0,
            'modifiers': [],
            'replacements': [],
            'shields': {side: [] for side in PLAYER_SIDES},
            'scheduled': [],
            'state_expirations': [],
            'usage': {},
            'card_use_history': [],
            'ability_resolution_history': [],
            'battle_result_history': [],
            'turn_damage_received': {side: 0 for side in PLAYER_SIDES},
            'effect_damage_counts': {},
            'skip_phases': {},
            'no_response': {side: 0 for side in PLAYER_SIDES},
            'hand_adjustment_queue': [],
            'deferred_hand_adjustments': [],
            'pending_decision': None,
            'clock': None,
            'rewind_request': None,
            'pipeline': None,
            'battle': {},
            'combo': None,
            'catch': None,
            'winner': None,
            'reason': '',
            'settings': {},
            # Older automatic documents did not persist the initial passive
            # snapshot. Their current state is the safest recovery baseline.
            'initial_passive_states': {
                side: fast_deepcopy((self.state['players'].get(side) or {}).get('passive_state') or {})
                for side in PLAYER_SIDES
            },
            'command_count': 0,
            'random_counter': 0,
            'id_counter': 0,
        }
        for key, value in defaults.items():
            engine.setdefault(key, fast_deepcopy(value))
        for passive_state in (engine.get('initial_passive_states') or {}).values():
            self._normalize_passive_state_keys(passive_state)
        for side in PLAYER_SIDES:
            engine['shields'].setdefault(side, [])
            engine['turn_damage_received'].setdefault(side, 0)
        if self.state.get('priority_player') not in PLAYER_SIDES:
            self.state['priority_player'] = 'p1'

    @staticmethod
    def _normalize_passive_state_keys(passive_state):
        if not isinstance(passive_state, dict):
            return
        for legacy_key, canonical_key in PASSIVE_STATE_KEY_ALIASES.items():
            legacy = passive_state.pop(legacy_key, None)
            if not isinstance(legacy, dict):
                continue
            # The calculator's counter control stores the number as ``value``
            # (passive {key, value}); the engine counts with ``count``.  Every
            # aliased key is a counter, so a numeric value is the count.
            value = legacy.get('value')
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                legacy = {key: item for key, item in legacy.items() if key != 'value'}
                legacy['count'] = max(0, int(value))
            current = passive_state.get(canonical_key)
            if not isinstance(current, dict):
                passive_state[canonical_key] = legacy
                continue
            # A manual setup can contain both representations: the character
            # initializer owns the canonical entry while the calculator UI
            # writes the legacy key. In that case the legacy entry is the
            # latest user-arranged value, so merge all of its runtime fields
            # (count/value/note as well as label) into the canonical state.
            current.update(fast_deepcopy(legacy))

    @property
    def engine_state(self):
        return self.state['engine']

    def _normalize_passive_zone_cards(self):
        """Keep PS/Trait cards in their owner's public Passive Zone."""
        relocated = {side: [] for side in PLAYER_SIDES}
        for container_side in PLAYER_SIDES:
            zones = self.state['players'][container_side]['zones']
            for zone_name, cards in zones.items():
                retained = []
                for card in cards:
                    if is_passive_card(card):
                        owner = (
                            card.get('owner')
                            if card.get('owner') in PLAYER_SIDES
                            else container_side
                        )
                        card['owner'] = owner
                        normalize_passive_card(card)
                        if zone_name == 'passive' and owner == container_side:
                            retained.append(card)
                        else:
                            relocated[owner].append(card)
                    else:
                        retained.append(card)
                zones[zone_name] = retained
        for side in PLAYER_SIDES:
            passive_zone = self.state['players'][side]['zones']['passive']
            for card in passive_zone:
                normalize_passive_card(card)
            known_ids = {
                str(card.get('instance_id')) for card in passive_zone
                if card.get('instance_id')
            }
            for card in relocated[side]:
                instance_id = str(card.get('instance_id') or '')
                if instance_id and instance_id in known_ids:
                    continue
                passive_zone.append(card)
                if instance_id:
                    known_ids.add(instance_id)

    @property
    def is_waiting(self):
        clock = self.engine_state.get('clock') or {}
        return bool(
            self.engine_state.get('pending_decision')
            or clock.get('paused')
            or self.engine_state.get('rewind_request')
            or self.engine_state.get('sudden_death_setup')
        )

    def emit(self, event_type, actor, payload=None, *, visibility='public'):
        event = {
            'id': self._next_id('event'),
            'type': str(event_type),
            'actor': actor,
            'payload': fast_deepcopy(payload or {}),
            'visibility': visibility,
            'created_at': self.now.isoformat(),
        }
        self.events.append(event)
        if event['type'] in RESEARCH_SNAPSHOT_EVENTS and (
            (self.engine_state.get('settings') or {}).get('combo_research')
        ):
            if actor in PLAYER_SIDES:
                self._record_research_snapshot(event['id'], actor)
            else:
                # 판정(battle_judged): 콤보·캐치를 열 수 있는 양쪽을 모두 남긴다(판정 효과 전 상태).
                for side in PLAYER_SIDES:
                    self._record_research_snapshot(f"{event['id']}:{side}", side)
        if event['type'] in DEFENSE_OVER_RESET_EVENTS:
            battle = self.engine_state.get('battle')
            if (
                isinstance(battle, dict) and 'defense_over_activity' in battle
                and self._breaks_defense_over(event, battle)
            ):
                battle['defense_over_activity'] = True
        return event

    def _research_counter_max(self, side):
        """그 플레이어 카드·캐릭터 효과가 카운터를 늘릴 때 정한 최대치(``max``). 키마다 가장 큰 값."""
        cards = self.ruleset.get('cards') or {}
        player = self.state['players'][side]
        sources = [
            (cards.get(str(card.get('code') or '')) or {}).get('effect_definition') or {}
            for zone_cards in (player.get('zones') or {}).values() for card in zone_cards or []
            if isinstance(card, dict)
        ]
        character_id = (player.get('character') or {}).get('id')
        sources.append((self.ruleset.get('characters') or {}).get(str(character_id)) or {})
        found = {}
        stack = list(sources)
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                if item.get('op') in ('change_counter', 'set_counter') and item.get('counter') and isinstance(item.get('max'), int):
                    key = str(item['counter'])
                    found[key] = max(found.get(key, 0), item['max'])
                stack.extend(value for value in item.values() if isinstance(value, (dict, list)))
        return found

    def _record_research_snapshot(self, event_id, side):
        """콤보 루트 연구(훈련장, ``battlelog/combo_research.py``): 판정·캐치·콤보 시작 때 그 플레이어의 상태를 남긴다.

        HP·FP·카운터·토큰·상태와 카드마다 놓인 영역이다. 엔진 내부 상태라 화면으로는 보내지 않는다.
        """
        player = self.state['players'][side]
        copied = {'players': {side: fast_deepcopy(player)}}
        project_player_state_tokens(copied)
        passive_state = copied['players'][side].get('passive_state') or {}
        for key, sources in ((self.engine_state.get('continuous_states') or {}).get(side) or {}).items():
            if sources:
                existing = passive_state.get(key) if isinstance(passive_state.get(key), dict) else {}
                passive_state[key] = {**existing, 'value': True, 'label': existing.get('label') or key}
        zones = player.get('zones') or {}
        snapshots = self.engine_state.setdefault('research_snapshots', {})
        snapshots[event_id] = {
            'side': side,
            'hp': player.get('hp'),
            'fp': player.get('fp'),
            'initial_hp': player.get('initial_hp'),
            'passive_state': passive_state,
            'counter_max': self._research_counter_max(side),
            'zones': {
                str(card.get('instance_id')): zone
                for zone, cards in zones.items() for card in cards or []
                if isinstance(card, dict) and card.get('instance_id')
            },
            'battle': [
                str(card.get('instance_id')) for card in zones.get('battle') or []
                if isinstance(card, dict) and card.get('instance_id') and not card.get('attached_to')
            ],
        }
        while len(snapshots) > RESEARCH_SNAPSHOT_LIMIT:
            snapshots.pop(next(iter(snapshots)))

    def _next_id(self, kind):
        counter = _number(self.engine_state.get('id_counter'))
        self.engine_state['id_counter'] = counter + 1
        return hashlib.sha256(f'{self.seed}:{kind}:{counter}'.encode()).hexdigest()[:32]

    # ------------------------------------------------------------------
    # Legal actions and command dispatch

    def _action(self, action_type, *, label='', payload=None, **extra):
        core = {'type': action_type, 'payload': fast_deepcopy(payload or {})}
        encoded = json.dumps(
            {'state': self._action_revision(), **core},
            ensure_ascii=False,
            sort_keys=True,
            separators=(',', ':'),
        )
        action = {
            'action_id': hashlib.sha256(encoded.encode()).hexdigest()[:32],
            'type': action_type,
            'label': label or action_type,
            **core,
        }
        action.update(extra)
        return action

    def _action_revision(self):
        engine = self.engine_state
        return {
            'turn': self.state.get('turn'),
            'phase': self.state.get('phase'),
            'step': engine.get('step'),
            'decision': (engine.get('pending_decision') or {}).get('id'),
        }

    def legal_actions(self, role, *, exists_only=False):
        """좌석의 합법 행동.

        ``exists_only``: 행동이 있는지(어떤 종류가 있는지)만 볼 때. 콤보 제시는 첫 2장
        조합을 찾으면 그것만 돌려준다. 목록 자체를 화면에 보내는 곳에서는 쓰지 않는다.
        """
        if role not in PLAYER_SIDES or self.engine_state.get('status') != 'running':
            return []
        if self.engine_state.get('sudden_death_setup'):
            return []
        self._refresh_continuous_rules()
        engine = self.engine_state
        actions = []
        rewind = engine.get('rewind_request')
        if rewind:
            if rewind.get('requested_by') != role:
                actions.extend([
                    self._action('answer_rewind', label='되감기 수락', payload={'accept': True}),
                    self._action('answer_rewind', label='되감기 거절', payload={'accept': False}),
                ])
            return actions
        clock = engine.get('clock') or {}
        if clock.get('paused'):
            actions.append(self._action('resume_clock', label='타이머 재개'))
            return actions
        if engine.get('startup_stage') == 'opening_review':
            confirmed = (engine.get('opening_review') or {}).get('confirmed') or []
            if role not in confirmed:
                actions.append(self._action(
                    'confirm_opening_review', label='상대 시작 패 확인 완료',
                ))
            return actions
        decision = engine.get('pending_decision')
        if decision:
            if decision.get('owner') == role:
                actions.append(self._action(
                    'submit_decision',
                    label=decision.get('prompt') or '선택 확정',
                    payload={'decision_id': decision.get('id')},
                    options=self._decision_options_for(role, decision),
                    minimum=decision.get('minimum', 1),
                    maximum=decision.get('maximum', 1),
                ))
            elif clock.get('owner') == decision.get('owner'):
                actions.append(self._action('pause_clock', label='선택 타이머 일시정지'))
            return actions

        phase = self.state.get('phase')
        step = engine.get('step')
        if phase == 'ready' and step == 'ready_actions':
            ready = engine.get('ready_cards') or {}
            forced_first = engine.get('forced_ready_first')
            if forced_first in PLAYER_SIDES and forced_first not in ready and role != forced_first:
                return actions
            if role not in ready:
                ready_cards = [card for card in self._zone(role, 'hand') if self._legal_ready_card(card)]
                forced_id = (engine.get('forced_ready_cards') or {}).get(role)
                if forced_id:
                    ready_cards = [
                        card for card in ready_cards
                        if card.get('instance_id') == forced_id
                    ]
                for card in ready_cards:
                    actions.append(self._action(
                        'ready_card', label=card.get('name') or '카드 레디',
                        payload={'card_instance_id': card.get('instance_id')},
                        card=self._public_action_card(card),
                    ))
                if not ready_cards:
                    actions.append(self._action('declare_no_response', label='사용 가능한 카드 없음'))
            if clock.get('owner') and clock.get('owner') != role:
                actions.append(self._action('pause_clock', label='레디 타이머 일시정지'))
        elif phase in {'lumen', 'recovery'} and step == 'phase_actions':
            if role not in (engine.get('phase_passes') or []):
                actions.append(self._action('pass_phase', label='페이즈 종료'))
        elif phase == 'get' and step == 'get_actions':
            if role == engine.get('current_actor'):
                if role in (engine.get('forced_get_designators') or {}):
                    return actions
                for card in self._zone(role, 'list'):
                    if (
                        not _is_special(card)
                        and not self._hand_move_blocked(card)
                        and not self._rule_blocked('get_card', role, card)
                    ):
                        actions.append(self._action(
                            'select_get_card', label=card.get('name') or '카드 획득',
                            payload={'card_instance_id': card.get('instance_id')},
                            card=self._public_action_card(card),
                        ))
                for card in self._zone(role, 'ultimate'):
                    if _is_special(card) or self._rule_blocked('get_card', role, card):
                        continue
                    actions.append(self._action(
                        'select_ultimate', label=card.get('name') or '얼티밋 획득',
                        payload={'card_instance_id': card.get('instance_id')},
                        card=self._public_action_card(card),
                    ))
                # Comprehensive rules 4.5.3: only a player whose hand has
                # reached the hand limit may skip the get action. With nothing
                # to take (4.5.5) the phase still has to be able to end.
                gettable = any(item['type'] in {'select_get_card', 'select_ultimate'} for item in actions)
                limit = self._current_hand_limit(role)
                if not gettable or limit is None or len(self._zone(role, 'hand')) >= limit:
                    actions.append(self._action('pass_phase', label='획득하지 않음'))
        elif phase == 'battle' and step == 'combo':
            combo = engine.get('combo') or {}
            if combo.get('owner') == role and not combo.get('proposal_submitted'):
                combo_actions = self._without_redundant_speed_ignore(self._combo_actions(
                    role, combo, staged=True,
                    # 첫 카드를 고른 뒤에는 그 카드와 맞는 조합만 행동이 된다.
                    first_pair_only=(
                        exists_only and not combo.get('initial_selection')
                    ),
                ))
                self._annotate_combo_hand_cost(role, combo_actions)
                actions.extend(combo_actions)
                # 8.3.1: 1콤보 뒤에는 2·3콤보 쌍을 제시하지 않고 콤보 타임을
                # 끝낼 수 있다. 쌍은 함께 제시하므로 2콤보 한 장만 쓰고 끝내는
                # 일은 없다(Q-AUTO 피의 만찬 답변). 다음 콤보를 강제하는 효과가
                # 있으면 끝낼 수 없다.
                if not (
                    combo_actions
                    and self._required_combo_followup_rules(
                        role, combo, strict_only=True,
                    )
                ):
                    actions.append(self._action('end_combo', label='콤보 종료'))
        elif phase == 'battle' and step == 'catch':
            catch = engine.get('catch') or {}
            if catch.get('owner') == role:
                random_pick = bool(catch.get('random_pick'))
                if random_pick and self._random_catch_candidates(role, catch):
                    # The card is drawn only after the player commits to the
                    # Catch, so the action carries no card (Q-AUTO-007).
                    actions.append(self._action(
                        'play_catch_card',
                        label='무작위 뒷면 카드로 캐치',
                        payload={'random_pick': True},
                    ))
                for option in (
                    [] if random_pick
                    else self._legal_catch_options(role, catch)
                ):
                    card = option['card']
                    optional_speed = option.get('optional_fixed_speed')
                    cost = option.get('counter_cost') or {}
                    suffix = ''
                    if optional_speed is not None:
                        suffix = f' ({optional_speed}속도'
                        if cost:
                            suffix += f'·{cost.get("counter")} {cost.get("amount")}개'
                        suffix += ')'
                    payload = {'card_instance_id': card.get('instance_id')}
                    if option.get('original_speed'):
                        payload['original_speed'] = True
                        suffix += ' (원래 속도)'
                    elif option.get('fixed_speed') is not None and optional_speed is None:
                        suffix += f" ({option['fixed_speed']}속도)"
                    choice_speed = (
                        option.get('fixed_speed')
                        if option.get('fixed_speed') is not None
                        else self.card_stat(card, 'frame', role, include_fp=False)
                    )
                    payload['choice_speed'] = choice_speed
                    if option.get('catch_rule_index') is not None:
                        payload['catch_rule_index'] = option['catch_rule_index']
                    actions.append(self._action(
                        'play_catch_card',
                        label=(card.get('name') or '캐치 사용') + suffix,
                        payload=payload,
                        card=self._private_action_card(card),
                        choice_speed=choice_speed,
                    ))
                exemption = (
                    None if random_pick
                    else self._catch_source_break_exemption(role, catch)
                )
                if exemption:
                    counter_key = exemption['counter']
                    for option in self._legal_catch_options(
                        role, catch, counter_exemptions={counter_key},
                    ):
                        card = option['card']
                        optional_speed = option.get('optional_fixed_speed')
                        suffix = ' (원본 브레이크'
                        if optional_speed is not None:
                            suffix += f'·{optional_speed}속도'
                        suffix += f'·{counter_key} 미소모)'
                        payload = {
                            'card_instance_id': card.get('instance_id'),
                            'source_break_counter_exemption': counter_key,
                        }
                        if option.get('original_speed'):
                            payload['original_speed'] = True
                        choice_speed = (
                            option.get('fixed_speed')
                            if option.get('fixed_speed') is not None
                            else self.card_stat(
                                card, 'frame', role, include_fp=False,
                            )
                        )
                        payload['choice_speed'] = choice_speed
                        if option.get('catch_rule_index') is not None:
                            payload['catch_rule_index'] = option['catch_rule_index']
                        actions.append(self._action(
                            'play_catch_card',
                            label=(card.get('name') or '캐치 사용') + suffix,
                            payload=payload,
                            card=self._private_action_card(card),
                            choice_speed=choice_speed,
                        ))
                actions.append(self._action('decline_catch', label='캐치 종료'))
        if not decision and not rewind:
            if (
                (engine.get('settings') or {}).get('rewind_enabled', False)
                and engine.get('last_rewindable_command_id')
            ):
                actions.append(self._action('request_rewind', label='직전 명령 되감기 요청'))
            actions.append(self._action('concede', label='기권'))
        return actions

    def list_legal_actions(self, role):
        """Stable AI-facing alias for the human legal-action contract."""
        return self.legal_actions(role)

    def player_actions(self, role):
        """사람 플레이어에게 보이는 행동: 합법 행동에 언제든 쓸 수 있는 기권을 더한다.

        ``legal_actions``는 선택·되감기·일시정지·시작 패 확인 중에는 기권을 내지 않는다(AI·제한 시간·
        검수가 그 목록을 그대로 쓴다). 사람은 그 사이에도 항복할 수 있어야 하므로 화면과 명령 접수만 이 목록을 쓴다.
        """
        actions = self.legal_actions(role)
        if self.engine_state.get('sudden_death_setup'):
            return actions
        if (
            role in PLAYER_SIDES and self.engine_state.get('status') == 'running'
            and not any(action.get('type') == 'concede' for action in actions)
        ):
            actions = [*actions, self._action('concede', label='기권')]
        return actions

    def submit_action(self, role, action_id, selections=None, *, command_id=''):
        if role not in PLAYER_SIDES:
            raise IllegalAction('플레이어 역할만 명령을 실행할 수 있습니다.')
        legal = {action['action_id']: action for action in self.player_actions(role)}
        action = legal.get(str(action_id or ''))
        if not action:
            raise IllegalAction('현재 합법 행동이 아니거나 만료된 action_id입니다.')
        selections = fast_deepcopy(selections or {})
        self.engine_state['command_count'] = _number(self.engine_state.get('command_count')) + 1
        self.engine_state['resolution_steps'] = 0
        self.emit('command', role, {
            'command_id': str(command_id or ''),
            'action_type': action['type'],
        })
        if action['type'] not in ACTION_CLOCK_SYSTEM_TYPES | COMBO_STAGING_TYPES:
            clock = self.engine_state.get('clock') or {}
            if clock.get('kind') == 'action' and not clock.get('paused'):
                self._clear_clock()
        if action['type'] not in ACTION_CLOCK_SYSTEM_TYPES | {'submit_decision'}:
            # 직접 다른 행동을 하면 이어서 캐치하기는 그만둔다.
            self.engine_state.pop('catch_chain', None)
        if action['type'] == 'play_catch_card' and selections.get('catch_chain'):
            self._begin_catch_chain(role, action, selections['catch_chain'])
        self._dispatch(role, action, selections)
        self._continue()
        return self.state, self.events

    def _dispatch(self, role, action, selections):
        action_type = action['type']
        payload = action.get('payload') or {}
        if action_type == 'pass_phase':
            self._pass_phase(role)
        elif action_type == 'ready_card':
            self._ready_card(role, payload['card_instance_id'])
        elif action_type == 'declare_no_response':
            self._declare_no_response(role)
        elif action_type in {'select_get_card', 'select_ultimate'}:
            self._get_card(role, payload['card_instance_id'])
        elif action_type == 'submit_decision':
            decision = self.engine_state.get('pending_decision') or {}
            selected = [str(item) for item in selections.get('selected') or []]
            hidden_ids = set((decision.get('hidden_options') or {}).values())
            if any(item in hidden_ids for item in selected):
                # 뒷면 카드는 화면에 보인 익명 선택지로만 고를 수 있다.
                raise IllegalAction('유효하지 않은 선택 대상입니다.')
            if selections.get('mute_turn'):
                self._mute_effect_for_turn(role, payload['decision_id'], selected)
                return
            self._submit_decision(
                role, payload['decision_id'], self._decision_real_ids(decision, selected),
            )
        elif action_type == 'confirm_opening_review':
            self._confirm_opening_review(role)
        elif action_type == 'select_combo_first':
            combo = self.engine_state.get('combo') or {}
            if combo.get('owner') != role or combo.get('used'):
                raise IllegalAction('첫 콤보 카드를 선택할 수 있는 시점이 아닙니다.')
            combo['initial_selection'] = {
                'card_instance_id': payload.get('card_instance_id'),
                'combo_speed': payload.get('combo_speed'),
                'ignore_damage_penalty': bool(payload.get('ignore_damage_penalty')),
                'ignore_speed': bool(payload.get('ignore_speed')),
            }
            # 첫 카드 목록은 이어질 카드를 시뮬레이션하지 않고 제시하기도 한다. 고른 첫 카드
            # 하나만 확인해, 이을 카드가 없으면 선택을 되돌리고 목록에서 뺀다.
            if not self._combo_actions(role, combo, staged=True, first_pair_only=True):
                selection = combo.pop('initial_selection')
                combo.setdefault('dead_first_keys', []).append([
                    selection['card_instance_id'],
                    _number(selection['combo_speed']),
                    selection['ignore_damage_penalty'],
                    selection['ignore_speed'],
                ])
                self.emit('combo_first_unavailable', role, fast_deepcopy(selection))
            else:
                self.emit('combo_first_selected', role, fast_deepcopy(combo['initial_selection']))
        elif action_type == 'cancel_combo_first':
            combo = self.engine_state.get('combo') or {}
            if combo.get('owner') != role or not combo.get('initial_selection'):
                raise IllegalAction('취소할 첫 콤보 선택이 없습니다.')
            combo.pop('initial_selection', None)
            self.emit('combo_first_selection_cancelled', role, {})
        elif action_type == 'select_combo_followup':
            proposal = payload.get('proposal') or {}
            card_ids = proposal.get('card_instance_ids') or []
            combo_speeds = proposal.get('combo_speeds') or []
            ignore_damage_penalty = proposal.get('ignore_damage_penalty') or [False] * len(card_ids)
            ignore_speed = proposal.get('ignore_speed') or [False] * len(card_ids)
            play = {
                'card_ids': list(card_ids), 'combo_speeds': list(combo_speeds),
                'ignore_damage_penalty': list(ignore_damage_penalty), 'ignore_speed': list(ignore_speed),
            }
            if proposal.get('link_grant'):
                applied = self._apply_combo_link_grant(role, proposal['link_grant'], play=play)
                if applied == 'pending':
                    # 효과 처리 중 선택(예: 홍련의 루비에트 「브레이크될 때마다」)을 기다린다.
                    # 선택이 끝나면 _resume_combo_link가 콤보를 잇는다.
                    return
                if not applied:
                    # 효과가 실패하면(브레이크가 막힘) 그 3콤보는 이을 수 없다. 첫 카드 선택은
                    # 그대로 두고 다시 고르게 한다.
                    return
            self._play_combo(
                role, play['card_ids'], play['combo_speeds'],
                play['ignore_damage_penalty'], play['ignore_speed'],
            )
        elif action_type in {'play_combo_sequence', 'play_combo_pair', 'play_combo_card'}:
            card_ids = payload.get('card_instance_ids') or [payload.get('card_instance_id')]
            combo_speeds = payload.get('combo_speeds') or [payload.get('combo_speed')]
            ignore_damage_penalty = payload.get('ignore_damage_penalty') or [False] * len(card_ids)
            ignore_speed = payload.get('ignore_speed') or [False] * len(card_ids)
            play = {
                'card_ids': [item for item in card_ids if item],
                'combo_speeds': [item for item in combo_speeds if item is not None],
                'ignore_damage_penalty': list(ignore_damage_penalty),
                'ignore_speed': list(ignore_speed),
            }
            if payload.get('link_grant') and self._apply_combo_link_grant(
                role, payload['link_grant'], play=play,
            ) is not True:
                # 선택을 기다리는 중이면 _resume_combo_link가 잇고, 효과가 실패했으면
                # (브레이크가 막힘) 그 카드는 이을 수 없다. 다시 고르게 한다.
                return
            self._play_combo(
                role, play['card_ids'], play['combo_speeds'],
                play['ignore_damage_penalty'], play['ignore_speed'],
            )
        elif action_type == 'end_combo':
            self.end_combo()
        elif action_type == 'play_catch_card' and payload.get('random_pick'):
            self._play_random_catch(role)
        elif action_type == 'play_catch_card':
            self._play_catch(
                role, payload['card_instance_id'],
                catch_rule_index=payload.get('catch_rule_index'),
                original_speed=bool(payload.get('original_speed')),
                source_break_counter_exemption=payload.get(
                    'source_break_counter_exemption',
                ),
            )
        elif action_type == 'decline_catch':
            self.end_catch()
        elif action_type == 'pause_clock':
            self._pause_clock(role, str(selections.get('reason') or '').strip())
        elif action_type == 'resume_clock':
            self._resume_clock(role)
        elif action_type == 'request_rewind':
            if not (self.engine_state.get('settings') or {}).get('rewind_enabled', False):
                raise IllegalAction('이 자동 대전에서는 되감기를 사용하지 않습니다.')
            self._request_rewind(role)
        elif action_type == 'answer_rewind':
            self._answer_rewind(role, bool(payload.get('accept')))
        elif action_type == 'concede':
            # 선택·되감기 요청 중에도 항복할 수 있다(player_actions). 남은 요청은 함께 닫는다.
            self.engine_state['rewind_request'] = None
            self._finish(opponent(role), 'concede')
        else:
            raise IllegalAction('지원하지 않는 자동 행동입니다.')

    # ------------------------------------------------------------------
    # Phase machine and battle pipeline

    def _continue(self):
        try:
            self._continue_steps()
            while self._advance_catch_chain():
                self._continue_steps()
        finally:
            self._sync_action_clock()

    def _begin_catch_chain(self, role, action, request):
        """편의성 · 귀섬 연속 캐치: 고른 장수만큼 루멘 존의 같은 카드로 이어서 캐치한다.

        ``request``는 ``{'count': 장수, 'auto': [대신 답할 편의성 항목]}``. 규칙은 한 장씩 캐치할 때와
        같다. 첫 장은 이 명령이 그대로 내고, 나머지는 _advance_catch_chain이 낸다.
        """
        payload = action.get('payload') or {}
        card_id = payload.get('card_instance_id')
        lumen = self.state['players'][role]['zones'].get('lumen') or []
        card = next((item for item in lumen if item.get('instance_id') == card_id), None)
        if (
            not isinstance(request, dict) or not card
            or card.get('code') not in CATCH_CHAIN_CODES
            or payload.get('original_speed') or payload.get('source_break_counter_exemption')
        ):
            return
        available = sum(1 for item in lumen if item.get('code') == card['code'])
        try:
            count = min(int(request.get('count') or 0), available)
        except (TypeError, ValueError):
            return
        if count < 2:
            return
        auto = request.get('auto')
        self.engine_state['catch_chain'] = {
            'owner': role, 'code': card['code'], 'left': count - 1,
            'auto': [
                rule for rule in CONVENIENCE_RULES.values()
                if isinstance(auto, list) and rule in auto
            ],
        }
        self.emit('catch_chain_started', role, {'card_code': card['code'], 'count': count})

    def _advance_catch_chain(self):
        """이어서 캐치하기를 한 걸음 진행한다. 진행했으면 True.

        편의성이 답을 정해 둔 선택은 대신 답하고, 누군가 직접 골라야 할
        선택이 생기면 기다렸다가 그 답 뒤에 남은 장수를 이어 간다. 더 캐치할 수 없으면 끝난다.
        """
        chain = self.engine_state.get('catch_chain')
        if not chain:
            return False
        role = chain['owner']
        if self.engine_state.get('status') == 'running':
            decision = self.engine_state.get('pending_decision')
            if decision:
                rule = CONVENIENCE_RULES.get((decision.get('source') or {}).get('card_code'))
                choice = (
                    self._convenience_choice(decision)
                    if decision.get('owner') == role and rule in chain['auto'] else None
                )
                if not choice:
                    return False
                self._submit_decision(role, decision['id'], [choice])
                return True
            if self.is_waiting:
                return False
            if chain['left'] > 0 and self.engine_state.get('step') == 'catch':
                lumen = {
                    card.get('instance_id')
                    for card in self.state['players'][role]['zones'].get('lumen') or []
                    if card.get('code') == chain['code']
                }
                action = next((
                    action for action in self.legal_actions(role)
                    if action['type'] == 'play_catch_card'
                    and action['payload'].get('card_instance_id') in lumen
                    and not action['payload'].get('original_speed')
                    and not action['payload'].get('source_break_counter_exemption')
                ), None)
                if action:
                    chain['left'] -= 1
                    self._dispatch(role, action, {})
                    return True
        self.engine_state.pop('catch_chain', None)
        return False

    def _action_window_owners(self):
        """레디가 아닌, 플레이어의 행동을 기다리는 창과 그 플레이어들."""
        engine = self.engine_state
        if (
            engine.get('status') != 'running'
            or engine.get('pending_decision')
            or engine.get('rewind_request')
        ):
            return None, []
        if engine.get('startup_stage') == 'opening_review':
            confirmed = (engine.get('opening_review') or {}).get('confirmed') or []
            return 'opening_review', [side for side in PLAYER_SIDES if side not in confirmed]
        phase = self.state.get('phase')
        step = engine.get('step')
        if phase in {'lumen', 'recovery'} and step == 'phase_actions':
            passed = engine.get('phase_passes') or []
            return 'phase', [side for side in PLAYER_SIDES if side not in passed]
        if phase == 'get' and step == 'get_actions':
            actor = engine.get('current_actor')
            if actor in PLAYER_SIDES and actor not in (engine.get('forced_get_designators') or {}):
                return 'get', [actor]
            return None, []
        if phase == 'battle' and step == 'combo':
            combo = engine.get('combo') or {}
            if combo.get('owner') in PLAYER_SIDES and not combo.get('proposal_submitted'):
                return 'combo', [combo['owner']]
            return None, []
        if phase == 'battle' and step == 'catch':
            catch = engine.get('catch') or {}
            if catch.get('owner') in PLAYER_SIDES:
                return 'catch', [catch['owner']]
        return None, []

    def _sync_action_clock(self):
        """레디가 아닌 모든 행동에 효과 처리 제한 시간을 건다(행동할 때마다 새로 센다. 콤보 첫 카드 놓기·되돌리기는 제외)."""
        clock = self.engine_state.get('clock') or {}
        if clock.get('paused'):
            return
        if clock.get('kind') in {'ready', 'rewind'}:
            return
        if clock.get('kind') == 'decision' and self.engine_state.get('pending_decision'):
            return
        window, owners = self._action_window_owners()
        if not owners or not any(
            self.legal_actions(side, exists_only=True) for side in owners
        ):
            if clock.get('kind') in {'action', 'decision'}:
                self._clear_clock()
            return
        owner = owners[0] if len(owners) == 1 else 'both'
        if clock.get('kind') == 'action' and clock.get('owner') == owner and clock.get('window') == window:
            return
        self._start_clock(
            'action', owner=owner,
            seconds=self._timeout_seconds(
                'effect_timeout_seconds', DEFAULT_EFFECT_CHOICE_SECONDS,
            ),
        )
        if self.engine_state.get('clock'):
            self.engine_state['clock']['window'] = window

    def _action_timeout(self):
        """행동 제한 시간이 지났다: 그 창을 끝내는 기본 행동을 대신 한다."""
        window, owners = self._action_window_owners()
        for role in owners:
            self.emit('action_timeout', role, {'window': window})
            if window == 'opening_review':
                self._confirm_opening_review(role)
            elif window == 'phase':
                self._pass_phase(role)
            elif window == 'get':
                types = {action['type']: action for action in self.legal_actions(role)}
                if 'pass_phase' in types:
                    self._finish_get_action(role, None)
                else:
                    pick = next(
                        (
                            action for action in self.legal_actions(role)
                            if action['type'] in {'select_get_card', 'select_ultimate'}
                        ),
                        None,
                    )
                    if pick:
                        self._get_card(role, pick['payload']['card_instance_id'])
                    else:
                        self._finish_get_action(role, None)
            elif window == 'combo':
                self.end_combo()
            elif window == 'catch':
                self.end_catch()

    def _state_check_codes(self):
        """state_check 유발 능력이 있는 카드 코드 → 활성 존(None이면 모든 존).

        룰셋은 엔진마다 고정이라 한 번만 센다.
        """
        cached = getattr(self, '_state_check_code_cache', None)
        shared = getattr(self.ruleset, '_automatic_immutable_ruleset', False)
        if cached is None and shared:
            cached = self._state_check_code_cache = getattr(self.ruleset, '_state_check_code_cache', None)
        if cached is None:
            cached = {}
            for code, entry in (self.ruleset.get('cards') or {}).items():
                for ability in ((entry or {}).get('effect_definition') or {}).get('abilities') or []:
                    trigger = (ability or {}).get('trigger') or {}
                    if 'state_check' not in (trigger.get('events') or [trigger.get('event')]):
                        continue
                    zones = ability.get('active_zones') or None
                    current = cached.get(str(code), set())
                    cached[str(code)] = None if zones is None or current is None else current | set(zones)
            self._state_check_code_cache = cached
            if shared:
                self.ruleset._state_check_code_cache = cached
        return cached

    def _fire_state_checks(self):
        """모든 유발 효과 해결이 끝난 시점의 상태 조건(무진의 브레이크 등)을 확인한다."""
        codes = self._state_check_codes()
        if not codes or not any(
            str(card.get('code') or '') in codes
            and (
                codes[str(card.get('code') or '')] is None
                or zone in codes[str(card.get('code') or '')]
            )
            for player in self.state['players'].values()
            for zone, cards in (player.get('zones') or {}).items()
            for card in cards
        ):
            return False
        if not self.resolver.collect('state_check', {}, depth=0):
            return False
        self.resolver.drain()
        return True

    def _continue_steps(self):
        state_checks = 0
        for _ in range(MAX_RESOLUTION_STEPS):
            if self.engine_state.get('status') == 'running' and self.engine_state.get('sudden_death_pending'):
                self._open_sudden_death()
            if self.engine_state.get('status') != 'running' or self.is_waiting:
                return
            self._replenish_token_supplies()
            hand_adjustments = self.engine_state.get(
                'hand_adjustment_queue',
            ) or []
            if hand_adjustments:
                side = hand_adjustments.pop(0)
                self._start_hand_limit_adjustment(side)
                if self.is_waiting:
                    return
                continue
            replenishments = self.engine_state.get('break_replenishment_queue') or []
            if replenishments:
                # 9.2.1: 대기 중인 브레이크 보충은 유발 효과 해결보다 먼저 처리한다.
                entry = replenishments.pop(0)
                self._start_break_replenishment(*_replenish_entry(entry))
                if self.is_waiting:
                    return
                continue
            if self.engine_state.get('resolution_queue'):
                if not self.resolver.drain():
                    return
                continue
            if self.engine_state.get('combo_link_pending') and self._resume_combo_link():
                continue
            # 유발 효과가 모두 끝났다: 상태 조건을 확인한다. 조건을 풀지 못하는 효과가
            # 같은 자리에서 되풀이되지 않게 한 번의 진행에서 횟수를 제한한다.
            if state_checks < 8 and self._fire_state_checks():
                state_checks += 1
                continue
            restarted_phase = self.engine_state.pop('phase_restart_pending_start', None)
            if restarted_phase in PHASES:
                self._refresh_continuous_rules()
                self._fire('phase_start', {
                    'phase': restarted_phase,
                    'restarted': True,
                })
                continue
            domain_queue = self.engine_state.get('domain_queue') or []
            if domain_queue:
                item = domain_queue.pop(0)
                if item.get('kind') == 'damage':
                    self._advance_damage(item)
                elif item.get('kind') == 'victory_check':
                    self._check_victory()
                elif item.get('kind') == 'play_resume':
                    play = item.get('play') or {}
                    role = item.get('role')
                    if play.get('kind') == 'ready':
                        self._ready_card(role, play.get('card_instance_id'), cost_paid=True)
                    elif play.get('kind') == 'combo':
                        self._start_combo_card(
                            role, play.get('card_ids') or [], play.get('combo_speeds') or [],
                            play.get('ignore_damage_penalty') or [],
                            play.get('ignore_speed') or [],
                            cost_paid_for=play.get('card_instance_id'),
                        )
                    elif play.get('kind') == 'catch':
                        self._play_catch(
                            role, play.get('card_instance_id'),
                            cost_paid=bool(play.get('cost_paid', True)),
                            catch_rule_index=play.get('catch_rule_index'),
                            original_speed=bool(play.get('original_speed')),
                            source_break_counter_exemption=play.get(
                                'source_break_counter_exemption',
                            ),
                            source_break_paid=bool(
                                play.get('source_break_paid'),
                            ),
                        )
                elif item.get('kind') == 'combo_speed_resume':
                    play = item.get('play') or {}
                    role = item.get('role')
                    self._start_combo_card(
                        role, play.get('card_ids') or [],
                        play.get('combo_speeds') or [],
                        play.get('ignore_damage_penalty') or [],
                        play.get('ignore_speed') or [],
                        cost_paid_for=play.get('cost_paid_for'),
                        speed_cost_paid_for=play.get(
                            'speed_cost_paid_for'
                        ),
                    )
                continue
            deferred = self.engine_state.get('deferred_effects') or []
            if deferred:
                item = deferred.pop(0)
                self.resolver.execute_effects(item.get('effects'), item.get('context') or {})
                continue
            pipeline = self.engine_state.get('pipeline')
            if pipeline:
                if not self._advance_pipeline(pipeline):
                    return
                continue
            if self._advance_startup_stage():
                continue
            if self._settle_replaced_get_action():
                continue
            if self._settle_fully_skipped_phase():
                continue
            if self._auto_advance_actionless_phase():
                continue
            if self._settle_unplayable_combo():
                continue
            return
        raise EngineError('자동 진행 단계 제한을 초과했습니다.')

    def _settle_unplayable_combo(self):
        """콤보 타임에 들어왔지만 낼 수 있는 행동이 없으면 콤보 타임을 끝낸다.

        콤보 타임 진입 시 효과(드리프트 컨버전)를 보고 들어왔다가 그 효과를
        발동하지 않으면 2·3콤보 조합이 없을 수 있다.
        """
        if self.state.get('phase') != 'battle' or self.engine_state.get('step') != 'combo':
            return False
        if self.engine_state.get('pending_decision') or self.engine_state.get('pipeline'):
            return False
        combo = self.engine_state.get('combo') or {}
        role = combo.get('owner')
        if (
            role not in PLAYER_SIDES or combo.get('proposal_submitted')
            or (combo.get('used') or [])
        ):
            return False
        # 콤보 종료(8.3.1)만 남았다면 이을 콤보가 없는 것이므로 바로 끝낸다.
        # 콤보 한 칸을 따로 떼어 보는 검수 시나리오는 예전처럼 열어 둔다.
        idle = {'concede', 'request_rewind'}
        if not (self._combo_review_isolation() and not combo.get('special')):
            idle.add('end_combo')
        if any(
            action.get('type') not in idle
            for action in self.legal_actions(role, exists_only=True)
        ):
            return False
        self._emit_unavailable_combo(combo)
        self.end_combo()
        return True

    def _confirm_opening_review(self, role):
        if self.engine_state.get('startup_stage') != 'opening_review':
            raise IllegalAction('시작 패를 확인하는 시점이 아닙니다.')
        review = self.engine_state.setdefault('opening_review', {'confirmed': []})
        confirmed = review.setdefault('confirmed', [])
        if role in confirmed:
            raise IllegalAction('이미 시작 패 확인을 마쳤습니다.')
        confirmed.append(role)
        self.emit('opening_review_confirmed', role, {})
        if all(side in confirmed for side in PLAYER_SIDES):
            self.engine_state.pop('opening_review', None)
            self.engine_state['startup_stage'] = 'after_game_start'
            self._fire('game_start', {'turn': 1})

    def _advance_startup_stage(self):
        """Open initial timing windows only after the previous one settles."""
        stage = self.engine_state.get('startup_stage')
        if stage == 'opening_review':
            return False
        if stage == 'after_game_start':
            self.engine_state['startup_stage'] = 'after_turn_start'
            self._fire('turn_start', {'turn': self.state.get('turn', 1)})
            return True
        if stage == 'after_turn_start':
            self.engine_state.pop('startup_stage', None)
            self._refresh_continuous_rules()
            self._fire('phase_start', {
                'phase': 'lumen', 'turn': self.state.get('turn', 1),
                'first_turn': True,
            })
            return True
        return False

    def _auto_advance_actionless_phase(self):
        settings = self.engine_state.get('settings') or {}
        if not settings.get('auto_advance_empty_phases', False):
            return False
        if self.engine_state.get('startup_stage') == 'opening_review':
            return False
        phase = self.state.get('phase')
        step = self.engine_state.get('step')
        if phase in {'lumen', 'recovery'} and step == 'phase_actions':
            self.emit('phase_auto_advanced', 'system', {
                'phase': phase, 'reason': 'no_player_action',
            })
            self._advance_phase()
            return True
        if phase != 'get' or step != 'get_actions':
            return False
        role = self.engine_state.get('current_actor')
        if role not in PLAYER_SIDES:
            return False
        if role in (self.engine_state.get('forced_get_designators') or {}):
            return False
        has_get = any(
            not _is_special(card)
            and not self._rule_blocked('get_card', role, card)
            for card in self._zone(role, 'list')
        ) or any(
            not self._rule_blocked('get_card', role, card)
            for card in self._zone(role, 'ultimate')
        )
        if has_get:
            return False
        self.emit('phase_auto_advanced', 'system', {
            'phase': phase, 'player': role, 'reason': 'no_get_action',
        })
        self._finish_get_action(role, None)
        return True

    def _pass_phase(self, role):
        phase = self.state.get('phase')
        if phase == 'get':
            if role != self.engine_state.get('current_actor'):
                raise IllegalAction('현재 우선권 플레이어의 Get 차례입니다.')
            self._finish_get_action(role, None)
            return
        passed = self.engine_state.setdefault('phase_passes', [])
        if role in passed:
            raise IllegalAction('이미 이 페이즈를 종료했습니다.')
        passed.append(role)
        self.emit('phase_passed', role, {'phase': phase})
        if all(side in passed for side in PLAYER_SIDES):
            self._advance_phase()

    def restart_phase_without_ending_battle(self, phase):
        """Restart a phase while preserving battle-scoped effects and usage."""
        if phase != 'ready' or self.state.get('phase') != 'battle':
            self.engine_state['repeat_phase'] = phase
            return
        engine = self.engine_state
        previous = self.state.get('phase')
        # 콤보 타임 종료 시 효과(엔드리스 발라레 ② 등)로 레디를 다시 진행하면, 남은 종료
        # 처리 단계를 기다리지 않고 여기서 파이프라인을 버린다. 콤보 타임은 이미 끝났으므로
        # 그 정리(양쪽 FP 0: 룰 8.4.2·Q&A 171, 빌린 카드 반환, 콤보 한정 효과 만료)는 먼저 한다.
        ending = engine.get('pipeline') or {}
        if ending.get('kind') in {'combo_end', 'mutual_combo_end'}:
            self.engine_state.pop('combo_time', None)
            self.engine_state.pop('combo_time_sides', None)
            for side in PLAYER_SIDES:
                self.set_fp(side, 0, source='combo_cleanup')
            for ended in (
                [ending.get('combo')] if ending.get('kind') == 'combo_end'
                else ending.get('combos') or []
            ):
                if ended:
                    self._return_borrowed_combo_cards(ended)
            self._expire_modifiers('combo')
        self._return_presented_combo_cards(engine.get('combo'))
        self._return_battle_cards_for_ready_restart()
        # Returning to Ready is part of the resolving effect. Remaining effects
        # at the old timing miss their window, and no battle-end expiration is
        # performed because the same battle phase continues (Q&A 67/404/626).
        engine['resolution_queue'] = []
        engine['resolution_order_groups'] = {}
        engine['deferred_effects'] = []
        engine['domain_queue'] = []
        engine['pending_decision'] = None
        engine['pipeline'] = None
        engine['ready_cards'] = {}
        engine['battle'] = {}
        engine['combo'] = None
        engine['catch'] = None
        engine['granted_catches'] = []
        engine['current_actor'] = None
        engine['phase_passes'] = []
        engine['phase_skipped_players'] = []
        engine['step'] = 'ready_actions'
        engine['defense_over_count'] = 0
        engine.pop('catch_fp_history', None)
        engine.pop('combo_source_ids', None)
        engine.pop('combo_used_ids', None)
        engine.pop('end_battle_requested', None)
        self._clear_clock()
        self.state['phase'] = 'ready'
        self.emit('phase_restarted', 'system', {
            'from_phase': previous,
            'phase': 'ready',
            'turn': self.state.get('turn'),
            'battle_continues': True,
        })
        self.emit('phase_started', 'system', {
            'phase': 'ready',
            'turn': self.state.get('turn'),
            'restarted': True,
        })
        engine['phase_restart_pending_start'] = 'ready'

    def _combo_or_catch_card_ids(self):
        """이번 배틀에서 콤보를 열었거나 콤보·캐치로 사용한 기술. 배틀이 끝나면 리스트로 간다.

        레디한 기술은 원래 패로 돌아가지만, 캐치로 이어진 콤보에서 다시 쓰면(템포 드 두 ①)
        콤보에 사용한 기술이다. 콤보 기록은 콤보 타임이 끝나면 지워지므로 따로 남긴다.
        """
        engine = self.engine_state
        return {
            instance_id
            for key in ('combo_source_ids', 'combo_used_ids', 'catch_source_ids')
            for instance_id in engine.get(key) or []
        }

    def _return_battle_cards_for_ready_restart(self):
        """레디를 다시 진행하기 전에 배틀 존에 남은 기술을 비운다.

        효과가 직접 옮기지 않은 카드(오더: 아이기스, 풀 퍼지 등)는 배틀 종료 정리와 같이
        레디한 기술은 패로, 콤보·캐치로 낸 기술은 리스트로 보낸다. 패로 갈 수 없으면
        리스트로 보낸다. 배틀을 끝내는 것이 아니므로 이동 효과는 발동하지 않는다.
        """
        engine = self.engine_state
        battle = engine.get('battle') or {}
        source_ids = self._combo_or_catch_card_ids()
        ready_ids = {
            (battle.get(side) or {}).get('instance_id') for side in PLAYER_SIDES
        } - {None} - source_ids
        for side in self._priority_order():
            for card in list(self._zone(side, 'battle')):
                instance_id = card.get('instance_id')
                if card.get('virtual'):
                    location = self._find_location(instance_id)
                    if location[3] is not None:
                        self.state['players'][location[0]]['zones'][location[1]].pop(location[2])
                    continue
                owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else side
                moved = None
                if instance_id in ready_ids or card.get('return_to_hand_on_attachment_expiry'):
                    moved = self.move_card(
                        instance_id, 'hand', to_player=owner,
                        reason='ready_restart', _skip_effect_checks=True,
                    )
                if moved is None and self._find_card(instance_id, zone='battle'):
                    self.move_card(
                        instance_id, 'list', to_player=owner,
                        reason='ready_restart', _skip_effect_checks=True,
                    )

    def _advance_phase(
        self, explicit=None, *, phase_end_resolved=False,
        state_expiration_resolved=False,
    ):
        current = self.state.get('phase')
        engine = self.engine_state
        if not phase_end_resolved:
            phase_end_context = {'phase': current}
            skipped_controllers = list(engine.get('phase_skipped_players') or [])
            if current == 'get':
                skipped_controllers = list(dict.fromkeys([
                    *skipped_controllers,
                    *(engine.get('get_skipped_players') or []),
                ]))
            if skipped_controllers:
                phase_end_context['excluded_controllers'] = skipped_controllers
            self._fire('phase_end', phase_end_context)
            if self.is_waiting:
                self.engine_state['pipeline'] = {'kind': 'phase_advance', 'explicit': explicit}
                return
        if not state_expiration_resolved:
            self._expire_state_durations('phase_end', phase=current)
            if self.is_waiting:
                self.engine_state['pipeline'] = {
                    'kind': 'phase_advance', 'explicit': explicit,
                    'state_expiration_resolved': True,
                }
                return
        self._expire_modifiers('phase')
        self._reset_usage('phase')
        if current == 'battle':
            for side in PLAYER_SIDES:
                for card in self._zone(side, 'hand'):
                    if card.pop('hide_after_battle', False) and card.get('face_up'):
                        self.set_card_visibility(card.get('instance_id'), False)
        if current == 'get':
            engine.pop('get_skipped_players', None)
            for side in PLAYER_SIDES:
                for card in self._zone(side, 'hand'):
                    if card.pop('hide_after_get', False):
                        card['face_up'] = False
        end_turn_requested = bool(engine.pop('end_turn_requested', False))
        repeated = engine.pop('repeat_phase', None)
        if end_turn_requested:
            next_phase = 'lumen'
            if not self._complete_turn():
                return
        elif repeated in PHASES:
            next_phase = repeated
        elif explicit:
            next_phase = explicit
        elif current == 'recovery':
            next_phase = 'lumen'
            if not self._complete_turn():
                return
        else:
            next_phase = PHASES[min(PHASES.index(current) + 1, len(PHASES) - 1)]
        while next_phase != 'lumen' and self._phase_skipped(next_phase):
            self.emit('phase_skipped', 'system', {'phase': next_phase})
            if next_phase == 'recovery':
                if not self._complete_turn():
                    return
                next_phase = 'lumen'
            else:
                next_phase = PHASES[PHASES.index(next_phase) + 1]
        skipped_players = (
            self._consume_phase_skip_players(next_phase)
            if next_phase in PER_PLAYER_SKIP_PHASES else []
        )
        if next_phase == 'get':
            self._recalculate_priority()
        self.state['phase'] = next_phase
        engine['phase_passes'] = list(skipped_players)
        engine['phase_skipped_players'] = list(skipped_players)
        engine['step'] = {
            'ready': 'ready_actions', 'get': 'get_actions',
        }.get(next_phase, 'phase_actions')
        engine['current_actor'] = None
        if next_phase == 'ready':
            engine['ready_cards'] = {}
            engine.pop('judge_ready_limit', None)
            self._clear_clock()
            forced_first = engine.get('forced_ready_first')
            if forced_first in PLAYER_SIDES:
                # Third Eye treats its controller as already Ready for timer
                # purposes: the designated opponent receives the first
                # configured Ready window immediately (Q&A 228).
                self._start_clock(
                    'ready', owner=forced_first,
                    seconds=self._timeout_seconds(
                        'ready_timeout_seconds', DEFAULT_READY_SECONDS,
                    ),
                )
        elif next_phase == 'battle':
            engine['step'] = 'battle_pipeline'
            engine['pipeline'] = {'kind': 'battle', 'stage': 'start'}
        elif next_phase == 'get':
            engine['replaced_get'] = {}
            skip_get = engine.get('skip_get') or {}
            ordered_players = [
                self.state['priority_player'],
                opponent(self.state['priority_player']),
            ]
            engine['get_skipped_players'] = [
                side for side in ordered_players if skip_get.get(side, False)
            ]
            engine['get_order'] = [
                side for side in ordered_players
                if not skip_get.pop(side, False)
            ]
            engine['get_done'] = []
            engine['current_actor'] = engine['get_order'][0] if engine['get_order'] else None
        elif next_phase == 'recovery':
            self._recovery_core(skipped=skipped_players)
        self.emit('phase_started', 'system', {'phase': next_phase, 'turn': self.state.get('turn')})
        for side in skipped_players:
            self.emit('phase_skipped', side, {'phase': next_phase, 'player': side})
        self._refresh_continuous_rules()
        phase_start_context = {'phase': next_phase}
        if skipped_players:
            phase_start_context['excluded_controllers'] = list(skipped_players)
        self._fire('phase_start', phase_start_context)
        if next_phase == 'get' and engine.get('current_actor') in PLAYER_SIDES:
            self._begin_get_turn(engine['current_actor'])
        self._settle_fully_skipped_phase()

    def _settle_fully_skipped_phase(self):
        """두 플레이어가 모두 스킵한 루멘·Get 페이즈를 끝낸다.

        페이즈에 들어올 때 앞 턴의 '턴 종료 시'나 페이즈 시작 시 효과의 선택이 남아 있으면
        그 자리에서는 넘어갈 수 없다. 행동할 플레이어가 없는 페이즈이므로 선택이 끝난 뒤
        진행 루프(``_continue_steps``)에서 다시 확인하지 않으면 게임이 멈춘다.
        """
        if self.is_waiting:
            return False
        engine = self.engine_state
        phase = self.state.get('phase')
        if phase == 'get' and engine.get('step') == 'get_actions':
            skipped = engine.get('get_skipped_players') or []
            if all(side in skipped for side in PLAYER_SIDES):
                self._advance_phase('recovery')
                return True
        elif phase == 'lumen' and engine.get('step') == 'phase_actions':
            passed = engine.get('phase_passes') or []
            if all(side in passed for side in PLAYER_SIDES):
                self._advance_phase()
                return True
        return False

    def _complete_turn(self):
        previous_turn = _number(self.state.get('turn'), 1)
        self.state['turn'] = previous_turn + 1
        if self.engine_state.get('sudden_death'):
            remaining = _number(self.engine_state.get('sudden_death_turns_remaining'), 3) - 1
            self.engine_state['sudden_death_turns_remaining'] = remaining
            if remaining <= 0:
                self._resolve_sudden_death()
                if self.engine_state.get('status') != 'running':
                    return False
        self._fire('turn_end', {'turn': previous_turn})
        forced_get = self.engine_state.setdefault(
            'forced_get_designators', {},
        )
        forced_get_turns = self.engine_state.setdefault(
            'forced_get_turns', {},
        )
        for beneficiary in list(forced_get):
            scheduled_turn = _number(
                forced_get_turns.get(beneficiary), previous_turn,
            )
            if scheduled_turn > previous_turn:
                continue
            chooser = forced_get.pop(beneficiary, None)
            forced_get_turns.pop(beneficiary, None)
            self.emit('forced_get_expired', chooser or 'system', {
                'beneficiary': beneficiary, 'turn': previous_turn,
            })
        self.engine_state.pop('forced_ready_first', None)
        self.engine_state.pop('forced_ready_first_source', None)
        self.engine_state.pop('forced_ready_cards', None)
        self.engine_state.pop('forced_ready_card_sources', None)
        self._expire_modifiers('turn')
        for side in PLAYER_SIDES:
            for cards in self.state['players'][side]['zones'].values():
                for card in cards:
                    if card.get('move_to_hand_blocked_until') == 'turn':
                        card.pop('move_to_hand_blocked_until', None)
                    blocked_through = card.get('move_to_hand_blocked_through_turn')
                    if (
                        blocked_through is not None
                        and _number(blocked_through) < _number(self.state.get('turn'), 1)
                    ):
                        card.pop('move_to_hand_blocked_through_turn', None)
        self._reset_usage('turn')
        self.engine_state['turn_damage_received'] = {side: 0 for side in PLAYER_SIDES}
        self._fire('turn_start', {'turn': self.state['turn']})
        return self.engine_state.get('status') == 'running'

    def _advance_pipeline(self, pipeline):
        if pipeline.get('kind') == 'phase_advance':
            self.engine_state['pipeline'] = None
            self._advance_phase(
                pipeline.get('explicit'), phase_end_resolved=True,
                state_expiration_resolved=bool(
                    pipeline.get('state_expiration_resolved'),
                ),
            )
            return True
        if pipeline.get('kind') == 'battle':
            return self._advance_battle_pipeline(pipeline)
        if pipeline.get('kind') == 'catch_resolution':
            return self._advance_catch_pipeline(pipeline)
        if pipeline.get('kind') == 'catch_end':
            return self._advance_catch_end_pipeline(pipeline)
        if pipeline.get('kind') == 'combo_resolution':
            return self._advance_combo_pipeline(pipeline)
        if pipeline.get('kind') == 'combo_end':
            return self._advance_combo_end_pipeline(pipeline)
        if pipeline.get('kind') == 'mutual_combo_end':
            return self._advance_mutual_combo_end_pipeline(pipeline)
        if pipeline.get('kind') == 'battle_cleanup':
            return self._advance_cleanup_pipeline(pipeline)
        if pipeline.get('kind') == 'no_response':
            return self._advance_no_response_pipeline(pipeline)
        return False

    def _ready_card(self, role, instance_id, *, cost_paid=False):
        if role in self.engine_state.get('ready_cards', {}):
            raise IllegalAction('이미 카드를 레디했습니다.')
        forced_first = self.engine_state.get('forced_ready_first')
        if (
            forced_first in PLAYER_SIDES and forced_first != role
            and forced_first not in self.engine_state.get('ready_cards', {})
        ):
            raise IllegalAction('상대가 지정된 기술을 먼저 레디해야 합니다.')
        forced_id = (self.engine_state.get('forced_ready_cards') or {}).get(role)
        if forced_id and forced_id != instance_id:
            raise IllegalAction('공개된 지정 기술을 레디해야 합니다.')
        card = self._find_card(instance_id, owner=role, zone='hand')
        if not card or not self._legal_ready_card(card, ignore_cost=cost_paid):
            raise IllegalAction('레디할 수 없는 카드입니다.')
        if not cost_paid and self._begin_play_cost(
            role, card, 'ready', {'kind': 'ready', 'card_instance_id': instance_id},
        ):
            return
        self.move_card(instance_id, 'battle', reason='ready')
        card['face_up'] = False
        self._mark_card_used(card, role, 'ready')
        self.engine_state['ready_cards'][role] = instance_id
        if forced_id == instance_id:
            self.engine_state.setdefault('forced_ready_cards', {}).pop(role, None)
            self.engine_state.setdefault('forced_ready_card_sources', {}).pop(role, None)
        if forced_first == role:
            self.engine_state.pop('forced_ready_first', None)
            self.engine_state.pop('forced_ready_first_source', None)
        self.emit('card_readied', role, {
            'card_instance_id': instance_id,
            'card_id': card.get('card_id'),
            'card_code': card.get('code'),
            'card_label': card.get('name') or card.get('code') or '카드',
        }, visibility='private')
        self._fire('ready', {'controller': role, 'source_card_instance_id': instance_id, 'source_card': card})
        other = opponent(role)
        if other not in self.engine_state['ready_cards']:
            self._start_clock(
                'ready', owner=other,
                seconds=self._timeout_seconds(
                    'ready_timeout_seconds', DEFAULT_READY_SECONDS,
                ),
            )
        else:
            self._clear_clock()
            other_card = self._find_card(self.engine_state['ready_cards'][other])
            if other_card and other_card.get('virtual'):
                self._request_virtual_result(other, role)
            else:
                self._advance_phase('battle')

    def _advance_battle_pipeline(self, pipeline):
        stage = pipeline.get('stage')
        if (
            stage in {'before_judgment', 'defense_cost', 'combo'}
            and self.engine_state.pop('end_battle_requested', False)
        ):
            # 사용 시/판정 전/사용 후 효과가 선택(예: 브레이크 보충)을 기다리면 그 단계의
            # 종료 확인은 "배틀 페이즈를 종료한다"가 실행되기 전에 지나간다. 재개 후 다음
            # 단계로 넘어가기 전에 다시 확인해 콤보·캐치를 열지 않는다(설국 ②).
            return self._cleanup_battle()
        if stage == 'start':
            battle = {}
            for side in PLAYER_SIDES:
                instance_id = (self.engine_state.get('ready_cards') or {}).get(side)
                card = self._find_card(instance_id, owner=side, zone='battle')
                if not card:
                    raise EngineError('배틀 카드가 없습니다.')
                card['face_up'] = True
                for set_card in self._zone(side, 'battle'):
                    if set_card.get('attached_to') == instance_id:
                        set_card['face_up'] = True
                battle[side] = {'card': fast_deepcopy(card), 'instance_id': instance_id}
            self.engine_state['battle'] = battle
            battle['starting_fp'] = {
                side: _number(self.state['players'][side].get('fp')) for side in PLAYER_SIDES
            }
            # 디펜스 오버(9.4.1) 판정용. 이벤트 총수를 비교하면 배틀 도중 서버가 오래된
            # 이벤트를 보관함으로 옮길 때 어긋나므로 이 배틀에서 일어났는지만 기록한다.
            battle['defense_over_activity'] = False
            battle['actual_damage_received'] = {side: 0 for side in PLAYER_SIDES}
            self.emit('battle_revealed', 'system', {
                side: {
                    'card_instance_id': battle[side]['instance_id'],
                    'card_id': battle[side]['card'].get('card_id'),
                    'card_code': battle[side]['card'].get('code'),
                    'card_type': battle[side]['card'].get('type'),
                    'card_label': (
                        battle[side]['card'].get('name')
                        or battle[side]['card'].get('code')
                        or '카드'
                    ),
                }
                for side in PLAYER_SIDES
            })
            pipeline['stage'] = 'reveal_cost'
            return True
        if stage == 'reveal_cost':
            # Some printed use requirements (for example LMI-AT-027, Q&A
            # 434/480) are paid after both Techniques are revealed but before
            # the normal ``use`` timing window. Card-selection costs use the
            # same window so the opponent cannot learn the payment during
            # Ready (LMI-AT-010, Q&A 222/526).
            if self._offer_next_battle_reveal_play_cost(pipeline):
                return False
            pipeline['stage'] = 'use'
            self._battle_trigger('battle_reveal')
            return not self.is_waiting
        if stage == 'use':
            self._battle_trigger('use')
            if self.engine_state.pop('end_battle_requested', False):
                return self._cleanup_battle()
            pipeline['stage'] = 'before_judgment'
            return not self.is_waiting
        if stage == 'before_judgment':
            self._battle_trigger('before_judgment')
            if self.engine_state.pop('end_battle_requested', False):
                return self._cleanup_battle()
            pipeline['stage'] = 'defense_cost'
            return not self.is_waiting
        if stage == 'defense_cost':
            if self._offer_next_defense_cost(pipeline):
                return False
            pipeline['stage'] = 'speed_capture'
            return True
        if stage == 'speed_capture':
            self._capture_battle_speed()
            pipeline['speed_reset_index'] = 0
            pipeline['stage'] = 'speed_reset'
            return True
        if stage == 'speed_reset':
            index = _number(pipeline.get('speed_reset_index'))
            order = self._priority_order()
            if index < len(order):
                side = order[index]
                pipeline['speed_reset_index'] = index + 1
                entry = self.engine_state['battle'][side]
                self.set_fp(side, 0, source='battle_speed', context={
                    'controller': side, 'source_card_instance_id': entry['instance_id'],
                    'source_card': entry['card'],
                })
                return not self.is_waiting
            pipeline['stage'] = 'grab_negation'
            return True
        if stage == 'grab_negation':
            pipeline['stage'] = 'judgment'
            if self._offer_grab_negation():
                return False
            return True
        if stage == 'judgment':
            self._resolve_battle_judgment()
            pipeline['trigger_index'] = 0
            pipeline['stage'] = 'result_triggers'
            return True
        if stage == 'result_triggers':
            triggers = self.engine_state['battle'].get('trigger_sequence') or []
            index = _number(pipeline.get('trigger_index'))
            if index < len(triggers):
                event_type, context = triggers[index]
                pipeline['trigger_index'] = index + 1
                self._fire(event_type, context)
                return not self.is_waiting
            late_combo_triggers = self._late_combo_result_triggers()
            if late_combo_triggers:
                triggers.extend(late_combo_triggers)
                return True
            pipeline['stage'] = 'damage'
            return True
        if stage == 'damage':
            self._prepare_battle_outcomes()
            pipeline['stage'] = 'outcomes'
            return True
        if stage == 'outcomes':
            outcomes = self.engine_state['battle'].get('outcome_queue') or []
            if outcomes:
                outcome = outcomes.pop(0)
                self._apply_battle_outcome(outcome)
                return not self.is_waiting
            if not self.engine_state['battle'].get('damage_prepared'):
                self._prepare_battle_damage_outcomes()
                return True
            self._check_victory()
            pipeline['stage'] = 'after_judgment'
            return True
        if stage == 'after_judgment':
            self._battle_trigger('after_judgment')
            pipeline['stage'] = 'after_use'
            return not self.is_waiting
        if stage == 'after_use':
            if not pipeline.get('deck_rule_after_use_broken'):
                pipeline['deck_rule_after_use_broken'] = True
                for side in self._priority_order():
                    self._break_deck_rule_after_use(
                        ((self.engine_state.get('battle') or {}).get(side) or {})
                        .get('instance_id'), side,
                    )
            self._battle_trigger('after_use')
            if self.engine_state.pop('end_battle_requested', False):
                return self._cleanup_battle()
            pipeline['stage'] = 'combo'
            return not self.is_waiting
        if stage == 'combo':
            self.engine_state['pipeline'] = None
            combo_result = self._open_combo_from_battle()
            if combo_result == 'mutual':
                return not self.is_waiting
            if combo_result:
                # 쓸 수 없는 콤보를 건너뛴 경우 end_combo()가 combo_end 파이프라인을 열어 둔다.
                # 여기서 멈추면 아무도 행동할 수 없으므로 이어서 진행한다.
                if self.engine_state.get('pipeline'):
                    return not self.is_waiting
                return False
            self._open_catch_or_cleanup()
            return not self.is_waiting
        return False

    def _battle_trigger(self, event_type):
        # Re-evaluate numberless/continuous effects at every battle timing
        # boundary.  A state gained during ``use`` can immediately change the
        # cards which a ``before_judgment`` condition observes (for example
        # Dark Night removing the opposing Technique's special judgments,
        # Q&A 584).
        self._refresh_continuous_rules()
        for side in self._priority_order():
            if (
                self.state.get('phase') != 'battle'
                or side not in (self.engine_state.get('battle') or {})
            ):
                break
            entry = self.engine_state['battle'][side]
            other_entry = self.engine_state['battle'][opponent(side)]
            # A revealed Technique whose mandatory use cost could not be paid
            # is adjudicated as invalid. It still participates in the later
            # core judgment as a failed Technique, but owns no battle-timing
            # effect windows of its own (LMI-AT-010, Q&A 222/526/588).
            if (entry.get('card') or {}).get('technique_invalidated'):
                continue
            battle_result = (
                (self.engine_state['battle'].get('result') or {}).get(side)
            )
            judgment_field = (
                'hit' if battle_result == 'clash' else battle_result
            )
            combo_judgment = bool(
                battle_result in {'hit', 'counter', 'clash'}
                and str((entry.get('card') or {}).get(judgment_field) or '')
                == '콤보'
            )
            self._fire(event_type, {
                'controller': side,
                'source_card_instance_id': entry['instance_id'],
                'source_card': entry['card'],
                'opponent_card': other_entry['card'],
                'result': battle_result,
                'combo_judgment': combo_judgment,
                'combo_number': 1 if combo_judgment else None,
                'use_context': 'ready',
                'controller_speed': self.card_stat(entry['card'], 'frame', side, include_fp=False),
                'opponent_speed': self.card_stat(
                    other_entry['card'], 'frame', opponent(side), include_fp=False,
                ),
                'controller_damage': self.card_stat(
                    entry['card'], 'damage', side, include_fp=False,
                ),
                'opponent_damage': self.card_stat(
                    other_entry['card'], 'damage', opponent(side),
                    include_fp=False,
                ),
                'controller_damage_received': _number(
                    (self.engine_state['battle'].get('actual_damage_received') or {}).get(side),
                ),
                'opponent_damage_received': _number(
                    (self.engine_state['battle'].get('actual_damage_received') or {}).get(opponent(side)),
                ),
                # Only this side's Battle Technique owns this timing slot.
                # Passive/Lumen/Ultimate reactions remain globally active.
                'source_battle_card_only': True,
                # ``_battle_trigger`` dispatches one source-Technique slot for
                # each player. Persistent-zone reactions must join only their
                # controller's slot; otherwise the same Lumen/Passive effect
                # is collected once for each revealed Technique.
                'global_reaction_slot_owner': side,
            })
            if self.state.get('phase') != 'battle':
                break

    def _capture_battle_speed(self):
        battle = self.engine_state['battle']
        self._refresh_continuous_rules()
        reference_speed = {}
        final_speed = {}
        for side in PLAYER_SIDES:
            card = battle[side]['card']
            reference_speed[side] = self.card_stat(card, 'frame', side, include_fp=False)
            fixed = self._fixed_stat(card, 'frame', side)
            final_speed[side] = fixed if fixed is not None else max(1, reference_speed[side] - self.state['players'][side]['fp'])
        battle['reference_speed'] = reference_speed
        battle['speed'] = final_speed

    def _resolve_battle_judgment(self):
        battle = self.engine_state['battle']
        reference_speed = battle['reference_speed']
        final_speed = battle['speed']

        c1, c2 = battle['p1']['card'], battle['p2']['card']
        result = {'p1': 'none', 'p2': 'none'}
        battle.pop('clash_sides', None)
        # 효과(블랙 다트·니들 스파이크 등)로 막혀 히트로 바뀐 방어·회피 판정. 재생 화면 연출용.
        battle.pop('negated_judgment', None)
        invalidated = {
            'p1': bool(c1.get('technique_invalidated')),
            'p2': bool(c2.get('technique_invalidated')),
        }
        if invalidated['p1'] or invalidated['p2']:
            for side in PLAYER_SIDES:
                other = opponent(side)
                if invalidated[side]:
                    result[side] = 'failed_defense'
                elif invalidated[other] and _is_attack(battle[side]['card']):
                    result[side] = 'hit'
        elif _is_defense(c1) and _is_defense(c2):
            pass
        elif _is_attack(c1) and _is_defense(c2):
            result['p1'], result['p2'] = self._attack_vs_defense(c1, c2, 'p1', 'p2')
            if result['p2'] == 'clash':
                # 수비 상쇄(7.5.5)에서 "상쇄 시"를 맞는 것은 수비 측뿐이다.
                # 허퓨즈가 상대 방어를 상쇄로 바꿔도 공격 측(레브)의 검은
                # 깃털 같은 "상쇄 시" 효과는 유발되지 않는다(6.1.3).
                battle['clash_sides'] = ['p2']
        elif _is_defense(c1) and _is_attack(c2):
            defender_result, attacker_result = self._attack_vs_defense(c2, c1, 'p2', 'p1')
            result['p1'], result['p2'] = attacker_result, defender_result
            if result['p1'] == 'clash':
                battle['clash_sides'] = ['p1']
        elif _is_attack(c1) and _is_attack(c2):
            r1 = _special_result(
                c1, c2.get('pos'),
                self.card_stat(c2, 'frame', 'p2', include_fp=False),
            )
            r2 = _special_result(
                c2, c1.get('pos'),
                self.card_stat(c1, 'frame', 'p1', include_fp=False),
            )
            if not r1 and self._defense_judgment_allowed(
                c1, c2, 'clash', 'p2', grant_only=True,
            ):
                r1 = 'clash'
            if not r2 and self._defense_judgment_allowed(
                c2, c1, 'clash', 'p1', grant_only=True,
            ):
                r2 = 'clash'
            if r1 and not self._defense_judgment_allowed(c1, c2, r1, 'p2'):
                r1 = ''
            if r2 and not self._defense_judgment_allowed(c2, c1, r2, 'p1'):
                r2 = ''
            if r1 and self._rule_blocked(r1, 'p1', c1, c2):
                self._note_negated_judgment('p1', r1)
                r1 = ''
            if r2 and self._rule_blocked(r2, 'p2', c2, c1):
                self._note_negated_judgment('p2', r2)
                r2 = ''
            battle['pre_result_triggers'] = []
            if r1 == 'dodge' and r2 == 'dodge':
                result = {'p1': 'dodge', 'p2': 'dodge'}
            elif r1 == 'dodge':
                result = {'p1': 'counter', 'p2': 'countered'}
                battle['pre_result_triggers'] = [('dodge', 'p1'), ('opponent_dodge', 'p2')]
            elif r2 == 'dodge':
                result = {'p1': 'countered', 'p2': 'counter'}
                battle['pre_result_triggers'] = [('opponent_dodge', 'p1'), ('dodge', 'p2')]
            elif final_speed['p1'] == final_speed['p2']:
                result = {'p1': 'hit', 'p2': 'hit'}
            elif (
                # 7.5.4: 공격 상쇄는 자신의 공격이 상대보다 느릴 때만 일어난다.
                # 느리고 빠름은 FP까지 반영한 판정 속도로 비교한다. 상쇄 기술이
                # 더 빠르면 상쇄가 아니라 카운터다(볼트 스톰프 7속도 +2FP vs 6속도).
                final_speed['p1'] > final_speed['p2'] and r1 == 'clash'
            ) or (
                final_speed['p2'] > final_speed['p1'] and r2 == 'clash'
            ):
                result = {'p1': 'clash', 'p2': 'clash'}
                # 상쇄를 일으킨 쪽은 상쇄 판정을 가진 느린 공격이다(6.1.3:
                # "상쇄 시"는 "자신이 상쇄 시").
                battle['clash_sides'] = [
                    side for side, own in (('p1', r1), ('p2', r2))
                    if own == 'clash'
                    and final_speed[side] > final_speed[opponent(side)]
                ]
            elif final_speed['p1'] < final_speed['p2']:
                result = {'p1': 'counter', 'p2': 'countered'}
            else:
                result = {'p1': 'countered', 'p2': 'counter'}
        forced = self.engine_state.pop('forced_no_response_result', None) or {}
        missing = forced.get('missing')
        if missing in PLAYER_SIDES:
            chooser = opponent(missing)
            result[chooser] = forced.get('result') if forced.get('result') in {'hit', 'counter'} else 'hit'
            result[missing] = 'failed_defense'
        battle['result'] = result
        # 8.1.1: 콤보 판정 공격이 히트·카운터하면 그 공격이 1콤보가 되어 콤보 타임이 시작된다.
        # 1콤보 기술의 남은 처리(판정 후·사용 후)도 콤보 타임 중이므로 여기서 표시한다.
        combo_judged = [
            side for side in PLAYER_SIDES
            if result.get(side) in {'hit', 'counter', 'clash'}
            and str((battle[side].get('card') or {}).get(
                'hit' if result.get(side) == 'clash' else result.get(side),
            ) or '') == '콤보'
        ]
        # 상태·지속 효과로 얻은 콤보 판정은 사용 후 결정 중 상태가 풀리면 카드에서 사라진다.
        # 콤보 타임은 판정 때 이미 생겼으므로(8.1.1) 판정 때의 쪽을 남겨 콤보를 연다.
        battle['combo_judged'] = combo_judged
        if combo_judged:
            self.engine_state['combo_time'] = True
            self.engine_state['combo_time_sides'] = sorted({
                *(self.engine_state.get('combo_time_sides') or []),
                *combo_judged,
            })
        # 공격끼리의 특수 판정 회피는 결과가 카운터지만 "회피 시"가 유발되는
        # 회피다. "이번 턴 상대 공격을 회피했다면"(푸른 연꽃)도 이를 회피로 본다.
        special_dodges = {
            item_side for kind, item_side in battle.get('pre_result_triggers') or []
            if kind == 'dodge'
        }
        for side in PLAYER_SIDES:
            entry = {
                'turn': int(self.state.get('turn') or 1),
                'player': side,
                'result': result.get(side),
                'card': fast_deepcopy(battle[side]['card']),
                'opponent_card': fast_deepcopy(battle[opponent(side)]['card']),
                # 판정 때는 FP가 이미 쓰여 0이므로, 레디를 낼 때(공개 직전)의 값을 남긴다.
                'fp': (battle.get('starting_fp') or {}).get(side) or 0,
            }
            if side in special_dodges and result.get(side) != 'dodge':
                entry['dodged'] = True
            self.engine_state.setdefault('battle_result_history', []).append(entry)
        battle['trigger_sequence'] = self._result_trigger_sequence(result, battle.get('pre_result_triggers'))
        judged_payload_extra = {}
        if battle.get('negated_judgment'):
            judged_payload_extra['negated_judgment'] = dict(battle['negated_judgment'])
        self.emit('battle_judged', 'system', {
            'reference_speed': reference_speed,
            'speed': final_speed,
            'result': result,
            'cards': {
                side: {
                    'card_instance_id': battle[side]['instance_id'],
                    'card_id': battle[side]['card'].get('card_id'),
                    'card_code': battle[side]['card'].get('code'),
                    'card_type': battle[side]['card'].get('type'),
                    'card_label': (
                        battle[side]['card'].get('name')
                        or battle[side]['card'].get('code')
                        or '카드'
                    ),
                }
                for side in PLAYER_SIDES
            },
            **judged_payload_extra,
        })

    def _note_negated_judgment(self, side, judgment):
        battle = self.engine_state.get('battle')
        if isinstance(battle, dict):
            battle.setdefault('negated_judgment', {})[side] = judgment

    def _attack_vs_defense(self, attack, defense, attacker_side, defender_side):
        defense_result = _guard_result(defense, attack.get('pos'))
        if defense_result in {'dodge', 'clash'} and not self._defense_judgment_allowed(
            defense, attack, defense_result, attacker_side,
        ):
            defense_result = 'hit'
        if defense_result in {'dodge', 'guard', 'clash'} and self._rule_blocked(
            defense_result,
            defender_side,
            defense,
            attack,
        ):
            self._note_negated_judgment(defender_side, defense_result)
            defense_result = 'hit'
        if defense_result == 'dodge':
            return 'opponent_dodge', 'dodge'
        if defense_result == 'guard':
            return 'guarded', 'guard'
        if defense_result == 'clash':
            return 'clash', 'clash'
        return 'hit', 'grabbed' if _has_grab(attack) else 'failed_defense'

    def _defense_judgment_allowed(
        self, defense, attack, judgment, attacker_side, *, grant_only=False,
    ):
        defender_side = opponent(attacker_side)
        if self._rule_blocked('defense_rule', defender_side, defense, attack):
            # 판정 제한이 해제(래빗 스탬프 예고)되어도 없던 판정을 새로 얻지는 않는다.
            # 부여 판정만 묻는 경우까지 참으로 보면 상쇄가 생겨 동시히트로 처리된다.
            return not grant_only
        definition = self._definition_for_card(defense)
        rules = [
            (index, rule)
            for index, rule in enumerate(definition.get('defense_rules') or [])
            if isinstance(rule, dict)
            and not (
                rule.get('numbered_effect')
                and (defense or {}).get('numbered_effects_negated')
            )
            and rule.get('judgment', 'dodge') == judgment
            and rule.get('position') in {None, attack.get('pos')}
            and (not grant_only or rule.get('grant') is True)
        ]
        if not rules:
            return not grant_only
        speed = self.card_stat(attack, 'frame', attacker_side, include_fp=False)
        damage = self.card_stat(attack, 'damage', attacker_side, include_fp=False)
        for rule_index, rule in rules:
            rule_controller = defense.get('owner')
            context = {
                'controller': rule_controller,
                'opponent': opponent(rule_controller) if rule_controller in PLAYER_SIDES else attacker_side,
                'source_card': defense, 'opponent_card': attack,
                'controller_hp': self.state['players'][rule_controller].get('hp')
                if rule_controller in PLAYER_SIDES else None,
                'controller_fp': self.state['players'][rule_controller].get('fp')
                if rule_controller in PLAYER_SIDES else None,
                'opponent_hp': self.state['players'][attacker_side].get('hp')
                if attacker_side in PLAYER_SIDES else None,
                'opponent_fp': self.state['players'][attacker_side].get('fp')
                if attacker_side in PLAYER_SIDES else None,
                'controller_speed': self.card_stat(
                    defense, 'frame', rule_controller, include_fp=False,
                ) if rule_controller in PLAYER_SIDES else None,
                'opponent_speed': speed,
            }
            if not condition_matches(rule.get('condition'), self.state, context):
                continue
            if rule.get('min_speed') is not None and speed < _number(rule.get('min_speed')):
                continue
            if rule.get('max_speed') is not None and speed > _number(rule.get('max_speed')):
                continue
            if rule.get('min_damage') is not None and damage < _number(rule.get('min_damage')):
                continue
            if rule.get('max_damage') is not None and damage > _number(rule.get('max_damage')):
                continue
            if rule.get('min_hit') is not None and _fp_value(attack.get('hit')) < _number(rule.get('min_hit')):
                continue
            if rule.get('hit_values') and attack.get('hit') not in rule.get('hit_values'):
                continue
            if rule.get('where') and not card_matches(attack, rule.get('where')):
                continue
            if rule.get('cost') and not self._defense_cost_was_paid(
                defender_side, defense, rule_index,
            ):
                continue
            return True
        return False

    @staticmethod
    def _defense_cost_key(side, defense, rule_index):
        return ':'.join((
            str(side or ''), str((defense or {}).get('instance_id') or ''),
            str(int(rule_index)),
        ))

    def _defense_cost_was_paid(self, side, defense, rule_index):
        paid = (self.engine_state.get('battle') or {}).get(
            'defense_costs_paid', [],
        ) or []
        return self._defense_cost_key(side, defense, rule_index) in paid

    def _defense_cost_rule_applies(self, side, rule_index, rule):
        """Return the live context when a revealed defense can pay ``rule``.

        Costs are offered after every ``before_judgment`` effect, so dynamic
        speed requirements observe effect-modified reference Speed but never
        FP.  A cost is not charged when the printed judgment cannot apply in
        the first place (wrong position, a rule prohibition, or another rule
        boundary).  Grab itself does not prohibit Guard or another printed
        defense judgment (Q&A 460).
        """
        battle = self.engine_state.get('battle') or {}
        entry = battle.get(side) or {}
        other_side = opponent(side)
        other_entry = battle.get(other_side) or {}
        defense = entry.get('card') or {}
        attack = other_entry.get('card') or {}
        judgment = str(rule.get('judgment') or 'dodge')
        if (
            not defense or not attack
            or defense.get('technique_invalidated')
            or self._rule_blocked('defense_rule', side, defense, attack)
            or self._rule_blocked(judgment, side, defense, attack)
        ):
            return None
        printed = _guard_result(defense, attack.get('pos'))
        if printed != judgment:
            return None
        attacker_side = other_side
        speed = self.card_stat(attack, 'frame', attacker_side, include_fp=False)
        damage = self.card_stat(attack, 'damage', attacker_side, include_fp=False)
        context = {
            'controller': side, 'opponent': other_side,
            'source_card': defense,
            'source_card_instance_id': defense.get('instance_id'),
            'opponent_card': attack,
            'controller_hp': self.state['players'][side].get('hp'),
            'controller_fp': self.state['players'][side].get('fp'),
            'opponent_hp': self.state['players'][other_side].get('hp'),
            'opponent_fp': self.state['players'][other_side].get('fp'),
            'controller_speed': self.card_stat(
                defense, 'frame', side, include_fp=False,
            ),
            'opponent_speed': speed,
        }
        if not condition_matches(rule.get('condition'), self.state, context):
            return None
        if rule.get('min_speed') is not None and speed < _number(rule.get('min_speed')):
            return None
        if rule.get('max_speed') is not None and speed > _number(rule.get('max_speed')):
            return None
        if rule.get('min_damage') is not None and damage < _number(rule.get('min_damage')):
            return None
        if rule.get('max_damage') is not None and damage > _number(rule.get('max_damage')):
            return None
        if rule.get('min_hit') is not None and _fp_value(attack.get('hit')) < _number(rule.get('min_hit')):
            return None
        if rule.get('hit_values') and attack.get('hit') not in rule.get('hit_values'):
            return None
        if rule.get('where') and not card_matches(
            attack, rule.get('where'), self.state, context,
        ):
            return None
        return context

    def _offer_next_defense_cost(self, pipeline):
        entries = pipeline.get('defense_cost_entries')
        if entries is None:
            entries = []
            battle = self.engine_state.get('battle') or {}
            for side in self._priority_order():
                card = (battle.get(side) or {}).get('card') or {}
                definition = self._definition_for_card(card)
                for rule_index, rule in enumerate(
                    definition.get('defense_rules') or [],
                ):
                    if isinstance(rule, dict) and isinstance(
                        rule.get('cost'), dict,
                    ) and not (
                        rule.get('numbered_effect')
                        and card.get('numbered_effects_negated')
                    ):
                        entries.append({
                            'side': side, 'rule_index': rule_index,
                        })
            pipeline['defense_cost_entries'] = entries
            pipeline['defense_cost_index'] = 0
        while _number(pipeline.get('defense_cost_index')) < len(entries):
            entry_index = _number(pipeline.get('defense_cost_index'))
            pipeline['defense_cost_index'] = entry_index + 1
            entry = entries[entry_index]
            side = entry.get('side')
            rule_index = _number(entry.get('rule_index'))
            battle = self.engine_state.get('battle') or {}
            defense = (battle.get(side) or {}).get('card') or {}
            definition = self._definition_for_card(defense)
            rules = definition.get('defense_rules') or []
            if rule_index >= len(rules) or not isinstance(rules[rule_index], dict):
                continue
            rule = rules[rule_index]
            if self._defense_cost_was_paid(side, defense, rule_index):
                continue
            context = self._defense_cost_rule_applies(side, rule_index, rule)
            if context is None:
                continue
            cost = rule.get('cost') or {}
            operation = cost.get('operation')
            selector = {
                **fast_deepcopy(cost.get('selector') or {}),
                'as_operation': operation,
            }
            options = self.selector_options(selector, context)
            minimum = _number(resolve_value(
                selector.get('min', 1), self.state, context,
            ), 1)
            maximum = _number(resolve_value(
                selector.get('max', minimum), self.state, context,
            ), minimum)
            if len(options) < minimum:
                self.emit('defense_cost_unavailable', side, {
                    'card_instance_id': defense.get('instance_id'),
                    'rule_index': rule_index, 'operation': operation,
                    'minimum': minimum, 'candidate_count': len(options),
                })
                continue
            if cost.get('optional'):
                options = [
                    *options,
                    {'id': 'decline', 'label': '비용을 지불하지 않음'},
                ]
            self.create_decision(
                owner=side, kind='defense_cost',
                prompt=(
                    cost.get('prompt')
                    or '수비 판정 비용으로 버릴 카드를 선택하세요.'
                ),
                options=options, minimum=minimum,
                maximum=min(maximum, len(options)),
                default=['decline'] if cost.get('optional') else [],
                optional=bool(cost.get('optional')),
                continuation={
                    'type': 'defense_cost', 'side': side,
                    'card_instance_id': defense.get('instance_id'),
                    'rule_index': rule_index, 'cost': fast_deepcopy(cost),
                    'context': fast_deepcopy(context),
                },
            )
            return True
        return False

    def _late_combo_result_triggers(self):
        """Collect Combo windows created by earlier result-timing effects.

        The initial result sequence can include a Combo judgment that was
        already printed when battle judgment was calculated. Effects such as
        Rai! Bounce! change the Hit judgment *during* Clash timing, so that
        Combo window can only be discovered after the existing result effects
        have resolved and still before judgment FP/damage.
        """
        battle = self.engine_state.get('battle') or {}
        triggered = battle.setdefault('combo_triggered_sources', [])
        triggered_set = set(str(value) for value in triggered)
        for event_type, context in battle.get('trigger_sequence') or []:
            if event_type == 'combo':
                instance_id = str(context.get('source_card_instance_id') or '')
                if instance_id and instance_id not in triggered_set:
                    triggered.append(instance_id)
                    triggered_set.add(instance_id)
        sequence = []
        for side in self._priority_order():
            entry = battle.get(side) or {}
            instance_id = str(entry.get('instance_id') or '')
            if not instance_id or instance_id in triggered_set:
                continue
            result = (battle.get('result') or {}).get(side)
            card = entry.get('card') or {}
            judgment_field = 'hit' if result == 'clash' else result
            if (
                result not in {'hit', 'counter', 'clash'}
                or str(card.get(judgment_field) or '') != '콤보'
            ):
                continue
            triggered.append(instance_id)
            triggered_set.add(instance_id)
            sequence.append(('combo', {
                'controller': side, 'result': 'combo',
                'combo_judgment': True,
                'combo_number': 1,
                'use_context': 'ready',
                'source_card_instance_id': entry.get('instance_id'),
                'source_card': card,
                'opponent_card': (battle.get(opponent(side)) or {}).get('card'),
                'source_battle_card_only': True,
            }))
        return sequence

    def _result_trigger_sequence(self, results, pre_result_triggers=None):
        sequence = []
        battle = self.engine_state['battle']
        reference_speed = battle.get('reference_speed') or {}

        def result_context(side, **extra):
            entry = battle[side]
            other_entry = battle[opponent(side)]
            return {
                'controller': side,
                'source_card_instance_id': entry['instance_id'],
                'source_card': entry['card'],
                'opponent_card': other_entry['card'],
                # Result-timing effects refer to Speed after card effects but
                # before FP, the same reference captured for judgment.
                'controller_speed': reference_speed.get(side),
                'opponent_speed': reference_speed.get(opponent(side)),
                # Result-timing card text commonly compares the printed/effect-
                # modified damage of either Battle Technique (for example
                # UNC-AT-028 "Switch!").  The before/after-judgment windows
                # already expose these values; keep Guard/Dodge/Hit/Counter/
                # Clash contexts equally complete so a definition behaves the
                # same in the real battle pipeline as in direct-event review.
                'controller_damage': self.card_stat(
                    entry['card'], 'damage', side, include_fp=False,
                ),
                'opponent_damage': self.card_stat(
                    other_entry['card'], 'damage', opponent(side),
                    include_fp=False,
                ),
                'controller_damage_received': _number(
                    (battle.get('actual_damage_received') or {}).get(side),
                ),
                'opponent_damage_received': _number(
                    (battle.get('actual_damage_received') or {}).get(
                        opponent(side),
                    ),
                ),
                'source_battle_card_only': True,
                **extra,
            }
        # The order is rulebook p36: dodge, guard, hit/counter, clash, combo.
        # Each tuple is a fixed sub-timing. Priority alternation applies only
        # inside one sub-timing; it must never move an "opponent ..." effect
        # ahead of the corresponding player's own result effect (Q&A 574/577).
        groups = [
            ({'dodge'}, {'opponent_dodge'}),
            ({'guard'}, {'guarded'}),
            ({'hit', 'counter'}, {'countered', 'failed_defense', 'grabbed'}),
        ]
        mapping = {
            'dodge': 'dodge', 'opponent_dodge': 'opponent_dodge',
            'guard': 'guard', 'guarded': 'opponent_guard',
            'hit': 'hit', 'counter': 'counter', 'countered': 'opponent_counter',
            'failed_defense': 'opponent_hit', 'grabbed': 'opponent_hit',
            'clash': 'clash',
        }
        for event_type, side in pre_result_triggers or []:
            sequence.append((event_type, result_context(
                side, result=event_type,
            )))
        for timing_group in groups:
            for result_group in timing_group:
                for side in self._priority_order():
                    result = results.get(side)
                    if result in result_group:
                        sequence.append((mapping[result], result_context(
                            side, result=result,
                        )))
                    elif (
                        'failed_defense' in result_group
                        and result == 'hit'
                        and results.get(opponent(side)) == 'hit'
                    ):
                        # 동시히트(7.5.2)에서는 상대 공격도 히트했으므로 "상대 히트 시"가
                        # 유발된다(Q&A 697: 동시 히트 시 잼 데이 ③ 적용).
                        sequence.append(('opponent_hit', result_context(
                            side, result=result, mutual_hit=True,
                        )))
        # A Clash applies each attacking Technique's Hit judgment before the
        # later Clash window (rulebook p36).  This ordering matters for live
        # judgment checks such as Zephyr changing Hit to Combo before Paki
        # Defense decides whether its Clash effect is legal (Q&A 469).
        for side in self._priority_order():
            if (
                results.get(side) == 'clash'
                and _is_attack((battle.get(side) or {}).get('card'))
            ):
                sequence.append(('hit', result_context(
                    side, result='clash', clash_hit=True,
                )))
        clash_sides = battle.get('clash_sides')
        for side in self._priority_order():
            if results.get(side) == 'clash' and (
                clash_sides is None or side in clash_sides
            ):
                sequence.append(('clash', result_context(
                    side, result='clash',
                )))
        # A printed Combo judgment is itself a result-timing effect window.
        # It resolves after dodge/guard/hit-counter/clash effects but before
        # judgment FP and damage. The later Combo Time only opens card plays;
        # it must not fire the source card's "콤보 시" text a second time.
        for side in self._priority_order():
            result = results.get(side)
            entry = self.engine_state['battle'][side]
            other_entry = self.engine_state['battle'][opponent(side)]
            if (
                result in {'hit', 'counter'}
                and str((entry.get('card') or {}).get(result) or '') == '콤보'
            ):
                sequence.append(('combo', result_context(
                    side, result='combo', combo_judgment=True,
                    combo_number=1, use_context='ready',
                )))
        return sequence

    def _prepare_battle_outcomes(self):
        battle = self.engine_state['battle']
        results = battle['result']
        damage_candidates = {side: False for side in PLAYER_SIDES}
        outcomes = []
        for side in PLAYER_SIDES:
            card = battle[side]['card']
            result = results[side]
            if result in {'hit', 'counter'} and _is_attack(card):
                outcomes.append({'kind': 'fp', 'side': side, 'amount': _fp_value(card.get(result)), 'result': result})
                damage_candidates[side] = True
            elif result == 'guarded':
                outcomes.append({'kind': 'fp', 'side': side, 'amount': _fp_value(card.get('guard')), 'result': result})
            elif result == 'clash' and _is_attack(card):
                outcomes.append({'kind': 'fp', 'side': side, 'amount': _fp_value(card.get('hit')), 'result': result})
                damage_candidates[side] = True
        battle['outcome_queue'] = outcomes
        battle['damage_candidates'] = damage_candidates
        battle['damage_prepared'] = False
        battle['damage'] = {side: 0 for side in PLAYER_SIDES}

    def _prepare_battle_damage_outcomes(self):
        # 히트·카운터 시 효과로 지속 효과 카드가 막 들어왔을 수 있다(블리자드의 서리 →
        # 프로스트 베일로 혹한을 루멘 존에 배치). 데미지를 정하기 전에 지속 효과를 다시 본다.
        self._refresh_continuous_rules()
        battle = self.engine_state['battle']
        results = battle['result']
        damages = {
            side: max(0, self.card_stat(battle[side]['card'], 'damage', side))
            if (battle.get('damage_candidates') or {}).get(side) else 0
            for side in PLAYER_SIDES
        }
        damage_outcomes = []
        if results['p1'] == results['p2'] == 'clash':
            difference = damages['p1'] - damages['p2']
            if difference:
                winner = 'p1' if difference > 0 else 'p2'
                damage_outcomes.append({
                    'kind': 'damage', 'side': opponent(winner), 'amount': abs(difference),
                    'source': 'clash', 'controller': winner,
                })
        else:
            for side in self._priority_order():
                if damages[side]:
                    damage_outcomes.append({
                        'kind': 'damage', 'side': opponent(side), 'amount': damages[side],
                        'source': 'battle', 'controller': side,
                    })
        self.engine_state['battle_damage_remaining'] = len(damage_outcomes)
        battle['outcome_queue'] = damage_outcomes
        battle['damage'] = damages
        battle['damage_prepared'] = True

    def _apply_battle_outcome(self, outcome):
        side = outcome['side']
        source_side = outcome.get('controller', side)
        entry = (self.engine_state.get('battle') or {}).get(source_side) or {}
        context = {
            'controller': source_side,
            'source_card_instance_id': entry.get('instance_id'),
            'source_card': entry.get('card'),
            'result': outcome.get('result'),
        }
        if outcome['kind'] == 'fp':
            self.change_fp(side, outcome.get('amount'), source='judgment', context=context)
        else:
            self.deal_damage(
                side, outcome.get('amount'), source=outcome.get('source') or 'battle',
                context={**context, 'battle_batch': True},
            )

    def _open_combo_from_battle(self):
        battle = self.engine_state.get('battle') or {}
        suppressed = list(
            self.engine_state.pop('suppressed_battle_combos', []) or []
        )
        candidates = list(self.engine_state.pop('granted_combos', []) or [])
        for side in self._priority_order():
            entry = battle.get(side) or {}
            result = (battle.get('result') or {}).get(side)
            card = entry.get('card') or {}
            judgment_field = 'hit' if result == 'clash' else result
            if (
                result in {'hit', 'counter', 'clash'}
                and (
                    str(card.get(judgment_field) or '') == '콤보'
                    or side in (battle.get('combo_judged') or [])
                )
            ):
                candidates.append({
                    'owner': side, 'source': entry.get('instance_id'),
                    'special': False, 'combo_triggered': True,
                })
        ended_printed_combos = []
        if suppressed:
            retained = []
            for item in candidates:
                blocked = any(
                    rule.get('owner') == item.get('owner')
                    and (
                        not rule.get('source')
                        or rule.get('source') == item.get('source')
                    )
                    for rule in suppressed
                )
                if blocked:
                    self.emit('combo_skipped', item.get('owner'), {
                        'reason': 'card_effect_ended_combo_time',
                        'source_card_instance_id': item.get('source'),
                    })
                    if item.get('combo_triggered'):
                        # 인쇄된 콤보 판정으로 콤보 타임은 이미 생겼고 효과가 끝낸 것이다.
                        # 콤보 타임 종료 처리(양쪽 FP 0, 캐치 없음)를 그대로 거친다(8.2.6, 8.4.2).
                        ended_printed_combos.append(item)
                else:
                    retained.append(item)
            candidates = retained
        mutual_combo = {
            item.get('owner') for item in candidates
        } >= set(PLAYER_SIDES)
        available_candidates = []
        unavailable_printed_combos = []
        for item in candidates:
            if (
                not mutual_combo
                and not self._combo_grant_can_open(item)
            ):
                self._emit_unavailable_combo(item)
                # A printed Combo judgment has already created Combo Time,
                # even when the player cannot present the mandatory initial
                # pair.  Finish that empty Combo through the normal
                # ``combo_end`` pipeline so delayed "when Combo Time ends"
                # effects still resolve.  Effect-granted special Combos, on
                # the other hand, never open unless their pair exists.
                if item.get('combo_triggered'):
                    unavailable_printed_combos.append(item)
                continue
            available_candidates.append(item)
        candidates = available_candidates
        if not candidates:
            if unavailable_printed_combos or ended_printed_combos:
                first = (unavailable_printed_combos or ended_printed_combos)[0]
                self.engine_state['combo_queue'] = []
                self.grant_combo(
                    first['owner'], source=first.get('source'),
                    special=False, trigger_event=False,
                    announce_start=False,
                )
                self.end_combo()
                return True
            # 효과로 콤보 타임이 끝났다(열리지 않는다).
            self.engine_state.pop('combo_time', None)
            self.engine_state.pop('combo_time_sides', None)
            return False
        missed_catches = list(self.engine_state.get('granted_catches') or [])
        self.engine_state['granted_catches'] = []
        for missed in missed_catches:
            self.emit('catch_skipped', missed.get('owner'), {
                'reason': 'combo_time_started',
                'source': missed.get('source'),
            })
        if {item.get('owner') for item in candidates} >= set(PLAYER_SIDES):
            # Rulebook p25 and card Q&A: when both players receive a combo
            # result, the already-resolved ready cards are each the sole
            # 1-combo. No additional combo cards or catch window is opened.
            for side in self._priority_order():
                source = next(
                    (item.get('source') for item in candidates if item.get('owner') == side),
                    None,
                )
                self.emit('combo_started', side, {
                    'source_card_instance_id': source,
                    'special': False,
                    'mutual': True,
                })
                self.emit('combo_ended', side, {
                    'used': [],
                    'mutual': True,
                })
                if source:
                    sources = self.engine_state.setdefault('combo_source_ids', [])
                    if source not in sources:
                        sources.append(source)
            self.emit('mutual_combo_resolved', 'system', {})
            self.engine_state['step'] = 'combo_end'
            self.engine_state['pipeline'] = {
                'kind': 'mutual_combo_end', 'stage': 'owner_effects',
                'index': 0,
                'combos': [
                    {
                        'owner': side,
                        'source': next((
                            item.get('source') for item in candidates
                            if item.get('owner') == side
                        ), None),
                        'used': [], 'special': False, 'mutual': True,
                    }
                    for side in self._priority_order()
                ],
            }
            return 'mutual'
        self.engine_state['combo_queue'] = candidates[1:]
        first = candidates[0]
        self.grant_combo(
            first['owner'], source=first.get('source'),
            special=first.get('special', False),
            trigger_event=not first.get('combo_triggered'),
        )
        return True

    def queue_combo(self, owner_side, *, source=None, special=False):
        if owner_side not in PLAYER_SIDES:
            raise EngineError('콤보 대상 플레이어가 올바르지 않습니다.')
        self.engine_state.setdefault('granted_combos', []).append({
            'owner': owner_side, 'source': source, 'special': bool(special),
        })
        self.emit('combo_granted', owner_side, {
            'source_card_instance_id': source, 'special': bool(special),
        })

    def suppress_battle_combo(self, owner_side, *, source=None):
        """Prevent a not-yet-open Combo time created by the ready card."""
        if owner_side not in PLAYER_SIDES:
            raise EngineError('콤보 종료 대상 플레이어가 올바르지 않습니다.')
        entry = {'owner': owner_side, 'source': source}
        suppressed = self.engine_state.setdefault(
            'suppressed_battle_combos', [],
        )
        if entry not in suppressed:
            suppressed.append(entry)
        self.emit('combo_time_ended', owner_side, {
            'source_card_instance_id': source,
            'before_open': True,
        })

    def grant_combo(
        self, owner_side, *, source=None, special=False, trigger_event=True,
        use_context='ready', announce_start=True,
    ):
        # A normal Hit/Counter Combo source is the already-used 1-combo and
        # therefore goes to the List.  An effect-created special Combo uses
        # newly presented 1/2-combo cards; its Defense source returns to Hand
        # during ordinary battle cleanup (Q&A 455).
        if source and not special:
            sources = self.engine_state.setdefault('combo_source_ids', [])
            if source not in sources:
                sources.append(source)
        source_card = self._find_card(source) if source and not special else None
        source_speed = (
            self.card_stat(
                source_card, 'frame', owner_side, include_fp=False,
            )
            if source_card and _is_attack(source_card) else None
        )
        # 「콤보 타임 중 1장」(파키 디펜스 ②)은 콤보 타임마다 새로 센다.
        self._reset_usage('combo')
        self.engine_state['combo'] = {
            'owner': owner_side, 'source': source, 'special': bool(special),
            'used': [], 'next_penalty': 0 if special else 100,
            'proposal_submitted': False,
            **({'last_speed': source_speed} if source_speed is not None else {}),
        }
        self.engine_state['step'] = 'combo'
        if announce_start:
            self.emit('combo_started', owner_side, {
                'source_card_instance_id': source,
                'special': bool(special),
            })
        if trigger_event:
            combo_context = {
                'controller': owner_side,
                'source_card_instance_id': source,
                'special_combo': bool(special),
            }
            if source_card:
                combo_context['source_card'] = fast_deepcopy(source_card)
            if not special:
                # A printed Hit/Counter Combo begins with its ready Technique
                # already used as the first Combo card.  Lumen/passive effects
                # that react specifically to 1-Combo must see the same context
                # as source-card Combo effects.  Effect-created special Combos
                # have not used a first card yet and intentionally omit it.
                combo_context.update({
                    'combo_judgment': True,
                    'combo_number': 1,
                    'use_context': str(use_context or 'ready'),
                })
            self._fire('combo', combo_context)
        if announce_start and not special:
            # 콤보 타임 진입 시(2·3콤보를 제시하기 전). 드리프트 컨버전처럼 이번
            # 콤보를 잇는 방법을 바꾸는 효과(availability_combo_grant)는 여기서 묻지
            # 않고, 3콤보 기술을 이을 때 그 효과로만 이을 수 있으면 자동으로 쓴다
            # (_apply_combo_link_grant, Q-AUTO-030).
            entry_context = {
                'controller': owner_side,
                'source_card_instance_id': source,
                'combo_number': 1,
                'special_combo': False,
            }
            if source_card:
                entry_context['source_card'] = fast_deepcopy(source_card)
            self._fire('combo_time_start', entry_context)

    def _combo_grant_can_open(self, item):
        """Return whether a newly opened Combo has its mandatory first pair.

        Production rulesets must be able to present both initial cards at
        once.  The synthetic automatic-effect review ruleset is the sole
        exception for normal Combos: it intentionally isolates one arbitrary
        Combo slot without manufacturing unrelated filler cards.  Special
        Combos always require their two-card proposal, including in reviews.
        """
        if not isinstance(item, dict):
            return False
        special = bool(item.get('special'))
        if (
            not special
            and self._combo_review_isolation()
        ):
            return True
        if self._combo_has_legal_initial_pair(
            item.get('owner'), source=item.get('source'), special=special,
        ):
            return True
        # 그대로는 2·3콤보 조합이 없어도, 콤보 타임 진입 시 효과(드리프트
        # 컨버전)를 적용하면 이을 수 있다면 콤보 타임에 들어간다.
        return not special and self._combo_entry_grant_available(
            item.get('owner'), source=item.get('source'),
        )

    def _combo_link_grant_sources(self, role):
        """콤보를 잇는 방법을 바꾸는 효과(드리프트 컨버전) 중 지금 쓸 수 있는 것.

        ``availability_combo_grant``가 있고 콤보 타임 진입 시 유발하는 효과다. 콤보 타임 진입
        때 묻지 않고, 2콤보 기술을 고른 뒤 3콤보 기술을 이을 때 그 효과 없이는 이을 수 없는
        카드를 고르면 자동으로 쓴다. (카드, 효과) 목록을 돌려준다.
        """
        if role not in PLAYER_SIDES:
            return []
        from .effects import _ability_limit_key
        sources = []
        for zone_name, cards in self.state['players'][role]['zones'].items():
            for card in cards:
                definition = self._definition_for_card(card)
                for ability in definition.get('abilities') or []:
                    spec = ability.get('availability_combo_grant')
                    trigger = ability.get('trigger') or {}
                    events = set(trigger.get('events') or [trigger.get('event')])
                    if not spec or 'combo_time_start' not in events:
                        continue
                    if zone_name not in (ability.get('active_zones') or ['battle']):
                        continue
                    if (
                        card.get('numbered_effects_negated')
                        and ability.get('kind') == 'effect'
                    ):
                        continue
                    context = {
                        'controller': role, 'player': role,
                        'opponent': opponent(role),
                        'event_controller': role,
                        'source_card': card,
                        'source_card_instance_id': card.get('instance_id'),
                        'combo_number': 1, 'special_combo': False,
                    }
                    limit = ability.get('limit') or {}
                    if limit:
                        scope = str(limit.get('scope') or 'game')
                        key = _ability_limit_key(ability, context)
                        used = (
                            ((self.engine_state.get('usage') or {}).get(scope) or {})
                            .get(role) or {}
                        ).get(key, 0)
                        if _number(used) >= _number(limit.get('max', 1)):
                            continue
                    if not condition_matches(
                        ability.get('condition'), self.state, context,
                    ):
                        continue
                    sources.append((card, ability))
        return sources

    def _combo_entry_grant_available(self, role, *, source=None):
        for card, ability in self._combo_link_grant_sources(role):
            if self._combo_has_legal_initial_pair(
                role, source=source,
                extra_modifiers=self._combo_grant_previews(
                    ability.get('availability_combo_grant'), role,
                    card.get('instance_id'),
                ),
            ):
                return True
        return False

    @staticmethod
    def _combo_grant_previews(spec, role, source_id):
        previews = []
        for modifier in (spec or {}).get('modifiers') or []:
            resolved = fast_deepcopy(modifier)
            resolved.update({
                'op': 'modify_combo', 'controller': role, 'player': role,
                'source': source_id, 'proposal_preview': True,
            })
            previews.append(resolved)
        return previews

    def combo_grant_available(self, spec, context=None):
        """availability_combo_grant: 이 콤보 변경을 적용하면 2·3콤보를 함께 제시할 수 있는가."""
        if not spec:
            return True
        context = context or {}
        role = context.get('controller')
        combo = self.engine_state.get('combo') or {}
        if (
            role not in PLAYER_SIDES or combo.get('owner') != role
            or combo.get('proposal_submitted')
        ):
            return False
        if self._combo_third_card_alone(combo):
            return bool(self._combo_actions_once(
                role, self._combo_with_grant_preview(
                    combo, spec, role, context.get('source_card_instance_id'),
                ),
            ))
        if combo.get('used') or combo.get('special'):
            return False
        return self._combo_has_legal_initial_pair(
            role, source=combo.get('source'),
            extra_modifiers=self._combo_grant_previews(
                spec, role, context.get('source_card_instance_id'),
            ),
        )

    def _combo_third_card_alone(self, combo):
        """3콤보 한 장만 따로 이을 차례인가.

        기술의 콤보 판정으로 연 콤보는 2·3콤보를 함께 내지만, 효과로 연 콤보(여제의 영역 등)는
        1·2콤보를 함께 낸 뒤 3콤보를 한 장 잇는다(룰 8.4.3, Q&A 455·468).
        """
        return bool(
            (combo or {}).get('special') and (combo or {}).get('used')
            and self._next_combo_number(combo) == 3
        )

    def _combo_with_grant_preview(self, combo, spec, role, source_id):
        granted = fast_deepcopy(combo)
        granted['proposal_modifiers'] = [
            *(combo.get('proposal_modifiers') or []),
            *self._combo_grant_previews(spec, role, source_id),
        ]
        return granted

    def _combo_review_isolation(self):
        """Whether a review intentionally models one arbitrary Combo slot."""
        return bool(
            str(self.ruleset.get('version') or '') == 'automatic-effect-v2'
            and str(self.ruleset.get('review_execution_mode') or '')
            not in {'battle_pipeline', 'catch_pipeline'}
        )

    def _emit_unavailable_combo(self, item):
        item = item if isinstance(item, dict) else {'owner': item}
        self.emit('combo_skipped', item.get('owner'), {
            'reason': (
                'special_combo_requires_pair'
                if item.get('special')
                else 'normal_combo_requires_two_cards'
            ),
            'source_card_instance_id': item.get('source'),
        })

    def _next_available_combo(self, queue):
        """Pop invalid grants until an initial two-card proposal is possible."""
        while queue:
            raw = queue.pop(0)
            if isinstance(raw, dict):
                item = raw
            else:
                item = {
                    'owner': raw,
                    'source': (
                        (self.engine_state.get('battle') or {}).get(raw) or {}
                    ).get('instance_id'),
                    'special': False,
                }
            if self._combo_grant_can_open(item):
                return item
            self._emit_unavailable_combo(item)
        return None

    def end_combo(self):
        combo = self.engine_state.get('combo')
        if not combo:
            return
        self._return_presented_combo_cards(combo)
        # 콤보에서 고른 속도는 그 콤보 타임까지만 적용한다. 콤보 타임 종료 시 효과
        # (엔드리스 발라레 ② 등)로 어느 영역에 가더라도 원래 속도로 돌아온다.
        self.engine_state['modifiers'] = [
            item for item in self.engine_state.get('modifiers') or []
            if not item.get('combo_selected_speed')
        ]
        self.emit('combo_ended', combo.get('owner'), {'used': combo.get('used') or []})
        self.engine_state['combo'] = None
        self.engine_state['step'] = 'combo_end'
        self.engine_state['pipeline'] = {
            'kind': 'combo_end', 'stage': 'owner_effects',
            'combo': fast_deepcopy(combo),
        }

    def _advance_combo_end_pipeline(self, pipeline):
        combo = pipeline.get('combo') or {}
        owner = combo.get('owner')
        combo_used = fast_deepcopy(combo.get('used') or [])
        combo_card_instance_ids = [
            *([combo.get('source')] if combo.get('source') else []),
            *combo_used,
        ]
        combo_total_used_count = len(dict.fromkeys(
            instance_id for instance_id in combo_card_instance_ids
            if instance_id
        ))
        context = {
            'controller': owner, 'combo_owner': owner,
            'combo_used': combo_used,
            # ``combo_used_count`` is kept as the number of cards added after
            # the starter for saved rulesets.  Printed text that counts every
            # Technique used in the Combo, including its 1-Combo starter,
            # uses the explicit total below.
            'combo_used_count': len(combo_used),
            'combo_total_used_count': combo_total_used_count,
            'source_card_instance_id': combo.get('source'),
            'combo_card_instance_ids': combo_card_instance_ids,
        }
        if pipeline.get('stage') == 'owner_effects':
            pipeline['stage'] = 'opponent_effects'
            self._fire('combo_end', context)
            return not self.is_waiting
        if pipeline.get('stage') == 'opponent_effects':
            pipeline['stage'] = 'finish'
            self._fire('opponent_combo_end', context)
            return not self.is_waiting
        # Q&A 171: after all Combo-end windows resolve, both FP values are
        # cleared before the next Combo grant or Catch window is opened.
        for side in PLAYER_SIDES:
            self.set_fp(side, 0, source='combo_cleanup')
        self.engine_state.pop('combo_time', None)
        self.engine_state.pop('combo_time_sides', None)
        self._return_borrowed_combo_cards(combo)
        self._expire_modifiers('combo')
        self.engine_state['pipeline'] = None
        queue = list(self.engine_state.get('combo_queue') or [])
        queue.extend(self.engine_state.pop('granted_combos', []) or [])
        self.engine_state['combo_queue'] = queue
        next_combo = self._next_available_combo(queue)
        if next_combo:
            self.grant_combo(
                next_combo.get('owner'), source=next_combo.get('source'),
                special=next_combo.get('special', False),
                trigger_event=not next_combo.get('combo_triggered'),
            )
            return True
        if self.engine_state.pop('resume_catch_after_combo', False):
            self._continue_catch_queue()
            return True
        self._open_catch_or_cleanup()
        return True

    def _advance_mutual_combo_end_pipeline(self, pipeline):
        """Resolve both own Combo-end windows before opponent windows.

        A mutual Combo consists only of the two already-resolved Ready cards,
        but delayed effects still observe that each player completed a Combo
        Time.  Own Combo-end effects are resolved first for both players so a
        delayed return such as West Wind Zephyr cannot be pre-empted by its
        opponent-Combo break effect (Q&A 433).
        """
        combos = pipeline.get('combos') or []
        stage = pipeline.get('stage')
        index = _number(pipeline.get('index'))
        if stage in {'owner_effects', 'opponent_effects'}:
            if index >= len(combos):
                pipeline['stage'] = (
                    'opponent_effects'
                    if stage == 'owner_effects' else 'finish'
                )
                pipeline['index'] = 0
                return True
            combo = combos[index]
            pipeline['index'] = index + 1
            owner = combo.get('owner')
            context = {
                'controller': owner, 'combo_owner': owner,
                'combo_used': [], 'combo_used_count': 0,
                'combo_total_used_count': 1 if combo.get('source') else 0,
                'source_card_instance_id': combo.get('source'),
                'combo_card_instance_ids': [
                    combo.get('source'),
                ] if combo.get('source') else [],
                'mutual': True,
            }
            self._fire(
                'combo_end' if stage == 'owner_effects'
                else 'opponent_combo_end',
                context,
            )
            return not self.is_waiting
        for side in PLAYER_SIDES:
            self.set_fp(side, 0, source='mutual_combo_cleanup')
        self.engine_state.pop('combo_time', None)
        self.engine_state.pop('combo_time_sides', None)
        self._expire_modifiers('combo')
        self.engine_state['pipeline'] = None
        self._cleanup_battle()
        return not self.is_waiting

    @staticmethod
    def _without_redundant_speed_ignore(actions):
        """같은 카드·속도·보정 선택을 그냥 쓸 수 있으면 속도 무시(비용 지불) 선택지는 빼고 보인다.

        이단처형 ②(패 3장을 버리면 원하는 속도)처럼 속도 무시는 비용을 내는 선택이다. 원래 속도로
        이을 수 있는데도 같은 속도의 속도 무시 선택지를 함께 보이면, 고르는 창에 같은 이름의
        선택지가 겹쳐 일반 사용을 찾기 어렵다.
        """
        def key(action):
            payload = action.get('payload') or {}
            proposal = payload.get('proposal') or payload
            ids = proposal.get('card_instance_ids') or [proposal.get('card_instance_id')]
            speeds = proposal.get('combo_speeds') or [proposal.get('combo_speed')]
            ignores = proposal.get('ignore_damage_penalty')
            if not isinstance(ignores, list):
                ignores = [ignores]
            speed_ignores = proposal.get('ignore_speed')
            if not isinstance(speed_ignores, list):
                speed_ignores = [speed_ignores]
            return (
                action.get('type'), tuple(ids), tuple(_number(v) for v in speeds),
                tuple(bool(v) for v in ignores),
            ), any(bool(v) for v in speed_ignores)

        plain = {
            base for action in actions
            for base, speed_ignore in [key(action)]
            if not speed_ignore
        }
        return [
            action for action in actions
            if not (key(action)[1] and key(action)[0] in plain)
        ]

    def _combo_actions(self, role, combo, *, staged=False, first_pair_only=False):
        """콤보 제시 행동 목록.

        ``first_pair_only``: 2장을 함께 내는 조합이 하나라도 있는지만 볼 때(콤보 타임을
        열 수 있는가) 첫 조합을 찾는 즉시 멈춘다. 조합 수가 많은 덱(리타)에서는 모든
        조합과 뒤쪽 기술 시뮬레이션을 끝까지 만드느라 명령 하나가 수십 초 걸렸다.
        """
        if combo.get('proposal_submitted'):
            return []
        actions = self._combo_actions_once(
            role, combo, staged=staged, first_pair_only=first_pair_only,
        )
        third_alone = self._combo_third_card_alone(combo)
        if combo.get('owner') != role or self._combo_review_isolation() or not (
            third_alone
            or (staged and not combo.get('special') and not (combo.get('used') or []))
        ):
            return actions
        if first_pair_only and actions:
            return actions
        grant = next(iter(self._combo_link_grant_sources(role)), None)
        if grant is None:
            return actions
        card, ability = grant
        granted = self._combo_actions_once(
            role, self._combo_with_grant_preview(
                combo, ability.get('availability_combo_grant'), role,
                card.get('instance_id'),
            ),
            staged=staged, first_pair_only=first_pair_only,
        )
        link = {
            'card_instance_id': card.get('instance_id'),
            'ability_id': ability.get('id'),
            'card_name': card.get('name') or '',
        }
        if third_alone:
            return self._merge_combo_third_link_actions(actions, granted, link)
        return self._merge_combo_link_actions(actions, granted, link)

    def _merge_combo_third_link_actions(self, actions, granted, link):
        """효과로 연 콤보의 3콤보에, 드리프트 컨버전을 써야만 이을 수 있는 카드를 더한다."""
        def card_id(action):
            return (action.get('payload') or {}).get('card_instance_id')

        normal = {card_id(action) for action in actions}
        merged = list(actions)
        for action in granted:
            if action.get('type') != 'play_combo_card' or card_id(action) in normal:
                continue
            payload = fast_deepcopy(action.get('payload') or {})
            payload['link_grant'] = {
                'card_instance_id': link['card_instance_id'],
                'ability_id': link['ability_id'],
            }
            ui = {
                key: value for key, value in action.items()
                if key not in {'action_id', 'type', 'label', 'payload'}
            }
            merged.append(self._action(
                'play_combo_card',
                label=f'{action.get("label")} · {link["card_name"] or "효과"} 사용',
                payload=payload, **ui,
            ))
        return merged

    def _combo_actions_once(self, role, combo, *, staged=False, first_pair_only=False):
        try:
            return self._combo_actions_impl(
                role, combo, staged=staged, first_pair_only=first_pair_only,
            )
        except _ComboPairFound as found:
            return [found.action]

    def _merge_combo_link_actions(self, actions, granted, link):
        """드리프트 컨버전을 적용해야만 이을 수 있는 선택지를 덧붙인다.

        첫 카드 목록에는 그 효과로만 이을 수 있는 첫 카드를 더하고, 이을 카드 목록에는
        그 효과 없이는 이을 수 없는 3콤보 카드만 더한다(고르면 자동으로 효과를 쓴다).
        """
        def first_key(action):
            payload = action.get('payload') or {}
            return (
                payload.get('card_instance_id'), _number(payload.get('combo_speed')),
                bool(payload.get('ignore_damage_penalty')),
                bool(payload.get('ignore_speed')),
            )

        merged = [action for action in actions if action.get('type') != 'cancel_combo_first']
        if any(action.get('type') == 'select_combo_first' for action in granted):
            known = {
                first_key(action) for action in merged
                if action.get('type') == 'select_combo_first'
            }
            for action in granted:
                if action.get('type') == 'select_combo_first' and first_key(action) not in known:
                    merged.append(action)
                    known.add(first_key(action))
            return merged
        normal_followups = {
            (action.get('payload') or {}).get('card_instance_id')
            for action in merged if action.get('type') == 'select_combo_followup'
        }
        added = False
        for action in granted:
            if action.get('type') == 'select_combo_followup':
                payload = fast_deepcopy(action.get('payload') or {})
                if payload.get('card_instance_id') in normal_followups:
                    continue
                payload['proposal']['link_grant'] = {
                    'card_instance_id': link['card_instance_id'],
                    'ability_id': link['ability_id'],
                }
                ui = {
                    key: value for key, value in action.items()
                    if key not in {'action_id', 'type', 'label', 'payload'}
                }
                merged.append(self._action(
                    'select_combo_followup',
                    label=f'{action.get("label")} · {link["card_name"] or "효과"} 사용',
                    payload=payload, **ui,
                ))
                added = True
            elif action.get('type') in {'play_combo_pair', 'play_combo_sequence'} and not merged:
                merged.append(action)
        if any(action.get('type') == 'select_combo_followup' for action in merged):
            merged.append(self._action('cancel_combo_first', label='첫 카드 다시 선택'))
        return merged

    def _apply_combo_link_grant(self, role, grant, *, play=None):
        """3콤보를 잇기 직전에 드리프트 컨버전처럼 콤보를 잇는 방법을 바꾸는 효과를 쓴다."""
        sources = {
            (card.get('instance_id'), ability.get('id'))
            for card, ability in self._combo_link_grant_sources(role)
        }
        key = (grant.get('card_instance_id'), grant.get('ability_id'))
        if key not in sources:
            raise IllegalAction('이 콤보를 잇는 효과를 지금 쓸 수 없습니다.')
        combo = self.engine_state.get('combo') or {}
        modifiers_before = len(self.engine_state.get('modifiers') or [])
        context = {
            'controller': role,
            'source_card_instance_id': combo.get('source'),
            'combo_number': max(1, self._next_combo_number(combo) - 1),
            'special_combo': bool(combo.get('special')),
            'combo_link_grant': grant.get('card_instance_id'),
        }
        self._fire('combo_time_start', context)
        self.resolver.drain()
        if self.engine_state.get('pending_decision') or self.engine_state.get('resolution_queue'):
            if play is None:
                raise IllegalAction('콤보를 잇는 효과를 처리하는 중 선택이 필요합니다.')
            # 브레이크로 유발된 다른 효과가 선택을 요구했다. 선택과 남은 효과가 끝난 뒤 잇는다.
            self.engine_state['combo_link_pending'] = {
                'role': role, 'grant': fast_deepcopy(grant),
                'modifiers_before': modifiers_before, 'play': fast_deepcopy(play),
            }
            return 'pending'
        return self._finish_combo_link_grant(role, grant, modifiers_before)

    def _finish_combo_link_grant(self, role, grant, modifiers_before):
        applied = len(self.engine_state.get('modifiers') or []) > modifiers_before
        if not applied:
            self.emit('combo_link_grant_failed', role, {
                'card_instance_id': grant.get('card_instance_id'),
            })
        return applied

    def _resume_combo_link(self):
        """Play the 3-Combo whose link effect waited for a decision (``combo_link_pending``)."""
        pending = self.engine_state.pop('combo_link_pending', None)
        if not pending:
            return False
        role = pending.get('role')
        combo = self.engine_state.get('combo') or {}
        if (
            self.engine_state.get('status') != 'running'
            or combo.get('owner') != role
            or not self._finish_combo_link_grant(role, pending.get('grant') or {}, pending.get('modifiers_before') or 0)
        ):
            return True
        play = pending.get('play') or {}
        self._play_combo(
            role, list(play.get('card_ids') or []), list(play.get('combo_speeds') or []),
            list(play.get('ignore_damage_penalty') or []), list(play.get('ignore_speed') or []),
        )
        return True

    def _combo_actions_impl(self, role, combo, *, staged=False, first_pair_only=False):
        # A normal Combo begins by presenting its 2- and 3-Combo Techniques
        # together.  After both cards have finished through ``after_use``,
        # later extensions are offered one card at a time.  Effect-created
        # special Combos likewise present their 1/2-Combo pair together and
        # never expose an incomplete one-card proposal.
        # Card-definition reviews deliberately isolate one arbitrary Combo
        # slot. They use a synthetic ruleset version and retain the wider
        # enumerator so a card's own rule can be tested without inventing
        # unrelated filler cards. Real sessions always use the staged sizes.
        review_isolation = self._combo_review_isolation()
        proposal_size = (
            None if review_isolation and not combo.get('special')
            else (2 if not (combo.get('used') or []) else 1)
        )
        if (
            combo.get('special') and (combo.get('used') or [])
            and not self._special_combo_continues(role, combo)
        ):
            return []
        base_cards = []
        # Enumerate every owned zone and let ``_combo_zone_allowed`` enforce
        # the actual grant.  Restricting this seed list to the ordinary four
        # zones made effects that explicitly grant Combo use from Break (or a
        # future zone) impossible to select even though their modifier was
        # otherwise valid.
        for zone_cards in self.state['players'][role]['zones'].values():
            for card in zone_cards:
                if _is_attack(card) and not _is_special(card):
                    base_cards.append(card)
        for modifier in self.engine_state.get('modifiers') or []:
            if (
                modifier.get('op') != 'modify_combo'
                or modifier.get('borrow_from') != 'opponent'
                or (modifier.get('player') or modifier.get('controller')) != role
            ):
                continue
            for zone in modifier.get('allow_zones') or ['list']:
                for card in self._zone(opponent(role), zone):
                    if _is_attack(card) and not _is_special(card) and card not in base_cards:
                        base_cards.append(card)

        actions = []
        followup_engines = {}
        # 첫 카드를 고르기 전의 단계 제시는 첫 카드(속도·보정·속도 무시 선택까지)마다
        # 이어질 카드가 하나라도 있는지만 쓴다. 하나 찾으면 그 첫 카드의 나머지 조합은
        # 만들지 않는다.
        first_card_only = bool(
            staged and not review_isolation and not (combo.get('used') or [])
            and not combo.get('initial_selection')
        )
        first_keys_with_pair = set()
        # 이어질 카드를 확인하려면 첫 카드의 처리를 시뮬레이션해야 하는 경우(사용 조건,
        # 사용 후 효과로 열리는 존 등), 첫 카드 목록에서는 시뮬레이션하지 않고 일단 제시한다.
        # 실제로 이어질 카드가 있는지는 그 첫 카드를 고를 때 한 장만 확인한다
        # (select_combo_first). 리타처럼 첫 카드마다 시뮬레이션하면 명령 하나가 수 초 걸렸다.
        lazy_first_keys = set()
        first_entries = {}
        dead_first_keys = {
            (
                item[0], _number(item[1]), bool(item[2]), bool(item[3]),
            )
            for item in combo.get('dead_first_keys') or []
            if isinstance(item, (list, tuple)) and len(item) == 4
        } if first_card_only else set()
        # 첫 카드를 고른 뒤에는 그 카드(같은 속도·선택)로 시작하는 조합만 쓴다.
        selected_first = (
            combo.get('initial_selection') or {}
            if staged and not review_isolation and not (combo.get('used') or [])
            else {}
        )
        selected_key = (
            selected_first.get('card_instance_id'),
            _number(selected_first.get('combo_speed')),
            bool(selected_first.get('ignore_damage_penalty')),
            bool(selected_first.get('ignore_speed')),
        ) if selected_first else None

        def first_key(proposed_cards, speeds, ignores, speed_ignores):
            return (
                proposed_cards[0].get('instance_id'), _number(speeds[0]),
                bool(ignores[0]), bool(speed_ignores[0]),
            )

        def followup_engine(first_card, speed, ignore, speed_ignore):
            key = (
                first_card.get('instance_id'), speed, bool(ignore),
                bool(speed_ignore),
            )
            if key not in followup_engines:
                followup_engines[key] = self._simulate_combo_first_card(
                    role, first_card.get('instance_id'), speed, ignore,
                    speed_ignore, combo,
                )
            return followup_engines[key]

        def candidate_cards(projected):
            cards = list(base_cards)
            known_ids = {
                card.get('instance_id') for card in cards
                if card.get('instance_id')
            }
            for modifier in projected.get('proposal_modifiers') or []:
                if (
                    modifier.get('op') != 'modify_combo'
                    or modifier.get('borrow_from') != 'opponent'
                    or (modifier.get('player') or modifier.get('controller')) != role
                ):
                    continue
                for zone in modifier.get('allow_zones') or ['list']:
                    for card in self._zone(opponent(role), zone):
                        instance_id = card.get('instance_id')
                        if (
                            not instance_id or instance_id in known_ids
                            or not _is_attack(card) or _is_special(card)
                        ):
                            continue
                        cards.append(card)
                        known_ids.add(instance_id)
            return cards

        def add_action(
            proposed_cards, speeds, ignores, speed_ignores,
            proposed_rule_sets,
        ):
            if proposal_size is not None and len(proposed_cards) != proposal_size:
                return
            if (
                combo.get('special') and not (combo.get('used') or [])
                and len(proposed_cards) != 2
            ):
                return
            card_ids = [card.get('instance_id') for card in proposed_cards]
            source_zones = []
            for card_id in card_ids:
                _owner, source_zone, _index, _card = self._find_location(card_id)
                source_zones.append(source_zone)
            first_combo_number = self._next_combo_number(combo)
            combo_numbers = [
                first_combo_number + index
                for index in range(len(card_ids))
            ]
            if not self._combo_together_grants_satisfied(
                combo, proposed_cards, source_zones, combo_numbers,
                proposed_rule_sets,
            ):
                return
            if any(
                speed_ignore
                and not self._combo_optional_speed_cost_affordable(
                    role, card, combo, rules,
                    proposed_ids=card_ids,
                )
                for card, speed_ignore, rules in zip(
                    proposed_cards, speed_ignores, proposed_rule_sets,
                )
            ):
                return
            labels = []
            for card, speed, ignore, speed_ignore, rules in zip(
                proposed_cards, speeds, ignores, speed_ignores,
                proposed_rule_sets,
            ):
                label = f'{card.get("name") or "카드"}({speed})'
                if ignore:
                    label = f'{label}·보정 없음'
                if speed_ignore:
                    declared_within_window = any(
                        rule.get('optional_any_speed')
                        and self._combo_rule_respects_speed_window(rule)
                        for rule in rules
                    )
                    label = (
                        f'{label}·속도 선언'
                        if declared_within_window
                        else f'{label}·속도 무시'
                    )
                labels.append(label)
            if len(card_ids) == 1:
                payload = {
                    'card_instance_id': card_ids[0],
                    'combo_speed': speeds[0],
                    'choice_speed': speeds[0],
                    'combo_number': combo_numbers[0],
                    'source_zone': source_zones[0],
                    'ignore_damage_penalty': list(ignores),
                }
                if any(speed_ignores):
                    payload['ignore_speed'] = list(speed_ignores)
                actions.append(self._action(
                    'play_combo_card', label=labels[0],
                    payload=payload,
                    card=self._private_action_card(proposed_cards[0]),
                    choice_speed=speeds[0],
                    source_zone=source_zones[0],
                    combo_number=combo_numbers[0],
                ))
                return
            action_type = 'play_combo_pair' if len(card_ids) == 2 else 'play_combo_sequence'
            payload = {
                'card_instance_ids': card_ids,
                'combo_speeds': list(speeds),
                'combo_numbers': combo_numbers,
                'source_zones': source_zones,
                'ignore_damage_penalty': list(ignores),
            }
            if any(speed_ignores):
                payload['ignore_speed'] = list(speed_ignores)
            actions.append(self._action(
                action_type, label=' → '.join(labels),
                payload=payload,
                cards=[self._private_action_card(card) for card in proposed_cards],
            ))
            if first_pair_only and action_type == 'play_combo_pair':
                raise _ComboPairFound(actions[-1])
            if first_card_only and action_type == 'play_combo_pair':
                first_keys_with_pair.add(
                    first_key(proposed_cards, speeds, ignores, speed_ignores),
                )

        def propose(
            projected, proposed_cards, speeds, ignores, speed_ignores,
            proposed_rule_sets,
        ):
            if proposed_cards:
                first_card = self._project_card_for_use(
                    proposed_cards[0], role, 'combo',
                )
                first_rules = self._combo_rules(role, first_card, combo)
                first_combo_number = self._next_combo_number(combo)
                needs_followup = bool(
                    speed_ignores[0]
                    and any(
                        rule.get('optional_any_speed')
                        and _number(rule.get('requires_followup_at_combo'))
                        == first_combo_number
                        for rule in first_rules
                    )
                    and len(proposed_cards) < 2
                )
                if not needs_followup:
                    add_action(
                        proposed_cards, speeds, ignores, speed_ignores,
                        proposed_rule_sets,
                    )
            proposal_cap = (
                2 if projected.get('special') and proposal_size is None
                else (5 if proposal_size is None else proposal_size)
            )
            if len(proposed_cards) >= proposal_cap:
                return
            used_ids = set(projected.get('used') or [])
            proposed_ids = {
                card.get('instance_id') for card in proposed_cards
                if card.get('instance_id')
            }
            if selected_key is not None and len(proposed_cards) == 1 and first_key(
                proposed_cards, speeds, ignores, speed_ignores,
            ) != selected_key:
                return
            if first_card_only and len(proposed_cards) == 1:
                key = first_key(proposed_cards, speeds, ignores, speed_ignores)
                if key in dead_first_keys:
                    return
                if key not in first_entries:
                    first_entries[key] = {
                        'speed': speeds[0],
                        'ignore': bool(ignores[0]),
                        'speed_ignore': bool(speed_ignores[0]),
                    }
            for card in candidate_cards(projected):
                if (
                    first_card_only and len(proposed_cards) == 1
                    and first_key(
                        proposed_cards, speeds, ignores, speed_ignores,
                    ) in (first_keys_with_pair | lazy_first_keys)
                ):
                    return
                instance_id = card.get('instance_id')
                if (
                    selected_key is not None and not proposed_cards
                    and instance_id != selected_key[0]
                ):
                    continue
                # A card cannot occupy two slots in one atomic proposal. A
                # card already resolved earlier in this Combo is likewise
                # excluded unless its own currently applicable rule grants
                # an explicitly limited reuse (Tempo de Deux).
                if not instance_id or instance_id in proposed_ids:
                    continue
                found_owner, found_zone, _index, live_card = self._find_location(instance_id)
                if not live_card:
                    continue
                projected_card, combo_rules, borrow_rule = (
                    self._combo_candidate_projection(
                        role, live_card, projected,
                        found_owner=found_owner, found_zone=found_zone,
                    )
                )
                if (
                    instance_id in used_ids
                    and not any(
                        self._combo_rule_allows_reuse(rule, projected_card)
                        for rule in combo_rules
                    )
                ):
                    continue
                if found_owner != role and not borrow_rule:
                    continue
                pair_check_engine = None
                if not self._combo_zone_allowed(role, live_card, found_zone, projected):
                    # 2콤보 기술의 사용 후 효과가 3콤보를 다른 존에서 쓸 수 있게
                    # 하는 경우(세이크리드 서클 ② 팔라딘: 리스트의 성녀·팔라딘
                    # 기술, Q&A 643)에는 2콤보 처리를 마친 상태로 다시 본다.
                    followup = None
                    if (
                        proposal_size == 2 and len(proposed_cards) == 1
                        and not projected.get('special')
                        and found_owner == role
                    ):
                        if first_card_only:
                            # 첫 카드 처리로 존 허용이 바뀔 수 있을 때만 일단 제시한다.
                            if self._combo_first_card_may_change_state(
                                role, proposed_cards[0],
                            ):
                                lazy_first_keys.add(first_key(
                                    proposed_cards, speeds, ignores, speed_ignores,
                                ))
                            continue
                        followup = followup_engine(
                            proposed_cards[0], speeds[0], ignores[0],
                            speed_ignores[0],
                        )
                    followup_card = (
                        followup._find_card(instance_id) if followup else None
                    )
                    if not (
                        followup_card
                        and followup._combo_zone_allowed(
                            role, followup_card, found_zone,
                            followup.engine_state.get('combo') or projected,
                        )
                    ):
                        continue
                    pair_check_engine = followup
                # 함께 제시하는 3콤보 기술은 2콤보 기술의 처리를 마친 상태에서
                # 속도와 사용 조건을 본다. 2콤보 기술의 사용 후 효과가 상태를
                # 바꾸면(다운 스탠스, Q&A 149) 3콤보 기술의 속도도 달라진다.
                if pair_check_engine is None and (
                    proposal_size == 2 and len(proposed_cards) == 1
                    and not projected.get('special')
                    and (
                        self._definition_for_card(
                            projected_card,
                        ).get('play_condition') is not None
                        or self._has_passive_use_triggers(role)
                    )
                ):
                    if not first_card_only:
                        pair_check_engine = followup_engine(
                            proposed_cards[0], speeds[0], ignores[0],
                            speed_ignores[0],
                        )
                    elif self._combo_first_card_may_change_state(
                        role, proposed_cards[0],
                    ):
                        lazy_first_keys.add(first_key(
                            proposed_cards, speeds, ignores, speed_ignores,
                        ))
                        continue
                    # 첫 카드 처리로 바뀔 것이 없으면 지금 상태로 사용 조건을 본다.
                for speed_ignore in self._combo_speed_ignore_options(
                    role, projected_card, projected,
                ):
                    if (
                        speed_ignore and any(speed_ignores)
                        and any(
                            rule.get('optional_any_speed')
                            and rule.get('counter_cost')
                            for rule in combo_rules
                        )
                    ):
                        continue
                    self._combo_followup_check_engine = pair_check_engine
                    try:
                        candidate_speeds = self._combo_speed_options(
                            role, projected_card, projected, rules=combo_rules,
                            use_optional_speed_ignore=speed_ignore,
                        )
                    finally:
                        self._combo_followup_check_engine = None
                    for speed in candidate_speeds:
                        for ignore in self._combo_penalty_options(
                            role, projected_card, projected,
                        ):
                            # A limited optional penalty waiver can be assigned
                            # to only one card in a proposed chain.
                            if ignore and any(ignores):
                                continue
                            self._combo_followup_check_engine = pair_check_engine
                            try:
                                legal = self._combo_card_legal(
                                    role, projected_card, projected,
                                    selected_speed=speed,
                                    use_optional_ignore=ignore,
                                    use_optional_speed_ignore=speed_ignore,
                                )
                            finally:
                                self._combo_followup_check_engine = None
                            if not legal:
                                continue
                            next_projected = {
                                **fast_deepcopy(projected),
                                'next_penalty': _number(
                                    projected.get('next_penalty'), 100,
                                ) + 100,
                                'last_speed': speed,
                                'used': [
                                    *(projected.get('used') or []), instance_id,
                                ],
                            }
                            next_projected['last_speed_ignored'] = bool(
                                speed_ignore
                            )
                            next_projected['counter_overrides'] = (
                                self._project_combo_counter_overrides(
                                    role, projected_card, projected, combo_rules,
                                    selected_speed=speed,
                                    use_optional_speed_ignore=speed_ignore,
                                )
                            )
                            projected_usage_counts = fast_deepcopy(
                                projected.get(
                                    'projected_limited_usage_counts',
                                ) or {}
                            )
                            if not projected_usage_counts:
                                for projected_key in projected.get(
                                    'projected_limited_usage_keys',
                                ) or []:
                                    projected_usage_counts[projected_key] = (
                                        _number(projected_usage_counts.get(
                                            projected_key,
                                        )) + 1
                                    )
                            for projected_key in self._combo_rule_usage_keys(
                                combo_rules, found_zone,
                                use_optional_ignore=ignore,
                                use_optional_speed_ignore=speed_ignore,
                            ):
                                projected_usage_counts[projected_key] = (
                                    _number(projected_usage_counts.get(
                                        projected_key,
                                    )) + 1
                                )
                            if projected_usage_counts:
                                next_projected[
                                    'projected_limited_usage_counts'
                                ] = projected_usage_counts
                                next_projected[
                                    'projected_limited_usage_keys'
                                ] = sorted(projected_usage_counts)
                            previews = self._combo_proposal_modifiers(
                                role, projected_card, projected,
                            )
                            if previews:
                                next_projected['proposal_modifiers'] = [
                                    *(projected.get('proposal_modifiers') or []),
                                    *previews,
                                ]
                            propose(
                                next_projected,
                                [*proposed_cards, live_card],
                                [*speeds, speed],
                                [*ignores, ignore],
                                [*speed_ignores, speed_ignore],
                                [*proposed_rule_sets, combo_rules],
                            )

        proposal_seed = fast_deepcopy(combo)
        # The Technique which opened Combo Time does not constrain the
        # 2-Combo speed.  The speed chain starts with the selected 2-Combo
        # Technique and is enforced for its follow-up from there.
        if not review_isolation and not (combo.get('used') or []):
            # 속도 제약에서는 빼지만, 실제 사용 후 효과는 시동 기술 속도를
            # 직전 속도로 본다(매튜드: 세츠메이 킥 8 → 2콤보 10이면 은연 +1).
            # 함께 제시하는 뒤쪽 기술의 카운터 조건 미리보기에 남겨 둔다.
            opening_speed = proposal_seed.pop('last_speed', None)
            if opening_speed is not None:
                proposal_seed['opening_speed'] = opening_speed
            if not combo.get('special'):
                proposal_seed['initial_pair_proposal'] = True
        propose(proposal_seed, [], [], [], [], [])

        # Real games stage the first proposal.  Showing every Cartesian pair
        # is both hard to use and can explode for cards with multiple legal
        # speeds.  Only first cards that have at least one legal follow-up are
        # shown.  After one is selected, only its compatible follow-up cards
        # are returned; the two cards are still committed and resolved as one
        # atomic proposal.
        if review_isolation or (combo.get('used') or []) or not staged:
            return actions
        pair_actions = [
            action for action in actions
            if action.get('type') == 'play_combo_pair'
            and len((action.get('payload') or {}).get('card_instance_ids') or []) == 2
        ]
        selected_first = combo.get('initial_selection') or {}
        if selected_first:
            followups = []
            for action in pair_actions:
                payload = action.get('payload') or {}
                ids = payload.get('card_instance_ids') or []
                speeds = payload.get('combo_speeds') or []
                ignores = payload.get('ignore_damage_penalty') or [False, False]
                speed_ignores = payload.get('ignore_speed') or [False, False]
                if not (
                    ids[0] == selected_first.get('card_instance_id')
                    and _number(speeds[0]) == _number(selected_first.get('combo_speed'))
                    and bool(ignores[0]) == bool(selected_first.get('ignore_damage_penalty'))
                    and bool(speed_ignores[0]) == bool(selected_first.get('ignore_speed'))
                ):
                    continue
                second = self._find_card(ids[1])
                if not second:
                    continue
                second_label = f'{second.get("name") or "카드"}({speeds[1]}속도)'
                # 같은 카드·속도라도 보정 없음·속도 무시 선택이 다른 행동이 있다. 이름만으로는
                # 일반 사용과 구별되지 않으므로 함께 낸 조합 라벨의 표시를 붙인다.
                pair_labels = str(action.get('label') or '').split(' → ')
                if len(pair_labels) == 2 and '·' in pair_labels[1]:
                    second_label += pair_labels[1][pair_labels[1].index('·'):]
                followups.append(self._action(
                    'select_combo_followup', label=second_label,
                    payload={
                        'card_instance_id': ids[1],
                        'choice_speed': speeds[1],
                        'combo_number': (
                            (payload.get('combo_numbers') or [2, 3])[1]
                        ),
                        'source_zone': (
                            (payload.get('source_zones') or [None, None])[1]
                        ),
                        'proposal': fast_deepcopy(payload),
                    },
                    card=self._private_action_card(second),
                    choice_speed=speeds[1],
                    source_zone=(
                        (payload.get('source_zones') or [None, None])[1]
                    ),
                    combo_number=(
                        (payload.get('combo_numbers') or [2, 3])[1]
                    ),
                ))
            if followups:
                followups.append(self._action(
                    'cancel_combo_first', label='첫 카드 다시 선택',
                ))
            return followups

        first_actions = []
        first_combo_number = self._next_combo_number(combo)
        for key, entry in first_entries.items():
            if key not in first_keys_with_pair and key not in lazy_first_keys:
                continue
            first = self._find_card(key[0])
            if not first:
                continue
            _owner, source_zone, _index, _card = self._find_location(key[0])
            speed = entry['speed']
            label = f'{first.get("name") or "카드"}({speed}속도)'
            if entry['ignore']:
                label += '·보정 없음'
            if entry['speed_ignore']:
                label += '·속도 무시'
            first_actions.append(self._action(
                'select_combo_first', label=label,
                payload={
                    'card_instance_id': key[0],
                    'combo_speed': speed,
                    'choice_speed': speed,
                    'combo_number': first_combo_number,
                    'source_zone': source_zone,
                    'ignore_damage_penalty': entry['ignore'],
                    'ignore_speed': entry['speed_ignore'],
                },
                card=self._private_action_card(first),
                choice_speed=speed,
                source_zone=source_zone,
                combo_number=first_combo_number,
            ))
        # AI용: 이 첫 카드로 시작하는 조합이 모두 「패 0장 + 겟 건너뜀」이면 첫 카드에도 표시한다.
        # 표시가 없으면 AI가 첫 카드를 고른 뒤 이을 카드를 모두 피해 취소와 재선택을 반복한다.
        if role in PLAYER_SIDES and pair_actions:
            self._annotate_combo_hand_cost(role, pair_actions)
            for action in first_actions:
                payload = action['payload']
                pairs = [
                    pair for pair in pair_actions
                    if (pair['payload'].get('card_instance_ids') or [None])[0] == payload['card_instance_id']
                    and _number((pair['payload'].get('combo_speeds') or [None])[0]) == _number(payload['combo_speed'])
                ]
                if pairs and all(pair.get('skips_get') and pair.get('hand_after') == 0 for pair in pairs):
                    action['skips_get'] = True
                    action['hand_after'] = 0
        return first_actions

    def _special_combo_continues(self, role, combo):
        """효과로 연 콤보 타임도 1·2콤보 뒤에 한 장씩 잇는다. 상한이 적혀 있으면 거기까지다.

        여제의 영역 ②는 3콤보까지, 상한이 없는 쉐프레파라시옹은 계속 잇는다(Q-AUTO-037).
        """
        maximum = self._combo_maximum(role, combo)
        return maximum is None or self._next_combo_number(combo) <= maximum

    def _combo_first_card_may_change_state(self, role, card):
        """콤보 첫 카드의 사용·사용 후 처리가 뒤 카드의 사용 조건이나 존 허용을 바꿀 수 있는가.

        첫 카드 목록을 시뮬레이션 없이 제시할 때 쓴다. 카드 자신이나 특성 존에 사용·사용 후
        유발 효과가 없으면 첫 카드를 처리해도 뒤 카드 판정에 쓰는 상태가 바뀌지 않는다.
        """
        if self._has_passive_use_triggers(role):
            return True
        for ability in self._definition_for_card(card).get('abilities') or []:
            ability = ability or {}
            trigger = ability.get('trigger') or {}
            events = set(trigger.get('events') or [trigger.get('event')])
            if events & {'use', 'after_use'} or ability.get('timing') in {'use', 'after_use'}:
                return True
        return False

    def _has_passive_use_triggers(self, role):
        """특성 존에 기술의 사용·사용 후에 유발하는 효과(다운 스탠스 등)가 있는가."""
        for card in self._zone(role, 'passive'):
            for ability in self._definition_for_card(card).get('abilities') or []:
                trigger = (ability or {}).get('trigger') or {}
                events = set(trigger.get('events') or [trigger.get('event')])
                if events & {'use', 'after_use'}:
                    return True
        return False

    def _combo_has_legal_initial_pair(
        self, role, *, source=None, special=False, extra_modifiers=None,
    ):
        if role not in PLAYER_SIDES:
            return False
        combo = {
            'owner': role, 'source': source, 'special': bool(special),
            'used': [], 'next_penalty': 0 if special else 100,
            'proposal_submitted': False,
        }
        if extra_modifiers:
            combo['proposal_modifiers'] = list(extra_modifiers)
        if source and not special:
            source_card = self._find_card(source)
            if source_card and _is_attack(source_card):
                combo['last_speed'] = self.card_stat(
                    source_card, 'frame', role, include_fp=False,
                )
        return any(
            action.get('type') == 'play_combo_pair'
            and len((action.get('payload') or {}).get('card_instance_ids') or []) == 2
            for action in self._combo_actions(role, combo, first_pair_only=True)
        )

    def _special_combo_has_legal_pair(self, role, *, source=None):
        return self._combo_has_legal_initial_pair(
            role, source=source, special=True,
        )

    @staticmethod
    def _next_combo_number(combo):
        return len((combo or {}).get('used') or []) + (
            1 if (combo or {}).get('special') else 2
        )

    @staticmethod
    def _current_combo_number(combo):
        return len((combo or {}).get('used') or []) + (
            0 if (combo or {}).get('special') else 1
        )

    def _combo_penalty_options(self, role, card, combo):
        rules = self._combo_rules(role, card, combo)
        return [False, True] if any(
            rule.get('optional_ignore_damage_penalty') for rule in rules
        ) else [False]

    def _combo_speed_ignore_options(self, role, card, combo):
        rules = self._combo_rules(role, card, combo)
        return [False, True] if any(
            rule.get('optional_ignore_speed') or rule.get('optional_any_speed')
            for rule in rules
        ) else [False]

    @staticmethod
    def _combo_optional_speed_cost_rule(rules):
        return next((
            rule for rule in rules or []
            if (
                rule.get('optional_any_speed')
                or rule.get('optional_ignore_speed')
            )
            and isinstance(rule.get('optional_speed_cost'), dict)
        ), None)

    def _combo_speed_cost_context(
        self, role, card, combo, *, proposed_ids=None,
    ):
        return {
            'controller': role, 'opponent': opponent(role),
            'source_card': card,
            'source_card_instance_id': card.get('instance_id'),
            'use_context': 'combo',
            'combo_proposed_card_ids': list(
                proposed_ids
                if proposed_ids is not None
                else (
                    combo.get('proposed_card_ids')
                    or combo.get('used') or []
                )
            ),
        }

    def _combo_optional_speed_cost_affordable(
        self, role, card, combo, rules, *, proposed_ids=None,
    ):
        rule = self._combo_optional_speed_cost_rule(rules)
        if not rule:
            return True
        cost = rule.get('optional_speed_cost') or {}
        selector = {
            **(cost.get('selector') or {}),
            'as_operation': cost.get('operation'),
        }
        context = self._combo_speed_cost_context(
            role, card, combo, proposed_ids=proposed_ids,
        )
        minimum = _number(resolve_value(
            selector.get('min', 1), self.state, context,
        ), 1)
        return len(self.selector_options(selector, context)) >= minimum

    def _begin_combo_optional_speed_cost(
        self, role, card, combo, rules, *, card_ids, combo_speeds,
        ignore_damage_penalty, ignore_speed, cost_paid_for=None,
    ):
        rule = self._combo_optional_speed_cost_rule(rules)
        if not rule:
            return False
        cost = rule.get('optional_speed_cost') or {}
        selector = {
            **(cost.get('selector') or {}),
            'as_operation': cost.get('operation'),
        }
        context = self._combo_speed_cost_context(role, card, combo)
        options = self.selector_options(selector, context)
        minimum = _number(resolve_value(
            selector.get('min', 1), self.state, context,
        ), 1)
        maximum = _number(resolve_value(
            selector.get('max', minimum), self.state, context,
        ), minimum)
        if len(options) < minimum:
            raise IllegalAction('콤보 속도 예외 비용을 지불할 수 없습니다.')
        self.create_decision(
            owner=role, kind='combo_speed_cost',
            prompt='콤보 속도 예외 비용으로 버릴 카드를 선택하세요.',
            options=options, minimum=minimum, maximum=maximum, default=[],
            continuation={
                'type': 'combo_speed_cost',
                'cost': fast_deepcopy(cost),
                'context': fast_deepcopy(context),
                'card_instance_id': card.get('instance_id'),
                'cost_paid_for': cost_paid_for,
                'play': {
                    'kind': 'combo', 'card_ids': list(card_ids),
                    'combo_speeds': list(combo_speeds),
                    'ignore_damage_penalty': list(ignore_damage_penalty),
                    'ignore_speed': list(ignore_speed),
                },
            },
        )
        return True

    def _play_combo(
        self, role, card_ids, combo_speeds=None, ignore_damage_penalty=None,
        ignore_speed=None,
    ):
        combo = self.engine_state.get('combo') or {}
        if combo.get('owner') != role:
            raise IllegalAction('콤보 사용자가 아닙니다.')
        if combo.get('proposal_submitted'):
            raise IllegalAction('콤보 카드는 이미 함께 제시했습니다.')
        card_ids = list(card_ids)
        # Public submissions can only reach this method through a server
        # issued action whose payload fixes the exact proposal.  Keep direct
        # calls available to deterministic card-review fixtures, which often
        # isolate a later Combo card without constructing its earlier pair.
        if (
            not card_ids or len(card_ids) > 5
            or len(card_ids) != len(set(card_ids))
        ):
            raise IllegalAction('제시한 콤보 카드 수가 올바르지 않습니다.')
        if combo.get('special') and not (combo.get('used') or []) and len(card_ids) != 2:
            raise IllegalAction('효과 콤보는 1·2콤보 두 장을 함께 제시해야 합니다.')
        if (
            combo.get('special') and (combo.get('used') or [])
            and (
                len(card_ids) != 1
                or not self._special_combo_continues(role, combo)
            )
        ):
            raise IllegalAction('효과 콤보는 상한까지 1장씩만 이을 수 있습니다.')
        combo['proposal_submitted'] = True
        combo.pop('initial_selection', None)
        combo['proposed_card_ids'] = list(card_ids)
        combo['proposal_size'] = len(card_ids)
        if (
            not combo.get('special')
            and not (combo.get('used') or [])
            and len(card_ids) == 2
        ):
            combo['initial_pair_proposal'] = True
        self.emit('combo_proposed', role, {'card_instance_ids': list(card_ids)})
        self._start_combo_card(
            role, card_ids, list(combo_speeds or []),
            list(ignore_damage_penalty or []),
            list(ignore_speed or []),
        )

    def _start_combo_card(
        self, role, card_ids, combo_speeds=None, ignore_damage_penalty=None,
        ignore_speed=None,
        *, cost_paid_for=None, speed_cost_paid_for=None,
    ):
        if not card_ids:
            self.engine_state['step'] = 'combo'
            self.engine_state['pipeline'] = None
            return
        combo_speeds = list(combo_speeds or [])
        ignore_damage_penalty = list(ignore_damage_penalty or [])
        ignore_speed = list(ignore_speed or [])
        use_optional_penalty_rule = bool(
            ignore_damage_penalty[0] if ignore_damage_penalty else False
        )
        use_optional_speed_rule = bool(
            ignore_speed[0] if ignore_speed else False
        )
        combo = self.engine_state.get('combo') or {}
        # The Ready Technique is the 1-Combo source, but its Speed does not
        # constrain the first Technique selected during Combo Time.  Keep the
        # source Speed in the authoritative state because effects such as
        # Grace still compare the actually consecutive cards; only legality
        # and declared-Speed calculation use a source-less projection.
        legality_combo = combo
        if not combo.get('special') and not (combo.get('used') or []):
            legality_combo = fast_deepcopy(combo)
            legality_combo.pop('last_speed', None)
        instance_id = card_ids[0]
        self._refresh_continuous_rules()
        found_owner, found_zone, _index, card = self._find_location(instance_id)
        presented_from = (combo.get('presented_from') or {}).get(instance_id)
        if presented_from and found_zone == 'battle':
            # 함께 제시해 먼저 배틀 존에 놓인 카드: 판정은 원래 있던 존 기준
            found_zone = presented_from
        projected_card, combo_rules, borrow_rule = (
            self._combo_candidate_projection(
                role, card, legality_combo,
                found_owner=found_owner, found_zone=found_zone,
            ) if card else (None, [], None)
        )
        if (
            not card or (found_owner != role and not borrow_rule)
            or not self._combo_zone_allowed(
                role, card, found_zone, legality_combo,
            )
            or not self._combo_card_legal(
                role, projected_card, legality_combo,
                selected_speed=combo_speeds[0] if combo_speeds else None,
                ignore_cost=cost_paid_for == instance_id,
                ignore_optional_speed_cost=(
                    speed_cost_paid_for == instance_id
                ),
                use_optional_ignore=use_optional_penalty_rule,
                use_optional_speed_ignore=use_optional_speed_rule,
            )
        ):
            if combo.get('used'):
                self.emit('combo_interrupted', role, {'reason': 'next_card_illegal', 'card_instance_id': instance_id})
                self.engine_state['pipeline'] = None
                self.end_combo()
                return
            raise IllegalAction('사용할 수 없는 콤보 카드입니다.')
        if cost_paid_for != instance_id and self._begin_play_cost(
            role, card, 'combo', {
                'kind': 'combo', 'card_ids': list(card_ids),
                'combo_speeds': list(combo_speeds), 'card_instance_id': instance_id,
                'ignore_damage_penalty': list(ignore_damage_penalty),
                'ignore_speed': list(ignore_speed),
            },
        ):
            return
        if (
            use_optional_speed_rule
            and speed_cost_paid_for != instance_id
            and self._begin_combo_optional_speed_cost(
                role, card, legality_combo, combo_rules,
                card_ids=card_ids, combo_speeds=combo_speeds,
                ignore_damage_penalty=ignore_damage_penalty,
                ignore_speed=ignore_speed,
                cost_paid_for=cost_paid_for,
            )
        ):
            return
        if use_optional_speed_rule:
            counter_rule = next((
                rule for rule in combo_rules
                if rule.get('optional_any_speed') and rule.get('counter_cost')
            ), None)
            if counter_rule:
                counter_cost = counter_rule.get('counter_cost') or {}
                counter_key = str(counter_cost.get('counter') or '')
                counter_amount = max(0, _number(counter_cost.get('amount')))
                current_count = _number(
                    self.state['players'][role].setdefault(
                        'passive_state', {},
                    ).get(counter_key, {}).get('count')
                )
                if not counter_key or current_count < counter_amount:
                    raise IllegalAction('콤보 속도 예외 비용을 지불할 수 없습니다.')
                self.change_counter(
                    role, counter_key, -counter_amount, minimum=0,
                )
                self.emit('combo_counter_cost_paid', role, {
                    'card_instance_id': instance_id,
                    'counter': counter_key, 'amount': counter_amount,
                    'selected_speed': (
                        combo_speeds[0] if combo_speeds else None
                    ),
                })
        penalty = _number(combo.get('next_penalty'), 100)
        previous_combo_card = fast_deepcopy(self._combo_last_card(combo))
        previous_combo_speed = combo.get('last_speed')
        projected_card, combo_rules, borrow_rule = self._combo_candidate_projection(
            role, card, legality_combo,
            found_owner=found_owner, found_zone=found_zone,
        )
        for rule in self._combo_rules_to_consume(
            combo_rules, found_zone,
            use_optional_ignore=use_optional_penalty_rule,
            use_optional_speed_ignore=use_optional_speed_rule,
        ):
            self._consume_limited_grant(rule, role)
            if rule.get('skip_get_on_use'):
                self.engine_state.setdefault('skip_get', {})[role] = True
                self.emit('combo_rule_get_skip_scheduled', role, {
                    'card_instance_id': instance_id,
                    'source': rule.get('source'),
                    'usage_key': self._limited_grant_key(rule),
                })
        applied_penalty = self._combo_applied_penalty(
            role, projected_card, legality_combo, penalty, rules=combo_rules,
            use_optional_ignore=use_optional_penalty_rule,
        )
        available_speeds = self._combo_speed_options(
            role, projected_card, legality_combo, rules=combo_rules,
            use_optional_speed_ignore=use_optional_speed_rule,
        )
        selected_speed = combo_speeds[0] if combo_speeds else available_speeds[0]
        damage_bonus = self._combo_damage_bonus(
            combo_rules, selected_speed,
            use_optional_speed_ignore=use_optional_speed_rule,
        )
        if presented_from:
            combo['presented_from'].pop(instance_id, None)
        else:
            self.move_card(
                instance_id, 'battle', to_player=role if borrow_rule else None,
                reason='borrowed_combo' if borrow_rule else 'combo',
                face_up=True,
            )
        if len(card_ids) > 1:
            self._present_combo_cards(role, combo, card_ids[1:])
        if borrow_rule:
            card['numbered_effects_negated'] = bool(borrow_rule.get('negate_effects', True))
            card['borrowed_combo'] = {
                'controller': role, 'original_owner': found_owner,
                'return_zone': borrow_rule.get('return_to_owner_zone_on_combo_end') or 'list',
            }
        card['face_up'] = True
        if instance_id in (combo.get('used') or []):
            # 재사용(디베르티스망 ②): 앞선 사용에서 고른 속도를 지우고 새로 고른 속도를 쓴다.
            self._drop_prior_combo_speed(instance_id)
        if selected_speed != self.card_stat(
            projected_card, 'frame', role, include_fp=False,
        ):
            self.add_modifier({
                'op': 'fix_speed', 'controller': role, 'player': role,
                'source': instance_id, 'where': {'instance_id': instance_id},
                'stat': 'frame', 'value': selected_speed, 'duration': 'battle',
                # 콤보에서 고른 속도는 콤보 타임이 끝나면 사라진다(end_combo).
                'combo_selected_speed': True,
                'override_fixed': any(
                    rule.get('any_speed')
                    or (
                        use_optional_speed_rule
                        and rule.get('optional_any_speed')
                    )
                    for rule in combo_rules
                ),
            })
        self._mark_card_used(card, role, 'combo')
        combo.setdefault('used', []).append(instance_id)
        combo_used_ids = self.engine_state.setdefault('combo_used_ids', [])
        if instance_id not in combo_used_ids:
            combo_used_ids.append(instance_id)
        combo['next_penalty'] = penalty + 100
        self.engine_state['step'] = 'combo_resolution'
        self.engine_state['pipeline'] = {
            'kind': 'combo_resolution', 'stage': 'use', 'owner': role,
            'timing_order': 'use_before_combo',
            'card_instance_id': instance_id, 'card': fast_deepcopy(card),
            'source_from_zone': found_zone,
            'penalty': penalty, 'damage': 0, 'remaining_ids': card_ids[1:],
            'remaining_speeds': combo_speeds[1:], 'combo_speed': selected_speed,
            'remaining_ignore_damage_penalty': ignore_damage_penalty[1:],
            'remaining_ignore_speed': ignore_speed[1:],
            'used_optional_ignore_damage_penalty': use_optional_penalty_rule,
            'used_optional_ignore_speed': use_optional_speed_rule,
            'combo_rules': fast_deepcopy(combo_rules),
            'previous_combo_card': previous_combo_card,
            'previous_combo_speed': previous_combo_speed,
        }
        self._refresh_continuous_rules()
        pipeline_card = self.engine_state['pipeline']['card']
        damage = max(
            0,
            self.card_stat(pipeline_card, 'damage', role)
            - applied_penalty + damage_bonus,
        )
        self.engine_state['pipeline']['damage'] = damage
        self._record_combo_damage_adjustment(instance_id, damage_bonus - applied_penalty)
        self.emit('combo_card_used', role, {
            'card_instance_id': instance_id, 'damage': damage,
            # 재생 화면이 보정 무시(아리나 바트망 6콤보 이후 등)를 연출할 수 있게 알려 준다.
            # 이오몽의 캐릭터 도전(play_feats.TenLongtails)도 이 값을 센다.
            'penalty_ignored': applied_penalty < penalty,
        })

    def _record_combo_damage_adjustment(self, instance_id, adjustment):
        """콤보로 쓴 기술의 데미지 보정(보정·보너스 합). 화면의 카드 데미지 표시(stat_changes)가 쓴다.

        "콤보 시, 이 기술의 데미지+300"처럼 효과가 카드 데미지를 바꾼 뒤에도 표시가 보정을 잃지 않게
        콤보 상태에 남긴다. 콤보가 끝나면 콤보 상태와 함께 사라진다.
        """
        combo = self.engine_state.get('combo')
        if not combo or not instance_id:
            return
        combo.setdefault('damage_adjustments', {})[str(instance_id)] = _number(adjustment)

    def _present_combo_cards(self, role, combo, card_ids):
        """Put every Technique of one Combo proposal on the Battle Zone first.

        The 1-Combo and 2-Combo Techniques are placed together and each one's
        effects then resolve while both are on the Battle Zone; the later cards
        are not left in hand during the earlier card's resolution.  The zone a
        presented card came from is kept so its own legality (zone permissions,
        costs) is still judged from there when its turn comes.
        """
        presented = combo.setdefault('presented_from', {})
        for other_id in card_ids:
            if other_id in presented:
                continue
            other_owner, other_zone, _other_index, other = self._find_location(other_id)
            if not other or other_owner != role or other_zone == 'battle':
                continue
            presented[other_id] = other_zone
            self.move_card(other_id, 'battle', reason='combo_presented', face_up=True)

    def _return_presented_combo_cards(self, combo):
        """A presented Combo card that never resolved goes back where it came from."""
        presented = (combo or {}).get('presented_from') or {}
        used = set((combo or {}).get('used') or [])
        for instance_id, from_zone in list(presented.items()):
            if instance_id in used:
                continue
            _owner, zone, _index, card = self._find_location(instance_id)
            if card and zone == 'battle':
                self.move_card(
                    instance_id, from_zone, reason='combo_presentation_returned',
                    _skip_effect_checks=True,
                )
        if combo:
            combo['presented_from'] = {}

    def _return_borrowed_combo_cards(self, combo):
        combo_owner = combo.get('owner')
        for side in PLAYER_SIDES:
            for cards in list(self.state['players'][side]['zones'].values()):
                for card in list(cards):
                    borrowed = card.get('borrowed_combo') or {}
                    if borrowed.get('controller') != combo_owner:
                        continue
                    instance_id = card.get('instance_id')
                    original_owner = borrowed.get('original_owner')
                    return_zone = borrowed.get('return_zone') or 'list'
                    self.move_card(
                        instance_id, return_zone, to_player=original_owner,
                        reason='borrowed_combo_return',
                    )
                    returned = self._find_card(instance_id)
                    if returned:
                        returned.pop('borrowed_combo', None)
                        returned.pop('numbered_effects_negated', None)
                    self.emit('borrowed_combo_returned', combo_owner, {
                        'card_instance_id': instance_id,
                        'owner': original_owner, 'zone': return_zone,
                    })

    def _advance_combo_pipeline(self, pipeline):
        combo = self.engine_state.get('combo')
        if not combo:
            self.engine_state['pipeline'] = None
            return False
        role, card = pipeline['owner'], pipeline['card']
        context = {
            'controller': role, 'source_card_instance_id': pipeline['card_instance_id'],
            'source_card': card, 'combo': True, 'use_context': 'combo',
            'source_from_zone': pipeline.get('source_from_zone'),
            'combo_number': self._current_combo_number(combo),
            'combo_speed': pipeline.get('combo_speed'),
            'combo_previous_card': fast_deepcopy(
                pipeline.get('previous_combo_card'),
            ),
            'combo_previous_speed': pipeline.get('previous_combo_speed'),
            'combo_proposed_card_ids': list(
                combo.get('proposed_card_ids') or []
            ),
            'combo_speed_ignored': bool(
                pipeline.get('used_optional_ignore_speed')
            ),
        }
        if combo.get('special') and context['combo_number'] == 1:
            # 효과로 연 콤보 타임은 처음 낸 기술이 1콤보다(Q&A 455). "이 기술이 1콤보라면"
            # (배드 캐쳐 등)은 콤보 판정으로 연 1콤보와 똑같이 적용한다.
            context['combo_judgment'] = True
        stage = pipeline['stage']
        use_before_combo = (
            pipeline.get('timing_order') == 'use_before_combo'
        )
        if stage == 'use':
            # Current rules resolve a Technique's ordinary ``사용 시`` window
            # before its ``콤보 시`` window.  Pipelines saved before this
            # ordering was introduced have no marker and retain their old
            # resume path instead of replaying an already-resolved timing.
            pipeline['stage'] = 'combo' if use_before_combo else 'hit'
            self._fire('use', context)
            return not self.is_waiting
        if stage == 'combo':
            pipeline['stage'] = 'combo_window'
            self._fire('combo', {**context, 'source_only_event': True})
            return not self.is_waiting
        if stage == 'combo_window':
            pipeline['stage'] = 'hit' if use_before_combo else 'use'
            self._fire('combo_window', context)
            return not self.is_waiting
        if stage == 'hit':
            if (
                not pipeline.get('continue_after_source_left')
                and not self._find_card(
                    pipeline['card_instance_id'], owner=role, zone='battle',
                )
            ):
                return self._interrupt_combo_resolution(pipeline, 'source_card_left_battle')
            pipeline['stage'] = 'damage'
            # A Technique used during Combo Time resolves its Combo/use/after-
            # use timings and damage, but it does not create a new Hit or
            # Counter timing.  Its printed Hit judgment still supplies FP in
            # the damage stage below.  Keep this legacy ``hit`` pipeline stage
            # so sessions persisted mid-resolution can resume safely.
            return True
        if stage == 'damage':
            if (
                not pipeline.get('continue_after_source_left')
                and not self._find_card(
                    pipeline['card_instance_id'], owner=role, zone='battle',
                )
            ):
                return self._interrupt_combo_resolution(pipeline, 'source_card_left_battle')
            pipeline['stage'] = 'after_use'
            rules_combo = fast_deepcopy(combo)
            used = list(rules_combo.get('used') or [])
            if used and used[-1] == pipeline.get('card_instance_id'):
                rules_combo['used'] = used[:-1]
            # 보정 규칙은 카드를 고를 때와 같은 기준(이번 사용 전)으로 본다.
            # 이번 사용까지 세면 "두 번 이상 사용" 같은 조건이 첫 사용에도 참이 된다.
            with self._without_current_combo_use(pipeline.get('card_instance_id')):
                applied_penalty = self._combo_applied_penalty(
                    role, card, rules_combo, _number(pipeline.get('penalty'), 100),
                    use_optional_ignore=bool(
                        pipeline.get('used_optional_ignore_damage_penalty')
                    ),
                )
                combo_rules = self._combo_rules(role, card, rules_combo)
            damage_bonus = self._combo_damage_bonus(
                combo_rules, pipeline.get('combo_speed'),
                use_optional_speed_ignore=bool(
                    pipeline.get('used_optional_ignore_speed')
                ),
            )
            pipeline['damage'] = max(
                0, self.card_stat(card, 'damage', role) - applied_penalty + damage_bonus,
            )
            self._record_combo_damage_adjustment(
                pipeline.get('card_instance_id'), damage_bonus - applied_penalty,
            )
            self.deal_damage(opponent(role), pipeline['damage'], source='combo', context=context)
            self.change_fp(role, _fp_value(card.get('hit')), source='combo', context=context)
            return not self.is_waiting
        if stage == 'after_use':
            pipeline['stage'] = 'done'
            self._break_deck_rule_after_use(pipeline.get('card_instance_id'), role)
            self._fire('after_use', context)
            return not self.is_waiting
        resolved_rules = pipeline.get('combo_rules') or self._combo_rules(role, card, combo)
        if (
            any(
                self._combo_rule_breaks_after_use(
                    rule, pipeline.get('combo_speed'),
                    source_zone=pipeline.get('source_from_zone'),
                    use_optional_ignore=bool(
                        pipeline.get(
                            'used_optional_ignore_damage_penalty'
                        )
                    ),
                )
                for rule in resolved_rules
            )
            and not pipeline.get('break_after_use_resolved')
        ):
            pipeline['break_after_use_resolved'] = True
            if self._find_location(pipeline['card_instance_id'])[1] not in {None, 'break'}:
                self.break_card(
                    pipeline['card_instance_id'], reason='combo_rule_after_use',
                    effect_controller=role, effect_source=pipeline.get('card_instance_id'),
                )
            if self.is_waiting:
                return False
        if any(rule.get('end_after_use') for rule in resolved_rules):
            self.engine_state['pipeline'] = None
            self.engine_state['step'] = 'combo'
            self.end_combo()
            if (
                any(rule.get('return_to_hand_after_use') for rule in resolved_rules)
                and self._find_card(pipeline['card_instance_id'], owner=role, zone='battle')
            ):
                self.move_card(
                    pipeline['card_instance_id'], 'hand',
                    reason='combo_rule_after_use_return',
                )
            return True
        remaining = list(pipeline.get('remaining_ids') or [])
        combo['last_speed'] = self.card_stat(card, 'frame', role, include_fp=False)
        combo['last_speed_ignored'] = bool(
            pipeline.get('used_optional_ignore_speed')
        )
        self.engine_state['pipeline'] = None
        self.engine_state['step'] = 'combo'
        if self.engine_state.get('status') == 'running' and self.engine_state.get('combo'):
            if remaining:
                self._start_combo_card(
                    role, remaining, pipeline.get('remaining_speeds') or [],
                    pipeline.get('remaining_ignore_damage_penalty') or [],
                    pipeline.get('remaining_ignore_speed') or [],
                )
            elif (
                not self._reopen_required_combo_followup(role, combo)
                and not self._reopen_optional_combo_grant(role, combo)
                and not self._reopen_combo_continuation(role, combo)
            ):
                self.end_combo()
        return True

    def _break_deck_rule_after_use(self, instance_id, owner):
        """키메라 등 덱 규칙의 '사용 후, 브레이크한다'는 그 기술의 사용 후 타이밍에 처리한다.

        배틀 정리까지 미루면 프레임·효과 캐치가 먼저 열려 순서가 어긋난다.
        """
        if not instance_id:
            return None
        location_owner, zone, _index, card = self._find_location(instance_id)
        if not card or not card.get('break_after_use') or zone in {None, 'break'}:
            return None
        if owner in PLAYER_SIDES and location_owner not in {None, owner}:
            return None
        return self.break_card(instance_id, reason='deck_rule_after_use')

    @staticmethod
    def _combo_rule_breaks_after_use(
        rule, selected_speed, *, use_optional_ignore=False, source_zone=None,
    ):
        if not (rule or {}).get('break_after_use'):
            return False
        # 「리스트에 있는 기술 1장을 콤보에 사용할 수 있다. 그 경우 해당 기술을 브레이크한다」
        # (시프 기믹 등): 다른 존에서 쓰게 해 주는 허가의 브레이크는 그 존에서 꺼내 쓴
        # 기술에만 적용한다. 허가가 남아 있는 동안 패에서 쓴 기술은 브레이크하지 않는다.
        allow_zones = rule.get('allow_zones') or []
        if allow_zones and source_zone is not None and source_zone not in allow_zones:
            return False
        if (
            rule.get('break_on_optional_ignore_damage_penalty')
            and not use_optional_ignore
        ):
            return False
        speeds = rule.get('break_after_use_speeds')
        return not speeds or _number(selected_speed) in {
            _number(speed) for speed in speeds
        }

    def _interrupt_combo_resolution(self, pipeline, reason):
        role = pipeline.get('owner')
        self.emit('combo_interrupted', role, {
            'reason': reason, 'card_instance_id': pipeline.get('card_instance_id'),
        })
        self.engine_state['pipeline'] = None
        self.engine_state['step'] = 'combo'
        remaining = list(pipeline.get('remaining_ids') or [])
        combo = self.engine_state.get('combo')
        if self.engine_state.get('status') == 'running' and combo:
            if remaining:
                self._start_combo_card(
                    role, remaining, pipeline.get('remaining_speeds') or [],
                    pipeline.get('remaining_ignore_damage_penalty') or [],
                    pipeline.get('remaining_ignore_speed') or [],
                )
            # 콤보 기술이 자기 효과로 브레이크되어도(도펠슈베르터 츠바이 등)
            # 콤보 타임은 끝나지 않는다. 이을 수 있는 기술이 있으면 그 기술을
            # 사용한 속도에서 이어 간다.
            elif (
                self._record_interrupted_combo_speed(combo, pipeline)
                and not self._reopen_required_combo_followup(role, combo)
                and not self._reopen_optional_combo_grant(role, combo)
                and not self._reopen_combo_continuation(role, combo)
            ):
                self.end_combo()
        return True

    @staticmethod
    def _record_interrupted_combo_speed(combo, pipeline):
        """배틀 존을 떠난 콤보 기술도 선언한 속도로 사용한 것이다. 다음 기술은 그 속도에서 잇는다."""
        if pipeline.get('combo_speed') is not None:
            combo['last_speed'] = _number(pipeline.get('combo_speed'))
            combo['last_speed_ignored'] = bool(
                pipeline.get('used_optional_ignore_speed')
            )
        return True

    @staticmethod
    def _is_prior_combo_speed(modifier, instance_id):
        return bool(
            modifier.get('op') == 'fix_speed'
            and modifier.get('combo_selected_speed')
            and modifier.get('source') == instance_id
            and modifier.get('where') == {'instance_id': instance_id}
        )

    def _drop_prior_combo_speed(self, instance_id):
        modifiers = self.engine_state.get('modifiers') or []
        kept = [
            modifier for modifier in modifiers
            if not self._is_prior_combo_speed(modifier, instance_id)
        ]
        if len(kept) != len(modifiers):
            self.engine_state['modifiers'] = kept

    def _combo_reuse_frame(self, engine, card, role, combo):
        """콤보 속도를 고를 때의 기준 속도.

        이번 콤보에서 이미 쓴 기술을 다시 쓰면(디베르티스망 ②) 앞선 사용에서 고른 속도
        (포르티시모 9속도)는 버리고 원래 속도에서 다시 고른다. 데미지 보정도 원래
        데미지를 기준으로 다시 적용한다.
        """
        instance_id = (card or {}).get('instance_id')
        modifiers = engine.engine_state.get('modifiers') or []
        if not instance_id or instance_id not in ((combo or {}).get('used') or []):
            return engine.card_stat(card, 'frame', role, include_fp=False)
        kept = [
            modifier for modifier in modifiers
            if not self._is_prior_combo_speed(modifier, instance_id)
        ]
        if len(kept) == len(modifiers):
            return engine.card_stat(card, 'frame', role, include_fp=False)
        engine.engine_state['modifiers'] = kept
        try:
            return engine.card_stat(card, 'frame', role, include_fp=False)
        finally:
            engine.engine_state['modifiers'] = modifiers

    def _combo_speed_options(
        self, role, card, combo, *, rules=None,
        use_optional_speed_ignore=False,
    ):
        rules = self._combo_rules(role, card, combo) if rules is None else rules
        frame_engine = getattr(self, '_combo_followup_check_engine', None) or self
        frame_card = card
        if frame_engine is not self:
            simulated = frame_engine._find_card((card or {}).get('instance_id'))
            if simulated:
                frame_card = frame_engine._project_card_for_use(
                    simulated, role, 'combo',
                )
            else:
                frame_engine = self
        speeds = {max(1, _number(
            self._combo_reuse_frame(frame_engine, frame_card, role, combo), 1,
        ))}
        optional_any_speed = bool(
            use_optional_speed_ignore
            and any(rule.get('optional_any_speed') for rule in rules)
        )
        any_speed = any(rule.get('any_speed') for rule in rules) or optional_any_speed
        if any_speed:
            maximum = max(
                [
                    max(1, _number(self.card_stat(candidate, 'frame', role, include_fp=False), 1))
                    for zone in self.state['players'][role]['zones'].values()
                    for candidate in zone
                    if _is_attack(candidate) and not _is_special(candidate)
                ]
                or list(speeds)
            )
            maximum = max(maximum, _number(combo.get('last_speed'), 0) + 2)
            speeds.update(range(1, maximum + 1))
        for rule in rules:
            rule_speeds = {
                max(1, _number(value, 1))
                for value in (rule.get('speed_options') or [])
            }
            speeds.update(rule_speeds)
        # ``_combo_actions`` removes the opener's Speed while proposing the
        # initial 2-Combo. From 3-Combo onward ordinary characters link at
        # exactly +1 Speed; rules such as Viola's Matude widen that window.
        last_speed = combo.get('last_speed')
        # Some "declare any Speed" effects also bypass the link window, while
        # Matude explicitly does not (Q&A 125). Keep that distinction on the
        # concrete grant so unrelated cards such as Heretic Execution retain
        # their reviewed behavior.
        optional_any_speed_ignores_link = bool(
            optional_any_speed
            and any(
                rule.get('optional_any_speed')
                and not self._combo_rule_respects_speed_window(rule)
                for rule in rules
            )
        )
        ignore_speed = (
            any(rule.get('ignore_speed') for rule in rules)
            or optional_any_speed_ignores_link
            or bool(
                use_optional_speed_ignore
                and any(rule.get('optional_ignore_speed') for rule in rules)
            )
        )
        maximum_deltas = [
            _number(rule.get('max_speed_delta'))
            for rule in rules
            if _number(rule.get('max_speed_delta')) > 0
        ]
        # Card review sandboxes isolate an effect's own speed choices and do
        # not model a character's ordinary link rule. Real rulesets always
        # start at +1; explicit grants can widen it (Matude: +2).
        if not self._combo_review_isolation():
            maximum_deltas.append(1)
        maximum_delta = max(maximum_deltas) if maximum_deltas else None
        # "원하는 속도로 사용할 수 있다"는 속도를 선언할 뿐, 3콤보 이후의
        # 연결 규칙(직전 속도 +1)은 그대로 따른다. 2콤보 첫 기술은 직전
        # 속도가 없으므로 자유롭게 선언한다.
        bypass_maximum_delta = False
        # 자기 속도 선택지로 속도 조건을 만족해 받은 허가는 그 속도로만 쓸 수 있다.
        own_bounds = [
            rule.get('own_speed_bounds') for rule in rules
            if rule.get('own_speed_bounds')
        ]
        if own_bounds:
            low, high = own_bounds[0]
            speeds = {speed for speed in speeds if low <= speed <= high}
        return sorted(
            speed for speed in speeds
            if (
                ignore_speed
                or last_speed is None
                or (
                    speed >= _number(last_speed) + 1
                    and (
                        maximum_delta is None
                        or bypass_maximum_delta
                        or speed <= _number(last_speed) + maximum_delta
                    )
                )
            )
        )

    def _combo_rule_source_code(self, rule, fallback_card=None):
        """Resolve the card which granted a Combo rule.

        Immutable ruleset releases can predate newly explicit DSL flags.  The
        source instance is retained on both card rules and passive modifiers,
        so established card rulings can remain compatible without mutating a
        published release.
        """
        source_card = self._find_card((rule or {}).get('source'))
        source_card = source_card or fallback_card or {}
        return str(source_card.get('code') or '').strip().upper()

    def _combo_rule_respects_speed_window(self, rule):
        if (rule or {}).get('respect_speed_window') is True:
            return True
        # ST6-PS1 Matude: spending three Hidden Bond counters lets the player
        # declare the card's Speed, but Q&A 125 still requires that declared
        # Speed to be exactly +1 or +2 from the preceding Combo Technique.
        return bool(
            (rule or {}).get('optional_any_speed')
            and (rule or {}).get('counter_cost') == {
                'counter': 'hidden_bond', 'amount': 3,
            }
            and self._combo_rule_source_code(rule) == 'ST6-PS1'
        )

    def _combo_rule_allows_reuse(self, rule, card=None):
        if (rule or {}).get('allow_reuse') is True:
            return True
        # CB02-AT-026 Tempo de Deux: releases published before allow_reuse
        # existed already carry this unique, once-per-turn Battle reuse key.
        if (
            (rule or {}).get('usage_key') == 'cb02-at-026-battle-reuse'
            and (rule or {}).get('max_uses') == 1
            and self._combo_rule_source_code(rule, card) == 'CB02-AT-026'
        ):
            return True
        # CRS-AT-037 디베르티스망 ②: "콤보에 사용한 기술"을 다시 잇는 허가다.
        # allow_reuse가 없던 릴리스도 2콤보 이후에 쓴 기술을 이을 수 있게 한다.
        return bool(
            (rule or {}).get('op') == 'modify_combo'
            and (rule or {}).get('end_after_use')
            and (rule or {}).get('return_to_hand_after_use')
            and (rule or {}).get('exclude_source')
            and self._combo_rule_source_code(rule) == 'CRS-AT-037'
        )

    def _combo_maximum(self, role, combo):
        """Return an explicit Combo cap, or ``None`` when it is unbounded.

        The rules do not impose a default maximum Combo number.  A cap exists
        only when the open Combo or an active effect explicitly installs one.
        Legacy extension rules remain meaningful when such a soft cap exists,
        while ``max_combo_cap`` is always a hard restriction.
        """
        maximum = (
            max(1, _number(combo.get('max_combo'), 1))
            if combo.get('max_combo') is not None else None
        )
        modifiers = [
            *(self.engine_state.get('modifiers') or []),
            *(combo.get('proposal_modifiers') or []),
        ]
        caps = []
        extensions = []
        extension_keys = set()
        required_followups = self._required_combo_followup_rules(
            role, combo, include_previews=True,
        )
        for modifier in modifiers:
            if modifier.get('op') != 'modify_combo':
                continue
            target = modifier.get('player') or modifier.get('controller')
            usage_key = self._limited_grant_key(modifier)
            if (
                (target and target != role)
                or not self._limited_grant_projected_available(
                    modifier, role, combo,
                )
            ):
                continue
            if (
                modifier.get('max_combo') is not None
                and not modifier.get('allow_zones')
            ):
                value = max(1, _number(modifier.get('max_combo'), 1))
                maximum = value if maximum is None else max(maximum, value)
            if modifier.get('max_combo_cap') is not None:
                caps.append(max(
                    1, _number(modifier.get('max_combo_cap'), 1),
                ))
            if (
                modifier in required_followups and maximum is not None
                and not (
                    modifier.get('optional_followup')
                    and getattr(self, '_exclude_optional_followups', False)
                )
            ):
                maximum = max(maximum, self._next_combo_number(combo))
            extension = _number(modifier.get('extend_combo_by'))
            if extension > 0:
                if usage_key and usage_key in extension_keys:
                    continue
                if usage_key:
                    extension_keys.add(usage_key)
                extensions.append(extension)
        # Older releases encoded "N Combo or later" permissions as an
        # extension from the former default cap. They only need to raise a
        # real, explicitly installed soft cap now; an unbounded Combo needs no
        # extension at all.
        if maximum is not None:
            last_card = self._combo_last_card(combo)
            for zone, cards in self.state['players'][role]['zones'].items():
                for card in cards:
                    if not _is_attack(card) or _is_special(card):
                        continue
                    definition = self._definition_for_card(card)
                    for rule in definition.get('combo_rules') or []:
                        if not isinstance(rule, dict):
                            continue
                        if (
                            rule.get('numbered_effect')
                            and card.get('numbered_effects_negated')
                        ):
                            continue
                        extension = _number(
                            rule.get('extend_combo_to') or rule.get('min_combo')
                        )
                        if extension <= maximum:
                            continue
                        if zone != 'hand' and zone not in (rule.get('allow_zones') or []):
                            continue
                        if rule.get('where') and not card_matches(card, rule.get('where')):
                            continue
                        if rule.get('after_where') and not card_matches(
                            last_card, rule.get('after_where'), self.state,
                            {'controller': role, 'source_card': card,
                             'opponent_card': last_card,
                             'combo_number': extension},
                        ):
                            continue
                        context = {
                            'controller': role, 'player': role,
                            'source_card': card, 'opponent_card': last_card,
                            'combo_number': extension,
                        }
                        if not condition_matches(rule.get('condition'), self.state, context):
                            continue
                        if not self._card_use_allowed(card, role, 'combo'):
                            continue
                        maximum = extension
            maximum += sum(extensions)
        if caps:
            hard_cap = min(caps)
            maximum = hard_cap if maximum is None else min(maximum, hard_cap)
        return max(1, int(maximum)) if maximum is not None else None

    def _combo_candidate_maximum(self, role, card, combo, rules):
        """Return the deepest slot this concrete card may occupy.

        Global enumeration uses ``_combo_maximum`` so a later slot can be
        offered at all.  This second bound keeps zone-scoped grants attached
        to their intended candidate: a list-only extension must not let an
        ordinary Hand card occupy the extra slot.  ``extend_combo_by`` stacks
        after fixed maximum grants, which is required when Thief Gimmick adds
        one use after Madness has already opened the fourth Combo (Q&A 665).
        """
        maximum = (
            max(1, _number(combo.get('max_combo'), 1))
            if combo.get('max_combo') is not None else None
        )
        found_owner, card_zone, _index, _live = self._find_location(
            (card or {}).get('instance_id'),
        )
        card_zone = self._combo_origin_zone(combo, card, card_zone)
        caps = []
        extensions = []
        extension_keys = set()
        unbounded_zone_permission = False
        for rule in rules or []:
            allow_zones = rule.get('allow_zones') or []
            zone_scoped = bool(allow_zones)
            extension_applies = not zone_scoped or card_zone in allow_zones
            if rule.get('op') == 'modify_combo':
                if (
                    zone_scoped and extension_applies
                    and rule.get('max_combo') is None
                    and rule.get('max_combo_cap') is None
                ):
                    # Zone permissions are alternatives, not cumulative
                    # restrictions. A one-use List grant without a Combo
                    # number remains usable even if another List permission
                    # only covers (for example) up to 4-Combo.
                    unbounded_zone_permission = True
                if (
                    rule.get('requires_followup')
                    and self._combo_rule_location_allowed(
                        rule, role, found_owner, card_zone,
                    )
                ):
                    if maximum is not None:
                        maximum = max(
                            maximum, self._next_combo_number(combo),
                        )
                if extension_applies and rule.get('max_combo') is not None:
                    value = max(1, _number(rule.get('max_combo'), 1))
                    maximum = value if maximum is None else max(maximum, value)
                if rule.get('max_combo_cap') is not None:
                    caps.append(max(
                        1, _number(rule.get('max_combo_cap'), 1),
                    ))
                extension = (
                    _number(rule.get('extend_combo_by'))
                    if extension_applies else 0
                )
                if extension > 0:
                    usage_key = self._limited_grant_key(rule)
                    if usage_key and usage_key in extension_keys:
                        continue
                    if usage_key:
                        extension_keys.add(usage_key)
                    extensions.append(extension)
            elif extension_applies and maximum is not None:
                maximum = max(
                    maximum,
                    _number(rule.get('extend_combo_to')),
                    _number(rule.get('min_combo')),
                )
        if maximum is not None:
            maximum += sum(extensions)
        if unbounded_zone_permission:
            maximum = None
        if caps:
            hard_cap = min(caps)
            maximum = hard_cap if maximum is None else min(maximum, hard_cap)
        return max(1, int(maximum)) if maximum is not None else None

    def _simulate_combo_first_card(
        self, role, card_id, speed, ignore, speed_ignore, combo=None,
    ):
        """Resolve only the first card of a 2·3-Combo pair on a copy.

        The second card of a pair may be placed when it can be used once the
        first card has finished (e.g. a card unusable in Down Stance cannot
        follow a card that causes Down Stance, while a card needing N counters
        can follow a card that raises them). Returns ``None`` when the copy
        cannot be resolved, in which case the current state is used.
        """
        if getattr(self, '_combo_simulation', False) or not card_id:
            return None
        sim = type(self)(
            self.state, self.ruleset, version=self.version,
            now=self.now, events=[], seed=self.seed, share_history=True,
        )
        sim._combo_simulation = True
        # 2번째 카드를 이어 낼 자리이므로 콤보 타임을 끝내지 않는다.
        sim._reopen_required_combo_followup = lambda *_args, **_kwargs: True
        # 콤보 타임을 열 수 있는지 미리 보는 경우에는 아직 콤보가 없다.
        projected = fast_deepcopy(combo or {})
        projected.pop('proposal_modifiers', None)
        projected['proposal_submitted'] = False
        if projected.get('owner') == role:
            sim.engine_state['combo'] = projected
            sim.engine_state['step'] = 'combo'
            sim.engine_state['pipeline'] = None
        try:
            sim._play_combo(role, [card_id], [speed], [bool(ignore)], [bool(speed_ignore)])
            for _attempt in range(40):
                sim._continue()
                decision = sim.engine_state.get('pending_decision')
                if not decision:
                    break
                options = [
                    option.get('id') for option in decision.get('options') or []
                    if isinstance(option, dict)
                ]
                selected = list(decision.get('default') or [])
                minimum = _number(decision.get('minimum'), 0)
                if len(selected) < minimum:
                    selected = options[:minimum]
                sim._submit_decision(decision.get('owner'), decision.get('id'), selected)
            else:
                return None
        except (EngineError, KeyError, TypeError, ValueError, IndexError):
            return None
        if sim.engine_state.get('pending_decision'):
            return None
        # 1번째 카드의 사용 후 효과로 바뀐 상태(다운 스탠스 등)를 지속 효과에 반영한다.
        sim._refresh_continuous_rules()
        return sim

    def _combo_card_legal(
        self, role, card, combo, *, selected_speed=None, ignore_cost=False,
        use_optional_ignore=False, use_optional_speed_ignore=False,
        ignore_optional_speed_cost=False,
    ):
        if not _is_attack(card) or _is_special(card):
            return False
        rules = self._combo_rules(role, card, combo)
        required_followups = self._enforced_combo_followup_rules(role, combo)
        if required_followups:
            found_owner, found_zone, _index, _live = self._find_location(
                (card or {}).get('instance_id'),
            )
            found_zone = self._combo_origin_zone(combo, card, found_zone)
            if not any(
                rule in required_followups
                and self._combo_rule_location_allowed(
                    rule, role, found_owner, found_zone,
                )
                for rule in rules
            ):
                return False
        counter_rule = next((
            rule for rule in rules
            if use_optional_speed_ignore
            and rule.get('optional_any_speed') and rule.get('counter_cost')
        ), None)
        # 함께 제시하는 2번째 카드는 1번째 카드의 처리를 마친 상태에서
        # 사용 조건을 본다(_combo_actions가 시뮬레이션 엔진을 넘겨준다).
        check_engine = getattr(self, '_combo_followup_check_engine', None) or self
        projected_counters = (
            fast_deepcopy(
                ((combo.get('counter_overrides') or {}).get(role) or {})
            )
            if check_engine is self else {}
        )
        passive_state = check_engine.state['players'][role].setdefault(
            'passive_state', {},
        )
        originals = {}
        for counter_key, projected_count in projected_counters.items():
            originals[counter_key] = (
                counter_key in passive_state,
                fast_deepcopy(passive_state.get(counter_key)),
            )
            passive_state.setdefault(counter_key, {})['count'] = _number(
                projected_count,
            )
        if counter_rule:
            counter_cost = counter_rule.get('counter_cost') or {}
            counter_key = str(counter_cost.get('counter') or '')
            counter_amount = max(0, _number(counter_cost.get('amount')))
            if not counter_key:
                for key, (existed, original) in originals.items():
                    if existed:
                        passive_state[key] = original
                    else:
                        passive_state.pop(key, None)
                return False
            if counter_key not in originals:
                originals[counter_key] = (
                    counter_key in passive_state,
                    fast_deepcopy(passive_state.get(counter_key)),
                )
            state_entry = passive_state.setdefault(counter_key, {})
            before_count = _number(state_entry.get('count'))
            if before_count < counter_amount:
                for key, (existed, original) in originals.items():
                    if existed:
                        passive_state[key] = original
                    else:
                        passive_state.pop(key, None)
                return False
            # Q&A 124: the counter cost is paid before the selected card's
            # own use requirement is checked.  Evaluate that requirement on a
            # temporary state and restore it without emitting public events.
            state_entry['count'] = before_count - counter_amount
        try:
            use_allowed = check_engine._card_use_allowed(
                card, role, 'combo', ignore_cost=ignore_cost,
            )
        finally:
            for key, (existed, original) in originals.items():
                if existed:
                    passive_state[key] = original
                else:
                    passive_state.pop(key, None)
        if not use_allowed:
            return False
        opponent_card = ((self.engine_state.get('battle') or {}).get(opponent(role)) or {}).get('card')
        if self._rule_blocked('combo', role, card, opponent_card):
            return False
        if use_optional_ignore and not any(
            rule.get('optional_ignore_damage_penalty') for rule in rules
        ):
            return False
        if use_optional_speed_ignore and not any(
            rule.get('optional_ignore_speed') or rule.get('optional_any_speed')
            for rule in rules
        ):
            return False
        if (
            use_optional_speed_ignore
            and not ignore_optional_speed_cost
            and not self._combo_optional_speed_cost_affordable(
                role, card, combo, rules,
            )
        ):
            return False
        combo_number = self._next_combo_number(combo)
        maximum = self._combo_maximum(role, combo)
        if maximum is not None and combo_number > maximum:
            return False
        candidate_maximum = self._combo_candidate_maximum(
            role, card, combo, rules,
        )
        if (
            candidate_maximum is not None
            and combo_number > candidate_maximum
        ):
            return False
        if any(rule.get('min_combo') and combo_number < _number(rule.get('min_combo')) for rule in rules):
            return False
        if any(
            rule.get('op') != 'modify_combo'
            and rule.get('max_combo')
            and combo_number > _number(rule.get('max_combo'))
            for rule in rules
        ):
            return False
        penalty = self._combo_applied_penalty(
            role, card, combo, _number(combo.get('next_penalty'), 100), rules=rules,
            use_optional_ignore=use_optional_ignore,
        )
        speed_options = self._combo_speed_options(
            role, card, combo, rules=rules,
            use_optional_speed_ignore=use_optional_speed_ignore,
        )
        projected_damage = self._combo_projected_use_damage(
            role, card, combo, rules,
        )
        if selected_speed is not None:
            speed = _number(selected_speed)
            return bool(
                speed in speed_options
                and projected_damage - penalty
                + self._combo_damage_bonus(
                    rules, speed,
                    use_optional_speed_ignore=use_optional_speed_ignore,
                ) > 0
            )
        return any(
            projected_damage - penalty
            + self._combo_damage_bonus(
                rules, speed,
                use_optional_speed_ignore=use_optional_speed_ignore,
            ) > 0
            for speed in speed_options
        )

    def _combo_projected_use_damage(self, role, card, combo, rules):
        """Return the greatest damage a mandatory Use choice can establish.

        Combo candidates are listed before their Use timing resolves. A card
        whose printed damage is empty can therefore still be legal when its
        mandatory Use effect fixes damage from cards selected as a cost. The
        definition opts into that preview with ``project_damage_from_selector``;
        actual damage is still recalculated from the resolved effect in the
        combo pipeline.
        """
        printed_damage = self.card_stat(card, 'damage', role)
        projections = []
        last_card = self._combo_last_card(combo)
        context = {
            'controller': role, 'player': role, 'opponent': opponent(role),
            'source_card': card,
            'source_card_instance_id': (card or {}).get('instance_id'),
            'opponent_card': last_card,
            'combo': True, 'use_context': 'combo',
            'combo_number': self._next_combo_number(combo),
            'combo_previous_speed': combo.get('last_speed'),
            'combo_proposed_card_ids': list(
                combo.get('proposed_card_ids') or combo.get('used') or []
            ),
            'controller_hp': self.state['players'][role].get('hp'),
            'controller_fp': self.state['players'][role].get('fp'),
            'opponent_hp': self.state['players'][opponent(role)].get('hp'),
            'opponent_fp': self.state['players'][opponent(role)].get('fp'),
        }
        for rule in rules:
            projection = rule.get('project_damage_from_selector')
            if not isinstance(projection, dict):
                continue
            selector = fast_deepcopy(projection.get('selector') or {})
            if not selector:
                continue
            # During the real Use timing the candidate has already left Hand.
            # Exclude it explicitly while projecting the pre-use state.
            selector['exclude_source'] = True
            minimum = max(0, _number(resolve_value(
                selector.get('min', 1), self.state, context,
            ), 1))
            all_options = self.selector_options(selector, context)
            maximum_value = selector.get('max')
            maximum = (
                len(all_options)
                if maximum_value is None
                else max(0, _number(resolve_value(
                    maximum_value, self.state, context,
                )))
            )
            if len(all_options) < minimum or maximum < minimum:
                continue

            # A choice may display operation-protected cards so the player can
            # satisfy its required count, but only cards the operation can
            # actually move contribute to the established damage (Q&A 197).
            contributing_selector = fast_deepcopy(selector)
            contributing_selector['include_operation_blocked'] = False
            contributing_ids = {
                option.get('id')
                for option in self.selector_options(
                    contributing_selector, context,
                )
            }
            field = str(projection.get('field') or 'damage')
            values = []
            for option in all_options:
                instance_id = option.get('id')
                if instance_id not in contributing_ids:
                    continue
                selected_card = self._find_card(instance_id)
                if selected_card:
                    values.append(max(0, _number(selected_card.get(field))))
            values.sort(reverse=True)
            projections.append(sum(values[:maximum]))
        return (
            max([printed_damage, *projections])
            + self._combo_trigger_self_damage_bonus(card, context)
        )

    def _combo_trigger_self_damage_bonus(self, card, context):
        """후보 카드 자신의 "콤보 시, 이 기술의 데미지±N"을 미리 더한다.

        콤보 사용 가능 여부는 효과와 콤보 보정을 합한 데미지로 판단한다. 이 효과는 콤보 타이밍에
        해결되므로 후보를 고르는 시점에는 아직 적용되지 않았다. 예: 에어 슬래시 킥(600, 콤보 시
        +300)은 6콤보 보정 -600이어도 300이 남아 이을 수 있다. 조건을 판단할 수 없거나 선택
        효과인 경우는 더하지 않는다.
        """
        definition = self._definition_for_card(card)
        bonus = 0
        for ability in definition.get('abilities') or []:
            trigger = ability.get('trigger') or {}
            if (
                trigger.get('event') != 'combo'
                or ability.get('mode') != 'mandatory'
                or ability.get('kind') not in {'effect', 'function'}
                or (
                    card.get('numbered_effects_negated')
                    and ability.get('kind') == 'effect'
                )
            ):
                continue
            try:
                if not condition_matches(
                    ability.get('condition'), self.state, context,
                ):
                    continue
            except Exception:
                continue
            for effect in ability.get('effects') or []:
                if (
                    not isinstance(effect, dict)
                    or effect.get('op') != 'modify_stat'
                    or effect.get('stat') != 'damage'
                    or effect.get('player') not in (None, {'controller': True})
                ):
                    continue
                where = effect.get('where')
                if where and where != {'instance_id': card.get('instance_id')}:
                    continue
                try:
                    amount = resolve_value(
                        effect.get('amount'), self.state, context,
                    )
                except Exception:
                    continue
                if isinstance(amount, (int, float)) and not isinstance(amount, bool):
                    bonus += amount
        return bonus

    def _combo_last_card(self, combo):
        used = combo.get('used') or []
        instance_id = used[-1] if used else combo.get('source')
        return self._find_card(instance_id) if instance_id else None

    def _combo_rules(self, role, card, combo):
        last_card = self._combo_last_card(combo)
        _card_owner, card_zone, _card_index, _live_card = self._find_location(
            (card or {}).get('instance_id'),
        )
        # 함께 제시해 먼저 배틀 존에 놓인 카드는 원래 있던 존 기준으로 판정한다.
        card_zone = self._combo_origin_zone(combo, card, card_zone)
        definition = self._definition_for_card(card)
        rules = []
        static_context = {
            'controller': role, 'player': role, 'opponent': opponent(role),
            'source_card': card,
            'opponent_card': last_card,
            'combo_number': self._next_combo_number(combo),
            # Effect-modified reference Speed of the immediately preceding
            # Combo Technique. FP never changes this value (ST2-001,
            # Q&A 166/400).
            'combo_previous_speed': combo.get('last_speed'),
            # 2/3-combo cards are presented together. Conditions that inspect
            # Hand size may therefore exclude every card in the active
            # proposal, including cards that the sequential resolver has not
            # moved to Battle yet (Q&A 578).
            'combo_proposed_card_ids': list(
                combo.get('proposed_card_ids')
                or combo.get('used') or []
            ),
            'controller_hp': self.state['players'][role].get('hp'),
            'controller_fp': self.state['players'][role].get('fp'),
            'opponent_hp': self.state['players'][opponent(role)].get('hp'),
            'opponent_fp': self.state['players'][opponent(role)].get('fp'),
        }
        condition_state = self._state_with_counter_overrides(role, combo)
        for rule in definition.get('combo_rules') or []:
            if not isinstance(rule, dict):
                continue
            if (
                rule.get('numbered_effect')
                and (card or {}).get('numbered_effects_negated')
            ):
                continue
            usage_key = self._limited_grant_key(rule)
            if usage_key and not self._limited_grant_projected_available(
                rule, role, combo,
            ):
                continue
            if rule.get('source_zones') and card_zone not in (
                rule.get('source_zones') or []
            ):
                continue
            if rule.get('where') and not card_matches(card, rule.get('where')):
                continue
            if rule.get('after_where') and not card_matches(last_card, rule.get('after_where')):
                continue
            if not condition_matches(rule.get('condition'), condition_state, static_context):
                continue
            resolved = {
                **fast_deepcopy(rule), 'controller': role, 'player': role,
                'source': card.get('instance_id'),
            }
            if rule.get('usage_key') == 'cb02-at-026-battle-reuse':
                # 템포 드 두 ①은 "다른" 비올라 기술 뒤에만 이을 수 있다. 자기 자신 바로
                # 뒤만 아니면 2콤보도 된다(히트 후 캐치한 비올라 기술이 1콤보일 때).
                # 최소 3콤보로 적힌 이전 릴리스도 같게 처리한다.
                if (last_card or {}).get('instance_id') == card.get('instance_id'):
                    continue
                resolved['min_combo'] = 2
            rules.append(resolved)
        modifiers = [
            *(self.engine_state.get('modifiers') or []),
            *(combo.get('proposal_modifiers') or []),
        ]
        for modifier in modifiers:
            if modifier.get('op') != 'modify_combo':
                continue
            target = modifier.get('player') or modifier.get('controller')
            if target and target != role:
                continue
            usage_key = self._limited_grant_key(modifier)
            if usage_key and not self._limited_grant_projected_available(
                modifier, role, combo,
            ):
                continue
            if modifier.get('source_zones') and card_zone not in (
                modifier.get('source_zones') or []
            ):
                continue
            if (
                modifier.get('exclude_source')
                and card.get('instance_id') == modifier.get('source')
            ):
                continue
            speed_bounds = None
            if modifier.get('where') and not card_matches(card, modifier.get('where')):
                # 다른 존에서 쓰게 해 주는 허가만 자기 속도 선택지로 속도 조건을 본다.
                if card_zone not in (modifier.get('allow_zones') or []):
                    continue
                speed_bounds = self._combo_grant_own_speed_bounds(
                    role, card, modifier.get('where'),
                )
                if speed_bounds is None:
                    continue
            if modifier.get('usable_speed') is not None and _number(
                modifier.get('usable_speed'),
            ) not in self._own_combo_speeds(role, card):
                continue
            if modifier.get('after_source_sequence'):
                predecessor_ids = {
                    *([combo.get('source')] if combo.get('source') else []),
                    *(combo.get('used') or []),
                }
                if modifier.get('source') not in predecessor_ids:
                    continue
            if modifier.get('after_where') and not card_matches(last_card, modifier.get('after_where')):
                continue
            context = {
                'controller': modifier.get('controller'), 'player': role,
                'source_card': card, 'opponent_card': last_card,
                'combo_number': self._next_combo_number(combo),
                'combo_previous_speed': combo.get('last_speed'),
            }
            if not condition_matches(modifier.get('condition'), condition_state, context):
                continue
            if speed_bounds is not None:
                modifier = {**modifier, 'own_speed_bounds': speed_bounds}
            rules.append(modifier)
        return rules

    def _state_with_counter_overrides(self, role, combo):
        """함께 제시한 앞쪽 기술의 사용 후 카운터 획득·소모를 반영한 조건 평가용 상태.

        뒤쪽 기술의 콤보 규칙 조건(아리나 바트망: 은연이 있으면 10, 12속도)은
        앞쪽 기술 처리를 마친 카운터로 본다(Q&A 625). 실제 처리 때는 진짜
        상태로 다시 확인한다.
        """
        overrides = ((combo or {}).get('counter_overrides') or {}).get(role) or {}
        if not overrides:
            return self.state
        players = dict(self.state['players'])
        player = dict(players[role])
        passive_state = dict(player.get('passive_state') or {})
        for counter_key, count in overrides.items():
            passive_state[counter_key] = {
                **(passive_state.get(counter_key) or {}), 'count': _number(count),
            }
        player['passive_state'] = passive_state
        players[role] = player
        return {**self.state, 'players': players}

    def _combo_grant_own_speed_bounds(self, role, card, where):
        """"<8속도 이하> 기술을 콤보에 사용할 수 있다" 허가의 속도 조건을 자기 속도 선택지로 본다.

        폭염천뢰(12속도)처럼 자기 효과로 6~8속도로 사용할 수 있는 기술은 그 속도로
        사용할 때 허가를 받는다(Q-AUTO-028과 같은 기준). 속도 조건을 빼면 맞고,
        자기 속도 선택지 중 조건을 만족하는 속도가 있으면 (최소, 최대) 속도를 돌려준다.
        """
        if not isinstance(where, dict):
            return None
        bounds = {key: where[key] for key in ('frame_lte', 'frame_gte') if key in where}
        if not bounds:
            return None
        rest = {key: value for key, value in where.items() if key not in bounds}
        if rest and not card_matches(card, rest):
            return None
        low = _number(bounds.get('frame_gte'), 1) if 'frame_gte' in bounds else 1
        high = _number(bounds.get('frame_lte')) if 'frame_lte' in bounds else 99
        own = self._own_combo_speeds(role, card)
        if not any(low <= speed <= high for speed in own):
            return None
        return [low, high]

    def _own_combo_speeds(self, role, card):
        """카드 자체로 콤보에 쓸 수 있는 속도: 인쇄 속도와 자기 combo_rules의 속도 선택지.

        "리스트의 <13속도> 기술"처럼 속도로 고르는 허가는 인쇄 속도가 13이거나
        자기 효과로 13속도로 사용할 수 있는 기술을 가리킨다(Q-AUTO-028). 다른 카드가 준
        허가(modifier)는 보지 않는다.
        """
        speeds = {max(1, _number(self.card_stat(card, 'frame', role, include_fp=False), 1))}
        context = {
            'controller': role, 'player': role, 'opponent': opponent(role),
            'source_card': card,
        }
        for rule in self._definition_for_card(card).get('combo_rules') or []:
            if not isinstance(rule, dict):
                continue
            if rule.get('numbered_effect') and (card or {}).get('numbered_effects_negated'):
                continue
            if not condition_matches(rule.get('condition'), self.state, context):
                continue
            if rule.get('any_speed') or rule.get('optional_any_speed'):
                return set(range(1, 100))
            speeds.update(max(1, _number(value, 1)) for value in rule.get('speed_options') or [])
        return speeds

    def _combo_proposal_modifiers(self, role, card, combo):
        """Preview source-dependent follow-up permissions for one proposal.

        Combo cards are presented together, so an action must be issuable
        before the first proposed card resolves. Some cards explicitly grant
        permission to reuse a prior card *after this card*. We preview only
        direct ``modify_combo`` commands carrying ``after_source`` or
        ``after_source_sequence``; the real effect still has to resolve and
        each later card is checked again before use. Declining an optional
        effect or losing its condition therefore interrupts the proposed
        remainder safely.
        """
        definition = self._definition_for_card(card)
        context = {
            'controller': role, 'player': role, 'opponent': opponent(role),
            'source_card': card,
            'source_card_instance_id': card.get('instance_id'),
            'event_card': card,
            'event_card_instance_id': card.get('instance_id'),
            'combo': True, 'use_context': 'combo',
            'combo_number': self._next_combo_number(combo),
        }
        previews = []
        for ability in definition.get('abilities') or []:
            if (
                card.get('numbered_effects_negated')
                and ability.get('kind') == 'effect'
            ):
                continue
            active_zones = ability.get('active_zones')
            if active_zones is not None and 'battle' not in active_zones:
                continue
            trigger = ability.get('trigger') or {}
            events = set(trigger.get('events') or [trigger.get('event')])
            if not events.intersection({'combo', 'combo_window'}):
                continue
            if not condition_matches(ability.get('condition'), self.state, context):
                continue
            if (
                ability.get('availability_selector') is not None
                and not self.selector_has_minimum(
                    ability.get('availability_selector'), context,
                )
            ):
                continue
            for effect in ability.get('effects') or []:
                if (
                    effect.get('op') != 'modify_combo'
                    or not (
                        effect.get('after_source')
                        or effect.get('after_source_sequence')
                    )
                ):
                    continue
                resolved = fast_deepcopy(effect)
                if resolved.pop('after_source', False):
                    resolved['after_where'] = {
                        **fast_deepcopy(resolved.get('after_where') or {}),
                        'instance_id': card.get('instance_id'),
                    }
                target = resolved.get('player')
                if isinstance(target, dict) and target.get('opponent'):
                    target = opponent(role)
                elif isinstance(target, dict):
                    target = role
                resolved.update({
                    'controller': role,
                    'player': target if target in PLAYER_SIDES else role,
                    'source': card.get('instance_id'),
                    'proposal_preview': True,
                })
                previews.append(resolved)
        return previews

    def _project_combo_counter_overrides(
        self, role, card, combo, rules, *, selected_speed,
        use_optional_speed_ignore=False,
    ):
        """Preview counter payment/gain between jointly proposed cards.

        Combo cards are revealed together but resolve one at a time.  The
        preview lets a later card become legal from an earlier card's known
        After-use counter gain (Q&A 625), while execution still rechecks the
        real state before each card.
        """
        overrides = fast_deepcopy(combo.get('counter_overrides') or {})
        player_overrides = overrides.setdefault(role, {})

        def current(counter_key):
            if counter_key in player_overrides:
                return _number(player_overrides[counter_key])
            return _number(
                self.state['players'][role].setdefault(
                    'passive_state', {},
                ).get(counter_key, {}).get('count')
            )

        if use_optional_speed_ignore:
            counter_rule = next((
                rule for rule in rules
                if rule.get('optional_any_speed') and rule.get('counter_cost')
            ), None)
            if counter_rule:
                cost = counter_rule.get('counter_cost') or {}
                key = str(cost.get('counter') or '')
                if key:
                    player_overrides[key] = max(
                        0, current(key) - _number(cost.get('amount')),
                    )

        previous_speed = combo.get('last_speed')
        if previous_speed is None:
            previous_speed = combo.get('opening_speed')
        for rule in rules:
            gain = rule.get('counter_on_speed_delta') or {}
            key = str(gain.get('counter') or '')
            if (
                not key or previous_speed is None
                or _number(selected_speed)
                != _number(previous_speed) + _number(gain.get('delta'))
            ):
                continue
            value = current(key) + _number(gain.get('amount'), 1)
            if gain.get('max') is not None:
                value = min(value, _number(gain.get('max')))
            player_overrides[key] = max(0, value)
        return overrides

    def _combo_zone_allowed(self, role, card, zone, combo):
        if zone == 'hand':
            return True
        return any(zone in (rule.get('allow_zones') or []) for rule in self._combo_rules(role, card, combo))

    def _combo_together_grants_satisfied(
        self, combo, cards, source_zones, combo_numbers, rule_sets,
    ):
        """여러 장을 함께 쓰게 하는 콤보 허가(``use_together``)를 지키는 제시인가.

        어스름 ②「루멘 존의 귀섬 2장을 속도를 무시하고 2, 3콤보로 취급하여 사용할 수
        있다」는 귀섬 한 장만 다른 기술 뒤에 끼워 넣을 수 없다. 이 허가로만 쓸 수 있는
        카드가 제시에 있으면, 그 허가가 정한 콤보 칸(min_combo~max_combo)을 같은 허가로
        쓰는 카드로 모두 채워 함께 낼 때만 제시한다.
        """
        zones = [
            self._combo_origin_zone(combo, card, zone)
            for card, zone in zip(cards, source_zones)
        ]

        def zone_grants(index):
            zone = zones[index]
            return [
                rule for rule in rule_sets[index] or []
                if zone in (rule.get('allow_zones') or [])
            ]

        for index, zone in enumerate(zones):
            if zone == 'hand':
                continue
            grants = zone_grants(index)
            if not grants or not all(rule.get('use_together') for rule in grants):
                continue
            grant = grants[0]
            slots = list(range(
                max(1, _number(grant.get('min_combo'), 1)),
                max(1, _number(grant.get('max_combo'), 1)) + 1,
            ))
            if list(combo_numbers) != slots:
                return False
            for other in range(len(cards)):
                if not any(
                    rule.get('use_together')
                    and rule.get('source') == grant.get('source')
                    for rule in zone_grants(other)
                ):
                    return False
        return True

    @staticmethod
    def _combo_rule_location_allowed(rule, role, found_owner, found_zone):
        if rule.get('borrow_from') == 'opponent':
            if found_owner != opponent(role):
                return False
        elif found_owner != role:
            return False
        allow_zones = rule.get('allow_zones') or []
        return not allow_zones or found_zone in allow_zones

    def _combo_candidate_projection(
        self, role, card, combo, *, found_owner=None, found_zone=None,
    ):
        """Project a Combo candidate under the permission that will use it.

        A borrowed opponent card has its numbered effects negated before its
        use requirements, speed options, and proposal effects are inspected
        (Q&A 423). Numberless functions still participate in the projection.
        """
        if not card:
            return None, [], None
        if found_owner is None or found_zone is None:
            found_owner, found_zone, _index, _live = self._find_location(
                card.get('instance_id'),
            )

        projected = self._project_card_for_use(card, role, 'combo')
        rules = self._combo_rules(role, projected, combo)

        def borrow_rule(candidates):
            return next((
                rule for rule in candidates
                if rule.get('borrow_from') == 'opponent'
                and self._combo_rule_location_allowed(
                    rule, role, found_owner, found_zone,
                )
            ), None)

        initial_borrow = borrow_rule(rules)
        if found_owner != opponent(role):
            return projected, rules, initial_borrow

        negated_seed = fast_deepcopy(card)
        negated_seed['numbered_effects_negated'] = True
        negated_projected = self._project_card_for_use(
            negated_seed, role, 'combo',
        )
        negated_rules = self._combo_rules(role, negated_projected, combo)
        negated_borrow = borrow_rule(negated_rules)
        if negated_borrow and negated_borrow.get('negate_effects', True):
            return negated_projected, negated_rules, negated_borrow
        if initial_borrow and initial_borrow.get('negate_effects', True):
            return negated_projected, negated_rules, None
        return projected, rules, initial_borrow

    def _enforced_combo_followup_rules(self, role, combo):
        """Return follow-up rules that restrict the next Combo card.

        ``optional_followup`` grants (LMI-AT-008 ②: "리스트에서 … 사용할 수
        있다") only permit a card from another zone; hand cards stay legal and
        the Combo may end.  They restrict the next card only when the slot
        exists solely because of that grant (beyond an explicit Combo cap).
        """
        rules = self._required_combo_followup_rules(role, combo)
        strict = [rule for rule in rules if not rule.get('optional_followup')]
        optional = [rule for rule in rules if rule.get('optional_followup')]
        if not optional:
            return strict
        previous = getattr(self, '_exclude_optional_followups', False)
        self._exclude_optional_followups = True
        try:
            base_maximum = self._combo_maximum(role, combo)
        finally:
            self._exclude_optional_followups = previous
        if (
            base_maximum is not None
            and self._next_combo_number(combo) > base_maximum
        ):
            return [*strict, *optional]
        return strict

    def _required_combo_followup_rules(
        self, role, combo, *, include_previews=False, strict_only=False,
    ):
        if role not in PLAYER_SIDES or not combo:
            return []
        last_card = self._combo_last_card(combo)
        if not last_card:
            return []
        predecessor_ids = {
            *([combo.get('source')] if combo.get('source') else []),
            *(combo.get('used') or []),
        }
        required = []
        for modifier in [
            *(self.engine_state.get('modifiers') or []),
            *(combo.get('proposal_modifiers') or []),
        ]:
            if (
                modifier.get('op') != 'modify_combo'
                or not modifier.get('requires_followup')
                or (strict_only and modifier.get('optional_followup'))
                or (modifier.get('proposal_preview') and not include_previews)
                or (modifier.get('player') or modifier.get('controller')) not in {
                    None, role,
                }
                or not self._limited_grant_available(modifier, role)
                or (
                    modifier.get('after_source_sequence')
                    and modifier.get('source') not in predecessor_ids
                )
                or (
                    modifier.get('after_where')
                    and not card_matches(last_card, modifier.get('after_where'))
                )
            ):
                continue
            required.append(modifier)
        return required

    def _reopen_required_combo_followup(self, role, combo):
        if not self._required_combo_followup_rules(role, combo):
            return False
        combo['proposal_submitted'] = False
        combo.pop('proposed_card_ids', None)
        combo.pop('proposal_size', None)
        actions = self._combo_actions(role, combo)
        if not actions:
            return False
        self.emit('combo_followup_required', role, {
            'after_card_instance_id': (self._combo_last_card(combo) or {}).get(
                'instance_id'
            ),
            'legal_action_count': len(actions),
        })
        return True

    def _reopen_optional_combo_grant(self, role, combo):
        """Reopen Combo after a mid-resolution optional zone grant.

        A Combo proposal is normally submitted as one sequence. Some effects
        can be accepted at a later Combo timing and only then permit a card
        from another zone. Such a permission must reopen the action window,
        while still leaving ``end_combo`` available because using it is not
        mandatory.
        """
        grants = [
            modifier
            for modifier in self.engine_state.get('modifiers') or []
            if modifier.get('op') == 'modify_combo'
            and modifier.get('reopen_combo')
            and (modifier.get('player') or modifier.get('controller'))
            in {None, role}
            and self._limited_grant_available(modifier, role)
        ]
        if not grants:
            return False
        combo['proposal_submitted'] = False
        combo.pop('proposed_card_ids', None)
        combo.pop('proposal_size', None)
        granted_actions = []
        for action in self._combo_actions(role, combo):
            payload = action.get('payload') or {}
            card_ids = payload.get('card_instance_ids') or [
                payload.get('card_instance_id'),
            ]
            if any(
                found_card
                and found_zone in (grant.get('allow_zones') or [])
                and (
                    not grant.get('where')
                    or card_matches(found_card, grant.get('where'))
                )
                for card_id in card_ids
                for _found_owner, found_zone, _index, found_card
                in [self._find_location(card_id)]
                for grant in grants
            ):
                granted_actions.append(action)
        if not granted_actions:
            return False
        self.emit('combo_optional_grant_opened', role, {
            'sources': sorted({
                str(grant.get('source')) for grant in grants
                if grant.get('source')
            }),
        })
        return True

    def _reopen_combo_continuation(self, role, combo):
        """Offer fourth-or-later Combo cards after the prior batch resolves."""
        if (
            role not in PLAYER_SIDES or not combo
            or len(combo.get('used') or []) < 2
            or (
                combo.get('special')
                and not self._special_combo_continues(role, combo)
            )
        ):
            return False
        combo['proposal_submitted'] = False
        combo.pop('proposed_card_ids', None)
        combo.pop('proposal_size', None)
        actions = self._combo_actions(role, combo)
        if not actions:
            return False
        self.emit('combo_continuation_opened', role, {
            'after_card_instance_id': (self._combo_last_card(combo) or {}).get(
                'instance_id'
            ),
            'legal_action_count': len(actions),
            'next_combo_number': self._next_combo_number(combo),
        })
        return True

    def _combo_applied_penalty(
        self, role, card, combo, penalty, *, rules=None,
        use_optional_ignore=False,
    ):
        rules = self._combo_rules(role, card, combo) if rules is None else rules
        ignores_penalty = any(rule.get('ignore_damage_penalty') for rule in rules)
        if use_optional_ignore:
            # The server-issued action already proved the optional grant was
            # legal.  Its usage is consumed before damage resolves, so looking
            # it up again here would incorrectly restore the normal penalty.
            ignores_penalty = True
        return 0 if ignores_penalty else penalty

    @staticmethod
    def _combo_damage_bonus(
        rules, selected_speed=None, *, use_optional_speed_ignore=False,
    ):
        return sum(
            _number(rule.get('damage_bonus'))
            for rule in rules or []
            if (
                rule.get('damage_bonus_speed') is None
                or (
                    selected_speed is not None
                    and _number(rule.get('damage_bonus_speed'))
                    == _number(selected_speed)
                )
            )
        )

    @staticmethod
    def _limited_grant_key(grant):
        key = (grant or {}).get('usage_key')
        if (
            key and (grant or {}).get('usage_key_source_scoped')
            and (grant or {}).get('source')
        ):
            key = f'{key}:{grant.get("source")}'
        return key

    def _combo_rule_usage_keys(
        self, rules, found_zone, *, use_optional_ignore=False,
        use_optional_speed_ignore=False,
    ):
        """Return limited grants consumed by one proposed Combo card."""
        return {
            self._limited_grant_key(rule)
            for rule in self._combo_rules_to_consume(
                rules, found_zone,
                use_optional_ignore=use_optional_ignore,
                use_optional_speed_ignore=use_optional_speed_ignore,
            )
        }

    # 다른 존에서 콤보에 쓰게 해 주는 것 말고는 아무 이득도 없는 허가의 키.
    _ZONE_PERMISSION_ONLY_KEYS = frozenset({
        'op', 'player', 'controller', 'source', 'source_code', 'duration',
        'where', 'allow_zones', 'own_speed_bounds', 'usable_speed',
        'after_source', 'after_source_sequence', 'after_where', 'source_zones',
        'exclude_source', 'condition', 'numbered_effect',
        'usage_key', 'usage_scope', 'max_uses', 'id', 'label', 'ability_id',
    })

    def _combo_rules_to_consume(
        self, rules, found_zone, *, use_optional_ignore=False,
        use_optional_speed_ignore=False,
    ):
        """콤보 기술 1장을 쓸 때 사용 횟수를 소모하는 제한 허가.

        리스트 등 손패 밖의 카드를 쓰게 해 주는 허가가 여럿 겹치면 그중 하나만 쓴다. 횟수 제한이
        없는 허가(더스트 스윕: 리스트의 <13속도> 기술로 이을 수 있다)가 있으면 그것을 쓰고, 횟수가
        제한된 허가(어질리티 핸즈 ①: 턴당 1번 리스트의 핀프 기술)는 소모하지 않는다.

        데미지 보정을 무시하는 허가가 겹쳐도 하나만 쓴다. 겟 페이즈를 잃는 허가(레이징 펀치)보다
        대가가 없는 허가(상대 파키 디펜스 ②)를 먼저 쓴다.
        """
        consumed = []
        waivers = []
        seen = set()
        zone_only = []
        unlimited_zone_permission = False
        for rule in rules or []:
            allow_zones = rule.get('allow_zones') or []
            usage_key = self._limited_grant_key(rule)
            if found_zone != 'hand' and found_zone in allow_zones and not usage_key:
                unlimited_zone_permission = True
            if not usage_key or usage_key in seen:
                continue
            if allow_zones and found_zone not in allow_zones:
                continue
            if rule.get('optional_ignore_damage_penalty') and not use_optional_ignore:
                continue
            if rule.get('optional_ignore_speed') and not use_optional_speed_ignore:
                continue
            seen.add(usage_key)
            if rule.get('optional_ignore_damage_penalty'):
                waivers.append(rule)
            elif (
                found_zone != 'hand' and allow_zones
                and set(rule) <= self._ZONE_PERMISSION_ONLY_KEYS
            ):
                zone_only.append(rule)
            else:
                consumed.append(rule)
        if zone_only and not unlimited_zone_permission:
            consumed.append(zone_only[0])
        if waivers:
            consumed.append(min(waivers, key=lambda rule: bool(rule.get('skip_get_on_use'))))
        return consumed

    def _limited_grant_available(self, grant, role):
        key = self._limited_grant_key(grant)
        if not key:
            return True
        scope = str(grant.get('usage_scope') or 'turn')
        # 읽기만 한다. 빈 사용 기록을 만들면 확인만 했는데 상태가 바뀐다.
        used = (
            ((self.engine_state.get('usage') or {}).get(scope) or {})
            .get(role) or {}
        ).get(str(key), 0)
        return _number(used) < max(1, _number(grant.get('max_uses'), 1))

    def _limited_grant_projected_available(self, grant, role, combo):
        """Check an action proposal without collapsing a multi-use grant.

        A proposal may present several Combo cards together.  The legacy
        projected key set correctly protected once-only grants, but treated a
        ``max_uses: 2`` grant as exhausted after the first proposed card.  A
        count map preserves both rules while runtime usage remains authoritative
        when the cards resolve one by one.
        """
        key = self._limited_grant_key(grant)
        if not key:
            return True
        scope = str(grant.get('usage_scope') or 'turn')
        actual = _number((
            ((self.engine_state.get('usage') or {}).get(scope) or {})
            .get(role) or {}
        ).get(str(key), 0))
        counts = (combo or {}).get('projected_limited_usage_counts') or {}
        if counts:
            projected = _number(counts.get(str(key), 0))
        else:
            projected = sum(
                str(item) == str(key)
                for item in (
                    (combo or {}).get('projected_limited_usage_keys') or []
                )
            )
        maximum = max(1, _number(grant.get('max_uses'), 1))
        return actual + projected < maximum

    def _consume_limited_grant(self, grant, role):
        key = self._limited_grant_key(grant)
        if not key:
            return
        scope = str(grant.get('usage_scope') or 'turn')
        usage = (
            self.engine_state.setdefault('usage', {}).setdefault(scope, {})
            .setdefault(role, {})
        )
        usage[str(key)] = _number(usage.get(str(key))) + 1
        self.emit('limited_use_consumed', role, {
            'usage_key': str(key), 'scope': scope, 'count': usage[str(key)],
        })

    def _open_catch_or_cleanup(self):
        # Effect-granted catches are exhausted before the first FP catch is
        # calculated.  FP is calculated again after each resolved catch so a
        # catch card can legitimately open another catch.
        catches = [
            catch for catch in (self.engine_state.get('granted_catches') or [])
            if self._limited_grant_available(catch, catch.get('owner'))
        ]
        self.engine_state['granted_catches'] = []
        self.engine_state['catch_queue'] = self._catches_in_priority_order(catches)
        self.engine_state['catch_fp_history'] = []
        self._continue_catch_queue()

    def _catch_has_legal_option(self, catch):
        role = (catch or {}).get('owner')
        if role not in PLAYER_SIDES:
            return False
        if catch.get('random_pick'):
            return bool(self._random_catch_candidates(role, catch))
        if self._legal_catch_options(role, catch):
            return True
        exemption = self._catch_source_break_exemption(role, catch)
        return bool(
            exemption
            and self._legal_catch_options(
                role, catch,
                counter_exemptions={str(exemption.get('counter') or '')},
            )
        )

    def _remember_declined_fp_catch(self, catch):
        if (catch or {}).get('source') != 'fp' or (catch or {}).get('performed'):
            return
        owner = catch.get('owner')
        negative_side = opponent(owner) if owner in PLAYER_SIDES else None
        if (
            negative_side in PLAYER_SIDES
            and _number(self.state['players'][negative_side].get('fp')) < 0
        ):
            preserved = self.engine_state.setdefault(
                'preserve_negative_fp_through_recovery', [],
            )
            if negative_side not in preserved:
                preserved.append(negative_side)

    def _catch_counter_cost_affordable(
        self, role, rule, *, counter_exemptions=None,
    ):
        cost = (rule or {}).get('counter_cost') or {}
        if not cost:
            return True
        key = str(cost.get('counter') or '')
        if key and key in set(counter_exemptions or []):
            return True
        amount = max(0, _number(cost.get('amount')))
        current = _number(
            self.state['players'][role].setdefault('passive_state', {})
            .get(key, {}).get('count')
        )
        return bool(key and current >= amount)

    def _legal_catch_options(
        self, role, catch, *, ignore_cost_for=None, counter_exemptions=None,
    ):
        if not catch or catch.get('owner') != role:
            return []
        if not self._limited_grant_available(catch, role):
            return []
        counter_exemptions = (
            set(counter_exemptions or ()) | self._granted_catch_counter_exemptions(catch)
        ) or None
        options = []
        base_zones = set(catch.get('allow_zones') or ['hand'])
        zone_grants = self._catch_zone_grants(role)
        for zone in self.state['players'][role]['zones']:
            for card in self._zone(role, zone):
                if not _is_attack(card) or _is_special(card):
                    continue
                catch_rules = self._catch_rules(role, card)
                projected_card = self._project_card_for_use(
                    card, role, 'catch',
                )
                card_zones = {
                    allowed_zone
                    for rule in catch_rules
                    for allowed_zone in (rule.get('allow_zones') or [])
                }
                zone_grant = None
                if zone not in base_zones and zone not in card_zones:
                    zone_grant = next((
                        grant for grant in zone_grants
                        if zone in (grant.get('allow_zones') or [])
                        and card_matches(
                            card, grant.get('where'), self.state,
                            {'controller': role, 'source_card': card},
                        )
                    ), None)
                    if zone_grant is None:
                        continue
                grant_extra = {'zone_grant': zone_grant} if zone_grant else {}
                ignore_cost = card.get('instance_id') == ignore_cost_for
                use_allowed = self._card_use_allowed(
                    card, role, 'catch', ignore_cost=ignore_cost,
                )
                # 고정 속도 전용 비용(fixed_speed_only)은 원래 속도 캐치에 필요 없다(Q-AUTO-013).
                original_use_allowed = use_allowed or self._card_use_allowed(
                    card, role, 'catch', ignore_cost=ignore_cost, original_speed=True,
                )
                if not original_use_allowed:
                    continue
                opponent_card = ((self.engine_state.get('battle') or {}).get(opponent(role)) or {}).get('card')
                if self._rule_blocked('catch', role, card, opponent_card):
                    continue
                maximum = catch.get('max_speed')
                fixed_rule = next((
                    rule for rule in catch_rules
                    if rule.get('fixed_speed') is not None
                    and rule.get('optional_fixed_speed') is None
                ), None)
                fixed_speed = fixed_rule.get('fixed_speed') if fixed_rule else None
                minimum = catch.get('min_speed')
                matches_catch = card_matches(
                    projected_card, catch.get('where'), self.state,
                    {'controller': role, 'source_card': projected_card},
                )
                # "캐치 시 N속도로 사용할 수 있다"는 N속도 또는 원래 속도 중 고른다.
                # "N속도로 사용한다"(speed_required)만 N속도로 강제한다.
                speed_choices = [fixed_speed]
                if fixed_speed is not None and not fixed_rule.get('speed_required'):
                    speed_choices.append(None)
                for choice in speed_choices:
                    original_choice = choice is None and fixed_speed is not None
                    if not (original_use_allowed if original_choice else use_allowed):
                        continue
                    effective_speed = (
                        _number(choice) if choice is not None
                        else self.card_stat(
                            projected_card, 'frame', role, include_fp=False,
                        )
                    )
                    if (
                        minimum is not None and effective_speed < _number(minimum)
                    ) or (
                        maximum is not None and effective_speed > _number(maximum)
                    ) or not matches_catch:
                        continue
                    options.append({
                        'card': card, 'catch_rule_index': None,
                        'fixed_speed': choice,
                        **({'original_speed': True} if choice is None and fixed_speed is not None else {}),
                        **grant_extra,
                    })
                for rule_index, rule in enumerate(catch_rules):
                    optional_speed = rule.get('optional_fixed_speed')
                    if optional_speed is None or not use_allowed or not self._catch_counter_cost_affordable(
                        role, rule, counter_exemptions=counter_exemptions,
                    ):
                        continue
                    optional_speed = _number(optional_speed)
                    if minimum is not None and optional_speed < _number(minimum):
                        continue
                    if maximum is not None and optional_speed > _number(maximum):
                        continue
                    if not card_matches(
                        projected_card, catch.get('where'), self.state,
                        {'controller': role, 'source_card': projected_card},
                    ):
                        continue
                    options.append({
                        'card': card, 'catch_rule_index': rule_index,
                        'optional_fixed_speed': optional_speed,
                        'fixed_speed': optional_speed,
                        'counter_cost': fast_deepcopy(
                            rule.get('counter_cost') or {},
                        ),
                        **grant_extra,
                    })
        return options

    def _catch_zone_grants(self, role):
        """효과로 받은 캐치 존 허가(세이크리드 서클 ②: 이번 턴 리스트의 기술 1장)."""
        return [
            modifier for modifier in self.engine_state.get('modifiers') or []
            if modifier.get('op') == 'catch_zone_grant'
            and (modifier.get('player') or modifier.get('controller')) == role
            and self._limited_grant_available(modifier, role)
        ]

    @staticmethod
    def _granted_catch_counter_exemptions(catch):
        """캐치를 줄 때 이미 정해진 카운터 소모 면제(나이트메어 주테: 먼저 브레이크했을 때)."""
        counter_key = str(((catch or {}).get('counter_exemption') or {}).get('counter') or '')
        return {counter_key} if counter_key else set()

    def _catch_source_break_exemption(self, role, catch):
        exemption = catch.get('counter_exemption_on_source_break') or {}
        counter_key = str(exemption.get('counter') or '')
        source_id = catch.get('source')
        source_owner, source_zone, _index, source_card = self._find_location(
            source_id,
        )
        if (
            not counter_key or not source_card or source_owner != role
            or source_zone in {None, 'break'}
        ):
            return None
        if (
            self._card_ignores_effect(
                source_card, role, source_id, zone=source_zone,
            )
            or self._rule_blocked(
                'break', role, source_card, zone=source_zone,
            )
            or self._break_rule_prevents(
                source_card, source_zone, role,
                effect_controller=role, direct_controller=role,
            )
            or not self._zone_limit_allows(source_card, role, 'break')
        ):
            return None
        return {'counter': counter_key, 'source': source_id}

    def _legal_catch_cards(self, role, catch, *, ignore_cost_for=None):
        cards = []
        seen = set()
        for option in self._legal_catch_options(
            role, catch, ignore_cost_for=ignore_cost_for,
        ):
            card = option['card']
            instance_id = card.get('instance_id')
            if instance_id in seen:
                continue
            seen.add(instance_id)
            cards.append(card)
        return cards

    def _random_catch_candidates(self, role, catch):
        if not catch or catch.get('owner') != role:
            return []
        if not self._limited_grant_available(catch, role):
            return []
        return [
            card
            for zone in (catch.get('allow_zones') or ['hand'])
            for card in self._zone(role, zone)
            if card_matches(
                card, catch.get('where'), self.state,
                {'controller': role, 'source_card': card},
            )
        ]

    def _play_random_catch(self, role):
        # Q-AUTO-007: the player first commits to the Catch, then one card is
        # drawn at random from every matching card (e.g. all face-down cards
        # in their lumen zone).  An unusable card stays face down where it is
        # and the Catch fizzles; a usable one must be played.
        catch = self.engine_state.get('catch') or {}
        if catch.get('owner') != role or not catch.get('random_pick'):
            raise IllegalAction('무작위 캐치를 사용할 수 없습니다.')
        candidates = self._random_catch_candidates(role, catch)
        if not candidates:
            raise IllegalAction('무작위로 고를 캐치 후보가 없습니다.')
        selected = self.random_choice(
            [{'id': card.get('instance_id')} for card in candidates], 1,
            actor=role,
        )
        chosen_id = selected[0]['id']
        card = self._find_card(chosen_id, owner=role)
        pinned = dict(catch)
        pinned['where'] = {**(catch.get('where') or {}), 'instance_id': chosen_id}
        pinned['random_pick'] = False
        options = self._legal_catch_options(role, pinned)
        option = next(
            (item for item in options if item.get('catch_rule_index') is None),
            options[0] if options else None,
        )
        self.emit('random_catch_drawn', role, {
            'card': self._public_action_card(card or {}),
            'usable': bool(option),
        })
        if not option:
            self.emit('catch_fizzled', role, {
                'reason': 'random_card_not_catchable',
                'card_instance_id': chosen_id,
                'source': catch.get('source'),
            })
            self.end_catch()
            return
        catch.update(pinned)
        self._play_catch(
            role, chosen_id, catch_rule_index=option.get('catch_rule_index'),
            original_speed=bool(option.get('original_speed')),
        )

    def _play_catch(
        self, role, instance_id, *, cost_paid=False, catch_rule_index=None,
        source_break_counter_exemption=None, source_break_paid=False,
        original_speed=False,
    ):
        catch = self.engine_state.get('catch') or {}
        card = self._find_card(instance_id, owner=role)
        if catch.get('owner') != role or not card:
            raise IllegalAction('캐치에 사용할 수 없는 카드입니다.')
        options = [
            option for option in self._legal_catch_options(
                role, catch,
                ignore_cost_for=instance_id if cost_paid else None,
                counter_exemptions={source_break_counter_exemption}
                if source_break_counter_exemption else None,
            )
            if (option.get('card') or {}).get('instance_id') == instance_id
            and option.get('catch_rule_index') == catch_rule_index
            and bool(option.get('original_speed')) == bool(original_speed)
        ]
        selected_option = options[0] if options else None
        resolved_catch_rules = self._catch_rules(role, card)
        _owner, found_zone, _index, _card = self._find_location(instance_id)
        card_rule_zones = {
            zone
            for rule in resolved_catch_rules
            for zone in (rule.get('allow_zones') or [])
        }
        if (
            found_zone not in set(catch.get('allow_zones') or ['hand']) | card_rule_zones
            and not (selected_option or {}).get('zone_grant')
        ):
            card = None
        if not card or not selected_option:
            raise IllegalAction('캐치에 사용할 수 없는 카드입니다.')
        counter_exemptions = (
            {str(source_break_counter_exemption)}
            if source_break_counter_exemption else set()
        ) | self._granted_catch_counter_exemptions(catch)
        if source_break_counter_exemption and not source_break_paid:
            exemption = self._catch_source_break_exemption(role, catch)
            if (
                not exemption
                or exemption.get('counter') != source_break_counter_exemption
            ):
                raise IllegalAction('캐치 원본을 브레이크해 비용을 면제할 수 없습니다.')
            resume_play = {
                'kind': 'catch', 'card_instance_id': instance_id,
                'catch_rule_index': catch_rule_index,
                'original_speed': bool(original_speed),
                'source_break_counter_exemption': source_break_counter_exemption,
                'source_break_paid': True, 'cost_paid': bool(cost_paid),
            }
            resume_item = {
                'kind': 'play_resume', 'role': role, 'play': resume_play,
            }
            self.engine_state.setdefault('domain_queue', []).insert(
                0, resume_item,
            )
            broken = self.break_card(
                exemption['source'], reason='granted_catch_counter_exemption',
                effect_controller=role, effect_source=exemption['source'],
                direct_controller=role,
            )
            if broken is None:
                self.engine_state['domain_queue'] = [
                    item for item in self.engine_state.get('domain_queue') or []
                    if item is not resume_item
                ]
                raise IllegalAction('캐치 원본을 브레이크할 수 없습니다.')
            self.emit('catch_source_broken_for_counter_exemption', role, {
                'source_card_instance_id': exemption['source'],
                'catch_card_instance_id': instance_id,
                'counter': source_break_counter_exemption,
            })
            return
        if not cost_paid and self._begin_play_cost(
            role, card, 'catch', {
                'kind': 'catch', 'card_instance_id': instance_id,
                'catch_rule_index': catch_rule_index,
                'original_speed': bool(original_speed),
                'source_break_counter_exemption': source_break_counter_exemption,
                'source_break_paid': bool(source_break_paid),
                'cost_paid': True,
            },
        ):
            return
        catch['performed'] = True
        self.engine_state.pop('preserve_negative_fp_through_recovery', None)
        if selected_option.get('zone_grant'):
            self._consume_limited_grant(selected_option['zone_grant'], role)
        counter_cost = selected_option.get('counter_cost') or {}
        if counter_cost:
            counter_key = str(counter_cost.get('counter') or '')
            counter_amount = max(0, _number(counter_cost.get('amount')))
            if not self._catch_counter_cost_affordable(
                role, selected_option, counter_exemptions=counter_exemptions,
            ):
                raise IllegalAction('캐치 속도 변경 비용을 지불할 수 없습니다.')
            if counter_key in counter_exemptions:
                self.emit('catch_counter_cost_waived', role, {
                    'card_instance_id': instance_id,
                    'counter': counter_key, 'amount': counter_amount,
                    'fixed_speed': selected_option.get('fixed_speed'),
                })
            else:
                self.change_counter(
                    role, counter_key, -counter_amount, minimum=0,
                )
                self.emit('catch_counter_cost_paid', role, {
                    'card_instance_id': instance_id,
                    'counter': counter_key, 'amount': counter_amount,
                    'fixed_speed': selected_option.get('fixed_speed'),
                })
        applied_catch_rules = [
            rule for index, rule in enumerate(resolved_catch_rules)
            if rule.get('optional_fixed_speed') is None
            or index == catch_rule_index
        ]
        # Q&A 406/641: effect-granted catch opportunities are offered in
        # priority order.  Once one player actually catches, every previously
        # queued opportunity from that catch window misses its timing.  Effects
        # triggered by the catching card can still grant a new catch later.
        missed_catches = list(self.engine_state.get('catch_queue') or [])
        self.engine_state['catch_queue'] = []
        for missed in missed_catches:
            self.emit('catch_skipped', missed.get('owner'), {
                'reason': 'timing_missed',
                'source': missed.get('source'),
            })
        # Rulebook p35: declaring a catch resets both FP before the catching
        # card applies its own hit judgment FP.
        for side in PLAYER_SIDES:
            self.set_fp(side, 0, source='catch_declared')
        # 캐치로 FP가 초기화됐으니, 캐치 기술이 다시 얻은 FP는 새 캐치 조건이다
        # (8.8.1 연속 캐치). 같은 FP 수치라도 이전 서명으로 막지 않는다.
        self.engine_state['catch_fp_history'] = []
        self._consume_limited_grant(catch, role)
        # 캐치한 기술은 공개된 채 배틀 존에 놓인다. 이동 기록도 공개해야 상대 화면에
        # 뒷면 카드로 남지 않는다.
        self.move_card(instance_id, 'battle', reason='catch', face_up=True)
        card['face_up'] = True
        self._mark_card_used(card, role, 'catch')
        catch_sources = self.engine_state.setdefault('catch_source_ids', [])
        if instance_id not in catch_sources:
            catch_sources.append(instance_id)
        fixed_speed = selected_option.get('fixed_speed')
        if fixed_speed is not None:
            self.add_modifier({
                'op': 'fix_speed', 'controller': role, 'player': role,
                'source': instance_id, 'where': {'instance_id': instance_id},
                'stat': 'frame', 'value': _number(fixed_speed), 'duration': 'battle',
            })
        self.engine_state['pipeline'] = {
            'kind': 'catch_resolution', 'stage': 'use', 'owner': role,
            'card_instance_id': instance_id, 'card': fast_deepcopy(card),
            'grant': fast_deepcopy(catch),
            'catch_rules': fast_deepcopy(applied_catch_rules),
            'catch_rule_index': catch_rule_index,
            'fixed_speed': (
                _number(fixed_speed) if fixed_speed is not None else None
            ),
            'counter_spend_exemptions': [
                {
                    'counter': counter_key,
                    'card_instance_id': instance_id,
                }
                for counter_key in sorted(counter_exemptions)
            ],
        }
        self.engine_state['step'] = 'catch_resolution'
        if counter_exemptions:
            # Q&A 131: 나이트메어 주테를 브레이크하고 캐치한 기술은 「모든 효과」에서 은연을
            # 소모하지 않는다. 캐치 처리가 끝난 뒤의 콤보 시(배드 캐쳐 ①) 등에서도 보이도록
            # 이번 배틀이 끝날 때까지 남긴다.
            waivers = self.engine_state.setdefault('counter_spend_exemptions', [])
            for counter_key in sorted(counter_exemptions):
                waiver = {'counter': counter_key, 'card_instance_id': instance_id}
                if waiver not in waivers:
                    waivers.append(waiver)
        catch_damage_bonus = _number(catch.get('damage_bonus'))
        if catch_damage_bonus:
            # 실제 데미지는 캐치 처리에서 더한다. 화면의 카드 데미지 표시(stat_changes)도
            # 이 캐치가 끝날 때까지 「캐치한 기술의 데미지+200」을 반영하도록 남긴다.
            self.engine_state.setdefault('catch_damage_bonus', {})[instance_id] = (
                catch_damage_bonus
            )
        self._refresh_continuous_rules()

    def _catch_rules(self, role, card):
        definition = self._definition_for_card(card)
        context = {
            'controller': role, 'opponent': opponent(role),
            'controller_hp': self.state['players'][role].get('hp'),
            'controller_fp': self.state['players'][role].get('fp'),
            'opponent_hp': self.state['players'][opponent(role)].get('hp'),
            'opponent_fp': self.state['players'][opponent(role)].get('fp'),
            'source_card': card, 'use_context': 'catch',
        }
        return [
            rule for rule in definition.get('catch_rules') or []
            if isinstance(rule, dict)
            and not (
                rule.get('numbered_effect')
                and (card or {}).get('numbered_effects_negated')
            )
            and condition_matches(rule.get('condition'), self.state, context)
        ]

    @staticmethod
    def _catch_effect_replacement_definition(replacement):
        """Build the temporary ability set for one effect-modified Catch.

        Printed characteristics and use legality remain those of the selected
        card. Only its abilities are replaced while the Catch pipeline exists,
        so the live card is never polluted with a persistent override.
        """
        if not isinstance(replacement, dict):
            return None
        abilities = []
        for item in replacement.get('abilities') or []:
            if not isinstance(item, dict):
                continue
            event = str(item.get('event') or '')
            effects = item.get('effects')
            if event not in {'use', 'catch', 'hit', 'after_use'} or not effects:
                continue
            abilities.append({
                'id': str(item.get('id') or f'catch-replacement-{event}'),
                'kind': 'function', 'mode': 'mandatory',
                'timing': item.get('timing') or event,
                'visibility': 'public', 'active_zones': ['battle'],
                'trigger': {'event': event},
                'effects': fast_deepcopy(effects),
            })
        if not abilities:
            return None
        return {'schema_version': 1, 'abilities': abilities}

    def _fire_catch_combo_judgment(self, pipeline):
        """캐치한 기술의 콤보 판정으로 "콤보 시" 효과를 한 번만 유발한다.

        콤보 타임을 열 수 있는지 확인하기 전에 해결한다. 레기온 「팔라딘」의 리스트 획득처럼
        이 효과로 첫 두 장을 이을 수 있게 되기도 한다(블레이드 오브 상투스 캐치).
        """
        pipeline['combo_judgment_fired'] = True
        source_id = pipeline['card_instance_id']
        live_source = self._find_card(source_id)
        self._fire('combo', {
            'controller': pipeline['owner'],
            'source_card_instance_id': source_id,
            'special_combo': False,
            'combo_judgment': True,
            'combo_number': 1,
            'use_context': 'catch',
            **({'source_card': fast_deepcopy(live_source)} if live_source else {}),
        })

    def _advance_catch_pipeline(self, pipeline):
        role, card = pipeline['owner'], pipeline['card']
        context = {
            'controller': role,
            'source_card_instance_id': pipeline['card_instance_id'],
            'source_card': card, 'catch': True,
            'fixed_speed': pipeline.get('fixed_speed'),
            # "<8속도 키스> 기술의 히트 시"(서풍의 제피르)처럼 속도를 보는 조건이
            # 캐치한 기술의 속도(고정 속도가 있으면 그 값)를 쓰도록 넘긴다.
            'controller_speed': (
                _number(pipeline.get('fixed_speed'))
                if pipeline.get('fixed_speed') is not None
                else self.card_stat(card, 'frame', role, include_fp=False)
            ),
            'catch_rule_index': pipeline.get('catch_rule_index'),
            'counter_spend_exemptions': fast_deepcopy(
                pipeline.get('counter_spend_exemptions') or [],
            ),
        }
        stage = pipeline['stage']
        if stage == 'use':
            self._fire('use', context)
            pipeline['stage'] = 'catch'
            return not self.is_waiting
        if stage == 'catch':
            self._fire('catch', context)
            pipeline['stage'] = 'grab_negation'
            return not self.is_waiting
        if stage == 'grab_negation':
            # 8.8.2: 캐치로 사용한 그랩도 상대가 패의 그랩을 브레이크해 무효로 할 수 있다.
            pipeline['stage'] = 'hit'
            if self._offer_catch_grab_negation(role, card):
                return False
            return True
        if stage == 'hit':
            if str(card.get('hit') or '') == '콤보':
                # 8.7.2: 캐치 공격의 히트 판정이 콤보면 콤보 타임에 진입한다.
                self.engine_state['combo_time'] = True
                self.engine_state['combo_time_sides'] = sorted({
                    *(self.engine_state.get('combo_time_sides') or []), role,
                })
            self._fire('hit', context)
            pipeline['stage'] = 'opponent_hit'
            return not self.is_waiting
        if stage == 'opponent_hit':
            pipeline['stage'] = 'combo_judgment'
            # 캐치한 기술의 히트는 맞은 쪽에게 "상대 히트 시"다(글레이셜 블룸: 루멘 존의 이 기술).
            # 자신의 히트 시 효과 뒤에 처리한다(Q&A 574/577). 배틀 판정 때 이미 유발된 배틀 존
            # 기술이 다시 유발되지 않도록 원천 기술 없이 루멘·특성·얼티밋 존의 반응만 연다.
            self._fire('opponent_hit', {
                'controller': opponent(role),
                'opponent_card': card,
                'opponent_card_instance_id': pipeline['card_instance_id'],
                'catch': True, 'opponent_catch': True,
                'source_battle_card_only': True,
                # "세트된 카드"(잼 데이 ③)는 맞은 쪽이 이번 배틀에 사용한 기술에 세트된 카드다.
                'event_host_instance_id': (
                    ((self.engine_state.get('battle') or {}).get(opponent(role)) or {})
                    .get('instance_id')
                ),
            })
            return not self.is_waiting
        if stage == 'combo_judgment':
            pipeline['stage'] = 'damage'
            if str(card.get('hit') or '') != '콤보':
                return True
            # 히트 시 효과(서풍의 제피르)가 판정을 콤보로 바꾼 경우에도 콤보 타임에 진입한다.
            self.engine_state['combo_time'] = True
            self.engine_state['combo_time_sides'] = sorted({
                *(self.engine_state.get('combo_time_sides') or []), role,
            })
            if (
                not pipeline.get('continue_after_source_left')
                and not self._find_card(
                    pipeline['card_instance_id'], owner=role, zone='battle',
                )
            ):
                return True
            # "콤보 시"는 배틀 판정과 같이 데미지와 "사용 후"보다 먼저다(Q&A 387). 라이! 촙!의
            # 사용 후 오버 리밋이 되어도 이미 지난 "콤보 시"는 발동하지 않는다(Q&A 78).
            self._fire_catch_combo_judgment(pipeline)
            return not self.is_waiting
        if stage == 'damage':
            if (
                not pipeline.get('continue_after_source_left')
                # 자신의 "콤보 시" 효과로 배틀 존을 떠났다면(작열대선풍) 배틀처럼 데미지는 준다.
                and not pipeline.get('combo_judgment_fired')
                and not self._find_card(
                    pipeline['card_instance_id'], owner=role, zone='battle',
                )
            ):
                self.emit('catch_interrupted', role, {
                    'reason': 'source_card_left_battle',
                    'card_instance_id': pipeline['card_instance_id'],
                })
                self.engine_state['pipeline'] = None
                self.end_catch()
                return True
            # 히트 시 효과로 들어온 지속 효과 카드도 캐치 데미지에 반영한다.
            self._refresh_continuous_rules()
            self.deal_damage(
                opponent(role), max(
                    0,
                    self.card_stat(card, 'damage', role)
                    + _number((pipeline.get('grant') or {}).get('damage_bonus')),
                ),
                source='catch', context=context,
            )
            self.change_fp(role, _fp_value(card.get('hit')), source='catch', context=context)
            pipeline['stage'] = 'after_use'
            return True
        if stage == 'after_use':
            pipeline['stage'] = 'card_rule_cleanup'
            self._break_deck_rule_after_use(pipeline.get('card_instance_id'), role)
            self._fire('after_use', context)
            return not self.is_waiting
        if stage == 'card_rule_cleanup':
            # Set the continuation first: breaking a normal attack can open a
            # mandatory list-replenishment decision and pause the pipeline.
            pipeline['stage'] = 'grant_cleanup'
            if any(
                rule.get('break_after_use')
                for rule in (pipeline.get('catch_rules') or [])
            ):
                catch_card_id = pipeline.get('card_instance_id')
                catch_owner, catch_zone, _index, _catch_card = self._find_location(
                    catch_card_id,
                )
                if catch_owner == role and catch_zone not in {None, 'break'}:
                    self.break_card(catch_card_id, reason='card_catch_rule_after_use')
            return not self.is_waiting
        if stage == 'grant_cleanup':
            grant = pipeline.get('grant') or {}
            source_id = grant.get('source')
            catch_card_id = pipeline.get('card_instance_id')
            if grant.get('break_after_use') and catch_card_id:
                catch_owner, catch_zone, _index, _catch_card = self._find_location(catch_card_id)
                if catch_owner == role and catch_zone not in {None, 'break'}:
                    self.break_card(catch_card_id, reason='granted_catch_after_use')
            if grant.get('break_source_after_use') and source_id:
                source_owner, source_zone, _index, _source_card = self._find_location(source_id)
                if source_owner == role and source_zone not in {None, 'break'}:
                    self.break_card(source_id, reason='granted_catch_source_after_use')
            if grant.get('return_catch_to_hand_after_use') and catch_card_id:
                # 「캐치한 기술 … 사용한 기술을 패로 가져온다」: 사용을 마친 캐치 기술을
                # 배틀 존에서 패로 가져온다.
                catch_owner, catch_zone, _index, _catch_card = self._find_location(catch_card_id)
                if catch_owner == role and catch_zone == 'battle':
                    self.move_card(catch_card_id, 'hand', reason='granted_catch_return_after_use', cause=source_id)
                    self.emit('catch_card_returned', role, {
                        'card_instance_id': catch_card_id,
                        'source_card_instance_id': source_id,
                    })
            if grant.get('return_source_to_hand') and source_id:
                source_owner, source_zone, _index, _source_card = self._find_location(source_id)
                if source_owner == role and source_zone not in {None, 'hand', 'side', 'break'}:
                    self.move_card(source_id, 'hand', reason='granted_catch_source_return', cause=source_id)
                    self.emit('catch_source_returned', role, {
                        'card_instance_id': source_id,
                        'catch_card_instance_id': pipeline.get('card_instance_id'),
                    })
            pipeline['stage'] = 'opportunity_resolved'
            return True
        if stage == 'opportunity_resolved':
            # Q&A 490: an effect that happens after a granted Catch is
            # processed must wait until the Catch card's use/after-use steps
            # finish, but must run before a Combo granted by that Catch opens.
            pipeline['stage'] = 'done'
            self._fire_catch_opportunity_resolved(
                pipeline.get('grant') or {},
                catch_card=card,
                declined=False,
            )
            return not self.is_waiting
        self.engine_state['pipeline'] = None
        if self.engine_state.get('end_battle_requested'):
            self._finish_catch_end(
                self.engine_state.get('catch') or pipeline.get('grant') or {},
            )
            return True
        granted = list(self.engine_state.pop('granted_combos', []) or [])
        next_combo = self._next_available_combo(granted)
        if next_combo:
            self.engine_state['catch'] = None
            self.engine_state['resume_catch_after_combo'] = True
            self.engine_state.setdefault('combo_queue', []).extend(granted)
            self.grant_combo(
                next_combo.get('owner'), source=next_combo.get('source'),
                special=next_combo.get('special', True),
            )
            return True
        if str(card.get('hit') or '') == '콤보':
            if not pipeline.get('combo_judgment_fired'):
                # "콤보 시"는 combo_judgment 단계에서 이미 유발했다. 그 단계가 없던 때
                # 저장된 진행 중 캐치나, 그 뒤에 콤보 판정이 된 기술만 여기서 유발한다.
                self.engine_state['pipeline'] = pipeline
                self._fire_catch_combo_judgment(pipeline)
                return not self.is_waiting
            printed_combo = {
                'owner': role, 'source': pipeline['card_instance_id'],
                'special': False, 'combo_triggered': True,
            }
            if self._combo_grant_can_open(printed_combo):
                self.engine_state['catch'] = None
                self.engine_state['resume_catch_after_combo'] = True
                self.grant_combo(
                    role, source=pipeline['card_instance_id'],
                    use_context='catch', trigger_event=False,
                )
                return True
            self._emit_unavailable_combo(printed_combo)
            # The Catch card itself produced a printed Combo judgment.  With
            # no legal initial pair, no Combo card can be played, but Combo
            # Time still ends and must expose its cleanup timing.  This is
            # observable for delayed effects such as CB02-AT-006.
            self.engine_state['catch'] = None
            self.engine_state['resume_catch_after_combo'] = True
            self.grant_combo(
                role, source=pipeline['card_instance_id'],
                use_context='catch', announce_start=False,
                trigger_event=False,
            )
            self.end_combo()
            return True
        self.end_catch()
        return True

    def end_catch(self):
        catch = self.engine_state.get('catch')
        if not catch:
            return
        self._remember_declined_fp_catch(catch)
        if not catch.get('opportunity_resolved'):
            self._fire_catch_opportunity_resolved(catch, declined=True)
            if self.is_waiting:
                self.engine_state['pipeline'] = {
                    'kind': 'catch_end', 'stage': 'done',
                    'catch': fast_deepcopy(catch),
                }
                self.engine_state['step'] = 'catch_resolution'
                return
        self._finish_catch_end(catch)

    def _fire_catch_opportunity_resolved(
        self, catch, *, catch_card=None, declined=False,
    ):
        catch = catch or {}
        if catch.get('opportunity_resolved'):
            return
        catch['opportunity_resolved'] = True
        current = self.engine_state.get('catch') or {}
        if (
            current.get('owner') == catch.get('owner')
            and current.get('source') == catch.get('source')
        ):
            current['opportunity_resolved'] = True
        source_id = catch.get('source')
        if not source_id or source_id == 'fp':
            return
        source_card = self._find_card(source_id)
        context = {
            'controller': catch.get('owner'),
            'source_card_instance_id': source_id,
            'source_card': fast_deepcopy(source_card),
            'catch_card': fast_deepcopy(catch_card),
            'catch_card_instance_id': (catch_card or {}).get('instance_id'),
            'catch_declined': bool(declined),
            'source_only_event': True,
        }
        self.emit('catch_opportunity_resolved', catch.get('owner'), {
            'source': source_id,
            'catch_card_instance_id': context['catch_card_instance_id'],
            'declined': bool(declined),
        })
        self._fire('catch_opportunity_resolved', context)

    def _advance_catch_end_pipeline(self, pipeline):
        self.engine_state['pipeline'] = None
        catch = self.engine_state.get('catch') or pipeline.get('catch')
        if catch:
            self._finish_catch_end(catch)
        return True

    def _finish_catch_end(self, catch):
        self.emit('catch_ended', catch.get('owner'), {})
        if self.engine_state.pop('end_battle_requested', False):
            missed = [
                *(self.engine_state.get('catch_queue') or []),
                *(self.engine_state.get('granted_catches') or []),
            ]
            self.engine_state['catch_queue'] = []
            self.engine_state['granted_catches'] = []
            self.engine_state['catch'] = None
            self.engine_state.pop('catch_fp_history', None)
            for opportunity in missed:
                self.emit('catch_skipped', opportunity.get('owner'), {
                    'reason': 'battle_ended_by_effect',
                    'source': opportunity.get('source'),
                })
            self._cleanup_battle()
            return
        self._continue_catch_queue()

    def _catches_in_priority_order(self, catches):
        """Q&A 641: 서로 효과로 캐치 권한을 얻으면 우선권이 있는 쪽이 먼저 캐치한다.

        권한이 생긴 순서는 우선권을 따르지 않을 수 있다(호러블 킨드레드의 체력 지불이
        피의 잔향 선택을 끼워 넣는 동안 니야아앙의 권한이 먼저 생기는 경우 등).
        같은 플레이어의 권한끼리는 생긴 순서를 유지한다.
        """
        order = {side: index for index, side in enumerate(self._priority_order())}
        return sorted(
            catches, key=lambda catch: order.get(catch.get('owner'), len(order)),
        )

    def _continue_catch_queue(self):
        queue = self.engine_state.get('catch_queue') or []
        newly_granted = list(self.engine_state.get('granted_catches') or [])
        if newly_granted:
            self.engine_state['granted_catches'] = []
            queue[0:0] = self._catches_in_priority_order(newly_granted)
        while queue:
            next_catch = queue.pop(0)
            if not self._limited_grant_available(next_catch, next_catch.get('owner')):
                self.emit('catch_skipped', next_catch.get('owner'), {
                    'reason': 'usage_limit', 'usage_key': next_catch.get('usage_key'),
                })
                continue
            if not self._catch_has_legal_option(next_catch):
                self.emit('catch_skipped', next_catch.get('owner'), {
                    'reason': 'no_legal_card',
                    'source': next_catch.get('source'),
                })
                self._fire_catch_opportunity_resolved(
                    next_catch, declined=True,
                )
                if self.is_waiting:
                    self.engine_state['catch'] = next_catch
                    self.engine_state['pipeline'] = {
                        'kind': 'catch_end', 'stage': 'done',
                        'catch': fast_deepcopy(next_catch),
                    }
                    self.engine_state['step'] = 'catch_resolution'
                    return
                continue
            self.engine_state['catch'] = next_catch
            self.engine_state['step'] = 'catch'
            self.emit('catch_started', next_catch.get('owner'), fast_deepcopy(next_catch))
            return

        history = self.engine_state.setdefault('catch_fp_history', [])
        for side in self._priority_order():
            fp = _number(self.state['players'][side].get('fp'))
            other_fp = _number(self.state['players'][opponent(side)].get('fp'))
            if not ((fp > 0 and other_fp == 0) or (fp == 0 and other_fp < 0)):
                continue
            signature = f'{side}:{fp}:{other_fp}'
            if signature in history:
                continue
            history.append(signature)
            next_catch = {
                'owner': side, 'source': 'fp',
                'max_speed': fp if fp > 0 else -other_fp,
                'fp_signature': signature,
            }
            if not self._catch_has_legal_option(next_catch):
                self._remember_declined_fp_catch(next_catch)
                self.emit('catch_skipped', side, {
                    'reason': 'no_legal_card', 'source': 'fp',
                    'max_speed': next_catch.get('max_speed'),
                })
                continue
            self.engine_state['catch'] = next_catch
            self.engine_state['step'] = 'catch'
            self.emit('catch_started', side, fast_deepcopy(next_catch))
            return

        self.engine_state['catch'] = None
        self.engine_state.pop('catch_fp_history', None)
        self._cleanup_battle()

    def _cleanup_battle(self):
        pipeline = {
            'kind': 'battle_cleanup', 'stage': 'battle_end',
            'index': 0, 'replenish_index': 0,
        }
        self.engine_state['step'] = 'battle_cleanup'
        self.engine_state['pipeline'] = pipeline
        return self._advance_cleanup_pipeline(pipeline)

    def _advance_cleanup_pipeline(self, pipeline):
        stage = pipeline.get('stage')
        if stage == 'battle_end':
            pipeline['stage'] = 'prepare_cards'
            self._fire('battle_end', {'phase': 'battle'})
            return not self.is_waiting
        if stage == 'prepare_cards':
            used_order = []
            battle = self.engine_state.get('battle') or {}
            pipeline['defense_over'] = self._record_defense_over(battle)
            combo_or_catch_ids = self._combo_or_catch_card_ids()
            for side in self._priority_order():
                if (battle.get(side) or {}).get('instance_id'):
                    instance_id = battle[side]['instance_id']
                    if not self._find_card(instance_id, owner=side, zone='battle'):
                        continue
                    destination = 'list' if instance_id in combo_or_catch_ids else 'hand'
                    used_order.append((side, instance_id, destination))
            combo = self.engine_state.get('combo') or {}
            combo_owner = combo.get('owner')
            used_order.extend(
                (combo_owner, instance_id, 'list')
                for instance_id in combo.get('used') or []
            )
            known_ids = {
                instance_id for _side, instance_id, _destination in used_order
            }
            for side in self._priority_order():
                for card in list(self._zone(side, 'battle')):
                    if card.get('instance_id') in known_ids:
                        continue
                    # Cards not present in the original ready battle are combo
                    # or catch cards and therefore go to the list (p44).
                    destination = (
                        'hand' if card.get('return_to_hand_on_attachment_expiry')
                        else 'list'
                    )
                    used_order.append((side, card.get('instance_id'), destination))
                    known_ids.add(card.get('instance_id'))
            for side in self._priority_order():
                for cards in self.state['players'][side]['zones'].values():
                    for card in list(cards):
                        instance_id = card.get('instance_id')
                        if instance_id in known_ids:
                            continue
                        if (
                            card.get('attached_to')
                            and card.get('return_to_hand_on_attachment_expiry')
                        ):
                            used_order.append((side, instance_id, 'hand'))
                            known_ids.add(instance_id)
            pipeline.update({'stage': 'cards', 'used_order': used_order, 'index': 0})
            return True
        defense_over = bool(pipeline.get('defense_over'))
        if stage == 'cards':
            used_order = pipeline.get('used_order') or []
            index = _number(pipeline.get('index'))
            if index >= len(used_order):
                pipeline['stage'] = 'finalize'
                return True
            side, instance_id, destination = used_order[index]
            pipeline['index'] = index + 1
            card = self._find_card(instance_id)
            if not card:
                return True
            if card.get('virtual'):
                owner, zone, index, _card = self._find_location(instance_id)
                self.state['players'][owner]['zones'][zone].pop(index)
                return True
            card_owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else side
            if card.get('break_after_use'):
                # 보통은 '사용 후' 타이밍에 이미 브레이크됐다.
                if self._find_location(instance_id)[1] != 'break':
                    self.break_card(instance_id, reason='deck_rule_after_use')
            elif _is_special(card):
                self.break_card(instance_id, reason='battle_cleanup')
            elif defense_over:
                self.move_card(instance_id, 'break', to_player=card_owner, reason='battle_cleanup')
                self.emit('card_broken', card_owner, {'card_instance_id': instance_id, 'reason': 'defense_over'})
                self._fire('card_broken', {
                    'controller': card_owner, 'source_card_instance_id': instance_id,
                    'source_card': fast_deepcopy(card), 'reason': 'defense_over',
                })
            else:
                self.move_card(instance_id, destination, to_player=card_owner, reason='battle_cleanup')
            return not self.is_waiting
        if stage == 'finalize':
            self.engine_state['battle'] = {}
            self.engine_state.pop('catch_damage_bonus', None)
            self.engine_state.pop('counter_spend_exemptions', None)
            self.engine_state.pop('continuous_judgments', None)
            self.engine_state.pop('announced_judgments', None)
            # 이번 배틀에서 남은 "배틀 페이즈 종료" 요청은 다음 배틀로 넘기지 않는다.
            self.engine_state.pop('end_battle_requested', None)
            for side in PLAYER_SIDES:
                for cards in self.state['players'][side]['zones'].values():
                    for card in cards:
                        if card.get('attachment_expires') == 'battle':
                            card.pop('attached_to', None)
                            card.pop('attachment_expires', None)
                            card.pop('return_to_hand_on_attachment_expiry', None)
                            card.pop('set_order', None)
                        if card.get('move_to_hand_blocked_until') == 'battle':
                            card.pop('move_to_hand_blocked_until', None)
            # 콤보 타임이 열리지 않은 배틀에서는 콤보 종료 정리가 없다. "콤보 타임 중" 효과(클라이막스! ②)가
            # 다음 턴까지 남아 쌓이지 않게 여기서도 끝낸다.
            self._expire_modifiers('combo')
            self._expire_modifiers('battle')
            self.engine_state['ready_cards'] = {}
            self.engine_state['granted_catches'] = []
            self.engine_state['combo'] = None
            self.engine_state.pop('combo_time', None)
            self.engine_state.pop('combo_time_sides', None)
            self.engine_state.pop('combo_source_ids', None)
            self.engine_state.pop('combo_used_ids', None)
            self.engine_state.pop('catch_source_ids', None)
            self._reset_usage('battle')
            deferred_hand_adjustments = list(
                self.engine_state.pop('deferred_hand_adjustments', []) or []
            )
            for side in deferred_hand_adjustments:
                self._queue_hand_limit_adjustment(
                    side, defer_during_battle=False,
                )
            pipeline['stage'] = 'defense_over' if defense_over else 'advance'
            return True
        if stage == 'defense_over':
            pipeline['stage'] = 'replenish'
            self.emit('defense_over', 'system', {})
            self._fire('defense_over', {})
            return not self.is_waiting
        if stage == 'replenish':
            index = _number(pipeline.get('replenish_index'))
            if index < len(PLAYER_SIDES):
                pipeline['replenish_index'] = index + 1
                self._offer_break_replenishment(PLAYER_SIDES[index])
                return not self.is_waiting
            pipeline['stage'] = 'advance'
            return True
        self.engine_state['pipeline'] = None
        if self.engine_state.pop('restart_ready_after_cleanup', False):
            # 캐치 그랩 무효: 같은 턴의 레디 페이즈를 다시 진행한다.
            self.state['phase'] = 'ready'
            self.engine_state['step'] = 'ready_actions'
            self.engine_state['ready_cards'] = {}
            self.engine_state['battle'] = {}
            self.engine_state.pop('catch_damage_bonus', None)
            self.engine_state.pop('counter_spend_exemptions', None)
            return True
        self._advance_phase('get')
        return not self.is_waiting

    def _breaks_defense_over(self, event, battle):
        """이 이벤트가 디펜스 오버 연속 횟수를 0으로 되돌리는가(운영 결정 2026-12-04).

        디펜스 오버는 양쪽이 수비 기술을 냈고, 레디한 그 수비 기술의 효과가 발동하지
        않았고, FP 보정(배틀 속도에 쓴 FP)을 제외하면 FP·체력이 변하지 않았을 때 센다.
        루멘 존·패시브 등 다른 카드의 효과는 FP·체력을 바꾸지 않으면 되돌리지 않는다.
        """
        payload = event.get('payload') or {}
        event_type = event.get('type')
        if event_type == 'effect_resolved':
            readied = {
                (battle.get(side) or {}).get('instance_id')
                or ((battle.get(side) or {}).get('card') or {}).get('instance_id')
                for side in PLAYER_SIDES
            } - {None, ''}
            return payload.get('card_instance_id') in readied
        if event_type == 'fp_changed':
            return (
                _number(payload.get('amount')) != 0
                and payload.get('source') not in DEFENSE_OVER_FP_CORRECTION_SOURCES
            )
        if event_type in ('hp_changed', 'damage_dealt'):
            return _number(payload.get('amount')) != 0
        return False

    def _record_defense_over(self, battle):
        both_defense = all(_is_defense((battle.get(side) or {}).get('card')) for side in PLAYER_SIDES)
        if 'defense_over_activity' in battle:
            quiet = not battle.get('defense_over_activity')
        else:
            # 배포 전에 시작된 배틀이나 이벤트 수로 배틀을 꾸민 검수 시나리오.
            # 배틀 시작 뒤에 생긴 같은 종류의 이벤트만 본다.
            quiet = True
            for event_type, key in (
                ('damage_dealt', 'damage_event_count_before'),
                ('fp_changed', 'fp_event_count_before'),
                ('effect_resolved', 'effect_count_before'),
            ):
                same = [event for event in self.events if event.get('type') == event_type]
                if any(
                    self._breaks_defense_over(event, battle)
                    for event in same[_number(battle.get(key)):]
                ):
                    quiet = False
        if both_defense and quiet:
            count = _number(self.engine_state.get('defense_over_count')) + 1
        else:
            count = 0
        # 횟수를 0으로 되돌리지 않는다. 같은 상황이 네 번째 이후로 이어지면 배틀마다 다시
        # 디펜스 오버다(룰 9.4.2, Q&A 45).
        self.engine_state['defense_over_count'] = count
        return count >= 3

    def _get_card(self, role, instance_id):
        if role != self.engine_state.get('current_actor'):
            raise IllegalAction('현재 Get 차례가 아닙니다.')
        if role in (self.engine_state.get('forced_get_designators') or {}):
            raise IllegalAction('상대가 지정한 기술을 획득해야 합니다.')
        source_zone = 'ultimate' if self._find_card(instance_id, owner=role, zone='ultimate') else 'list'
        card = self._find_card(instance_id, owner=role, zone=source_zone)
        hand_move_blocked = self._hand_move_blocked(card)
        if (
            not card or _is_special(card)
            or (
                hand_move_blocked
                and card.get('move_to_hand_blocked_until') != 'turn'
            )
            or self._rule_blocked('get_card', role, card)
        ):
            raise IllegalAction('획득할 수 없는 카드입니다.')
        # Q&A 652: Wicked Shadow's current-turn lock still lets its owner
        # declare that card for Get.  The move is prevented, but the Get is
        # consumed.  Longer locks remain illegal commands and are never
        # offered as legal actions.
        # 겟은 자기 리스트에서 자기 패로 가져온다. 상대가 놓은 카드(이제벨의 거미 등)도
        # 원래 소유자가 아니라 가져간 플레이어의 패로 간다.
        self.move_card(instance_id, 'hand', to_player=role, reason='get')
        self._finish_get_action(role, instance_id)

    def _finish_get_action(self, role, instance_id):
        done = self.engine_state.setdefault('get_done', [])
        done.append(role)
        self.emit('get_completed', role, {'card_instance_id': instance_id})
        order = self.engine_state.get('get_order') or []
        if len(done) >= len(order):
            self.engine_state['current_actor'] = None
            self._advance_phase('recovery')
        else:
            self.engine_state['current_actor'] = order[len(done)]
            self._begin_get_turn(order[len(done)])

    def _begin_get_turn(self, side):
        """``side``의 Get 차례를 연다.

        「자신의 Get 시」 효과(밤까치 ② 등)는 Get 페이즈 시작이 아니라 자기 차례가
        왔을 때 유발된다. 우선권 플레이어가 아니면 상대의 Get이 완전히 끝난 뒤다.
        상대가 지정하는 Get(forced_get)은 그 효과를 처리한 다음에 연다.
        """
        self._fire('get_turn_start', {
            'phase': 'get', 'get_player': side,
            'excluded_controllers': [opponent(side)],
        })
        if self.is_waiting:
            self.engine_state['forced_get_pending'] = side
            return
        self._open_pending_forced_get(side)

    def _open_pending_forced_get(self, side):
        self.engine_state.pop('forced_get_pending', None)
        if (
            self.state.get('phase') != 'get'
            or self.engine_state.get('current_actor') != side
            or side in (self.engine_state.get('replaced_get') or {})
        ):
            return False
        return self._open_forced_get_decision()

    def replace_get_action(self, side, *, source=None):
        """Consume the normal Get only after its replacement succeeded."""
        if side not in PLAYER_SIDES or self.state.get('phase') != 'get':
            raise EngineError('현재 Get을 대체할 수 없습니다.')
        if side in (self.engine_state.get('get_done') or []):
            raise EngineError('이미 Get을 완료했습니다.')
        self.engine_state.setdefault('replaced_get', {})[side] = {
            'source': source,
        }
        self.emit('get_replaced', side, {'source': source})

    def _settle_replaced_get_action(self):
        if self.state.get('phase') != 'get':
            return False
        role = self.engine_state.get('current_actor')
        replacement = (
            self.engine_state.setdefault('replaced_get', {}).pop(role, None)
            if role in PLAYER_SIDES else None
        )
        if not replacement:
            if self.engine_state.get('forced_get_pending') in PLAYER_SIDES:
                pending = self.engine_state.get('forced_get_pending')
                self._open_pending_forced_get(pending)
                return True
            return False
        self.engine_state.pop('forced_get_pending', None)
        self._finish_get_action(role, None)
        return True

    def _open_forced_get_decision(self):
        beneficiary = self.engine_state.get('current_actor')
        chooser = (self.engine_state.get('forced_get_designators') or {}).get(beneficiary)
        if beneficiary not in PLAYER_SIDES or chooser not in PLAYER_SIDES:
            return False
        options = [
            {
                'id': card.get('instance_id'),
                'label': card.get('name') or '카드',
                'owner': beneficiary, 'zone': 'list',
            }
            for card in self._zone(beneficiary, 'list')
            if (
                not _is_special(card)
                and not self._hand_move_blocked(card)
                and not self._rule_blocked('get_card', beneficiary, card)
            )
        ]
        options.sort(key=lambda item: str(item.get('id')))
        if not options:
            self.engine_state.setdefault('forced_get_designators', {}).pop(beneficiary, None)
            self.engine_state.setdefault('forced_get_turns', {}).pop(
                beneficiary, None,
            )
            self._finish_get_action(beneficiary, None)
            return False
        self.create_decision(
            owner=chooser, kind='forced_get_designation',
            prompt='상대가 획득할 리스트의 기술을 선택하세요.',
            options=options, minimum=1, maximum=1,
            default=[options[0]['id']],
            continuation={
                'type': 'forced_get_designation',
                'beneficiary': beneficiary,
            },
        )
        return True

    def _resolve_forced_get_designation(self, beneficiary, instance_id):
        chooser = (self.engine_state.get('forced_get_designators') or {}).get(beneficiary)
        if (
            beneficiary != self.engine_state.get('current_actor')
            or chooser not in PLAYER_SIDES
        ):
            raise IllegalAction('현재 강제 Get 선택이 아닙니다.')
        card = self._find_card(instance_id, owner=beneficiary, zone='list')
        if (
            not card or _is_special(card)
            or self._hand_move_blocked(card)
            or self._rule_blocked('get_card', beneficiary, card)
        ):
            raise IllegalAction('지정하여 획득할 수 없는 카드입니다.')
        self.engine_state.setdefault('forced_get_designators', {}).pop(beneficiary, None)
        self.engine_state.setdefault('forced_get_turns', {}).pop(
            beneficiary, None,
        )
        self.move_card(
            instance_id, 'hand', to_player=beneficiary, reason='forced_designated_get',
        )
        self.emit('forced_get_completed', chooser, {
            'beneficiary': beneficiary, 'card_instance_id': instance_id,
        })
        self._finish_get_action(beneficiary, instance_id)

    def _recovery_core(self, skipped=()):
        # 음수 FP는 리커버리에서 0으로 되돌리지 않는다. FP는 다음 배틀에서 전부
        # 소모하거나 캐치·콤보 종료로 0이 될 때까지 유지된다(운영진 답변 2026-11-18:
        # 가디언·화접으로 방어 측이 FP를 얻어 캐치가 성립하지 않아도 음수 FP는 남는다).
        self.engine_state.pop('preserve_negative_fp_through_recovery', None)

    # ------------------------------------------------------------------
    # Timers, decisions, no-response and rewind

    def _timeout_seconds(self, key, fallback):
        settings = self.engine_state.get('settings') or {}
        if key in settings:
            value = settings.get(key)
            return None if value is None else max(0, _number(value))
        return fallback

    def _start_clock(self, kind, *, owner, seconds):
        if seconds is None or _number(seconds) <= 0:
            self._clear_clock()
            return
        # 화면에 표시되었다는 알림(acknowledge_clock)을 받으면 그때부터 seconds가 흐른다.
        # 알림이 없으면 대기 여유만큼 더 기다린다.
        self.engine_state['clock'] = {
            'id': f'{kind}:{owner}:{self.now.isoformat()}:{_number(self.engine_state.get("command_count"))}',
            'kind': kind, 'owner': owner, 'duration_seconds': int(seconds),
            'deadline': (
                self.now + timedelta(seconds=int(seconds) + CLOCK_ACK_WAIT_SECONDS)
            ).isoformat(),
            'seen': False,
            'grace_seconds': _clock_grace_seconds(kind),
            'paused': False, 'pause_reason': '', 'paused_by': None,
        }
        if kind != 'action':
            self.emit('clock_started', 'system', {'kind': kind, 'owner': owner, 'seconds': int(seconds)})

    def _clear_clock(self):
        self.engine_state['clock'] = None

    def _observed_clock(self):
        """화면용 제한 시간. 기기 시계가 서버와 달라도 맞도록 남은 밀리초를 함께 보낸다."""
        clock = fast_deepcopy(self.engine_state.get('clock'))
        if clock and not clock.get('paused'):
            deadline = _as_datetime(clock.get('deadline'))
            if deadline is not None:
                clock['remaining_ms'] = max(0, int((deadline - self.now).total_seconds() * 1000))
        return clock

    def reconcile_clock(self, *, both_disconnected=False, at=None):
        """지난 마감을 정산한다. ``at``은 판정 기준 시각(명령이 서버에 도착한 때)이다.

        명령이 세션 잠금을 기다리는 동안 마감이 지나도, 도착한 때가 마감 안이면 받아 준다.
        """
        clock = self.engine_state.get('clock') or {}
        if not clock or clock.get('paused') or both_disconnected:
            return False
        deadline = _as_datetime(clock.get('deadline'))
        # 표시된 시간이 0이 되기 직전에 낸 행동이 통신 지연으로 늦게 도착해도 받아 준다.
        # 이전에 저장된 시계도 지금 기준의 여유를 쓴다.
        grace = timedelta(seconds=max(
            _number(clock.get('grace_seconds'), 0),
            _clock_grace_seconds(clock.get('kind')),
        ))
        moment = _as_datetime(at) or self.now
        if not deadline or moment < deadline + grace:
            return False
        kind = clock.get('kind')
        owner = clock.get('owner')
        self._clear_clock()
        if kind == 'ready' and owner == 'both':
            self._judge_ready_timeout()
        elif kind == 'ready':
            self._ready_timeout(owner)
        elif kind == 'decision':
            self._decision_timeout(owner)
        elif kind == 'action':
            self._action_timeout()
        elif kind == 'rewind':
            self.emit('rewind_expired', 'system', {'requested_by': (self.engine_state.get('rewind_request') or {}).get('requested_by')})
            self.engine_state['rewind_request'] = None
        self._continue()
        return True

    def _pause_clock(self, role, reason):
        clock = self.engine_state.get('clock') or {}
        if not clock or clock.get('owner') == role:
            raise IllegalAction('이 타이머를 일시정지할 수 없습니다.')
        if not reason:
            raise IllegalAction('일시정지 사유가 필요합니다.')
        deadline = _as_datetime(clock.get('deadline'))
        remaining = max(0, int((deadline - self.now).total_seconds())) if deadline else 0
        remaining = min(remaining, int(_number(clock.get('duration_seconds'), remaining)))
        clock.update({'paused': True, 'remaining_seconds': remaining, 'pause_reason': reason, 'paused_by': role, 'deadline': None})
        self.emit('clock_paused', role, {'kind': clock.get('kind'), 'reason': reason, 'remaining_seconds': remaining})

    def _resume_clock(self, role):
        clock = self.engine_state.get('clock') or {}
        if not clock.get('paused'):
            raise IllegalAction('일시정지된 타이머가 없습니다.')
        remaining = max(0, _number(clock.get('remaining_seconds')))
        clock.update({'paused': False, 'seen': True, 'deadline': (self.now + timedelta(seconds=remaining)).isoformat(), 'remaining_seconds': None})
        self.emit('clock_resumed', role, {'kind': clock.get('kind'), 'remaining_seconds': remaining})

    def create_decision(
        self, *, owner, kind, prompt, options, minimum=1, maximum=1,
        default=None, optional=False, distinct_by=None, continuation=None,
        unavailable=None,
    ):
        normalized = []
        for index, option in enumerate(options or []):
            if isinstance(option, dict):
                option_id = str(option.get('id') if option.get('id') is not None else index)
                normalized.append({**fast_deepcopy(option), 'id': option_id})
            else:
                normalized.append({'id': str(option), 'label': str(option)})
        if minimum > len(normalized) or maximum < minimum:
            raise EffectResolutionError('필수 선택 후보가 부족합니다.')
        decision = {
            'id': self._next_id('decision'), 'owner': owner, 'kind': kind, 'prompt': str(prompt or ''),
            'options': normalized, 'minimum': int(minimum), 'maximum': int(maximum),
            'default': [str(item) for item in (default or [])], 'optional': bool(optional),
            'distinct_by': distinct_by,
            'continuation': fast_deepcopy(continuation or {}), 'created_at': self.now.isoformat(),
        }
        identical_tokens = (
            self._interchangeable_token_ids(normalized, int(minimum))
            if int(minimum) == int(maximum) else None
        )
        if identical_tokens:
            # 똑같은 개수 표시 토큰(거미·단검) 몇 장을 고르는 선택은 결과가 같으므로
            # 화면은 묻지 않고 이 선택을 바로 제출한다(Q-AUTO-012).
            decision['auto_select'] = identical_tokens
        hidden_options = self._conceal_hidden_card_options(owner, decision)
        if hidden_options:
            decision['hidden_options'] = hidden_options
        if unavailable:
            # 고를 수 없는 선택지는 이유와 함께 따로 보여 준다(제출 검증·AI는 options만 본다).
            decision['unavailable_options'] = fast_deepcopy(unavailable)
        source = _decision_source(continuation)
        if source:
            # 어느 카드의 어떤 능력에 대한 선택인지. 선택자 본인에게만 보이며
            # AI 덱 설정이 능력별로 발동·선택 규칙을 고르는 데 쓴다.
            decision['source'] = source
        self.engine_state['pending_decision'] = decision
        self._start_clock(
            'decision', owner=owner,
            seconds=self._timeout_seconds(
                'effect_timeout_seconds', DEFAULT_EFFECT_CHOICE_SECONDS,
            ),
        )
        self.emit('decision_requested', owner, {'decision_id': decision['id'], 'kind': kind}, visibility='private')
        return decision

    def _card_hidden_from(self, role, card):
        """Whether ``role`` sees ``card`` only as a face-down card (same rule as the observed board)."""
        if not card or card.get('token_supply') or role not in PLAYER_SIDES:
            return False
        return not (
            role == card.get('owner') or card.get('face_up') or card.get('publicly_known')
        )

    def _conceal_hidden_card_options(self, owner, decision):
        """뒷면 카드를 고르는 선택지는 매번 순서를 섞고 식별자를 가린다.

        상대 패처럼 선택자가 볼 수 없는 카드를 고르는 효과(요한의 홀짝 추측 등)에서
        선택지가 패의 자리나 카드 고유 ID와 이어지면 같은 카드를 계속 맞출 수 있다.
        엔진 안에서는 실제 카드 ID를 그대로 쓰고, 선택자에게 보이는 선택지와 제출만
        섞인 순서의 익명 ID로 바꾼다. 반환값은 {익명 ID: 실제 ID}이며 섞인 순서를 따른다.
        """
        hidden = [
            str(option.get('id')) for option in decision.get('options') or []
            # 'card'를 함께 보낸 선택지는 그 카드를 선택자에게 일부러 보여 주는 경우다
            # (무응답 상대의 패에서 레디할 카드 지정 등).
            if not option.get('card')
            and self._card_hidden_from(owner, self._find_card(str(option.get('id'))))
        ]
        if not hidden:
            return {}
        counter = _number(self.engine_state.get('random_counter'))
        self.engine_state['random_counter'] = counter + 1
        random.Random(f'{self.seed}:{counter}:hidden-options').shuffle(hidden)
        return {
            f'{decision["id"]}-hidden-{position + 1}': real
            for position, real in enumerate(hidden)
        }

    @staticmethod
    def _public_decision_options(decision, options):
        """선택자에게 보낼 선택지: 뒷면 카드는 섞인 순서의 익명 선택지로 바꾼다."""
        hidden = (decision or {}).get('hidden_options') or {}
        if not hidden:
            return options
        reverse = {real: public for public, real in hidden.items()}
        concealed = [
            {
                'id': public, 'label': f'뒷면 카드 {position + 1}',
                **{key: option[key] for key in ('owner', 'zone') if key in option},
            }
            for position, (public, real) in enumerate(hidden.items())
            for option in options or []
            if str(option.get('id')) == real
        ]
        slots = iter(concealed)
        return [
            next(slots) if str(option.get('id')) in reverse else option
            for option in options or []
        ]

    @staticmethod
    def _decision_public_ids(decision, ids):
        reverse = {real: public for public, real in ((decision or {}).get('hidden_options') or {}).items()}
        return [reverse.get(str(item), str(item)) for item in ids or []]

    @staticmethod
    def _decision_real_ids(decision, selected):
        hidden = (decision or {}).get('hidden_options') or {}
        return [hidden.get(str(item), str(item)) for item in selected or []]

    def _decision_options_for(self, role, decision):
        if decision.get('owner') != role:
            return []
        return self._public_decision_options(
            decision, fast_deepcopy(decision.get('options') or []),
        )

    def _submit_decision(self, role, decision_id, selected):
        decision = self.engine_state.get('pending_decision') or {}
        if decision.get('id') != decision_id or decision.get('owner') != role:
            raise IllegalAction('현재 선택 요청과 일치하지 않습니다.')
        valid = {str(item.get('id')) for item in decision.get('options') or []}
        selected = [str(item) for item in selected]
        if len(selected) != len(set(selected)) or any(item not in valid for item in selected):
            raise IllegalAction('유효하지 않은 선택 대상입니다.')
        distinct_by = decision.get('distinct_by')
        if distinct_by:
            values = [(self._find_card(item) or {}).get(distinct_by) for item in selected]
            if len(values) != len(set(values)):
                raise IllegalAction('서로 다른 값의 카드를 선택해야 합니다.')
        if not decision.get('minimum', 1) <= len(selected) <= decision.get('maximum', 1):
            raise IllegalAction('선택 수가 허용 범위를 벗어났습니다.')
        self._resolve_decision(decision, selected, timed_out=False)

    def effect_muted(self, item):
        """컨트롤러가 이번 턴 발동하지 않기로 한 임의 효과인지(그 카드의 그 효과만)."""
        muted = (self.engine_state.get('turn_muted_effects') or {}).get(item.get('controller'))
        ability = item.get('ability') or {}
        return bool(
            muted and muted.get('turn') == self.state.get('turn')
            and ability.get('mode') == 'optional'
            and not item.get('activation_preapproved')
            and [item.get('card_instance_id'), ability.get('id')] in muted['effects']
        )

    def _mute_effect_for_turn(self, role, decision_id, selected):
        """고른 임의 효과를 이번 턴 발동하지 않는다. 이번 턴에 다시 유발되어도 묻지 않는다.

        발동 여부 선택이면 발동하지 않은 것으로 끝난다. 순서 선택이면 그 효과만 빼고 진행한다:
        남은 것이 강제 효과 하나면 그대로 해결하고, 고를 것이 남으면 다시 묻는다.
        """
        decision = self.engine_state.get('pending_decision') or {}
        if decision.get('id') != decision_id or decision.get('owner') != role:
            raise IllegalAction('현재 선택 요청과 일치하지 않습니다.')
        continuation = decision.get('continuation') or {}
        kind = continuation.get('type')
        item = None
        if len(selected) == 1 and kind == 'optional_effect' and selected[0] == 'accept':
            item = continuation.get('item')
        elif len(selected) == 1 and kind == 'effect_order':
            group = (self.engine_state.get('resolution_order_groups') or {}).get(
                str(continuation.get('group_id') or ''),
            ) or {}
            item = next((
                entry for entry in group.get('items') or []
                if str(entry.get('resolution_order_id') or '') == selected[0]
            ), None)
        ability = (item or {}).get('ability') or {}
        if ability.get('mode') != 'optional':
            raise IllegalAction('이번 턴 발동하지 않을 임의 효과를 선택해야 합니다.')
        turn = self.state.get('turn')
        muted = self.engine_state.setdefault('turn_muted_effects', {})
        entry = muted.get(role)
        if not entry or entry.get('turn') != turn:
            entry = muted[role] = {'turn': turn, 'effects': []}
        entry['effects'].append([item.get('card_instance_id'), ability.get('id')])
        self._resolve_decision(
            decision, ['decline'] if kind == 'optional_effect' else [],
            timed_out=False, reoffer=True,
        )

    def _decision_timeout(self, owner):
        decision = self.engine_state.get('pending_decision') or {}
        if decision.get('owner') != owner:
            return
        valid = [str(item.get('id')) for item in decision.get('options') or []]
        if decision.get('optional') or decision.get('kind') == 'optional_effect':
            selected = ['decline'] if 'decline' in valid else []
        else:
            minimum = _number(decision.get('minimum'), 1)
            maximum = _number(decision.get('maximum'), minimum)
            selected = []
            distinct_values = set()
            distinct_by = decision.get('distinct_by')
            for item in decision.get('default') or []:
                distinct_value = (
                    (self._find_card(item) or {}).get(distinct_by)
                    if distinct_by else None
                )
                if (
                    item in valid and item not in selected and len(selected) < maximum
                    and (not distinct_by or distinct_value not in distinct_values)
                ):
                    selected.append(item)
                    distinct_values.add(distinct_value)
            for item in sorted(valid):
                if len(selected) >= minimum:
                    break
                distinct_value = (
                    (self._find_card(item) or {}).get(distinct_by)
                    if distinct_by else None
                )
                if item not in selected and (
                    not distinct_by or distinct_value not in distinct_values
                ):
                    selected.append(item)
                    distinct_values.add(distinct_value)
        self._resolve_decision(decision, selected, timed_out=True)

    def _resolve_decision(self, decision, selected, *, timed_out, reoffer=False):
        self.engine_state['pending_decision'] = None
        self._clear_clock()
        options_by_id = {
            str(option.get('id')): option
            for option in decision.get('options') or []
        }
        selected = [str(item) for item in selected]
        # 선택자에게 보이는 기록은 뒷면 카드를 익명 선택지로만 남긴다.
        public_selected = self._decision_public_ids(decision, selected)
        hidden_ids = set((decision.get('hidden_options') or {}).values())
        selected_options = []
        for selected_id, public_id in zip(selected, public_selected):
            option = options_by_id.get(str(selected_id)) or {}
            if selected_id in hidden_ids:
                selected_options.append({'id': public_id, 'label': '뒷면 카드'})
                continue
            selected_card = self._find_card(str(selected_id))
            selected_options.append({
                key: fast_deepcopy(value)
                for key, value in {
                    'id': str(selected_id),
                    'label': option.get('label') or str(selected_id),
                    'card_instance_id': (
                        option.get('card_instance_id')
                        or (selected_card or {}).get('instance_id')
                    ),
                    'card_id': (
                        option.get('card_id')
                        or (selected_card or {}).get('card_id')
                    ),
                    'card_code': (
                        option.get('card_code')
                        or (selected_card or {}).get('code')
                    ),
                }.items()
                if value is not None
            })
        self.emit('decision_resolved', decision.get('owner'), {
            'decision_id': decision.get('id'),
            'kind': decision.get('kind'),
            'prompt': decision.get('prompt'),
            'selected': public_selected,
            'selected_options': selected_options,
            'timed_out': timed_out,
        }, visibility='private')
        continuation = decision.get('continuation') or {}
        if continuation.get('type') == 'optional_effect':
            self.resolver.continue_optional(continuation.get('item') or {}, 'accept' in selected)
        elif continuation.get('type') == 'effect_order' and reoffer:
            self.resolver.reoffer_effect_order(continuation.get('group_id'))
        elif continuation.get('type') == 'effect_order':
            self.resolver.continue_effect_order(
                continuation.get('group_id'), selected[0] if selected else None,
            )
        elif continuation.get('type') == 'effect_choice':
            context = continuation.get('context') or {}
            context[continuation.get('selection_key') or 'selected'] = selected
            self.resolver.continue_effects(
                continuation.get('effects') or [], context,
            )
        elif continuation.get('type') == 'effect_branch':
            chosen_ids = (
                {str(item) for item in selected or []}
                if continuation.get('multiple')
                else {str(selected[0])} if selected else set()
            )
            # 여러 개를 고른 경우에도 카드에 적힌 순서대로 적용한다.
            effects = [
                effect
                for option in continuation.get('options') or []
                if str(option.get('id')) in chosen_ids
                for effect in option.get('effects') or []
            ]
            if effects:
                self.resolver.continue_effects(
                    effects, continuation.get('context') or {},
                )
        elif continuation.get('type') == 'hand_guess_card':
            self.resolver.continue_hand_guess_card(
                continuation.get('effect') or {},
                continuation.get('context') or {},
                selected[0] if selected else None,
            )
        elif continuation.get('type') == 'hand_guess_parity':
            self.resolver.resolve_hand_parity_guess(
                continuation.get('effect') or {},
                continuation.get('context') or {},
                continuation.get('card_instance_id'),
                selected[0] if selected else 'odd',
            )
        elif continuation.get('type') == 'hand_guess_repeat':
            self.resolver.continue_hand_guess_repeat(
                continuation.get('effect') or {},
                continuation.get('context') or {},
                continuation.get('attempt'),
                'accept' in selected,
            )
        elif continuation.get('type') == 'forced_get_designation':
            self._resolve_forced_get_designation(
                continuation.get('beneficiary'), selected[0] if selected else None,
            )
        elif continuation.get('type') == 'ability_target':
            self.resolver.continue_target(continuation.get('item') or {}, selected)
        elif continuation.get('type') == 'play_cost':
            cost = continuation.get('cost') or {}
            operation = cost.get('operation')
            cost_context = continuation.get('context') or {}
            selector = self._play_cost_selector(cost)
            current_options = {
                str(item.get('id'))
                for item in self.selector_options(selector, cost_context)
            }
            successful = []
            if all(instance_id in current_options for instance_id in selected):
                for instance_id in selected:
                    if self._pay_play_cost_item(
                        instance_id, cost, decision.get('owner'), cost_context,
                    ):
                        successful.append(instance_id)
            minimum = _number(resolve_value(
                selector.get('min', 1), self.state, cost_context,
            ), 1)
            if cost.get('best_effort'):
                minimum = min(minimum, len(decision.get('options') or []))
            if len(successful) >= minimum:
                self.emit('play_cost_paid', decision.get('owner'), {
                    'card_instance_id': cost_context.get(
                        'source_card_instance_id'
                    ),
                    'operation': operation, 'selected': successful,
                    'payment_timing': cost.get(
                        'payment_timing', 'before_play'
                    ),
                })
                self.engine_state.setdefault('domain_queue', []).append({
                    'kind': 'play_resume', 'role': decision.get('owner'),
                    'play': fast_deepcopy(continuation.get('play') or {}),
                })
            else:
                self.emit('play_cost_failed', decision.get('owner'), {
                    'card_instance_id': cost_context.get(
                        'source_card_instance_id'
                    ),
                    'operation': operation, 'selected': successful,
                    'minimum': minimum,
                })
        elif continuation.get('type') == 'battle_reveal_play_cost':
            cost = continuation.get('cost') or {}
            operation = cost.get('operation')
            cost_context = continuation.get('context') or {}
            selector = self._play_cost_selector(cost)
            current_options = {
                str(item.get('id'))
                for item in self.selector_options(selector, cost_context)
            }
            successful = []
            if all(instance_id in current_options for instance_id in selected):
                for instance_id in selected:
                    if self._pay_play_cost_item(
                        instance_id, cost, decision.get('owner'), cost_context,
                    ):
                        successful.append(instance_id)
            minimum = _number(resolve_value(
                selector.get('min', 1), self.state, cost_context,
            ), 1)
            side = continuation.get('side')
            source_id = cost_context.get('source_card_instance_id')
            if len(successful) >= minimum:
                self.emit('play_cost_paid', side, {
                    'card_instance_id': source_id, 'operation': operation,
                    'selected': successful,
                    'payment_timing': 'battle_reveal',
                })
            else:
                live_source = self._find_card(source_id)
                battle_source = (
                    (self.engine_state.get('battle') or {}).get(side) or {}
                ).get('card')
                for source in (live_source, battle_source):
                    if isinstance(source, dict):
                        source['technique_invalidated'] = True
                self.emit('play_cost_failed', side, {
                    'card_instance_id': source_id, 'operation': operation,
                    'selected': successful, 'minimum': minimum,
                    'payment_timing': 'battle_reveal',
                })
        elif continuation.get('type') == 'combo_speed_cost':
            cost = continuation.get('cost') or {}
            cost_context = continuation.get('context') or {}
            selector = {
                **(cost.get('selector') or {}),
                'as_operation': cost.get('operation'),
            }
            current_options = {
                str(item.get('id'))
                for item in self.selector_options(selector, cost_context)
            }
            successful = []
            if all(instance_id in current_options for instance_id in selected):
                for instance_id in selected:
                    moved = self.discard_card(
                        instance_id,
                        effect_controller=decision.get('owner'),
                        effect_source=continuation.get(
                            'card_instance_id'
                        ),
                    )
                    if moved is not None:
                        successful.append(instance_id)
            minimum = _number(resolve_value(
                selector.get('min', 1), self.state, cost_context,
            ), 1)
            source_id = continuation.get('card_instance_id')
            if len(successful) >= minimum:
                self.emit('combo_speed_cost_paid', decision.get('owner'), {
                    'card_instance_id': source_id,
                    'operation': cost.get('operation'),
                    'selected': successful,
                })
                play = fast_deepcopy(continuation.get('play') or {})
                play['cost_paid_for'] = continuation.get('cost_paid_for')
                play['speed_cost_paid_for'] = source_id
                self.engine_state.setdefault('domain_queue', []).append({
                    'kind': 'combo_speed_resume',
                    'role': decision.get('owner'), 'play': play,
                })
            else:
                self.emit('combo_speed_cost_failed', decision.get('owner'), {
                    'card_instance_id': source_id,
                    'operation': cost.get('operation'),
                    'selected': successful, 'minimum': minimum,
                })
                self.engine_state['pipeline'] = None
                if self.engine_state.get('combo'):
                    self.end_combo()
        elif continuation.get('type') == 'defense_cost':
            cost = continuation.get('cost') or {}
            operation = cost.get('operation')
            cost_context = continuation.get('context') or {}
            selector = {
                **fast_deepcopy(cost.get('selector') or {}),
                'as_operation': operation,
            }
            current_options = {
                str(item.get('id'))
                for item in self.selector_options(selector, cost_context)
            }
            successful = []
            for instance_id in selected:
                if instance_id == 'decline' or instance_id not in current_options:
                    continue
                moved = None
                if operation == 'discard':
                    moved = self.discard_card(
                        instance_id,
                        effect_controller=decision.get('owner'),
                        effect_source=continuation.get('card_instance_id'),
                    )
                if moved is not None:
                    successful.append(instance_id)
            minimum = _number(resolve_value(
                (cost.get('selector') or {}).get('min', 1),
                self.state, cost_context,
            ), 1)
            side = continuation.get('side')
            source = self._find_card(continuation.get('card_instance_id')) or (
                ((self.engine_state.get('battle') or {}).get(side) or {}).get('card')
                or {}
            )
            rule_index = _number(continuation.get('rule_index'))
            if len(successful) >= minimum:
                key = self._defense_cost_key(side, source, rule_index)
                paid = (self.engine_state.get('battle') or {}).setdefault(
                    'defense_costs_paid', [],
                )
                if key not in paid:
                    paid.append(key)
                self.emit('defense_cost_paid', side, {
                    'card_instance_id': source.get('instance_id'),
                    'rule_index': rule_index, 'operation': operation,
                    'selected': successful,
                })
            else:
                self.emit(
                    'defense_cost_declined'
                    if cost.get('optional') and 'decline' in selected
                    else 'defense_cost_failed', side, {
                    'card_instance_id': source.get('instance_id'),
                    'rule_index': rule_index, 'operation': operation,
                    'selected': successful, 'minimum': minimum,
                })
        elif continuation.get('type') == 'no_response_card':
            self._resolve_no_response_card(continuation.get('missing'), selected)
        elif continuation.get('type') == 'no_response_result':
            self.engine_state['forced_no_response_result'] = {
                'missing': continuation.get('missing'),
                'result': selected[0] if selected else 'hit',
            }
            self._advance_after_no_response(continuation.get('missing'))
        elif continuation.get('type') == 'break_replenish':
            if selected and selected[0] != 'decline':
                card = self._find_card(selected[0], owner=decision.get('owner'), zone='side')
                if card and (_is_attack(card) or _is_defense(card)) and not _is_special(card):
                    self.move_card(selected[0], 'list', reason='break_replenish')
        elif continuation.get('type') == 'hand_limit_discard':
            self._resolve_hand_limit_discard(
                continuation.get('player'), selected,
            )
        elif continuation.get('type') == 'grab_negation':
            if selected and selected[0] != 'decline':
                self._invalidate_grab(decision.get('owner'), selected[0])
        elif continuation.get('type') == 'catch_grab_negation':
            if selected and selected[0] != 'decline':
                self._invalidate_catch_grab(decision.get('owner'), selected[0])

    def _ready_timeout(self, missing):
        if missing not in PLAYER_SIDES or missing in self.engine_state.get('ready_cards', {}):
            return
        self._begin_no_response(missing, declared=False)

    def _begin_no_response(self, missing, *, declared):
        count = _number(self.engine_state.setdefault('no_response', {}).get(missing)) + 1
        self.engine_state['no_response'][missing] = count
        self.engine_state.setdefault('skip_get', {})[missing] = True
        self.emit('no_response', missing, {'count': count, 'declared': bool(declared)})
        pipeline = {
            'kind': 'no_response', 'missing': missing, 'count': count,
            'declared': bool(declared),
        }
        self.engine_state['pipeline'] = pipeline
        self._fire('no_response', {'controller': missing, 'count': count, 'declared': bool(declared)})
        if not self.is_waiting:
            self._advance_no_response_pipeline(pipeline)

    def _advance_no_response_pipeline(self, pipeline):
        missing = pipeline.get('missing')
        count = _number(pipeline.get('count'))
        declared = bool(pipeline.get('declared'))
        self.engine_state['pipeline'] = None
        if count >= 3:
            self._finish(opponent(missing), 'no_response_disqualification')
            return False
        chooser = opponent(missing)
        if declared:
            instance_id = self._append_virtual_no_response(missing)
            self.engine_state['ready_cards'][missing] = instance_id
            if chooser not in self.engine_state['ready_cards']:
                self._start_clock(
                    'ready', owner=chooser,
                    seconds=self._timeout_seconds(
                        'ready_timeout_seconds', DEFAULT_READY_SECONDS,
                    ),
                )
                return False
            other_card = self._find_card(self.engine_state['ready_cards'][chooser])
            if other_card and other_card.get('virtual'):
                self._clear_clock()
                self._advance_phase('battle')
            else:
                self._request_virtual_result(missing, chooser)
            return False
        options = [
            {
                'id': card.get('instance_id'),
                'label': card.get('name') or '카드',
                # This is intentionally disclosed only through the chooser's
                # private pending decision; the opponent hand itself remains
                # redacted in every board projection.
                'card': self._private_action_card(card),
            }
            for card in self._zone(missing, 'hand') if self._legal_ready_card(card)
        ]
        if options:
            self.create_decision(
                owner=chooser, kind='no_response_card', prompt='상대 손패에서 강제 레디할 카드를 선택하세요.',
                options=options, minimum=1, maximum=1, default=[sorted(item['id'] for item in options)[0]],
                continuation={'type': 'no_response_card', 'missing': missing},
            )
        else:
            self._create_virtual_no_response(missing, chooser)
        return False

    def _declare_no_response(self, missing):
        if any(self._legal_ready_card(card) for card in self._zone(missing, 'hand')):
            raise IllegalAction('사용 가능한 레디 카드가 있습니다.')
        self._begin_no_response(missing, declared=True)

    def _resolve_no_response_card(self, missing, selected):
        instance_id = selected[0] if selected else None
        card = self._find_card(instance_id, owner=missing, zone='hand')
        if not card or not self._legal_ready_card(card):
            self._create_virtual_no_response(missing, opponent(missing))
            return
        self.move_card(instance_id, 'battle', reason='no_response')
        card['face_up'] = False
        self.engine_state['ready_cards'][missing] = instance_id
        self._advance_after_no_response(missing)

    def _advance_after_no_response(self, missing):
        """Start the Battle only after the other player has also readied.

        A Ready timeout normally fires after the opponent already readied, but
        with "the opponent must Ready first" (Yohan's Third Eye) the waiting
        player has not chosen a card yet.  Opening the Battle then failed with
        "배틀 카드가 없습니다".
        """
        chooser = opponent(missing)
        if chooser not in (self.engine_state.get('ready_cards') or {}):
            self._start_clock(
                'ready', owner=chooser,
                seconds=self._timeout_seconds(
                    'ready_timeout_seconds', DEFAULT_READY_SECONDS,
                ),
            )
            return
        self._clear_clock()
        self._advance_phase('battle')

    def _create_virtual_no_response(self, missing, chooser):
        instance_id = self._append_virtual_no_response(missing)
        self.engine_state['ready_cards'][missing] = instance_id
        self._request_virtual_result(missing, chooser)

    def _append_virtual_no_response(self, missing):
        instance_id = f'virtual-no-response-{self.state.get("turn")}-{missing}'
        virtual = {
            'instance_id': instance_id, 'kind': 'virtual', 'owner': missing,
            'name': '무응답 기술', 'code': '__NO_RESPONSE__', 'type': '공격',
            'frame': 999, 'damage': 0, 'pos': None, 'hit': '0', 'guard': '0',
            'counter': '0', 'face_up': False, 'virtual': True,
        }
        self._zone(missing, 'battle').append(virtual)
        return instance_id

    def _request_virtual_result(self, missing, chooser):
        # The opponent chooses hit/counter by selecting which synthetic speed
        # result should be used.  This is represented as a mandatory decision.
        self.create_decision(
            owner=chooser, kind='no_response_result', prompt='무응답 기술에 대한 판정을 선택하세요.',
            options=[{'id': 'hit', 'label': '히트'}, {'id': 'counter', 'label': '카운터'}],
            minimum=1, maximum=1, default=['hit'],
            continuation={'type': 'no_response_result', 'missing': missing},
        )

    def _offer_grab_negation(self):
        self._refresh_continuous_rules()
        battle = self.engine_state.get('battle') or {}
        for defender in self._priority_order():
            attacker = opponent(defender)
            attacker_card = (battle.get(attacker) or {}).get('card')
            effective_attacker = self._effective_card_for_operation(
                attacker_card, 'special_judgment',
            )
            if not _has_grab(effective_attacker):
                continue
            if self._rule_blocked('grab_negation', defender):
                continue
            options = self._grab_negation_options(defender)
            if options:
                self.create_decision(
                    owner=defender, kind='grab_negation', prompt='패의 그랩을 브레이크해 상대 그랩을 무효로 할 수 있습니다.',
                    options=options,
                    minimum=0, maximum=1, default=[], optional=True,
                    continuation={'type': 'grab_negation'},
                )
                return True
        return False

    def _grab_negation_options(self, defender):
        return [
            {
                'id': card.get('instance_id'),
                'label': card.get('name') or '그랩 기술',
                'card_instance_id': card.get('instance_id'),
                'card': self._private_action_card(card),
            }
            for card in self._zone(defender, 'hand')
            if (
                _is_attack(card)
                and _has_grab(self._effective_card_for_operation(
                    card, 'special_judgment',
                ))
            )
            and not self._break_rule_prevents(
                card, 'hand', defender, direct_controller=defender,
            )
        ]

    def _offer_catch_grab_negation(self, attacker, card):
        defender = opponent(attacker)
        if not _has_grab(self._effective_card_for_operation(card, 'special_judgment')):
            return False
        if self._rule_blocked('grab_negation', defender):
            return False
        options = self._grab_negation_options(defender)
        if not options:
            return False
        self.create_decision(
            owner=defender, kind='grab_negation',
            prompt='패의 그랩을 브레이크해 상대가 캐치한 그랩을 무효로 할 수 있습니다.',
            options=options, minimum=0, maximum=1, default=[], optional=True,
            continuation={'type': 'catch_grab_negation'},
        )
        return True

    def _invalidate_catch_grab(self, defender, hand_grab_id):
        """8.8.3: 캐치 그랩 무효. 본래 배틀의 결과는 유지하고 캐치 카드만 패로 되돌린다.

        그 뒤 같은 턴의 레디 페이즈를 다시 진행한다. 배틀 페이즈를 끝내는 것이
        아니므로 배틀 종료 시 효과는 처리하지 않는다(Q&A 404).
        """
        pipeline = self.engine_state.get('pipeline') or {}
        moved = self.break_card(
            hand_grab_id, reason='grab_negation', direct_controller=defender,
        )
        if moved is None:
            return False
        attacker = opponent(defender)
        catch_id = pipeline.get('card_instance_id')
        catch_card = fast_deepcopy(pipeline.get('card') or {})
        if catch_id and self._find_card(catch_id, owner=attacker, zone='battle'):
            self.move_card(catch_id, 'hand', reason='grab_negated', cause=hand_grab_id)
        self.engine_state['catch'] = None
        self.engine_state['granted_catches'] = []
        self.engine_state['restart_ready_after_cleanup'] = True
        self.engine_state['step'] = 'battle_cleanup'
        self.engine_state['pipeline'] = {
            'kind': 'battle_cleanup', 'stage': 'prepare_cards',
            'index': 0, 'replenish_index': 0,
        }
        self._clear_clock()
        self.emit('grab_negated', defender, {
            'card_instance_id': hand_grab_id, 'catch_card_instance_id': catch_id,
        })
        if catch_card:
            self._fire('grab_negated', {
                'controller': attacker,
                'source_card_instance_id': catch_id,
                'source_card': catch_card,
                'source_zone': 'battle', 'catch': True,
                'negated_by_card_instance_id': hand_grab_id,
            })
        return True

    def _invalidate_grab(self, defender, hand_grab_id):
        moved = self.break_card(
            hand_grab_id, reason='grab_negation', direct_controller=defender,
        )
        if moved is None:
            return False
        attacker = opponent(defender)
        attacker_entry = fast_deepcopy(
            (self.engine_state.get('battle') or {}).get(attacker) or {}
        )
        defender_entry = fast_deepcopy(
            (self.engine_state.get('battle') or {}).get(defender) or {}
        )
        for side in PLAYER_SIDES:
            entry = (self.engine_state.get('battle') or {}).get(side) or {}
            instance_id = entry.get('instance_id')
            if self._find_card(instance_id, owner=side, zone='battle'):
                self.move_card(instance_id, 'hand', reason='grab_negated', cause=hand_grab_id)
        self.state['phase'] = 'ready'
        self.engine_state['step'] = 'ready_actions'
        self.engine_state['ready_cards'] = {}
        self.engine_state['battle'] = {}
        self.engine_state.pop('catch_damage_bonus', None)
        self.engine_state.pop('counter_spend_exemptions', None)
        self.engine_state['pipeline'] = None
        self._clear_clock()
        self.emit('grab_negated', defender, {'card_instance_id': hand_grab_id})
        if attacker_entry.get('card'):
            self._fire('grab_negated', {
                'controller': attacker,
                'source_card_instance_id': attacker_entry.get('instance_id'),
                'source_card': attacker_entry.get('card'),
                # Both Battle cards have already returned to Hand, but the
                # printed event belongs to the Technique that was active in
                # Battle.  Preserve that triggering zone for active_zones.
                'source_zone': 'battle',
                'opponent_card': defender_entry.get('card'),
                'negated_by_card_instance_id': hand_grab_id,
            })
        return True

    def _request_rewind(self, role):
        self.engine_state['rewind_request'] = {
            'requested_by': role, 'requested_at': self.now.isoformat(),
            'target_command': self.engine_state.get('command_count'),
        }
        self._start_clock('rewind', owner=opponent(role), seconds=30)
        self.emit('rewind_requested', role, {'target_command': self.engine_state.get('command_count')})

    def _answer_rewind(self, role, accept):
        request = self.engine_state.get('rewind_request') or {}
        if not request or request.get('requested_by') == role:
            raise IllegalAction('응답할 되감기 요청이 없습니다.')
        request['accepted'] = bool(accept)
        request['answered_by'] = role
        self._clear_clock()
        self.emit('rewind_answered', role, {'accept': bool(accept), 'target_command': request.get('target_command')})
        # Persistence restores the pre-command snapshot after seeing accepted.
        if not accept:
            self.engine_state['rewind_request'] = None

    # ------------------------------------------------------------------
    # Effect-resolver domain commands

    def _fire(self, event_type, context=None):
        # 예약 효과가 먼저 돌면 문맥의 카드가 바뀔 수 있어 지금 모습을 남긴다. 없으면 collect가 곧바로 복사한다.
        context = fast_deepcopy(context or {}) if self.engine_state.get('scheduled') else dict(context or {})
        parent_depth = context.get('depth')
        context['depth'] = 0 if parent_depth is None else _number(parent_depth) + 1
        self._refresh_continuous_state_grants()
        ordered_scheduled = []
        self._run_scheduled(event_type, context, ordered=ordered_scheduled)
        self.resolver.collect(
            event_type, context, depth=context['depth'], extra=ordered_scheduled,
        )
        self.resolver.drain()

    def _run_scheduled(self, event_type, context, ordered=None):
        # Iterate a snapshot, but mutate the live queue one item at a time.
        # A scheduled command may recursively fire another event and append a
        # new schedule (for example state loss creating a next-turn lock).
        # Replacing the whole queue at the end would silently discard it.
        pending = list(self.engine_state.get('scheduled') or [])
        for item in pending:
            live = self.engine_state.setdefault('scheduled', [])
            if not any(candidate is item for candidate in live):
                # A nested event already consumed this original item.
                continue
            when = item.get('when') or {}
            matches = when.get('event') == event_type
            if when.get('phase') and when.get('phase') != self.state.get('phase'):
                matches = False
            if (
                when.get('where_event_card')
                and not card_matches(
                    context.get('source_card') or context.get('event_card'),
                    when.get('where_event_card'), self.state, context,
                )
            ):
                matches = False
            expected_controller = when.get('controller')
            scheduled_controller = (item.get('context') or {}).get('controller')
            if expected_controller == 'self':
                expected_controller = scheduled_controller
            elif expected_controller == 'opponent':
                expected_controller = opponent(scheduled_controller)
            if (
                expected_controller in PLAYER_SIDES
                and context.get('controller') in PLAYER_SIDES
                and context.get('controller') != expected_controller
            ):
                matches = False
            if not matches:
                continue
            scheduled_context = {
                **fast_deepcopy(item.get('context') or {}),
                **fast_deepcopy(context),
            }
            if item.get('preserve_source'):
                origin = fast_deepcopy(item.get('context') or {})
                event_card = fast_deepcopy(
                    context.get('event_card') or context.get('source_card')
                )
                event_card_instance_id = (
                    context.get('event_card_instance_id')
                    or context.get('source_card_instance_id')
                )
                scheduled_context.update({
                    'event_card': event_card,
                    'event_card_instance_id': event_card_instance_id,
                    'source_card': fast_deepcopy(origin.get('source_card')),
                    'source_card_instance_id': origin.get(
                        'source_card_instance_id'
                    ),
                })
            effective_controller = scheduled_controller
            if (
                item.get('effect_controller') == 'event'
                and context.get('controller') in PLAYER_SIDES
            ):
                effective_controller = context.get('controller')
            if effective_controller in PLAYER_SIDES:
                scheduled_context.update({
                    'controller': effective_controller,
                    'opponent': opponent(effective_controller),
                    'controller_hp': _number(
                        self.state['players'][effective_controller].get('hp')
                    ),
                    'controller_fp': _number(
                        self.state['players'][effective_controller].get('fp')
                    ),
                    'opponent_hp': _number(
                        self.state['players'][opponent(effective_controller)].get('hp')
                    ),
                    'opponent_fp': _number(
                        self.state['players'][opponent(effective_controller)].get('fp')
                    ),
                })
            if matches and when.get('condition') is not None:
                matches = condition_matches(
                    when.get('condition'), self.state, scheduled_context,
                )
            if matches and not item.get('repeat'):
                self.engine_state['scheduled'] = [
                    candidate for candidate in self.engine_state.get('scheduled') or []
                    if candidate is not item
                ]
            if (
                matches
                and scheduled_controller in set(context.get('excluded_controllers') or [])
                and not self._scheduled_duration_end(item.get('effect'))
            ):
                # 페이즈를 스킵한 플레이어의 "그 페이즈 종료 시" 효과는 처리하지 않는다.
                # 단, "겟 페이즈 종료 시까지" 같은 지속 기간의 끝(상태 해제)은 스킵과
                # 관계없이 온다(위압이 겟 페이즈 스킵 뒤에도 해제되지 않던 문제).
                self.emit('scheduled_effect_skipped', scheduled_controller, {
                    'event': event_type, 'phase': self.state.get('phase'),
                })
                continue
            if matches and item.get('order_with_triggers') and ordered is not None:
                # 같은 타이밍에 유발된 다른 효과와 함께 해결 순서를 고른다(종합 규칙 6.4.1).
                # 예: 귀화 ②의 리커버리 FP와 밤까치 ③의 귀섬 배치.
                ordered.append(self._scheduled_resolution_item(item, scheduled_context))
                continue
            if matches:
                self.resolver.execute_effect(item.get('effect') or {}, scheduled_context)

    @staticmethod
    def _scheduled_duration_end(effect):
        """예약 효과가 지속 기간의 끝(상태 해제)만 처리하는가."""
        if not isinstance(effect, dict):
            return False
        if effect.get('op') == 'sequence':
            effects = effect.get('effects') or []
            return bool(effects) and all(
                AutomaticGameEngine._scheduled_duration_end(item) for item in effects
            )
        return effect.get('op') == 'lose_state'

    @staticmethod
    def _scheduled_resolution_item(item, context):
        origin = item.get('context') or {}
        source = origin.get('source_card') or {}
        ability_id = str(origin.get('ability_id') or 'scheduled')
        return {
            'controller': context.get('controller'),
            'zone': origin.get('source_zone'),
            'card_instance_id': origin.get('source_card_instance_id'),
            'card_code': source.get('code'),
            'ability': {
                'id': f'{ability_id}-scheduled',
                'label': item.get('label') or ability_id,
                'kind': 'effect', 'mode': 'mandatory', 'timing': 'function',
                'visibility': origin.get('ability_visibility') or 'public',
                'effects': [fast_deepcopy(item.get('effect') or {})],
            },
            'context': context,
            'scheduled': True,
        }

    def change_hp(self, side, amount, *, source='', context=None):
        if side not in PLAYER_SIDES:
            raise EngineError('HP 대상 플레이어가 올바르지 않습니다.')
        before = _number(self.state['players'][side].get('hp'))
        delta = _number(amount)
        after = max(0, before + delta)
        if delta > 0 and self.state['players'][side].get('initial_hp') is not None:
            # Recovery never raises HP above the player's printed/starting
            # maximum.  If an imported legacy state is already above that
            # value, healing must not reduce it as a side effect.
            maximum = max(
                before,
                _number(self.state['players'][side].get('initial_hp')),
            )
            after = min(after, maximum)
        self.state['players'][side]['hp'] = after
        self.emit('hp_changed', side, {
            'before': before, 'after': after, 'amount': after - before, 'source': source,
            **_source_card_payload(context),
        })
        if context is not None:
            self._fire('hp_changed', {**fast_deepcopy(context), 'player': side, 'amount': after - before})
        if self.is_waiting:
            self.engine_state.setdefault('domain_queue', []).append({'kind': 'victory_check'})
        else:
            self._check_victory()
        return after

    def deal_damage(self, side, amount, *, source='', context=None):
        amount = max(0, _number(amount))
        if not amount:
            return 0
        item = {
            'kind': 'damage', 'stage': 'before', 'side': side, 'amount': amount,
            'source': source, 'context': fast_deepcopy(context or {}),
        }
        if self.is_waiting:
            self.engine_state.setdefault('domain_queue', []).append(item)
            return None
        return self._advance_damage(item)

    def _advance_damage(self, item):
        side = item['side']
        context = {
            **fast_deepcopy(item.get('context') or {}), 'player': side,
            'amount': item['amount'], 'source': item.get('source'),
        }
        if item['stage'] == 'before':
            item['stage'] = 'apply'
            self._fire('damage_before', context)
            if self.is_waiting:
                self.engine_state.setdefault('domain_queue', []).insert(0, item)
                return None
        if item['stage'] == 'apply':
            replaced = max(0, self._replacement_value('damage', side, item['amount']))
            absorbed = self._consume_shields(side, replaced, source=item.get('source'))
            actual = max(0, replaced - absorbed)
            if actual:
                received_this_turn = self.engine_state.setdefault(
                    'turn_damage_received', {player: 0 for player in PLAYER_SIDES},
                )
                received_this_turn[side] = _number(received_this_turn.get(side)) + actual
            if context.get('battle_batch'):
                received = (self.engine_state.get('battle') or {}).setdefault(
                    'actual_damage_received', {player: 0 for player in PLAYER_SIDES},
                )
                received[side] = _number(received.get(side)) + actual
            item['absorbed'] = absorbed
            item['actual'] = actual
            # 보호막이 모두 흡수하면 체력에 데미지를 받지 않았으므로 "데미지를
            # 받았을 때/주었을 때" 유발을 일으키지 않는다(경감으로 0이 된 경우는 그대로).
            item['shield_only'] = bool(absorbed and not actual)
        if item['stage'] == 'apply':
            before = _number(self.state['players'][side].get('hp'))
            after = max(0, before - actual)
            self.state['players'][side]['hp'] = after
            self.emit('hp_changed', side, {
                'before': before, 'after': after, 'amount': -actual, 'source': item.get('source'),
                **_source_card_payload(item.get('context')),
            })
            item['stage'] = 'after_hp'
            if not item.get('shield_only'):
                self._fire('hp_changed', {**context, 'amount': -actual, 'before': before, 'after': after})
            if self.is_waiting:
                self.engine_state.setdefault('domain_queue', []).insert(0, item)
                return None
        if item['stage'] == 'after_hp':
            self.emit('damage_dealt', context.get('controller') or opponent(side), {
                'target': side, 'amount': item['actual'], 'source': item.get('source'),
            })
            item['stage'] = 'done'
            if not item.get('shield_only'):
                self._fire('damage_after', {**context, 'amount': item['actual']})
            if self.is_waiting:
                self.engine_state.setdefault('domain_queue', []).insert(0, item)
                return None
        if context.get('battle_batch') and not item.get('batch_counted'):
            item['batch_counted'] = True
            remaining = max(0, _number(self.engine_state.get('battle_damage_remaining')) - 1)
            self.engine_state['battle_damage_remaining'] = remaining
            if remaining == 0:
                self._check_victory()
        else:
            self._check_victory()
        return item.get('actual', 0)

    def change_fp(self, side, amount, *, source='', context=None):
        return self.set_fp(side, _number(self.state['players'][side].get('fp')) + _number(amount), source=source, context=context)

    def set_fp(self, side, value, *, source='', context=None):
        if side not in PLAYER_SIDES:
            raise EngineError('FP 대상 플레이어가 올바르지 않습니다.')
        before = _number(self.state['players'][side].get('fp'))
        after = _number(value)
        self.state['players'][side]['fp'] = after
        if before != after:
            self.emit('fp_changed', side, {
                'before': before, 'after': after, 'amount': after - before, 'source': source,
                **_source_card_payload(context),
            })
            if context is not None:
                self._fire('fp_changed', {**fast_deepcopy(context), 'player': side, 'amount': after - before})
        return after

    def _find_location(self, instance_id):
        for side in PLAYER_SIDES:
            for zone, cards in self.state['players'][side]['zones'].items():
                for index, card in enumerate(cards):
                    if card.get('instance_id') == instance_id:
                        return side, zone, index, card
        return None, None, None, None

    def _find_card(self, instance_id, *, owner=None, zone=None):
        side, found_zone, _index, card = self._find_location(instance_id)
        if owner and side != owner:
            return None
        if zone and found_zone != zone:
            return None
        return card

    def _public_source_card(self, instance_id):
        """카드를 옮긴 효과의 카드(화면의 원인 표시용). 공개된 카드가 아니면 None."""
        card = self._find_card(instance_id) if instance_id else None
        if not card:
            return None
        if not card.get('face_up') and not any(
            event['type'] == 'effect_resolved' and event['visibility'] == 'public'
            and event['payload'].get('card_instance_id') == instance_id
            for event in reversed(self.events)
        ):
            return None
        return {
            'card_id': card.get('card_id'), 'code': card.get('code'),
            'name': card.get('name') or card.get('code') or '카드',
        }

    def _hand_move_blocked(self, card):
        """Return whether this card currently cannot enter its owner's Hand."""
        if not isinstance(card, dict):
            return False
        blocked_until = card.get('move_to_hand_blocked_until')
        blocked_through = card.get('move_to_hand_blocked_through_turn')
        return (
            blocked_until == 'turn'
            or (
                blocked_until == 'battle'
                and self.state.get('phase') == 'battle'
            )
            or (
                blocked_through is not None
                and _number(self.state.get('turn'), 1)
                <= _number(blocked_through)
            )
        )

    def move_card(
        self, instance_id, to_zone, *, to_player=None, reason='',
        effect_controller=None, effect_source=None,
        preserve_attachment=False, block_hand_until=None, set_flags=None,
        allow_special_destination=False, face_up=None,
        defer_triggers=False, trigger_queue=None, _skip_effect_checks=False,
        cause=None,
    ):
        # cause: 화면에 원인으로 보여 줄 카드의 instance_id(판정에는 쓰지 않는다). 기본은 effect_source.
        from_player, from_zone, index, card = self._find_location(instance_id)
        if not card:
            raise EngineError(f'카드를 찾을 수 없습니다: {instance_id}')
        owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else from_player
        if is_passive_card(card) and (to_zone != 'passive' or to_player not in {None, owner}):
            self.emit('card_move_prevented', owner, {
                'card_instance_id': instance_id, 'from_zone': from_zone,
                'to_zone': to_zone, 'reason': 'passive_zone_locked',
            })
            return None
        if to_zone == 'hand' and self._hand_move_blocked(card):
            self.emit('card_move_prevented', owner, {
                'card_instance_id': instance_id, 'from_zone': from_zone,
                'to_zone': to_zone, 'reason': 'battle_hand_restriction',
            })
            return None
        if (
            not _skip_effect_checks
            and self._card_ignores_effect(
                card, effect_controller, effect_source, zone=from_zone,
                operation='move_card', to_zone=to_zone,
            )
        ):
            self.emit('card_effect_ignored', owner, {
                'card_instance_id': instance_id, 'operation': 'move_card',
                'effect_controller': effect_controller, 'effect_source': effect_source,
            })
            return None
        target = to_player if to_player in PLAYER_SIDES else owner
        if not _skip_effect_checks and not self._zone_limit_allows(card, target, to_zone):
            self.emit('card_move_prevented', owner, {
                'card_instance_id': instance_id, 'from_zone': from_zone,
                'to_zone': to_zone, 'reason': 'zone_limit',
            })
            return None
        attached_card_ids = [
            candidate.get('instance_id')
            for side in PLAYER_SIDES
            for cards in self.state['players'][side]['zones'].values()
            for candidate in cards
            if candidate.get('attached_to') == instance_id
            and (
                candidate.get('character_key') == 'cmyk'
                or candidate.get('return_to_hand_on_attachment_expiry')
            )
        ]
        self.state['players'][from_player]['zones'][from_zone].pop(index)
        # 생성 대기 토큰을 꺼내면 그 순간 토큰이 생성된다(Q-AUTO-012).
        created_from_supply = bool(card.pop('token_supply', False))
        invalid_special_move = (
            _is_special(card)
            and not allow_special_destination
            and to_zone not in {'side', 'lumen', 'ultimate', 'break'}
        )
        if invalid_special_move:
            to_zone = 'break'
            target = owner
        card['owner'] = owner
        separate_set_use = reason in {'ready', 'combo', 'catch', 'borrowed_combo'}
        # 브레이크된 카드는 더 이상 세트된 카드가 아니다. 세트를 유지하면 호스트를 따라 리스트로
        # 옮겨지거나 "배틀 종료 시 패로" 회수된다(잼 데이로 세트된 뉴 싱글이 사용 시 브레이크된 경우).
        preserve_cmyk_public_set = (
            card.get('character_key') == 'cmyk'
            and to_zone not in {'hand', 'side', 'break'}
            and not separate_set_use
        )
        clear_attachment = (
            not preserve_attachment
            and bool(card.get('attached_to'))
            and not preserve_cmyk_public_set
        )
        if clear_attachment:
            card.pop('attached_to', None)
            card.pop('attachment_expires', None)
            card.pop('return_to_hand_on_attachment_expiry', None)
            card.pop('set_order', None)
        if block_hand_until:
            if block_hand_until == 'next_turn':
                card.pop('move_to_hand_blocked_until', None)
                card['move_to_hand_blocked_through_turn'] = (
                    _number(self.state.get('turn'), 1) + 1
                )
            else:
                card['move_to_hand_blocked_until'] = block_hand_until
        for flag_name, flag_value in (set_flags or {}).items():
            if flag_value is None:
                card.pop(str(flag_name), None)
            else:
                card[str(flag_name)] = fast_deepcopy(flag_value)
        if (
            from_zone == 'battle' and to_zone != 'battle'
            and card.pop('battle_effects_negated', None)
        ):
            # "배틀 존의 상대 기술 효과를 무효로 한다"는 그 배틀 존에 있는 동안만이다. 정리되어
            # 패로 돌아간 기술을 같은 턴에 다시 캐치하면 효과가 적용된다(설국 뒤 블레이드 오브 상투스 캐치).
            card.pop('numbered_effects_negated', None)
        if (
            from_zone == 'lumen' and to_zone != 'lumen'
            and card.get('non_technique_while_face_down')
        ):
            card.pop('non_technique_while_face_down', None)
            card.pop('effects_negated', None)
            card.pop('secret_time_host', None)
        # 예지 등으로 손패에서 공개된 카드를 레디하면 배틀 존에서도 무슨 카드인지 알려진 상태로 둔다.
        # 게임 규칙상의 앞면(face_up)은 그대로 뒷면이고, 화면 표시에만 쓰는 표식이다.
        known_publicly = (
            from_zone == 'hand' and to_zone == 'battle' and bool(card.get('face_up'))
        )
        if face_up is None:
            public_get_hand = (
                to_zone == 'hand' and self.state.get('phase') == 'get'
            )
            card['face_up'] = (
                to_zone in {
                    'character', 'passive', 'list', 'break', 'lumen',
                    'ultimate',
                }
                or public_get_hand
            )
            if public_get_hand:
                card['hide_after_get'] = True
        else:
            card['face_up'] = bool(face_up)
            card.pop('hide_after_get', None)
        if to_zone != 'hand':
            card.pop('hide_after_get', None)
        card.pop('hide_after_battle', None)
        if known_publicly and not card.get('face_up'):
            card['publicly_known'] = True
        else:
            card.pop('publicly_known', None)

        self._apply_card_form(card, to_zone)
        self.state['players'][target]['zones'][to_zone].append(card)
        if created_from_supply:
            self.emit('token_created', target, {
                'card_instance_id': instance_id, 'zone': to_zone,
                'token_key': card.get('token_key'), 'reason': reason,
            })
        if from_zone != to_zone or from_player != target:
            for attached_id in attached_card_ids:
                attached_location = self._find_location(attached_id)
                if not attached_location[3] or attached_location[1] == 'list':
                    continue
                self.move_card(
                    attached_id, 'list', reason='set_host_moved',
                    preserve_attachment=True,
                    defer_triggers=defer_triggers,
                    trigger_queue=trigger_queue,
                )
        # 패로 들어가는 카드는 어느 존에서 오든 공개한 뒤 패에 넣는다(특수 기술이 아님을 확인할 의무).
        # 패에서는 다시 비공개다.
        revealed_on_move = to_zone == 'hand' and (
            from_zone != 'hand' or from_player != target
        )
        source_card = self._public_source_card(cause or effect_source) if revealed_on_move else None
        self.emit('card_moved', owner, {
            'card_instance_id': instance_id, 'from_player': from_player, 'from_zone': from_zone,
            'to_player': target, 'to_zone': to_zone, 'reason': reason,
            'card_id': card.get('card_id'), 'card_code': card.get('code'),
            'card_label': card.get('name') or card.get('code') or '카드',
            **({'revealed': True} if revealed_on_move else {}),
            **({'source_card': source_card} if source_card else {}),
            **({'token_created': True} if created_from_supply else {}),
            # 개수로만 보여 주는 토큰(거미·단검): 화면은 카드 대신 개수를 바꾼다.
            **({'counter_token': PLAYER_STATE_TOKEN_KEYS[card.get('token_key')]}
               if card.get('token_key') in PLAYER_STATE_TOKEN_KEYS else {}),
        }, visibility='public' if card.get('face_up') or revealed_on_move else 'private')
        vanished = self._token_vanishes_in(card, to_zone)
        if vanished:
            # Q-AUTO-029: 패에서 기술로 취급되지 않는 토큰(거미·단검 등)은 리스트·루멘 존
            # 밖으로 옮겨지면 즉시 소멸한다(사이드 덱으로 돌아오면 생성 대기분이 된다).
            zone_cards = self.state['players'][target]['zones'][to_zone]
            zone_cards[:] = [item for item in zone_cards if item is not card]
            self.emit('token_vanished', target, {
                'card_instance_id': instance_id, 'zone': to_zone,
                'token_key': card.get('token_key'), 'reason': reason,
                'card_label': card.get('name') or card.get('code') or '토큰',
            })
        self._enforce_list_limit(target)
        self._reconcile_trait_states()
        moved_context = {
            'controller': owner, 'source_card_instance_id': instance_id,
            'source_card': fast_deepcopy(card), 'from_zone': from_zone, 'to_zone': to_zone,
        }
        if defer_triggers:
            if trigger_queue is not None:
                trigger_queue.append(('card_moved', moved_context))
        else:
            self._fire('card_moved', moved_context)
        if to_zone == 'hand' and not vanished:
            self._queue_hand_limit_adjustment(target)
        if invalid_special_move:
            self.emit('card_broken', owner, {
                'card_instance_id': instance_id, 'reason': 'invalid_special_destination',
            })
            broken_context = {
                'controller': owner, 'source_card_instance_id': instance_id,
                'source_card': fast_deepcopy(card), 'reason': 'invalid_special_destination',
            }
            if defer_triggers:
                if trigger_queue is not None:
                    trigger_queue.append(('card_broken', broken_context))
            else:
                self._fire('card_broken', broken_context)
        return card

    def exchange_cards(
        self, first_id, second_id, *, reason='', effect_controller=None,
        effect_source=None,
    ):
        """Atomically exchange two cards without an intermediate zone state."""
        first_side, first_zone, first_index, first = self._find_location(first_id)
        second_side, second_zone, second_index, second = self._find_location(second_id)
        if (
            not first or not second or first_id == second_id
            or first_side not in PLAYER_SIDES or second_side not in PLAYER_SIDES
            or first_side != second_side or first_zone == second_zone
        ):
            raise EngineError('교체할 두 카드의 영역이 올바르지 않습니다.')
        if first.get('attached_to') or second.get('attached_to'):
            raise EngineError('다른 카드에 세트된 카드는 교체할 수 없습니다.')
        if is_passive_card(first) or is_passive_card(second):
            self.emit('card_exchange_prevented', effect_controller or first_side, {
                'first_card_instance_id': first_id,
                'second_card_instance_id': second_id,
                'reason': 'passive_zone_locked',
            })
            return False
        attached_hosts = {
            card.get('attached_to')
            for side in PLAYER_SIDES
            for cards in self.state['players'][side]['zones'].values()
            for card in cards if card.get('attached_to')
        }
        if first_id in attached_hosts or second_id in attached_hosts:
            raise EngineError('세트 카드가 있는 기술은 교체할 수 없습니다.')
        for card, zone in ((first, first_zone), (second, second_zone)):
            if self._card_ignores_effect(
                card, effect_controller, effect_source, zone=zone,
                operation='exchange_cards',
            ):
                self.emit('card_effect_ignored', card.get('owner'), {
                    'card_instance_id': card.get('instance_id'),
                    'operation': 'exchange_cards',
                    'effect_controller': effect_controller,
                    'effect_source': effect_source,
                })
                return False

        def destination_allows(card, destination, replaced_id):
            if _is_special(card) and destination not in {
                'side', 'lumen', 'ultimate', 'break',
            }:
                return False
            return self._zone_limit_allows(
                card, first_side, destination,
                exclude_instance_ids={replaced_id},
            )

        if not destination_allows(first, second_zone, second_id) or not destination_allows(
            second, first_zone, first_id,
        ):
            self.emit('card_exchange_prevented', effect_controller, {
                'first_card_instance_id': first_id,
                'second_card_instance_id': second_id,
                'reason': 'zone_limit',
            })
            return False

        first_face_up = bool(first.get('face_up'))
        second_face_up = bool(second.get('face_up'))
        first['face_up'] = second_face_up
        second['face_up'] = first_face_up
        self._apply_card_form(first, second_zone)
        self._apply_card_form(second, first_zone)
        first_cards = self.state['players'][first_side]['zones'][first_zone]
        second_cards = self.state['players'][second_side]['zones'][second_zone]
        first_cards[first_index], second_cards[second_index] = second, first
        self.emit('cards_exchanged', effect_controller or first_side, {
            'first_card_instance_id': first_id,
            'first_from_zone': first_zone, 'first_to_zone': second_zone,
            'second_card_instance_id': second_id,
            'second_from_zone': second_zone, 'second_to_zone': first_zone,
            'source': effect_source, 'reason': reason,
        })
        moved_contexts = (
            (first, first_zone, second_zone),
            (second, second_zone, first_zone),
        )
        for card, from_zone, to_zone in moved_contexts:
            # 패로 들어가는 카드는 move_card와 같이 공개한 뒤 넣는다.
            revealed = to_zone == 'hand' and from_zone != 'hand'
            source_card = self._public_source_card(effect_source) if revealed else None
            self.emit('card_moved', first_side, {
                'card_instance_id': card.get('instance_id'),
                'from_player': first_side, 'from_zone': from_zone,
                'to_player': first_side, 'to_zone': to_zone,
                'reason': reason or 'exchange',
                **({
                    'card_id': card.get('card_id'), 'card_code': card.get('code'),
                    'card_label': card.get('name') or card.get('code') or '카드', 'revealed': True,
                } if revealed else {}),
                **({'source_card': source_card} if source_card else {}),
            }, visibility='public' if card.get('face_up') or revealed else 'private')
        if 'list' in {first_zone, second_zone}:
            self._enforce_list_limit(first_side)
        # Reconcile only after both cards occupy their final zones. This keeps
        # Calling Card-derived Advance Notice active throughout Kissing You's
        # single exchange effect (Q&A 119).
        self._reconcile_trait_states()
        for card, from_zone, to_zone in moved_contexts:
            self._fire('card_moved', {
                'controller': first_side,
                'source_card_instance_id': card.get('instance_id'),
                'source_card': fast_deepcopy(card),
                'from_zone': from_zone, 'to_zone': to_zone,
            })
        return True

    def _active_player_zone_limits(self, target):
        """Return live player-scoped limits granted by continuous cards.

        A root ``zone_limits`` block normally constrains the card carrying the
        definition.  A continuous ``static_rule`` that references that block
        instead grants the limit to its controller, so other effects cannot
        bypass an Ultimate such as Lucky Days by moving the limited token.
        Resolve this from live zones on demand so moving the source out of its
        active zone removes the limit within the same command sequence.
        """
        # selector_options 한 번 안에서는 상태가 바뀌지 않는다. 후보 카드마다 필드의
        # 지속 효과를 다시 모으면 리스트 후보가 많은 덱(리타)의 콤보 판정이 수십 초 걸렸다.
        cache = getattr(self, '_zone_limit_cache', None)
        if cache is not None and target in cache:
            return fast_deepcopy(cache[target])
        limits = []
        # 이런 효과가 있는 카드는 몇 종뿐이다. 필드에 없으면 지속 효과를 모아 볼 것도 없다.
        # 캐치 중인 카드는 효과가 통째로 바뀔 수 있어 코드만 보고 건너뛰지 않는다.
        index = self._rule_index()
        if index is not None and (self.engine_state.get('pipeline') or {}).get('kind') != 'catch_resolution' and not any(
            str(card.get('code') or '') in index['zone_limit_grants']
            for side in PLAYER_SIDES
            for cards in self.state['players'][side]['zones'].values()
            for card in cards
        ):
            if cache is not None:
                cache[target] = []
            return limits
        # 여기서는 효과 정의와 출처 id만 보고 문맥은 읽지 않으므로 카드 사본을 만들지 않는다.
        for item in self.resolver.continuous_effects({
            'phase': self.state.get('phase'),
        }, snapshot_cards=False):
            for effect in (item.get('ability') or {}).get('effects') or []:
                if (
                    effect.get('op') != 'static_rule'
                    or 'zone_limits' not in (effect.get('rules') or [])
                ):
                    continue
                player = effect.get('player')
                if isinstance(player, dict):
                    player = (
                        opponent(item.get('controller'))
                        if 'opponent' in player else item.get('controller')
                    )
                player = player or item.get('controller')
                if player != target:
                    continue
                source_card = self._find_card(item.get('card_instance_id'))
                definition = self._definition_for_card(source_card or {
                    'code': item.get('card_code'),
                })
                for limit in definition.get('zone_limits') or []:
                    if isinstance(limit, dict):
                        limits.append(fast_deepcopy(limit))
        if cache is not None:
            cache[target] = fast_deepcopy(limits)
        return limits

    def _zone_limit_allows(
        self, card, target, to_zone, *, exclude_instance_ids=None,
    ):
        definition = self._definition_for_card(card)
        # Player-scoped limits with the same zone and selector describe the
        # currently permitted capacity.  Keep the widest active capacity so
        # an explicit extender (Lucky Days: Calling Cards 1 -> 3) can override
        # the trait's ordinary limit without disabling unrelated limits.
        active_limits = {}
        for limit in self._active_player_zone_limits(target):
            if not isinstance(limit, dict):
                continue
            scope = (
                str(limit.get('zone') or ''),
                json.dumps(
                    limit.get('where') or {}, ensure_ascii=False,
                    sort_keys=True, separators=(',', ':'),
                ),
            )
            current = active_limits.get(scope)
            if (
                current is None
                or _number(limit.get('max')) > _number(current.get('max'))
            ):
                active_limits[scope] = fast_deepcopy(limit)
        limits = [
            *fast_deepcopy(definition.get('zone_limits') or []),
            *active_limits.values(),
        ]
        excluded = {
            str(instance_id) for instance_id in (exclude_instance_ids or set())
            if instance_id
        }
        for limit in limits:
            if not isinstance(limit, dict) or limit.get('zone') != to_zone:
                continue
            if limit.get('where') and not card_matches(
                card, limit.get('where'), self.state, {},
            ):
                continue
            maximum = max(0, _number(limit.get('max')))
            matching = sum(
                1 for existing in self._zone(target, to_zone)
                if str(existing.get('instance_id')) not in excluded
                and existing.get('instance_id') != card.get('instance_id')
                and card_matches(existing, limit.get('where'))
            )
            if matching >= maximum:
                return False
        return True

    def _break_replenishes(self, card, from_zone=None):
        printed = self._printed_card_snapshot(card)
        is_token = (
            (card or {}).get('kind') == 'token'
            or '토큰' in str((printed or {}).get('type') or '')
        )
        return bool(
            from_zone != 'side'
            and not is_token
            and (_is_attack(card) or _is_defense(card))
            and not _is_special(card)
        )

    def break_card(
        self, instance_id, *, reason='', effect_controller=None,
        effect_source=None, direct_controller=None, _prevalidated=False,
        _defer_followups=False, _trigger_queue=None,
    ):
        location_side, current_zone, _index, card = self._find_location(instance_id)
        if not card:
            return None
        owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else location_side
        if (
            not _prevalidated
            and self._card_ignores_effect(
                card, effect_controller, effect_source, zone=current_zone,
            )
        ):
            self.emit('card_effect_ignored', owner, {
                'card_instance_id': instance_id, 'operation': 'break_card',
                'effect_controller': effect_controller, 'effect_source': effect_source,
            })
            return None
        if not _prevalidated:
            self._refresh_continuous_rules()
        if not _prevalidated and self._rule_blocked(
            'break', owner, card, zone=current_zone,
            effect_controller=effect_controller,
            direct_controller=direct_controller,
        ):
            self.emit('card_break_prevented', owner, {
                'card_instance_id': instance_id, 'zone': current_zone,
                'reason': 'continuous_rule', 'requested_reason': reason,
                'effect_controller': effect_controller,
                'direct_controller': direct_controller,
            })
            return None
        prevented = False if _prevalidated else self._break_rule_prevents(
            card, current_zone, owner, effect_controller=effect_controller,
            direct_controller=direct_controller,
        )
        if prevented:
            self.emit('card_break_prevented', owner, {
                'card_instance_id': instance_id, 'zone': current_zone,
                'reason': 'card_rule', 'requested_reason': reason,
                'effect_controller': effect_controller,
                'direct_controller': direct_controller,
            })
            return None
        was_normal = self._break_replenishes(card, current_zone)
        moved = self.move_card(
            instance_id, 'break', to_player=owner, reason=reason or 'break',
            effect_controller=effect_controller, effect_source=effect_source,
            defer_triggers=_defer_followups, trigger_queue=_trigger_queue,
            _skip_effect_checks=_prevalidated,
        )
        if moved is None:
            return None
        self.emit('card_broken', owner, {'card_instance_id': instance_id, 'reason': reason})
        broken_context = {
            'controller': owner,
            'source_card_instance_id': instance_id,
            'source_card': fast_deepcopy(moved),
        }
        if _defer_followups:
            if _trigger_queue is not None:
                _trigger_queue.append(('card_broken', broken_context))
        else:
            # 9.2.1: 브레이크 직후 보충 처리를 즉시 끼워 넣는다. 섭리의 궤처럼
            # 브레이크 시 유발하는 효과는 보충을 마친 뒤 해결한다.
            if was_normal:
                self._offer_break_replenishment(owner, broken=_broken_card_info(moved))
            self._fire('card_broken', broken_context)
        return moved

    def break_cards(
        self, instance_ids, *, reason='', effect_controller=None,
        effect_source=None, direct_controller=None, require_all=False,
    ):
        """Break several cards after resolving every target's eligibility.

        ``require_all`` is used by effects such as Jump: Q&A 656 rules that
        Jump is not broken when the opposing Technique cannot be broken.
        Card-moved/card-broken triggers and replenishment choices are delayed
        until every eligible card has physically moved.
        """
        card_ids = list(dict.fromkeys(
            str(value) for value in (instance_ids or []) if value
        ))
        if not card_ids:
            return []

        self._refresh_continuous_rules()
        planned = []
        blocked = []
        for instance_id in card_ids:
            location_side, current_zone, _index, card = self._find_location(instance_id)
            if not card:
                blocked.append((instance_id, None, current_zone, 'missing'))
                continue
            owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else location_side
            if self._card_ignores_effect(
                card, effect_controller, effect_source, zone=current_zone,
            ):
                blocked.append((instance_id, owner, current_zone, 'effect_ignored'))
                continue
            if self._rule_blocked(
                'break', owner, card, zone=current_zone,
                effect_controller=effect_controller,
                direct_controller=direct_controller,
            ):
                blocked.append((instance_id, owner, current_zone, 'continuous_rule'))
                continue
            if self._break_rule_prevents(
                card, current_zone, owner,
                effect_controller=effect_controller,
                direct_controller=direct_controller,
            ):
                blocked.append((instance_id, owner, current_zone, 'card_rule'))
                continue
            if not self._zone_limit_allows(card, owner, 'break'):
                blocked.append((instance_id, owner, current_zone, 'zone_limit'))
                continue
            planned.append((instance_id, owner, card, current_zone))

        for instance_id, owner, current_zone, blocked_reason in blocked:
            if blocked_reason == 'effect_ignored':
                self.emit('card_effect_ignored', owner, {
                    'card_instance_id': instance_id,
                    'operation': 'break_cards',
                    'effect_controller': effect_controller,
                    'effect_source': effect_source,
                })
            elif blocked_reason != 'missing':
                self.emit('card_break_prevented', owner, {
                    'card_instance_id': instance_id,
                    'zone': current_zone,
                    'reason': blocked_reason,
                    'requested_reason': reason,
                    'effect_controller': effect_controller,
                    'direct_controller': direct_controller,
                })

        if require_all and blocked:
            self.emit('card_break_batch_cancelled', effect_controller, {
                'card_instance_ids': card_ids,
                'blocked_card_instance_ids': [item[0] for item in blocked],
                'reason': reason,
            })
            return []

        trigger_queue = []
        moved_cards = []
        replenish_owners = []
        for instance_id, owner, card, _current_zone in planned:
            was_normal = self._break_replenishes(card, _current_zone)
            moved = self.break_card(
                instance_id,
                reason=reason,
                effect_controller=effect_controller,
                effect_source=effect_source,
                direct_controller=direct_controller,
                _prevalidated=True,
                _defer_followups=True,
                _trigger_queue=trigger_queue,
            )
            if moved is not None:
                moved_cards.append(moved)
                if was_normal:
                    replenish_owners.append((owner, _broken_card_info(moved)))

        # 9.2.1: 보충을 먼저 끼워 넣고, 브레이크로 유발한 효과는 그 뒤에 해결한다.
        for owner, broken in replenish_owners:
            self._offer_break_replenishment(owner, broken=broken)
        for event_type, context in trigger_queue:
            self._fire(event_type, context)
        return moved_cards

    def _break_rule_prevents(
        self, card, current_zone, owner, *, effect_controller=None,
        direct_controller=None,
    ):
        definition = self._definition_for_card(card)
        break_rules = definition.get('break_rules') or {}
        if current_zone in (break_rules.get('forbidden_zones') or []):
            return True
        context = {
            'controller': owner, 'opponent': opponent(owner),
            'source_card': card,
            'source_card_instance_id': card.get('instance_id'),
            'source_zone': current_zone, 'effect_controller': effect_controller,
            'direct_controller': direct_controller,
        }
        for prevention in break_rules.get('preventions') or []:
            if not isinstance(prevention, dict):
                continue
            if (
                prevention.get('numbered_effect')
                and card.get('numbered_effects_negated')
            ):
                continue
            if not condition_matches(prevention.get('condition'), self.state, context):
                continue
            scope = prevention.get('scope')
            if scope == 'all':
                return True
            # 「자신이 직접 브레이크할 수 없다」: 자기 카드 효과로 고르는 브레이크도 포함한다(Q-AUTO-032).
            # 상대 효과·디펜스 오버(Q&A 569)로는 브레이크된다.
            if scope == 'owner_direct' and owner in (direct_controller, effect_controller):
                return True
            if (
                scope == 'opponent_effect'
                and effect_controller in PLAYER_SIDES
                and effect_controller != owner
            ):
                return True
        return False

    def discard_card(
        self, instance_id, *, effect_controller=None, effect_source=None,
        block_hand_until=None, defer_triggers=False, trigger_queue=None,
        usage_condition=False,
    ):
        location_side, from_zone, _index, card = self._find_location(instance_id)
        if not card:
            raise EngineError(f'버릴 카드를 찾을 수 없습니다: {instance_id}')
        owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else location_side
        moved = self.move_card(
            instance_id, 'list', to_player=owner, reason='discard',
            effect_controller=effect_controller, effect_source=effect_source,
            block_hand_until=block_hand_until,
            defer_triggers=defer_triggers, trigger_queue=trigger_queue,
        )
        if moved is None:
            return None
        effect_source_card = self._find_card(effect_source) if effect_source else None
        event_card = self._effective_card_for_operation(
            moved, 'discard', {
                'controller': effect_controller,
                'source_card_instance_id': effect_source,
                'source_card': effect_source_card,
                'usage_condition': usage_condition,
            },
        )
        self.emit('card_discarded', owner, {
            'card_instance_id': instance_id, 'from_zone': from_zone,
            'to_zone': 'break' if _is_special(card) else 'list',
        }, visibility='public' if moved.get('face_up') else 'private')
        discarded_context = {
            'controller': owner, 'source_card_instance_id': instance_id,
            'source_card': fast_deepcopy(event_card), 'from_zone': from_zone,
            'effect_controller': effect_controller, 'effect_source': effect_source,
            'effect_source_card': fast_deepcopy(effect_source_card),
        }
        if defer_triggers:
            if trigger_queue is not None:
                trigger_queue.append(('card_discarded', discarded_context))
        else:
            self._fire('card_discarded', discarded_context)
        return moved

    def _offer_break_replenishment(self, owner, broken=None):
        queue = self.engine_state.setdefault('break_replenishment_queue', [])
        # 어떤 카드가 브레이크되어 보충하는지도 함께 둔다(보충할 카드를 고르는 근거).
        queue.append({'owner': owner, 'broken': broken} if broken else owner)
        if not self.engine_state.get('pending_decision'):
            self._start_break_replenishment(*_replenish_entry(queue.pop(0)))

    def _start_break_replenishment(self, owner, broken=None):
        if len(self._zone(owner, 'list')) >= 14:
            return
        options = [
            {'id': card.get('instance_id'), 'label': card.get('name') or '사이드 카드'}
            for card in self._zone(owner, 'side')
            if (_is_attack(card) or _is_defense(card)) and not _is_special(card)
            and not card.get('token_supply')
        ]
        if options and not self.engine_state.get('pending_decision'):
            self.create_decision(
                owner=owner, kind='break_replenish', prompt='사이드 덱에서 리스트로 보충할 카드를 선택할 수 있습니다.',
                options=[*options, {'id': 'decline', 'label': '보충하지 않음'}], minimum=1, maximum=1,
                default=['decline'], optional=True,
                continuation={'type': 'break_replenish'},
            )
            # 보충을 부른 브레이크 카드(턴 끝 보충처럼 특정 카드가 없으면 None)
            self.engine_state['pending_decision']['broken_card'] = fast_deepcopy(broken) if broken else None

    def draw_cards(self, side, count, *, from_zone='list', cause=None):
        for _ in range(max(0, _number(count))):
            cards = self._zone(side, from_zone)
            if not cards:
                break
            self.move_card(cards[0].get('instance_id'), 'hand', reason='draw', cause=cause)

    def set_card_visibility(
        self, instance_id, face_up, *, effect_controller=None, effect_source=None,
    ):
        owner, zone, _index, card = self._find_location(instance_id)
        if card:
            if self._card_ignores_effect(card, effect_controller, effect_source, zone=zone):
                self.emit('card_effect_ignored', owner, {
                    'card_instance_id': instance_id, 'operation': 'visibility',
                    'effect_controller': effect_controller, 'effect_source': effect_source,
                })
                return False
            was_face_up = bool(card.get('face_up'))
            card['face_up'] = bool(face_up)
            if not face_up:
                card.pop('publicly_known', None)
            payload = {
                'card_instance_id': instance_id, 'face_up': bool(face_up),
                'was_face_up': was_face_up,
            }
            source_card = self._public_source_card(effect_source) if face_up else None
            if face_up:
                payload['zone'] = zone
            if source_card:
                payload['source_card'] = source_card
            if face_up or was_face_up:
                payload.update({
                    'card_id': card.get('card_id'),
                    'card_code': card.get('code'),
                    'card_label': card.get('name') or card.get('code') or '카드',
                })
            if face_up:
                payload['card'] = {
                    key: fast_deepcopy(card.get(key))
                    for key in (
                        'instance_id', 'card_id', 'code', 'name', 'type', 'frame',
                        'damage', 'pos', 'body', 'special', 'hit', 'guard', 'counter',
                        'g_top', 'g_mid', 'g_bot', 'character_key', 'token_key',
                    )
                    if card.get(key) is not None
                }
            self.emit('card_visibility_changed', card.get('owner'), payload)
            return True
        return False

    def _schedule_state_expiration(
        self, side, key, expires, *, source_card=None,
    ):
        expires = fast_deepcopy(expires or {})
        event = str(expires.get('event') or 'phase_end')
        phase = str(expires.get('phase') or '')
        occurrences = max(1, _number(expires.get('occurrences'), 1))
        if expires.get('keep_longer'):
            # Q-AUTO-008: a re-grant keeps whichever duration lasts longer.
            current = next((
                item for item in self.engine_state.get('state_expirations') or []
                if item.get('player') == side and item.get('state') == key
                and item.get('event') == event and item.get('phase') == phase
            ), None)
            if current:
                occurrences = max(occurrences, _number(current.get('remaining'), 0))
        entries = [
            item for item in self.engine_state.setdefault(
                'state_expirations', [],
            )
            if not (
                item.get('player') == side and item.get('state') == key
            )
        ]
        entry = {
            'player': side, 'state': key, 'event': event,
            'phase': phase, 'remaining': occurrences,
            'source': (source_card or {}).get('instance_id'),
            'source_code': (source_card or {}).get('code'),
        }
        entries.append(entry)
        self.engine_state['state_expirations'] = entries
        self.emit('state_expiration_scheduled', side, fast_deepcopy(entry))

    def _drop_scheduled_state_loss(self, side, key):
        """이미 있는 상태를 기한을 정해 다시 부여하면 그 기한으로 갱신한다.

        차지 특성은 "이번 턴까지"를 리커버리 종료 시 해제 예약으로 처리한다.
        루트아스트라 ②로 차지를 다음 턴 종료까지 부여하면 그 예약은 더 이상
        해제 시점이 아니다(Q&A 509: 차지가 갱신되어 다음 턴 종료까지 유지된다).
        """
        retained = []
        for item in self.engine_state.get('scheduled') or []:
            effect = item.get('effect') or {}
            context = item.get('context') or {}
            player = effect.get('player')
            controller = context.get('controller')
            if isinstance(player, dict):
                target = (
                    opponent(controller) if player.get('opponent') else controller
                )
            else:
                target = player or controller
            if (
                effect.get('op') == 'lose_state'
                and str(effect.get('state') or '') == key
                and target == side
            ):
                continue
            retained.append(item)
        self.engine_state['scheduled'] = retained

    def _clear_state_expiration(self, side, key):
        entries = self.engine_state.setdefault('state_expirations', [])
        self.engine_state['state_expirations'] = [
            item for item in entries
            if not (
                item.get('player') == side and item.get('state') == key
            )
        ]

    def _expire_state_durations(self, event, *, phase=None):
        retained = []
        expired = []
        for item in self.engine_state.setdefault('state_expirations', []):
            if (
                item.get('event') != event
                or (item.get('phase') and item.get('phase') != phase)
            ):
                retained.append(item)
                continue
            remaining = max(0, _number(item.get('remaining'), 1) - 1)
            self.emit('state_expiration_advanced', item.get('player'), {
                'state': item.get('state'), 'event': event,
                'phase': phase, 'remaining': remaining,
            })
            if remaining:
                retained.append({**item, 'remaining': remaining})
            else:
                expired.append(item)
        self.engine_state['state_expirations'] = retained
        for item in expired:
            side = item.get('player')
            key = str(item.get('state') or '')
            entry = (
                (self.state.get('players') or {}).get(side, {})
                .get('passive_state', {}).get(key, {})
            )
            if entry.get('value'):
                self.set_passive(side, key, value=False)
                self.emit('state_expired', side, {
                    'state': key, 'event': event, 'phase': phase,
                })

    def set_passive(
        self, side, key, *, value, label=None, visibility='public',
        source_card=None, expires=None, refire_when_active=False,
    ):
        states = self.state['players'][side].setdefault('passive_state', {})
        before = fast_deepcopy(states.get(key))
        origin = {}
        if value and isinstance(source_card, dict):
            source_is_trait = str(source_card.get('type') or '') == '특성'
            previous_origin = (before or {}).get('trait_origin')
            # A state independently granted by any non-trait Technique remains
            # available while traits are negated (Q&A 220). Multiple trait
            # grants must not overwrite that independent origin.
            trait_origin = (
                source_is_trait
                if previous_origin is None
                else bool(previous_origin) and source_is_trait
            )
            origin = {
                'trait_origin': trait_origin,
                'state_source_code': source_card.get('code'),
            }
        if bool((before or {}).get('value')) == bool(value):
            if before is not None and ('value' not in before or origin):
                states[key] = {
                    **before,
                    'value': bool(value), 'label': label or before.get('label') or key,
                    'visibility': visibility, 'owner': side,
                    **origin,
                }
            if value and expires:
                self._schedule_state_expiration(
                    side, key, expires, source_card=source_card,
                )
                self._drop_scheduled_state_loss(side, key)
            elif not value:
                self._clear_state_expiration(side, key)
            # "부여할 때마다" (CB04-PS-001, Q-AUTO-008): granting a state the
            # player already has still counts as a grant for listeners.
            if value and refire_when_active and not self._rule_blocked(
                'state_gain', side, {'state': key, 'owner': side}, source_card,
            ):
                self.emit('state_gained', side, {
                    'state': key, 'before': before, 'value': True, 'reapplied': True,
                }, visibility=visibility)
                self._fire('state_gained', {
                    'controller': side, 'player': side, 'state': key, 'reapplied': True,
                })
            return True
        if not value and self._rule_blocked(
            'state_loss', side, {'state': key, 'owner': side},
        ):
            self.emit('state_loss_prevented', side, {
                'state': key, 'before': before,
            }, visibility=visibility)
            return False
        if value and self._rule_blocked(
            'state_gain', side, {'state': key, 'owner': side}, source_card,
        ):
            self.emit('state_gain_prevented', side, {
                'state': key, 'before': before,
                'source_card_instance_id': (source_card or {}).get('instance_id'),
                'source_card_code': (source_card or {}).get('code'),
            }, visibility=visibility)
            return False
        states[key] = {
            **(before or {}),
            'value': bool(value), 'label': label or key,
            'visibility': visibility, 'owner': side,
            **origin,
        }
        if value and expires:
            self._schedule_state_expiration(
                side, key, expires, source_card=source_card,
            )
        elif not value:
            self._clear_state_expiration(side, key)
        event_type = 'state_gained' if value else 'state_lost'
        self.emit(
            event_type, side, {'state': key, 'before': before, 'value': bool(value)},
            visibility=visibility,
        )
        self._fire(event_type, {'controller': side, 'player': side, 'state': key})
        return True

    def change_counter(
        self, side, key, value, *, absolute=False, label=None,
        visibility='public', minimum=0, maximum=None,
    ):
        states = self.state['players'][side].setdefault('passive_state', {})
        current = states.get(key) or {}
        current_count = _number(current.get('count'))
        count = _number(value) if absolute else current_count + _number(value)
        if count > current_count:
            requested_gain = count - current_count
            allowed_gain = requested_gain
            matching_limits = [
                item for item in self.engine_state.get('counter_gain_limits') or []
                if item.get('player') == side and item.get('counter') == key
            ]
            for item in matching_limits:
                allowed_gain = min(allowed_gain, max(0, _number(item.get('remaining'))))
            if self._rule_blocked(
                'counter_gain', side, {'counter': key, 'owner': side},
            ):
                allowed_gain = 0
            count = current_count + allowed_gain
            for item in matching_limits:
                item['remaining'] = max(0, _number(item.get('remaining')) - allowed_gain)
            if allowed_gain < requested_gain:
                self.emit('counter_gain_limited', side, {
                    'counter': key, 'requested': requested_gain, 'applied': allowed_gain,
                })
        if minimum is not None:
            count = max(_number(minimum), count)
        if maximum is not None:
            count = min(_number(maximum), count)
        states[key] = {
            **current,
            'count': count, 'label': label or current.get('label') or key,
            'visibility': visibility, 'owner': side,
        }
        applied_amount = count - current_count
        counter_context = {
            'controller': side, 'player': side, 'counter': key,
            'before': current_count, 'count': count, 'amount': applied_amount,
        }
        self.emit(
            'counter_changed', side,
            {
                'counter': key, 'before': current_count, 'count': count,
                'amount': applied_amount,
            },
            visibility=visibility,
        )
        self._fire('counter_changed', counter_context)

    def gain_shield(self, side, amount, *, duration='turn', source=None):
        if side not in PLAYER_SIDES:
            raise EngineError('보호막 대상 플레이어가 올바르지 않습니다.')
        amount = max(0, _number(amount))
        if not amount:
            return None
        shield = {
            'id': self._next_id('shield'),
            'amount': amount,
            'duration': duration or 'turn',
            'source': source,
        }
        self.engine_state.setdefault('shields', {}).setdefault(side, []).append(shield)
        self.emit('shield_gained', side, fast_deepcopy(shield))
        return shield

    def _consume_shields(self, side, amount, *, source=None):
        remaining_damage = max(0, _number(amount))
        absorbed = 0
        shields = self.engine_state.setdefault('shields', {}).setdefault(side, [])
        active = []
        for shield in shields:
            shield = fast_deepcopy(shield)
            available = max(0, _number(shield.get('amount')))
            used = min(available, remaining_damage)
            if used:
                available -= used
                remaining_damage -= used
                absorbed += used
                self.emit('shield_absorbed', side, {
                    'shield_id': shield.get('id'), 'amount': used,
                    'remaining': available, 'source': source,
                })
            if available:
                shield['amount'] = available
                active.append(shield)
        self.engine_state['shields'][side] = active
        return absorbed

    def _modifier_ignored_targets(self, modifier):
        stat = modifier.get('stat')
        if stat not in {'frame', 'damage'}:
            return []
        side = modifier.get('player') or modifier.get('controller')
        if side not in PLAYER_SIDES:
            return []
        where = modifier.get('where') or {}
        if where.get('instance_id'):
            card = self._find_card(where['instance_id'])
            targets = [card] if card else []
        elif where:
            return []
        else:
            targets = list(self.state['players'][side]['zones'].get('battle') or [])
        return [
            card.get('instance_id') for card in targets
            if isinstance(card, dict) and self._card_ignores_effect(
                card, modifier.get('controller'), modifier.get('source'),
                effect_source_code=modifier.get('source_code'),
                operation='modify_stat', stat=stat,
                amount=self._fixed_stat_delta(card, stat, modifier),
            )
        ]

    def add_modifier(self, modifier):
        value = fast_deepcopy(modifier or {})
        value.setdefault('id', self._next_id('modifier'))
        value.setdefault('duration', 'event')
        if self._speed_modifier_conflicts_with_earlier(value):
            return None
        self.engine_state.setdefault('modifiers', []).append(value)
        payload = {'modifier': value}
        ignored = self._modifier_ignored_targets(value)
        if ignored:
            # 스톰슬레이어처럼 효과 면역인 카드는 card_stat에서 이 수정자를 무시한다.
            # 재생 화면이 수정자를 그대로 더해 느려진 것처럼 보이지 않게 알려 준다.
            payload['ignored_card_instance_ids'] = ignored
        self.emit('modifier_added', value.get('controller'), payload)
        if value.get('op') == 'fix_speed':
            player = value.get('player') or value.get('controller')
            where = value.get('where') or {}
            instance_id = where.get('instance_id')
            if not instance_id and player in PLAYER_SIDES:
                instance_id = (
                    (self.engine_state.get('ready_cards') or {}).get(player)
                    or ((self.engine_state.get('battle') or {}).get(player) or {}).get('instance_id')
                )
            fixed_card = self._find_card(instance_id) if instance_id else None
            if player in PLAYER_SIDES and fixed_card:
                self.emit('speed_fixed', player, {
                    'card_instance_id': instance_id, 'speed': value.get('value'),
                    'source': value.get('source'),
                })
                fixed_context = {
                    'controller': player,
                    'source_card_instance_id': instance_id,
                    'source_card': fast_deepcopy(fixed_card),
                    'fixed_speed': value.get('value'),
                    'modifier_source': value.get('source'),
                }
                # A speed-lock reaction happens after the effect which
                # installed the lock has finished, not between two commands
                # of that effect (Wingstar Q&A 680/681).  Direct core calls
                # outside an ability still dispatch immediately.
                if _number(self.engine_state.get('effect_resolution_depth')):
                    self.engine_state.setdefault(
                        'deferred_speed_fixed_events', [],
                    ).append(fixed_context)
                else:
                    self._fire('speed_fixed', fixed_context)
        return value.get('id')

    def _flush_deferred_speed_fixed_events(self):
        if self.engine_state.get('flushing_speed_fixed_events'):
            return
        self.engine_state['flushing_speed_fixed_events'] = True
        try:
            queue = self.engine_state.setdefault(
                'deferred_speed_fixed_events', [],
            )
            while queue:
                self._fire('speed_fixed', queue.pop(0))
        finally:
            self.engine_state.pop('flushing_speed_fixed_events', None)
            if not self.engine_state.get('deferred_speed_fixed_events'):
                self.engine_state.pop('deferred_speed_fixed_events', None)

    def _speed_modifier_conflicts_with_earlier(self, modifier):
        """Keep the first of a genuine same-window Speed change/fix conflict.

        Additive Speed changes can compose with each other. A Speed fix and a
        Speed change cannot: the rulebook conflict rule retains whichever
        mandatory effect was applied first (Q&A 500). Restrict this check to
        one concrete battle card and one trigger window so ordinary modifiers
        from different timings continue to work normally.

        A card-specific fix may explicitly preserve the card's *already
        modified* current Speed. Such a fix is compatible with the earlier
        change rather than replacing it, and must be installed so FP and
        still-later changes are ignored (Platinum Impact, Q&A 657). Other
        simultaneous change/fix pairs remain conflicts (Q&A 500).
        """
        if modifier.get('stat') != 'frame' or not modifier.get('timing_window'):
            return False
        where = modifier.get('where') or {}
        instance_id = where.get('instance_id')
        if not instance_id or modifier.get('override_fixed'):
            return False
        new_fixed = bool(
            modifier.get('op') == 'fix_speed' or modifier.get('fixed')
        )
        for existing in self.engine_state.get('modifiers') or []:
            existing_where = existing.get('where') or {}
            if (
                existing.get('stat') != 'frame'
                or existing.get('timing_window') != modifier.get('timing_window')
                or existing.get('player') != modifier.get('player')
                or existing_where.get('instance_id') != instance_id
                or existing.get('override_fixed')
            ):
                continue
            existing_fixed = bool(
                existing.get('op') == 'fix_speed' or existing.get('fixed')
            )
            if existing_fixed == new_fixed:
                continue
            if (
                new_fixed and not existing_fixed
                and modifier.get('preserve_prior_speed_changes') is True
            ):
                target_player = (
                    modifier.get('player') or modifier.get('controller')
                )
                target_card = self._find_card(instance_id)
                if target_player in PLAYER_SIDES and target_card:
                    current_speed = self.card_stat(
                        target_card, 'frame', target_player,
                        include_fp=False,
                    )
                    fixed_speed = max(1, _number(
                        modifier.get('value', modifier.get('amount')), 1,
                    ))
                    if current_speed == fixed_speed:
                        continue
            self.emit('modifier_conflict_ignored', modifier.get('controller'), {
                'modifier': fast_deepcopy(modifier),
                'kept_modifier_id': existing.get('id'),
                'kept_source': existing.get('source'),
                'reason': 'existing_effect_precedes',
            })
            return True
        return False

    def modify_judgment(
        self, side, field, value, *, source=None, mode='replace',
        effect_controller=None, duration='battle', event_card_instance_id=None,
        announced=None,
    ):
        if side not in PLAYER_SIDES or field not in {
            'hit', 'counter', 'guard', 'pos', 'special',
            'g_top', 'g_mid', 'g_bot',
        }:
            raise EngineError('판정 변경 대상이 올바르지 않습니다.')
        pipeline = self.engine_state.get('pipeline') or {}
        pipeline_target = bool(
            pipeline.get('kind') in {'combo_resolution', 'catch_resolution'}
            and pipeline.get('owner') == side
            # 캐치·콤보로 사용한 기술 자신의 효과, 또는 그 기술의 히트에 반응한 다른
            # 카드의 효과(서풍의 제피르: "그 기술의 히트 판정을 콤보로")는 그 기술을 바꾼다.
            and pipeline.get('card_instance_id') in {source, event_card_instance_id}
        )
        if pipeline_target:
            instance_id = pipeline.get('card_instance_id')
            card = self._find_card(instance_id, owner=side, zone='battle')
            if not isinstance(card, dict):
                card = pipeline.get('card')
        else:
            entry = (self.engine_state.get('battle') or {}).get(side) or {}
            instance_id = entry.get('instance_id')
            card = entry.get('card')
        if not isinstance(card, dict):
            raise EngineError('판정을 변경할 배틀 카드가 없습니다.')
        if self._card_ignores_effect(card, effect_controller, source, zone='battle'):
            self.emit('card_effect_ignored', card.get('owner'), {
                'card_instance_id': instance_id,
                'operation': 'modify_judgment', 'field': field,
                'effect_controller': effect_controller, 'effect_source': source,
            })
            return False
        before = card.get(field)
        if mode == 'append' and before:
            values = [item.strip() for item in str(before).replace('•', '·').split('·') if item.strip()]
            if value not in values:
                values.append(value)
            value = ' · '.join(values)
        timed = duration not in {None, 'continuous'}
        printed = before
        if timed:
            # 발동한 효과의 변경이 지속 효과의 변경보다 나중이다. 지속 효과가 걸어 둔 값은 더는
            # 되돌릴 대상이 아니므로 놓아 주고, 만료 때 돌아갈 원래 판정만 넘겨받는다.
            tracked = self._release_continuous_judgment(
                side, instance_id, field, pipeline=pipeline_target,
            )
            if tracked and tracked.get('applied') == before:
                printed = tracked.get('baseline')
                if before == value:
                    self._track_temporary_judgment(
                        instance_id, field, printed, value, duration,
                    )
        if before == value:
            return True
        card[field] = value
        if (
            pipeline.get('kind') in {'combo_resolution', 'catch_resolution'}
            and pipeline.get('card_instance_id') == instance_id
            and isinstance(pipeline.get('card'), dict)
        ):
            pipeline['card'][field] = value
        if timed:
            # 판정에 쓰는 배틀 기록의 카드와 배틀 존(화면)의 카드가 따로 있다.
            # 화면에도 바뀐 판정이 보이도록 같이 바꾸고, 만료 시 둘 다 되돌린다.
            live = self._find_card(instance_id, owner=side, zone='battle')
            if (
                isinstance(live, dict) and live is not card
                and live.get(field) in (before, printed)
            ):
                live[field] = value
        self._track_temporary_judgment(
            instance_id, field, printed, value, duration,
        )
        battle = self.engine_state.get('battle') or {}
        side_result = (battle.get('result') or {}).get(side)
        judged_field = 'hit' if side_result == 'clash' else side_result
        if (
            not pipeline_target
            and field == judged_field
            and str(before or '') == '콤보' and str(value or '') != '콤보'
            and side in (battle.get('combo_judged') or [])
        ):
            # 판정 결과 효과가 그 결과의 <콤보> 판정을 다른 판정으로 바꾸면 콤보 타임이 열리지
            # 않는다(프렌즈 실드: "상쇄 시, 상대 공격의 히트 판정이 <콤보>일 경우 <+6>으로").
            battle['combo_judged'] = [
                item for item in battle['combo_judged'] if item != side
            ]
            if not battle['combo_judged']:
                self.engine_state.pop('combo_time', None)
                self.engine_state.pop('combo_time_sides', None)
            else:
                # 상대의 콤보 판정만 남았다. 취소된 쪽은 콤보 타임 중이 아니다.
                self.engine_state['combo_time_sides'] = [
                    item for item in self.engine_state.get('combo_time_sides') or []
                    if item != side
                ]
        self._emit_judgment_modified(side, {
            'card_instance_id': instance_id, 'field': field,
            'before': before, 'after': value, 'source': source, 'mode': mode,
        }, announced=announced)
        return True

    def _emit_judgment_modified(self, side, payload, *, announced=None):
        """판정이 바뀌었다고 기록한다. 빈 판정을 비우는 것처럼 달라지지 않은 것은 적지 않는다.

        지속 효과는 상태가 바뀔 때마다 원래 판정으로 되돌렸다가 다시 적용한다. ``announced``는 직전
        갱신에서 적용해 둔 변경 목록으로, 그대로 이어지는 변경을 갱신마다 새로 적지 않게 한다.
        """
        before, after = payload['before'], payload['after']
        if before in (None, '') and after in (None, ''):
            return
        if announced is not None:
            change = [
                payload['source'], payload['card_instance_id'], payload['field'], before, after,
            ]
            self.engine_state.setdefault('announced_judgments', []).append(change)
            if change in announced:
                return
        self.emit('judgment_modified', side, payload)

    def _release_continuous_judgment(self, side, instance_id, field, *, pipeline=False):
        name, key = (
            ('continuous_pipeline_judgments', instance_id) if pipeline
            else ('continuous_judgments', side)
        )
        return ((self.engine_state.get(name) or {}).get(key) or {}).pop(field, None)

    def _judgment_changed_by_effect(self, instance_id, field):
        """발동한 효과가 이 카드의 판정을 바꿔 두었는지.

        판정은 인쇄된 값 → 지속 효과(수류포·지룡의 「조화」) → 발동한 효과의 변경(스트리트 룰,
        처리한 순서대로, Q&A 195·692) 순으로 정한다. 지속 효과는 상태가 바뀔 때마다 다시
        적용되므로, 이미 바뀐 판정을 덮어쓰지 않게 여기서 확인한다(Q-AUTO-042).
        """
        return any(
            item.get('card_instance_id') == instance_id and item.get('field') == field
            for item in self.engine_state.get('temporary_judgments') or []
        )

    def _track_temporary_judgment(
        self, instance_id, field, before, after, duration,
    ):
        if not instance_id or duration in {None, 'continuous'}:
            return
        records = self.engine_state.setdefault('temporary_judgments', [])
        previous = [
            item for item in records
            if item.get('card_instance_id') == instance_id
            and item.get('field') == field
        ]
        baseline = previous[0].get('baseline') if previous else before
        records.append({
            'card_instance_id': instance_id,
            'field': field,
            'baseline': fast_deepcopy(baseline),
            'before': fast_deepcopy(before),
            'after': fast_deepcopy(after),
            'duration': duration,
        })

    def _expire_temporary_judgments(self, duration):
        records = list(self.engine_state.get('temporary_judgments') or [])
        expiring = [item for item in records if item.get('duration') == duration]
        if not expiring:
            return
        retained = [item for item in records if item.get('duration') != duration]
        self.engine_state['temporary_judgments'] = retained
        keys = {
            (item.get('card_instance_id'), item.get('field'))
            for item in expiring
        }
        for instance_id, field in keys:
            history = [
                item for item in records
                if item.get('card_instance_id') == instance_id
                and item.get('field') == field
            ]
            remaining = [
                item for item in retained
                if item.get('card_instance_id') == instance_id
                and item.get('field') == field
            ]
            if not history:
                continue
            expected = history[-1].get('after')
            restored = (
                remaining[-1].get('after')
                if remaining else history[0].get('baseline')
            )
            targets = []
            live = self._find_card(instance_id)
            if isinstance(live, dict):
                targets.append(live)
            for side in PLAYER_SIDES:
                entry = (self.engine_state.get('battle') or {}).get(side) or {}
                if (
                    entry.get('instance_id') == instance_id
                    and isinstance(entry.get('card'), dict)
                ):
                    targets.append(entry['card'])
            pipeline = self.engine_state.get('pipeline') or {}
            if (
                pipeline.get('card_instance_id') == instance_id
                and isinstance(pipeline.get('card'), dict)
            ):
                targets.append(pipeline['card'])
            seen = set()
            changed = False
            for card in targets:
                marker = id(card)
                if marker in seen:
                    continue
                seen.add(marker)
                if card.get(field) != expected:
                    continue
                card[field] = fast_deepcopy(restored)
                changed = True
            if changed:
                self.emit('judgment_restored', 'system', {
                    'card_instance_id': instance_id,
                    'field': field,
                    'value': fast_deepcopy(restored),
                    'duration': duration,
                })

    def modify_defense_judgments(
        self, side, value, *, source=None, effect_controller=None,
    ):
        """Replace every printed, non-empty positional defense judgment.

        An empty positional field is not a judgment and therefore cannot be
        created by an effect that changes existing defense judgments (Q&A
        341/380).  Route each change through ``modify_judgment`` so immunity,
        battle snapshots, and audit events remain consistent.
        """
        if side not in PLAYER_SIDES or not str(value or '').strip():
            raise EngineError('수비 판정 일괄 변경 대상이 올바르지 않습니다.')
        entry = (self.engine_state.get('battle') or {}).get(side) or {}
        card = entry.get('card')
        if not isinstance(card, dict) or not _is_defense(card):
            raise EngineError('수비 판정을 변경할 수비 기술이 없습니다.')
        changed = []
        for field in ('g_top', 'g_mid', 'g_bot'):
            if not str(card.get(field) or '').strip():
                continue
            if self.modify_judgment(
                side, field, str(value), source=source,
                effect_controller=effect_controller,
            ):
                changed.append(field)
        self.emit('defense_judgments_modified', side, {
            'card_instance_id': entry.get('instance_id'),
            'fields': changed, 'value': str(value), 'source': source,
        })
        return changed

    def copy_defense_judgments(self, side, from_instance_id, *, source=None):
        selected = self._find_card(from_instance_id)
        entry = (self.engine_state.get('battle') or {}).get(side) or {}
        battle_card = entry.get('card')
        if side not in PLAYER_SIDES or not selected or not isinstance(battle_card, dict):
            raise EngineError('수비 판정을 복사할 카드를 찾을 수 없습니다.')
        # 오더: 아이기스 ①「상대 패를 1장 골라 서로 확인한다」. 요한의 추측과 달리 뒤따르는
        # card_guess_resolved가 없으므로, 화면이 확인 모션을 띄우도록 mutual을 표시한다.
        inspected = self._private_action_card(selected)
        inspected.update({
            'instance_id': selected.get('instance_id'),
            'owner': selected.get('owner'),
            'face_up': True, 'hidden': False,
        })
        for key in ('code', 'name', 'type', 'frame', 'g_top', 'g_mid', 'g_bot'):
            inspected.setdefault(key, fast_deepcopy(selected.get(key)))
        source_card = self._public_source_card(source)
        self.emit('card_inspected', side, {
            'card_instance_id': selected.get('instance_id'),
            'card': inspected,
            'source': source,
            **({'source_card': source_card} if source_card else {}),
            'mutual': True,
            'defense_copied': _is_defense(selected),
        })
        if not _is_defense(selected):
            return False
        copied = {}
        for field in ('g_top', 'g_mid', 'g_bot'):
            if selected.get(field):
                battle_card[field] = fast_deepcopy(selected[field])
                copied[field] = fast_deepcopy(selected[field])
        self.emit('defense_judgments_copied', side, {
            'card_instance_id': entry.get('instance_id'),
            'from_card_instance_id': selected.get('instance_id'),
            'judgments': copied, 'source': source,
        })
        return True

    def copy_clash_judgments(
        self, side, from_instance_ids, *, source=None, effect_controller=None,
    ):
        """Append only current positional Clash judgments from selected cards.

        This intentionally copies no source-card restrictions such as a speed
        limit.  A judgment that another ability would grant at a later timing
        is likewise absent until that later ability actually resolves.
        """
        entry = (self.engine_state.get('battle') or {}).get(side) or {}
        battle_card = entry.get('card')
        if side not in PLAYER_SIDES or not isinstance(battle_card, dict):
            raise EngineError('상쇄 판정을 복사할 배틀 카드가 없습니다.')
        positions = []
        inspected_ids = []
        for instance_id in list(dict.fromkeys(
            str(value) for value in (from_instance_ids or []) if value
        )):
            selected = self._find_card(instance_id)
            if not selected:
                continue
            inspected_ids.append(instance_id)
            for position in ('상단', '중단', '하단'):
                if (
                    _special_result(selected, position) == 'clash'
                    or _guard_result(selected, position) == 'clash'
                ) and position not in positions:
                    positions.append(position)
        for position in positions:
            self.modify_judgment(
                side, 'special', f'{position} 상쇄', source=source,
                mode='append', effect_controller=effect_controller,
            )
        self.emit('clash_judgments_copied', side, {
            'card_instance_id': entry.get('instance_id'),
            'from_card_instance_ids': inspected_ids,
            'positions': positions, 'source': source,
        })
        return positions

    def force_ready_card(self, side, instance_id, *, source=None):
        card = self._find_card(instance_id, owner=side, zone='hand')
        if side not in PLAYER_SIDES or not card or not self._legal_ready_card(card):
            raise EngineError('강제 레디할 수 있는 패의 기술이 아닙니다.')
        self.engine_state.setdefault('forced_ready_cards', {})[side] = instance_id
        self.engine_state.setdefault('forced_ready_card_sources', {})[side] = source
        self.engine_state['forced_ready_first'] = side
        self.engine_state['forced_ready_first_source'] = source
        self.emit('ready_card_forced', side, {
            'card_instance_id': instance_id, 'source': source,
        })
        return True

    def force_ready_first(self, side, *, source=None):
        existing = self.engine_state.get('forced_ready_first')
        if side in PLAYER_SIDES and existing in PLAYER_SIDES:
            # Conflicting effects at the same timing retain the first-applied
            # instruction. When both players resolve Third Eye, the priority
            # player's effect therefore makes the non-priority player Ready
            # first (Q&A 602).
            if existing != side:
                self.emit('ready_first_force_ignored', side, {
                    'source': source,
                    'kept_player': existing,
                    'kept_source': self.engine_state.get(
                        'forced_ready_first_source'
                    ),
                    'reason': 'existing_effect_precedes',
                })
            return existing == side
        if side not in PLAYER_SIDES:
            raise EngineError('먻저 레디할 플레이어 지정이 올바르지 않습니다.')
        self.engine_state['forced_ready_first'] = side
        self.engine_state['forced_ready_first_source'] = source
        self.emit('ready_first_forced', side, {'source': source})
        return True

    def force_designated_get(
        self, beneficiary, chooser, *, source=None, duration='turn',
    ):
        if (
            beneficiary not in PLAYER_SIDES or chooser not in PLAYER_SIDES
            or beneficiary == chooser
        ):
            raise EngineError('강제 Get 플레이어 지정이 올바르지 않습니다.')
        if duration != 'turn':
            raise EngineError('강제 Get 만료 범위가 올바르지 않습니다.')
        self.engine_state.setdefault('forced_get_designators', {})[beneficiary] = chooser
        self.engine_state.setdefault('forced_get_turns', {})[beneficiary] = int(
            self.state.get('turn') or 1
        )
        self.emit('forced_get_scheduled', chooser, {
            'beneficiary': beneficiary, 'source': source,
            'duration': duration,
        })

    def invalidate_battle_card(
        self, instance_id, *, effect_controller=None, effect_source=None,
        return_zone='hand',
    ):
        owner, zone, _index, card = self._find_location(instance_id)
        if (
            not card or owner not in PLAYER_SIDES or zone != 'battle'
            or not (_is_attack(card) or _is_defense(card))
        ):
            raise EngineError('무효화할 상대 배틀 존의 기술을 찾을 수 없습니다.')
        if effect_controller in PLAYER_SIDES and owner == effect_controller:
            raise EngineError('자신의 배틀 기술은 이 효과로 무효화할 수 없습니다.')
        if self._card_ignores_effect(
            card, effect_controller, effect_source, zone=zone,
            operation='invalidate_battle_card',
        ):
            self.emit('card_effect_ignored', owner, {
                'card_instance_id': instance_id,
                'operation': 'invalidate_battle_card',
                'effect_controller': effect_controller,
                'effect_source': effect_source,
            })
            return False

        battle_entry = (self.engine_state.get('battle') or {}).get(owner) or {}
        is_ready_card = battle_entry.get('instance_id') == instance_id
        if is_ready_card and isinstance(battle_entry.get('card'), dict):
            battle_entry['card']['technique_invalidated'] = True
            battle_entry['card']['effects_negated'] = True
        self.emit('battle_card_invalidated', effect_controller or 'system', {
            'card_instance_id': instance_id,
            'owner': owner,
            'was_ready_card': is_ready_card,
            'source': effect_source,
        })
        self.move_card(
            instance_id, return_zone, to_player=owner,
            reason='battle_card_invalidated',
            effect_controller=effect_controller,
            effect_source=effect_source,
        )
        return True

    def negate_battle_card_effects(
        self, instance_id, *, effect_controller=None, effect_source=None,
    ):
        owner, zone, _index, card = self._find_location(instance_id)
        if (
            not card or owner not in PLAYER_SIDES or zone != 'battle'
            or (effect_controller in PLAYER_SIDES and owner == effect_controller)
        ):
            return False
        if self._card_ignores_effect(
            card, effect_controller, effect_source, zone=zone,
            operation='negate_battle_card_effects',
        ):
            self.emit('card_effect_ignored', owner, {
                'card_instance_id': instance_id,
                'operation': 'negate_battle_card_effects',
                'effect_controller': effect_controller,
                'effect_source': effect_source,
            })
            return False
        if not card.get('numbered_effects_negated'):
            # 배틀 존에서만 무효다(설국 ① 등). 배틀 존을 떠나면 move_card가 푼다.
            card['battle_effects_negated'] = True
        card['numbered_effects_negated'] = True
        battle_entry = (self.engine_state.get('battle') or {}).get(owner) or {}
        if (
            battle_entry.get('instance_id') == instance_id
            and isinstance(battle_entry.get('card'), dict)
        ):
            battle_entry['card']['numbered_effects_negated'] = True
        self.emit('battle_card_effects_negated', effect_controller or 'system', {
            'card_instance_id': instance_id, 'owner': owner,
            'source': effect_source,
        })
        return True

    def _refresh_continuous_rules(self):
        self._refresh_continuous_state_grants()
        announced = self.engine_state.pop('announced_judgments', [])
        previous_judgments = self.engine_state.pop('continuous_judgments', {})
        battle = self.engine_state.get('battle') or {}
        for side, fields in previous_judgments.items():
            entry = battle.get(side) or {}
            card = entry.get('card')
            if not isinstance(card, dict):
                continue
            for field, values in fields.items():
                if card.get(field) == values.get('applied'):
                    card[field] = values.get('baseline')
        previous_pipeline_judgments = self.engine_state.pop(
            'continuous_pipeline_judgments', {},
        )
        pipeline = self.engine_state.get('pipeline') or {}
        pipeline_card = pipeline.get('card')
        if isinstance(pipeline_card, dict):
            fields = previous_pipeline_judgments.get(
                pipeline_card.get('instance_id'), {},
            )
            for field, values in fields.items():
                if pipeline_card.get(field) == values.get('applied'):
                    pipeline_card[field] = values.get('baseline')
        self.engine_state['modifiers'] = [
            item for item in self.engine_state.get('modifiers') or [] if item.get('duration') != 'continuous'
        ]
        self.engine_state['replacements'] = [
            item for item in self.engine_state.get('replacements') or [] if item.get('duration') != 'continuous'
        ]
        for item in self.resolver.continuous_effects({'phase': self.state.get('phase')}):
            for effect in item['ability'].get('effects') or []:
                op = effect.get('op')
                if op in {'modify_stat', 'fix_speed', 'modify_combo', 'modify_state_rule'}:
                    player = effect.get('player')
                    if isinstance(player, dict):
                        player = opponent(item['controller']) if 'opponent' in player else item['controller']
                    resolved_effect = fast_deepcopy(effect)
                    context = item.get('context') or {}
                    if 'amount' in resolved_effect:
                        resolved_effect['amount'] = resolve_value(resolved_effect['amount'], self.state, context)
                    if 'value' in resolved_effect:
                        resolved_effect['value'] = resolve_value(resolved_effect['value'], self.state, context)
                    if (
                        op in {'modify_stat', 'fix_speed'}
                        and not resolved_effect.get('where')
                        and resolved_effect.get('scope', 'source_card') == 'source_card'
                    ):
                        resolved_effect['where'] = {
                            'instance_id': item.get('card_instance_id'),
                        }
                    self.engine_state['modifiers'].append({
                        **resolved_effect, 'controller': item['controller'],
                        'player': player or item['controller'],
                        'source': item.get('card_instance_id'),
                        'source_code': item.get('card_code'), 'duration': 'continuous',
                    })
                elif op in {
                    'prevent', 'negate', 'replace', 'modify_damage',
                    'grant_effect_immunity',
                }:
                    player = effect.get('player')
                    if isinstance(player, dict):
                        player = opponent(item['controller']) if 'opponent' in player else item['controller']
                    resolved_effect = fast_deepcopy(effect)
                    if (
                        op in {'prevent', 'negate', 'replace'}
                        and resolved_effect.get('scope') is None
                    ):
                        # A Technique's numberless prohibition normally means
                        # "this Technique".  It may be projected while the
                        # card is still in Hand/List, but it must not prohibit
                        # the same judgment against an unrelated Technique.
                        # Persistent public-zone cards are global unless their
                        # DSL explicitly selects a narrower scope.  An Attack or
                        # Defense Technique merely waiting in the Ultimate zone
                        # is still "this Technique" (DFR-AT-015 스톰슬레이어
                        # "이 기술은 콤보에 사용할 수 없다" must not stop every
                        # Combo).  Techniques placed in the Lumen zone keep
                        # their global effect (CB04-AT-010 아크틱 재블린).
                        source_card = self._find_card(item.get('card_instance_id')) or {}
                        is_technique = _is_attack(source_card) or _is_defense(source_card)
                        waiting_ultimate_technique = (
                            item.get('zone') == 'ultimate' and is_technique
                        )
                        # 루멘 존의 공격·수비 기술은 "이 기술이 루멘 존에 존재하는 한"처럼
                        # 루멘 존을 활성 존으로 명시한 효과만 전체에 적용한다. 「상대는 이
                        # 기술을 방어할 수 없다」 같은 기능은 루멘 존에 놓여도 그 기술에만
                        # 적용된다(니아가 루멘 존에 보낸 라이! 레피! 로켓! 등).
                        lumen_technique_without_lumen_scope = (
                            item.get('zone') == 'lumen' and is_technique
                            and 'lumen' not in (
                                (item.get('ability') or {}).get('active_zones') or []
                            )
                        )
                        resolved_effect['scope'] = (
                            'all'
                            if item.get('zone') in {
                                'character', 'passive', 'lumen', 'ultimate',
                            }
                            and not waiting_ultimate_technique
                            and not lumen_technique_without_lumen_scope
                            else 'source_card'
                        )
                    if op == 'modify_damage':
                        resolved_effect['amount'] = resolve_value(
                            effect.get('amount', 0), self.state, item.get('context') or {},
                        )
                    self.engine_state['replacements'].append({
                        **resolved_effect, 'controller': item['controller'],
                        'player': player or item['controller'],
                        'source': item.get('card_instance_id'),
                        'source_code': item.get('card_code'),
                        'duration': 'continuous',
                    })
                elif op == 'modify_judgment':
                    raw_player = effect.get('player')
                    player = raw_player
                    if isinstance(player, dict):
                        player = opponent(item['controller']) if 'opponent' in player else item['controller']
                    target = player or item['controller']
                    source_id = item.get('card_instance_id')
                    if effect.get('scope') == 'all_zones':
                        self.engine_state['replacements'].append({
                            **fast_deepcopy(effect),
                            'controller': item['controller'],
                            'player': target,
                            'source': item.get('card_instance_id'),
                            'source_code': item.get('card_code'),
                            'duration': 'continuous',
                        })
                    target_entry = (
                        (self.engine_state.get('battle') or {}).get(target) or {}
                    )
                    target_card = target_entry.get('card')
                    source_scoped = bool(
                        effect.get('scope', 'source_card') == 'source_card'
                        and target == item['controller']
                        and (
                            raw_player is None
                            or raw_player == {'controller': True}
                            or raw_player == item['controller']
                        )
                    )
                    current_pipeline = self.engine_state.get('pipeline') or {}
                    current_pipeline_card = current_pipeline.get('card')
                    pipeline_is_source = bool(
                        isinstance(current_pipeline_card, dict)
                        and current_pipeline.get('card_instance_id') == source_id
                        and current_pipeline_card.get('instance_id') == source_id
                    )
                    battle_is_source = bool(
                        isinstance(target_card, dict)
                        and target_entry.get('instance_id') == source_id
                    )
                    if source_scoped and pipeline_is_source and not battle_is_source:
                        field = str(effect.get('field') or '')
                        if self._judgment_changed_by_effect(source_id, field):
                            continue
                        before = current_pipeline_card.get(field)
                        value = str(effect.get('value') or '')
                        mode = effect.get('mode') or 'replace'
                        if mode == 'append' and before:
                            values = [
                                entry.strip() for entry in str(before).replace(
                                    '•', '·',
                                ).split('·') if entry.strip()
                            ]
                            if value not in values:
                                values.append(value)
                            value = ' · '.join(values)
                        if before != value:
                            current_pipeline_card[field] = value
                            self._emit_judgment_modified(target, {
                                'card_instance_id': source_id,
                                'field': field, 'before': before,
                                'after': value, 'source': source_id,
                                'mode': mode,
                            }, announced=announced)
                        tracked = self.engine_state.setdefault(
                            'continuous_pipeline_judgments', {},
                        ).setdefault(source_id, {})
                        baseline = (tracked.get(field) or {}).get(
                            'baseline', before,
                        )
                        tracked[field] = {
                            'baseline': baseline,
                            'applied': current_pipeline_card.get(field),
                        }
                        continue
                    if source_scoped and not battle_is_source:
                        continue
                    if target_card and (
                        # 항상 제거하는 효과(「장막을 두른 칼날」)는 나중에 얻은 판정도 제거한다(Q&A 552).
                        effect.get('mode') == 'clear'
                        or not self._judgment_changed_by_effect(
                            target_entry.get('instance_id'), str(effect.get('field') or ''),
                        )
                    ):
                        before = target_card.get(str(effect.get('field') or ''))
                        self.modify_judgment(
                            target, str(effect.get('field') or ''), str(effect.get('value') or ''),
                            source=item.get('card_instance_id'), mode=effect.get('mode') or 'replace',
                            effect_controller=item['controller'],
                            duration=None, announced=announced,
                        )
                        field = str(effect.get('field') or '')
                        tracked = self.engine_state.setdefault(
                            'continuous_judgments', {},
                        ).setdefault(target, {})
                        baseline = (tracked.get(field) or {}).get('baseline', before)
                        tracked[field] = {
                            'baseline': baseline,
                            'applied': target_card.get(str(effect.get('field') or '')),
                        }

    def card_stat(self, card, stat, controller, *, include_fp=False):
        base = _number((card or {}).get(stat), 0)
        fixed = self._fixed_stat(card, stat, controller)
        delta = 0
        for modifier in self.engine_state.get('modifiers') or []:
            if modifier.get('stat') != stat:
                continue
            target = modifier.get('player') or modifier.get('controller')
            if target and target != controller:
                continue
            if modifier.get('duration') == 'combo' and not condition_matches(
                {'op': 'in_own_combo_time', 'player': controller}, self.state, {},
            ):
                # "콤보 타임 중" 보너스(클라이막스! ②)는 콤보 타임 밖에서 쓴 기술에 붙지 않는다.
                # 캐치는 콤보 판정으로 콤보 타임을 여는 기술만 받는다(Q-AUTO-040).
                continue
            if self._card_ignores_effect(
                card, modifier.get('controller'), modifier.get('source'),
                effect_source_code=modifier.get('source_code'),
                operation='modify_stat', stat=stat, amount=modifier.get('amount'),
            ):
                continue
            where = modifier.get('where')
            if where and not card_matches(card, where, self.state):
                continue
            if modifier.get('op') != 'fix_speed' and not modifier.get('fixed') and fixed is None:
                delta += _number(modifier.get('amount'))
        result = fixed if fixed is not None else base + delta
        if stat == 'frame':
            result = max(1, result)
            if include_fp and fixed is None:
                result = max(1, result - _number(self.state['players'][controller].get('fp')))
        return result

    @staticmethod
    def _fixed_stat_delta(card, stat, modifier):
        """고정 수정자가 인쇄값에서 얼마나 바꾸는지. 면역의 증감 방향 판단에 쓴다.

        고정값 자체(양수)를 증감량으로 보면 더 빠르게 고정하는 효과까지
        "느려짐"으로 막힌다(스톰슬레이어).
        """
        value = modifier.get('value', modifier.get('amount'))
        if not (modifier.get('op') == 'fix_speed' or modifier.get('fixed')):
            return value
        return _number(value) - _number((card or {}).get(stat), 0)

    def _fixed_stat(self, card, stat, controller):
        modifiers = sorted(
            self.engine_state.get('modifiers') or [],
            # A deliberately selected override (for example a card's
            # ``any_speed`` Combo value) wins first. Numberless continuous
            # fixed-Speed functions were already in force before later
            # timing effects and therefore keep precedence over an ordinary
            # later fix (Q&A 691), even after continuous rules are rebuilt.
            key=lambda item: (
                0 if item.get('override_fixed') else
                1 if item.get('duration') == 'continuous' else
                2
            ),
        )
        for modifier in modifiers:
            if modifier.get('stat') != stat:
                continue
            target = modifier.get('player') or modifier.get('controller')
            if target and target != controller:
                continue
            if self._card_ignores_effect(
                card, modifier.get('controller'), modifier.get('source'),
                effect_source_code=modifier.get('source_code'),
                operation='modify_stat', stat=stat,
                amount=self._fixed_stat_delta(card, stat, modifier),
            ):
                continue
            where = modifier.get('where')
            if where and not card_matches(card, where, self.state):
                continue
            if modifier.get('op') == 'fix_speed' or modifier.get('fixed'):
                value = _number(
                    modifier.get('value', modifier.get('amount')),
                    1 if stat == 'frame' else 0,
                )
                return max(1, value) if stat == 'frame' else value
        return None

    def select_cards(self, selector, context=None):
        options = self.selector_options(selector, context)
        selector = selector or {}
        minimum = _number(
            resolve_value(
                selector.get('min', 1), self.state, context or {},
            ),
            1,
        )
        if len(options) < max(0, minimum):
            return []
        if selector.get('all') is True:
            return [option['id'] for option in options]
        maximum = selector.get('max')
        if maximum is None:
            return [option['id'] for option in options]
        return [option['id'] for option in options[:max(0, _number(maximum))]]

    def selector_has_minimum(self, selector, context=None):
        if not selector:
            return True
        minimum = _number(resolve_value(selector.get('min', 1), self.state, context or {}), 1)
        return len(self.selector_options(selector, context)) >= minimum

    def selector_options(self, selector, context=None):
        if getattr(self, '_zone_limit_cache', None) is not None:
            return self._selector_options(selector, context)
        self._zone_limit_cache = {}
        try:
            return self._selector_options(selector, context)
        finally:
            self._zone_limit_cache = None

    def _selector_options(self, selector, context=None):
        selector = selector or {}
        context = context or {}
        kind = selector.get('kind', 'card')
        if kind == 'player':
            sides = selector.get('players') or list(PLAYER_SIDES)
            return [{'id': side, 'label': side} for side in sides if side in PLAYER_SIDES]
        controller = context.get('controller')
        raw_player = selector.get('player', controller)
        if isinstance(raw_player, dict) and 'opponent' in raw_player:
            raw_player = opponent(controller)
        elif isinstance(raw_player, dict):
            raw_player = controller
        sides = list(PLAYER_SIDES) if raw_player in {'any', None} else [raw_player]
        zones = selector.get('zones') or [selector.get('zone', 'hand')]
        history_ids = None
        if selector.get('history') == 'combo_used':
            history_ids = set((self.engine_state.get('combo') or {}).get('used') or [])
        elif selector.get('history') == 'combo_predecessors':
            combo = self.engine_state.get('combo') or {}
            history_ids = set([
                *([combo.get('source')] if combo.get('source') else []),
                *(combo.get('used') or []),
            ])
        elif selector.get('history') == 'combo_previous':
            combo = self.engine_state.get('combo') or {}
            used = list(combo.get('used') or [])
            previous = used[-2] if len(used) >= 2 else combo.get('source')
            history_ids = {previous} if previous else set()
        source_id = context.get('source_card_instance_id')
        combo_proposed_ids = set(
            context.get('combo_proposed_card_ids')
            or (self.engine_state.get('combo') or {}).get(
                'proposed_card_ids'
            )
            or []
        )
        selected_filter = None
        if selector.get('selection_key'):
            selected_filter = set(context.get(selector.get('selection_key')) or [])
        attached_target = None
        if selector.get('attached_to_source'):
            attached_target = source_id
        elif selector.get('attached_to_event'):
            attached_target = context.get('event_card_instance_id')
        if attached_target is None and (
            selector.get('attached_to_source') or selector.get('attached_to_event')
        ):
            # 세트한 기술이 없는 이벤트에서 "세트된 카드"는 없다. 필터를 건너뛰면 세트되지 않은
            # 카드까지 모두 고르게 된다(잼 데이 ③이 레디한 기술을 리스트로 보내던 문제).
            return []
        options = []
        for side in sides:
            if side not in PLAYER_SIDES:
                continue
            for zone in zones:
                for card in self._zone(side, zone):
                    if (
                        selected_filter is not None
                        and card.get('instance_id') not in selected_filter
                    ):
                        continue
                    if attached_target is not None:
                        if card.get('attached_to') != attached_target:
                            continue
                    elif card.get('attached_to') and not selector.get('include_attached'):
                        # 세트된 카드는 보통 따로 고르지 않는다. include_attached는 "배틀 존의
                        # 기술"처럼 세트 여부와 무관하게 존의 카드를 고르는 효과(슬랩&크래시 ③)용이다.
                        continue
                    if history_ids is not None and card.get('instance_id') not in history_ids:
                        continue
                    if selector.get('exclude_source') and card.get('instance_id') == source_id:
                        continue
                    if (
                        selector.get('exclude_combo_proposed')
                        and card.get('instance_id') in combo_proposed_ids
                    ):
                        continue
                    effective_card = self._effective_card_for_operation(
                        card, selector.get('as_operation'), context,
                    )
                    if (
                        selector.get('as_operation') == 'break_card'
                        and not selector.get('include_operation_blocked')
                    ):
                        owner = card.get('owner') if card.get('owner') in PLAYER_SIDES else side
                        if (
                            is_passive_card(card)
                            or self._card_ignores_effect(
                                card, controller, source_id, zone=zone,
                            )
                            or self._card_ignores_effect(
                                card, controller, source_id, zone=zone,
                                operation='move_card', to_zone='break',
                            )
                            or self._rule_blocked(
                                'break', owner, card, zone=zone,
                                effect_controller=controller,
                            )
                            or self._break_rule_prevents(
                                card, zone, owner, effect_controller=controller,
                            )
                        ):
                            continue
                    if (
                        selector.get('as_operation') == 'move_card'
                        and not selector.get('include_operation_blocked')
                    ):
                        destination = selector.get('to_zone')
                        owner = (
                            card.get('owner')
                            if card.get('owner') in PLAYER_SIDES else side
                        )
                        blocked_until = card.get('move_to_hand_blocked_until')
                        blocked_through = card.get(
                            'move_to_hand_blocked_through_turn'
                        )
                        hand_move_blocked = (
                            destination == 'hand'
                            and (
                                blocked_until == 'turn'
                                or (
                                    blocked_until == 'battle'
                                    and self.state.get('phase') == 'battle'
                                )
                                or (
                                    blocked_through is not None
                                    and _number(self.state.get('turn'), 1)
                                    <= _number(blocked_through)
                                )
                            )
                        )
                        if (
                            (is_passive_card(card) and destination != 'passive')
                            or (
                                _is_special(card)
                                and not selector.get(
                                    'allow_special_destination', False,
                                )
                                and destination not in {
                                    'side', 'lumen', 'ultimate', 'break',
                                }
                            )
                            or hand_move_blocked
                            or self._card_ignores_effect(
                                card, controller, source_id, zone=zone,
                                operation='move_card', to_zone=destination,
                            )
                            or not self._zone_limit_allows(
                                card, owner, destination,
                            )
                        ):
                            continue
                    if (
                        selector.get('as_operation') == 'discard'
                        and not selector.get('include_operation_blocked')
                    ):
                        owner = (
                            card.get('owner')
                            if card.get('owner') in PLAYER_SIDES else side
                        )
                        discard_destination = (
                            'break' if _is_special(card) else 'list'
                        )
                        if (
                            is_passive_card(card)
                            or self._card_ignores_effect(
                                card, controller, source_id, zone=zone,
                                operation='move_card',
                                to_zone=discard_destination,
                            )
                            or not self._zone_limit_allows(
                                card, owner, discard_destination,
                            )
                        ):
                            continue
                    if card_matches(effective_card, selector.get('where'), self.state, context):
                        hidden_opponent_hand = (
                            side != controller and zone == 'hand' and not card.get('face_up')
                        )
                        options.append({
                            'id': card.get('instance_id'),
                            'label': '뒷면 카드' if hidden_opponent_hand else card.get('name') or '카드',
                            'owner': side, 'zone': zone,
                        })
        return sorted(options, key=lambda item: (str(item.get('owner')), str(item.get('zone')), str(item.get('id'))))

    def _effective_card_for_operation(self, card, operation, context=None):
        effective = fast_deepcopy(card or {})
        if not effective:
            return effective
        owner, zone, _index, _live = self._find_location(
            effective.get('instance_id'),
        )
        owner = (
            effective.get('owner')
            if effective.get('owner') in PLAYER_SIDES else owner
        )
        for override in self.engine_state.get('replacements') or []:
            if (
                override.get('op') != 'modify_judgment'
                or override.get('scope') != 'all_zones'
                or override.get('player') not in {None, owner}
                or (
                    override.get('target_zones')
                    and zone not in override.get('target_zones')
                )
                or (
                    override.get('where')
                    and not card_matches(
                        effective, override.get('where'), self.state,
                        context or {},
                    )
                )
            ):
                continue
            field = str(override.get('field') or '')
            if field not in {'hit', 'counter', 'guard', 'pos', 'special'}:
                continue
            value = str(override.get('value') or '')
            mode = override.get('mode') or 'replace'
            if mode == 'clear':
                effective[field] = ''
            elif mode == 'append' and effective.get(field):
                values = [
                    item.strip()
                    for item in str(effective.get(field)).replace(
                        '•', '·',
                    ).split('·')
                    if item.strip()
                ]
                if value not in values:
                    values.append(value)
                effective[field] = ' · '.join(values)
            else:
                effective[field] = value
        if operation != 'discard' or (context or {}).get('usage_condition'):
            # 카드 효과가 아닌 사용 조건으로 버리면 "효과로 버릴 때"의 취급은 붙지 않는다.
            return effective
        definition = self._definition_for_card(effective)
        alias = definition.get('discard_state_alias') or {}
        source_card = (context or {}).get('source_card') or self._find_card(
            (context or {}).get('source_card_instance_id'),
        )
        if (
            not alias
            or not source_card
            or source_card.get('character_key') != alias.get('source_character')
        ):
            return effective
        # 버릴 때 해당 상태 효과가 있는 것으로 취급하므로 상태 효과 표식(①[[state:x]]:)으로 붙인다.
        markers = ''.join(
            f'\n①[[state:{state_key}]]:' for state_key in alias.get('states') or []
        )
        effective['text'] = f'{effective.get("text") or ""}{markers}'
        effective['discard_state_alias_applied'] = True
        return effective

    def attach_card(
        self, instance_id, host_instance_id, *, controller=None,
        attachment_expires=None, return_to_hand_on_expiry=False, face_up=True,
    ):
        card = self._find_card(instance_id)
        host = self._find_card(host_instance_id)
        if not card or not host or instance_id == host_instance_id:
            raise EngineError('세트할 카드 또는 대상 기술을 찾을 수 없습니다.')
        card['attached_to'] = host_instance_id
        card['set_order'] = max(
            [
                _number(candidate.get('set_order'))
                for side in PLAYER_SIDES
                for cards in self.state['players'][side]['zones'].values()
                for candidate in cards
                if candidate.get('attached_to') == host_instance_id
                and candidate.get('instance_id') != instance_id
            ] or [0]
        ) + 1
        card.pop('staged_attachment_key', None)
        if attachment_expires:
            card['attachment_expires'] = attachment_expires
        if return_to_hand_on_expiry:
            card['return_to_hand_on_attachment_expiry'] = True
        card['face_up'] = bool(face_up)
        actor = controller if controller in PLAYER_SIDES else card.get('owner')
        self.emit('card_attached', actor, {
            'card_instance_id': instance_id,
            'card_id': card.get('card_id'),
            'card_code': card.get('code'),
            'card_label': card.get('name') or card.get('code') or '카드',
            'host_instance_id': host_instance_id,
            'host_card_id': host.get('card_id'),
            'host_card_code': host.get('code'),
            'host_card_label': host.get('name') or host.get('code') or '카드',
        })
        self._fire('card_attached', {
            'controller': actor,
            'source_card_instance_id': instance_id,
            'source_card': fast_deepcopy(card),
            'host_card_instance_id': host_instance_id,
            'host_card': fast_deepcopy(host),
        })
        return card

    def random_choice(self, options, count, *, visibility='public', actor='system'):
        options = fast_deepcopy(options or [])
        count = max(0, min(_number(count), len(options)))
        counter = _number(self.engine_state.get('random_counter'))
        self.engine_state['random_counter'] = counter + 1
        rng = random.Random(f'{self.seed}:{counter}')
        selected = rng.sample(options, count)
        self.emit(
            'random_resolved', actor,
            {'counter': counter, 'selected': [item.get('id') for item in selected]},
            visibility=visibility,
        )
        return selected

    def shuffle_zone(self, side, zone, *, face_up=None):
        if side not in PLAYER_SIDES or zone not in ALL_ZONES:
            raise EngineError('섞을 존이 올바르지 않습니다.')
        cards = self._zone(side, zone)
        shuffled = self.random_choice(
            [{'id': card.get('instance_id')} for card in cards], len(cards),
            visibility='private', actor='system',
        )
        by_id = {card.get('instance_id'): card for card in cards}
        cards[:] = [by_id[item['id']] for item in shuffled]
        if face_up is not None:
            for card in cards:
                card['face_up'] = bool(face_up)
        self.emit('zone_shuffled', side, {
            'zone': zone, 'count': len(cards), 'face_up': face_up,
        })
        return cards

    def _supplied_token_cards(self):
        """Token cards that card effects take from the owner's Side Deck.

        Effects such as Jezebel's spiders or the Black Feather daggers move a
        physical token card out of the Side Deck, but tokens are never part of
        a registered deck.  The Side Deck therefore keeps a token supply for
        every printed token whose key some released effect selects there.
        """
        cached = getattr(self, '_token_supply_cache', None)
        if cached is not None:
            return cached
        # 공개된 규칙 스냅샷은 바뀌지 않으므로 목록을 스냅샷에 붙여 엔진마다 다시 훑지 않는다.
        # (AI 엔진 평가는 시뮬레이션마다 엔진을 새로 만들어 이 계산이 큰 비중을 차지했다.)
        shared = getattr(self.ruleset, '_token_supply_cache', None)
        if shared is not None and getattr(self.ruleset, '_automatic_immutable_ruleset', False):
            self._token_supply_cache = shared
            return shared
        side_keys = set()

        def walk(value):
            if isinstance(value, dict):
                where = value.get('where')
                if (
                    isinstance(where, dict) and where.get('token_key')
                    and 'side' in (value.get('zones') or [value.get('zone')])
                ):
                    side_keys.add(str(where['token_key']))
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        cards = self.ruleset.get('cards') or {}
        for released in cards.values():
            walk((released or {}).get('effect_definition') or {})
        supplies = []
        for code, released in cards.items():
            definition = (released or {}).get('effect_definition') or {}
            token_key = str(definition.get('token_key') or '')
            if (
                token_key in side_keys
                and '토큰' in str((released or {}).get('type') or '')
            ):
                supplies.append((code, token_key, released))
        self._token_supply_cache = supplies
        if getattr(self.ruleset, '_automatic_immutable_ruleset', False):
            self.ruleset._token_supply_cache = supplies
        return supplies

    def _replenish_token_supplies(self):
        supplies = self._supplied_token_cards()
        supplied_keys = {token_key for _code, token_key, _released in supplies}
        for side in PLAYER_SIDES:
            zone = self._zone(side, 'side')
            if not zone:
                continue
            for card in zone:
                # 사이드 덱으로 돌아온 토큰은 소멸한다: 생성 대기분으로 되돌린다.
                if (
                    not card.get('token_supply')
                    and card.get('kind') == 'token'
                    and card.get('token_key') in supplied_keys
                ):
                    card['token_supply'] = True
                    card['face_up'] = True
                    for transient in (
                        'attached_to', 'attachment_expires', 'publicly_known',
                        'hide_after_get', 'hide_after_battle', 'set_order',
                    ):
                        card.pop(transient, None)
            # 대기분은 항상 사이드 존 끝에 둬서 보이는 카드의 위치(index)가 밀리지 않게 한다.
            if any(card.get('token_supply') for card in zone):
                zone[:] = [
                    *(card for card in zone if not card.get('token_supply')),
                    *(card for card in zone if card.get('token_supply')),
                ]
        for code, token_key, released in supplies:
            for side in PLAYER_SIDES:
                player = (self.state.get('players') or {}).get(side) or {}
                character_id = (player.get('character') or {}).get('id')
                if character_id is None:
                    character_id = next((
                        card.get('character_id')
                        for card in (player.get('zones') or {}).get('character') or []
                    ), None)
                if character_id is None or released.get('character_id') != character_id:
                    continue
                zone = self._zone(side, 'side')
                stocked = [
                    index for index, card in enumerate(zone)
                    if card.get('token_supply') and card.get('token_key') == token_key
                ]
                # 돌아와 소멸한 토큰이 쌓여도 대기분은 정해진 수만 남긴다.
                for index in reversed(stocked[TOKEN_SUPPLY_SIZE:]):
                    zone.pop(index)
                for _ in range(max(0, TOKEN_SUPPLY_SIZE - len(stocked))):
                    # Inert supply cards: no event, so the log is not flooded.
                    zone.append({
                        'instance_id': f'token-{self._next_id("token")}',
                        'kind': 'token', 'owner': side, 'code': code,
                        'card_id': released.get('id'),
                        'name': released.get('name') or '토큰',
                        'type': released.get('type') or '토큰',
                        'face_up': True, 'token_key': token_key,
                        'token_supply': True,
                        **{
                            key: fast_deepcopy(released.get(key))
                            for key in ('character_id', 'img', 'img_mid', 'img_sm', 'text')
                            if released.get(key) is not None
                        },
                    })

    def create_token(self, side, definition):
        token = {
            'instance_id': f'token-{self._next_id("token")}', 'kind': 'token', 'owner': side,
            'name': definition.get('name') or '토큰', 'code': definition.get('code') or '',
            'type': definition.get('type') or '토큰', 'face_up': bool(definition.get('face_up', True)),
            **fast_deepcopy(definition.get('card') or {}),
        }
        released_cards = self.ruleset.get('cards') or {}
        released_card = released_cards.get(token['code'])
        if not released_card and token.get('token_key'):
            # 개러지처럼 코드 없이 token_key만 적은 생성 효과도 그 토큰 카드에 연결한다.
            token_code, released_card = next((
                (code, card) for code, card in released_cards.items()
                if '토큰' in str((card or {}).get('type') or '')
                and ((card or {}).get('effect_definition') or {}).get('token_key')
                == token['token_key']
            ), ('', None))
            if released_card:
                token['code'] = token_code
        released_card = released_card or {}
        # 화면은 card_id로 카드 메타데이터(이미지 포함)를 받는다.
        if released_card.get('id') is not None and token.get('card_id') is None:
            token['card_id'] = released_card['id']
        released_definition = released_card.get('effect_definition') or {}
        if released_definition.get('token_key'):
            token['token_key'] = released_definition['token_key']
        if released_definition.get('token_usage'):
            token['token_usage'] = fast_deepcopy(
                released_definition['token_usage']
            )
        zone = definition.get('zone') or 'passive'
        self._apply_card_form(token, zone, definition=released_definition)
        self._zone(side, zone).append(token)
        self.emit('token_created', side, {'card_instance_id': token['instance_id'], 'zone': zone})
        return token

    def delete_token(self, instance_id):
        owner, zone, index, card = self._find_location(instance_id)
        if card and (card.get('kind') == 'token' or card.get('token_key')):
            self.state['players'][owner]['zones'][zone].pop(index)
            self.emit('token_deleted', owner, {'card_instance_id': instance_id, 'zone': zone})
            return card
        return None

    # ------------------------------------------------------------------
    # Helpers and projections

    def _zone(self, side, zone):
        return self.state['players'][side]['zones'][zone]

    def _printed_card_snapshot(self, card):
        """Overlay immutable released characteristics without mutating live state."""
        if not isinstance(card, dict):
            return {}
        snapshot = fast_deepcopy(card)
        released_card = (
            (self.ruleset.get('cards') or {}).get(str(card.get('code') or '')) or {}
        )
        for field_name in (
            'type', 'text', 'frame', 'damage', 'pos', 'body', 'special',
            'hit', 'guard', 'counter', 'g_top', 'g_mid', 'g_bot',
        ):
            if field_name in released_card:
                snapshot[field_name] = fast_deepcopy(released_card[field_name])
        if is_passive_card(card):
            snapshot['type'] = PASSIVE_CARD_TYPE
        return snapshot

    def _definition_for_card(self, card, zone=None):
        # zone: 호출하는 쪽이 이미 아는 카드의 현재 존. 주면 전체 존 검색을 건너뛴다.
        if (
            not isinstance(card, dict) or card.get('effects_negated')
            or card.get('non_technique_while_face_down')
        ):
            return {}
        pipeline = self.engine_state.get('pipeline') or {}
        if (
            pipeline.get('kind') == 'catch_resolution'
            and pipeline.get('card_instance_id') == card.get('instance_id')
        ):
            replacement = self._catch_effect_replacement_definition(
                (pipeline.get('grant') or {}).get('effect_replacement')
            )
            if replacement is not None:
                return replacement
        definition = (
            ((self.ruleset.get('cards') or {}).get(str(card.get('code') or '')) or {})
            .get('effect_definition') or {}
        )
        # CB03 and earlier immutable releases were published before Combo-end
        # membership metadata was added to Endless Ballare. Upgrade the
        # runtime copy only: old releases stay immutable, while both replayed
        # and newly created sessions apply effect ② exactly when this instance
        # was the starter or a later Technique of the Combo that just ended.
        if str(card.get('code') or '').upper() == 'DFR-AT-020':
            definition = self._endless_ballare_definition(definition)
        if card.get('numbered_effects_negated'):
            definition = self._numbered_root_rules_marked(
                str(card.get('code') or ''), definition,
            )
        instance_id = card.get('instance_id')
        if instance_id:
            # 특성 무효만 존을 본다. 존을 모르면 카드가 몇 장 없는 특성 존만 확인한다.
            in_passive = zone == 'passive'
            if zone is None:
                players = self.state['players']
                for live in (*players['p1']['zones'].get('passive', ()), *players['p2']['zones'].get('passive', ())):
                    if live.get('instance_id') == instance_id:
                        in_passive = True
            if in_passive and self._traits_negated():
                return {}
        return definition

    def _endless_ballare_definition(self, definition):
        """콤보 종료 조건이 빠진 예전 릴리스의 엔드리스 발라레 정의를 채운 사본. 바뀌지 않는 룰셋에서는 한 번만 만든다."""
        shared = getattr(self.ruleset, '_automatic_immutable_ruleset', False)
        cached = getattr(self.ruleset, '_endless_ballare_cache', None) if shared else None
        if cached is not None and cached[0] is definition:
            return cached[1]
        patched = fast_deepcopy(definition)
        for ability in patched.get('abilities') or []:
            if ability.get('id') != 'dfr-at-020-n2':
                continue
            ability.setdefault('active_zones', ['battle'])
            ability.setdefault('requires_combo_use', True)
        if shared:
            self.ruleset._endless_ballare_cache = (definition, patched)
        return patched

    def _numbered_root_rules_marked(self, code, definition):
        """번호 효과(①②…)만 static_rule로 쓰는 루트 규칙 목록에 numbered_effect를 채운다.

        예: 라이! 레피! 로켓! ②의 "3콤보 후 사용할 수 있으며 데미지-400"은 루트 combo_rules에
        있지만 표시가 없어, 키메라가 번호 효과를 무효로 한 카드에도 적용됐다. 번호 없는 기능도
        같은 규칙을 쓰면 기능으로 보고 그대로 둔다. 명시된 numbered_effect 값은 바꾸지 않는다.
        """
        cache = getattr(self, '_numbered_root_rule_cache', None)
        if cache is None:
            cache = self._numbered_root_rule_cache = {}
        if code in cache:
            return cache[code]
        kinds_by_rule = {}
        for ability in definition.get('abilities') or []:
            for effect in ability.get('effects') or []:
                if (effect or {}).get('op') != 'static_rule':
                    continue
                for name in effect.get('rules') or []:
                    kinds_by_rule.setdefault(str(name), set()).add(ability.get('kind'))
        numbered = [
            name for name, kinds in kinds_by_rule.items()
            if kinds == {'effect'} and isinstance(definition.get(name), list)
        ]
        if numbered:
            definition = fast_deepcopy(definition)
            for name in numbered:
                for rule in definition.get(name) or []:
                    if isinstance(rule, dict):
                        rule.setdefault('numbered_effect', True)
        cache[code] = definition
        return definition

    def _rule_index(self):
        """바뀌지 않는 규칙 묶음에서 미리 추린 카드 코드 목록. 고칠 수 있는 묶음(테스트 등)이면 ``None``.

        지속 효과는 매 단계 모든 존의 카드를 훑어 다시 모은다. 해당 효과가 없는 카드를 코드만 보고 건너뛰게 한다.
        """
        ruleset = self.ruleset
        if not getattr(ruleset, '_automatic_immutable_ruleset', False):
            return None
        index = getattr(ruleset, '_rule_index_cache', None)
        if index is None:
            rows = {
                str(code): (card or {}).get('effect_definition') or {}
                for code, card in (ruleset.get('cards') or {}).items()
            }
            index = {
                'trait_negation': frozenset(c for c, d in rows.items() if (d.get('trait_negation') or {}).get('players') == 'both'),
                'state_grants': frozenset(c for c, d in rows.items() if d.get('state_grants')),
                'abilities': frozenset(c for c, d in rows.items() if d.get('abilities')),
                'continuous': frozenset(
                    c for c, d in rows.items()
                    if any((ability or {}).get('mode') == 'continuous' for ability in d.get('abilities') or [])
                ),
                # 지속 효과로 플레이어에게 존 매수 제한을 주는 카드(_active_player_zone_limits)
                'zone_limit_grants': frozenset(
                    c for c, d in rows.items()
                    if any(
                        (effect or {}).get('op') == 'static_rule' and 'zone_limits' in (effect.get('rules') or [])
                        for ability in d.get('abilities') or [] if (ability or {}).get('mode') == 'continuous'
                        for effect in ability.get('effects') or []
                    )
                ),
            }
            # 이벤트마다 그 이벤트에 유발될 수 있는 카드('with_other': 다른 유발에 얹혀 유발되는 카드)
            events, riders = {}, set()
            for code, row in rows.items():
                for ability in row.get('abilities') or []:
                    trigger = (ability or {}).get('trigger') or {}
                    for name in trigger.get('events') or [trigger.get('event')]:
                        events.setdefault(name, set()).add(code)
                    if trigger.get('with_other_triggers'):
                        riders.add(code)
            index['events'] = {name: frozenset(codes) for name, codes in events.items()}
            index['with_other'] = frozenset(riders)
            ruleset._rule_index_cache = index
        return index

    def _traits_negated(self):
        cards = self.ruleset.get('cards') or {}
        index = self._rule_index()
        negators = None if index is None else index['trait_negation']
        if negators is not None and not negators:
            return False
        for side in PLAYER_SIDES:
            for zone, live_cards in ((self.state.get('players') or {}).get(side, {}).get('zones') or {}).items():
                for live_card in live_cards:
                    if negators is not None and live_card.get('code') not in negators:
                        continue
                    definition = (
                        (cards.get(str(live_card.get('code') or '')) or {})
                        .get('effect_definition') or {}
                    )
                    rule = definition.get('trait_negation') or {}
                    if rule.get('players') == 'both' and zone in (rule.get('active_zones') or []):
                        return True
        return False

    def _refresh_continuous_state_grants(self):
        grants = {side: {} for side in PLAYER_SIDES}
        cards = self.ruleset.get('cards') or {}
        index = self._rule_index()
        granting = None if index is None else index['state_grants']
        traits_negated = self._traits_negated()
        for controller in PLAYER_SIDES:
            zones = (
                ((self.state.get('players') or {}).get(controller) or {}).get('zones') or {}
            )
            for zone, live_cards in zones.items():
                if zone == 'passive' and traits_negated:
                    continue
                for live_card in live_cards:
                    if granting is not None and live_card.get('code') not in granting:
                        continue
                    definition = (
                        (cards.get(str(live_card.get('code') or '')) or {})
                        .get('effect_definition') or {}
                    )
                    for rule in definition.get('state_grants') or []:
                        if zone not in (rule.get('active_zones') or []):
                            continue
                        if (
                            rule.get('numbered_effect')
                            and live_card.get('numbered_effects_negated')
                        ):
                            continue
                        context = {
                            'controller': controller,
                            'opponent': opponent(controller),
                            'controller_hp': self.state['players'][controller].get('hp'),
                            'controller_fp': self.state['players'][controller].get('fp'),
                            'opponent_hp': self.state['players'][opponent(controller)].get('hp'),
                            'opponent_fp': self.state['players'][opponent(controller)].get('fp'),
                            'source_card': fast_deepcopy(live_card),
                            'source_card_instance_id': live_card.get('instance_id'),
                            'source_zone': zone,
                        }
                        if not condition_matches(
                            rule.get('condition'), self.state, context,
                        ):
                            continue
                        player = rule.get('player', 'controller')
                        targets = (
                            PLAYER_SIDES if player == 'both'
                            else (opponent(controller),) if player == 'opponent'
                            else (controller,)
                        )
                        for target in targets:
                            for state_key in rule.get('states') or []:
                                grants[target].setdefault(str(state_key), []).append(
                                    live_card.get('instance_id') or live_card.get('code')
                                )
        self.engine_state['continuous_states'] = grants

    def _cancel_trait_origin_effects(self):
        """End temporary Trait effects when a mutual Trait negator appears.

        Cleanup commands such as hiding a hand card must run immediately;
        simply dropping their delayed entry would leave the temporary public
        information in place.  Activation history and usage counters are kept
        so effects that care whether the Trait was used still see that fact
        (Q&A 564).
        """
        trait_instance_ids = {
            str(card.get('instance_id'))
            for side in PLAYER_SIDES
            for card in self._zone(side, 'passive')
            if card.get('instance_id')
        }

        def from_trait(context):
            context = context or {}
            source = context.get('source_card') or {}
            return bool(
                str(context.get('source_card_instance_id') or '')
                in trait_instance_ids
                or str(source.get('type') or '') == '특성'
            )

        def counter_bookkeeping(effect):
            # 레기온의 "축복한 레기온은 다음 턴 축복할 수 없다" 같은 제한 해제는
            # 사용 기록과 같은 장부라 특성이 무효가 되어도 예정대로 풀린다. 이를
            # 지우면 무효가 끝난 뒤 제한이 영영 남아 고를 레기온이 없어진다.
            while isinstance(effect, dict) and effect.get('op') == 'schedule':
                effect = effect.get('effect')
            return isinstance(effect, dict) and effect.get('op') == 'set_counter'

        retained = []
        cancelled = []
        for item in list(self.engine_state.get('scheduled') or []):
            if (
                not from_trait(item.get('context'))
                or counter_bookkeeping(item.get('effect'))
            ):
                retained.append(item)
                continue
            cancelled.append(item)
        self.engine_state['scheduled'] = retained
        for item in cancelled:
            effect = item.get('effect') or {}
            # A delayed hide is the inverse/cleanup half of a temporary reveal,
            # so perform it at the point where the originating Trait ends.
            if effect.get('op') == 'hide':
                self.resolver.execute_effect(
                    effect, fast_deepcopy(item.get('context') or {}),
                )

        first_source = self.engine_state.get('forced_ready_first_source')
        if str(first_source or '') in trait_instance_ids:
            self.engine_state.pop('forced_ready_first', None)
            self.engine_state.pop('forced_ready_first_source', None)
        forced_sources = self.engine_state.get('forced_ready_card_sources') or {}
        forced_cards = self.engine_state.get('forced_ready_cards') or {}
        for side, source in list(forced_sources.items()):
            if str(source or '') in trait_instance_ids:
                forced_sources.pop(side, None)
                forced_cards.pop(side, None)
        if cancelled or first_source or forced_sources:
            self.emit('trait_temporary_effects_ended', 'system', {
                'scheduled_count': len(cancelled),
            })

    def _reconcile_card_effect_locks(self):
        """"상대는 다음 턴까지 특수 기술의 효과를 사용할 수 없다" 같은 효과 사용 금지를 카드에 반영한다.

        ``prevent`` kind ``card_effects`` 규칙에 맞는 카드는 번호 효과(①②…)가 무효인 카드와
        똑같이 다룬다. 기능(번호 없는 문장)은 효과가 아니므로 그대로 둔다. 존을 옮겨도
        이 함수가 다시 돌아 표시를 맞추고, 규칙이 끝나면 이 규칙이 붙인 표시만 걷어 낸다.
        """
        locks = [
            item for item in self.engine_state.get('replacements') or []
            if item.get('op') == 'prevent' and item.get('kind') == 'card_effects'
        ]
        for side in PLAYER_SIDES:
            side_locks = [item for item in locks if item.get('player') in (None, side)]
            for live_cards in ((self.state.get('players') or {}).get(side, {}).get('zones') or {}).values():
                for card in live_cards:
                    if not isinstance(card, dict):
                        continue
                    locked = bool(side_locks) and any(
                        (not item.get('where') or card_matches(
                            self._printed_card_snapshot(card), item.get('where'), self.state,
                        ))
                        and not self._card_ignores_effect(card, item.get('controller'), item.get('source'))
                        for item in side_locks
                    )
                    if locked and not card.get('numbered_effects_negated'):
                        card['numbered_effects_negated'] = True
                        card['effect_lock_negated'] = True
                    elif not locked and card.pop('effect_lock_negated', None):
                        card.pop('numbered_effects_negated', None)

    def _reconcile_trait_states(self):
        self._reconcile_card_effect_locks()
        traits_negated = self._traits_negated()
        was_negated = bool(self.engine_state.get('traits_negated_active'))
        self.engine_state['traits_negated_active'] = traits_negated
        if traits_negated and not was_negated:
            self._cancel_trait_origin_effects()
        if not traits_negated:
            return
        cards = self.ruleset.get('cards') or {}
        for side in PLAYER_SIDES:
            state_keys = []
            preserved_state_keys = []
            for card in self._zone(side, 'passive'):
                definition = (
                    (cards.get(str(card.get('code') or '')) or {})
                    .get('effect_definition') or {}
                )
                state_keys.extend(definition.get('trait_state_keys') or [])
                preserved_state_keys.extend(
                    definition.get('trait_state_preserve_on_negation') or []
                )
            preserved_state_keys = set(preserved_state_keys)
            for state_key in dict.fromkeys(state_keys):
                entry = self.state['players'][side].setdefault('passive_state', {}).get(state_key) or {}
                origin = entry.get('trait_origin')
                if origin is False:
                    continue
                if origin is None and state_key in preserved_state_keys:
                    continue
                if entry.get('value'):
                    self.set_passive(side, state_key, value=False)

    def _token_vanishes_in(self, card, zone):
        """Q-AUTO-029: 토큰 카드가 리스트·루멘·사이드 밖으로 가면 소멸하는가.

        뉴 싱글처럼 패에서 기술로 취급되는 토큰(card_form이 패에서 적용)은 남는다.
        """
        if (
            zone in {'list', 'lumen', 'side'} or not isinstance(card, dict)
            or card.get('kind') != 'token' or card.get('token_supply')
        ):
            return False
        if card.get('token_key') in HAND_TECHNIQUE_TOKEN_KEYS:
            return False
        released = (self.ruleset.get('cards') or {}).get(str(card.get('code') or '')) or {}
        form = (released.get('effect_definition') or {}).get('card_form') or {}
        return 'hand' not in (form.get('active_zones') or [])

    def _apply_card_form(self, card, zone, *, definition=None):
        """Apply printed characteristics when a card enters their active zone.

        The characteristics intentionally remain on the live card after it is
        played from that zone so battle/combo resolution sees the Technique
        that was legally used.
        """
        if not isinstance(card, dict):
            return
        definition = definition if isinstance(definition, dict) else self._definition_for_card(card)
        form = definition.get('card_form') or {}
        if not isinstance(form, dict) or zone not in (form.get('active_zones') or []):
            return
        for key in ('type', 'frame', 'damage', 'pos', 'special', 'character_key', 'token_key'):
            if key in form:
                card[key] = fast_deepcopy(form[key])

    def _apply_owner_deck_rules(self, card):
        if not isinstance(card, dict) or card.get('kind') == 'character':
            return
        owner = card.get('owner')
        if owner not in PLAYER_SIDES:
            return
        player_character_id = (
            ((self.state.get('players') or {}).get(owner) or {}).get('character') or {}
        ).get('id')
        character_rules = (
            ((self.ruleset.get('characters') or {}).get(str(player_character_id)) or {})
            .get('deck_rules') or {}
        )
        player = (self.state.get('players') or {}).get(owner) or {}
        if 'deck_rules' in player:
            character_rules = player['deck_rules']
        imported = character_rules.get('other_character_cards') or {}
        released = (
            (self.ruleset.get('cards') or {}).get(str(card.get('code') or '')) or {}
        )
        original_character_id = card.get(
            'original_character_id', released.get('character_id', card.get('character_id')),
        )
        if original_character_id in {None, player_character_id}:
            return
        if original_character_id in set(imported.get('exclude_character_ids') or []):
            return
        if card.get('type', released.get('type')) not in set(imported.get('allowed_types') or []):
            return
        if imported.get('exclude_ultimate') and bool(card.get('ultimate', released.get('ultimate'))):
            return
        card['original_character_id'] = original_character_id
        if imported.get('treat_as_own_character'):
            card['character_id'] = player_character_id
            owner_character = (
                (self.ruleset.get('characters') or {}).get(str(player_character_id)) or {}
            )
            if owner_character.get('key'):
                card['character_key'] = owner_character['key']
        if imported.get('negate_effects'):
            # 번호가 붙은 효과(①②…)만 무효로 한다. 번호 없는 기능
            # ("상대는 이 기술을 방어할 수 없다" 등)은 그대로 적용한다.
            card['numbered_effects_negated'] = True
        if imported.get('break_after_use'):
            card['break_after_use'] = True

    @staticmethod
    def _public_action_card(card):
        return {
            key: card.get(key)
            for key in (
                'instance_id', 'card_id', 'code', 'name', 'type', 'frame',
                'damage', 'pos', 'special', 'img', 'img_sm',
            )
        }

    @staticmethod
    def _private_action_card(card):
        return AutomaticGameEngine._public_action_card(card)

    def _legal_ready_card(self, card, *, ignore_cost=False):
        if is_passive_card(card) or _is_special(card) or not (_is_attack(card) or _is_defense(card)):
            return False
        owner = card.get('owner')
        if not self._card_use_allowed(card, owner, 'ready', ignore_cost=ignore_cost):
            return False
        return not self._rule_blocked('ready', owner, card)

    def _play_cost_context(self, card, owner, use_context, cost=None):
        return {
            'controller': owner, 'opponent': opponent(owner),
            'source_card': card, 'source_card_instance_id': card.get('instance_id'),
            'use_context': use_context,
            # 번호 없는 "~하지 않으면 사용할 수 없다"는 효과가 아니라 사용 조건이다(Q&A 222·526).
            # 나의 영혼은 성녀를 위해로 트리니티를 버려도 "리타 기술의 효과로" 버린 것이 아니다.
            'usage_condition': not (cost or {}).get('numbered_effect'),
        }

    def _combo_origin_zone(self, combo, card, zone):
        """함께 제시해 먼저 배틀 존에 놓인 콤보 카드는 원래 있던 존으로 판정한다.

        드리프트 컨버전처럼 "패에서 이을 수 있다" 같은 존 조건이, 함께 제시된 2번째 카드를
        배틀 존의 카드로 보고 불법 처리해 콤보가 중단되던 문제를 막는다.
        """
        if zone != 'battle':
            return zone
        presented = ((combo or self.engine_state.get('combo') or {}).get('presented_from') or {})
        return presented.get((card or {}).get('instance_id')) or zone

    def _annotate_combo_hand_cost(self, role, actions):
        """콤보 행동에 ``hand_after``(쓰고 나서 남는 패 장수)와 ``skips_get``(이번 턴 겟을 건너뜀)을 붙인다.

        키스 슈타이너는 리스트에서 콤보로 쓰면 패 2장을 버리고 이번 겟을 건너뛴다. 패가 0장이 된 채
        겟도 없으면 다음 턴부터 레디할 카드가 없어 무응답이 쌓이고(무응답도 겟을 건너뜀) 실격한다.
        AI(``ai._avoid_empty_hand``)가 이 정보를 본다. 화면은 쓰지 않는다.
        """
        hand_ids = {card.get('instance_id') for card in self._zone(role, 'hand')}
        already = bool((self.engine_state.get('skip_get') or {}).get(role))
        for action in actions:
            kind = action.get('type')
            payload = action.get('payload') or {}
            if kind == 'select_combo_followup':
                payload = payload.get('proposal') or {}
            elif kind not in {'play_combo_card', 'play_combo_pair', 'play_combo_sequence'}:
                continue
            ids = list(payload.get('card_instance_ids') or ([payload['card_instance_id']] if payload.get('card_instance_id') else []))
            zones = list(payload.get('source_zones') or [payload.get('source_zone')] * len(ids))
            remaining = len(hand_ids - set(ids))
            skips = already
            for instance_id, zone in zip(ids, zones):
                card = self._find_card(instance_id)
                if not card:
                    continue
                definition = self._definition_for_card(card) or {}
                for cost in definition.get('play_costs') or []:
                    if cost.get('use_contexts') and 'combo' not in cost['use_contexts']:
                        continue
                    if cost.get('source_zones') and zone not in cost['source_zones']:
                        continue
                    selector = cost.get('selector') or {}
                    if cost.get('operation') in {'discard', 'move_card'} and 'hand' in (selector.get('zones') or []):
                        remaining -= int(_number(selector.get('min'), 1))
                for rule in definition.get('combo_rules') or []:
                    if rule.get('skip_get_on_use') and (not rule.get('allow_zones') or zone in rule['allow_zones']):
                        skips = True
                for ability in definition.get('abilities') or []:
                    if not any(effect.get('op') == 'skip_get' for effect in ability.get('effects') or []):
                        continue
                    if (ability.get('trigger') or {}).get('event') not in {'combo', 'use'}:
                        continue
                    condition = ability.get('condition') or {}
                    if condition.get('left') == 'context.source_from_zone' and condition.get('right') != zone:
                        continue
                    skips = True
            action['hand_after'] = max(0, remaining)
            action['skips_get'] = skips
        return actions

    def _applicable_play_costs(self, card, use_context, *, original_speed=False):
        definition = self._definition_for_card(card)
        _owner, source_zone, _index, _live_card = self._find_location(
            card.get('instance_id'),
        )
        if source_zone == 'battle':
            # 함께 제시해 먼저 배틀 존에 놓인 콤보 카드는 원래 있던 존 기준으로
            # 비용을 판정한다(예: 키스 슈타이너의 리스트 사용 비용).
            presented_from = (
                (self.engine_state.get('combo') or {}).get('presented_from') or {}
            ).get(card.get('instance_id'))
            if presented_from:
                source_zone = presented_from
        return [
            cost for cost in definition.get('play_costs') or []
            if not (
                cost.get('numbered_effect')
                and card.get('numbered_effects_negated')
            )
            and (
                not cost.get('use_contexts')
                or use_context in (cost.get('use_contexts') or [])
            )
            and (
                not cost.get('source_zones')
                or source_zone in (cost.get('source_zones') or [])
            )
            and not (original_speed and cost.get('fixed_speed_only'))
        ]

    @staticmethod
    def _play_cost_selector(cost):
        cost = cost or {}
        selector = {
            **fast_deepcopy(cost.get('selector') or {}),
            'as_operation': cost.get('operation'),
        }
        if cost.get('operation') == 'move_card':
            selector['to_zone'] = cost.get('to_zone')
        return selector

    def _pay_play_cost_item(self, instance_id, cost, owner, context):
        operation = (cost or {}).get('operation')
        source_id = (context or {}).get('source_card_instance_id')
        if operation == 'discard':
            return self.discard_card(
                instance_id, effect_controller=owner,
                effect_source=source_id,
                usage_condition=bool((context or {}).get('usage_condition')),
            ) is not None
        if operation == 'delete_token':
            existed = self._find_card(instance_id) is not None
            self.delete_token(instance_id)
            return existed and self._find_card(instance_id) is None
        if operation == 'move_card':
            return self.move_card(
                instance_id, cost.get('to_zone'), reason='play_cost',
                effect_controller=owner, effect_source=source_id,
                allow_special_destination=bool(
                    (cost.get('selector') or {}).get(
                        'allow_special_destination', False,
                    )
                ),
            ) is not None
        return False

    def _play_costs_affordable(self, card, owner, use_context, *, original_speed=False):
        for cost in self._applicable_play_costs(
            card, use_context, original_speed=original_speed,
        ):
            if cost.get('best_effort'):
                # "그 경우 패 2장을 버린다"처럼 가능한 만큼만 지불하는 비용은 사용을 막지 않는다.
                continue
            selector = self._play_cost_selector(cost)
            minimum = _number(selector.get('min'), 1)
            context = self._play_cost_context(card, owner, use_context, cost)
            if len(self.selector_options(selector, context)) < minimum:
                return False
        return True

    def _interchangeable_token_ids(self, options, count):
        """후보가 모두 같은 개수 표시 토큰(거미·단검)이면 앞에서 count장의 id, 아니면 None.

        개수로만 보여 주는 토큰은 어느 것을 골라도 결과가 같다. 사이드 덱 쪽은
        생성 대기분(token_supply)일 때만 해당한다.
        """
        if count <= 0 or len(options) < count:
            return None
        signature = None
        ids = []
        for option in options:
            option_id = str((option or {}).get('id') or '')
            owner, zone, _index, card = self._find_location(option_id)
            if not card or card.get('token_key') not in PLAYER_STATE_TOKEN_KEYS:
                return None
            if zone != 'lumen' and not card.get('token_supply'):
                return None
            current = (owner, zone, card.get('token_key'), card.get('code'))
            if signature is None:
                signature = current
            elif current != signature:
                return None
            ids.append(option_id)
        return ids[:count]

    def _begin_play_cost(self, owner, card, use_context, play):
        costs = [
            cost for cost in self._applicable_play_costs(
                card, use_context,
                original_speed=bool((play or {}).get('original_speed')),
            )
            if cost.get('payment_timing', 'before_play') == 'before_play'
        ]
        if not costs:
            return False
        cost = costs[0]
        selector = self._play_cost_selector(cost)
        context = self._play_cost_context(card, owner, use_context, cost)
        options = self.selector_options(selector, context)
        minimum = _number(selector.get('min'), 1)
        maximum = _number(selector.get('max'), minimum)
        if cost.get('best_effort'):
            minimum = min(minimum, len(options))
            maximum = min(maximum, len(options))
            if not options:
                return False
        if len(options) < minimum:
            raise IllegalAction('카드 사용 비용을 지불할 수 없습니다.')
        self.create_decision(
            owner=owner, kind='play_cost', prompt='카드 사용 비용을 지불할 대상을 선택하세요.',
            options=options, minimum=minimum, maximum=maximum, default=[],
            continuation={
                'type': 'play_cost', 'cost': fast_deepcopy(cost),
                'play': fast_deepcopy(play),
                'context': fast_deepcopy(context),
            },
        )
        return True

    def _offer_next_battle_reveal_play_cost(self, pipeline):
        entries = pipeline.get('battle_reveal_play_cost_entries')
        if entries is None:
            entries = []
            battle = self.engine_state.get('battle') or {}
            for side in self._priority_order():
                card = (battle.get(side) or {}).get('card') or {}
                for cost in self._applicable_play_costs(card, 'ready'):
                    if cost.get('payment_timing') == 'battle_reveal':
                        entries.append({
                            'side': side, 'cost': fast_deepcopy(cost),
                        })
            pipeline['battle_reveal_play_cost_entries'] = entries
            pipeline['battle_reveal_play_cost_index'] = 0
        while _number(
            pipeline.get('battle_reveal_play_cost_index')
        ) < len(entries):
            index = _number(pipeline.get('battle_reveal_play_cost_index'))
            pipeline['battle_reveal_play_cost_index'] = index + 1
            entry = entries[index]
            side = entry.get('side')
            cost = entry.get('cost') or {}
            card = (
                (self.engine_state.get('battle') or {}).get(side) or {}
            ).get('card') or {}
            context = self._play_cost_context(card, side, 'ready', cost)
            selector = self._play_cost_selector(cost)
            options = self.selector_options(selector, context)
            minimum = _number(resolve_value(
                selector.get('min', 1), self.state, context,
            ), 1)
            maximum = _number(resolve_value(
                selector.get('max', minimum), self.state, context,
            ), minimum)
            if len(options) < minimum:
                live_source = self._find_card(card.get('instance_id'))
                for source in (live_source, card):
                    if isinstance(source, dict):
                        source['technique_invalidated'] = True
                self.emit('play_cost_unavailable', side, {
                    'card_instance_id': card.get('instance_id'),
                    'operation': cost.get('operation'),
                    'minimum': minimum, 'candidate_count': len(options),
                    'payment_timing': 'battle_reveal',
                })
                continue
            self.create_decision(
                owner=side, kind='play_cost',
                prompt='공개된 기술의 사용 조건으로 버릴 카드를 선택하세요.',
                options=options, minimum=minimum, maximum=maximum,
                default=[],
                continuation={
                    'type': 'battle_reveal_play_cost',
                    'side': side, 'cost': fast_deepcopy(cost),
                    'context': fast_deepcopy(context),
                },
            )
            return True
        return False

    def _card_use_allowed(
        self, card, owner, use_context, *, ignore_cost=False, original_speed=False,
    ):
        if is_passive_card(card):
            return False
        if isinstance(card, dict) and (card.get('kind') == 'token' or card.get('token_key') in HAND_TECHNIQUE_TOKEN_KEYS):
            # Q-AUTO-033: 패의 뉴 싱글 토큰은 기술로 취급되지만 적법한 카드가 아니라 레디하면 대응 없음이
            # 된다. 대응 없음은 비매너이므로 레디·캐치·콤보로 내지 못하게 한다.
            return False
        definition = self._definition_for_card(card)
        context = {
            'controller': owner, 'opponent': opponent(owner),
            'controller_hp': self.state['players'][owner].get('hp'),
            'controller_fp': self.state['players'][owner].get('fp'),
            'opponent_hp': self.state['players'][opponent(owner)].get('hp'),
            'opponent_fp': self.state['players'][opponent(owner)].get('fp'),
            'source_card': card, 'source_card_instance_id': card.get('instance_id'),
            'use_context': use_context,
        }
        if definition.get('play_condition') is not None and not condition_matches(definition['play_condition'], self.state, context):
            return False
        limit = definition.get('play_limit') or {}
        if limit:
            scope = str(limit.get('scope') or 'game')
            key = str(limit.get('key') or f'card:{card.get("code") or ""}')
            used = (
                self.engine_state.setdefault('usage', {})
                .setdefault(scope, {})
                .setdefault(owner, {})
                .get(key, 0)
            )
            if int(used or 0) >= int(limit.get('max', 1)):
                return False
        if not ignore_cost and not self._play_costs_affordable(
            card, owner, use_context, original_speed=original_speed,
        ):
            return False
        return not self._rule_blocked('use_card', owner, card, use_context=use_context)

    def _project_card_for_use(self, card, owner, use_context):
        """Project source-card continuous changes after entering Battle.

        Combo and Catch legality is calculated while the candidate still sits
        in Hand/List, but a Battle-only continuous effect applies immediately
        after that card is used.  Project only the candidate's own source-card
        stat/judgment changes here; global modifiers remain layered by
        ``card_stat`` in their normal order.
        """
        projected = fast_deepcopy(card or {})
        if (
            not projected or owner not in PLAYER_SIDES
            or use_context not in {'ready', 'combo', 'catch'}
        ):
            return projected
        _found_owner, current_zone, _index, _live = self._find_location(
            projected.get('instance_id'),
        )
        definition = self._definition_for_card(projected)
        context = {
            'controller': owner, 'opponent': opponent(owner),
            'controller_hp': self.state['players'][owner].get('hp'),
            'controller_fp': self.state['players'][owner].get('fp'),
            'opponent_hp': self.state['players'][opponent(owner)].get('hp'),
            'opponent_fp': self.state['players'][opponent(owner)].get('fp'),
            'source_card': projected,
            'source_card_instance_id': projected.get('instance_id'),
            'source_zone': 'battle', 'use_context': use_context,
            'opponent_card': fast_deepcopy(
                ((self.engine_state.get('battle') or {}).get(
                    opponent(owner),
                ) or {}).get('card')
            ),
        }
        for ability in definition.get('abilities') or []:
            active_zones = ability.get('active_zones')
            if (
                ability.get('mode') != 'continuous'
                or not active_zones
                or 'battle' not in active_zones
                or current_zone in active_zones
                or (
                    projected.get('numbered_effects_negated')
                    and ability.get('kind') == 'effect'
                )
                or not condition_matches(
                    ability.get('condition'), self.state, context,
                )
            ):
                continue
            for effect in ability.get('effects') or []:
                raw_player = effect.get('player', {'controller': True})
                target = resolve_value(raw_player, self.state, context)
                if (
                    target != owner
                    or effect.get('scope', 'source_card') != 'source_card'
                ):
                    continue
                op = effect.get('op')
                if op == 'modify_stat':
                    stat = str(effect.get('stat') or '')
                    if stat not in {'frame', 'damage'}:
                        continue
                    amount = _number(resolve_value(
                        effect.get('amount', 0), self.state, context,
                    ))
                    if self._card_ignores_effect(
                        projected, owner, projected.get('instance_id'),
                        zone=current_zone, operation='modify_stat',
                        stat=stat, amount=amount,
                    ):
                        continue
                    projected[stat] = _number(projected.get(stat)) + amount
                elif op == 'modify_judgment':
                    field = str(effect.get('field') or '')
                    if field not in {
                        'hit', 'counter', 'guard', 'pos', 'special',
                        'g_top', 'g_mid', 'g_bot',
                    }:
                        continue
                    if self._card_ignores_effect(
                        projected, owner, projected.get('instance_id'),
                        zone=current_zone, operation='modify_judgment',
                    ):
                        continue
                    value = str(effect.get('value') or '')
                    mode = effect.get('mode') or 'replace'
                    if mode == 'clear':
                        projected[field] = ''
                    elif mode == 'append' and projected.get(field):
                        values = [
                            item.strip() for item in str(
                                projected.get(field),
                            ).replace('•', '·').split('·') if item.strip()
                        ]
                        if value not in values:
                            values.append(value)
                        projected[field] = ' · '.join(values)
                    else:
                        projected[field] = value
        return projected

    def _card_ignores_effect(
        self, card, effect_controller=None, effect_source=None, *, zone=None,
        effect_source_code=None, operation=None, stat=None, amount=None,
        to_zone=None,
    ):
        """Return whether a card-level effect is blocked by printed immunity.

        Core game movement does not supply an effect controller and is never
        blocked here.  A card's own effects likewise remain applicable.
        """
        if not isinstance(card, dict) or effect_controller not in PLAYER_SIDES:
            return False
        instance_id = card.get('instance_id')
        if effect_source and effect_source == instance_id:
            return False
        owner = card.get('owner')
        definition = self._definition_for_card(card)
        printed = definition.get('effect_immunity') or {}
        immunities = []
        if isinstance(printed, dict) and not (
            printed.get('numbered_effect')
            and card.get('numbered_effects_negated')
        ):
            immunities.append(printed)
        immunities.extend(
            rule for rule in self.engine_state.get('replacements') or []
            if rule.get('op') == 'grant_effect_immunity'
            and (not rule.get('player') or rule.get('player') == owner)
            and (
                not rule.get('where')
                or card_matches(card, rule.get('where'), self.state, {})
            )
        )
        for immunity in immunities:
            active_zones = immunity.get('active_zones') or []
            if active_zones:
                if zone is None:
                    _side, zone, _index, _live = self._find_location(instance_id)
                if zone not in active_zones:
                    continue
            if immunity.get('operations') and operation not in immunity.get('operations'):
                continue
            if immunity.get('to_zones') and to_zone not in immunity.get('to_zones'):
                continue
            if immunity.get('stats') and stat not in immunity.get('stats'):
                continue
            directions = set(immunity.get('directions') or [])
            if directions:
                direction = 'decrease' if _number(amount) < 0 else 'increase'
                if direction not in directions:
                    continue
            scope = immunity.get('scope')
            if scope == 'opponent':
                if owner in PLAYER_SIDES and effect_controller != owner:
                    return True
                continue
            if scope == 'other_cards':
                if effect_source and effect_source != instance_id:
                    return True
                continue
            if scope == 'source_codes':
                source_code = effect_source_code
                if not source_code and effect_source:
                    source_card = self._find_card(effect_source)
                    source_code = (source_card or {}).get('code')
                if source_code in set(immunity.get('source_codes') or []):
                    return True
        return False

    @contextmanager
    def _without_current_combo_use(self, instance_id):
        """콤보 처리 중인 카드의 이번 사용 기록을 잠시 빼고 계산한다."""
        history = self.engine_state.get('card_use_history') or []
        index = next((
            position for position in range(len(history) - 1, -1, -1)
            if history[position].get('instance_id') == instance_id
            and history[position].get('use_context') == 'combo'
        ), None)
        entry = history.pop(index) if index is not None else None
        try:
            yield
        finally:
            if entry is not None:
                history.insert(index, entry)

    def _mark_card_used(self, card, owner, use_context='ready'):
        self.engine_state.setdefault('card_use_history', []).append({
            'turn': _number(self.state.get('turn'), 1),
            'player': owner, 'use_context': use_context,
            'instance_id': card.get('instance_id'),
            'card': fast_deepcopy(card),
        })
        definition = self._definition_for_card(card)
        limit = definition.get('play_limit') or {}
        if not limit:
            return
        scope = str(limit.get('scope') or 'game')
        key = str(limit.get('key') or f'card:{card.get("code") or ""}')
        usage = self.engine_state.setdefault('usage', {}).setdefault(scope, {}).setdefault(owner, {})
        usage[key] = int(usage.get(key) or 0) + 1
        self.emit('card_usage_recorded', owner, {
            'card_instance_id': card.get('instance_id'), 'key': key,
            'scope': scope, 'count': usage[key],
        })

    def _rule_blocked(
        self, kind, side, card=None, against_card=None, *, zone=None,
        effect_controller=None, direct_controller=None, use_context=None,
    ):
        return self._rule_blocking_replacement(
            kind, side, card, against_card, zone=zone,
            effect_controller=effect_controller,
            direct_controller=direct_controller,
            use_context=use_context,
        ) is not None

    def _rule_blocking_replacement(
        self, kind, side, card=None, against_card=None, *, zone=None,
        effect_controller=None, direct_controller=None, use_context=None,
    ):
        """The prevent/negate replacement that blocks this rule action, if any."""
        for replacement in self.engine_state.get('replacements') or []:
            if replacement.get('op') not in {'prevent', 'negate'}:
                continue
            if replacement.get('kind', replacement.get('target')) != kind:
                continue
            # 세이프티 디스턴스: "추가로 카드를 사용할 수 없다"는 레디에는 적용하지 않는다
            # (운영진 재정). 엔드리스 발라레로 레디 페이즈를 다시 진행하면 레디할 수 있다.
            if use_context and use_context in (
                replacement.get('except_use_contexts') or []
            ):
                continue
            player = replacement.get('player')
            if player and player != side:
                continue
            if replacement.get('controller_only'):
                cause_controller = (
                    direct_controller
                    if direct_controller in PLAYER_SIDES else effect_controller
                )
                if cause_controller != replacement.get('controller'):
                    continue
            target_zones = replacement.get('target_zones')
            if target_zones is not None and zone not in target_zones:
                continue
            if replacement.get('scope') == 'source_card':
                source_id = replacement.get('source')
                scoped_card = (
                    card
                    if side == replacement.get('controller')
                    else against_card
                ) or {}
                if (
                    not source_id
                    or scoped_card.get('instance_id') != source_id
                ):
                    continue
            if replacement.get('where') and not card_matches(card, replacement.get('where')):
                continue
            if replacement.get('against_where') and not card_matches(against_card, replacement.get('against_where')):
                continue
            if self._card_ignores_effect(
                card, replacement.get('controller'), replacement.get('source'),
            ):
                continue
            context = {
                'controller': replacement.get('controller'),
                'opponent': opponent(replacement.get('controller')) if replacement.get('controller') in PLAYER_SIDES else None,
                'player': side,
                'source_card': card,
                'opponent_card': self._judged_card_view(against_card),
                'rule_kind': kind,
            }
            if not condition_matches(replacement.get('condition'), self.state, context):
                continue
            return replacement
        return None

    def _judged_card_view(self, card):
        """판정 제한 조건이 읽는 상대 기술. 속도는 효과로 바뀐 값(FP 제외)이다.

        「N속도 이하 기술만 회피한다」(신출귀몰 등)는 인쇄 속도가 아니라 판정 때의
        속도를 본다. 특수 판정·방어 규칙·방어 비용과 같은 기준이다(페인 프리즌이
        8 빨라져 5속도가 되면 10속도 이하로 보고 회피한다).
        """
        owner = (card or {}).get('owner')
        if not isinstance(card, dict) or owner not in PLAYER_SIDES:
            return card
        if card.get('frame') in (None, ''):
            return card
        speed = self.card_stat(card, 'frame', owner, include_fp=False)
        if speed == card.get('frame'):
            return card
        return {**card, 'frame': speed}

    _UNAVAILABLE_OPERATION_LABELS = {
        'break_card': '브레이크할', 'move_card': '옮길', 'discard': '버릴',
    }

    def selector_unavailable_reason(self, selector, context=None):
        """Why a ``selector_available`` cannot be met (shown on disabled options)."""
        selector = selector or {}
        context = context or {}
        minimum = _number(resolve_value(selector.get('min', 1), self.state, context), 1)
        operation = selector.get('as_operation')
        verb = self._UNAVAILABLE_OPERATION_LABELS.get(operation)
        if verb and not selector.get('include_operation_blocked'):
            unblocked = {**selector, 'include_operation_blocked': True}
            candidates = self.selector_options(unblocked, context)
            if len(candidates) >= minimum:
                controller = context.get('controller')
                rule_kind = {'break_card': 'break'}.get(operation)
                sources = []
                for option in candidates:
                    card = self._find_card(option.get('id')) or {}
                    replacement = (
                        self._rule_blocking_replacement(
                            rule_kind, card.get('owner') or option.get('owner'), card,
                            zone=option.get('zone'), effect_controller=controller,
                        )
                        if rule_kind else None
                    )
                    source = self._find_card(replacement.get('source')) if replacement else None
                    name = (source or {}).get('name')
                    if name and name not in sources:
                        sources.append(name)
                if sources:
                    names = ', '.join(f'「{name}」' for name in sources)
                    return f'{names} 효과로 {verb} 수 없습니다.'
                return f'효과로 {verb} 수 없는 카드뿐입니다.'
        available = len(self.selector_options(selector, context))
        if available <= 0:
            return '조건에 맞는 카드가 없습니다.'
        return f'조건에 맞는 카드가 부족합니다({available}/{minimum}).'

    def _priority_order(self):
        priority = self.state.get('priority_player')
        return [priority, opponent(priority)]

    def _recalculate_priority(self):
        scores = {
            side: (
                _number(self.state['players'][side].get('fp')),
                _number(self.state['players'][side].get('hp')),
                len(self._zone(side, 'hand')),
            )
            for side in PLAYER_SIDES
        }
        if scores['p1'] > scores['p2']:
            self.state['priority_player'] = 'p1'
        elif scores['p2'] > scores['p1']:
            self.state['priority_player'] = 'p2'
        self.emit('priority_calculated', 'system', {'scores': scores, 'priority_player': self.state['priority_player']})
        return self.state['priority_player']

    def _phase_skipped(self, phase):
        skip = self.engine_state.get('skip_phases') or {}
        if phase in PER_PLAYER_SKIP_PHASES and not all(
            (skip.get(side) or {}).get(phase) for side in PLAYER_SIDES
        ):
            # '자신의 리커버리 페이즈를 스킵'은 그 플레이어의 처리만 건너뛴다(Q-AUTO-022).
            # 두 플레이어 모두 스킵할 때만 페이즈 자체를 건너뛴다.
            return False
        skipped = False
        for side in PLAYER_SIDES:
            if (skip.get(side) or {}).pop(phase, False):
                skipped = True
        return skipped

    def _consume_phase_skip_players(self, phase):
        skip = self.engine_state.get('skip_phases') or {}
        skipped = []
        for side in PLAYER_SIDES:
            if (skip.get(side) or {}).pop(phase, False):
                skipped.append(side)
        return skipped

    def _enforce_list_limit(self, side):
        cards = self._zone(side, 'list')
        while len(cards) > 14:
            overflow = cards[-1]
            instance_id = overflow.get('instance_id')
            # Direct move avoids recursive limit checks.
            cards.pop()
            overflow['face_up'] = True
            self._zone(side, 'break').append(overflow)
            self.emit('card_broken', side, {
                'card_instance_id': instance_id,
                'card_id': overflow.get('card_id'),
                'card_code': overflow.get('code'),
                'card_label': overflow.get('name') or overflow.get('code') or '카드',
                'reason': 'list_limit',
            })
            self._fire('card_broken', {
                'controller': side, 'source_card_instance_id': instance_id,
                'source_card': fast_deepcopy(overflow), 'reason': 'list_limit',
            })
            # Q&A #232: a card broken because the list was already full does
            # not create the normal side-deck replenishment opportunity.

    def _current_hand_limit(self, side):
        if side not in PLAYER_SIDES:
            return None
        player = self.state['players'][side]
        character = player.get('character') or {}
        table = {}
        for threshold, limit in (character.get('hand_table') or {}).items():
            try:
                table[int(threshold)] = int(limit)
            except (TypeError, ValueError):
                continue
        if table:
            hp = _number(player.get('hp'))
            base = next(
                (
                    table[threshold] for threshold in sorted(table)
                    if hp <= threshold
                ),
                table[max(table)],
            )
            bonus = 0
            for card in self._zone(side, 'lumen'):
                if card.get('effects_negated'):
                    continue
                definition = self._definition_for_card(card)
                bonus += max(0, _number(
                    definition.get('hand_limit_bonus'),
                ))
            return max(0, base + bonus)
        fallback = character.get('hand_limit')
        if fallback is None:
            return None
        return max(0, _number(fallback))

    def _queue_hand_limit_adjustment(
        self, side, *, defer_during_battle=True,
    ):
        limit = self._current_hand_limit(side)
        if limit is None or len(self._zone(side, 'hand')) <= limit:
            return False
        if defer_during_battle and self.state.get('phase') == 'battle':
            deferred = self.engine_state.setdefault(
                'deferred_hand_adjustments', [],
            )
            if side not in deferred:
                deferred.append(side)
            return True
        queue = self.engine_state.setdefault('hand_adjustment_queue', [])
        if side not in queue:
            queue.append(side)
        return True

    def _start_hand_limit_adjustment(self, side):
        limit = self._current_hand_limit(side)
        if limit is None:
            return False
        hand = list(self._zone(side, 'hand'))
        excess = max(0, len(hand) - limit)
        if not excess:
            return False
        options = [
            {
                'id': card.get('instance_id'),
                'label': card.get('name') or '패의 카드',
                'owner': side, 'zone': 'hand',
            }
            for card in hand if card.get('instance_id')
        ]
        options.sort(key=lambda item: str(item.get('id')))
        self.create_decision(
            owner=side, kind='hand_limit_discard',
            prompt=(
                f'패 매수 상한 {limit}장을 맞추기 위해 '
                f'{excess}장을 버리세요.'
            ),
            options=options, minimum=excess, maximum=excess,
            default=[item['id'] for item in options[:excess]],
            continuation={'type': 'hand_limit_discard', 'player': side},
        )
        return True

    def _resolve_hand_limit_discard(self, side, selected):
        limit = self._current_hand_limit(side)
        if side not in PLAYER_SIDES or limit is None:
            raise IllegalAction('패 매수 상한을 확인할 수 없습니다.')
        excess = max(0, len(self._zone(side, 'hand')) - limit)
        selected = list(selected or [])
        if len(selected) != excess or any(
            not self._find_card(instance_id, owner=side, zone='hand')
            for instance_id in selected
        ):
            raise IllegalAction('패 매수 상한 조정 대상이 올바르지 않습니다.')
        for instance_id in selected:
            self.discard_card(instance_id)
        self.emit('hand_limit_adjusted', side, {
            'discarded_card_instance_ids': selected,
            'hand_limit': limit,
            'hand_count': len(self._zone(side, 'hand')),
        }, visibility='private')
        self._queue_hand_limit_adjustment(
            side, defer_during_battle=False,
        )

    def _expire_modifiers(self, duration):
        self._expire_temporary_judgments(duration)

        def expired(item):
            if duration == 'turn' and item.get('duration') == 'next_turn':
                return _number(self.state.get('turn'), 1) > _number(
                    item.get('expires_turn'), self.state.get('turn'),
                )
            return item.get('duration') == duration

        self.engine_state['modifiers'] = [
            item for item in self.engine_state.get('modifiers') or []
            if not expired(item)
        ]
        self.engine_state['replacements'] = [
            item for item in self.engine_state.get('replacements') or []
            if not expired(item)
        ]
        self.engine_state['counter_gain_limits'] = [
            item for item in self.engine_state.get('counter_gain_limits') or []
            if item.get('duration') != duration
        ]
        active_scheduled = []
        for item in self.engine_state.get('scheduled') or []:
            if item.get('duration') == duration:
                self.emit('scheduled_effect_expired', (item.get('context') or {}).get('controller'), {
                    'event': (item.get('when') or {}).get('event'), 'duration': duration,
                })
            else:
                active_scheduled.append(item)
        self.engine_state['scheduled'] = active_scheduled
        shields = self.engine_state.setdefault('shields', {})
        for side in PLAYER_SIDES:
            active = []
            for shield in shields.setdefault(side, []):
                if shield.get('duration') == duration:
                    self.emit('shield_expired', side, {
                        'shield_id': shield.get('id'), 'amount': _number(shield.get('amount')),
                        'duration': duration,
                    })
                else:
                    active.append(shield)
            shields[side] = active
        self._reconcile_card_effect_locks()

    def _reset_usage(self, scope):
        self.engine_state.setdefault('usage', {}).pop(scope, None)
        self.engine_state.setdefault('effect_damage_counts', {}).pop(scope, None)

    def _replacement_value(self, kind, side, value):
        result = value
        remaining = []
        applied = False
        replacements = list(self.engine_state.get('replacements') or [])
        replacements.sort(key=lambda item: (
            0 if item.get('op') in {'prevent', 'negate'}
            else 1 if item.get('op') == 'replace'
            else 2
        ))
        for item in replacements:
            applies = item.get('kind', item.get('target')) in {kind, None}
            player = item.get('player')
            if player and player != side:
                applies = False
            if applies and item.get('op') == 'modify_damage':
                result = max(0, _number(result) + _number(item.get('amount')))
                uses_left = item.get('remaining_uses')
                if uses_left is not None:
                    uses_left = max(0, _number(uses_left) - 1)
                    item['remaining_uses'] = uses_left
                if (
                    item.get('duration') not in {'event', None}
                    and (uses_left is None or uses_left > 0)
                ):
                    remaining.append(item)
                continue
            if applies and not applied:
                if item.get('op') in {'prevent', 'negate'}:
                    result = 0
                elif item.get('op') == 'replace':
                    result = _number(item.get('amount'), result)
                applied = True
                uses_left = item.get('remaining_uses')
                if uses_left is not None:
                    uses_left = max(0, _number(uses_left) - 1)
                    item['remaining_uses'] = uses_left
                if (
                    item.get('duration') not in {'event', None}
                    and (uses_left is None or uses_left > 0)
                ):
                    remaining.append(item)
            elif applies:
                if item.get('duration') == 'continuous':
                    remaining.append(item)
            else:
                remaining.append(item)
        self.engine_state['replacements'] = remaining
        return result

    def _check_victory(self):
        if self.engine_state.get('status') != 'running' or self.engine_state.get('suspend_victory_check'):
            return
        if self.engine_state.get('sudden_death_pending') or self.engine_state.get('sudden_death_setup'):
            return
        dead = [side for side in PLAYER_SIDES if self.state['players'][side]['hp'] <= 0]
        if self.engine_state.get('sudden_death'):
            if len(dead) == 1:
                self._finish(opponent(dead[0]), 'hp_zero')
            elif len(dead) == 2:
                self._finish(None, 'sudden_death_simultaneous_zero_draw')
            return
        if len(dead) == 1:
            self._finish(opponent(dead[0]), 'hp_zero')
        elif len(dead) == 2:
            self._request_sudden_death()

    def _request_sudden_death(self):
        """서든 데스를 예약한다. 처리 중이던 효과를 빠져나온 뒤 ``_continue_steps``가 연다.

        여기서 바로 판을 새로 짜면, 처리 중이던 효과의 나머지가 새 게임에 적용된다.
        """
        engine = self.engine_state
        engine['sudden_death_pending'] = True
        engine['pending_decision'] = None
        engine['resolution_queue'] = []
        engine['resolution_order_groups'] = {}
        engine['deferred_effects'] = []
        engine['domain_queue'] = []

    def _open_sudden_death(self):
        if not self.sudden_death_by_players:
            self._start_sudden_death()
            return
        # 플레이어가 준비 화면에서 패·리스트·사이드 덱을 다시 고를 때까지 멈춘다.
        # 준비가 끝나면 서버가 ``begin_sudden_death``를 부른다.
        self._request_sudden_death()
        engine = self.engine_state
        engine.pop('sudden_death_pending', None)
        engine['sudden_death_setup'] = True
        engine['step'] = 'sudden_death_setup'
        engine['pipeline'] = None
        engine['rewind_request'] = None
        engine['hand_adjustment_queue'] = []
        engine['deferred_hand_adjustments'] = []
        engine.pop('break_replenishment_queue', None)
        engine.pop('catch_chain', None)
        engine['clock'] = None
        self.emit('sudden_death_setup_started', 'system', {})

    def _start_sudden_death(self):
        """준비 화면 없이 시작한다: 시작 패·리스트·사이드를 엔진이 나눈다."""
        self.begin_sudden_death({side: self._dealt_sudden_death_player(side) for side in PLAYER_SIDES})

    def _dealt_sudden_death_player(self, side):
        engine = self.engine_state
        player = self.state['players'][side]
        player['passive_state'] = fast_deepcopy(
            (engine.get('initial_passive_states') or {}).get(side) or {}
        )
        pool = []
        for zone in ('hand', 'list', 'side', 'break', 'battle', 'lumen', 'ultimate'):
            # 효과로 생긴 토큰(생성 대기분 포함)은 덱의 카드가 아니다.
            pool.extend(
                card for card in player['zones'][zone]
                if not card.get('token_supply') and card.get('kind') != 'token'
            )
            player['zones'][zone] = []
        for card in pool:
            for transient in (
                'attached_to', 'attachment_expires', 'return_to_hand_on_attachment_expiry',
                'set_order', 'move_to_hand_blocked_until', 'publicly_known',
                'hide_after_get', 'hide_after_battle',
            ):
                card.pop(transient, None)
        ultimates = [card for card in pool if card.get('ultimate')]
        specials = [card for card in pool if _is_special(card) and not card.get('ultimate')]
        normal = [
            card for card in pool
            if not _is_special(card) and not card.get('ultimate') and not card.get('virtual')
        ]
        rng = random.Random(f'{self.seed}:sudden-death:{side}:{engine.get("random_counter", 0)}')
        rng.shuffle(normal)
        raw_hand_table = (player.get('character') or {}).get('hand_table') or {}
        hand_table = {}
        for threshold, limit in raw_hand_table.items():
            try:
                hand_table[int(threshold)] = int(limit)
            except (TypeError, ValueError):
                continue
        hand_limit = 5
        if hand_table:
            hand_limit = next(
                (hand_table[threshold] for threshold in sorted(hand_table) if SUDDEN_DEATH_HP <= threshold),
                hand_table[max(hand_table)],
            )
        # 사이드 덱은 보통 준비와 같은 장수로 두므로(20장 덱이면 6장), 패가 늘어난 만큼 리스트가 줄어든다.
        for index, card in enumerate(normal):
            zone = 'hand' if index < hand_limit else 'list' if index < OPENING_HAND_AND_LIST else 'side'
            card['face_up'] = zone == 'list'
            player['zones'][zone].append(card)
        for card in specials:
            card['face_up'] = False
            player['zones']['side'].append(card)
        for card in ultimates:
            card['face_up'] = True
            player['zones']['ultimate'].append(card)
        return player

    def begin_sudden_death(self, players, *, opening_review=False):
        """새로 짠 두 플레이어로 서든 데스를 시작한다(룰 5.2, Q&A 46).

        새 게임이므로 게임 시작·턴 시작 효과를 다시 처리하고 루멘 페이즈부터 3턴을 진행한다.
        우선권은 갖고 있던 플레이어가 유지하고, 체력은 1000, FP는 0이다. 기록과 명령 번호는 이어진다.
        ``opening_review``면 먼저 서로의 시작 패를 확인한다.
        """
        engine = self.engine_state
        kept = {
            key: engine[key] for key in ('settings', 'command_count', 'random_counter', 'id_counter')
            if key in engine
        }
        for side in PLAYER_SIDES:
            player = players[side]
            player['hp'] = SUDDEN_DEATH_HP
            player['fp'] = 0
            self.state['players'][side] = player
        self.state['turn'] = 1
        self.state['phase'] = 'lumen'
        engine.clear()
        engine.update(self._initial_engine_state(self.state['players'], None))
        engine.update(kept)
        engine['sudden_death'] = True
        engine['sudden_death_turns_remaining'] = SUDDEN_DEATH_TURNS
        self._ensure_state()
        self._reconcile_trait_states()
        self._replenish_token_supplies()
        for side in PLAYER_SIDES:
            self.emit('sudden_death_rebuilt', side, {
                'order': [card.get('instance_id') for card in self._zone(side, 'hand')],
                'hand_count': len(self._zone(side, 'hand')),
                'list_count': len(self._zone(side, 'list')),
            }, visibility='private')
        self.emit('sudden_death_started', 'system', {'turns': SUDDEN_DEATH_TURNS})
        self._emit_setup_completed()
        self._fire('sudden_death_start', {})
        if opening_review:
            engine['startup_stage'] = 'opening_review'
            engine['opening_review'] = {'confirmed': []}
            self.emit('opening_review_started', 'system', {})
        else:
            self._fire('game_start', {'turn': 1})

    def _resolve_sudden_death(self):
        hp = {side: _number(self.state['players'][side].get('hp')) for side in PLAYER_SIDES}
        if hp['p1'] > hp['p2']:
            self._finish('p1', 'sudden_death')
        elif hp['p2'] > hp['p1']:
            self._finish('p2', 'sudden_death')
        else:
            self._finish(None, 'sudden_death_hp_tie_draw')

    def _finish(self, winner, reason):
        self.engine_state.update({
            'status': 'finished', 'winner': winner, 'reason': reason,
            'pending_decision': None, 'clock': None,
            'resolution_queue': [], 'resolution_order_groups': {},
            'deferred_effects': [],
        })
        self.emit('game_finished', 'system', {'winner': winner, 'reason': reason})

    # ------------------------------------------------------------------
    # 대회 운영자(저지) 조치. battlelog/tournament_judge.py에서 부른다.

    def judge_ready_limit(self, seconds=30):
        """양쪽 모두 레디하지 않을 때 저지가 주는 제한시간(대회 플로어룰 5.2).

        처음 시간이 지나면 양쪽에 주의 1회를 주고 다시 같은 시간을 준다. 두 번째도 아무도
        레디하지 않으면 쌍방 패배로 게임을 끝낸다. 한쪽이 레디하면 평소 레디 제한시간으로 바뀐다.
        """
        engine = self.engine_state
        if engine.get('status') != 'running':
            raise EngineError('진행 중인 게임이 아닙니다.')
        if self.state.get('phase') != 'ready' or engine.get('step') != 'ready_actions' or engine.get('ready_cards'):
            raise EngineError('양쪽 모두 아직 레디하지 않은 레디 페이즈에서만 시작할 수 있습니다.')
        seconds = max(5, min(600, _number(seconds, 30)))
        engine['judge_ready_limit'] = {'seconds': seconds, 'warned': False}
        self._start_clock('ready', owner='both', seconds=seconds)
        self.emit('judge_ready_limit_started', 'system', {'seconds': seconds})

    def _judge_ready_timeout(self):
        engine = self.engine_state
        limit = engine.get('judge_ready_limit') or {}
        if engine.get('ready_cards') or not limit:
            return
        if limit.get('warned'):
            engine.pop('judge_ready_limit', None)
            self._finish(None, 'ready_delay_double_loss')
            return
        limit['warned'] = True
        self.emit('judge_ready_warning', 'system', {'sides': list(PLAYER_SIDES), 'seconds': _number(limit.get('seconds'), 30)})
        self._start_clock('ready', owner='both', seconds=_number(limit.get('seconds'), 30))

    def judge_start_sudden_death(self):
        if self.engine_state.get('status') != 'running':
            raise EngineError('진행 중인 게임이 아닙니다.')
        if self.engine_state.get('sudden_death'):
            raise EngineError('이미 서든 데스 중입니다.')
        self._request_sudden_death()
        engine = self.engine_state
        # 저지가 여는 서든 데스는 멈춰 있던 타이머·되돌리기 요청과 상관없이 시작한다.
        engine['clock'] = None
        engine['rewind_request'] = None
        self._continue()

    def judge_finish(self, winner, reason):
        """운영자가 정한 결과로 게임을 끝낸다. ``winner``가 None이면 무승부·쌍방 패배."""
        if winner is not None and winner not in PLAYER_SIDES:
            raise EngineError('승리 플레이어가 올바르지 않습니다.')
        if self.engine_state.get('status') != 'running':
            raise EngineError('진행 중인 게임이 아닙니다.')
        self.engine_state['pending_decision'] = None
        self._clear_clock()
        self._finish(winner, str(reason))

    def finish_game(self, winner, *, reason='card_effect'):
        """Finish a running game from a deterministic domain command."""
        if winner not in PLAYER_SIDES:
            raise EngineError('승리 플레이어가 올바르지 않습니다.')
        if self.engine_state.get('status') != 'running':
            return False
        self._finish(winner, str(reason or 'card_effect'))
        return True

    def _convenience_choice(self, decision):
        """설정 · 편의성: 발동 여부를 묻는 선택에 화면이 대신 고를 답("accept"/"decline").

        선택 자체는 그대로 두고 힌트만 준다. 화면은 플레이어가 편의성을 켰을 때만 따른다.
        - 판도라 박스(CRS-AT-020): 사이드 덱의 효과는 발동한다. 루멘 존의 효과는
          디제스터 원 상태가 아니면 발동하고, 이미 디제스터 원이면 발동하지 않는다.
        - 음양순환극 무진(CB01-AT-025): 루멘 페이즈와 배틀 페이즈 외에는 발동하지 않는다.
        - 섭리의 궤(CB02-AT-002): 항상 발동한다. 다른 효과와 함께 유발되어 순서를 고를 때는
          _convenience_order가 섭리의 궤를 먼저 고른다.
        게임 시작 시 효과의 자동 발동은 화면이 선택지의 trigger_event로 직접 처리한다
        (순서 힌트는 주지 않는다).
        """
        if (decision or {}).get('kind') != 'optional_effect':
            return None
        owner = decision.get('owner')
        code = (decision.get('source') or {}).get('card_code')
        accept = next(
            (option for option in decision.get('options') or [] if option.get('id') == 'accept'),
            None,
        )
        if owner not in PLAYER_SIDES or not accept:
            return None
        try:
            if code == 'CB02-AT-002':
                return 'accept'
            if code == 'CB01-AT-025':
                return 'decline' if self._mujin_skipped(accept) else None
            if code == 'CRS-AT-020':
                zone = accept.get('source_zone')
                if zone == 'side':
                    return 'accept'
                if zone == 'lumen':
                    disaster = condition_matches(
                        {'op': 'has_state', 'player': {'controller': True}, 'state': 'disaster_one'},
                        self.state, {'controller': owner},
                    )
                    return 'decline' if disaster else 'accept'
        except (KeyError, TypeError, ValueError):
            return None
        return None

    def _mujin_skipped(self, option):
        """음양순환극 무진 자동 스킵: 루멘·배틀 페이즈가 아닐 때(게임 시작 포함) 유발된 무진인지."""
        if (option or {}).get('trigger_event') == 'game_start':
            return True
        return self.state.get('phase') not in {'lumen', 'battle'}

    def _convenience_hidden(self, decision, options):
        """설정 · 편의성: 순서 선택에서 화면이 없는 것처럼 숨길 선택지 id 목록.

        - 음양순환극 무진 자동 스킵: 루멘·배틀 페이즈 외에 다른 효과와 함께 유발된 무진은
          숨긴다. 다른 효과를 먼저 해결하면 무진만 남아 발동 여부 선택이 되고, 그때
          "발동하지 않기"를 고른다.
        """
        if (decision or {}).get('kind') != 'effect_order':
            return None
        hidden = [
            str(option.get('id')) for option in options or []
            if option.get('card_code') == 'CB01-AT-025' and self._mujin_skipped(option)
        ]
        if not hidden or len(hidden) == len(options or []):
            return None
        return hidden

    def _convenience_order(self, decision, options):
        """설정 · 편의성: 순서 선택에서 화면이 대신 먼저 고를 선택지 id 목록(하나).

        - 섭리의 궤 자동 발동: 다른 효과와 함께 유발되면 섭리의 궤 ①을 먼저 발동한다.
          임의 효과는 순서 선택에서 고르면 그대로 발동한다.
        """
        if (decision or {}).get('kind') != 'effect_order':
            return None
        return next((
            [str(option.get('id'))] for option in options or []
            if option.get('ability_id') == 'cb02-at-002-n1'
        ), None)

    def _convenience_selection(self, decision, options):
        """설정 · 편의성: 카드를 고르는 선택에 화면이 대신 고를 카드 id 목록.

        - X-05 자동 장착(RFS-PS-002): 덱의 Parts가 정확히 4장이고 그 4장을 모두
          고를 수 있으면, 게임 시작 시 4장을 모두 루멘 존에 배치한다.
        """
        if (decision or {}).get('kind') != 'effect_choice':
            return None
        source = decision.get('source') or {}
        if source.get('ability_id') != 'rfs-ps-002-function-2':
            return None
        owner = decision.get('owner')
        if owner not in PLAYER_SIDES:
            return None
        zones = (self.state['players'].get(owner) or {}).get('zones') or {}
        parts = [
            card for cards in zones.values() if isinstance(cards, list)
            for card in cards
            if isinstance(card, dict) and card.get('token_key') == 'parts'
        ]
        ids = [str(option.get('id')) for option in options or []]
        if len(parts) != 4 or len(ids) != 4 or int(decision.get('maximum') or 0) < 4:
            return None
        # 같은 부위(LEG 등)는 루멘 존에 1장만 둘 수 있다. 4장을 함께 둘 수 없으면
        # 어느 것을 둘지 직접 고르게 한다.
        placed = [*(zones.get('lumen') or []), *parts]
        for part in parts:
            for limit in self._definition_for_card(part).get('zone_limits') or []:
                if not isinstance(limit, dict) or limit.get('zone') != 'lumen':
                    continue
                where = limit.get('where')
                matching = sum(
                    1 for card in placed
                    if not where or card_matches(card, where, self.state, {})
                )
                if matching > max(0, _number(limit.get('max'))):
                    return None
        return ids

    def observe(self, role, *, include_state=True, include_memory=False):
        """Return the role-filtered automatic overlay for humans or AI.

        ``include_memory`` adds what a player remembers of the opponent's hand.
        Every hand card has been shown at least once (opening review, public
        get), so the whole hand is known: ``memory.rival_hand``. Once the
        opponent has readied face down, only the pool it came from is known —
        ``memory.rival_ready_pool`` (hand before the Ready, sorted by code), not
        which card it was. Only AI drivers ask for it; human clients render
        the hidden hand as before.
        """
        # Project current continuous rules before copying state.  In particular,
        # Trait-granted states must be visible to the player/AI observation even
        # though their authoritative representation lives in ``engine_state``.
        self._refresh_continuous_rules()
        decision = self.engine_state.get('pending_decision')
        if decision and decision.get('owner') != role:
            decision_payload = {
                'owner': decision.get('owner'), 'prompt': '상대가 선택 중입니다.',
            }
        else:
            decision_payload = fast_deepcopy(decision)
            if decision_payload:
                decision_payload.pop('continuation', None)
                if decision_payload.pop('hidden_options', None):
                    decision_payload['options'] = self._public_decision_options(
                        decision, decision_payload.get('options'),
                    )
                    for key in ('default', 'auto_select'):
                        if decision_payload.get(key):
                            decision_payload[key] = self._decision_public_ids(
                                decision, decision_payload[key],
                            )
                self._attach_option_ui(
                    role, decision_payload.get('options'),
                    self._decision_destination(decision),
                )
                convenience = self._convenience_choice(decision)
                if convenience:
                    decision_payload['convenience'] = convenience
                    # 화면이 항목별로 켜고 끌 수 있게 어떤 편의성 항목의 힌트인지 알려 준다.
                    rule = CONVENIENCE_RULES.get(
                        (decision.get('source') or {}).get('card_code'),
                    )
                    if rule:
                        decision_payload['convenience_rule'] = rule
                selection = self._convenience_selection(
                    decision, decision_payload.get('options'),
                )
                if selection:
                    decision_payload['convenience_select'] = selection
                    decision_payload['convenience_rule'] = 'x05_parts'
                hidden = self._convenience_hidden(
                    decision, decision_payload.get('options'),
                )
                if hidden:
                    decision_payload['convenience_hide'] = hidden
                    decision_payload['convenience_rule'] = 'mujin_skip'
                first = self._convenience_order(
                    decision, decision_payload.get('options'),
                )
                if first:
                    decision_payload['convenience_select'] = first
                    decision_payload['convenience_rule'] = 'providence_auto'
        observation = {
            'state': self._observation_state(role) if include_state else None,
            'legal_actions': self._with_action_ui(role, self.player_actions(role)),
            'pending_decision': decision_payload,
            'clocks': self._observed_clock(),
            'timer_settings': {
                'ready_timeout_seconds': self._timeout_seconds(
                    'ready_timeout_seconds', DEFAULT_READY_SECONDS,
                ),
                'effect_timeout_seconds': self._timeout_seconds(
                    'effect_timeout_seconds', DEFAULT_EFFECT_CHOICE_SECONDS,
                ),
            },
            'engine_status': {
                'status': self.engine_state.get('status'), 'step': self.engine_state.get('step'),
                'winner': self.engine_state.get('winner'), 'reason': self.engine_state.get('reason'),
            },
            'ruleset_version': self.ruleset.get('version') or self.ruleset.get('content_hash'),
            **({'memory': self._public_memory(role)} if include_memory else {}),
        }
        _mark_card_rules(observation, self._unguardable_codes())
        return observation

    def _unguardable_codes(self):
        """Codes whose printed rule stops the opponent from guarding them.

        Public card text ("상대는 이 기술을 방어할 수 없다"). Observations flag
        these cards ``unguardable`` so AI previews do not count a guard against
        them. Conditional versions (FP or state requirements) are left out.
        """
        cached = getattr(self, '_unguardable_cache', None)
        if cached is not None:
            return cached
        shared = getattr(self.ruleset, '_unguardable_cache', None)
        if shared is not None and getattr(self.ruleset, '_automatic_immutable_ruleset', False):
            self._unguardable_cache = shared
            return shared
        codes = frozenset(
            str(code) for code, card in (self.ruleset.get('cards') or {}).items()
            if prevents_opponent_guard((card or {}).get('effect_definition'))
        )
        self._unguardable_cache = codes
        if getattr(self.ruleset, '_automatic_immutable_ruleset', False):
            self.ruleset._unguardable_cache = codes
        return codes

    def _public_memory(self, role):
        rival = opponent(role)
        public_keys = (
            'instance_id', 'code', 'name', 'type', 'frame', 'damage', 'pos', 'special',
            'hit', 'guard', 'counter', 'g_top', 'g_mid', 'g_bot',
        )

        def known(cards):
            return [
                {key: card.get(key) for key in public_keys}
                for card in cards
                if not card.get('token_supply')
                and not card.get('face_up') and not card.get('publicly_known')
            ]

        hand = known(self._zone(rival, 'hand'))
        readied = known(self._zone(rival, 'battle'))
        # 상대가 최근 배틀에 낸 카드(공개된 판정 기록, 오래된 것부터). AI가 반복을 읽는 데 쓴다.
        recent = [
            str((entry.get('card') or {}).get('code') or '')
            for entry in (self.engine_state.get('battle_result_history') or [])
            if entry.get('player') == rival
        ][-RECENT_READY_MEMORY:]
        # 자기가 최근 배틀에 낸 카드. AI가 자기 패턴을 숨기는 데 쓴다(ai_matrix.vary_own_pattern).
        own_recent = [
            str((entry.get('card') or {}).get('code') or '')
            for entry in (self.engine_state.get('battle_result_history') or [])
            if entry.get('player') == role
        ][-RECENT_READY_MEMORY:]
        history = self._battle_history(role)
        if readied:
            # 뒷면 레디 뒤에는 어느 카드를 냈는지 모른다: 손패와 섞어 후보로만 준다.
            pool = sorted(hand + readied, key=lambda card: (str(card.get('code')), str(card.get('instance_id'))))
            return {
                'rival_hand': [], 'rival_ready_pool': pool, 'rival_hand_size': len(hand),
                'rival_recent_readies': recent, 'own_recent_readies': own_recent, 'battle_history': history,
            }
        return {
            'rival_hand': hand, 'rival_hand_size': len(hand), 'rival_recent_readies': recent,
            'own_recent_readies': own_recent, 'battle_history': history,
        }

    def _battle_history(self, role):
        """공개된 배틀 기록(오래된 것부터). 서로 어떤 카드를 냈고 그때 FP와 결과가 어땠는지. AI가 버릇을 읽는 데 쓴다."""
        rounds = {}
        for entry in (self.engine_state.get('battle_result_history') or [])[-4 * BATTLE_HISTORY_MEMORY:]:
            key = 'me' if entry.get('player') == role else 'rival'
            current = rounds.setdefault(entry.get('turn'), {})
            if key in current:
                # 한 턴에 배틀이 거듭되면 마지막 것만 남긴다.
                current.clear()
            current['turn'] = entry.get('turn')
            current[key] = str((entry.get('card') or {}).get('code') or '')
            current[f'{key}_result'] = entry.get('result')
            current[f'{key}_fp'] = entry.get('fp') or 0
        return list(rounds.values())[-BATTLE_HISTORY_MEMORY:]

    def _ui_card_ref(self, role, instance_id):
        """Locate a card by the position a role-filtered state exposes.

        Hidden cards lose their ``instance_id`` in client state, so clients
        address board slots by ``owner``/``zone``/``index``.  The id is only
        repeated when the card is visible to ``role``.
        """
        if not instance_id:
            return None
        owner, zone, index, card = self._find_location(instance_id)
        if card is None or card.get('token_supply'):
            # 생성 대기 토큰은 보드에 없다: 선택지 이름으로만 고른다.
            return None
        # 보드에 보이지 않는 생성 대기 토큰을 빼고 센 위치
        index = sum(
            1 for other in self._zone(owner, zone)[:index]
            if not other.get('token_supply')
        )
        ref = {'owner': owner, 'zone': zone, 'index': index}
        if role == card.get('owner') or card.get('face_up'):
            ref['instance_id'] = card.get('instance_id')
        return ref

    def _with_action_ui(self, role, actions):
        decorated = []
        for action in actions:
            action = dict(action)
            payload = action.get('payload') or {}
            card_ids = list(payload.get('card_instance_ids') or [])
            if not card_ids and payload.get('card_instance_id'):
                card_ids = [payload['card_instance_id']]
            cards = [card for card in (self._ui_card_ref(role, card_id) for card_id in card_ids) if card]
            kind = ACTION_UI_KINDS.get(action.get('type'), ACTION_UI_DEFAULT_KIND)
            if kind == 'card' and not cards:
                # 카드 없이 내는 카드 행동(시크릿 타임의 무작위 뒷면 캐치 등)은
                # 붙일 카드가 없으므로 버튼으로 보여 준다.
                kind = ACTION_UI_DEFAULT_KIND
            action['ui'] = {'kind': kind, 'cards': cards}
            if action.get('options'):
                action['options'] = fast_deepcopy(action['options'])
                self._attach_option_ui(
                    role, action['options'],
                    self._decision_destination(self.engine_state.get('pending_decision'))
                    if action.get('type') == 'submit_decision' else None,
                )
            decorated.append(action)
        return decorated

    # Where the chosen cards end up, for the game client's drag and drop
    # (ui.to_zone). Presentation only: the effect still decides the move.
    # 'discard' is resolved per card (Special Techniques go to the Break Zone).
    _DECISION_DESTINATION_OPS = {
        'break_card': 'break', 'break_cards': 'break', 'discard': 'discard',
        'force_ready': 'battle', 'force_ready_first': 'battle',
    }
    # Cost decisions whose continuation carries the paid cost.
    _COST_DECISION_KINDS = {
        'play_cost', 'battle_reveal_play_cost', 'combo_speed_cost', 'defense_cost',
    }

    def _decision_destination(self, decision):
        continuation = (decision or {}).get('continuation') or {}
        kind = continuation.get('type')
        if kind in {'hand_limit_discard', 'break_replenish'}:
            # 손패 제한 버리기, 사이드 덱에서 리스트로 보충
            return 'list'
        if kind in self._COST_DECISION_KINDS:
            cost = continuation.get('cost') or {}
            operation = cost.get('operation')
            if operation == 'discard':
                return 'discard'
            if operation == 'move_card':
                return cost.get('to_zone')
            if operation in self._DECISION_DESTINATION_OPS:
                return self._DECISION_DESTINATION_OPS[operation]
            return None
        if kind == 'effect_choice':
            for effect in continuation.get('effects') or []:
                if not isinstance(effect, dict):
                    continue
                op = effect.get('op')
                if op == 'move_card' and isinstance(effect.get('to_zone'), str):
                    return effect['to_zone']
                if op in self._DECISION_DESTINATION_OPS:
                    return self._DECISION_DESTINATION_OPS[op]
        return None

    def _attach_option_ui(self, role, options, to_zone=None):
        for option in options or []:
            if not isinstance(option, dict):
                continue
            ref = self._ui_card_ref(
                role, option.get('card_instance_id') or option.get('id'),
            )
            option['ui'] = {'card': ref} if ref else {}
            if ref and to_zone:
                destination = to_zone
                if to_zone == 'discard':
                    # 버리기: 특수 기술은 브레이크 존, 그 밖에는 리스트
                    card = self._find_card(option.get('card_instance_id') or option.get('id'))
                    destination = 'break' if _is_special(card or {}) else 'list'
                option['ui']['to_zone'] = destination

    def _observation_state(self, role):
        # ``engine``(엔진 내부 상태, 가장 크다)는 아래에서 공개 요약으로 바꾸므로 복사하지 않는다.
        # 키 순서를 지키려고 자리만 남기고, 나머지는 메모 하나로 복사해 공유 관계도 그대로 둔다.
        memo = {}
        state = {
            key: None if key == 'engine' else fast_deepcopy(value, memo)
            for key, value in self.state.items()
        }
        state.pop('random_seed', None)
        project_player_state_tokens(state)
        continuous_states = fast_deepcopy(
            self.engine_state.get('continuous_states') or {}
        )
        for side in PLAYER_SIDES:
            player = ((state.get('players') or {}).get(side) or {})
            passive_state = player.setdefault('passive_state', {})
            for key, sources in (continuous_states.get(side) or {}).items():
                if not sources:
                    continue
                existing = passive_state.get(key)
                existing = existing if isinstance(existing, dict) else {}
                passive_state[key] = {
                    **existing,
                    'value': True,
                    'label': existing.get('label') or key,
                    'visibility': 'public',
                    'owner': side,
                    'derived': True,
                    'sources': list(sources),
                }
        state['engine'] = {
            'status': self.engine_state.get('status'),
            'step': self.engine_state.get('step'),
            'winner': self.engine_state.get('winner'),
            'reason': self.engine_state.get('reason'),
        }
        combo = self.engine_state.get('combo') or {}
        if combo.get('owner'):
            # Public combo progress (the battle card and used Combo Techniques
            # are revealed), so AI deck profiles can follow registered routes.
            def code_of(instance_id):
                card = self._find_card(instance_id) if instance_id else None
                return (card or {}).get('code')

            state['engine']['combo'] = {
                'owner': combo.get('owner'),
                'special': bool(combo.get('special')),
                'source_code': None if combo.get('special') else code_of(combo.get('source')),
                'used_codes': [code_of(item) for item in combo.get('used') or []],
                # First card picked for the opening pair, not yet played.
                'selected_first_code': code_of(
                    (combo.get('initial_selection') or {}).get('card_instance_id'),
                ),
            }
        # The final opening hand is public until both players confirm it.
        opening_review = self.engine_state.get('startup_stage') == 'opening_review'
        hidden_board_keys = {}
        for player_side, player in (state.get('players') or {}).items():
            for zone, cards in (player.get('zones') or {}).items():
                for index, card in enumerate(cards):
                    if role == card.get('owner') or card.get('face_up') or card.get('publicly_known') or (opening_review and zone == 'hand'):
                        continue
                    instance_id = card.get('instance_id')
                    if instance_id:
                        hidden_board_keys[instance_id] = f'hidden-{player_side}-{zone}-{index}'
        for player in (state.get('players') or {}).values():
            passive_state = player.get('passive_state') or {}
            for key in list(passive_state):
                entry = passive_state.get(key) or {}
                if isinstance(entry, dict) and entry.get('visibility') == 'private' and entry.get('owner') != role:
                    passive_state.pop(key, None)
            for zone, cards in (player.get('zones') or {}).items():
                projected = []
                for card in cards:
                    if role == card.get('owner') or card.get('face_up') or card.get('publicly_known') or (opening_review and zone == 'hand'):
                        visible = fast_deepcopy(card)
                        visible['hidden'] = False
                        projected.append(visible)
                    else:
                        hidden = {
                            'kind': card.get('kind') or 'card',
                            'owner': card.get('owner'), 'zone': zone,
                            'name': '비공개 카드', 'face_up': False, 'hidden': True,
                            'board_key': hidden_board_keys.get(card.get('instance_id')),
                        }
                        attached_board_key = hidden_board_keys.get(card.get('attached_to'))
                        if attached_board_key:
                            hidden['attached_to_board_key'] = attached_board_key
                            hidden['set_order'] = card.get('set_order')
                        projected.append(hidden)
                player['zones'][zone] = projected
        return state
