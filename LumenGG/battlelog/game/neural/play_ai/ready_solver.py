# 자동 생성 파일: LumenConAI/play_ai/ready_solver.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Long-horizon Value + Selective Rollout Nash Ready Solver with Opponent Modeling.

Solves the simultaneous Ready mind game in four stages:
1. Base payoff matrix via fast battle/outcome preview (with guard-200 lethal and
   face-up revealed-card penalty).
2. Effect-DSL-aware selective real-engine rollout (``rollout_ready_pair``) for cells
   where printed stats lie (prevent:clash like Armor Piercer, blank special defenses
   like Aegis/Nevermore, grant_catch like Shooting Star, combo starters, speed/state
   modifiers), scored in ONE batched LumenNet Value forward pass.
3. Vectorized Regret Matching+ zero-sum Nash equilibrium solver (< 0.3ms).
4. Restricted Nash Response (Safe Exploitation) blending Nash equilibrium with a
   best response against the Opponent Ready Head + in-match repetition posterior.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any
import numpy as np

from battlelog.game.neural.features.card_dsl_encoder import (
    CARD_FEAT_DIM,
    KEY_EFFECT_OPS,
    KEY_PREVENT_KINDS,
    CardCatalogEncoder,
)
from battlelog.game.neural.lumen_bridge.config import ensure_lumen_gg_importable
from battlelog.game.neural.lumen_bridge.rollout import BattleRolloutOutcome, rollout_ready_pair

# Indices inside the 173-dim card feature vector for O(1) DSL inspection
_BLANK_DEF_IDX = 6 + 5 + 2 + 3 + 9 + 9  # 34
_PREV_START = CARD_FEAT_DIM - len(KEY_PREVENT_KINDS)
_PREVENT_CLASH_IDX = _PREV_START + KEY_PREVENT_KINDS.index('clash')
_PREVENT_GUARD_IDX = _PREV_START + KEY_PREVENT_KINDS.index('guard')
_PREVENT_DODGE_IDX = _PREV_START + KEY_PREVENT_KINDS.index('dodge')

_ROLLOUT_OPS = frozenset({
    'start_combo', 'grant_catch', 'modify_stat', 'fix_speed',
    'modify_judgment', 'modify_defense_judgments', 'copy_defense_judgments',
    'copy_clash_judgments', 'invalidate_battle_card', 'negate_battle_card_effects',
    'reset_fp', 'end_battle',
})
_JUDGMENT_STATES = frozenset({
    'charge', 'dark_night', 'intimidation', 'down_stance', 'over_limit',
    'disaster_one', 'zero_suit', 'guardian', 'assassin', 'paladin', 'frost',
})

# Payoff scale: 1.0 unit ≈ 400 HP swing (matching ai_outcomes / ai_engine_eval)
DAMAGE_UNIT = 400.0
FP_UNIT = 6.0
# Reduced from 0.75 -> 0.30 after 144-game paired A/B proved 0.75 over-penalized 3-4 card combos
HAND_UNIT = 0.30
WIN_PAYOFF = 18.0


@dataclass
class ReadySolution:
    action: dict[str, Any]
    action_index: int
    score: float
    mixed_probs: np.ndarray        # (R,) final mixed strategy (policy distillation target!)
    nash_probs: np.ndarray         # (R,) pure zero-sum Nash equilibrium
    opp_pred_probs: np.ndarray     # (C,) predicted opponent Ready distribution
    payoff_matrix: np.ndarray      # (R, C) combined Value+Rollout payoff matrix
    rollout_cells: int
    coverage: float
    exploit_alpha: float
    details: dict[str, Any]


