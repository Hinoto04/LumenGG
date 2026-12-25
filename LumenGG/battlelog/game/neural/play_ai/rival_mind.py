# 자동 생성 파일: LumenConAI/play_ai/rival_mind.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""상대(사람)의 심리: 내가 낼 법한 카드를 떠올리고 받아치는 정도를 상대 카드 예측에 넣는다.

사람 모방 정책은 "이 국면에서 사람들이 흔히 내는 카드"를 안다. 하지만 사람은 그 위에, 상대가 자주 냈거나 흔히들 낼 카드를 떠올리고 그 카드에 덜 맞고
FP를 챙기는 카드를 더 낸다. 수읽기가 이미 만든 표(내 카드 × 상대 카드)를 상대의 눈으로 뒤집어 보면 카드마다 그 정도를 셈할 수 있다.

얼마나 그렇게 하는지(``WEIGHTS``)는 사람 대전 기록에서 배웠다(training/mind_lab.py). 같은 항을 배울 때와 둘 때 함께 쓰려고 여기에 둔다.
이 파일에서 "사람"은 카드를 예측할 자리, "상대"는 그 맞은편(AI)이다.
"""

from __future__ import annotations

from typing import Any

import numpy as np

KINDS = ('수비', '빠른 공격', '중간 공격', '느린 공격', '얼티밋')
BELIEFS = ('정책', '흔한 사람', '버릇')          # 상대가 낼 카드를 떠올리는 방법: AI 정책의 확률, 사람들이 흔히 낼 확률, 최근·비슷한 상황에서 냈던 카드
TERMS = (
    *(f'{kind}:{belief}' for belief in BELIEFS for kind in ('믿음', '체력', 'FP')),
    *(f'{kind}:{belief}' for belief in BELIEFS[1:] for kind in ('맞음', '패 차이', '짐', '이김')),
    '가장 크게 맞음', '최악', '최고', '직전에 낸 카드(통함)', '직전에 낸 카드(막힘)', '판에서 낸 횟수', *(f'종류:{kind}' for kind in KINDS[:-1]),
    '기억:카드', '기억:종류',          # 그 사람의 버릇(``remember``)을 알 때만. 모르면 0이다
)
GOOD = frozenset({'hit', 'counter', 'guard', 'dodge'})


def kind_of(card: dict[str, Any]) -> int:
    """카드의 종류(``KINDS``의 번호)."""
    if card.get('ultimate'):
        return 4
    if '수비' in str(card.get('type') or ''):
        return 0
    speed = str(card.get('frame') or '')
    fast = int(speed) if speed.lstrip('-').isdigit() else 9
    return 1 if fast <= 7 else 2 if fast <= 10 else 3


# ---- 사람마다의 버릇 ----
# 카드와 종류마다 (낸 횟수, 모방 정책의 예상 횟수)를 FP 차이의 구간별로 쌓아 두면, 그 사람이 남들보다 자주 내는 카드를 안다. 이번 판과 지난 판들을 함께 센다.
LEADS, CUTS = (-6.0, -2.0, 0.0, 2.0, 6.0), (-3.5, -0.5, 0.5, 3.5)
NEAR, PRIOR = 3.0, 2.0          # FP 차이가 이만큼 다르면 1/e만 센다. 몇 번 보지 않은 버릇은 이만큼 약하게 믿는다


# 같은 사람은 지난 판들에서 본 상대(AI)의 첫 카드를 기억하고 첫 턴에 받아친다. 버릇과 함께 기억하고(이 열쇠의 값은 카드 코드의 목록, 오래된 것부터),
# 한 판 전으로 갈 때마다 이만큼만 남긴다.
OPENINGS, OPENING_FADE = '@openings', 0.6


def kind_key(kind: int) -> str:
    return f'#{kind}'


def opened_before(codes: list[str], habits: dict[str, Any] | None) -> np.ndarray:
    """첫 턴에, 지난 판들에서 첫 카드로 냈던 만큼 커지는 무게(``own_habit``과 같은 쓰임)."""
    out, names = np.zeros(len(codes)), np.array(codes)
    for age, code in enumerate(reversed((habits or {}).get(OPENINGS) or [])):
        out[names == str(code)] += OPENING_FADE ** age
    return out


def remember(habits: dict[str, Any], usual: dict[str, float], played: str, lead: float, kinds: dict[str, int]) -> dict[str, Any]:
    """레디 한 번을 더한 새 기억 ``{열쇠: [[구간마다 낸 횟수], [구간마다 예상 횟수]]}``(JSON으로 저장할 수 있다). 열쇠는 카드 코드와 종류(``#번호``)다.

    ``usual``은 그때 손에 있던 카드마다의 예상 확률(심리와 버릇을 넣기 전의 모방 정책), ``lead``는 그 사람의 FP 우위. ``usual``에 없는 카드를 냈으면 그대로 둔다.
    """
    total = sum(usual.values())
    if played not in usual or total <= 0:
        return habits
    out, b = {k: list(v) if k.startswith('@') else [list(v[0]), list(v[1])] for k, v in habits.items()}, int(np.searchsorted(CUTS, lead))
    for code, odds in usual.items():
        for key in (code, kind_key(kinds.get(code, 2))):
            line = out.setdefault(key, [[0.0] * len(LEADS), [0.0] * len(LEADS)])
            line[1][b] = round(line[1][b] + odds / total, 4)
            line[0][b] = round(line[0][b] + float(code == played), 4)
    return out


def leaning(habits: dict[str, Any], keys: list[str], lead: float) -> np.ndarray:
    """열쇠마다 로그((낸 횟수 + PRIOR) ÷ (예상 횟수 + PRIOR)). FP 차이가 지금과 비슷했던 때를 더 센다."""
    near = np.exp(-np.abs(np.array(LEADS) - lead) / NEAR)
    lines = np.array([habits.get(k) or np.zeros((2, len(LEADS))) for k in keys], float) @ near
    return np.log((lines[:, 0] + PRIOR) / (lines[:, 1] + PRIOR))


def patched(table: np.ndarray) -> np.ndarray:
    """못 잰 칸(nan)을 메운 표. 줄은 모두 잰 줄과 일부만 잰 줄이 있다: 일부만 잰 줄은 모두 잰 줄들의 그 열 평균에, 그 줄이 잰 열에서 평균보다 나았던 만큼을 더한다."""
    out = np.array(table, float)
    gap = np.isnan(out)
    whole = ~gap.any(axis=1)
    if whole.all():
        return out
    if not whole.any():
        return np.where(gap, np.nanmean(out) if (~gap).any() else 0.0, out)
    usual = out[whole].mean(0)
    for a in np.flatnonzero(~whole):
        seen = ~gap[a]
        out[a, ~seen] = usual[~seen] + (np.mean(out[a, seen] - usual[seen]) if seen.any() else 0.0)
    return out


def clues(
    win: np.ndarray, after: np.ndarray, hp: tuple[float, float], fp: tuple[float, float], kinds: list[int], codes: list[str],
    beliefs: dict[str, np.ndarray | None], history: list[dict[str, Any]], habits: dict[str, Any] | None = None,
) -> np.ndarray:
    """사람의 카드 × ``TERMS``.

    - ``win``: 상대 카드 × 사람 카드의 사람 승률(못 잰 칸은 nan). ``after``: 같은 칸의 배틀 뒤 (사람 체력, 사람 FP, 상대 체력, 상대 FP, 사람 패, 상대 패).
      그 배틀에서 게임이 끝난 칸은 ``win``(0·0.5·1)만 있고 ``after``가 nan이다.
    - ``hp``·``fp``: 지금 (사람, 상대). ``beliefs``: ``BELIEFS``마다 상대 카드의 확률(근거가 없으면 ``None``).
    - ``history``: 사람의 눈으로 본 공개된 배틀 기록(``me``가 사람).
    - ``habits``: 그 사람의 버릇(``remember``). 모르면 ``None``.
    """
    win = np.asarray(win, float)
    after = np.asarray(after, float)
    seen, over = ~np.isnan(win), np.isnan(after[..., 0]) & np.isin(win, (0.0, 0.5, 1.0))
    table = lambda ended, going: patched(np.where(seen, np.where(over, ended, going), np.nan))
    chance = np.clip(patched(win), 0.0, 1.0)
    with np.errstate(invalid='ignore'):
        lost, won = win < 0.5, win > 0.5
        views = {
            '믿음': chance,
            '체력': table((win - 0.5) * 4.0, ((after[..., 0] - hp[0]) - (after[..., 2] - hp[1])) / 1000.0),
            'FP': table(0.0, (after[..., 1] - after[..., 3]) / 5.0),
            '맞음': table(lost * 3.0, (hp[0] - after[..., 0]) / 1000.0),
            '패 차이': table(0.0, (after[..., 4] - after[..., 5]) / 5.0),
            '짐': table(lost * 1.0, 0.0), '이김': table(won * 1.0, 0.0),          # 이 배틀로 게임이 끝나는 칸
        }
    count = win.shape[1]
    out: dict[str, np.ndarray] = {}
    for name in BELIEFS:
        belief = beliefs.get(name)
        total = 0.0 if belief is None else float(np.sum(belief))
        for kind, view in views.items():
            out[f'{kind}:{name}'] = (np.asarray(belief, float) / total) @ view if total > 0 else np.zeros(count)
    out['가장 크게 맞음'], out['최악'], out['최고'] = views['맞음'].max(0), chance.min(0), chance.max(0)
    out = {k: v - v.mean() for k, v in out.items()}
    names, past = np.array(codes), [e for e in history if e.get('me')]
    same = (names == str(past[-1]['me'])).astype(float) if past else np.zeros(count)
    good = bool(past) and str(past[-1].get('me_result') or '') in GOOD
    out['직전에 낸 카드(통함)'], out['직전에 낸 카드(막힘)'] = same * good, same * (not good)
    out['판에서 낸 횟수'] = np.log1p(np.array([sum(str(e['me']) == c for e in past) for c in codes], float))
    for i, kind in enumerate(KINDS[:-1]):
        out[f'종류:{kind}'] = np.array([float(k == i) for k in kinds])
    out['기억:카드'], out['기억:종류'] = (leaning(habits or {}, keys, fp[0] - fp[1]) for keys in (list(codes), [kind_key(k) for k in kinds]))
    return np.stack([out[t] for t in TERMS], 1)


def forecast(q: np.ndarray, found: np.ndarray, trust: float, weights: np.ndarray) -> np.ndarray:
    """심리를 넣기 전의 예측 ``q``(믿는 정도 ``trust``)에 ``clues``를 더한 확률."""
    score = trust * np.log(np.asarray(q, float) + 1e-6) + found @ weights
    p = np.exp(score - score.max())
    return p / p.sum()


def seen_from(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """공개된 배틀 기록(``memory.battle_history``)을 맞은편 자리의 눈으로."""
    swap = {'me': 'rival', 'rival': 'me'}
    return [{next((f'{b}{k[len(a):]}' for a, b in swap.items() if k == a or k.startswith(a + '_')), k): v for k, v in e.items()} for e in history]


def reread(
    values: np.ndarray, info: dict[str, Any], *, hp: tuple[float, float], fp: tuple[float, float], cards: dict[str, dict[str, Any]],
    beliefs: dict[str, np.ndarray | None], history: list[dict[str, Any]], habits: dict[str, Any] | None = None,
    trust: float | None = None, weights: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """``ready_values``의 결과를, 상대가 내 카드를 예상하고 받아친다고 보고 다시 셈한 것. 표는 그대로고 상대 카드의 확률과 기대 승률만 바뀐다.

    ``hp``·``fp``는 (상대, 나), ``cards``는 카드 코드 → 카드 정보, ``beliefs``는 표의 줄마다 내가 그 카드를 낼 것이라 볼 확률, ``history``는 내가 본 기록,
    ``habits``는 상대의 버릇(모르면 ``None``)이다. 세기를 주지 않으면 버릇을 아는지에 따라 배운 값을 쓴다.
    """
    done = np.flatnonzero(info['done'])
    if len(done) < 2:
        return values, info
    codes = [str(info['rivals'][j]) for j in done]
    found = clues(1.0 - info['grid'][:, done], info['after'][:, done][..., [2, 3, 0, 1, 5, 4]], hp, fp, [kind_of(cards.get(c) or {}) for c in codes], codes, beliefs, seen_from(history), habits)
    q = np.zeros(len(info['q']))
    know = KNOWN if habits else LEARNED
    q[done] = forecast(info['q'][done], found, know[0] if trust is None else trust, know[1] if weights is None else weights)
    out, good = np.full(len(values), np.nan), ~np.isnan(values)
    out[good] = info['grid'][good][:, done] @ q[done]
    return out, {**info, 'q': q}


# 사람 대전 기록에서 배운 세기(2026-12-25, 69명이 AI나 사람을 상대로 낸 레디 9,987번. python -m training.mind_lab fit). 첫 값은 심리를 넣기 전의 예측을
# 믿는 정도다. 처음 보는 사람들의 예측 손실이 1.627 → 1.582로 줄었고, 그 사람들이 실제로 낸 카드로 채점하면 섞는 방법(``foreseen_mix``)까지 바꿔 레디마다
# 승률이 0.6%p 올랐다. 버릇을 기억하면 손실 1.557, 레디마다 0.7%p다.
def _learned(trust: float, values: dict[str, float]) -> tuple[float, np.ndarray]:
    return trust, np.array([values.get(t, 0.0) for t in TERMS])


LEARNED = _learned(0.840, {          # 그 사람의 버릇을 모를 때
    '믿음:정책': -0.074, '체력:정책': +0.135, 'FP:정책': +0.177, '믿음:흔한 사람': -0.067, '체력:흔한 사람': +0.513, 'FP:흔한 사람': -0.006, '믿음:버릇': +0.466,
    '체력:버릇': +0.205, 'FP:버릇': +0.310, '맞음:흔한 사람': +0.161, '패 차이:흔한 사람': +0.046, '짐:흔한 사람': +0.255, '이김:흔한 사람': -0.474, '맞음:버릇': +0.261,
    '패 차이:버릇': +0.086, '짐:버릇': -0.782, '이김:버릇': +0.001, '가장 크게 맞음': +0.008, '최악': -0.244, '최고': +0.460, '직전에 낸 카드(통함)': -0.181,
    '직전에 낸 카드(막힘)': -0.085, '판에서 낸 횟수': -0.198, '종류:수비': -0.374, '종류:빠른 공격': -0.653, '종류:중간 공격': -0.507, '종류:느린 공격': -0.454,
})
KNOWN = _learned(0.841, {          # 버릇을 알 때
    '믿음:정책': -0.051, '체력:정책': +0.125, 'FP:정책': +0.178, '믿음:흔한 사람': -0.099, '체력:흔한 사람': +0.473, 'FP:흔한 사람': +0.011, '믿음:버릇': +0.495,
    '체력:버릇': +0.190, 'FP:버릇': +0.306, '맞음:흔한 사람': +0.134, '패 차이:흔한 사람': +0.023, '짐:흔한 사람': +0.299, '이김:흔한 사람': -0.385, '맞음:버릇': +0.279,
    '패 차이:버릇': +0.115, '짐:버릇': -0.829, '이김:버릇': -0.002, '가장 크게 맞음': -0.010, '최악': -0.257, '최고': +0.430, '직전에 낸 카드(통함)': -0.200,
    '직전에 낸 카드(막힘)': -0.104, '판에서 낸 횟수': -0.354, '종류:수비': -0.051, '종류:빠른 공격': -0.226, '종류:중간 공격': -0.217, '종류:느린 공격': -0.154,
    '기억:카드': +0.747, '기억:종류': +0.265,
})
