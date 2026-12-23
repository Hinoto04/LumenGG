# 자동 생성 파일: LumenConAI/play_ai/ready_lookahead.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""레디 수읽기: 내 카드와 상대가 낼 법한 카드를 엔진 사본으로 실제로 맞붙여 보고, 그 뒤 국면을 평가 신경망으로 잰다.

상대가 무엇을 낼지는 사람 대전 기록으로 배운 모방 정책을 상대 자리에 앉혀 예측한다(``seat_distribution``). 상대 패는 규칙상 공개 정보다.
상대가 이미 엎어 낸 카드가 무엇인지는 쓰지 않는다: 예측할 때는 카드를 패로 되돌리고, 맞붙일 때는 가정한 카드로 바꿔 놓고 둔다.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import numpy as np

STEP_LIMIT = 60
PLAN_PASSES = ((1, 2),)
PLAN_SECONDS = 0.4
IDLE_TYPES = frozenset({'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind'})


def rival_pool(observation: dict[str, Any], role: str | None = None) -> list[dict[str, Any]]:
    """상대가 냈거나 낼 수 있는 카드. 공개한 채 레디했으면 그 카드 하나다."""
    if role:
        rival = ((observation.get('state') or {}).get('players') or {}).get('p2' if role == 'p1' else 'p1') or {}
        shown = [c for c in (rival.get('zones') or {}).get('battle') or [] if isinstance(c, dict) and c.get('code') and c.get('instance_id') and not c.get('hidden')]
        if len(shown) == 1:
            return shown
    memory = observation.get('memory') or {}
    cards = memory.get('rival_ready_pool') or memory.get('rival_hand') or []
    out: dict[str, dict[str, Any]] = {}
    for c in cards:          # 같은 카드 여러 장은 한 번만 센다(예측 확률이 카드 이름마다 하나다)
        if isinstance(c, dict) and c.get('code') and c.get('instance_id') and '특성' not in str(c.get('type') or ''):
            out.setdefault(str(c['code']), c)
    return list(out.values())


def rival_distribution(cards: list[dict[str, Any]], opp_logits: np.ndarray, encode: Callable[[str], int], temperature: float = 1.0) -> np.ndarray:
    x = np.array([opp_logits[encode(str(c['code']))] for c in cards], np.float64) / temperature
    x = np.exp(x - x.max())
    return x / x.sum()


def seat_distribution(
    engine: Any, role: str, rivals: list[dict[str, Any]], score: Callable[[dict[str, Any], str, list[Any], Any], np.ndarray],
) -> np.ndarray | None:
    """상대 자리에서 레디 직전 국면을 보고 사람 모방 정책이 각 카드를 낼 확률. ``score(관측, 자리, 후보, 엔진)`` → 정책 점수."""
    from battlelog.game.ai_combo import clone
    from battlelog.game.neural.features import expand_legal_candidates

    rival = 'p2' if role == 'p1' else 'p1'
    copied = clone(engine)
    copied.__class__ = type(engine)
    zones = copied.state['players'][rival]['zones']
    readied = (copied.engine_state.get('ready_cards') or {}).get(rival)
    if readied:
        card = next((c for c in zones.get('battle') or [] if c.get('instance_id') == readied), None)
        if card is None:
            return None
        zones['battle'] = [c for c in zones['battle'] if c is not card]
        zones['hand'] = [*zones['hand'], card]
        copied.engine_state['ready_cards'].pop(rival)
    zones['hand'] = sorted(zones['hand'], key=lambda c: (str(c.get('code')), str(c.get('instance_id'))))      # 순서로 새지 않게
    observation = copied.observe(rival, include_memory=True)
    cands = [c for c in expand_legal_candidates(observation, rival, max_multi_subsets=24) if c.action.get('type') == 'ready_card'][:32]
    if not cands:
        return None
    logits = np.asarray(score(observation, rival, cands, copied), np.float64)
    p = np.exp(logits - logits.max())
    by_code: dict[str, float] = {}
    for c, x in zip(cands, p / p.sum()):
        code = str((c.card_codes or ('',))[0])
        by_code[code] = by_code.get(code, 0.0) + float(x)
    q = np.array([by_code.get(str(c['code']), 0.0) for c in rivals])
    return q / q.sum() if q.sum() > 0 else None


