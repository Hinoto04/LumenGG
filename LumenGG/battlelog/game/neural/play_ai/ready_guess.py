# 자동 생성 파일: LumenConAI/play_ai/ready_guess.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""레디 표를 다 채우지 못했을 때 쓰는 어림. 못 둬 본 칸을 메우고(``filled``), 무엇부터 둬 볼지 정한다(``worth_seeing``).

예전에는 시간이 모자라면 내 카드를 두세 장만 남기고 나머지를 버렸다. 2026-12-26 라이브에서 AI가 앞서던 판의 레디가, 낼 수 있는 여섯 장 가운데 끝까지 잰 두 장만
놓고 한 장에 100%를 걸었다. 버리는 대신 엔진 없이 나오는 어림으로 메우고, 결정을 바꿀 만한 칸부터 잰다. 라이브 레디 692번의 전체 표로 흉내 내면, 잴 수 있는
칸이 모두 18개일 때(둘이 나눠 맡음) 레디마다 잃는 승률이 1.48 → 0.35%p, 24개일 때 0.77 → 0.20%p, 30개일 때 0.35 → 0.09%p로 준다.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np

# 규칙 AI의 수치표가 본 배틀의 결과를 승률로 바꾸는 값: 받는 데미지 1000, 상대가 잃는 체력의 비율, 내가 잃는 체력의 비율, FP 차 1. 라이브 레디 692번의
# 표에 맞췄고, 배우지 않은 판에서 칸 값의 폭 14.7%p를 11.0%p로 줄인다(레디 안에서의 상관 0.8).
RATES = np.array([-0.125, 0.28, -0.12, 0.0094])
# 잰 칸에서 배운 줄·열의 치우침을 못 잰 칸에 얼마나 믿고 옮길지(칸 수로 센 무게).
TRUST = 4.0
BATCH = 3            # 한 번에 고르는 칸 수. 고를 때마다 국면을 신경망으로 재야 해서 하나씩은 느리다
EXPLORE = 0.35       # 지금 답이 쓰는 카드만 보지 않고, 값이 비슷한 내 카드와 예측대로 낸 상대 카드에도 이만큼 나눠 쓴다
NEAR = 0.08          # "값이 비슷하다"의 폭(승률)


def rough(
    engine: Any, observation: dict[str, Any], role: str, actions: list[dict[str, Any]], rivals: list[dict[str, Any]], *, weights: Any = None,
) -> tuple[np.ndarray, np.ndarray]:
    """내 카드 × 상대 카드의 어림 둘: 그 칸의 승률이 표의 평균보다 얼마나 나을지, 배틀 뒤에 남는 것(``ready_lookahead.LEFT``).

    규칙 AI의 수치표로 보며 카드 열 장이면 몇 ms다.
    """
    from battlelog.game.ai_outcomes import build_ready_evaluator

    look = build_ready_evaluator(engine, observation, role, mode='table', weights=weights, engine_cells=False)
    players = (observation.get('state') or {}).get('players') or {}
    sides = [players.get(s) or {} for s in (role, 'p2' if role == 'p1' else 'p1')]
    me, foe = (float(p.get('hp') or 0) for p in sides)
    hands = [float(len((p.get('zones') or {}).get('hand') or [])) - 1.0 for p in sides]
    seen, left = np.full((len(actions), len(rivals), len(RATES)), np.nan), np.zeros((len(actions), len(rivals), 6))
    left[:] = me, 0.0, foe, 0.0, *hands
    for a, action in enumerate(actions):
        for b, card in enumerate(rivals):
            found = look.outcome(action, card) if look else None
            if found:
                _value, _mine, mine, theirs = found
                seen[a, b] = theirs['damage'] / 1000.0, min(1.0, mine['damage'] / max(1.0, foe)), min(1.0, theirs['damage'] / max(1.0, me)), mine['fp'] - theirs['fp']
                left[a, b] = me - theirs['damage'], mine['fp'], foe - mine['damage'], theirs['fp'], hands[0] + mine['card'], hands[1] + theirs['card']
    known = ~np.isnan(seen[..., 0])
    if not known.any():
        return np.zeros(known.shape), left
    guess = np.where(known, np.nan_to_num(seen) @ RATES, 0.0)
    return np.where(known, guess - guess[known].mean(), 0.0), left


def filled(table: np.ndarray, guess: np.ndarray) -> np.ndarray:
    """못 잰 칸(nan)을 메운 표. 어림에, 잰 칸에서 드러난 전체·줄·열의 치우침을 더한다."""
    known = ~np.isnan(table)
    if known.all():
        return table
    gap = np.where(known, np.nan_to_num(table) - guess, 0.0)
    level = gap.sum() / known.sum() if known.any() else 0.0
    gap = np.where(known, gap - level, 0.0)
    line, column = np.zeros(len(table)), np.zeros(table.shape[1])
    for _ in range(6):
        line = (gap - column * known).sum(1) / (known.sum(1) + TRUST)
        column = (gap - line[:, None] * known).sum(0) / (known.sum(0) + TRUST)
    return np.where(known, np.nan_to_num(table), guess + level + line[:, None] + column)


def filled_wins(grid: np.ndarray, guess: np.ndarray) -> np.ndarray:
    """승률표를 메운 것. 하나도 못 쟀으면 반반을 가운데로 둔다."""
    return np.clip(filled(grid, guess), 0.0, 1.0) if (~np.isnan(grid)).any() else np.clip(0.5 + guess, 0.0, 1.0)


def worth_seeing(table: np.ndarray, q: np.ndarray, mix: Callable[[np.ndarray, np.ndarray], np.ndarray]) -> np.ndarray:
    """칸마다 재 볼 값어치(합 1). ``mix``가 지금 표에서 낼 카드와, 그에 맞춰 올 상대 카드가 만나는 칸일수록 크다."""
    y = mix(table, q)
    against = y @ table
    reply = q * np.exp(3.0 * (against.min() - against))
    reply = reply / reply.sum()
    worth = table @ reply
    near = np.exp((worth - worth.max()) / NEAR)
    return np.outer((1.0 - EXPLORE) * y + EXPLORE * near / near.sum(), (1.0 - EXPLORE) * reply + EXPLORE * q)
