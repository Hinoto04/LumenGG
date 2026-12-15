# 자동 생성 파일: LumenConAI/lumen_bridge/rollout.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Fast single-copy lookahead and 1-battle rollout utilities for Phase 2-3 search.

Designed to be much faster than LumenGG's ``EngineReadyEvaluator`` by:
1. Single-copy cloning via ``clone_engine`` (no double deepcopy, shared ImmutableRuleset + token cache).
2. Querying only the active priority player per step (never evaluating both sides redundantly).
3. Fast-pathing forced single-action steps without constructing full ``observe()`` payloads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .config import ensure_lumen_gg_importable
from .fast_engine import (
    _pick_acting_side,
    advance_clock_if_needed,
    clone_engine,
    meaningful_actions,
)


@dataclass
class BattleRolloutOutcome:
    engine: Any
    terminal: bool
    winner: str | None
    damage_dealt: float
    damage_taken: float
    my_fp: float
    rival_fp: float
    my_hand_delta: int
    rival_hand_delta: int
    steps: int


def _opponent(side: str) -> str:
    return 'p2' if side == 'p1' else 'p1'


def _swap_rival_ready(engine: Any, rival: str, actual_id: str, hypothesis_id: str) -> bool:
    """Replace rival's face-down readied card with a hypothesized card from their hand."""
    zones = engine.state['players'][rival]['zones']
    battle = zones.get('battle') or []
    hand = zones.get('hand') or []
    b_idx = next((i for i, c in enumerate(battle) if c.get('instance_id') == actual_id), None)
    h_idx = next((i for i, c in enumerate(hand) if c.get('instance_id') == hypothesis_id), None)
    if b_idx is None or h_idx is None:
        return False
    battle[b_idx], hand[h_idx] = hand[h_idx], battle[b_idx]
    battle[b_idx]['face_up'] = False
    engine.engine_state['ready_cards'][rival] = hypothesis_id
    return True


def _ready_card(engine: Any, side: str, instance_id: str) -> bool:
    action = next(
        (
            a for a in engine.list_legal_actions(side)
            if a.get('type') == 'ready_card'
            and (a.get('payload') or {}).get('card_instance_id') == instance_id
        ),
        None,
    )
    if action is None:
        return False
    engine.submit_action(side, action['action_id'], {}, command_id=f'roll-ready-{side}')
    return True