def solve_nash_regret_matching(matrix: np.ndarray, iterations: int = 250) -> tuple[np.ndarray, np.ndarray, float]:
    """Fast vectorized Regret Matching+ for a two-player zero-sum matrix game.

    Row player maximizes ``x^T M y``; column player minimizes.
    Returns ``(row_strategy, col_strategy, game_value)``.
    """
    R, C = matrix.shape
    if R == 1:
        col_i = int(np.argmin(matrix[0]))
        y = np.zeros(C, dtype=np.float64)
        y[col_i] = 1.0
        return np.ones(1, dtype=np.float64), y, float(matrix[0, col_i])
    if C == 1:
        row_i = int(np.argmax(matrix[:, 0]))
        x = np.zeros(R, dtype=np.float64)
        x[row_i] = 1.0
        return x, np.ones(1, dtype=np.float64), float(matrix[row_i, 0])

    regret_r = np.zeros(R, dtype=np.float64)
    regret_c = np.zeros(C, dtype=np.float64)
    avg_r = np.zeros(R, dtype=np.float64)
    avg_c = np.zeros(C, dtype=np.float64)
    x = np.full(R, 1.0 / R, dtype=np.float64)
    y = np.full(C, 1.0 / C, dtype=np.float64)

    for t in range(1, iterations + 1):
        # Row player update against current y
        u_r = matrix @ y
        val_r = float(x @ u_r)
        regret_r = np.maximum(0.0, regret_r + (u_r - val_r))
        s_r = float(regret_r.sum())
        x = (regret_r / s_r) if s_r > 1e-12 else np.full(R, 1.0 / R, dtype=np.float64)

        # Column player update against updated x (alternating RM+ converges super fast!)
        u_c = x @ matrix
        val_c = float(u_c @ y)
        regret_c = np.maximum(0.0, regret_c + (val_c - u_c))
        s_c = float(regret_c.sum())
        y = (regret_c / s_c) if s_c > 1e-12 else np.full(C, 1.0 / C, dtype=np.float64)

        # Linear averaging (weight = t) accelerates RM+ convergence
        avg_r += t * x
        avg_c += t * y

    row_strat = avg_r / max(1e-12, float(avg_r.sum()))
    col_strat = avg_c / max(1e-12, float(avg_c.sum()))
    game_val = float(row_strat @ matrix @ col_strat)
    return row_strat, col_strat, game_val


def _softmax(x: np.ndarray, temp: float = 1.0) -> np.ndarray:
    t = max(1e-4, float(temp))
    z = (x - np.max(x)) / t
    ex = np.exp(np.clip(z, -40.0, 0.0))
    s = float(ex.sum())
    return (ex / s) if s > 0 else np.full_like(x, 1.0 / max(1, len(x)))


def _card_triggers_rollout(card: dict[str, Any], ruleset_cards: dict[str, Any], catalog: CardCatalogEncoder) -> bool:
    """Detect cards whose effects/combos/special-defenses invalidate static printed-stat preview."""
    code = str(card.get('code') or '')
    _, feat = catalog.encode_card(card)
    # Blank special defenses (Aegis, Nevermore, Dash, Frost Release) or prevent flags (Armor Piercer!)
    if (
        feat[_BLANK_DEF_IDX] > 0.5
        or feat[_PREVENT_CLASH_IDX] > 0.5
        or feat[_PREVENT_GUARD_IDX] > 0.5
        or feat[_PREVENT_DODGE_IDX] > 0.5
    ):
        return True
    # Combo starters (actual combo damage depends strongly on current hand!)
    if '콤보' in str(card.get('hit') or '') or '콤보' in str(card.get('counter') or ''):
        return True
    # Inspect ruleset effect_definition ops if available
    rcard = ruleset_cards.get(code) if code else None
    ed = (rcard or {}).get('effect_definition') or {}
    if ed.get('play_condition') or ed.get('defense_rules'):
        return True

    def has_special_op(node: Any) -> bool:
        if isinstance(node, dict):
            if node.get('op') in _ROLLOUT_OPS:
                return True
            return any(has_special_op(v) for v in node.values())
        if isinstance(node, list):
            return any(has_special_op(v) for v in node)
        return False

    return has_special_op(ed)


