"""AI 난이도의 세기를 라이브 전적으로 추정한다. 운영 DB는 읽기만 하고, 사람마다의 값은 찍지 않는다.

    .venv\\Scripts\\python.exe scripts\\fit_ai_levels.py                 # 모든 판
    .venv\\Scripts\\python.exe scripts\\fit_ai_levels.py --width 0.7     # 사람 실력의 폭을 달리해 본다

- 센 사람일수록 AI와 많이 두므로 승률만으로는 AI의 세기를 알 수 없다. 사람마다의 실력과 AI마다의 세기를 함께 추정한다
  (P(사람이 이김) = σ(실력 - 세기), 실력은 평균 0·폭 ``--width``의 종 모양).
- 0이 평균적인 사람이다. "평균적인 사람 상대"가 난이도의 목표(``ai_difficulty.TARGET_RATES``)와 견줄 승률이다.
- 결과를 보고 ``battlelog/game/ai_difficulty.py``의 ``NORMAL_RATING``·``HARD_RATING``(적어 둔 세기)과 ``NORMAL_SPREAD``(보통의 실제 세기)를
  고친다. 세기를 고치기 전의 판은 그때 적은 값(``ai_rating``)으로 남아 있어 따로 묶인다.
"""
import argparse
import sys
from datetime import datetime, timezone
from math import exp, sqrt

import replay_archive


def group(level, rating, started_at, versions):
    if rating is None:
        since = max((at for at in versions if started_at >= at), default=None)
        return (level or 'rules', '세기를 남기기 전' + (f', {versions[since]}' if since and level == 'hard' else ''))
    if level == 'fit':
        return level, f'세기 {round(rating * 2) / 2:+.1f} 근처'
    return level, f'적어 둔 세기 {rating:+.2f}'


def estimate(rows, width, prior=2.0, rounds=300):
    """rows: (사람, 묶음, 이겼는지). 사람의 실력과 묶음의 세기, 세기의 표준 오차."""
    skill, power = {who: 0.0 for who, _group, _won in rows}, {key: 0.0 for _who, key, _won in rows}
    error = {}
    for _ in range(rounds):
        for own, side, sign, spread in ((skill, 0, 1, width), (power, 1, -1, prior)):
            slope = {key: -value / spread ** 2 for key, value in own.items()}
            curve = {key: 1 / spread ** 2 for key in own}
            for row in rows:
                odds = 1 / (1 + exp(power[row[1]] - skill[row[0]]))
                slope[row[side]] += sign * (row[2] - odds)
                curve[row[side]] += odds * (1 - odds)
            for key in own:
                own[key] += slope[key] / curve[key]
            error = curve
        middle = sum(skill.values()) / len(skill)
        for own in (skill, power):
            for key in own:
                own[key] -= middle
    return skill, power, {key: 1 / sqrt(curve) for key, curve in error.items()}


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--width', type=float, default=0.7, help='사람 실력의 폭(로짓)')
    width = parser.parse_args().width
    replay_archive.connect()
    from battlelog.game.ai_difficulty import LABELS, MIND_SINCE
    from battlelog.models import SimulatorGameRecord

    versions = {datetime(2026, 12, 24, 0, 54, tzinfo=timezone.utc): '수읽기', MIND_SINCE: '심리 읽기'}
    rows = [
        (user, group(level, rating, started_at, versions), int(winner == 'p1'))
        for user, level, rating, started_at, winner in SimulatorGameRecord.objects.filter(
            status='finished', player1_controller='human', player2_controller='ai', winner__in=('p1', 'p2'), player1_user__isnull=False,
        ).values_list('player1_user_id', 'ai_level', 'ai_rating', 'started_at', 'winner')
    ]
    skill, power, error = estimate(rows, width)
    print(f'{len(rows)}판, {len(skill)}명, 실력의 폭 {width}')
    print('AI | 판 | AI 승률 | 세기(95%) | 평균적인 사람 상대 승률(95%)')
    for key in sorted(power, key=power.get):
        won = [1 - row[2] for row in rows if row[1] == key]
        low, middle, high = (1 / (1 + exp(-(power[key] + sign * 1.96 * error[key]))) for sign in (-1, 0, 1))
        name = '규칙 AI' if key[0] == 'rules' else LABELS.get(key[0], key[0])
        print(f'{name} ({key[1]}) | {len(won)} | {sum(won) / len(won):.0%} | {power[key]:+.2f} ±{1.96 * error[key]:.2f} | {middle:.0%} ({low:.0%}~{high:.0%})')


if __name__ == '__main__':
    main()
