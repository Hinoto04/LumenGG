# 자동 생성 파일: LumenConAI/features/card_dsl_encoder.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Card printed-stat + Effect DSL AST encoder for LumenConAI.

Encodes any Lumen Condenser card (including unseen/future cards and tokens) into a
dense, normalized float32 vector using its printed stats AND structured
``effect_definition`` JSON AST from LumenGG's ruleset.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any
import numpy as np

# Ordered vocabularies for deterministic DSL feature layout
CARD_TYPES = ('공격', '수비', '특수', '특성', '토큰')
ATTACK_POSITIONS = ('상단', '중단', '하단')
DEFENSE_JUDGMENTS = ('방어', '회피', '상쇄')
ABILITY_MODES = ('mandatory', 'optional', 'continuous', 'replacement')
ACTIVE_ZONES = ('battle', 'hand', 'list', 'lumen', 'side', 'break', 'passive', 'ultimate')

KEY_TRIGGERS = (
    'game_start', 'turn_start', 'turn_end', 'phase_start', 'phase_end', 'battle_end',
    'ready', 'use', 'before_judgment', 'hit', 'counter', 'clash', 'guard', 'dodge',
    'opponent_guard', 'opponent_dodge', 'opponent_hit', 'opponent_counter', 'opponent_clash',
    'combo', 'combo_end', 'catch', 'after_judgment', 'after_use',
    'damage_before', 'damage_after', 'card_broken', 'card_discarded', 'card_moved',
    'grab_negated', 'state_gained', 'state_lost', 'counter_changed',
)

KEY_EFFECT_OPS = (
    'deal_damage', 'change_hp', 'change_fp', 'reset_fp',
    'start_combo', 'modify_combo', 'end_combo',
    'grant_catch', 'end_catch', 'grant_flexible_use',
    'modify_stat', 'fix_speed', 'modify_damage', 'modify_judgment', 'modify_defense_judgments',
    'move_card', 'exchange_cards', 'draw', 'discard', 'break_card', 'break_cards', 'attach_card',
    'create_token', 'delete_token', 'gain_state', 'lose_state',
    'change_counter', 'set_counter', 'gain_shield', 'grant_effect_immunity',
    'prevent', 'negate', 'replace', 'skip_phase', 'repeat_phase', 'skip_get', 'replace_get',
    'copy_defense_judgments', 'copy_clash_judgments', 'invalidate_battle_card',
    'negate_battle_card_effects', 'guess_hand_parity', 'modify_hand_guess_categories',
    'force_ready', 'force_ready_first', 'force_designated_get',
    'request_choice', 'request_amount', 'choose_effect',
    'schedule', 'static_rule', 'end_battle', 'end_turn', 'win_game',
)

KEY_CONDITION_OPS = (
    'has_state', 'counter_at_least', 'zone_count', 'phase_is', 'card_matches',
    'battle_result', 'used_card', 'once_available',
)

KEY_PREVENT_KINDS = (
    'guard', 'clash', 'dodge', 'catch', 'combo', 'damage', 'get_card',
    'ready', 'use_card', 'break', 'counter_gain', 'fp_gain', 'grab_negation', 'card_effects',
)


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_judgment_field(val: Any) -> tuple[float, float, float]:
    """Parse hit/counter/guard field into (is_combo, has_numeric_fp, fp_norm)."""
    s = str(val or '').strip()
    if not s:
        return (0.0, 0.0, 0.0)
    if '콤보' in s:
        return (1.0, 0.0, 0.0)
    try:
        num = float(s)
        return (0.0, 1.0, max(-1.5, min(1.5, num / 10.0)))
    except ValueError:
        return (0.0, 0.0, 0.0)