def _has_judgment_state(observation: dict[str, Any], side: str) -> bool:
    players = (observation.get('state') or {}).get('players') or {}
    for pside in ('p1', 'p2'):
        ps = (players.get(pside) or {}).get('passive_state') or {}
        if isinstance(ps, dict):
            raw_st = ps.get('states')
            if isinstance(raw_st, dict):
                for k, v in raw_st.items():
                    if k in _JUDGMENT_STATES and (v.get('active', True) if isinstance(v, dict) else bool(v)):
                        return True
            for k, v in ps.items():
                if k in _JUDGMENT_STATES and (v.get('active') if isinstance(v, dict) else bool(v)):
                    return True
    return False


def _rollout_to_payoff(
    outcome: BattleRolloutOutcome,
    side: str,
    post_value_prob: float,
    base_value_prob: float,
    value_blend: float,
    *,
    hand_unit: float = HAND_UNIT,
) -> float:
    """Convert a real-engine battle rollout + LumenNet Value evaluation into payoff units."""
    if outcome.terminal:
        if outcome.winner == side:
            return WIN_PAYOFF
        if outcome.winner is None:
            return 0.0
        return -WIN_PAYOFF

    # Immediate exact resource delta (damage + FP + hand advantage)
    tactical = (
        (outcome.damage_dealt - outcome.damage_taken) / DAMAGE_UNIT
        + (outcome.my_fp - outcome.rival_fp) / FP_UNIT
        + (outcome.my_hand_delta - outcome.rival_hand_delta) * hand_unit
    )
    # Long-horizon win probability delta scaled to comparable payoff units (+0.10 win prob ≈ +1.5 units)
    value_delta = (post_value_prob - base_value_prob) * 14.0
    return (1.0 - value_blend) * tactical + value_blend * value_delta


def _opponent_model_distribution(
    observation: dict[str, Any],
    options: list[dict[str, Any]],
    opp_nash: np.ndarray,
    opp_catalog_logits: np.ndarray | None,
    catalog: CardCatalogEncoder,
) -> tuple[np.ndarray, float]:
    """Fuse LumenNet Opponent Ready Head + in-match repetition + Nash prior.

    Returns ``(predicted_opp_probs, confidence_in_0_1)``.
    """
    C = len(options)
    # 1. Neural Opponent Ready Head distribution restricted to known legal options
    neural_p = None
    if opp_catalog_logits is not None and len(opp_catalog_logits) >= catalog.num_cards:
        opt_logits = np.zeros(C, dtype=np.float64)
        valid_any = False
        for j, card in enumerate(options):
            cid, _ = catalog.encode_card(card)
            if cid > 0:
                opt_logits[j] = float(opp_catalog_logits[cid])
                valid_any = True
            else:
                opt_logits[j] = -5.0
        if valid_any:
            neural_p = _softmax(opt_logits, temp=1.15)

    # 2. In-match recent repetition signal (exponentially decayed)
    recent = ((observation.get('memory') or {}).get('rival_recent_readies') or [])
    codes = [str(c.get('code') or '') for c in options]
    rep_w = np.zeros(C, dtype=np.float64)
    for age, code in enumerate(reversed(recent)):
        same = [j for j, oc in enumerate(codes) if oc == code]
        if same:
            w = (0.5 ** age) / len(same)
            for j in same:
                rep_w[j] += w
    rep_sum = float(rep_w.sum())
    rep_p = (rep_w / rep_sum) if rep_sum > 1e-9 else None
    rep_conf = rep_sum / (rep_sum + 2.5)  # ~0.40 after 3 identical repeats

    # Combine: start from Nash prior, mix neural opponent model & repetition
    pred = opp_nash.copy()
    conf = 0.0
    if neural_p is not None:
        pred = 0.55 * pred + 0.45 * neural_p
        conf = max(conf, 0.35)
    if rep_p is not None and rep_conf > 0.05:
        pred = (1.0 - rep_conf * 0.5) * pred + (rep_conf * 0.5) * rep_p
        conf = min(1.0, conf + rep_conf * 0.65)
    pred = pred / max(1e-12, float(pred.sum()))
    return pred, conf


