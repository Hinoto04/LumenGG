# 자동 생성 파일: LumenConAI/play_ai/tactical_search.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Value-guided tactical search for Combo, Catch, Get, and Effect decisions.

Every tactical search returns ``(chosen_candidate, score, target_probs)`` so
pure neural self-play RL can distill search-improved probability distributions
into LumenNet's Policy Head across ALL 5 phases — not only Ready!
"""

from __future__ import annotations

from typing import Any
import hashlib
import math
import random
import numpy as np

from battlelog.game.neural.features import (
    MAX_STATE_CARDS,
    CardCatalogEncoder,
    CandidateAction,
    encode_state,
    expand_legal_candidates,
)
from battlelog.game.neural.lumen_bridge.fast_engine import _pick_acting_side
from battlelog.game.neural.lumen_bridge.rollout import step_one_candidate

COMBO_ACTION_TYPES = frozenset({
    'play_combo_card',
    'play_combo_pair',
    'play_combo_sequence',
    'select_combo_first',
    'select_combo_followup',
    'cancel_combo_first',
    'end_combo',
})


def _softmax_masked(scores: np.ndarray, valid_mask: np.ndarray, temp: float) -> np.ndarray:
    t = max(1e-4, float(temp))
    out = np.zeros_like(scores, dtype=np.float32)
    if not np.any(valid_mask):
        return out
    vals = scores[valid_mask]
    shifted = (vals - np.max(vals)) / t
    ex = np.exp(np.clip(shifted, -40.0, 0.0))
    s = float(np.sum(ex))
    out[valid_mask] = (ex / s) if s > 0 else (1.0 / len(vals))
    return out


def _pick_from_probs(
    probs: np.ndarray,
    *,
    explore_temp: float,
    seed: str,
    tag: str,
) -> int:
    if explore_temp <= 0.0 or float(np.sum(probs)) <= 0.0:
        return int(np.argmax(probs))
    # True exploration: mix bounded uniform noise over valid searched actions
    # (explore_temp in [0, 1] -> up to 25% exploration mass over evaluated candidates)
    valid = probs > 1e-9
    n_valid = int(np.sum(valid))
    if n_valid <= 1:
        return int(np.argmax(probs))
    eps = min(0.25, max(0.0, float(explore_temp) * 0.30))
    uniform = np.where(valid, 1.0 / n_valid, 0.0).astype(np.float64)
    p = (1.0 - eps) * probs.astype(np.float64) + eps * uniform
    p = p / max(1e-12, float(np.sum(p)))
    digest = hashlib.sha256(f'{seed}:{tag}'.encode('utf-8')).hexdigest()
    rng = random.Random(int(digest[:16], 16))
    return rng.choices(range(len(p)), weights=p.tolist(), k=1)[0]


def _combo_hand_empty_penalty(engine: Any, side: str) -> float:
    if engine is None or engine.engine_state.get('status') != 'running':
        return 0.0

    hand = (((engine.state.get('players') or {}).get(side) or {}).get('zones') or {}).get('hand') or []
    return 0.12 if len(hand) == 0 else 0.0


def _has_combo_actions(engine: Any, side: str) -> bool:
    for a in engine.list_legal_actions(side):
        if a.get('type') in COMBO_ACTION_TYPES:
            return True
    return False


def _is_combo_continuable(engine: Any, side: str) -> bool:
    """True if ``side`` can continue a combo directly OR via an in-combo effect decision.

    Crucial for Paladin list-fetch (Rita), Drift Conversion (Delphi/generic),
    Thief Gimmick / Madness (Keith), and Trial Slash mid-combo decisions.
    """
    if engine is None or engine.engine_state.get('status') != 'running':
        return False
    if _has_combo_actions(engine, side):
        return True
    in_combo = (engine.engine_state.get('combo') is not None) or (str((engine.state or {}).get('phase') or '') == 'combo')
    if in_combo:
        actor, actions = _pick_acting_side(engine)
        if actor == side and any(a.get('type') == 'submit_decision' for a in actions):
            return True
    return False


def _sort_combo_subcands(
    sub_cands: list[CandidateAction],
    sim: Any = None,
    side: str | None = None,
) -> list[CandidateAction]:
    """Prioritize high-damage / free-zone / smart-decision actions so deep 5-6 card combos never truncate."""
    pend = (sim.engine_state.get('pending_decision') or {}) if sim is not None else {}
    pkind = str(pend.get('kind') or '')
    psrc = str((pend.get('source') or {}).get('card_code') or '')

    # Identify instance_ids currently in list/hand/side for decision-smart sorting
    hand_iids: set[str] = set()
    list_iids: set[str] = set()
    side_special_iids: set[str] = set()
    if sim is not None and side is not None:
        zones = (((sim.state or {}).get('players') or {}).get(side) or {}).get('zones') or {}
        hand_iids = {str(c.get('instance_id') or '') for c in (zones.get('hand') or [])}
        list_iids = {str(c.get('instance_id') or '') for c in (zones.get('list') or [])}
        for c in (zones.get('side') or []):
            if c.get('code') in ('ST1-005', 'CRS-AT-054'):
                side_special_iids.add(str(c.get('instance_id') or ''))

    def _key(c: CandidateAction) -> tuple[int, int]:
        atype = str(c.action.get('type') or '')
        if atype == 'submit_decision':
            sels = (c.selections or {}).get('selected') or []
            if not isinstance(sels, list):
                sels = [sels]
            sels_str = [str(x) for x in sels]
            if c.semantic_type == 'decision_accept':
                return (4, 2000)
            if c.semantic_type == 'decision_decline':
                return (4, 500)
            if pkind == 'break_replenish':
                # Avoid pulling side-combo cards (e.g. Nia's Rai Chop / Drift Conversion) out of side
                pulls_key_side = any(s in side_special_iids for s in sels_str)
                return (4, 800 if pulls_key_side else 1500)
            if psrc == 'ST1-PS1' and pkind == 'effect_choice':
                # Nia Overlimit trait: send from List rather than sacrificing Hand combo cards!
                from_list = any(s in list_iids for s in sels_str)
                from_hand = any(s in hand_iids for s in sels_str)
                return (4, 1600 if from_list else (700 if from_hand else 1100))
            if psrc == 'CB01-AT-008' and pkind == 'effect_choice':
                # Nia Rai Gatling: prefer sending 3 cards to ignite Overlimit +100D
                return (4, 1200 + len(sels_str) * 200)
            if c.semantic_type == 'decision_order':
                return (4, 1000)
            return (3, 1000 + len(sels_str) * 50)
        if atype == 'end_combo':
            return (2, 0)
        card = c.action.get('card') if isinstance(c.action.get('card'), dict) else {}
        dmg = int(card.get('damage') or 0) if isinstance(card.get('damage'), (int, float)) else 0
        txt = str(card.get('text') or '')
        sz = str(c.action.get('source_zone') or '')
        # Reward free list/side combo plays (e.g. Dust Sweep -> List Air Slash Kick, SPG -> Side Rai Chop)
        zone_bonus = 280 if sz in ('list', 'side') else 0
        fx = 180 if ('보정' in txt or '콤보 시' in txt or '데미지+' in txt or '토큰' in txt) else 0
        return (1, dmg + fx + zone_bonus)

    return sorted(sub_cands, key=_key, reverse=True)


def search_combo_tree(
    engine: Any,
    side: str,
    candidates: list[CandidateAction],
    evaluator: BatchValueEvaluator,
    *,
    max_depth: int = 7,
    beam_width: int = 8,
    explore_temp: float = 0.0,
    combo_focus: float = 0.0,
    seed: str = 'combo',
) -> tuple[CandidateAction, float, np.ndarray]:
    """Beam search over legal combo continuations maximizing card-efficient post-combo win probability.

    Follows BOTH direct combo actions AND in-combo ``submit_decision`` windows
    (e.g. Drift Conversion side-break, Paladin list-fetch, Thief Gimmick list-combo,
    Nia Overlimit / Super Perfect Genius side-play, Jezebel Blood Echo, Viola Matude),
    counting actual combo cards separately from intermediate decision prompts so 5-6 card
    comeback kill chains (which can span 15-20 engine steps) are fully explored.

    Returns ``(chosen_first_candidate, best_value, soft_target_probs)``.
    """
    n = len(candidates)
    best_per_root = np.full((n,), -1e9, dtype=np.float32)
    valid_root = np.zeros((n,), dtype=np.bool_)
    rival = 'p2' if side == 'p1' else 'p1'
    players0 = (engine.state or {}).get('players') or {}
    rival_hp0 = float((players0.get(rival) or {}).get('hp') or 0)
    my_hp0 = float((players0.get(side) or {}).get('hp') or 0)
    my_hand0 = len(((players0.get(side) or {}).get('zones') or {}).get('hand') or [])
    my_hb0 = int((((players0.get(side) or {}).get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0)

    # Track (root_idx, engine_sim, combo_cards_played)
    frontier: list[tuple[int, Any, int]] = []
    finished: list[tuple[int, Any]] = []

    for r_idx, cand in enumerate(candidates):
        atype = cand.action.get('type')
        if atype == 'cancel_combo_first':
            continue
        nxt = step_one_candidate(engine, side, cand.action, cand.selections, seed='combo-d0')
        if nxt is None:
            continue
        valid_root[r_idx] = True
        if nxt.engine_state.get('status') != 'running':
            if nxt.engine_state.get('winner') == side:
                probs = np.zeros((n,), dtype=np.float32)
                probs[r_idx] = 1.0
                return cand, 1.0, probs  # Immediate lethal!
            finished.append((r_idx, nxt))
            continue
        done = (atype == 'end_combo') or not _is_combo_continuable(nxt, side)
        cards_inc = 1 if atype in ('select_combo_first', 'select_combo_followup', 'play_combo_card') else 0
        if done:
            finished.append((r_idx, nxt))
        else:
            frontier.append((r_idx, nxt, cards_inc))

    max_total_steps = max(max_depth * 3, 18)
    for step_iter in range(1, max_total_steps):
        if not frontier:
            break
        if len(frontier) > beam_width:
            vals = evaluator.evaluate_engines([item[1] for item in frontier], side)
            # Keep frontier ranked by blended value + immediate damage progress + in-flight decision survival,
            # guaranteeing root diversity so multi-decision starters (e.g. Nia Rai Gatling, Keith Impossible Exit)
            # are never pruned before their effect resolves!
            scored_front = []
            for v, item in zip(vals, frontier):
                _, sim, _ = item
                rhp = float((((sim.state or {}).get('players') or {}).get(rival) or {}).get('hp') or 0)
                dmg_so_far = max(0.0, rival_hp0 - rhp)
                in_dec = 0.035 if sim.engine_state.get('pending_decision') is not None else 0.0
                scored_front.append((float(v) + (dmg_so_far / 1000.0) * 0.07 + in_dec, item))
            scored_front.sort(key=lambda x: x[0], reverse=True)
            picked_front: list[tuple[int, Any, int]] = []
            seen_roots: set[int] = set()
            leftover: list[tuple[int, Any, int]] = []
            for _, item in scored_front:
                if item[0] not in seen_roots and len(picked_front) < beam_width:
                    seen_roots.add(item[0])
                    picked_front.append(item)
                else:
                    leftover.append(item)
            if len(picked_front) < beam_width:
                picked_front.extend(leftover[: beam_width - len(picked_front)])
            frontier = picked_front

        next_frontier: list[tuple[int, Any, int]] = []
        for r_idx, sim, cards_played in frontier:
            if cards_played >= max_depth:
                finished.append((r_idx, sim))
                continue
            actor, actions = _pick_acting_side(sim)
            if actor != side or not actions:
                finished.append((r_idx, sim))
                continue
            obs = sim.observe(side, include_memory=True)
            sub_cands = expand_legal_candidates(obs, side, max_multi_subsets=12)
            if not sub_cands:
                finished.append((r_idx, sim))
                continue
            is_dec_step = (sim.engine_state.get('pending_decision') is not None)
            pkind = str((sim.engine_state.get('pending_decision') or {}).get('kind') or '')
            # Tight branching on intermediate decisions (1 for effect_order, 3 for other decisions) keeps 20-step search fast!
            branch_cap = 1 if (is_dec_step and pkind == 'effect_order') else (3 if is_dec_step else 10)
            for sc in _sort_combo_subcands(sub_cands, sim=sim, side=side)[:branch_cap]:
                satype = sc.action.get('type')
                if satype == 'cancel_combo_first':
                    continue
                nxt = step_one_candidate(sim, side, sc.action, sc.selections, seed=f'combo-s{step_iter}')
                if nxt is None:
                    continue
                if nxt.engine_state.get('status') != 'running':
                    if nxt.engine_state.get('winner') == side:
                        probs = np.zeros((n,), dtype=np.float32)
                        probs[r_idx] = 1.0
                        return candidates[r_idx], 1.0, probs  # Lethal combo line!
                    finished.append((r_idx, nxt))
                    continue
                done = (satype == 'end_combo') or not _is_combo_continuable(nxt, side)
                inc = 1 if satype in ('select_combo_first', 'select_combo_followup', 'play_combo_card') else 0
                if done:
                    finished.append((r_idx, nxt))
                else:
                    next_frontier.append((r_idx, nxt, cards_played + inc))
        frontier = next_frontier

    for r_idx, sim, _ in frontier:
        finished.append((r_idx, sim))

    if not finished:
        probs = np.full((n,), 1.0 / max(1, n), dtype=np.float32)
        return candidates[0], 0.5, probs

    vals = evaluator.evaluate_engines([item[1] for item in finished], side)
    for (r_idx, sim), v in zip(finished, vals):
        adj = float(v - _combo_hand_empty_penalty(sim, side))
        if sim is not None:
            p_end = (sim.state or {}).get('players') or {}
            rival_hp1 = float((p_end.get(rival) or {}).get('hp') or 0)
            my_hp1 = float((p_end.get(side) or {}).get('hp') or 0)
            extra_dmg = max(0.0, rival_hp0 - rival_hp1)
            self_dmg = max(0.0, my_hp0 - my_hp1)
            net_dmg = extra_dmg - (0.0 if rival_hp1 <= 0 else self_dmg * 1.05)
            my_hand_left = len(((p_end.get(side) or {}).get('zones') or {}).get('hand') or [])
            cards_spent = max(0, my_hand0 - my_hand_left)
            my_hb1 = int((((p_end.get(side) or {}).get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0)
            if combo_focus > 0.0:
                # Net card-efficient combo valuation (penalizes self-damage like Nia List Bomber unless lethal!)
                eff_term = (net_dmg / 1000.0) * 0.11 - (cards_spent * 0.015)
                if my_hb1 > my_hb0:
                    eff_term += 0.025 * (my_hb1 - my_hb0)  # Reward Viola Matude hidden_bond build-up
                if my_hand_left <= 1 and net_dmg < 900.0:
                    eff_term -= 0.025
                adj += max(-0.18, min(0.32, eff_term * max(0.5, combo_focus)))
            elif self_dmg > 0 and rival_hp1 > 0:
                adj -= min(0.20, (self_dmg / 1000.0) * 0.12)
        if adj > best_per_root[r_idx]:
            best_per_root[r_idx] = adj

    target_probs = _softmax_masked(best_per_root, valid_root, temp=0.04)
    chosen_i = _pick_from_probs(target_probs, explore_temp=explore_temp, seed=seed, tag='combo')
    return candidates[chosen_i], float(best_per_root[chosen_i]), target_probs


def choose_catch_via_value(
    engine: Any,
    side: str,
    candidates: list[CandidateAction],
    policy_probs: np.ndarray,
    evaluator: BatchValueEvaluator,
    *,
    prior_weight: float = 0.04,
    explore_temp: float = 0.0,
    combo_focus: float = 0.0,
    seed: str = 'catch',
) -> tuple[CandidateAction, float, np.ndarray]:
    """Compare catching (including any resulting combo!) vs declining catch (keeping FP lead)."""
    n = len(candidates)
    scores = np.full((n,), -1e9, dtype=np.float32)
    valid = np.zeros((n,), dtype=np.bool_)
    direct_eval_items: list[tuple[int, Any]] = []

    for idx, cand in enumerate(candidates):
        nxt = step_one_candidate(engine, side, cand.action, cand.selections, seed=f'catch-{idx}')
        if nxt is None:
            continue
        valid[idx] = True
        if nxt.engine_state.get('status') != 'running':
            if nxt.engine_state.get('winner') == side:
                probs = np.zeros((n,), dtype=np.float32)
                probs[idx] = 1.0
                return cand, 1.0, probs  # Lethal catch!
            v = 0.5 if nxt.engine_state.get('winner') is None else 0.0
            scores[idx] = v + prior_weight * math.log(max(1e-6, float(policy_probs[idx])))
            continue
        if cand.action.get('type') == 'play_catch_card' and _has_combo_actions(nxt, side):
            obs2 = nxt.observe(side, include_memory=True)
            c_cands = expand_legal_candidates(obs2, side, max_multi_subsets=8)
            if c_cands:
                _, combo_val, _ = search_combo_tree(
                    nxt, side, c_cands, evaluator, max_depth=3, beam_width=4, combo_focus=combo_focus
                )
                c_bonus = 0.08 * combo_focus if combo_focus > 0.0 else 0.0
                scores[idx] = float(combo_val) + c_bonus + prior_weight * math.log(max(1e-6, float(policy_probs[idx])))
                continue
        direct_eval_items.append((idx, nxt))

    if direct_eval_items:
        vals = evaluator.evaluate_engines([it[1] for it in direct_eval_items], side)
        for (idx, sim), v in zip(direct_eval_items, vals):
            adj = float(v - _combo_hand_empty_penalty(sim, side))
            scores[idx] = adj + prior_weight * math.log(max(1e-6, float(policy_probs[idx])))

    if not np.any(valid):
        p = policy_probs.astype(np.float32)
        best_i = int(np.argmax(p))
        return candidates[best_i], float(p[best_i]), p

    target_probs = _softmax_masked(scores, valid, temp=0.05)
    chosen_i = _pick_from_probs(target_probs, explore_temp=explore_temp, seed=seed, tag='catch')
    return candidates[chosen_i], float(scores[chosen_i]), target_probs


def _get_combo_synergy_bonus(engine: Any, side: str, cand: CandidateAction, combo_focus: float) -> float:
    """Character-agnostic combo-part holding bonus for Get candidates when combo_focus > 0.

    Rewards holding high-damage combo parts when the hand has breathing room:
      1. Combo starters when none are held yet
      2. Consecutive-frame (s -> s+1) high-damage combo pairs with ANY attack already in hand
      3. High-damage (>=500D) finishers when Drift Conversion (or another speed-bypass enabler)
         sits in Side, enabling e.g. Straight Kick -> Breakdown (900) or Breakdown -> Tempest Flip (1000)
      4. Explicit combo-trigger / no-scaling cards (e.g. Appearance Blade, Secret Trick, Wolf Cutter,
         For Promised Victory, Deadneus, Street Wolf)
    """
    if combo_focus <= 0.0 or cand.action.get('type') != 'select_get_card':
        return 0.0

    card = cand.action.get('card') if isinstance(cand.action.get('card'), dict) else {}
    if not card or '공격' not in str(card.get('type') or ''):
        return 0.0


    zones = (((engine.state.get('players') or {}).get(side) or {}).get('zones') or {})
    hand = [c for c in (zones.get('hand') or []) if isinstance(c, dict)]
    side_cards = [c for c in (zones.get('side') or []) if isinstance(c, dict)]
    rules_cards = (getattr(engine, 'ruleset', None) or {}).get('cards') or {}

    code = str(card.get('code') or '')
    rcard = rules_cards.get(code) or {}
    ed = rcard.get('effect_definition') or {}
    txt = str(card.get('text') or rcard.get('text') or '')

    # Skip cards explicitly forbidden from being used in combos (e.g. Mountain Sense)
    if '콤보에 사용할 수 없다' in txt:
        return 0.0


    f_raw = card.get('frame')
    fi = int(float(f_raw)) if isinstance(f_raw, (int, float)) else None
    dmg = int(float(card.get('damage') or 0)) if isinstance(card.get('damage'), (int, float)) else 0
    is_starter = ('콤보' in str(card.get('hit') or '') or '콤보' in str(card.get('counter') or ''))

    hand_atks = [c for c in hand if '공격' in str(c.get('type') or '')]
    hand_starters = [
        c for c in hand_atks
        if ('콤보' in str(c.get('hit') or '') or '콤보' in str(c.get('counter') or '') or '카운터 판정이 <콤보>' in str(c.get('text') or ''))
    ]
    has_drift = any(
        str(sc.get('code') or '') == 'CRS-AT-054' or '속도를 무시하고 패에서' in str(sc.get('text') or '')
        for sc in side_cards
    )

    bonus = 0.0

    # 1. Grab a combo starter if we don't hold one yet
    if is_starter and not hand_starters:
        bonus += 0.065 * combo_focus

    # 2. High-damage consecutive speed-chain pair (fi == hf+1 or fi+1 == hf) with ANY attack in hand!
    #    Scaled by combined pair damage so 600D+400D (Straight Kick + Down Toss) beats 300D+300D!
    best_pair_dmg = 0
    if fi is not None:
        for hc in hand_atks:
            hf_raw = hc.get('frame')
            if not isinstance(hf_raw, (int, float)):
                continue
            hf = int(float(hf_raw))
            hdmg = int(float(hc.get('damage') or 0)) if isinstance(hc.get('damage'), (int, float)) else 0
            if abs(fi - hf) == 1:
                best_pair_dmg = max(best_pair_dmg, dmg + hdmg)
    if best_pair_dmg >= 800:
        bonus += min(0.085, (best_pair_dmg / 1000.0) * 0.065) * combo_focus
    elif best_pair_dmg >= 600:
        bonus += 0.032 * combo_focus

    # 3. High-damage combo finisher synergy with Drift Conversion in Side (bridges ANY two heavy cards!)
    if has_drift and dmg >= 600 and len(hand) >= 3:
        max_hand_dmg = max(
            (int(float(hc.get('damage') or 0)) for hc in hand_atks if isinstance(hc.get('damage'), (int, float))),
            default=0,
        )
        if max_hand_dmg >= 500:
            bonus += min(0.070, ((dmg + max_hand_dmg) / 1300.0) * 0.060) * combo_focus

    # 4. Explicit combo-power / no-scaling / special-combo-rule cards
    has_no_scaling = '데미지 보정이 적용되지 않는다' in txt
    has_combo_rule = bool(ed.get('combo_rules') or "'event': 'combo'" in str(ed) or '콤보 시' in txt)
    if has_no_scaling and (len(hand) >= 2):
        bonus += 0.055 * combo_focus
    elif has_combo_rule and (hand_starters or len(hand_atks) >= 2):
        bonus += 0.042 * combo_focus

    # 5. Hand-safety guard: don't neglect defense if hand has 0 defenses and already >=4 attacks
    has_def = any('수비' in str(c.get('type') or '') for c in hand)
    if not has_def and len(hand_atks) >= 4:
        bonus *= 0.35
    # Cap so Get bonus complements Value Head without hijacking desperate defense/lethal situations
    return min(0.11 * max(0.5, combo_focus), bonus)


def _floor_special_tactical_bonus(
    engine: Any,
    side: str,
    cand: CandidateAction,
) -> float:
    """Zero-cheating tactical bonus for floor-raising defensive specials (Safety Distance / Last Resort).

    1-step Value lookahead cannot see the opponent's impending 4th/5th combo cards or -7 guard
    catch punish when declining ``PMP-AT-050`` (구사일생) or ``CB03-AT-034`` (세이프티 디스턴스).
    Uses ONLY public/observable information (my_hp, rival_hp, my_hand_count, rival_hand_count).
    """
    if cand.action.get('type') != 'submit_decision':
        return 0.0

    pend = engine.engine_state.get('pending_decision') or {}
    src = pend.get('source') or {}
    ability_id = str(src.get('ability_id') or '')
    card_code = str(src.get('card_code') or '')
    src_blob = f'{ability_id} {card_code}'

    is_last_resort = ('PMP-AT-050' in src_blob)
    is_safety_dist = ('CB03-AT-034' in src_blob)
    if not (is_last_resort or is_safety_dist):
        return 0.0


    rival = 'p2' if side == 'p1' else 'p1'
    players = (engine.state or {}).get('players') or {}
    me_p = players.get(side) or {}
    rv_p = players.get(rival) or {}
    my_hp = int(me_p.get('hp') or 5000)
    my_hand = len(((me_p.get('zones') or {}).get('hand') or []))
    rv_hand = len(((rv_p.get('zones') or {}).get('hand') or []))

    is_accept = (cand.semantic_type == 'decision_accept')
    is_decline = (cand.semantic_type == 'decision_decline')

    if is_last_resort:
        # 구사일생: triggers after opponent's 3-combo when my_hp < rival_hp.
        # If opponent still holds >=2 cards (can fire 4th/5th combo hits!), breaking Last Resort
        # prevents 500~1200+ incoming damage (or immediate lethal). If rival_hand == 0, save it!
        if rv_hand == 0:
            return -0.20 if is_accept else +0.10
        threat = 0.08 * min(4, rv_hand)
        if my_hp <= 1800:
            threat += 0.14  # lethal prevention!
        elif my_hp <= 2800:
            threat += 0.06
        if my_hand <= 1:
            threat -= 0.08
        return +threat if is_accept else (-0.5 * threat if is_decline else 0.0)

    if is_safety_dist:
        # 세이프티 디스턴스: triggers against opponent's -7+ guard attack (prevents Catch + Combo!).
        # Highly valuable when opponent has >=2 cards in hand (ready to Catch/Combo) and we have >=2 cards.
        if rv_hand == 0 or my_hand <= 1:
            return -0.10 if is_accept else +0.05
        threat = 0.05 * min(4, rv_hand)
        if my_hp <= 2500:
            threat += 0.09
        elif my_hp <= 3800:
            threat += 0.04
        return +threat if is_accept else (-0.4 * threat if is_decline else 0.0)

    return 0.0



def _character_tactical_bonus(
    engine: Any,
    side: str,
    cand: CandidateAction,
) -> float:
    """Zero-cheating character-specific tactical adjustments for decisions where 1-step Value is myopic.

    Fixes key blind spots discovered across <=40% win-rate characters:
      - Nia (#2): prevent Overlimit >=8-card self-destruct (-800~1000 HP) & activate Protocol: Exceed
      - Jezebel (#13): accept low-cost HP-pay spider generators when healthy & Blood Echo +200D
      - Rin (#11): accept ember-generating break effects when ember < 6
      - Chimera (#15): always accept Providence Orb (섭리의 궤) free list refill
    """
    if cand.action.get('type') != 'submit_decision':
        return 0.0
    pend = engine.engine_state.get('pending_decision') or {}
    src = pend.get('source') or {}
    src_code = str(src.get('card_code') or '')
    src_ab = str(src.get('ability_id') or '')
    blob = f'{src_code} {src_ab}'
    players = (engine.state or {}).get('players') or {}
    me_p = players.get(side) or {}
    cid = int(me_p.get('character_id') or (me_p.get('character') or {}).get('id') or 0)
    my_hp = int(me_p.get('hp') or 5000)
    zones = me_p.get('zones') or {}
    lumen = zones.get('lumen') or []

    is_acc = (cand.semantic_type == 'decision_accept')
    is_dec = (cand.semantic_type == 'decision_decline')

    # 1. Nia (#2): Overlimit management & Protocol: Exceed
    if cid == 2:
        if 'LMI-AT-011' in blob:
            return +0.16 if is_acc else (-0.10 if is_dec else 0.0)
        if 'ST1-PS1' in blob and pend.get('kind') in ('choice', 'choose_option', 'effect_choice', 'optional_effect'):
            has_exceed = any(isinstance(c, dict) and c.get('code') == 'LMI-AT-011' for c in lumen)
            cap = 11 if has_exceed else 8
            lbl = str(cand.action.get('label') or '') + ' ' + str(cand.selections or '')
            # If near meltdown cap, strongly prefer breaking 1 lumen card rather than adding 2 more!
            if len(lumen) >= cap - 2:
                if '브레이크' in lbl or 'break' in lbl.lower():
                    return +0.18
                if '루멘' in lbl and '2' in lbl:
                    return -0.18

    # 2. Jezebel (#13): build spider tokens while healthy, fire Blood Echo +200D
    if cid == 13:
        spiders = sum(1 for c in lumen if isinstance(c, dict) and (c.get('token_key') == 'spider' or c.get('code') == 'PMP-AT-053'))
        if 'PMP-PS-001' in blob and spiders >= 1:
            return +0.10 if is_acc else (-0.06 if is_dec else 0.0)
        if my_hp >= 1800 and spiders < 8:
            if any(k in blob for k in ('CB02-AT-043', 'PMP-AT-011', 'PMP-AT-005', 'PMP-AT-006', 'PMP-AT-012')):
                return +0.11 if is_acc else (-0.06 if is_dec else 0.0)

    # 3. Rin (#11): build ember counters via list-break effects when ember < 6
    if cid == 11:
        ember = int((((me_p.get('passive_state') or {}).get('ember') or {}).get('count') or 0))
        if ember < 6 and any(k in blob for k in ('PMP-AT-044', 'CB01-AT-033', 'CB03-AT-020', 'CB02-AT-039')):
            return +0.09 if is_acc else (-0.05 if is_dec else 0.0)

    # 4. Chimera (#15): never decline free hand refill from Providence Orb (섭리의 궤)
    if cid == 15 and 'CB02-AT-002' in blob:
        return +0.16 if is_acc else (-0.12 if is_dec else 0.0)

    return 0.0

def choose_lookahead_via_value(
    engine: Any,
    side: str,
    candidates: list[CandidateAction],
    policy_probs: np.ndarray,
    evaluator: BatchValueEvaluator,
    *,
    top_k: int = 5,
    prior_weight: float = 0.15,
    explore_temp: float = 0.0,
    combo_focus: float = 0.0,
    seed: str = 'la',
) -> tuple[CandidateAction, float, np.ndarray]:
    """Value lookahead over top-K candidates for Get & Effect decisions.

    When an effect decision (``submit_decision``) occurs inside or immediately before
    a combo window — e.g. Rita's Paladin list-fetch, Delphi's Drift Conversion side-break,
    or Keith's Thief Gimmick — automatically expands up to 12 candidates and rolls out
    ``search_combo_tree`` so the AI sees the actual post-combo damage and board state!
    """
    n = len(candidates)
    if n == 1:
        return candidates[0], 1.0, np.ones((1,), dtype=np.float32)

    in_combo_ctx = (
        engine.engine_state.get('combo') is not None
        or str((engine.state or {}).get('phase') or '') == 'combo'
    )

    if in_combo_ctx:
        # Inside a combo decision (Paladin fetch, Drift Conversion, etc.), inspect up to 12 options
        # including high-damage/combo-rule cards so strong combo pieces are NEVER missed!
        synergies = np.zeros((n,), dtype=np.float64)
        extra_rank = np.zeros((n,), dtype=np.float64)
        for i, c in enumerate(candidates):
            if c.semantic_type in ('decision_accept', 'decision_decline', 'pass_phase'):
                extra_rank[i] = 1.0
            else:
                card = c.action.get('card') if isinstance(c.action.get('card'), dict) else {}
                dmg = float(card.get('damage') or 0) if isinstance(card.get('damage'), (int, float)) else 0.0
                extra_rank[i] = dmg / 2000.0
        order = list(np.argsort(-(policy_probs + extra_rank))[: min(max(top_k, 12), n)])
    elif combo_focus > 0.0:
        synergies = np.asarray([_get_combo_synergy_bonus(engine, side, c, combo_focus) for c in candidates], dtype=np.float64)
        rank_scores = policy_probs + synergies * 3.0
        order = list(np.argsort(-rank_scores)[: min(top_k + 3, n)])
    else:
        synergies = np.zeros((n,), dtype=np.float64)
        order = list(np.argsort(-policy_probs)[: min(top_k, n)])

    # During self-play exploration, also evaluate 1 random non-top candidate so new choices get discovered!
    if explore_temp > 0.0 and len(order) < n:
        remaining = [i for i in range(n) if i not in order]
        digest = hashlib.sha256(f'{seed}:extra'.encode('utf-8')).hexdigest()
        rng = random.Random(int(digest[:16], 16))
        order.append(rng.choice(remaining))

    for i, c in enumerate(candidates):
        if c.semantic_type in ('pass_phase', 'decision_accept', 'decision_decline', 'decision_pick_empty') and i not in order:
            order.append(i)

    scores = np.full((n,), -1e9, dtype=np.float32)
    valid = np.zeros((n,), dtype=np.bool_)
    direct_sims: list[Any] = []
    direct_indices: list[int] = []

    for idx in order:
        cand = candidates[idx]
        nxt = step_one_candidate(engine, side, cand.action, cand.selections, seed=f'la-{idx}')
        if nxt is None:
            continue
        if nxt.engine_state.get('status') != 'running':
            w = nxt.engine_state.get('winner')
            v = 1.0 if w == side else (0.5 if w is None else 0.0)
            p = max(1e-6, float(policy_probs[idx]))
            scores[idx] = float(v + synergies[idx] + prior_weight * math.log(p))
            valid[idx] = True
            continue

        # Key Phase-5+ upgrade: if this decision leads straight into a combo window
        # (Paladin fetch, Drift Conversion break, Thief Gimmick, etc.), roll out the combo!
        if (in_combo_ctx or combo_focus > 0.0) and _is_combo_continuable(nxt, side):
            obs2 = nxt.observe(side, include_memory=True)
            c_cands = expand_legal_candidates(obs2, side, max_multi_subsets=12)
            if c_cands:
                _, combo_val, _ = search_combo_tree(
                    nxt, side, c_cands, evaluator,
                    max_depth=4, beam_width=6,
                    combo_focus=max(0.5, combo_focus),
                    seed=f'{seed}-c{idx}',
                )
                p = max(1e-6, float(policy_probs[idx]))
                # Use smaller prior_weight inside combo-fetch so actual simulated combo damage dominates!
                eff_pw = min(prior_weight, 0.05) if in_combo_ctx else prior_weight
                scores[idx] = float(combo_val) + float(synergies[idx]) + eff_pw * math.log(p)
                valid[idx] = True
                continue

        direct_sims.append(nxt)
        direct_indices.append(idx)

    if direct_sims:
        vals = evaluator.evaluate_engines(direct_sims, side)
        for idx, sim, val in zip(direct_indices, direct_sims, vals):
            p = max(1e-6, float(policy_probs[idx]))
            floor_b = _floor_special_tactical_bonus(engine, side, candidates[idx])
            char_b = _character_tactical_bonus(engine, side, candidates[idx])
            scores[idx] = float(
                val - _combo_hand_empty_penalty(sim, side)
                + synergies[idx]
                + floor_b
                + char_b
                + prior_weight * math.log(p)
            )
            valid[idx] = True

    if not np.any(valid):
        p = policy_probs.astype(np.float32)
        best_i = int(np.argmax(p))
        return candidates[best_i], float(p[best_i]), p

    target_probs = _softmax_masked(scores, valid, temp=0.05 if in_combo_ctx else 0.06)
    chosen_i = _pick_from_probs(target_probs, explore_temp=explore_temp, seed=seed, tag='la')
    return candidates[chosen_i], float(scores[chosen_i]), target_probs
