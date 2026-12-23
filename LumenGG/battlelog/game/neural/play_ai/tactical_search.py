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


def _freeze_legal(sim: Any) -> Any:
    """콤보 탐색 전용: 다시 바꾸지 않을 상태의 합법 행동 목록을 자리마다 한 번만 계산한다.

    엔진은 관찰·행동 제출·다음 행동 확인마다 같은 상태의 합법 행동(콤보 제안 시뮬레이션 포함)을 다시 계산한다.
    탐색 노드는 복제만 하고 바꾸지 않으므로 캐시해도 결과가 같다. 탐색 밖으로 내보내는 상태에는 쓰지 않는다.
    """
    if sim is None or '_lcai_legal' in sim.__dict__:
        return sim
    cache: dict[str, list] = {}
    base = type(sim).legal_actions

    def legal_actions(role: str) -> list:
        if role not in cache:
            cache[role] = base(sim, role)
        return list(cache[role])

    sim._lcai_legal = cache
    sim.legal_actions = legal_actions
    return sim


def _combo_step(sim: Any, side: str, cand: CandidateAction, seed: str) -> Any:
    """step_one_candidate와 같은 결과. 부모가 캐시한 합법 행동으로 제출을 검증하고, 결과 상태도 캐시 상태로 둔다."""
    from battlelog.game.neural.lumen_bridge.fast_engine import clone_engine
    from battlelog.game.engine import EngineError

    child = clone_engine(sim, seed=seed, keep_events=False)
    parent_cache = sim.__dict__.get('_lcai_legal') or {}
    if side in parent_cache:
        # 제출 검증(첫 호출)만 부모 목록으로 답한다. 그 뒤로는 상태가 바뀌므로 엔진이 다시 계산한다
        base = type(child).legal_actions
        first = [True]

        def once(role: str) -> list:
            if first[0] and role == side:
                first[0] = False
                child.__dict__.pop('legal_actions', None)
                return list(parent_cache[side])
            return base(child, role)

        child.legal_actions = once
    try:
        child.submit_action(side, cand.action['action_id'], cand.selections or {}, command_id='step-0')
    except (EngineError, KeyError, TypeError, ValueError):
        return None
    finally:
        child.__dict__.pop('legal_actions', None)
    return _freeze_legal(child)


def _is_speed_declaration(cand: CandidateAction) -> bool:
    ignore = (cand.action.get('payload') or {}).get('ignore_speed')
    if isinstance(ignore, list):
        ignore = any(ignore)
    return bool(ignore) and cand.action.get('type') in COMBO_ACTION_TYPES


def prefer_matude_plus_two(candidates: list[CandidateAction], engine: Any, side: str) -> list[CandidateAction]:
    """비올라 매튜드(ST6-PS1) 속도 선언은 항상 직전 기술 +2로 잇는다(사용자 2026-12-18).

    +2로 이으면 매튜드 ①로 은연 +1을 돌려받는다. 같은 카드의 +2 선언이 있으면 다른 속도 선언은 뺀다.
    """
    if engine is None or not any(_is_speed_declaration(c) for c in candidates):
        return candidates
    me = (((engine.state or {}).get('players') or {}).get(side) or {})
    if not any(isinstance(c, dict) and c.get('code') == 'ST6-PS1' for c in ((me.get('zones') or {}).get('passive') or [])):
        return candidates
    last = (engine.engine_state.get('combo') or {}).get('last_speed')
    if not isinstance(last, (int, float)):
        return candidates
    plus_two = {
        (c.action.get('payload') or {}).get('card_instance_id')
        for c in candidates
        if _is_speed_declaration(c) and (c.action.get('payload') or {}).get('combo_speed') == int(last) + 2
    }
    if not plus_two:
        return candidates
    return [
        c for c in candidates
        if not (_is_speed_declaration(c)
                and (c.action.get('payload') or {}).get('card_instance_id') in plus_two
                and (c.action.get('payload') or {}).get('combo_speed') != int(last) + 2)
    ]