def _extract_dsl_stats(ed: dict[str, Any]) -> dict[str, Any]:
    """Traverse a card's ``effect_definition`` AST and summarize all structured features."""
    triggers: set[str] = set()
    modes: set[str] = set()
    zones: set[str] = set()
    ops: set[str] = set()
    cond_ops: set[str] = set()
    prevents: set[str] = set()
    max_speed_boost = 0.0   # negative = faster
    max_speed_slow = 0.0    # positive = slower
    max_bonus_dmg = 0.0
    max_self_dmg = 0.0
    max_catch_speed = 0.0
    has_play_cond = 1.0 if ed.get('play_condition') else 0.0
    has_combo_rules = 1.0 if ed.get('combo_rules') else 0.0
    has_def_rules = 1.0 if ed.get('defense_rules') else 0.0
    has_def_cost = 0.0
    num_abilities = 0

    for rule in ed.get('defense_rules') or []:
        if isinstance(rule, dict) and rule.get('cost'):
            has_def_cost = 1.0

    for ab in ed.get('abilities') or []:
        if not isinstance(ab, dict):
            continue
        num_abilities += 1
        mode = str(ab.get('mode') or '')
        if mode:
            modes.add(mode)
        for z in ab.get('active_zones') or ():
            zones.add(str(z))
        trig = ab.get('trigger')
        if isinstance(trig, dict):
            if trig.get('event'):
                triggers.add(str(trig['event']))
            for ev in trig.get('events') or ():
                triggers.add(str(ev))
        elif isinstance(trig, str):
            triggers.add(trig)
        for trig_item in ab.get('triggers') or ():
            if isinstance(trig_item, dict):
                if trig_item.get('event'):
                    triggers.add(str(trig_item['event']))
                for ev in trig_item.get('events') or ():
                    triggers.add(str(ev))
            elif isinstance(trig_item, str):
                triggers.add(trig_item)

    def walk(node: Any) -> None:
        nonlocal max_speed_boost, max_speed_slow, max_bonus_dmg, max_self_dmg, max_catch_speed
        if isinstance(node, dict):
            op = node.get('op')
            if isinstance(op, str):
                if op in KEY_EFFECT_OPS:
                    ops.add(op)
                if op in KEY_CONDITION_OPS:
                    cond_ops.add(op)
                if op == 'prevent' and node.get('kind'):
                    prevents.add(str(node['kind']))
                elif op == 'modify_stat' and node.get('stat') in ('frame', 'speed'):
                    amt = _to_float(node.get('amount'), 0.0)
                    if amt < 0:
                        max_speed_boost = min(max_speed_boost, amt)
                    elif amt > 0:
                        max_speed_slow = max(max_speed_slow, amt)
                elif op == 'modify_damage':
                    amt = _to_float(node.get('amount'), 0.0)
                    if amt > 0:
                        max_bonus_dmg = max(max_bonus_dmg, amt)
                elif op == 'deal_damage':
                    amt = _to_float(node.get('amount'), 0.0)
                    tgt = node.get('target') or node.get('player')
                    if isinstance(tgt, dict) and tgt.get('controller'):
                        max_self_dmg = max(max_self_dmg, amt)
                    else:
                        max_bonus_dmg = max(max_bonus_dmg, amt)
                elif op == 'grant_catch':
                    ms = _to_float(node.get('max_speed'), 0.0)
                    if ms > 0:
                        max_catch_speed = max(max_catch_speed, ms)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(ed)
    return {
        'triggers': triggers,
        'modes': modes,
        'zones': zones,
        'ops': ops,
        'cond_ops': cond_ops,
        'prevents': prevents,
        'max_speed_boost': max_speed_boost,
        'max_speed_slow': max_speed_slow,
        'max_bonus_dmg': max_bonus_dmg,
        'max_self_dmg': max_self_dmg,
        'max_catch_speed': max_catch_speed,
        'has_play_cond': has_play_cond,
        'has_combo_rules': has_combo_rules,
        'has_def_rules': has_def_rules,
        'has_def_cost': has_def_cost,
        'num_abilities': num_abilities,
    }


