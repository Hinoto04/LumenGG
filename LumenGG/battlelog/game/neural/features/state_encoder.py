# 자동 생성 파일: LumenConAI/features/state_encoder.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Unified game-state encoder for LumenConAI (zero hidden-info cheating).

Consumes ONLY the public+memory observation contract (``engine.observe(side, include_memory=True)``
or reconstructed human-replay observations) and produces:
1. ``global_feats``: normalized scalars, phase, pending decision kind, active states, counters, shields.
2. Zone-aware card token sequences (``card_ids``, ``card_feats``, ``card_zones``, ``card_flags``)
   designed for Set/Attention neural networks in Phase 2-3.
3. Optional fixed-size pooled vector (``pooled_vector``) for fast MLPs / surrogate models.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import numpy as np

from .card_dsl_encoder import CARD_FEAT_DIM, CardCatalogEncoder

PHASES = ('lumen', 'ready', 'battle', 'get', 'recovery')
PENDING_KINDS = (
    'none',
    'optional_effect',
    'effect_branch',
    'effect_choice',
    'effect_amount',
    'effect_order',
    'break_replenish',
    'hand_limit_discard',
    'hand_guess_card',
    'hand_guess_parity',
)

ALL_STATES = (
    'advance_notice', 'assassin', 'blue_flame', 'charge', 'dark_night',
    'disaster_one', 'down_stance', 'fighting_spirit', 'frost', 'guardian',
    'harmony', 'harmony_damage', 'harmony_fp', 'high_tension', 'intimidation',
    'mujin_active', 'mujin_declined', 'over_limit', 'paladin',
    'revolver_launcher', 'saintess', 'yang', 'yin', 'zero_suit',
)

ALL_COUNTERS = (
    'ember', 'foresight', 'hidden_bond', 'howling',
    'legion_assassin_cooldown', 'legion_guardian_cooldown', 'legion_paladin_cooldown',
    'yang', 'yin',
)

CARD_ZONE_NAMES = (
    'me_hand',
    'me_list',
    'me_lumen',
    'me_break',
    'me_side',
    'me_ultimate',
    'me_battle',
    'rival_hand_known',
    'rival_list',
    'rival_lumen',
    'rival_break',
    'rival_ultimate',
    'rival_battle',
    'rival_recent_ready',
    # 여기부터는 대전 이력(FEATURE_VERSION 3). 예전 모델(num_zones=14)은 이 구역의 카드를 무시한다.
    'me_history',
    'rival_history',
)
NUM_CARD_ZONES = len(CARD_ZONE_NAMES)
ZONE_TO_ID = {name: i for i, name in enumerate(CARD_ZONE_NAMES)}
# [face_up, in_rival_ready_pool, recency_weight, is_passive] + 버전 3: [지난 배틀 때 FP 우열, 결과(+1 이김 -1 짐),
# 이번 턴 배틀, 인쇄값과 다른 속도, 인쇄값과 다른 데미지, 히트로 열 때의 콤보 이음 피해, 카운터로 열 때의 이음 피해]
BASE_CARD_FLAG_DIM = 4
CARD_FLAG_DIM = 11
MAX_STATE_CARDS = 84
HISTORY_TOKENS = 8   # 서로의 최근 배틀 8번까지 카드로 넣는다(비율은 12번까지 센다)
HIT_RESULTS = ('hit', 'counter')


def _battle_outcome(entry: dict[str, Any]) -> float:
    """그 배틀을 내가 이겼으면 1, 졌으면 -1, 비겼거나 막혔으면 0."""
    mine, theirs = entry.get('me_result') in HIT_RESULTS, entry.get('rival_result') in HIT_RESULTS
    return float(mine) - float(theirs)