def hide_ready(engine: Any, rival: str) -> Any:
    """상대가 엎어 낸 카드와 패의 순서를 실제와 관계없이 늘 같은 모양으로 맞춘 사본. 순서 차이로도 숨은 카드가 새지 않게 한다."""
    from battlelog.game.ai_combo import clone
    from battlelog.game.ai_engine_eval import EngineReadyEvaluator

    copied = clone(engine)
    order = lambda c: (str(c.get('code')), str(c.get('instance_id')))
    zones = copied.state['players'][rival]['zones']
    readied = (copied.engine_state.get('ready_cards') or {}).get(rival)
    card = next((c for c in zones.get('battle') or [] if c.get('instance_id') == readied), None) if readied else None
    if card is not None and not card.get('face_up'):
        first = min([*zones['hand'], card], key=order)['instance_id']
        if first != readied:
            EngineReadyEvaluator._swap_ready(copied, rival, readied, first)
        zones['hand'].sort(key=order)
    return copied


def look_rows(logits: np.ndarray, is_ready: list[bool], rows: int, margin: float = 6.0) -> list[int]:
    """맞붙여 볼 내 후보: 정책 점수 상위 ``rows``개(1위보다 ``margin`` 넘게 낮은 것은 뺀다)."""
    return [int(i) for i in np.argsort(-logits)[:rows] if is_ready[i] and logits[i] > logits.max() - margin]


def look_bonus(count: int, rows: list[int], values: np.ndarray, strength: float, temperature: float = 0.3) -> np.ndarray:
    """정책 점수에 더할 값. 뽑기 온도로 나눠지므로 미리 곱해 둔다. 재지 않은 후보는 사실상 내지 않는다."""
    good = ~np.isnan(values)
    if not good.any():
        return np.zeros(count)
    add = np.full(count, -4.0)
    add[rows] = np.where(good, (values - np.nanmax(values)) * strength, 0.0) * temperature
    return add


def play_battle(engine: Any, role: str, weights: Any, *, plan_nodes: int = 14) -> None:
    """이번 배틀이 끝날 때(겟 직전)까지 둔다. 콤보·캐치는 콤보 계획기 한 번 훑기, 나머지 선택은 규칙 AI."""
    from battlelog.game.ai import choose_action
    from battlelog.game.ai_combo import plan_combo

    turn = engine.state.get('turn')
    for step in range(STEP_LIMIT):
        if engine.engine_state.get('status') != 'running' or engine.state.get('turn') != turn or engine.state.get('phase') not in ('ready', 'battle'):
            return
        picks = []
        pending = engine.engine_state.get('pending_decision') or {}
        owner = pending.get('owner')
        for side in ((owner,) if owner in ('p1', 'p2') else ('p1', 'p2')):
            obs = engine.observe(side, include_memory=True)
            actions = [a for a in obs.get('legal_actions') or [] if a.get('type') not in IDLE_TYPES]
            if not actions:
                continue
            if len(actions) == 1 and actions[0]['type'] != 'submit_decision':
                picks.append((0.0, side, actions[0], {}))
                continue
            plan = plan_combo(engine, obs, side, max_nodes=plan_nodes, passes=PLAN_PASSES, seconds=PLAN_SECONDS)
            if plan is not None:
                picks = [(1e9, side, plan.action, plan.selections)]
                break
            d = choose_action(obs, side, weights=weights, seed=f'look:{step}', temperature=0, ready_strategy='policy')
            if d is not None:
                picks.append((d.score, side, d.action, d.selections))
        if not picks:
            return
        _s, side, action, selections = max(picks, key=lambda x: (x[0], x[1] == engine.state.get('priority_player')))
        engine.submit_chosen(side, action, selections, f'look-{step}')


