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


# 이번 대전에서 배운 버릇. 값은 사람 대전 기록에서, 처음 보는 사람들의 카드를 가장 잘 맞힌 것이다.
HABIT_WIDTH, HABIT_PRIOR, HABIT_BASE, HABIT_GAIN = 1.5, 2.0, 0.2, 0.5


def habit_distribution(q: np.ndarray, codes: list[str], history: list[dict[str, Any]], lead: float, trust: float) -> np.ndarray:
    """상대가 비슷한 FP 상황에서 냈던 카드 쪽으로 예측 ``q``를 옮긴다.

    사람마다 다르다: 같은 상황에 같은 수를 고집하는 사람도, 늘 섞는 사람도 있다. 이번 대전에서 "비슷한 상황에서 냈던 카드"가
    실제로 맞아 온 만큼만 믿는다. ``trust``는 처음의 믿음(0이면 끈다), ``lead``는 상대의 FP 우위, ``history``는 공개된 배틀 기록.
    """
    past = [(str(e['rival']), float(e.get('rival_fp') or 0) - float(e.get('me_fp') or 0)) for e in history if e.get('rival')]
    if not past or trust <= 0:
        return q
    cards, leads = np.array([c for c, _ in past]), np.array([x for _, x in past])
    evidence = 0.0
    for t in range(1, len(past)):
        near = np.exp(-np.abs(leads[:t] - leads[t]) / HABIT_WIDTH)
        if near.sum() > 0.3:
            hit = (near[cards[:t] == cards[t]].sum() + HABIT_PRIOR / 7) / (near.sum() + HABIT_PRIOR)
            evidence += float(np.log(hit / HABIT_BASE))
    weight = 1.0 / (1.0 + np.exp(-(np.log(trust / (1.0 - trust)) + HABIT_GAIN * evidence)))
    near = np.exp(-np.abs(leads - lead) / HABIT_WIDTH)
    seen = np.array([near[cards == code].sum() for code in codes])
    if seen.sum() <= 0.2:
        return q
    return (1.0 - weight) * q + weight * (seen + HABIT_PRIOR * q) / (seen.sum() + HABIT_PRIOR)


def fp_lead(observation: dict[str, Any], role: str) -> float:
    """상대의 FP 우위(내 FP보다 얼마나 많은지)."""
    players = (observation.get('state') or {}).get('players') or {}
    fp = {side: float((players.get(side) or {}).get('fp') or 0) for side in ('p1', 'p2')}
    return fp['p2' if role == 'p1' else 'p1'] - fp[role]


def look_rows(logits: np.ndarray, is_ready: list[bool], rows: int = 0, margin: float = 6.0) -> list[int]:
    """맞붙여 볼 내 후보: 정책 점수 상위 ``rows``개(1위보다 ``margin`` 넘게 낮은 것은 뺀다). 0이면 전부.

    정책이 아주 낮게 본 카드가 실제 사람에게는 정답일 때가 많아(하단만 치는 상대에게 하단 가드 등) 사이트는 전부 본다.
    """
    order = [int(i) for i in np.argsort(-logits)]
    if rows:
        order = [i for i in order[:rows] if logits[i] > logits.max() - margin]
    return [i for i in order if is_ready[i]]


def expect_counterplay(
    grid: np.ndarray, q: np.ndarray, prior: np.ndarray, strength: float, temperature: float, reply: float, rounds: int = 200,
) -> np.ndarray:
    """상대가 내 선택 비율을 어느 정도 읽고 맞받아친다고 볼 때의 카드별 기대 승률(``grid @ q``를 대신한다).

    내 비율은 ``prior``(정책 점수)와 기대 승률로, 상대 비율은 예측 ``q``와 상대의 기대 승률로 정해지고, 서로 맞물리는 점을 찾는다.
    ``reply``가 0이면 상대는 예측대로만 내고, 클수록 내가 자주 내는 카드를 이기는 쪽으로 옮겨 온다. 그래서 한 장만 고집하면
    그 카드의 값이 스스로 떨어져, 값이 비슷한 카드끼리 섞게 된다.
    """
    base = prior / temperature
    y, mean = q.copy(), np.zeros(len(grid))
    for i in range(rounds):
        x = base + strength * (grid @ y)
        x = np.exp(x - x.max())
        mean += (x / x.sum() - mean) / (i + 1)          # 평균 비율에 맞받아치게 하면 진동하지 않고 모인다
        y = q * np.exp(-reply * (mean @ grid - (mean @ grid).min()))
        y = y / y.sum()
    return grid @ y