def _habit_feats(history: list[dict[str, Any]], key: str, now_lead: float, catalog: CardCatalogEncoder) -> list[float]:
    """낸 카드의 종류 비율(상·중·하단 공격, 수비), 같은 카드·같은 종류 반복률, 지금과 FP 우열이 같을 때의 비율."""
    kinds, codes, same = [], [], []
    other = 'rival' if key == 'me' else 'me'
    for entry in history:
        code = str(entry.get(key) or '')
        feat = catalog.encode_code(code)[1]
        kinds.append(3 if feat[1] else next((i for i in range(3) if feat[13 + i]), 3))
        codes.append(code)
        same.append(np.sign(_num(entry.get(f'{key}_fp')) - _num(entry.get(f'{other}_fp'))) == np.sign(now_lead))
    n = len(kinds)
    here = [k for k, s in zip(kinds, same) if s]
    return (
        [kinds.count(i) / max(1, n) for i in range(4)]
        + [sum(a == b for a, b in zip(seq, seq[1:])) / max(1, n - 1) for seq in (codes, kinds)]
        + [n / 12.0]
        + [here.count(i) / max(1, len(here)) for i in range(4)] + [len(here) / 12.0]
    )


def _num(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _extract_states_and_counters(player: dict[str, Any]) -> tuple[set[str], dict[str, float]]:
    """Normalize passive_state across both live engine and archived replay formats."""
    ps = player.get('passive_state') or {}
    active_states: set[str] = set()
    counters: dict[str, float] = {}

    if isinstance(ps, dict):
        # Active states may live in ps['states'] (dict/list) or as truthy/active entries directly
        raw_states = ps.get('states')
        if isinstance(raw_states, dict):
            for k, v in raw_states.items():
                if isinstance(v, dict):
                    if v.get('active', True):
                        active_states.add(str(k))
                elif v:
                    active_states.add(str(k))
        elif isinstance(raw_states, (list, set, tuple)):
            for k in raw_states:
                active_states.add(str(k))

        raw_counters = ps.get('counters')
        if isinstance(raw_counters, dict):
            for k, v in raw_counters.items():
                counters[str(k)] = _num(v.get('count') if isinstance(v, dict) else v, 0.0)

        for k, v in ps.items():
            if k in ('states', 'counters'):
                continue
            if isinstance(v, bool):
                if v:
                    active_states.add(str(k))
            elif isinstance(v, (int, float)):
                counters[str(k)] = float(v)
            elif isinstance(v, dict):
                if v.get('active'):
                    active_states.add(str(k))
                # The engine's set_passive stores states as {'value': bool, ...}.
                # Before FEATURE_VERSION 2 this form was ignored, so every state slot stayed 0.
                val = v.get('value')
                if isinstance(val, bool):
                    if val:
                        active_states.add(str(k))
                elif isinstance(val, (int, float)) and 'count' not in v:
                    counters[str(k)] = float(val)
                if 'count' in v:
                    counters[str(k)] = _num(v.get('count'), 0.0)

    # Also inspect top-level player['states'] / player['counters'] if present
    for k in (player.get('states') or ()):
        if isinstance(k, str):
            active_states.add(k)
    if isinstance(player.get('counters'), dict):
        for k, v in player['counters'].items():
            counters[str(k)] = _num(v, 0.0)

    return active_states, counters


def _fp_catch_lead(my_fp: float, rival_fp: float) -> float:
    """Rule 8.6 catch speed ceiling: my_fp > 0 & rival_fp == 0, or my_fp == 0 & rival_fp < 0."""
    if my_fp > 0 and rival_fp == 0:
        return my_fp
    if my_fp == 0 and rival_fp < 0:
        return -rival_fp
    return 0.0


def _hand_limit(player: dict[str, Any]) -> float:
    val = player.get('hand_limit')
    if val is not None:
        return _num(val, 6.0)
    hp = _num(player.get('hp'), 5000.0)
    if hp <= 2000:
        return 9.0
    if hp <= 3000:
        return 8.0
    if hp <= 4000:
        return 7.0
    return 6.0


@dataclass
class EncodedState:
    global_feats: np.ndarray    # (GLOBAL_FEAT_DIM,) float32
    me_char_idx: int
    rival_char_idx: int
    card_ids: np.ndarray        # (L,) int32
    card_feats: np.ndarray      # (L, CARD_FEAT_DIM) float32
    card_zones: np.ndarray      # (L,) int32
    card_flags: np.ndarray      # (L, CARD_FLAG_DIM) float32

    def pooled_vector(self) -> np.ndarray:
        """Fixed-size flat vector combining global_feats + mean-pooled DSL features of 6 key zones."""
        key_zones = (
            ZONE_TO_ID['me_hand'],
            ZONE_TO_ID['me_list'],
            ZONE_TO_ID['me_lumen'],
            ZONE_TO_ID['rival_hand_known'],
            ZONE_TO_ID['rival_list'],
            ZONE_TO_ID['rival_recent_ready'],
        )
        parts = [self.global_feats]
        for zid in key_zones:
            mask = self.card_zones == zid
            if np.any(mask):
                parts.append(self.card_feats[mask].mean(axis=0))
            else:
                parts.append(np.zeros(CARD_FEAT_DIM, dtype=np.float32))
        return np.concatenate(parts, axis=0).astype(np.float32)


def encode_state(
    observation: dict[str, Any],
    side: str,
    catalog: CardCatalogEncoder,
    *,
    max_cards: int = MAX_STATE_CARDS,
    combo_view: Any = None,
    full_hand: bool = False,
) -> EncodedState:
    """Encode an observation from ``side``'s legal perspective into model-ready arrays.

    ``combo_view``(``combo_feats.ComboView``)를 주면 두 패의 카드마다 콤보를 열 때의 이음 피해를 카드 표시 끝 두 칸에 넣는다.
    ``full_hand``: 상대가 먼저 엎어 냈을 때도 상대 패(내기 전의 패)를 보여 준다. 예전 모델은 이때 빈칸으로 배웠으므로 모델 설정을 따른다.
    """
    rival_side = 'p2' if side == 'p1' else 'p1'
    state = observation.get('state') or {}
    players = state.get('players') or {}
    me = players.get(side) or {}
    rival = players.get(rival_side) or {}
    memory = observation.get('memory') or {}

    me_init_hp = max(1.0, _num(me.get('initial_hp'), 5000.0))
    rival_init_hp = max(1.0, _num(rival.get('initial_hp'), 5000.0))
    me_hp_raw = _num(me.get('hp'), me_init_hp)
    rival_hp_raw = _num(rival.get('hp'), rival_init_hp)
    me_hp = me_hp_raw / me_init_hp
    rival_hp = rival_hp_raw / rival_init_hp

    me_fp = _num(me.get('fp'), 0.0)
    rival_fp = _num(rival.get('fp'), 0.0)
    my_catch_lead = _fp_catch_lead(me_fp, rival_fp)
    rival_catch_lead = _fp_catch_lead(rival_fp, me_fp)

    me_zones = me.get('zones') or {}
    rival_zones = rival.get('zones') or {}

    me_hand = [c for c in (me_zones.get('hand') or []) if isinstance(c, dict)]
    rival_hand_raw = [c for c in (rival_zones.get('hand') or []) if isinstance(c, dict)]
    rival_hand_mem = [c for c in (memory.get('rival_hand') or []) if isinstance(c, dict)]
    rival_ready_pool = [c for c in (memory.get('rival_ready_pool') or []) if isinstance(c, dict)]
    rival_recent = [str(code) for code in (memory.get('rival_recent_readies') or []) if code]

    rival_hand_count = len(rival_hand_raw)
    # Visible/remembered rival hand cards (zero cheating: only face_up or memory)
    known_rival_cards: list[dict[str, Any]] = []
    if full_hand and (rival_hand_mem or rival_ready_pool):
        # 상대가 먼저 엎어 냈으면 기억은 "내기 전의 패"(rival_ready_pool)로만 온다. 어느 카드를 냈는지는 여전히 모른다.
        known_rival_cards = rival_hand_mem or rival_ready_pool
        remembered = {c.get('instance_id') for c in known_rival_cards}
        # 지금 보이는 카드(방금 겟한 카드 등)는 기억 목록에서 빠져 있다.
        known_rival_cards = known_rival_cards + [
            c for c in rival_hand_raw if not c.get('hidden') and c.get('code') and c.get('instance_id') not in remembered
        ]
    elif rival_hand_mem:
        known_rival_cards = rival_hand_mem
    else:
        known_rival_cards = [c for c in rival_hand_raw if not c.get('hidden') and c.get('code')]
    rival_known_cov = min(1.0, len(known_rival_cards) / max(1, rival_hand_count)) if rival_hand_count else 1.0

    me_hlimit = _hand_limit(me)
    me_hand_margin = (me_hlimit - len(me_hand)) / 5.0

    turn = _num(state.get('turn'), 1.0)
    phase = str(state.get('phase') or '')
    defense_over = _num(state.get('defense_over_count') or (state.get('battle') or {}).get('defense_over_count'), 0.0)
    sudden_death = 1.0 if state.get('sudden_death') else 0.0
    priority_me = 1.0 if state.get('priority_player') == side else 0.0

    pend = observation.get('pending_decision') or state.get('pending_decision') or {}
    pend_kind = str(pend.get('kind') or 'none') if pend else 'none'

    me_states, me_counters = _extract_states_and_counters(me)
    rival_states, rival_counters = _extract_states_and_counters(rival)

    me_shield = _num(me.get('shield'), 0.0) / 1000.0
    rival_shield = _num(rival.get('shield'), 0.0) / 1000.0

    battle = state.get('battle') or {}
    combo = battle.get('combo') or {}
    combo_active = bool(combo.get('active'))
    combo_owner = combo.get('owner') or combo.get('attacker')
    combo_count = _num(combo.get('count') or len(combo.get('cards') or []), 0.0)

    # Assemble global feature vector
    g: list[float] = [
        me_hp,
        rival_hp,
        me_hp - rival_hp,
        me_hp_raw / 5000.0,
        rival_hp_raw / 5000.0,
        1.0 if 0 < me_hp_raw <= 200 else 0.0,      # guard self-damage lethal danger
        1.0 if 0 < rival_hp_raw <= 200 else 0.0,   # opponent guard self-damage lethal
        me_fp / 10.0,
        rival_fp / 10.0,
        (me_fp - rival_fp) / 10.0,
        my_catch_lead / 10.0,
        rival_catch_lead / 10.0,
        min(2.0, turn / 20.0),
        1.0 if side == 'p1' else 0.0,
        priority_me,
        min(1.0, defense_over / 3.0),
        sudden_death,
        len(me_hand) / 9.0,
        rival_hand_count / 9.0,
        rival_known_cov,
        len(me_zones.get('list') or []) / 14.0,
        len(rival_zones.get('list') or []) / 14.0,
        len(me_zones.get('lumen') or []) / 8.0,
        len(rival_zones.get('lumen') or []) / 8.0,
        len(me_zones.get('break') or []) / 10.0,
        len(rival_zones.get('break') or []) / 10.0,
        len(me_zones.get('side') or []) / 6.0,
        len(rival_zones.get('side') or []) / 6.0,
        len(me_zones.get('ultimate') or []) / 2.0,
        len(rival_zones.get('ultimate') or []) / 2.0,
        max(-1.0, min(1.0, me_hand_margin)),
        me_shield,
        rival_shield,
        min(1.5, combo_count / 6.0) if combo_active else 0.0,
        1.0 if (combo_active and combo_owner == side) else 0.0,
        1.0 if (combo_active and combo_owner == rival_side) else 0.0,
    ]
    # Phase one-hot (6)
    matched_phase = False
    for ph in PHASES:
        hit = phase == ph
        g.append(1.0 if hit else 0.0)
        matched_phase = matched_phase or hit
    g.append(0.0 if matched_phase else 1.0)

    # Pending decision kind one-hot (10)
    for pk in PENDING_KINDS:
        g.append(1.0 if pend_kind == pk else 0.0)

    # Active states for me (24) + rival (24)
    for st_name in ALL_STATES:
        g.append(1.0 if st_name in me_states else 0.0)
    for st_name in ALL_STATES:
        g.append(1.0 if st_name in rival_states else 0.0)

    # Counters for me (9) + rival (9)
    for cn in ALL_COUNTERS:
        g.append(min(2.0, me_counters.get(cn, 0.0) / 5.0))
    for cn in ALL_COUNTERS:
        g.append(min(2.0, rival_counters.get(cn, 0.0) / 5.0))

    # 버전 3: 서로의 버릇과 이번 턴 배틀 결과. 예전 모델은 앞쪽 칸만 읽는다.
    history = [e for e in (memory.get('battle_history') or []) if isinstance(e, dict) and e.get('me') and e.get('rival')]
    g.extend(_habit_feats(history, 'rival', rival_fp - me_fp, catalog))
    g.extend(_habit_feats(history, 'me', me_fp - rival_fp, catalog))
    fought = bool(history) and int(_num(history[-1].get('turn'))) == int(turn)
    g.extend([1.0 if fought else 0.0, _battle_outcome(history[-1]) if fought else 0.0])

    global_feats = np.asarray(g, dtype=np.float32)

    # Character indices
    me_char = me.get('character_id') or (me.get('character') or {}).get('id') or me.get('character_name')
    rival_char = rival.get('character_id') or (rival.get('character') or {}).get('id') or rival.get('character_name')
    me_char_idx = catalog.encode_char(me_char)
    rival_char_idx = catalog.encode_char(rival_char)

    # Card token sequence across zones (priority order so truncation never drops hands/battle)
    pool_codes = {str(c.get('code') or '') for c in rival_ready_pool}
    card_ids: list[int] = []
    card_feats: list[np.ndarray] = []
    card_zones: list[int] = []
    card_flags: list[list[float]] = []

    def add_card(card_obj: dict[str, Any] | str, zone_name: str, *, recency: float = 0.0, past: tuple = (0.0, 0.0, 0.0), link: tuple = (0.0, 0.0)) -> None:
        if len(card_ids) >= max_cards:
            return
        if isinstance(card_obj, str):
            cid, cfeat = catalog.encode_code(card_obj)
            face_up = 1.0
            in_pool = 1.0 if card_obj in pool_codes else 0.0
            is_pass = 0.0
            shift = (0.0, 0.0)
        else:
            if card_obj.get('hidden') and not card_obj.get('code'):
                return
            cid, cfeat = catalog.encode_card(card_obj)
            code = str(card_obj.get('code') or '')
            face_up = 1.0 if card_obj.get('face_up') else 0.0
            in_pool = 1.0 if code in pool_codes else 0.0
            is_pass = 1.0 if '특성' in str(card_obj.get('type') or '') else 0.0
            printed = catalog.encode_code(code)[1]
            shift = (
                (_num(card_obj.get('frame')) - printed[7] * 15.0) / 5.0 if printed[6] and card_obj.get('frame') is not None else 0.0,
                _num(card_obj.get('damage')) / 1000.0 - printed[10] if printed[9] and card_obj.get('damage') is not None else 0.0,
            )
        card_ids.append(cid)
        card_feats.append(cfeat)
        card_zones.append(ZONE_TO_ID[zone_name])
        card_flags.append([face_up, in_pool, recency, is_pass, *past, *shift, *link])

    # High-priority zones first: battle, hands, recent readies, lumen, ultimate, list, side, break
    for c in me_zones.get('battle') or []:
        if isinstance(c, dict):
            add_card(c, 'me_battle')
    for c in rival_zones.get('battle') or []:
        if isinstance(c, dict) and not c.get('hidden'):
            add_card(c, 'rival_battle')
    for c in me_hand:
        add_card(c, 'me_hand', **({'link': combo_view.opening(c)} if combo_view else {}))
    for c in known_rival_cards:
        add_card(c, 'rival_hand_known', **({'link': combo_view.opening(c, rival=True)} if combo_view else {}))
    # Recent rival readies (up to 4 most recent with exponential recency weight)
    for age, code in enumerate(reversed(rival_recent[-4:])):
        add_card(code, 'rival_recent_ready', recency=0.5 ** age)
    for age, entry in enumerate(reversed(history[-HISTORY_TOKENS:])):
        lead = (_num(entry.get('me_fp')) - _num(entry.get('rival_fp'))) / 10.0
        won = _battle_outcome(entry)
        now = 1.0 if fought and age == 0 else 0.0
        add_card(str(entry['me']), 'me_history', recency=0.85 ** age, past=(lead, won, now))
        add_card(str(entry['rival']), 'rival_history', recency=0.85 ** age, past=(-lead, -won, now))
    for c in me_zones.get('lumen') or []:
        if isinstance(c, dict):
            add_card(c, 'me_lumen')
    for c in rival_zones.get('lumen') or []:
        if isinstance(c, dict):
            add_card(c, 'rival_lumen')
    for c in me_zones.get('ultimate') or []:
        if isinstance(c, dict):
            add_card(c, 'me_ultimate')
    for c in rival_zones.get('ultimate') or []:
        if isinstance(c, dict):
            add_card(c, 'rival_ultimate')
    for c in me_zones.get('list') or []:
        if isinstance(c, dict):
            add_card(c, 'me_list')
    for c in rival_zones.get('list') or []:
        if isinstance(c, dict):
            add_card(c, 'rival_list')
    for c in me_zones.get('side') or []:
        if isinstance(c, dict) and c.get('code'):
            add_card(c, 'me_side')
    for c in me_zones.get('break') or []:
        if isinstance(c, dict):
            add_card(c, 'me_break')
    for c in rival_zones.get('break') or []:
        if isinstance(c, dict):
            add_card(c, 'rival_break')

    if card_ids:
        ids_arr = np.asarray(card_ids, dtype=np.int32)
        feats_arr = np.stack(card_feats, axis=0).astype(np.float32)
        zones_arr = np.asarray(card_zones, dtype=np.int32)
        flags_arr = np.asarray(card_flags, dtype=np.float32)
    else:
        ids_arr = np.zeros((1,), dtype=np.int32)
        feats_arr = np.zeros((1, CARD_FEAT_DIM), dtype=np.float32)
        zones_arr = np.zeros((1,), dtype=np.int32)
        flags_arr = np.zeros((1, CARD_FLAG_DIM), dtype=np.float32)

    return EncodedState(
        global_feats=global_feats,
        me_char_idx=me_char_idx,
        rival_char_idx=rival_char_idx,
        card_ids=ids_arr,
        card_feats=feats_arr,
        card_zones=zones_arr,
        card_flags=flags_arr,
    )


GLOBAL_FEAT_DIM = int(
    encode_state({'state': {}}, 'p1', CardCatalogEncoder({}, {}, np.zeros((1, CARD_FEAT_DIM), dtype=np.float32)))
    .global_feats.shape[0]
)
POOLED_STATE_DIM = GLOBAL_FEAT_DIM + 6 * CARD_FEAT_DIM

# 2: states stored as {'value': bool} are encoded (they were always 0 in version 1).
# 3: 대전 이력(구역 me_history·rival_history, 버릇 비율, 카드 표시 5칸)을 뒤에 덧붙였다. 새 칸은 모델 설정(num_zones,
#    global_feat_dim, card_flag_dim)이 받을 때만 쓰이므로 버전 2 모델의 출력은 그대로다.
FEATURE_VERSION = 2
# Global feature slots for me/rival active states (see encode_state); version-1 checkpoints
# never saw them non-zero, so their weights there are untrained init and get zeroed on load.
STATE_FEAT_OFFSET = 36 + len(PHASES) + 1 + len(PENDING_KINDS)
STATE_FEAT_SLICE = slice(STATE_FEAT_OFFSET, STATE_FEAT_OFFSET + 2 * len(ALL_STATES))