def _sort_combo_subcands(
    sub_cands: list[CandidateAction],
    sim: Any = None,
    side: str | None = None,
) -> list[CandidateAction]:
    """Prioritize high-damage / free-zone / smart-decision actions so deep 5-6 card combos never truncate."""
    if sim is not None and side is not None:
        sub_cands = prefer_matude_plus_two(sub_cands, sim, side)
    pend = (sim.engine_state.get('pending_decision') or {}) if sim is not None else {}
    pkind = str(pend.get('kind') or '')
    psrc = str((pend.get('source') or {}).get('card_code') or '')

    # Identify instance_ids currently in list/hand/side for decision-smart sorting
    hand_iids: set[str] = set()
    list_iids: set[str] = set()
    side_special_iids: set[str] = set()
    iid_to_code: dict[str, str] = {}
    side_iids: set[str] = set()
    viola_hb = -1
    viola_last_speed: int | None = None
    if sim is not None and side is not None:
        me_p = (((sim.state or {}).get('players') or {}).get(side) or {})
        zones = me_p.get('zones') or {}
        if int(me_p.get('character_id') or (me_p.get('character') or {}).get('id') or 0) == 7:
            viola_hb = int((((me_p.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
            _last = (sim.engine_state.get('combo') or {}).get('last_speed')
            viola_last_speed = int(_last) if isinstance(_last, (int, float)) else None
        for zname, target_set in (('hand', hand_iids), ('list', list_iids), ('side', side_iids)):
            for c in (zones.get(zname) or []):
                if not isinstance(c, dict):
                    continue
                iid = str(c.get('instance_id') or '')
                code = str(c.get('code') or '')
                target_set.add(iid)
                iid_to_code[iid] = code
                if zname == 'side' and code in ('ST1-005', 'CRS-AT-054'):
                    side_special_iids.add(iid)

    def _key(c: CandidateAction) -> tuple[int, int]:
        atype = str(c.action.get('type') or '')
        if atype == 'submit_decision':
            sels = (c.selections or {}).get('selected') or []
            if not isinstance(sels, list):
                sels = [sels]
            sels_str = [str(x) for x in sels]
            sel_codes = [iid_to_code.get(s, '') for s in sels_str]
            if c.semantic_type == 'decision_accept':
                return (4, 2000)
            if c.semantic_type == 'decision_decline':
                return (4, 500)
            if pkind == 'break_replenish':
                # Avoid pulling side-combo cards (e.g. Nia's Rai Chop / Drift Conversion) out of side
                pulls_key_side = any(s in side_special_iids for s in sels_str)
                return (4, 800 if pulls_key_side else 1500)
            if psrc == 'ST6-003' and pkind == 'effect_choice':
                # Viola Plie Shade break-fetch: prioritize Air Slash Kick (UNC-AT-052) or Arena Battement (ST6-007)
                if 'UNC-AT-052' in sel_codes:
                    return (4, 2200)
                if 'ST6-007' in sel_codes:
                    return (4, 2100)
                if 'CB04-AT-041' in sel_codes:
                    return (4, 1800)
                return (4, 1200)
            if psrc == 'RFS-AT-035' and pkind == 'effect_choice':
                # Viola Prelude: send low-value post-bond cards (Black Dart / Needle Spike / Jump / Spear / Allegro) to Side,
                # or fetch Nightmare Jete (UNC-AT-037) + Grand Pas de Deux (CB01-AT-021) from Side!
                if any(s in side_iids for s in sels_str):
                    sc = sum(500 if cc == 'UNC-AT-037' else (450 if cc == 'CB01-AT-021' else (250 if cc in ('AWL-AT-044', 'ST6-008') else 50)) for cc in sel_codes)
                    return (4, 1000 + sc)
                send_good = {'ST6-004', 'AWL-AT-042', 'ST1-014', 'LMI-AT-033', 'ST6-002'}
                send_bad = {'ST6-007', 'ST6-005', 'UNC-AT-052', 'ST1-011', 'ST1-012'}
                sc = sum(350 if cc in send_good else (-450 if cc in send_bad else 0) for cc in sel_codes)
                return (4, 1400 + sc)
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
        # Prioritize Viola's early hidden_bond engine (Quick Accent 6F -> Plie Shade 8F = +2 Matude jump -> +1 bond + Air Slash Kick fetch!)
        # and post-bond combo cores (Arena Battement ST6-007, Tempo de Deux, Grand Crescendo, Divertissement)
        code = str(card.get('code') or '')
        viola_core = 0
        # 매튜드: 어느 연결이든(시동기→2콤보만이 아니라 2→3, 3→4 …) 직전 속도 +2로 이으면 은연 +1(사용자 2026-12-18).
        # 2콤보째는 시동기 속도와 관계없이 선언하므로 2→3콤보 이후의 +2가 주된 은연 획득이다.
        plus_two_link = False
        if 0 <= viola_hb < 3 and viola_last_speed is not None and atype in COMBO_ACTION_TYPES:
            spd = (c.action.get('payload') or {}).get('combo_speed') or c.action.get('combo_speed') or card.get('frame')
            plus_two_link = isinstance(spd, (int, float)) and int(spd) == viola_last_speed + 2
        if plus_two_link:
            viola_core = 360 if viola_hb == 0 else 220
        elif viola_hb == 0 and code in ('UNC-AT-038', 'ST6-003'):
            # Pre-bond: strongly prioritize 6F Quick Accent -> 8F Plie Shade +2 Matude jump!
            spd = (c.action.get('payload') or {}).get('combo_speed') or c.action.get('combo_speed')
            if code == 'ST6-003' and spd == 8:
                viola_core = 380
            elif code == 'UNC-AT-038' and spd == 6:
                viola_core = 340
            else:
                viola_core = 180
        elif code in ('ST6-007', 'CB02-AT-026', 'CRS-AT-037'):
            viola_core = 240
        elif code == 'AWL-AT-044':
            viola_core = 190
        return (1, dmg + fx + zone_bonus + viola_core)

    return sorted(sub_cands, key=_key, reverse=True)


COMBO_BIAS_SCALE = 0.04


HELPER_RULE_SCALE = {
    # 승률 공간 가산점(규칙 가중치 1일 때)
    'build_hidden_bond': 0.05,   # 은연이 0이었는데 콤보로 은연을 얻음
    'fetch_cards': 0.02,         # 콤보 중 리스트에서 가져온 카드 1장마다
    'two_card_burst': 0.05,      # 카드 2장 콤보의 데미지 1000마다
}


def _helper_rule_bonus(helper: dict[str, float], hb0: int, hb1: int, fetched: int, cards: int, dmg: float) -> float:
    """캐릭터별 보조 규칙(play_ai/combo_routes/*.json의 helper_rules) 가산점. 루트 책에 맞는 루트가 없을 때 탐색이 쓴다."""
    bonus = 0.0
    w = helper.get('build_hidden_bond')
    if w and hb0 <= 0 and hb1 > 0:
        bonus += HELPER_RULE_SCALE['build_hidden_bond'] * w
    w = helper.get('fetch_cards')
    if w and fetched > 0:
        bonus += HELPER_RULE_SCALE['fetch_cards'] * w * fetched
    w = helper.get('two_card_burst')
    if w and cards == 2 and dmg > 0:
        bonus += HELPER_RULE_SCALE['two_card_burst'] * w * (dmg / 1000.0)
    return float(max(-0.2, min(0.2, bonus)))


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
    root_bias: np.ndarray | None = None,
    helper_rules: dict[str, float] | None = None,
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
    my_list0 = len(((players0.get(side) or {}).get('zones') or {}).get('list') or [])
    helper = helper_rules or {}

    # Track (root_idx, engine_sim, combo_cards_played)
    frontier: list[tuple[int, Any, int]] = []
    finished: list[tuple[int, Any, int]] = []

    for r_idx, cand in enumerate(candidates):
        atype = cand.action.get('type')
        if atype == 'cancel_combo_first':
            continue
        nxt = _combo_step(engine, side, cand, seed='combo-d0')
        if nxt is None:
            continue
        valid_root[r_idx] = True
        if nxt.engine_state.get('status') != 'running':
            if nxt.engine_state.get('winner') == side:
                probs = np.zeros((n,), dtype=np.float32)
                probs[r_idx] = 1.0
                return cand, 1.0, probs  # Immediate lethal!
            finished.append((r_idx, nxt, 0))
            continue
        done = (atype == 'end_combo') or not _is_combo_continuable(nxt, side)
        cards_inc = 1 if atype in ('select_combo_first', 'select_combo_followup', 'play_combo_card') else 0
        if done:
            finished.append((r_idx, nxt, cards_inc))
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
                finished.append((r_idx, sim, cards_played))
                continue
            actor, actions = _pick_acting_side(sim)
            if actor != side or not actions:
                finished.append((r_idx, sim, cards_played))
                continue
            obs = sim.observe(side, include_memory=True)
            sub_cands = expand_legal_candidates(obs, side, max_multi_subsets=12)
            if not sub_cands:
                finished.append((r_idx, sim, cards_played))
                continue
            is_dec_step = (sim.engine_state.get('pending_decision') is not None)
            pkind = str((sim.engine_state.get('pending_decision') or {}).get('kind') or '')
            # Tight branching on intermediate decisions (1 for effect_order, 3 for other decisions) keeps 20-step search fast!
            branch_cap = 1 if (is_dec_step and pkind == 'effect_order') else (3 if is_dec_step else 10)
            for sc in _sort_combo_subcands(sub_cands, sim=sim, side=side)[:branch_cap]:
                satype = sc.action.get('type')
                if satype == 'cancel_combo_first':
                    continue
                nxt = _combo_step(sim, side, sc, seed=f'combo-s{step_iter}')
                if nxt is None:
                    continue
                if nxt.engine_state.get('status') != 'running':
                    if nxt.engine_state.get('winner') == side:
                        probs = np.zeros((n,), dtype=np.float32)
                        probs[r_idx] = 1.0
                        return candidates[r_idx], 1.0, probs  # Lethal combo line!
                    finished.append((r_idx, nxt, cards_played))
                    continue
                done = (satype == 'end_combo') or not _is_combo_continuable(nxt, side)
                inc = 1 if satype in ('select_combo_first', 'select_combo_followup', 'play_combo_card') else 0
                if done:
                    finished.append((r_idx, nxt, cards_played + inc))
                else:
                    next_frontier.append((r_idx, nxt, cards_played + inc))
        frontier = next_frontier

    for r_idx, sim, cards_played in frontier:
        finished.append((r_idx, sim, cards_played))

    if not finished:
        probs = np.full((n,), 1.0 / max(1, n), dtype=np.float32)
        return candidates[0], 0.5, probs

    vals = evaluator.evaluate_engines([item[1] for item in finished], side)
    for (r_idx, sim, cards_played), v in zip(finished, vals):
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
                    # Huge priority to spark the FIRST hidden_bond counter ASAP (transforms Viola's entire gameplan!)
                    hb_w = 0.105 if my_hb0 == 0 else 0.032
                    eff_term += hb_w * (my_hb1 - my_hb0)
                if my_hand_left <= 1 and net_dmg < 900.0:
                    eff_term -= 0.025
                adj += max(-0.18, min(0.32, eff_term * max(0.5, combo_focus)))
            elif self_dmg > 0 and rival_hp1 > 0:
                adj -= min(0.20, (self_dmg / 1000.0) * 0.12)
            if helper:
                my_list1 = len(((p_end.get(side) or {}).get('zones') or {}).get('list') or [])
                adj += _helper_rule_bonus(helper, my_hb0, my_hb1, my_list0 - my_list1, cards_played, extra_dmg)
        if adj > best_per_root[r_idx]:
            best_per_root[r_idx] = adj

    if root_bias is not None and len(root_bias) == n:
        # 가설 방침(research/hypotheses.py)의 가산점: 승률 공간으로 옮겨 더한다(가산점 1 = +0.04, 최대 ±0.2)
        best_per_root = best_per_root + np.where(valid_root, np.clip(np.asarray(root_bias, dtype=np.float32) * COMBO_BIAS_SCALE, -0.2, 0.2), 0.0).astype(np.float32)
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
        me_p0 = ((engine.state or {}).get('players') or {}).get(side) or {}
        me_cid = int(me_p0.get('character_id') or (me_p0.get('character') or {}).get('id') or 0)
        me_hb = int((((me_p0.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
        for (idx, sim), v in zip(direct_eval_items, vals):
            adj = float(v - _combo_hand_empty_penalty(sim, side))
            if me_cid == 7 and candidates[idx].action.get('type') == 'play_catch_card':
                ccode = str((candidates[idx].action.get('card') or {}).get('code') or '')
                if ccode == 'UNC-AT-038' and me_hb < 3:
                    # Quick Accent 8F catch sparks hidden_bond (+1) + 500D!
                    adj += 0.065 if me_hb == 0 else 0.035
                elif ccode == 'ST6-008' and me_hb >= 1:
                    # Rag Doll 9F unevadable catch -> combo!
                    adj += 0.050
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

    # 4b. Viola (#7) specific Get strategy: continuously hold Arena Battement (ST6-007) for combos
    #     and actively pull Nightmare Jete (UNC-AT-037) / Pain Prison (ST6-009) / Tempo de Deux (CB02-AT-026) once bonded!
    #     Note: keep Bad Catcher (ST6-005) in List so Nightmare Jete can List-catch it for free!
    me_p = ((engine.state.get('players') or {}).get(side) or {})
    me_cid = int(me_p.get('character_id') or (me_p.get('character') or {}).get('id') or 0)
    if me_cid == 7:
        me_hb = int((((me_p.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
        hand_codes = {str(c.get('code') or '') for c in hand}
        if code == 'ST6-007' and 'ST6-007' not in hand_codes:
            bonus += (0.105 if (me_hb >= 1 or hand_starters) else 0.075) * max(0.6, combo_focus)
        elif me_hb >= 1 and code in ('UNC-AT-037', 'ST6-009', 'CB02-AT-026') and code not in hand_codes:
            bonus += 0.085 * max(0.6, combo_focus)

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
    atype = cand.action.get('type')
    if atype not in ('submit_decision', 'select_get_card'):
        return 0.0
    players = (engine.state or {}).get('players') or {}
    me_p = players.get(side) or {}
    cid = int(me_p.get('character_id') or (me_p.get('character') or {}).get('id') or 0)
    my_hp = int(me_p.get('hp') or 5000)
    zones = me_p.get('zones') or {}
    lumen = zones.get('lumen') or []

    # Viola (#7) Get-phase tactical discipline: hold Arena Battement (ST6-007) in hand for combos,
    # pull Nightmare Jete / Pain Prison / Tempo de Deux once bonded, and keep Bad Catcher (ST6-005) in List for Nightmare Jete!
    if atype == 'select_get_card':
        if cid != 7:
            return 0.0
        code = str((cand.action.get('card') or {}).get('code') or '')
        hand_cards = [c for c in (zones.get('hand') or []) if isinstance(c, dict)]
        hand_codes = {str(c.get('code') or '') for c in hand_cards}
        list_codes = {str(c.get('code') or '') for c in (zones.get('list') or []) if isinstance(c, dict)}
        has_def = any('수비' in str(c.get('type') or '') for c in hand_cards)
        fast_atks = sum(
            1 for c in hand_cards
            if '공격' in str(c.get('type') or '')
            and isinstance(c.get('frame'), (int, float))
            and int(float(c['frame'])) <= 8
        )
        hb = int((((me_p.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
        # Only pull 11F-13F combo/payoff cards when hand already holds >=2 fast attacks (<=8F) + defense,
        # preventing slow-card hand clogs that force raw 11F/12F Ready plays!
        if code == 'ST6-007' and 'ST6-007' not in hand_codes and has_def and fast_atks >= 2:
            return 0.14 if hb >= 1 else 0.09
        if hb == 0 and code in ('UNC-AT-038', 'ST6-003') and code not in hand_codes and has_def:
            # Pre-bond urgency: assemble Quick Accent (6F) + Plie Shade (8F) early-bond combo engine!
            return 0.13
        if hb >= 1 and code in ('UNC-AT-037', 'ST6-009', 'CB02-AT-026') and code not in hand_codes and has_def and fast_atks >= 2:
            return 0.13
        # If Nightmare Jete is in hand or list, keep Bad Catcher (ST6-005) in List as its free List-catch target!
        if code == 'ST6-005' and ('UNC-AT-037' in hand_codes or 'UNC-AT-037' in list_codes):
            return -0.09
        return 0.0

    pend = engine.engine_state.get('pending_decision') or {}
    src = pend.get('source') or {}
    src_code = str(src.get('card_code') or '')
    src_ab = str(src.get('ability_id') or '')
    blob = f'{src_code} {src_ab}'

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

    # 3. Rin (#11): ember economy, Mugen Choyol (무간초열) break-zone recovery, & Geukyeomok burst
    if cid == 11:
        ember = int((((me_p.get('passive_state') or {}).get('ember') or {}).get('count') or 0))
        if 'DFR-AT-030' in blob and ember >= 4:
            list_n = len(zones.get('list') or [])
            if list_n <= 6 or ember >= 5:
                return +0.16 if is_acc else (-0.10 if is_dec else 0.0)
            return +0.08 if is_acc else (-0.04 if is_dec else 0.0)
        if 'CRS-AT-002' in blob and ember >= 3:
            return +0.14 if is_acc else (-0.08 if is_dec else 0.0)
        if ember < 6 and any(k in blob for k in ('PMP-AT-044', 'CB01-AT-033', 'CB03-AT-020', 'CB02-AT-039', 'CRS-AT-006', 'RFS-AT-044')):
            return +0.10 if is_acc else (-0.06 if is_dec else 0.0)

    # 4. Chimera (#15): Providence Orb (섭리의 궤) smart hand-cap refill (hand limit = 6)
    if cid == 15 and 'CB02-AT-002' in blob:
        hand_n = len(zones.get('hand') or [])
        if hand_n >= 6:
            return -0.18 if is_acc else (+0.14 if is_dec else 0.0)
        if hand_n == 5:
            # At 5 cards during Battle/Break, the upcoming Get phase already refills to 6!
            return -0.10 if is_acc else (+0.08 if is_dec else 0.0)
        return +0.16 if is_acc else (-0.12 if is_dec else 0.0)

    # 5. CMYK (#19): Trouble Maker (뉴 싱글 토큰 획득) & Jam Day (카드 세트) — never leave 0 set when hand can jam!
    if cid == 19:
        hand_cards = [c for c in (zones.get('hand') or []) if isinstance(c, dict)]
        hand_n = len(hand_cards)
        sels = (cand.selections or {}).get('selected') or []
        if not isinstance(sels, list):
            sels = [sels]
        k = len(sels)
        if 'DFR-AT-011' in blob and pend.get('kind') == 'effect_choice':
            if hand_n <= 4:
                return -0.14 if k == 0 else (0.10 + 0.04 * min(2, k))
            if hand_n == 5:
                return -0.06 if k == 0 else (0.12 if k == 1 else 0.06)
            return +0.08 if k == 0 else (-0.05 * k)
        if 'DFR-PS-001' in blob:
            cmyk_hand = [
                c for c in hand_cards
                if int(c.get('character_id') or 0) == 19 or str(c.get('code') or '') == 'DFR-TK-001'
            ]
            if pend.get('kind') == 'optional_effect':
                if len(cmyk_hand) >= 2 or any(str(c.get('code') or '') == 'DFR-TK-001' for c in cmyk_hand):
                    return +0.14 if is_acc else (-0.10 if is_dec else 0.0)
            elif pend.get('kind') == 'effect_choice':
                token_iids = {
                    str(c.get('instance_id') or '') for c in hand_cards
                    if str(c.get('code') or '') == 'DFR-TK-001' or str(c.get('token_key') or '') == 'new_single'
                }
                n_tok = sum(1 for x in sels if str(x) in token_iids)
                if k == 0:
                    return -0.14 if (hand_n >= 3 and (len(cmyk_hand) >= 2 or len(token_iids) >= 1)) else 0.0
                if hand_n - k >= 1:
                    return 0.055 * min(3, k) + 0.045 * n_tok
                return -0.12

    # 6. Finf (#17): X-05 Soldat game-start 4-part equip, Assembly Add zero_suit rescue, & Booster Punch ARM re-equip
    if cid == 17:
        def _is_part_card(c: Any) -> bool:
            if not isinstance(c, dict):
                return False
            nm = str(c.get('name') or '')
            return ('ARM:' in nm or 'ARM :' in nm or 'LEG:' in nm or 'OPTION:' in nm)
        parts_lumen = sum(1 for c in lumen if _is_part_card(c))
        parts_side = sum(1 for c in (zones.get('side') or []) if _is_part_card(c))
        prompt_txt = str(pend.get('prompt') or '')
        if 'RFS-PS-002' in blob and pend.get('kind') == 'effect_choice' and '루멘 존에 배치' in prompt_txt:
            sels = (cand.selections or {}).get('selected') or []
            k = len(sels) if isinstance(sels, list) else 0
            return -0.22 if k == 0 else (0.065 * min(4, k))
        if 'DFR-AT-043' in blob and pend.get('kind') == 'optional_effect':
            if parts_lumen == 0 and parts_side >= 1:
                # Escape zero_suit (-500 damage on all attacks!) immediately!
                return +0.26 if is_acc else (-0.20 if is_dec else 0.0)
            if parts_lumen == 1 and parts_side >= 1:
                return +0.10 if is_acc else (-0.06 if is_dec else 0.0)
            if parts_lumen >= 3:
                return -0.08 if is_acc else (+0.05 if is_dec else 0.0)
        if 'RFS-AT-020' in blob and pend.get('kind') == 'optional_effect' and parts_lumen < 4:
            return +0.18 if is_acc else (-0.12 if is_dec else 0.0)

    # 7. Viola (#7): Prelude side-swap (send Black Dart/Needle Spike/Jump -> fetch Nightmare Jete + Grand Pas de Deux),
    #    Plie Shade list-fetch (Air Slash Kick / Arena Battement), & hidden_bond payoffs!
    if cid == 7:
        hb = int((((me_p.get('passive_state') or {}).get('hidden_bond') or {}).get('count') or 0))
        if 'CB01-AT-020' in blob:
            return +0.18 if is_acc else (-0.12 if is_dec else 0.0)
        if 'UNC-AT-037' in blob:
            # Nightmare Jete: catch hidden_bond-consuming attack from List & break to keep hidden_bond!
            return +0.18 if is_acc else (-0.12 if is_dec else 0.0)
        if 'RFS-AT-035' in blob:
            side_cards = [c for c in (zones.get('side') or []) if isinstance(c, dict)]
            side_codes = {str(c.get('code') or '') for c in side_cards}
            if pend.get('kind') == 'optional_effect':
                if 'UNC-AT-037' in side_codes or 'CB01-AT-021' in side_codes:
                    return +0.20 if is_acc else (-0.14 if is_dec else 0.0)
            elif pend.get('kind') == 'effect_choice':
                iid_map = {
                    str(c.get('instance_id') or ''): (zname, str(c.get('code') or ''))
                    for zname in ('hand', 'list', 'side')
                    for c in (zones.get(zname) or [])
                    if isinstance(c, dict)
                }
                sels = (cand.selections or {}).get('selected') or []
                if not isinstance(sels, list):
                    sels = [sels]
                sel_info = [iid_map.get(str(x), ('', '')) for x in sels]
                if any(zn == 'side' for zn, _ in sel_info):
                    # Recovery fetch from Side -> Hand: pull Nightmare Jete + Grand Pas de Deux!
                    sc = 0.0
                    for _, cc in sel_info:
                        if cc == 'UNC-AT-037':
                            sc += 0.14
                        elif cc == 'CB01-AT-021':
                            sc += 0.12
                        elif cc in ('AWL-AT-044', 'ST6-008'):
                            sc += 0.06
                    return min(0.24, sc)
                else:
                    # Send 2 cards from Hand/List -> Side: prefer Black Dart, Needle Spike, Jump, Allegro, Spear!
                    send_good = {'ST6-004', 'AWL-AT-042', 'ST1-014', 'LMI-AT-033', 'ST6-002'}
                    send_bad = {'ST6-007', 'ST6-005', 'UNC-AT-052', 'ST1-011', 'ST1-012'}
                    sc = 0.0
                    for _, cc in sel_info:
                        if cc in send_good:
                            sc += 0.08
                        elif cc in send_bad:
                            sc -= 0.12
                    return max(-0.22, min(0.18, sc))
        if 'ST6-003' in blob and pend.get('kind') == 'effect_choice':
            # Plie Shade break-fetch from List: grab Air Slash Kick (UNC-AT-052) or Arena Battement (ST6-007)!
            list_map = {str(c.get('instance_id') or ''): str(c.get('code') or '') for c in (zones.get('list') or []) if isinstance(c, dict)}
            hand_codes = {str(c.get('code') or '') for c in (zones.get('hand') or []) if isinstance(c, dict)}
            sels = (cand.selections or {}).get('selected') or []
            if not isinstance(sels, list):
                sels = [sels]
            sel_codes = [list_map.get(str(x), '') for x in sels]
            if 'UNC-AT-052' in sel_codes:
                return +0.15
            if 'ST6-007' in sel_codes and 'ST6-007' not in hand_codes:
                return +0.16
            if 'CB04-AT-041' in sel_codes:
                return +0.08
        if hb >= 1 and any(k in blob for k in ('ST6-005', 'AWL-AT-044', 'ST6-008', 'CRS-AT-037', 'CB02-AT-026')):
            return +0.14 if is_acc else (-0.09 if is_dec else 0.0)
        if hb >= 2 and 'CB01-AT-021' in blob:
            return +0.14 if is_acc else (-0.09 if is_dec else 0.0)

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
        elif c.action.get('type') == 'select_get_card' and i not in order:
            ccode = str((c.action.get('card') or {}).get('code') or '')
            if ccode in ('ST6-007', 'UNC-AT-037', 'ST6-009', 'CB02-AT-026'):
                order.append(i)
    # Ensure multi-pick candidates (e.g. CMYK Jam Day 3-card set, Trouble Maker 2-token draw, Finf 4-part equip)
    # are always considered by lookahead instead of being pruned by untrained policy priors!
    multi_added = 0
    for i, c in enumerate(candidates):
        if c.semantic_type == 'decision_pick_multi' and i not in order:
            order.append(i)
            multi_added += 1
            if multi_added >= 4:
                break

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
        bonuses = [
            (
                _floor_special_tactical_bonus(engine, side, candidates[idx]),
                _character_tactical_bonus(engine, side, candidates[idx]),
            )
            for idx in direct_indices
        ]
        has_tactical = any((fb != 0.0 or cb != 0.0) for fb, cb in bonuses)
        eff_pw = min(prior_weight, 0.03) if has_tactical else prior_weight
        p_floor = 0.02 if has_tactical else 1e-6
        for idx, sim, val, (floor_b, char_b) in zip(direct_indices, direct_sims, vals, bonuses):
            p = max(p_floor, float(policy_probs[idx]))
            scores[idx] = float(
                val - _combo_hand_empty_penalty(sim, side)
                + synergies[idx]
                + floor_b
                + char_b
                + eff_pw * math.log(p)
            )
            valid[idx] = True

    if not np.any(valid):
        p = policy_probs.astype(np.float32)
        best_i = int(np.argmax(p))
        return candidates[best_i], float(p[best_i]), p

    target_probs = _softmax_masked(scores, valid, temp=0.05 if in_combo_ctx else 0.06)
    chosen_i = _pick_from_probs(target_probs, explore_temp=explore_temp, seed=seed, tag='la')
    return candidates[chosen_i], float(scores[chosen_i]), target_probs