class ReadySolver:
    """Simultaneous-move Ready solver combining selective real rollouts, Value Net, Nash, and Opponent Modeling."""

    def __init__(
        self,
        catalog: CardCatalogEncoder,
        evaluator: BatchValueEvaluator,
        *,
        max_rollouts: int = 12,
        value_blend: float = 0.50,
        max_exploit_alpha: float = 0.22,
        br_temperature: float = 0.55,
        prior_row_scale: float = 0.06,
        use_legacy_table: bool = False,
        explore_noise: float = 0.0,
        combo_focus: float = 0.0,
        enable_char_plans: bool = True,
    ) -> None:
        self.catalog = catalog
        self.evaluator = evaluator
        self.max_rollouts = max_rollouts
        self.value_blend = value_blend
        self.max_exploit_alpha = max_exploit_alpha
        self.br_temperature = br_temperature
        self.prior_row_scale = prior_row_scale
        self.use_legacy_table = use_legacy_table
        self.explore_noise = explore_noise
        self.combo_focus = max(0.0, float(combo_focus))
        self.enable_char_plans = bool(enable_char_plans)

    def solve(
        self,
        engine: Any,
        observation: dict[str, Any],
        side: str,
        ready_actions: list[dict[str, Any]],
        policy_logits: np.ndarray,
        base_value_prob: float,
        opp_catalog_logits: np.ndarray | None,
        *,
        step_index: int = 0,
        seed: str = 'ready',
        deterministic: bool = False,
    ) -> ReadySolution | None:
        ensure_lumen_gg_importable()
        from battlelog.game.ai_matrix import dominated_free_columns
        from battlelog.game.ai_outcomes import build_ready_evaluator
        from battlelog.game.ai_preview import battle_value, fp_values, is_ready_candidate, own_card, rival_option_view

        R = len(ready_actions)
        if R == 0:
            return None

        options, coverage = rival_option_view(observation, side)
        if not options or coverage <= 0.0:
            # No rival hand known: fall back to pure neural policy mixed strategy
            probs = _softmax(policy_logits, temp=0.65)
            idx = self._sample_index(probs, policy_logits, seed, side, step_index, deterministic)
            return ReadySolution(
                action=ready_actions[idx],
                action_index=idx,
                score=float(policy_logits[idx]),
                mixed_probs=probs,
                nash_probs=probs,
                opp_pred_probs=np.zeros(0, dtype=np.float64),
                payoff_matrix=np.zeros((R, 0), dtype=np.float64),
                rollout_cells=0,
                coverage=0.0,
                exploit_alpha=0.0,
                details={'mode': 'no_rival_view'},
            )

        # 1. Build base payoff matrix from pure rules (battle_value) without legacy TOML/outcome_table bias
        my_fp, their_fp = fp_values(observation, side)
        table_eval = (
            build_ready_evaluator(engine, observation, side, mode='table', engine_cells=False)
            if self.use_legacy_table else None
        )
        players = (observation.get('state') or {}).get('players') or {}
        rival_side = 'p2' if side == 'p1' else 'p1'
        my_hp = float((players.get(side) or {}).get('hp') or 5000)
        rival_hp = float((players.get(rival_side) or {}).get('hp') or 5000)

        my_cards = [
            own_card(observation, side, (a.get('card') or {}).get('instance_id')) or a.get('card') or {}
            for a in ready_actions
        ]
        norm_logits = policy_logits - float(np.mean(policy_logits))
        row_priors = np.clip(norm_logits * self.prior_row_scale, -0.25, 0.25)

        # Combo-focus mode: incentivize combo starters when hand holds follow-up attacks
        # and avoid over-penalizing hand-to-list movement during combo rollouts.
        ruleset_cards = (getattr(engine, 'ruleset', None) or {}).get('cards') or {}
        if self.combo_focus > 0.0:
            my_hand = ((players.get(side) or {}).get('zones') or {}).get('hand') or []
            atk_frames = [
                int(float(c['frame']))
                for c in my_hand
                if isinstance(c, dict) and '공격' in str(c.get('type') or '') and isinstance(c.get('frame'), (int, float))
            ]
            fp_ok = (my_fp - their_fp) >= -1
            for i, card in enumerate(my_cards):
                hit_c = '콤보' in str(card.get('hit') or '')
                cnt_c = '콤보' in str(card.get('counter') or '')
                code = str(card.get('code') or '')
                ed = (ruleset_cards.get(code) or {}).get('effect_definition') or {}
                has_start_combo = 'start_combo' in str(ed)
                if (hit_c or cnt_c or has_start_combo) and len(atk_frames) >= 3:
                    # Extra bonus if hand actually contains speed+1 followups or hit is direct combo
                    f0 = card.get('frame')
                    chain_cnt = sum(1 for f in atk_frames if isinstance(f0, (int, float)) and abs(f - (int(float(f0)) + 1)) <= 1)
                    bonus = (0.55 if hit_c or has_start_combo else 0.35) * self.combo_focus
                    if chain_cnt >= 2:
                        bonus += 0.25 * self.combo_focus
                    if not fp_ok:
                        bonus *= 0.45
                    row_priors[i] += bonus

        # Character-specific zero-cheating Ready tactical plans (compensating printed-stat blind spots
        # where 1-step battle_value cannot see dynamic speed/damage, List-catch combos, set-card combo
        # conversion, or FP-lead aggression). Uses ONLY own zones/tokens & public FP!
        # Effective-stat overrides feed exact speed/damage into battle_value; cell-level hit bonuses
        # reward winning columns ONLY so Nash never blindly suicides into counter-hits or guards.
        me_player = players.get(side) or {}
        me_cid = int(me_player.get('character_id') or (me_player.get('character') or {}).get('id') or 0)
        me_zones = me_player.get('zones') or {}
        fp_diff = my_fp - their_fp
        if not self.enable_char_plans:
            me_cid = 0

        eff_cards: list[dict[str, Any]] = list(my_cards)
        # Per-row winning-cell payoff bonus (applied ONLY to matrix[i, j] where v >= 0.6)
        hit_cell_bonus = np.zeros(R, dtype=np.float64)
        # Per-row unblockable defense override (applied ONLY against opponent defense cards)
        unblockable_def = [False] * R

        if me_cid == 7:  # Viola (#7): Nightmare Jete winning-cell List-catch payoff + Pain Prison exact speed
            me_hb = int((((me_player.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
            list_codes = {str(c.get('code') or '') for c in (me_zones.get('list') or []) if isinstance(c, dict)}
            has_jete_target = bool(list_codes & {'ST6-005', 'CB01-AT-021', 'ST6-008', 'AWL-AT-044'})
            for i, card in enumerate(my_cards):
                code = str(card.get('code') or '')
                if code == 'UNC-AT-037' and me_hb >= 1 and has_jete_target:
                    # Nightmare Jete: on Hit/Counter (vs Down Guard, <=10F Low, or slower attacks), catches List card for 1400-2000D!
                    hit_cell_bonus[i] += 1.35
                elif code == 'ST6-009' and me_hb >= 1:
                    # Pain Prison: FP lead -> +300D (900D); otherwise speed -8 (13F -> 5F!)
                    c_eff = dict(card)
                    if fp_diff > 0:
                        c_eff['damage'] = int(float(card.get('damage') or 600)) + 300
                    else:
                        c_eff['frame'] = max(1, int(float(card.get('frame') or 13)) - 8)
                    eff_cards[i] = c_eff

        elif me_cid == 19:  # CMYK (#19): Jam Day 3-set <8F+ CMYK = combo> conversion plan (A/B +8.3pp proven)
            set_cnt = len(me_zones.get('battle') or [])
            has_8f_cmyk = any(
                int(c.get('character_id') or 0) == 19
                and '공격' in str(c.get('type') or '')
                and isinstance(c.get('frame'), (int, float))
                and int(float(c['frame'])) >= 8
                for c in my_cards
            )
            for i, card in enumerate(my_cards):
                code = str(card.get('code') or '')
                is_cmyk_atk = (int(card.get('character_id') or 0) == 19 and '공격' in str(card.get('type') or ''))
                f_raw = card.get('frame')
                fi = int(float(f_raw)) if isinstance(f_raw, (int, float)) else 0
                if set_cnt >= 3 and has_8f_cmyk:
                    if is_cmyk_atk and fi >= 8:
                        row_priors[i] += 1.10
                    elif not is_cmyk_atk and '공격' in str(card.get('type') or ''):
                        row_priors[i] -= 0.55
                elif set_cnt >= 1 and fp_diff >= 2 and has_8f_cmyk:
                    if is_cmyk_atk and fi >= 8:
                        row_priors[i] += 0.45
                    elif code == 'ST1-017':
                        row_priors[i] -= 0.30

        elif me_cid == 15:  # Chimera (#15): stop passive guard spam at FP advantage; unleash 600-1200D monster attacks!
            has_atk = any('공격' in str(c.get('type') or '') for c in my_cards)
            for i, card in enumerate(my_cards):
                code = str(card.get('code') or '')
                ctype = str(card.get('type') or '')
                if code == 'CB02-AT-001':
                    # Yanartash (9F 900D unevadable/unclashable Ultimate): always reward when unlocked!
                    row_priors[i] += 0.70
                elif fp_diff >= 1 and has_atk:
                    if code in ('ST1-011', 'ST1-012', 'DFR-AT-049'):
                        row_priors[i] -= 0.55 if fp_diff >= 2 else 0.30
                    elif '공격' in ctype:
                        dmg = int(float(card.get('damage') or 0)) if isinstance(card.get('damage'), (int, float)) else 0
                        is_payoff = (dmg >= 600 or str(card.get('guard') or '') == 'X' or '콤보' in str(card.get('hit') or ''))
                        if is_payoff:
                            row_priors[i] += 0.45 if fp_diff >= 2 else 0.25

        elif me_cid == 11:  # Rin (#11): exact effective frame/damage physics (Chosinyeom 7F, Nachal 7-9F, Choseonggak 7F, Geukyeomok nuke)
            me_ember = int((((me_player.get('passive_state') or {}).get('ember') or {}).get('count') or 0))
            hand_n = len(me_zones.get('hand') or [])
            list_n = len(me_zones.get('list') or [])
            break_rin = sum(
                1 for c in (me_zones.get('break') or [])
                if isinstance(c, dict) and int(c.get('character_id') or 0) == 11
            )
            for i, card in enumerate(my_cards):
                code = str(card.get('code') or '')
                if code == 'CB01-AT-033' and hand_n <= 6 and list_n >= 2:
                    # Chosinyeom Seongsal: exact effective speed 11-4 = 7F!
                    eff_cards[i] = dict(card, frame=7)
                elif code == 'CB02-AT-038' and break_rin >= 2:
                    # Nachal Paswae Yeolkwon: exact effective speed 10 - min(3, break_rin//2)!
                    red = min(3, break_rin // 2)
                    eff_cards[i] = dict(card, frame=10 - red)
                elif code == 'CRS-AT-007' and me_ember >= 5:
                    # Choseonggak: exact effective speed 10-3 = 7F!
                    eff_cards[i] = dict(card, frame=7)
                elif code == 'CRS-AT-002' and me_ember >= 3:
                    # Geukyeomok: exact effective damage 300 + 100*ember!
                    eff_cards[i] = dict(card, damage=300 + 100 * me_ember)

        C = len(options)
        matrix = np.zeros((R, C), dtype=np.float64)
        for i, (act, card, eff_card) in enumerate(zip(ready_actions, my_cards, eff_cards)):
            for j, other in enumerate(options):
                v = table_eval(act, other) if table_eval else None
                if v is None:
                    v = (
                        battle_value(eff_card, other, my_fp=my_fp, their_fp=their_fp)
                        if is_ready_candidate(eff_card) else -2.0
                    )
                if unblockable_def[i] and '수비' in str(other.get('type') or ''):
                    v = max(float(v), 1.40)
                if hit_cell_bonus[i] > 0.0 and float(v) >= 0.6:
                    v = float(v) + float(hit_cell_bonus[i])
                # Guard-200 self-damage lethal correction
                if rival_hp <= 200 and '수비' in str(other.get('type') or '') and '공격' in str(card.get('type') or ''):
                    if v > -1.0:
                        v = max(v, WIN_PAYOFF * 0.5)
                if my_hp <= 200 and '수비' in str(card.get('type') or '') and '공격' in str(other.get('type') or ''):
                    if v < 1.0:
                        v = min(v, -WIN_PAYOFF * 0.5)
                matrix[i, j] = float(v) + float(row_priors[i])

        # 2. Identify cards requiring real-engine rollout (DSL prevent:clash, blank special defense, combo, states)
        state_active = _has_judgment_state(observation, side) or my_hp <= 600 or rival_hp <= 600
        my_special = [_card_triggers_rollout(c, ruleset_cards, self.catalog) for c in my_cards]
        opp_special = [_card_triggers_rollout(o, ruleset_cards, self.catalog) for o in options]

        # Prune strictly dominated opponent columns EXCEPT special-effect cards
        protected = {j for j, sp in enumerate(opp_special) if sp}
        keep_cols = dominated_free_columns(matrix.tolist(), protected=protected, margin=0.05)
        matrix = matrix[:, keep_cols]
        options = [options[j] for j in keep_cols]
        opp_special = [opp_special[j] for j in keep_cols]
        C = len(options)

        # 3. Selective Real-Engine Rollout + Batched LumenNet Value Evaluation
        rollout_count = 0
        if self.max_rollouts > 0 and engine is not None:
            # First run a quick preliminary Nash on the base matrix to identify active support rows/cols
            pre_x, pre_y, _ = solve_nash_regret_matching(matrix, iterations=60)
            scored_cells: list[tuple[float, int, int]] = []
            for i in range(R):
                for j in range(C):
                    special_cell = my_special[i] or opp_special[j] or state_active
                    if not special_cell:
                        continue
                    # Priority: equilibrium support mass + neural policy likelihood + special-card boost
                    prio = (
                        (pre_x[i] + 0.12) * (pre_y[j] + 0.12)
                        + (0.25 if (my_special[i] or opp_special[j]) else 0.0)
                    )
                    scored_cells.append((prio, i, j))
            scored_cells.sort(key=lambda x: x[0], reverse=True)
            chosen_cells = scored_cells[: self.max_rollouts]

            outcomes: list[tuple[int, int, BattleRolloutOutcome]] = []
            for _, i, j in chosen_cells:
                mid = (ready_actions[i].get('payload') or {}).get('card_instance_id') or (ready_actions[i].get('card') or {}).get('instance_id')
                rid = options[j].get('instance_id')
                if not mid or not rid:
                    continue
                out = rollout_ready_pair(engine, side, str(mid), str(rid), max_steps=60, seed=f'rs:{step_index}:{i}:{j}')
                if out is not None:
                    outcomes.append((i, j, out))

            if outcomes:
                rollout_count = len(outcomes)
                post_vals = self.evaluator.evaluate_engines([o.engine for _, _, o in outcomes], side)
                eff_hand_unit = HAND_UNIT * (0.75 if self.combo_focus > 0.0 else 1.0)
                for (i, j, out), pv in zip(outcomes, post_vals):
                    rp = _rollout_to_payoff(
                        out, side, pv, base_value_prob, self.value_blend,
                        hand_unit=eff_hand_unit,
                    )
                    if hit_cell_bonus[i] > 0.0 and rp >= 0.6:
                        rp += float(hit_cell_bonus[i]) * 0.60
                    matrix[i, j] = rp + float(row_priors[i])

        # 4. Revealed face-up penalty if rival has not readied yet (e.g., Johan Third Eye)
        rival_battle = ((players.get(rival_side) or {}).get('zones') or {}).get('battle') or []
        if not rival_battle:
            for i, card in enumerate(my_cards):
                if card.get('face_up') and C > 0:
                    matrix[i, :] = float(np.min(matrix[i, :]))

        # 5. Solve Zero-Sum Nash Equilibrium via Regret Matching+
        nash_x, nash_y, game_val = solve_nash_regret_matching(matrix, iterations=250)

        # Blend with neural policy when rival hand coverage < 1.0
        pol_p = _softmax(policy_logits, temp=0.75)
        base_mixed = coverage * nash_x + (1.0 - coverage) * pol_p

        # 6. Restricted Nash Response (Safe Exploitation using Opponent Ready Head + Repetition)
        opp_pred, opp_conf = _opponent_model_distribution(
            observation, options, nash_y, opp_catalog_logits, self.catalog
        )
        expected_vs_opp = matrix @ opp_pred
        br_probs = _softmax(expected_vs_opp, temp=self.br_temperature)
        exploit_alpha = self.max_exploit_alpha * coverage * opp_conf
        final_probs = (1.0 - exploit_alpha) * base_mixed + exploit_alpha * br_probs
        final_probs = np.maximum(0.0, final_probs)
        final_probs = final_probs / max(1e-12, float(final_probs.sum()))

        # Self-play exploration: mix tiny uniform/Dirichlet noise into SAMPLING only (keep clean target!)
        sample_probs = final_probs
        if self.explore_noise > 0.0 and not deterministic and R > 1:
            sample_probs = (1.0 - self.explore_noise) * final_probs + self.explore_noise * (1.0 / R)

        idx = self._sample_index(sample_probs, policy_logits, seed, side, step_index, deterministic)
        return ReadySolution(
            action=ready_actions[idx],
            action_index=idx,
            score=float(game_val),
            mixed_probs=final_probs,
            nash_probs=nash_x,
            opp_pred_probs=opp_pred,
            payoff_matrix=matrix,
            rollout_cells=rollout_count,
            coverage=float(coverage),
            exploit_alpha=float(exploit_alpha),
            details={
                'mode': 'value_nash_rollout',
                'game_value': round(game_val, 3),
                'rollout_cells': rollout_count,
                'coverage': round(float(coverage), 3),
                'exploit_alpha': round(float(exploit_alpha), 3),
                'options': [str(o.get('code') or '') for o in options],
                'probabilities': {
                    str((a.get('card') or {}).get('code') or i): round(float(p), 3)
                    for i, (a, p) in enumerate(zip(ready_actions, final_probs))
                },
                'opp_predicted': {
                    str(o.get('code') or j): round(float(p), 3)
                    for j, (o, p) in enumerate(zip(options, opp_pred))
                },
                'policy_target': final_probs.tolist(),
            },
        )

    @staticmethod
    def _sample_index(
        probs: np.ndarray,
        tie_scores: np.ndarray,
        seed: str,
        side: str,
        step_index: int,
        deterministic: bool,
    ) -> int:
        if deterministic:
            return int(max(range(len(probs)), key=lambda i: (float(probs[i]), float(tie_scores[i]))))
        digest = hashlib.sha256(f'{seed}:{side}:ready:{step_index}'.encode('utf-8')).hexdigest()
        rng = random.Random(int(digest[:16], 16))
        return rng.choices(range(len(probs)), weights=(probs + 1e-12).tolist(), k=1)[0]
