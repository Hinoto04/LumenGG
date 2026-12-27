# 자동 생성 파일: LumenConAI/play_ai/ready_lookahead.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""레디 수읽기: 내 카드와 상대가 낼 법한 카드를 엔진 사본으로 실제로 맞붙여 보고, 그 뒤 국면을 평가 신경망으로 잰다.

상대가 무엇을 낼지는 사람 대전 기록으로 배운 모방 정책을 상대 자리에 앉혀 예측한다(``seat_distribution``). 상대 패는 규칙상 공개 정보다.
상대가 이미 엎어 낸 카드가 무엇인지는 쓰지 않는다: 예측할 때는 카드를 패로 되돌리고, 맞붙일 때는 가정한 카드로 바꿔 놓고 둔다.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Callable, Iterator

import numpy as np

from battlelog.game.neural.play_ai import ready_guess
from battlelog.game.neural.play_ai.effect_usual import usual_choice

STEP_LIMIT = 60
# 맞붙여 볼 때 콤보·캐치를 훑는 폭과 수. 라이브 128턴의 실제 피해와 견줘 정했다: 한 길만 훑으면 우리 콤보·캐치를 빠뜨리고, 더 넓히면 시간만 는다.
PLAN_NODES = 40
PLAN_PASSES = ((1, 3), (3, 3))
PLAN_SECONDS = 0.8
IDLE_TYPES = frozenset({'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind'})


def rival_pool(observation: dict[str, Any], role: str | None = None) -> list[dict[str, Any]]:
    """상대가 냈거나 낼 수 있는 카드. 공개한 채 레디했으면 그 카드 하나다."""
    memory, open_hand = observation.get('memory') or {}, []
    if role:
        rival = ((observation.get('state') or {}).get('players') or {}).get('p2' if role == 'p1' else 'p1') or {}
        zones = rival.get('zones') or {}
        visible = lambda name: [c for c in zones.get(name) or [] if isinstance(c, dict) and c.get('code') and c.get('instance_id') and not c.get('hidden')]
        shown = visible('battle')
        if len(shown) == 1:
            return shown
        # 손에 든 채 앞면으로 공개된 카드는 기억(뒷면 카드만 담는다)에 없다. 이미 뒷면으로 레디했다면 아직 손에 보이는 카드는 낸 카드가 아니다
        open_hand = [] if memory.get('rival_ready_pool') else [c for c in visible('hand') if any(k in str(c.get('type') or '') for k in ('공격', '수비'))]
    cards = [*(memory.get('rival_ready_pool') or memory.get('rival_hand') or []), *open_hand]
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
    seen = np.array([near[cards == code].sum() for code in codes]) * (q > 0)          # 지금 낼 수 없는 카드(위압 중의 공격, 조건이 안 맞는 카드)는 버릇이라도 못 낸다
    if seen.sum() <= 0.2:
        return q
    return (1.0 - weight) * q + weight * (seen + HABIT_PRIOR * q) / (seen.sum() + HABIT_PRIOR)


# 내 버릇 숨기기: 한 턴 전으로 갈 때마다 남는 무게(최근에 낸 카드, 비슷한 상황에서 낸 카드)
OWN_RECENT, OWN_SITUATION = 0.5, 0.85


def own_habit(codes: list[str], history: list[dict[str, Any]], lead: float) -> np.ndarray:
    """내 카드마다, 최근에 냈거나 지금과 비슷한 FP 상황(``lead`` = 내 FP 우위)에서 냈던 만큼 커지는 무게(0 이상).

    사람은 이런 카드를 또 낼 것이라고 예상한다. 수읽기만 하던 어려움 AI는 비슷한 상황에서 36~46%로 같은 카드를 내서(사람은 30%) 읽힌다는
    의견을 받았다(2026-12-24).
    """
    out, names = np.zeros(len(codes)), np.array(codes)
    past = [(str(e['me']), float(e.get('me_fp') or 0) - float(e.get('rival_fp') or 0)) for e in history if e.get('me')]
    for age, (code, then) in enumerate(reversed(past)):
        out[names == code] += OWN_RECENT ** age + OWN_SITUATION ** age * np.exp(-abs(then - lead) / HABIT_WIDTH)
    return out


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


def guarded_mix(grid: np.ndarray, q: np.ndarray, worst: float, rounds: int = 200, spread: float = 0.0) -> np.ndarray:
    """상대가 ``q``대로 낼 때의 승률과 상대가 내 확률을 읽고 받아칠 때(최악)의 승률을 ``1-worst : worst``로 더해 가장 크게 하는 카드 확률.

    ``grid``는 내 카드 × 상대 카드의 승률(빈 칸 없음), ``q``의 합은 1. 상대가 ``worst``만큼은 가장 아픈 카드로 옮겨 온다고 보는 두 사람
    게임(제한된 내시 대응)을 후회 맞추기(CFR+)로 푼다. 정확한 해와의 차이는 승률 0.001 안쪽이다.

    사람은 AI의 방식에 맞춰 온다: 2026-12-24 라이브에서 수읽기만 쓰던 규칙은 그 전 기록으로 채점한 이득의 절반을 잃었다. 사람이 그만큼
    맞춰 온다고 보고 견주면 최악을 1/3쯤 섞은 것이 가장 나았고, 맞춰 오기 전의 기록에서도 섞지 않은 것과 거의 같았다.

    ``spread``를 주면 한 카드에 쏠린 만큼(확률의 제곱) 승률을 깎고 푼다. 값이 이만큼 안에서 비슷한 카드끼리는 섞고, 뚜렷이 나은 카드는 그대로 낸다.
    """
    pay = (1.0 - worst) * (grid @ q)[:, None] + worst * grid
    m, k = pay.shape
    regret, blame, mix = np.zeros(m), np.zeros(k), np.zeros(m)
    x, y = np.full(m, 1.0 / m), np.full(k, 1.0 / k)
    for n in range(1, rounds + 1):
        gain = pay @ y - 2.0 * spread * x
        regret = np.maximum(regret + gain - x @ gain, 0.0)
        x = regret / regret.sum() if regret.any() else np.full(m, 1.0 / m)
        loss = x @ pay
        blame = np.maximum(blame + y @ loss - loss, 0.0)
        y = blame / blame.sum() if blame.any() else np.full(k, 1.0 / k)
        mix += n * x
    return mix / mix.sum()


