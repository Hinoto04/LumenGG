"""AI 플레이 방식 보고서: decision_log.py 기록(JSONL)에서 한 덱의 플레이 습관을 텍스트로 뽑는다.

    python scripts/ai_research/play_report.py .temp/ai-research/log/39_wolf_39_g0-8.jsonl
    python scripts/ai_research/play_report.py LOG.jsonl --bundle BUNDLE.json --out report.md

- 승률(전체·상대 캐릭터별), 판 길이, 끝난 이유
- 레디: 실효 프레임(인쇄 속도 − 내 FP, 최소 1) 구간별 자주 레디한 카드와 그 판 승률, 턴 구간별 레디
- 게임 플랜: 특성 상태(은연·오버 리밋·디제스터 원·차지 등 passive_state)를 켠 판 비율, 처음 켠 턴, 켠 판/안 켠 판 승률
- 콤보: 시작 카드 → 이은 카드 루트별 횟수, 판당 콤보 수
- 캐치: 캐치 프레임(그 캐치에서 낼 수 있는 최대 속도)별 캐치한 카드, 캐치 출처(FP 차이·효과)
- 겟: 자주 가져온 카드

주의: 특성 상태 표는 내 passive_state 전부다. ``frost``(서리)처럼 상대가 건 상태도 섞이고(표에 표시),
제로 슈트처럼 게임 시작 직후(파츠 배치 전) 값이 찍히는 상태는 「처음 켠 턴」이 실제와 다를 수 있다.

기록에 frame·catch·combo가 없으면(2026-12-10 이전 기록) 그 절은 비어 있다. 새로 기록한다.
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUNDLE = os.environ.get('AI_RESEARCH_BUNDLE') or str(ROOT / '.temp' / 'value-net' / 'bundle_v3.json')
RIVAL_APPLIED = {'frost': '서리, 상대가 건 상태'}
FRAME_BUCKETS = ((1, 3), (4, 5), (6, 7), (8, 9), (10, 12), (13, 99))
TURN_BUCKETS = ((1, 2), (3, 4), (5, 6), (7, 9), (10, 99))


def card_names(bundle_path, extra=()):
    names = {}
    for path in [bundle_path, *extra]:
        if not path or not Path(path).exists():
            continue
        bundle = json.loads(Path(path).read_text(encoding='utf-8'))

        def walk(node):
            if isinstance(node, dict):
                if node.get('code') and node.get('name'):
                    names.setdefault(node['code'], node['name'])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        for pair in bundle.get('pairs', {}).values():
            walk(pair.get('state'))
    return names


def bucket(value, buckets):
    for low, high in buckets:
        if low <= value <= high:
            return f'{low}' if low == high else (f'{low}+' if high >= 99 else f'{low}~{high}')
    return '?'


def active(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    return bool(value)


def report(paths, names):
    games = []
    for path in paths:
        games += [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]
    if not games:
        return '기록이 없습니다.'
    name = lambda code: names.get(code, code or '?')  # noqa: E731
    out = []
    say = out.append
    wins = sum(game['winner'] == 'p1' for game in games)
    me = Counter(game['names'][0] for game in games).most_common(1)[0][0]
    turns = [max([entry['turn'] or 0 for entry in game['log']] or [0]) for game in games]
    say(f'# {me} AI 플레이 방식\n')
    say(f'- 기록: {", ".join(Path(p).name for p in paths)}')
    say(f'- 판 {len(games)}, 승 {wins}, **승률 {wins / len(games):.3f}**, 평균 {sum(turns) / len(turns):.1f}턴')
    say(f'- 끝난 이유: {", ".join(f"{k} {v}" for k, v in Counter(g["reason"] for g in games).most_common())}')

    by_rival = defaultdict(lambda: [0, 0])
    for game in games:
        rival = f"{game['names'][1]}({game['pair'].split(':')[1]})"
        by_rival[rival][0] += 1
        by_rival[rival][1] += game['winner'] == 'p1'
    say('\n## 상대별 승률\n')
    say('| 상대(덱) | 판 | 승률 |\n|---|---|---|')
    for rival, (n, w) in sorted(by_rival.items(), key=lambda item: -item[1][1] / item[1][0]):
        say(f'| {rival} | {n} | {w / n:.2f} |')

    # 레디
    by_frame, by_turn = defaultdict(Counter), defaultdict(Counter)
    ready_total, ready_wins = Counter(), Counter()
    frames_seen = 0
    for game in games:
        won = game['winner'] == 'p1'
        for entry in game['log']:
            if entry['type'] != 'ready_card':
                continue
            code = entry['code']
            ready_total[code] += 1
            ready_wins[code] += won
            by_turn[bucket(entry['turn'] or 1, TURN_BUCKETS)][code] += 1
            if entry.get('frame') is not None:
                frames_seen += 1
                by_frame[bucket(int(entry['frame']), FRAME_BUCKETS)][code] += 1
    say('\n## 레디\n')
    say(f'판당 레디 {sum(ready_total.values()) / len(games):.1f}장. 전체 자주 레디한 카드(횟수, 그 카드를 레디한 판의 승률):')
    say(', '.join(f'{name(c)} {n} ({ready_wins[c] / n:.2f})' for c, n in ready_total.most_common(12)))
    if frames_seen:
        say('\n실효 프레임(인쇄 속도 − 내 FP) 구간별:\n')
        say('| 프레임 | 레디 수 | 자주 레디한 카드 |\n|---|---|---|')
        for low, high in FRAME_BUCKETS:
            key = bucket(low, FRAME_BUCKETS)
            counter = by_frame.get(key)
            if counter:
                total = sum(counter.values())
                say(f'| {key} | {total} | ' + ', '.join(f'{name(c)} {n / total:.0%}' for c, n in counter.most_common(5)) + ' |')
    say('\n턴 구간별:\n')
    say('| 턴 | 레디 수 | 자주 레디한 카드 |\n|---|---|---|')
    for low, high in TURN_BUCKETS:
        key = bucket(low, TURN_BUCKETS)
        counter = by_turn.get(key)
        if counter:
            total = sum(counter.values())
            say(f'| {key} | {total} | ' + ', '.join(f'{name(c)} {n / total:.0%}' for c, n in counter.most_common(5)) + ' |')

    # 게임 플랜(특성 상태)
    plan = defaultdict(lambda: {'games': 0, 'wins': 0, 'first': [], 'peak': []})
    keys = set()
    for game in games:
        for entry in game['log']:
            keys.update((entry.get('state') or {}).keys())
    say('\n## 게임 플랜(특성 상태)\n')
    if keys:
        say('| 상태 | 켠 판 | 켠 판 승률 | 안 켠 판 승률 | 처음 켠 턴(평균) | 최대값(평균) |\n|---|---|---|---|---|---|')
        for key in sorted(keys):
            on_games = on_wins = off_games = off_wins = 0
            firsts, peaks = [], []
            for game in games:
                won = game['winner'] == 'p1'
                first, peak = None, 0
                for entry in game['log']:
                    value = (entry.get('state') or {}).get(key)
                    if active(value):
                        if first is None:
                            first = entry['turn'] or 0
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            peak = max(peak, value)
                        else:
                            peak = max(peak, 1)
                if first is None:
                    off_games += 1
                    off_wins += won
                else:
                    on_games += 1
                    on_wins += won
                    firsts.append(first)
                    peaks.append(peak)
            rate = lambda w, n: f'{w / n:.2f}' if n else '-'  # noqa: E731
            label = f'{key}({RIVAL_APPLIED[key]})' if key in RIVAL_APPLIED else key
            say(f'| {label} | {on_games}/{len(games)} | {rate(on_wins, on_games)} | {rate(off_wins, off_games)} | '
                f'{sum(firsts) / len(firsts):.1f} | {sum(peaks) / len(peaks):.1f} |' if firsts else
                f'| {label} | 0/{len(games)} | - | {rate(off_wins, off_games)} | - | - |')
    else:
        say('특성 상태 기록 없음.')

    # 콤보 루트
    routes, route_wins = Counter(), Counter()
    combo_games = 0
    for game in games:
        won = game['winner'] == 'p1'
        current, any_combo, staged_first = None, False, False
        for entry in game['log'] + [{'type': 'end'}]:
            combo = entry.get('combo')
            if combo:
                key = (entry['turn'], combo.get('source'))
                if current is None or current[0] != key:
                    if current:
                        routes[tuple(current[1])] += 1
                        route_wins[tuple(current[1])] += won
                    current = [key, [combo.get('source') or '?']]
                    staged_first = False
                if staged_first and entry['type'] == 'select_combo_first':
                    # 첫 카드를 다시 골랐다(이을 카드가 없어 되돌림): 앞의 첫 카드를 지운다.
                    current[1].pop()
                staged_first = entry['type'] == 'select_combo_first'
                for code in combo.get('cards') or []:
                    if code not in current[1][1:] or entry['type'] == 'play_combo_card':
                        current[1].append(code)
                any_combo = True
            elif entry['type'] != 'submit_decision' and current:
                routes[tuple(current[1])] += 1
                route_wins[tuple(current[1])] += won
                current = None
        combo_games += any_combo
    say('\n## 콤보 루트\n')
    if routes:
        say(f'콤보 {sum(routes.values())}회(판당 {sum(routes.values()) / len(games):.2f}), 콤보를 한 번 이상 한 판 {combo_games}/{len(games)}.\n')
        say('| 루트(시작 → 이은 카드) | 횟수 | 그 판 승률 |\n|---|---|---|')
        for route, n in routes.most_common(12):
            say(f'| {" → ".join(name(c) for c in route)} | {n} | {route_wins[route] / n:.2f} |')
    else:
        say('콤보 기록 없음.')

    # 캐치
    by_catch, sources = defaultdict(Counter), Counter()
    catch_total = 0
    for game in games:
        for entry in game['log']:
            if entry['type'] != 'play_catch_card':
                continue
            catch_total += 1
            info = entry.get('catch') or {}
            sources['fp' if info.get('source') == 'fp' else '카드 효과'] += 1
            label = '무작위 뒷면' if info.get('random') else name(entry['code'])
            by_catch[info.get('max_speed')][label] += 1
    say('\n## 캐치\n')
    say(f'캐치 {catch_total}회(판당 {catch_total / len(games):.2f}). 출처: '
        + ', '.join(f'{"FP 차이" if k == "fp" else k} {v}' for k, v in sources.most_common()))
    if by_catch:
        say('\n| 캐치 프레임(최대 속도) | 횟수 | 캐치한 카드 |\n|---|---|---|')
        for speed in sorted(by_catch, key=lambda value: (value is None, value or 0)):
            counter = by_catch[speed]
            total = sum(counter.values())
            say(f'| {speed if speed is not None else "?"} | {total} | '
                + ', '.join(f'{c} {n}' for c, n in counter.most_common(5)) + ' |')

    get = Counter(entry['code'] for game in games for entry in game['log'] if entry['type'] == 'select_get_card')
    say('\n## 겟\n')
    say(', '.join(f'{name(c)} {n}' for c, n in get.most_common(12)) or '없음')
    return '\n'.join(out) + '\n'


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('logs', nargs='+')
    parser.add_argument('--bundle', action='append', help='카드 이름을 찾을 묶음(여러 번 가능). 기본 묶음은 늘 본다')
    parser.add_argument('--out', help='마크다운으로 저장할 경로')
    args = parser.parse_args()
    text = report(args.logs, card_names(DEFAULT_BUNDLE, args.bundle or ()))
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