def look_scores(logits: np.ndarray, rows: list[int], values: np.ndarray, strength: float, prior: float) -> np.ndarray | None:
    """레디를 뽑을 점수(softmax하면 확률). 재지 않은 후보는 내지 않고, 하나도 재지 못했으면 ``None``.

    ``strength``는 기대 승률을, ``prior``는 정책 점수를 믿는 정도다. 라이브 첫 9판(레디 99번)에서 실제 사람이 낸 카드로 채점하니
    자가대국으로 배운 정책은 "아무거나"와 같았고, 정책을 빼고(0) 기대 승률로만 고르면 턴당 체력 차가 약 200 나아졌다.
    """
    good = ~np.isnan(values)
    if not good.any():
        return None
    out = np.full(len(logits), -np.inf)
    at = np.asarray(rows)[good]
    out[at] = prior * (logits[at] - logits[at].max()) + strength * (values[good] - values[good].max())
    return out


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
    narrow: int = 0,
) -> tuple[np.ndarray, dict[str, Any]]:
    """카드마다의 기대 승률(재지 못했으면 nan)과 자세한 값. ``value``는 관측 목록 → 승률.

    ``narrow``를 주면 가장 그럴듯한 상대 카드 두 장에는 내 카드를 모두 붙여 보고, 나은 ``narrow``장만 남겨 나머지 상대 카드와 붙인다.
    """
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
    rows = list(range(len(card_ids)))
    waiting: list[dict[str, Any]] = []
    cells: list[tuple[int, int]] = []

    def settle() -> None:
        if waiting:
            for (a, b), v in zip(cells, value(waiting)):
                grid[a, b] = float(v)
            waiting.clear()
            cells.clear()

    for b, j in enumerate(keep):            # 가장 그럴듯한 상대 카드부터 잰다
        spent = time.monotonic() - t0
        if b >= 2 and spent * (b + 1) / b > seconds:      # 하나를 더 재면 제한 시간을 넘긴다. 한 장에만 맞추면 위험하므로 두 장까지는 잰다
            break
        if narrow and b == 2:
            settle()
            first = np.nan_to_num(grid[:, :2], nan=0.0) @ q[keep[:2]]
            rows = sorted(int(a) for a in np.argsort(-first)[:narrow])
        for a in rows:
            if time.monotonic() - t0 > 1.5 * seconds:      # 콤보가 길어 두 장도 다 못 재는 국면의 상한. 잰 카드끼리만 견준다
                break
            try:
                sim = base.ready_position(card_ids[a], rivals[j]['instance_id'])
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
    settle()
    # 낼 수 없는 상대 카드(열이 빈 것)와 못 낸 내 카드(칸이 빈 것)를 뺀다
    done = ~np.isnan(grid[rows]).all(axis=0)
    rows = [a for a in rows if not np.isnan(grid[a, done]).any()]
    w = q[keep] / q[keep].sum()
    out = np.full(len(card_ids), np.nan)
    if rows and done.any():
        out[rows] = grid[np.ix_(rows, np.flatnonzero(done))] @ (w[done] / w[done].sum())
    return out, {'grid': grid, 'rivals': [rivals[j]['code'] for j in keep], 'q': w, 'done': done, 'sec': time.monotonic() - t0}