def ready_values(
    engine: Any, observation: dict[str, Any], role: str, card_ids: list[str], rivals: list[dict[str, Any]], q: np.ndarray,
    value: Callable[[list[dict[str, Any]]], np.ndarray], *, weights: Any = None, max_rivals: int = 5, cover: float = 0.9, seconds: float = 6.0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """카드마다의 기대 승률(재지 못했으면 nan)과 자세한 값. ``value``는 관측 목록 → 승률."""
    from battlelog.game.ai_combo import _PlanEngine, clone
    from battlelog.game.ai_engine_eval import EngineReadyEvaluator
    from battlelog.game.engine import AutomaticGameEngine

    order = np.argsort(-q)
    keep = [int(j) for n, j in enumerate(order) if n == 0 or (n < max_rivals and q[order[:n]].sum() < cover)]

    class Evaluator(EngineReadyEvaluator):
        def _copy(self):
            copied = clone(hidden)
            copied.__class__ = LookEngine
            return copied

        def _ready(self, copied, side, instance_id):
            action = next((a for a in copied.legal_actions(side) if a.get('type') == 'ready_card'
                           and (a.get('payload') or {}).get('card_instance_id') == instance_id), None)
            if action is None:
                return False
            copied.submit_chosen(side, action, {}, f'look-ready-{side}')
            return True

    class LookEngine(_PlanEngine):
        """낼 때만 방금 본 행동의 재검사를 건너뛴다. 관측에는 진짜 행동 목록이 들어가야 한다."""

        def player_actions(self, side):
            return list(self.chosen) if self.chosen else AutomaticGameEngine.player_actions(self, side)

        def submit_chosen(self, side, action, selections, command):
            self.chosen = (action,)
            try:
                self.submit_action(side, action['action_id'], selections, command_id=command)
            finally:
                self.chosen = ()

    hidden = hide_ready(engine, 'p2' if role == 'p1' else 'p1')
    base = Evaluator(engine, role, weights=weights)
    t0 = time.monotonic()
    grid = np.full((len(card_ids), len(keep)), np.nan)
    waiting, cells = [], []
    for b, j in enumerate(keep):            # 가장 그럴듯한 상대 카드부터 모든 내 카드를 잰다
        spent = time.monotonic() - t0
        if b >= 2 and spent * (b + 1) / b > seconds:      # 하나를 더 재면 제한 시간을 넘긴다. 한 장에만 맞추면 위험하므로 두 장까지는 잰다
            break
        for a, mine in enumerate(card_ids):
            try:
                sim = base.ready_position(mine, rivals[j]['instance_id'])
                if sim is None:
                    continue
                play_battle(sim, role, weights)
            except Exception:               # 가정이 규칙과 맞지 않는 칸만 버린다
                continue
            winner = sim.engine_state.get('winner')
            if sim.engine_state.get('status') != 'running':
                grid[a, b] = 0.5 if winner is None else float(winner == role)
            else:
                waiting.append(sim.observe(role, include_memory=True))
                cells.append((a, b))
    if waiting:
        for (a, b), v in zip(cells, value(waiting)):
            grid[a, b] = float(v)
    w = q[keep] / q[keep].sum()
    done = ~np.isnan(grid).any(axis=0)      # 시간이 모자라 못 잰 상대 카드는 뺀다
    out = grid[:, done] @ (w[done] / w[done].sum()) if done.any() else np.full(len(card_ids), np.nan)
    return out, {'grid': grid, 'rivals': [rivals[j]['code'] for j in keep], 'q': w, 'sec': time.monotonic() - t0}


def step_values(
    engine: Any, role: str, cands: list[Any], rows: list[int], value: Callable[[list[dict[str, Any]]], np.ndarray],
) -> np.ndarray:
    """겟·효과 선택: 후보를 하나씩 실제로 골라 본 바로 다음 국면의 승률. 고를 수 없던 후보는 nan."""
    from battlelog.game.ai_combo import clone

    out, waiting, at = np.full(len(rows), np.nan), [], []
    for k, i in enumerate(rows):
        copied = clone(engine)
        copied.chosen = (cands[i].action,)
        try:
            copied.submit_action(role, cands[i].action['action_id'], cands[i].selections, command_id='look-step')
        except Exception:
            continue
        copied.__class__ = type(engine)
        if copied.engine_state.get('status') != 'running':
            winner = copied.engine_state.get('winner')
            out[k] = 0.5 if winner is None else float(winner == role)
        else:
            waiting.append(copied.observe(role, include_memory=True))
            at.append(k)
    if waiting:
        out[at] = value(waiting)
    return out