def foreseen_mix(grid: np.ndarray, q: np.ndarray, pull: float, fear: float = 0.0, spread: float = 0.0, rounds: int = 250) -> np.ndarray:
    """상대가 내 확률을 어느 만큼 알아채고, 내 승률이 낮은 카드 쪽으로 매끄럽게 옮겨 온다고 볼 때 가장 나은 카드 확률.

    ``guarded_mix``는 상대의 일부가 가장 아픈 카드 하나로 옮겨 온다고 본다. 실제 사람은 대개 승률 차이만큼 조금씩 옮겨 온다: 내가 ``y``로 섞으면 각 카드를
    ``q × exp(-pull × 그 카드에 대한 내 승률)``에 비례해 낸다. 사람 레디 기록에서 잰 세기는 1~4다. ``fear``는 그래도 가장 아픈 카드로 받아치는
    상대의 몫이다. 거울 오르기를 여러 곳에서 시작해 가장 나은 것을 쓴다.
    """
    m = len(grid)
    base = np.log(np.asarray(q, float) + 1e-12)
    top = np.argsort(-(grid @ q))[:3]
    y = np.vstack([np.full(m, 1.0 / m), 0.9 * np.eye(m)[top] + 0.1 / m, *([guarded_mix(grid, q, 0.35, spread=spread)] if fear > 0 else [])])
    best, out = -np.inf, y[0]
    for step in range(rounds):
        v = y @ grid
        z = base - pull * v
        r = np.exp(z - z.max(1, keepdims=True))
        r /= r.sum(1, keepdims=True)
        mean = (r * v).sum(1, keepdims=True)
        worth = (1.0 - fear) * mean[:, 0] + fear * v.min(1) - spread * (y * y).sum(1)
        n = int(worth.argmax())
        if worth[n] > best:          # 승률이 0과 1로 갈리는 막판에는 걸음이 넘쳐 흔들린다. 지나온 것 가운데 가장 나은 것을 쓴다
            best, out = worth[n], y[n]
        g = (1.0 - fear) * ((r - pull * r * (v - mean)) @ grid.T) + fear * grid[:, v.argmin(1)].T - 2.0 * spread * y
        y = y * np.exp(8.0 / (1.0 + step / 20.0) * (g - g.max(1, keepdims=True)))
        y = y / y.sum(1, keepdims=True)
    return out


def guard_scores(
    count: int, rows: list[int], values: np.ndarray, info: dict[str, Any], worst: float, *, spread: float = 0.0, fade: np.ndarray | None = None, pull: float = 0.0,
) -> np.ndarray | None:
    """``guarded_mix``의 확률을 ``look_scores``와 같은 꼴(softmax하면 확률)로. ``values``·``info``는 ``ready_values``의 결과다.

    ``fade``(``rows``의 카드마다 0 이상)만큼 확률을 exp(-fade)배로 낮춘다. 섞어 낼 만한 카드가 하나뿐이면 그대로 낸다.
    ``pull``을 주면 ``foreseen_mix``로 섞는다(``worst``는 그때 가장 아픈 카드로 받아치는 상대의 몫이다).
    """
    good, done = ~np.isnan(values), info['done']
    if not good.any():
        return None
    q = info['q'][done]
    grid = info['grid'][good][:, done]
    mix = foreseen_mix(grid, q / q.sum(), pull, worst, spread) if pull > 0 else guarded_mix(grid, q / q.sum(), worst, spread=spread)
    if fade is not None:
        mix = mix * np.exp(-fade[good])
        mix = mix / mix.sum()
    out = np.full(count, -np.inf)
    out[np.asarray(rows)[good]] = np.log(np.maximum(mix, 1e-12))
    return out


# 쓰면 그 배틀에서 살아남을 수 있는 카드를 쓸지 묻는 능력: 세이프티 디스턴스, 구사일생
LIFELINES = frozenset({'cb03-at-034-n1', 'pmp-at-050-n1'})


def _lifeline(engine: Any, action: dict[str, Any], selections: dict[str, Any] | None) -> list[str] | None:
    """``selections``가 살아남는 카드(``LIFELINES``, 그랩 무효)를 쓰지 않겠다는 답이면, 쓰겠다는 답. 아니면 ``None``."""
    pending = engine.engine_state.get('pending_decision') or {}
    kind, chosen = str(pending.get('kind') or ''), [str(x) for x in (selections or {}).get('selected') or []]
    options = [str(o['id']) for o in action.get('options') or [] if isinstance(o, dict) and o.get('id') is not None]
    if kind == 'optional_effect' and (pending.get('source') or {}).get('ability_id') in LIFELINES:
        return ['accept'] if chosen == ['decline'] and 'accept' in options else None
    if kind == 'grab_negation' and chosen in ([], ['decline']):
        return next(([o] for o in options if o != 'decline'), None)
    return None


def _cut_short(engine: Any, plan: Any, side: str) -> Any:
    """``side``가 이기는 콤보 계획 ``plan``을, 지는 쪽이 도중에 살아남는 카드로 끊은 직후의 엔진. 끊을 수 없으면 ``None``."""
    from battlelog.game.ai_combo import move_name

    now = look_clone(engine)
    for who, kind, payload, chosen in plan.path:
        action = next((a for a in now.player_actions(who) if a.get('type') == kind and move_name((who, a, chosen))[2] == payload), None)
        if action is None:
            return None
        selections = {} if chosen is None else {'selected': list(chosen)}
        saved = _lifeline(now, action, selections) if who != side and kind == 'submit_decision' else None
        now.submit_chosen(who, action, {'selected': saved} if saved else selections, 'look-cut')
        if saved:
            return now
    return None


def play_battle(engine: Any, role: str, weights: Any, *, plan_nodes: int = PLAN_NODES, memo: dict[Any, Any] | None = None) -> Any:
    """이번 배틀이 끝날 때(겟 직전)까지 둔 엔진. 콤보·캐치는 좁게 훑는 콤보 계획기, 효과는 흔히 고르는 것(``effect_usual``), 나머지는 규칙 AI.

    맞는 쪽이 얼마 남지 않게 되면(``NEAR_FINISH``) 끝내는 콤보가 있는지 넓게 이어 찾는다. 이것을 놓치면 지는 칸을 이기는 칸으로 본다.
    쓰지 않으면 지는 배틀에서는 어느 쪽이든 살아남는 카드(``LIFELINES``)를 쓴다고 본다. 사람은 세이프티 디스턴스를 물음의 1%에서만 쓰지만 죽게 되면 쓴다. 이것을
    셈하지 않아서, 체력을 100까지 깎는 블러디 메리를 "반드시 이긴다"고 보고 냈다가 막혀서 졌다(라이브의 한 판).

    계획기는 고른 길을 이미 끝까지 둬 봤으므로 그 국면에서 이어 간다. 한 장 낼 때마다 다시 계획하면 콤보가 긴 국면에서 몇 배 느리다.
    ``memo``는 같은 레디에서 갈라진 배틀끼리 찾은 콤보를 나눠 쓰는 곳이다(``plan_combo``).
    """
    from battlelog.game.ai import choose_action
    from battlelog.game.ai_combo import NEAR_FINISH, plan_combo

    from battlelog.game.neural.play_ai.effect_usual import thrifty
    from battlelog.game.neural.play_ai.reserve import stock

    turn = engine.state.get('turn')
    for step in range(STEP_LIMIT):
        if engine.engine_state.get('status') != 'running' or engine.state.get('turn') != turn or engine.state.get('phase') not in ('ready', 'battle'):
            return engine
        picks, plan = [], None
        pending = engine.engine_state.get('pending_decision') or {}
        owner = pending.get('owner')
        for side in ((owner,) if owner in ('p1', 'p2') else ('p1', 'p2')):
            every = engine.player_actions(side)
            engine.settled = True
            actions = [a for a in every if a.get('type') not in IDLE_TYPES]
            if not actions:
                continue
            if len(actions) == 1 and actions[0]['type'] != 'submit_decision':
                picks.append((0.0, side, actions[0], {}))
                continue
            plan = plan_combo(engine, {'legal_actions': every, 'state': engine.state}, side, memo=memo,
                              max_nodes=plan_nodes, passes=PLAN_PASSES, seconds=PLAN_SECONDS, near=NEAR_FINISH,
                              stock=stock(engine.state, side) if side == role and thrifty() else None)
            if plan is not None:
                break
            usual = usual_choice(engine, side, actions[0], side == role) if actions[0]['type'] == 'submit_decision' else None
            if usual is not None:
                picks.append((0.0, side, actions[0], {'selected': usual}))
                continue
            engine.chosen = every           # 관측을 만들 때 방금 구한 행동 목록을 다시 구하지 않게
            try:
                obs = engine.observe(side, include_memory=True)
            finally:
                engine.chosen = ()
            d = choose_action(obs, side, weights=weights, seed=f'look:{step}', temperature=0, ready_strategy='policy')
            if d is not None:
                picks.append((d.score, side, d.action, d.selections))
        if plan is not None:
            cut = _cut_short(engine, plan, side) if plan.end.engine_state.get('winner') == side else None
            if cut is not None:
                engine = cut
                continue
            plan.end.__class__, engine = type(engine), plan.end
            engine.chosen = ()
            if plan.leave:
                engine.submit_chosen(side, plan.leave, {}, f'look-{step}')
            continue
        if not picks:
            return engine
        _s, side, action, selections = max(picks, key=lambda x: (x[0], x[1] == engine.state.get('priority_player')))
        saved = _lifeline(engine, action, selections) if action['type'] == 'submit_decision' else None
        if saved:          # 쓰지 않고 끝까지 둬 본다. 살아남으면 그대로 아낀 것이 답이고, 지면 쓴다
            end = look_clone(engine)
            end.submit_chosen(side, action, selections, f'look-{step}')
            end = play_battle(end, role, weights, plan_nodes=plan_nodes, memo=memo)
            if end.engine_state.get('winner') != ('p2' if side == 'p1' else 'p1'):
                return end
            selections = {'selected': saved}
        engine.submit_chosen(side, action, selections, f'look-{step}')
    return engine