def extract_card_features(card: dict[str, Any]) -> np.ndarray:
    """Convert one card dict (from ruleset or observation) into a fixed float32 vector."""
    feats: list[float] = []

    # 1. Card type one-hot + ultimate flag (6)
    ctype = str(card.get('type') or '')
    for t in CARD_TYPES:
        feats.append(1.0 if t in ctype else 0.0)
    feats.append(1.0 if card.get('ultimate') else 0.0)

    # 2. Core numeric stats: frame/speed, damage (5)
    frame_raw = card.get('frame')
    has_frame = 1.0 if frame_raw is not None and not isinstance(frame_raw, bool) else 0.0
    frame_val = _to_float(frame_raw, 0.0)
    dmg_raw = card.get('damage')
    has_dmg = 1.0 if dmg_raw is not None and not isinstance(dmg_raw, bool) else 0.0
    dmg_val = _to_float(dmg_raw, 0.0)
    feats.extend([
        has_frame,
        min(2.0, frame_val / 15.0) if has_frame else 0.0,
        max(0.0, (15.0 - frame_val) / 15.0) if has_frame else 0.0,  # speediness
        has_dmg,
        min(2.5, dmg_val / 1000.0) if has_dmg else 0.0,
    ])
    # Speed parity (important for Johan hand_guess_parity!) (2)
    if has_frame:
        fi = int(round(frame_val))
        feats.append(1.0 if fi % 2 == 1 else 0.0)  # odd
        feats.append(1.0 if fi % 2 == 0 else 0.0)  # even
    else:
        feats.extend([0.0, 0.0])

    # 3. Attack position one-hot (3)
    pos = str(card.get('pos') or '')
    for p in ATTACK_POSITIONS:
        feats.append(1.0 if p in pos else 0.0)

    # 4. Hit / Counter / Guard judgment fields (9)
    for field in ('hit', 'counter', 'guard'):
        feats.extend(_parse_judgment_field(card.get(field)))

    # 5. Defense judgment matrix g_top / g_mid / g_bot x (방어/회피/상쇄) + blank-defense flag (10)
    any_def_judge = 0.0
    for gf in ('g_top', 'g_mid', 'g_bot'):
        gval = str(card.get(gf) or '')
        for dj in DEFENSE_JUDGMENTS:
            hit = 1.0 if dj in gval else 0.0
            feats.append(hit)
            if hit:
                any_def_judge = 1.0
    is_special_blank_defense = 1.0 if ('수비' in ctype and any_def_judge == 0.0) else 0.0
    feats.append(is_special_blank_defense)

    # 6. Special printed keywords (그랩 + 위치별 회피/상쇄) (7)
    sp = str(card.get('special') or '')
    feats.append(1.0 if '그랩' in sp else 0.0)
    for p in ATTACK_POSITIONS:
        feats.append(1.0 if (p in sp and '회피' in sp) else 0.0)
        feats.append(1.0 if (p in sp and '상쇄' in sp) else 0.0)

    # 7. Effect DSL AST features
    ed = card.get('effect_definition') or {}
    dsl = _extract_dsl_stats(ed if isinstance(ed, dict) else {})
    feats.extend([
        min(1.0, dsl['num_abilities'] / 5.0),
        dsl['has_play_cond'],
        dsl['has_combo_rules'],
        dsl['has_def_rules'],
        dsl['has_def_cost'],
        min(1.5, -dsl['max_speed_boost'] / 8.0),
        min(1.5, dsl['max_speed_slow'] / 8.0),
        min(2.0, dsl['max_bonus_dmg'] / 500.0),
        min(2.0, dsl['max_self_dmg'] / 500.0),
        min(1.5, dsl['max_catch_speed'] / 12.0),
    ])
    for m in ABILITY_MODES:
        feats.append(1.0 if m in dsl['modes'] else 0.0)
    for z in ACTIVE_ZONES:
        feats.append(1.0 if z in dsl['zones'] else 0.0)
    for tr in KEY_TRIGGERS:
        feats.append(1.0 if tr in dsl['triggers'] else 0.0)
    for op in KEY_EFFECT_OPS:
        feats.append(1.0 if op in dsl['ops'] else 0.0)
    for cop in KEY_CONDITION_OPS:
        feats.append(1.0 if cop in dsl['cond_ops'] else 0.0)
    for pk in KEY_PREVENT_KINDS:
        feats.append(1.0 if pk in dsl['prevents'] else 0.0)

    return np.asarray(feats, dtype=np.float32)