def _fast_tactical_pick(engine: Any, side: str, actions: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Ultra-fast tactical heuristic used inside battle rollouts when no custom policy is supplied."""
    # Single legal action fast path
    if len(actions) == 1:
        act = actions[0]
        if act.get('type') == 'submit_decision':
            return act, _fast_decision_selection(engine, act)
        return act, {}

    # Priority: combo continuation > catch > decision > ready > pass
    best_combo = None
    best_combo_dmg = -1.0
    best_catch = None
    best_catch_score = -1.0
    for act in actions:
        atype = act.get('type')
        if atype == 'submit_decision':
            return act, _fast_decision_selection(engine, act)
        if atype in ('play_combo_pair', 'play_combo_card', 'play_combo_sequence', 'select_combo_followup', 'select_combo_first'):
            cards = ([act['card']] if isinstance(act.get('card'), dict) else []) + [
                c for c in (act.get('cards') or []) if isinstance(c, dict)
            ]
            dmg = sum(float(c.get('damage') or 0) for c in cards)
            if dmg > best_combo_dmg:
                best_combo_dmg = dmg
                best_combo = act
        elif atype == 'play_catch_card':
            c = act.get('card') if isinstance(act.get('card'), dict) else {}
            sc = float(c.get('damage') or 0) + (800.0 if str(c.get('hit') or '') == '콤보' else 0.0)
            if sc > best_catch_score:
                best_catch_score = sc
                best_catch = act

    if best_combo is not None:
        return best_combo, {}
    if best_catch is not None:
        return best_catch, {}

    # Prefer pass/end_combo/decline over random ready in re-ready loops unless only ready exists
    for pref in ('pass_phase', 'end_combo', 'decline_catch'):
        for act in actions:
            if act.get('type') == pref:
                return act, {}
    return actions[0], {}


def _fast_decision_selection(engine: Any, action: dict[str, Any]) -> dict[str, Any]:
    options = [o for o in (action.get('options') or []) if isinstance(o, dict) and o.get('id') is not None]
    ids = [str(o['id']) for o in options]
    minimum = max(0, int(action.get('minimum') or 0))
    pend = engine.engine_state.get('pending_decision') or {}
    kind = str(pend.get('kind') or '')
    if kind == 'optional_effect' and 'accept' in ids:
        # Decline self-sabotage Safety Distance unless combo threat, accept most battle triggers
        src = str((pend.get('source') or {}).get('ability_id') or '')
        if src == 'cb03-at-034-n1' and 'decline' in ids:
            return {'selected': ['decline']}
        return {'selected': ['accept']}
    if minimum == 0:
        return {'selected': []}
    return {'selected': ids[:minimum]}


def step_one_candidate(
    engine: Any,
    side: str,
    action: dict[str, Any],
    selections: dict[str, Any] | None = None,
    *,
    seed: str = 'lookahead',
) -> Any | None:
    """Clone ``engine`` and apply one candidate action, returning the next engine state."""
    ensure_lumen_gg_importable()
    from battlelog.game.engine import EngineError

    sim = clone_engine(engine, seed=seed, keep_events=False)
    try:
        sim.submit_action(side, action['action_id'], selections or {}, command_id='step-0')
    except (EngineError, KeyError, TypeError, ValueError):
        return None
    return sim


def rollout_ready_pair(
    engine: Any,
    side: str,
    my_card_id: str,
    rival_card_id: str,
    *,
    max_steps: int = 80,
    policy_fn: Callable[[Any, str, list[dict[str, Any]]], tuple[dict[str, Any], dict[str, Any]]] | None = None,
    seed: str = 'ready-rollout',
) -> BattleRolloutOutcome | None:
    """Simulate a single Ready pairing to battle completion on a fast single-copy engine clone."""
    ensure_lumen_gg_importable()
    from battlelog.game.engine import EngineError

    rival = _opponent(side)
    sim = clone_engine(engine, seed=seed, keep_events=False)
    players0 = sim.state.get('players') or {}
    my_hp0 = float((players0.get(side) or {}).get('hp') or 0)
    rv_hp0 = float((players0.get(rival) or {}).get('hp') or 0)
    my_hand0 = len(((players0.get(side) or {}).get('zones') or {}).get('hand') or [])
    rv_hand0 = len(((players0.get(rival) or {}).get('zones') or {}).get('hand') or [])
    turn0 = sim.state.get('turn')

    try:
        already = (sim.engine_state.get('ready_cards') or {}).get(rival)
        if already and already != rival_card_id:
            if not _swap_rival_ready(sim, rival, already, rival_card_id):
                return None

        pending = [(side, my_card_id)] + ([] if already else [(rival, rival_card_id)])
        for _attempt in range(2):
            for s, cid in list(pending):
                if _ready_card(sim, s, cid):
                    pending.remove((s, cid))
        if pending:
            return None

        picker = policy_fn or _fast_tactical_pick
        steps = 0
        for step in range(max_steps):
            if (
                sim.engine_state.get('status') != 'running'
                or sim.state.get('turn') != turn0
                or sim.state.get('phase') not in ('ready', 'battle')
            ):
                break
            actor, actions = _pick_acting_side(sim)
            if actor is None:
                if advance_clock_if_needed(sim):
                    continue
                break
            act, sels = picker(sim, actor, actions)
            sim.submit_action(actor, act['action_id'], sels, command_id=f'roll-{step}')
            steps += 1
    except (EngineError, KeyError, TypeError, ValueError):
        return None

    players1 = sim.state.get('players') or {}
    my_hp1 = float((players1.get(side) or {}).get('hp') or 0)
    rv_hp1 = float((players1.get(rival) or {}).get('hp') or 0)
    my_fp1 = float((players1.get(side) or {}).get('fp') or 0)
    rv_fp1 = float((players1.get(rival) or {}).get('fp') or 0)
    my_hand1 = len(((players1.get(side) or {}).get('zones') or {}).get('hand') or [])
    rv_hand1 = len(((players1.get(rival) or {}).get('zones') or {}).get('hand') or [])
    terminal = sim.engine_state.get('status') != 'running'

    return BattleRolloutOutcome(
        engine=sim,
        terminal=terminal,
        winner=sim.engine_state.get('winner') if terminal else None,
        damage_dealt=rv_hp0 - rv_hp1,
        damage_taken=my_hp0 - my_hp1,
        my_fp=my_fp1,
        rival_fp=rv_fp1,
        my_hand_delta=my_hand1 - my_hand0,
        rival_hand_delta=rv_hand1 - rv_hand0,
        steps=steps,
    )