@lru_cache(maxsize=1)
def _look_classes() -> tuple[type, type]:
    """맞붙여 볼 때 쓰는 엔진과 평가기. battlelog는 쓸 때 불러온다."""
    from battlelog.game.ai_combo import _PlanEngine, clone
    from battlelog.game.ai_engine_eval import EngineReadyEvaluator
    from battlelog.game.engine import AutomaticGameEngine

    class LookEngine(_PlanEngine):
        """낼 때만 방금 본 행동의 재검사를 건너뛴다. 관측에는 진짜 행동 목록이 들어가야 한다."""

        settled = False        # 지속 효과를 방금 다시 셈했고 그 뒤로 아무것도 두지 않았다: 다른 자리의 행동 목록과 관측은 그대로 쓴다

        def _refresh_continuous_rules(self):
            if not self.settled:
                super()._refresh_continuous_rules()

        def player_actions(self, side):
            return list(self.chosen) if self.chosen else AutomaticGameEngine.player_actions(self, side)

        def submit_chosen(self, side, action, selections, command):
            self.settled = False
            self.chosen = (action,)
            try:
                self.submit_action(side, action['action_id'], selections, command_id=command)
            finally:
                self.chosen = ()

    class Evaluator(EngineReadyEvaluator):
        hidden = None
        halves = None        # 내 카드 → 그 카드만 레디한 국면. 상대 카드마다 내 레디부터 다시 하지 않는다

        def _copy(self, source=None):
            copied = clone(source or self.hidden)
            copied.__class__ = LookEngine
            return copied

        def ready_position(self, my_id, rival_id):
            if not (self.hidden.engine_state.get('ready_cards') or {}):
                if my_id not in self.halves:
                    half = self._copy()
                    self.halves[my_id] = half if self._ready(half, self.role, my_id) else None
                half = self.halves[my_id]
                if half is not None:
                    copied = self._copy(half)
                    if self._ready(copied, 'p2' if self.role == 'p1' else 'p1', rival_id):
                        return copied
            return super().ready_position(my_id, rival_id)

        def _ready(self, copied, side, instance_id):
            action = next((a for a in copied.legal_actions(side) if a.get('type') == 'ready_card'
                           and (a.get('payload') or {}).get('card_instance_id') == instance_id), None)
            if action is None:
                return False
            copied.submit_chosen(side, action, {}, f'look-ready-{side}')
            return True

    return LookEngine, Evaluator


def look_clone(engine: Any) -> Any:
    from battlelog.game.ai_combo import clone

    copied = clone(engine)
    copied.__class__ = _look_classes()[0]
    return copied


def _evaluator(engine: Any, role: str, weights: Any) -> Any:
    evaluator = _look_classes()[1](engine, role, weights=weights)
    evaluator.hidden, evaluator.halves = hide_ready(engine, 'p2' if role == 'p1' else 'p1'), {}
    return evaluator


# 겟 건너뛰기를 배운 평가 신경망은 상대 종류를 담은 카드의 표시 두 칸(내가 · 상대가 건너뛴다)으로 이것을 본다.
SKIP_FLAGS = slice(4, 6)


def get_skipped(engine: Any) -> list[str]:
    """배틀이 끝난 국면에서 이번 겟을 건너뛰는 자리들. 관측에는 없어서 평가 신경망에 따로 알려 준다."""
    return list(engine.engine_state.get('get_skipped_players') or []) if engine.state.get('phase') == 'get' else []


class PartDone(BaseException):
    """나눠 맡은 몫의 표를 다 만들었다. 결정까지 가지 않고 표만 들고 빠져나온다(``Exception``이 아니라 중간의 대비책에 잡히지 않는다)."""

    def __init__(self, table: dict[str, Any]) -> None:
        super().__init__('나눠 맡은 표')
        self.table = table


# 표를 어떻게 만들지: None = 혼자 다 만든다, ('part', 번째, 몫 수) = 내 카드 가운데 한 몫만, ('whole', [몫들의 표]) = 이미 만든 몫을 합쳐 쓴다
_split: tuple | None = None


@contextmanager
def split_look(how: tuple | None) -> Iterator[None]:
    """이 안에서 하는 수읽기의 표를 나눠 만들거나(``PartDone``으로 나온다) 나눠 만든 것을 합쳐 쓴다. 브라우저가 워커 여럿으로 계산할 때 쓴다."""
    global _split
    before, _split = _split, how
    try:
        yield
    finally:
        _split = before