CARD_FEAT_DIM = int(extract_card_features({}).shape[0])


@dataclass
class CardCatalogEncoder:
    """Vocabulary + precomputed DSL feature matrix for all cards in a ruleset."""

    card_to_idx: dict[str, int]
    char_to_idx: dict[str, int]
    card_features: np.ndarray  # shape: (num_cards + 1, CARD_FEAT_DIM), index 0 = <UNK>

    @classmethod
    def from_ruleset(cls, ruleset: dict[str, Any]) -> 'CardCatalogEncoder':
        cards = ruleset.get('cards') or {}
        chars = ruleset.get('characters') or {}

        sorted_codes = sorted(str(code) for code in cards.keys())
        card_to_idx = {code: i + 1 for i, code in enumerate(sorted_codes)}

        char_keys: set[str] = set()
        for cid, cinfo in chars.items():
            char_keys.add(str(cid))
            if isinstance(cinfo, dict):
                if cinfo.get('name'):
                    char_keys.add(str(cinfo['name']))
                if cinfo.get('key'):
                    char_keys.add(str(cinfo['key']))
        char_to_idx = {k: i + 1 for i, k in enumerate(sorted(char_keys))}

        feat_mat = np.zeros((len(sorted_codes) + 1, CARD_FEAT_DIM), dtype=np.float32)
        for code, idx in card_to_idx.items():
            feat_mat[idx] = extract_card_features(cards[code] or {})

        return cls(
            card_to_idx=card_to_idx,
            char_to_idx=char_to_idx,
            card_features=feat_mat,
        )

    @property
    def num_cards(self) -> int:
        return len(self.card_to_idx) + 1

    @property
    def num_chars(self) -> int:
        return len(self.char_to_idx) + 1

    def encode_code(self, code: str | None) -> tuple[int, np.ndarray]:
        if not code:
            return 0, self.card_features[0]
        idx = self.card_to_idx.get(str(code), 0)
        return idx, self.card_features[idx]

    def encode_card(self, card: dict[str, Any] | None) -> tuple[int, np.ndarray]:
        if not isinstance(card, dict):
            return 0, self.card_features[0]
        code = str(card.get('code') or '')
        idx = self.card_to_idx.get(code, 0)
        if idx > 0:
            return idx, self.card_features[idx]
        # Dynamic fallback for unseen / newly printed cards or tokens
        return 0, extract_card_features(card)

    def encode_char(self, char_key: Any) -> int:
        if char_key is None:
            return 0
        return self.char_to_idx.get(str(char_key), 0)

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        meta = {
            'card_feat_dim': CARD_FEAT_DIM,
            'card_to_idx': self.card_to_idx,
            'char_to_idx': self.char_to_idx,
        }
        np.savez_compressed(
            p,
            meta_json=np.asarray(json.dumps(meta, ensure_ascii=False)),
            card_features=self.card_features,
        )

    @classmethod
    def load(cls, path: str | Path) -> 'CardCatalogEncoder':
        data = np.load(path, allow_pickle=False)
        meta = json.loads(str(data['meta_json']))
        return cls(
            card_to_idx=meta['card_to_idx'],
            char_to_idx=meta['char_to_idx'],
            card_features=np.asarray(data['card_features'], dtype=np.float32),
        )