def _join(tables: list[dict[str, Any]], ids: list[str], rivals: list[str], full: int) -> tuple[np.ndarray, list[int], np.ndarray] | None:
    """나눠 만든 표들 → (합친 표, 견줄 내 카드들, 배틀 뒤에 남은 것). 같은 국면의 것이 아니거나 비었으면 ``None``."""
    grid, done = np.full((len(ids), len(rivals)), np.nan), []
    after = np.full((*grid.shape, len(LEFT)), np.nan)
    for t in tables:
        if not isinstance(t, dict) or t.get('ids') != ids or t.get('rivals') != rivals:
            return None
        if t['rows']:
            grid[t['rows']] = np.array(t['grid'], dtype=np.float64)       # 빈칸(None)은 nan이 된다
            for a, line in zip(t['rows'], t.get('after') or ()):
                for b, cell in enumerate(line):
                    if cell:
                        after[a, b] = cell
            done.append(int(t['cols']))
    cols = min(done, default=0)            # 어느 몫이든 시간이 모자라 못 본 상대 카드는 모두 빼야 내 카드끼리 견줄 수 있다
    if not cols:
        return None
    grid[:, cols:] = np.nan
    seen = ~np.isnan(grid)
    return grid, [a for a in range(len(ids)) if seen[a, full:].any() or (cols <= full and seen[a].any())], after


def rows_to_keep(rows: int, left: int, room: float, low: int) -> int:
    """시간이 모자랄 때, 남은 상대 카드 ``left``장을 ``room``칸 안에서 모두 보려면 다음 상대 카드에 내 카드를 몇 장 붙일지.

    상대 카드를 하나씩 더 볼 때마다 고르게 줄여 마지막 카드까지 간다(적어도 ``low``장). 앞에서 끊으면 뒤쪽의 치명적인 카드를 못 본다: 2026-12-24 라이브에서
    세 장까지만 본 휴대폰이, 못 본 카드에 걸리면 승률이 0%인 카드를 92% 이기던 국면에서 냈다. 라이브 레디 620번의 전체 표로 흉내 내면 잴 수 있는 칸이
    20~26개일 때 레디 한 번에 승률이 0.4~0.6%p 나았다. 시간이 넉넉하면 줄이지 않는 쪽이 낫다.
    """
    for top in range(rows, low, -1):
        for last in range(top, low - 1, -1):
            if sum(max(last, round(top + (last - top) * i / max(1, left - 1))) for i in range(left)) <= room:
                return top
    return min(rows, low)


# 배틀 뒤에 남은 것(``ready_values``의 ``info['after']``)
LEFT = ('내 체력', '내 FP', '상대 체력', '상대 FP', '내 패', '상대 패')


def left_over(observation: dict[str, Any], role: str) -> tuple[float, ...]:
    players = (observation.get('state') or {}).get('players') or {}
    me, foe = players.get(role) or {}, players.get('p2' if role == 'p1' else 'p1') or {}
    hand = lambda p: float(len((p.get('zones') or {}).get('hand') or []))
    return (float(me.get('hp') or 0), float(me.get('fp') or 0), float(foe.get('hp') or 0), float(foe.get('fp') or 0), hand(me), hand(foe))


class _Board:
    """내 카드 × 상대 카드의 표. 칸마다 엔진으로 맞붙여 보고, 끝난 국면은 모았다가 한꺼번에 ``value``(관측 목록 → 승률)로 잰다."""

    def __init__(
        self, bases: list[Any], card_ids: list[str], foes: list[dict[str, Any]], role: str, weights: Any, value: Callable[[list[dict[str, Any]]], np.ndarray],
        judge: Callable[[Any], float | None] | None = None,
    ) -> None:
        self.bases, self.card_ids, self.foes, self.role, self.weights, self.value, self.judge = bases, card_ids, foes, role, weights, value, judge
        self.grid = np.full((len(card_ids), len(foes)), np.nan)
        self.after = np.full((*self.grid.shape, len(LEFT)), np.nan)          # 배틀 뒤에 남은 것. 그 배틀에서 게임이 끝난 칸은 비워 둔다
        self.tried = np.zeros(self.grid.shape, bool)
        self.waiting: list[tuple[int, int, dict[str, Any]]] = []
        self.memo: dict[Any, Any] = {}

    def see(self, a: int, b: int) -> None:
        """칸 하나를 둬 본다. 낼 수 없는 카드이거나 가정이 규칙과 맞지 않으면 빈칸으로 남는다."""
        self.tried[a, b] = True
        try:
            sim = self.bases[a].ready_position(self.card_ids[a], self.foes[b]['instance_id'])
            if sim is None:
                return
            sim = play_battle(sim, self.role, self.weights, memo=self.memo)
        except Exception:
            return
        winner = sim.engine_state.get('winner')
        if sim.engine_state.get('status') != 'running':
            self.grid[a, b] = 0.5 if winner is None else float(winner == self.role)
            return
        deeper = self.judge(sim) if self.judge else None
        if deeper is not None:
            self.grid[a, b] = deeper
        else:
            self.waiting.append((a, b, {**sim.observe(self.role, include_memory=True), 'get_skipped': get_skipped(sim)}))

    def settle(self) -> None:
        if self.waiting:
            for (a, b, seen), v in zip(self.waiting, self.value([seen for _a, _b, seen in self.waiting])):
                self.grid[a, b], self.after[a, b] = float(v), left_over(seen, self.role)
            self.waiting = []

    def share(self) -> list[list[Any]]:
        """나눠 맡은 몫을 JSON으로: 둬 본 칸마다 [줄, 열, 승률(못 냈으면 None), 배틀 뒤에 남은 것]."""
        clean = lambda v: None if np.isnan(v) else float(v)
        return [[int(a), int(b), clean(self.grid[a, b]), None if np.isnan(self.after[a, b, 0]) else [float(v) for v in self.after[a, b]]] for a, b in np.argwhere(self.tried)]


def ready_values(
    engine: Any, observation: dict[str, Any], role: str, card_ids: list[str], rivals: list[dict[str, Any]], q: np.ndarray,
    value: Callable[[list[dict[str, Any]]], np.ndarray], *, weights: Any = None, max_rivals: int = 5, cover: float = 0.9, seconds: float = 6.0,
    narrow: int = 0, full: int = 2, engines: list[Any] | None = None, judge: Callable[[Any], float | None] | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """카드마다의 기대 승률(재지 못했으면 nan)과 자세한 값. ``value``는 관측 목록 → 승률.

    ``narrow``를 주면 가장 그럴듯한 상대 카드 ``full``장에는 내 카드를 모두 붙여 보고, 나은 ``narrow``장만 남겨 나머지 상대 카드와 붙인다.
    그대로는 ``seconds`` 안에 다 못 볼 것 같으면 내 카드를 더 빨리 줄여서라도 상대 카드를 끝까지 본다(``rows_to_keep``).
    ``engines``는 내 카드마다 따로 쓸 국면(겟 수읽기가 손패를 바꿔 끼운 것). 없으면 모두 ``engine``이다.
    ``judge``를 주면 배틀이 끝난 엔진을 하나씩 넘겨 승률을 받는다(한 턴 더 내다볼 때). ``None``을 돌려준 국면만 ``value``로 잰다.
    """
    order = np.argsort(-q)
    keep = [int(j) for n, j in enumerate(order) if n == 0 or (n < max_rivals and q[order[:n]].sum() < cover)]

    how, names = _split or ('all',), ([str(x) for x in card_ids], [str(rivals[j]['code']) for j in keep])
    joined = _join(how[1], *names, full if narrow else len(keep)) if how[0] == 'whole' else None
    bases = [] if joined else [_evaluator(e, role, weights) for e in engines] if engines else [_evaluator(engine, role, weights)] * len(card_ids)
    t0 = time.monotonic()
    board = _Board(bases, card_ids, [rivals[j] for j in keep], role, weights, value, judge)
    grid, after, settle = board.grid, board.after, board.settle
    rows = list(range(len(card_ids)))
    if how[0] == 'part':
        rows = rows[how[1]::how[2]]
        narrow = narrow and -(-narrow // how[2]) + 1        # 좋은 카드가 한 몫에 몰릴 수 있어 하나씩 더 남긴다
    mine, cols = list(rows), 0
    cut, hurried, tried = False, False, 0
    low = 1 if how[0] == 'part' and how[2] > 1 else 2         # 적어도 두 장은 남겨 섞을 수 있게 한다. 나눠 맡으면 워커마다 한 장
    flexible = bool(narrow) and not engines        # 레디는 뺀 카드를 내지 않으면 그만이다. 겟은 뺀 후보에도 값을 매겨야 해서 서둘러 빼지 않는다

    for b in range(0 if joined else len(keep)):            # 가장 그럴듯한 상대 카드부터 잰다
        spent = time.monotonic() - t0
        if b >= 2 and not flexible and spent * (b + 1) / b > seconds:      # 하나를 더 재면 제한 시간을 넘긴다. 한 장에만 맞추면 위험하므로 두 장까지는 잰다
            break
        if narrow and b:
            plan = [len(rows) if c < full else min(narrow, len(rows)) for c in range(b, len(keep))]
            room = (seconds - spent) * tried / max(spent, 1e-9)         # 남은 시간에 더 잴 수 있는 칸
            if flexible and sum(plan) > room:
                if b >= 2 and room < min(low, len(rows)):
                    break
                hurried, plan[0] = True, rows_to_keep(len(rows), len(plan), room, low)
            if plan[0] < len(rows):
                settle()
                first = np.nan_to_num(grid[:, :b], nan=0.0) @ q[keep[:b]]
                rows = sorted([int(a) for a in np.argsort(-first) if int(a) in rows][:plan[0]])
        for a in rows:
            if time.monotonic() - t0 > 1.5 * seconds:      # 콤보가 길어 두 장도 다 못 재는 국면의 상한. 잰 카드끼리만 견준다
                cut = True
                break
            tried += 1
            board.see(a, b)
        cols += not cut
    settle()
    if how[0] == 'part':
        raise PartDone({'ids': names[0], 'rivals': names[1], 'rows': mine, 'cols': max(cols, int(not np.isnan(grid[mine]).all())), 'cut': cut, 'cells': tried,
                        'grid': [[None if np.isnan(v) else float(v) for v in grid[a]] for a in mine],
                        'after': [[None if np.isnan(c[0]) else [float(v) for v in c] for c in after[a]] for a in mine]})
    if joined:
        (grid, rows, after), cut, tried = joined, any(t['cut'] for t in how[1]), sum(int(t.get('cells') or 0) for t in how[1])
    # 낼 수 없는 상대 카드(열이 빈 것)와 못 낸 내 카드(칸이 빈 것)를 뺀다
    done = ~np.isnan(grid[rows]).all(axis=0)
    rows = [a for a in rows if not np.isnan(grid[a, done]).any()]
    w = q[keep] / q[keep].sum()
    out = np.full(len(card_ids), np.nan)
    if rows and done.any():
        out[rows] = grid[np.ix_(rows, np.flatnonzero(done))] @ (w[done] / w[done].sum())
    return out, {'grid': grid, 'after': after, 'rivals': [rivals[j]['code'] for j in keep], 'q': w, 'done': done, 'cut': cut, 'hurried': hurried, 'cells': tried,
                 'sec': time.monotonic() - t0}


def _gather(tables: list[dict[str, Any]], ids: list[str], rivals: list[str], board: _Board) -> bool:
    """나눠 맡은 몫들을 ``board``에 옮겨 적는다. 같은 국면의 것이 아니면 ``False``."""
    for t in tables:
        if not isinstance(t, dict) or t.get('ids') != ids or t.get('rivals') != rivals or 'seen' not in t:
            return False
    for t in tables:
        for a, b, win, left in t['seen']:
            board.tried[a, b] = True
            board.grid[a, b] = np.nan if win is None else win
            if left:
                board.after[a, b] = left
    return bool(board.tried.any())


# 나눠 맡으면 서로 무엇을 쟀는지 모른다. 시간의 이만큼은 남겨 두었다가, 합친 표로 고르려는 카드의 약점을 확인하는 데 쓴다.
CHECK_SHARE = 0.25
# 확인할 때 남은 칸의 값어치(``ready_guess.worth_seeing``, 표 전체의 합이 1)가 모두 이보다 작으면 시간이 남아도 그만둔다.
CHECKED = 0.01


def ready_table(
    engine: Any, observation: dict[str, Any], role: str, actions: list[dict[str, Any]], rivals: list[dict[str, Any]], q: np.ndarray,
    value: Callable[[list[dict[str, Any]]], np.ndarray], mix: Callable[[np.ndarray, np.ndarray], np.ndarray], *, weights: Any = None, max_rivals: int = 6,
    cover: float = 0.97, seconds: float = 4.0, read: Callable[[dict[str, Any]], np.ndarray] | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """레디의 표를 ``ready_values``와 같은 꼴로 만든다. 시간이 모자라도 내 카드나 상대 카드를 버리지 않는다.

    가장 그럴듯한 상대 카드에 내 카드를 모두 붙여 본 뒤, 결정을 바꿀 만한 칸부터 시간이 되는 데까지 재고(``ready_guess.worth_seeing``) 나머지는 어림으로
    메운다(``ready_guess.filled_wins``). ``mix``는 (표, 상대 카드의 확률) → 내 카드의 확률이고, 어느 칸이 중요한지 볼 때만 쓴다. 나눠 맡으면 바둑판 무늬로 나눠서
    몫마다 모든 줄과 열을 조금씩 보고, 합친 뒤에 남은 시간으로 중요한 칸을 더 본다. ``read``를 주면 표를 보고 상대 카드의 확률을 고친다(심리 읽기,
    ``info``와 같은 꼴 → 확률). 배틀 뒤에 남는 것(``info['after']``)도 메운다. ``info['seen']``은 실제로 둬 본 칸만 남긴 승률표다.
    """
    order = np.argsort(-q)
    keep = [int(j) for n, j in enumerate(order) if n == 0 or (n < max_rivals and q[order[:n]].sum() < cover)]
    foes, w = [rivals[j] for j in keep], q[keep] / q[keep].sum()
    ids, codes = [str((a.get('payload') or {}).get('card_instance_id')) for a in actions], [str(c['code']) for c in foes]
    t0, how = time.monotonic(), _split or ('all',)
    guess, left_guess = ready_guess.rough(engine, observation, role, actions, foes, weights=weights)
    board = _Board([], ids, foes, role, weights, value)

    def look() -> tuple[np.ndarray, dict[str, Any]]:
        """지금까지 잰 것으로 메운 표와 카드마다의 기대 승률. 둬 본 칸이 모두 안 된 카드는 낼 수 없는 카드로 보고 뺀다."""
        known = ~np.isnan(board.grid)
        done = known.any(axis=0) | ~board.tried.any(axis=0)
        able = known[:, done].any(axis=1) | ~board.tried[:, done].any(axis=1)
        after = board.after
        if not known.all():
            gone = known & np.isnan(after[..., 0])          # 그 배틀에서 게임이 끝난 칸. 남은 것이 없으므로 비워 둔다
            after = np.stack([ready_guess.filled(after[..., k], left_guess[..., k]) for k in range(len(LEFT))], -1)
            after[gone] = np.nan
        out, odds = np.full(len(ids), np.nan), np.where(done, w, 0.0) / max(1e-12, w[done].sum())
        info = {'grid': np.where(able[:, None] & done, ready_guess.filled_wins(board.grid, guess), np.nan), 'seen': board.grid, 'after': after,
                'rivals': [c['code'] for c in foes], 'q': odds, 'done': done}
        if read is not None and done.sum() > 1:
            info['q'] = read(info)
        if known.any():
            out[able] = info['grid'][able][:, done] @ info['q'][done]
        return out, info

    def explore(mine: np.ndarray, until: float, enough: float = 0.0) -> None:
        """``mine`` 가운데 중요한 칸부터 ``until``초까지 잰다."""
        while True:
            board.settle()
            left = mine & ~board.tried
            if not left.any() or time.monotonic() - t0 > until:
                return
            _values, info = look()
            table = np.where(np.isnan(info['grid']), 0.0, info['grid'])
            want = np.where(left, ready_guess.worth_seeing(table, info['q'], mix), -1.0)
            if want.max() < enough:
                return
            for k in np.argsort(-want, axis=None)[:ready_guess.BATCH]:
                a, b = divmod(int(k), len(foes))
                if left[a, b] and time.monotonic() - t0 <= until:
                    board.see(a, b)

    part, parts = how[1:] if how[0] == 'part' else (0, 1)
    mine = np.add.outer(np.arange(len(ids)), np.arange(len(foes))) % parts == part
    joined = how[0] == 'whole' and _gather(how[1], ids, codes, board)
    board.bases = [_evaluator(engine, role, weights)] * len(ids)
    if joined:
        explore(mine, seconds * CHECK_SHARE, CHECKED)
    else:
        until = seconds * (1.0 - CHECK_SHARE) if parts > 1 else seconds
        for a in np.flatnonzero(mine[:, 0]):
            if board.tried.any() and time.monotonic() - t0 > until:
                break
            board.see(int(a), 0)
        explore(mine, until)
    if how[0] == 'part':
        raise PartDone({'ids': ids, 'rivals': codes, 'seen': board.share(), 'cells': int(board.tried.sum()), 'cols': len(foes), 'cut': bool((mine & ~board.tried).any())})
    out, info = look()
    whole = bool(board.tried.all())
    return out, {**info, 'cut': not whole, 'hurried': not whole, 'cells': int(board.tried.sum()), 'sec': time.monotonic() - t0}


GET_TYPES = frozenset({'select_get_card', 'select_ultimate'})
# 겟을 넘기는 값: 가장 나쁜 겟보다 이만큼(승률) 낮게 친다. 자가대국으로 배운 정책은 라이브에서 가져올 수 있는 턴의 34~41%를 넘겼고(사람은 18~21%),
# 그 턴에 카드를 가져왔다면 다음 턴 체력 차가 110~160 나았다.
PASS_COST = 0.02


def next_ready(
    engine: Any, role: str, action: dict[str, Any], selections: dict[str, Any], weights: Any, score: Callable[[dict[str, Any], str, list[Any], Any], np.ndarray],
    *, own_get: bool = False, ended: bool = False,
) -> Any:
    """이 겟을 한 뒤 다음 턴 레디 직전까지 진행한 엔진. 판이 끝나거나 진행하지 못하면 ``None``.

    상대의 겟은 사람 모방 정책(``score``, ``seat_distribution``과 같은 꼴)의 1순위로, 효과는 흔히 고르는 것(``effect_usual``)으로, 그 밖의 선택은
    규칙 AI로 정한다.
    ``own_get``: 겟이 아닌 선택에서 시작했다. 내 겟이 남아 있으면 그것도 모방 정책이 고르고, 레디 앞에 남은 선택까지 마친다.
    ``ended``: 판이 끝났으면 끝난 엔진을 돌려준다. 루멘 단계(또는 레디 앞)의 선택에서 시작하면 같은 턴의 레디에서 멈춘다.
    """
    from battlelog.game.ai import choose_action
    from battlelog.game.neural.features import expand_legal_candidates

    copied, turn = look_clone(engine), engine.state.get('turn')
    copied.submit_chosen(role, action, selections, 'look-get')
    for step in range(STEP_LIMIT):
        if copied.engine_state.get('status') != 'running':
            return copied if ended else None
        if copied.state.get('turn') not in (turn, turn + 1):
            return None
        fresh = copied.state.get('turn') == turn + 1 or engine.state.get('phase') in ('lumen', 'ready')
        if fresh and copied.state.get('phase') == 'ready' and not (own_get and copied.engine_state.get('pending_decision')):
            return copied
        picks = []
        owner = (copied.engine_state.get('pending_decision') or {}).get('owner')
        for side in ((owner,) if owner in ('p1', 'p2') else ('p1', 'p2')):
            every = copied.player_actions(side)
            copied.settled = True
            actions = [a for a in every if a.get('type') not in IDLE_TYPES]
            if not actions:
                continue
            if len(actions) == 1 and actions[0]['type'] != 'submit_decision':
                picks.append((0.0, side, actions[0], {}))
                continue
            usual = usual_choice(copied, side, actions[0], side == role) if actions[0]['type'] == 'submit_decision' else None
            if usual is not None:
                picks.append((0.0, side, actions[0], {'selected': usual}))
                continue
            copied.chosen = every
            try:
                obs = copied.observe(side, include_memory=True)
            finally:
                copied.chosen = ()
            if (own_get or side != role) and any(a['type'] in GET_TYPES for a in actions):
                cands = [c for c in expand_legal_candidates(obs, side, max_multi_subsets=24) if c.action.get('type') not in IDLE_TYPES][:32]
                best = cands[int(np.argmax(score(obs, side, cands, copied)))]
                picks.append((1e6, side, best.action, best.selections))
                continue
            d = choose_action(obs, side, weights=weights, seed=f'look-get:{step}', temperature=0, ready_strategy='policy')
            if d is not None:
                picks.append((d.score, side, d.action, d.selections))
        if not picks:
            return None
        _s, side, act, sel = max(picks, key=lambda x: (x[0], x[1] == copied.state.get('priority_player')))
        copied.submit_chosen(side, act, sel, f'look-get-{step}')
    return None


def _swap_in(engine: Any, role: str, out_id: str, in_id: str) -> Any:
    """손패의 ``out_id`` 대신 ``in_id``를 가져온 국면(둘의 자리를 맞바꾼 사본). 없으면 ``None``."""
    copied = look_clone(engine)
    zones = copied.state['players'][role]['zones']
    at = {str(c.get('instance_id')): (name, i) for name, cards in zones.items() for i, c in enumerate(cards) if isinstance(c, dict)}
    if at.get(out_id, ('',))[0] != 'hand' or in_id not in at:
        return None
    (_, i), (name, j) = at[out_id], at[in_id]
    zones['hand'][i], zones[name][j] = zones[name][j], zones['hand'][i]
    return copied


def get_values(
    engine: Any, role: str, cands: list[Any], logits: np.ndarray, predict: Callable[[Any, dict[str, Any], list[dict[str, Any]]], np.ndarray],
    score: Callable[[dict[str, Any], str, list[Any], Any], np.ndarray], value: Callable[[list[dict[str, Any]]], np.ndarray], *,
    weights: Any = None, max_rivals: int = 3, narrow: int = 4, seconds: float = 6.0, whole: float = 0.0,
) -> tuple[np.ndarray, dict[str, Any]] | None:
    """후보마다, 가져온 카드를 다음 턴에 냈을 때의 기대 승률과 그 카드가 든 손패 전체의 값을 섞은 것. 하나도 재지 못하면 ``None``.

    정책의 1순위를 가져왔다고 보고 다음 레디까지 한 번만 진행한 뒤, 나머지 후보는 그 카드와 바꿔 끼워 잰다.
    ``predict(엔진, 관측, 상대 카드들)``은 그때 상대가 낼 카드의 확률이다.

    라이브의 겟 80번을 실제 다음 턴 상대 카드로 채점하니 자가대국으로 배운 겟은 "아무거나"와 같았고, 바로 냈을 때의 값으로 고르면 턴당 체력 차가
    약 130 나았다. 그래도 바로 내지 않을 카드의 값은 놓친다: 후보마다 손패 전체로 다음 레디를 끝까지 푼 승률에 견주면 한 번에 0.7~1.0%p씩 손해였다
    (AI끼리의 겟 128번). 평가 신경망이 본 그 손패의 값을 ``whole``만큼(0.9) 섞으면 배틀을 더 두지 않고도 손해가 절반으로 준다.
    """
    ident = lambda c: str((c.action.get('payload') or {}).get('card_instance_id') or '')
    gets = [i for i, c in enumerate(cands) if c.action.get('type') in GET_TYPES and ident(c)]
    if not gets or len(cands) < 2:
        return None
    first = max(gets, key=lambda i: logits[i])
    ahead = next_ready(engine, role, cands[first].action, cands[first].selections, weights, score)
    if ahead is None:
        return None
    observation = ahead.observe(role, include_memory=True)
    rivals = rival_pool(observation, role)
    if not rivals:
        return None
    worlds = {i: ahead if i == first else _swap_in(ahead, role, ident(cands[first]), ident(cands[i])) for i in gets}
    gets = [i for i in gets if worlds[i] is not None]
    values = np.full(len(cands), np.nan)
    values[gets], info = ready_values(
        ahead, observation, role, [ident(cands[i]) for i in gets], rivals, predict(ahead, observation, rivals), value, weights=weights,
        max_rivals=max_rivals, narrow=narrow, seconds=seconds, engines=[worlds[i] for i in gets],
    )
    grid, w = info['grid'], info['q']
    for k, i in enumerate(gets):            # 두 장까지만 재고 뺀 후보는 거기까지의 값으로
        seen = ~np.isnan(grid[k])
        if np.isnan(values[i]) and seen.any():
            values[i] = grid[k, seen] @ w[seen] / w[seen].sum()
    if np.isnan(values).all():
        return None
    if whole:
        held = value([{**worlds[i].observe(role, include_memory=True), 'get_skipped': ()} for i in gets])
        low = np.nanmin(values)
        for i, v in zip(gets, held):            # 다음 턴에 레디할 수 없는 카드도 손패에 든 값은 안다
            values[i] = (1.0 - whole) * (low if np.isnan(values[i]) else values[i]) + whole * float(v)
    middle, worst = np.nanmean(values), np.nanmin(values)
    for i, c in enumerate(cands):
        if np.isnan(values[i]):        # 레디할 수 없는 카드는 가운데 값(정책이 정한다), 겟을 넘기는 것은 가장 나쁜 겟보다 조금 아래
            values[i] = middle if c.action.get('type') in GET_TYPES else worst - PASS_COST
    return values, info


HAND_LIMIT = 'hand_limit_discard'      # 패 한도를 넘어 버리는 결정의 종류
# 버릴 카드를 고를 때, 다음 턴에 쓰지 않을 카드끼리는 그 카드의 기대 승률이 낮은 쪽을 버린다(나중 턴을 위해).
KEEP_USEFUL = 0.25


def guarded_value(grid: np.ndarray, q: np.ndarray, worst: float) -> float:
    """이 손패(``grid``의 줄)로 레디할 때의 값: 예측대로일 때와 읽혔을 때의 승률을 ``worst`` 비중으로 더한 것(``guarded_mix``가 가장 크게 하는 값)."""
    mix = guarded_mix(grid, q, worst)
    return float((1.0 - worst) * (mix @ grid @ q) + worst * (mix @ grid).min())


def discard_values(
    engine: Any, role: str, cands: list[Any], logits: np.ndarray, predict: Callable[[Any, dict[str, Any], list[dict[str, Any]]], np.ndarray],
    score: Callable[[dict[str, Any], str, list[Any], Any], np.ndarray], value: Callable[[list[dict[str, Any]]], np.ndarray], *,
    weights: Any = None, worst: float = 0.5, max_rivals: int = 3, seconds: float = 6.0, whole: float = 0.0,
) -> tuple[np.ndarray, dict[str, Any]] | None:
    """패 한도로 한 장을 버릴 때, 후보마다 그 카드를 버린 손패로 다음 턴에 레디하는 값. 두 장 이상 버리거나 재지 못하면 ``None``.

    겟은 다음 턴을 보고 고르는데 버리기는 자가대국 정책이 골라서, 절반은 방금 골라 온 카드를 바로 버렸다(버린 카드가 손패 평균보다 쓸모
    있었고, 아무거나 버리는 것보다도 나빴다). 같은 기준으로 고르면 버릴 때마다 다음 턴 손패의 값이 승률 1.3%p쯤 오른다.

    ``whole``을 주면 배틀을 두지 않고, 그 카드를 버린 손패가 든 다음 레디 국면을 평가 신경망이 본 값으로 고른다. 선택지마다 다음 레디를 끝까지 푼
    승률에 견주면 다음 턴만 보고 버릴 때는 한 번에 1.3%p, 이렇게 버리면 0.4%p 손해다(AI끼리의 버리기 50번).
    """
    t0 = time.monotonic()
    picks = [[str(x) for x in (c.selections or {}).get('selected') or []] for c in cands]
    if len(cands) < 2 or any(len(p) != 1 for p in picks):
        return None
    ids = [p[0] for p in picks]
    first = int(np.argmax(logits))
    ahead = next_ready(engine, role, cands[first].action, cands[first].selections, weights, score)
    if ahead is None:
        return None
    observation = ahead.observe(role, include_memory=True)
    if whole:
        worlds = [ahead if i == first else _swap_in(ahead, role, card, ids[first]) for i, card in enumerate(ids)]
        good = [i for i, w in enumerate(worlds) if w is not None]
        if len(good) < 2:
            return None
        out = np.full(len(ids), -1.0)
        out[good] = value([{**worlds[i].observe(role, include_memory=True), 'get_skipped': ()} for i in good])
        return out, {'rivals': [], 'q': np.zeros(0), 'done': np.zeros(0, bool), 'cells': 0, 'sec': time.monotonic() - t0}
    rivals = rival_pool(observation, role)
    if not rivals:
        return None
    other = ids[next(i for i in range(len(ids)) if i != first)]
    back = _swap_in(ahead, role, other, ids[first])            # 정책이 버린 카드는 다시 들어온 국면에서 잰다
    if back is None:
        return None
    _values, info = ready_values(
        ahead, observation, role, ids, rivals, predict(ahead, observation, rivals), value, weights=weights, max_rivals=max_rivals, seconds=seconds,
        engines=[back if i == first else ahead for i in range(len(ids))],
    )
    grid, q = info['grid'], info['q']
    seen = ~np.isnan(grid)
    good = seen.any(axis=1)
    if good.sum() < 2:
        return None
    done = seen[good].all(axis=0)              # 시간이 모자라 일부 카드만 재 본 상대 카드는 빼고 견준다
    if not done.any():
        done = np.arange(grid.shape[1]) == int(seen.sum(axis=0).argmax())
        good = seen[:, done].all(axis=1)
    q = q[done] / q[done].sum()
    own = np.full(len(ids), np.nan)
    own[good] = grid[np.ix_(good, done)] @ q
    # 레디할 수 없는 카드는 가장 덜 쓸모 있다고 치고, 시간이 모자라 재지 못한 카드는 버릴 까닭이 없으니 가운데 값으로 둔다
    own[~good] = np.nanmean(own) if info['cut'] else np.nanmin(own) - PASS_COST
    out = np.array([guarded_value(grid[np.ix_([k for k in range(len(ids)) if good[k] and k != i], done)], q, worst) for i in range(len(ids))])
    return out - KEEP_USEFUL * own, {**info, 'hand': out, 'own': own}


def plan_values(
    plans: list[Any], role: str, value: Callable[[list[dict[str, Any]]], np.ndarray], *, weights: Any = None, seconds: float = 1.5,
) -> list[float | None]:
    """콤보·캐치 계획(``ai_combo.ComboPlan``)마다, 그 계획대로 끝내고 배틀이 끝날 때까지 둔 뒤의 승률. 재지 못한 계획은 ``None``.

    계획기의 데미지 식은 데미지 100과 남길 카드 한 장, FP 1을 늘 같은 비율로 바꾼다. 봇 대전의 콤보·캐치 361번에서, 식으로 비슷하게 좋은 끝들
    가운데 평가 신경망이 가장 좋게 본 것을 고르니 한 턴 더 둬 본 승률이 고를 때마다 0.6~0.8%p 나았다(한 판에 한쪽이 두세 번 고른다).
    """
    out: list[float | None] = [None] * len(plans)
    waiting, cells, t0 = [], [], time.monotonic()
    for i, plan in enumerate(plans):               # 식으로 좋은 것부터 온다. 시간이 모자라면 앞의 것끼리만 견준다
        if i > 1 and time.monotonic() - t0 > seconds:
            break
        try:
            sim = look_clone(plan.end)
            if plan.leave:
                sim.submit_chosen(role, next(a for a in sim.legal_actions(role) if a['type'] == plan.leave['type']), {}, 'look-leave')
            sim = play_battle(sim, role, weights)
        except Exception:
            continue
        winner = sim.engine_state.get('winner')
        if sim.engine_state.get('status') != 'running':
            out[i] = 0.5 if winner is None else float(winner == role)
        else:
            waiting.append({**sim.observe(role, include_memory=True), 'get_skipped': get_skipped(sim)})
            cells.append(i)
    if waiting:
        for i, v in zip(cells, value(waiting)):
            out[i] = float(v)
    return out


# 고르는 것이 결과를 바꾸지 않거나(같은 때 일어나는 효과의 순서) 따로 푸는(상대 패 맞히기) 결정
SETTLED_KINDS = frozenset({'effect_order', 'hand_guess_card', 'hand_guess_parity', HAND_LIMIT})


def effect_values(
    engine: Any, role: str, cands: list[Any], kind: str, value: Callable[[list[dict[str, Any]]], np.ndarray], *, weights: Any = None,
    seconds: float = 1.5, most: int = 10, score: Callable[[dict[str, Any], str, list[Any], Any], np.ndarray] | None = None, order: bool = False,
) -> tuple[np.ndarray, dict[str, Any]] | None:
    """효과 선택: 후보마다 그것을 고르고 배틀이 끝날 때까지 뒀을 때의 승률. 다 재지 못하면 ``None``.

    배틀 중에는 두 카드가 이미 공개돼 있어 끝까지 둬 보는 계산이 정확하다. 자가대국 정책의 효과 선택은 "아무거나"보다 0.25%p 나았고,
    이렇게 고르는 것보다는 결정마다 0.5%p 못했다. 한 판에 수십 번 하는 결정이다.

    배틀 밖(루멘·겟·회복 단계)의 선택은 ``score``(``next_ready``와 같은 꼴)를 줄 때만, 다음 레디 직전까지 진행한 국면으로 잰다. 봇 대전 28판의
    결정 216번에서 정책보다 0.4%p 나았다(겟 단계의 고르기는 0.9%p).

    ``order``: 효과의 순서를 묻는 선택도 잰다. 쓸지 말지인 효과가 섞이면 먼저 고르는 것이 곧 쓰는 것이라 결과가 달라진다.
    """
    battle = engine.state.get('phase') == 'battle'
    if (not battle and score is None) or kind in SETTLED_KINDS and not (order and kind == 'effect_order') or not 2 <= len(cands) <= most:
        return None
    values, waiting, cells, memo, t0 = np.full(len(cands), np.nan), [], [], {}, time.monotonic()
    for i, c in enumerate(cands):
        if time.monotonic() - t0 > seconds:
            return None
        try:
            if battle:
                sim = look_clone(engine)
                sim.submit_chosen(role, c.action, c.selections, 'look-effect')
                sim = play_battle(sim, role, weights, memo=memo)
            else:
                sim = next_ready(engine, role, c.action, c.selections, weights, score, own_get=True, ended=True)
                if sim is None:
                    return None             # 어떤 후보는 끝까지 못 가 보면 나머지와 견줄 수 없다
        except Exception:                   # 고를 수 없는 묶음 선택 등은 그 후보만 뺀다
            continue
        winner = sim.engine_state.get('winner')
        if sim.engine_state.get('status') != 'running':
            values[i] = 0.5 if winner is None else float(winner == role)
        else:
            waiting.append({**sim.observe(role, include_memory=True), 'get_skipped': get_skipped(sim)})
            cells.append(i)
    if waiting:
        values[cells] = value(waiting)
    if np.isnan(values).all():
        return None
    values[np.isnan(values)] = np.nanmin(values) - PASS_COST
    return values, {'sec': time.monotonic() - t0}
