"""플레이어가 실제 대전에서 쓴 콤보를 모아 검토용 파일로 만든다. DB에 붙지 않고 리플레이 보관 사본만 읽는다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\player_combos.py

- 입력: ``.data/replays`` (``scripts/replay_archive.py``가 받아 온 익명 사본). AI가 쓴 콤보는 넣지 않는다.
- 출력: ``docs/characters/player_combos.md`` 캐릭터별 자주 쓰거나 강한 콤보. 콤보마다 ``docs/characters/combos/*.toml``에
  그대로 옮길 수 있는 ``[[combo]]`` 블록이 있다.
- 출력: ``.temp/ai-research/human/combos.jsonl`` 콤보 하나에 한 줄(거르지 않은 전체, 리플레이 번호 포함).

같은 콤보 = 콤보를 연 카드와 이어 쓴 카드의 순서·속도가 모두 같은 것. 판정·캐치 과정과 FP는 달라도 묶는다.
"""

import argparse
import json
import lzma
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'LumenGG'))
ARCHIVE = ROOT / '.data' / 'replays'
OUT = ROOT / 'docs' / 'characters' / 'player_combos.md'
RAW = ROOT / '.temp' / 'ai-research' / 'human' / 'combos.jsonl'
SIDES = ('p1', 'p2')
DEFAULT_BUNDLE = ROOT / '.temp' / 'value-net' / 'bundle_v3.json'
RESULTS = {'hit': '히트', 'counter': '카운터', 'clash': '상쇄', 'guard': '방어', 'dodge': '회피'}
SINGLE_LIMIT = 5  # 한 번만 나온 콤보 중 캐릭터마다 자세히 싣는 수(데미지 순)


def merged_events(frames):
    """두 자리 장면의 이벤트를 합친다. 한쪽에 가려진(private) 이벤트는 볼 수 있는 자리의 것을 쓴다.
    이벤트마다 그 이벤트가 나오기 직전 장면 번호를 함께 준다."""
    events, before = {}, {}
    for number, frame in enumerate(frames):
        for envelope in frame.values():
            for event in (envelope or {}).get('events') or []:
                known = events.get(event['id'])
                if known is None or (known['type'] == 'private_event' and event['type'] != 'private_event'):
                    events[event['id']] = event
                before.setdefault(event['id'], number - 1)
    ordered = sorted(events.values(), key=lambda item: item['seq'])
    return ordered, before


def counters(player):
    """0이 아닌 카운터와 켜진 상태. 한국어 이름이 있는 것만."""
    result = {}
    for key, entry in ((player or {}).get('passive_state') or {}).items():
        if not isinstance(entry, dict):
            continue
        label = str(entry.get('display_label') or entry.get('label') or key)
        # 「재축복 제한」 같은 사용 횟수 표시는 콤보 상황이 아니다.
        if not re.search('[가-힣]', label) or label.endswith('제한'):
            continue
        amount = entry.get('count')
        if isinstance(amount, int) and amount:
            result[label] = amount
        elif amount is None and entry.get('value') is True:
            result[label] = True
    return result


def extract(meta):
    frames = json.loads(lzma.decompress((ARCHIVE / meta['file']).read_bytes()))['frames']
    events, before = merged_events(frames)
    cards, rows = {}, []
    for frame in frames:
        for envelope in frame.values():
            for player in (((envelope or {}).get('state') or {}).get('players') or {}).values():
                for zone in (player.get('zones') or {}).values():
                    for card in zone or []:
                        if isinstance(card, dict) and card.get('instance_id') and card.get('code'):
                            cards[card['instance_id']] = {'code': card['code'], 'name': card.get('name'), 'frame': card.get('frame')}
    for event in events:
        payload = event.get('payload') or {}
        if payload.get('card_instance_id') and payload.get('card_code'):
            cards.setdefault(payload['card_instance_id'], {
                'code': payload['card_code'], 'name': payload.get('card_label'), 'frame': None})

    fp, battle, combo = {'p1': 0, 'p2': 0}, None, None

    def close(finished):
        nonlocal combo
        if combo and combo['route'] and meta['controllers'][combo['side']] == 'human':
            combo['finished'] = finished
            rows.append(combo)
        combo = None

    for event in events:
        kind, actor, payload = event['type'], event.get('actor'), event.get('payload') or {}
        instance = payload.get('card_instance_id')
        if kind == 'fp_changed' and actor in SIDES:
            fp[actor] = payload.get('after')
        elif kind in ('battle_revealed', 'phase_started'):
            close(False)
            if kind == 'battle_revealed':
                battle = {'speed': {}, 'result': {}, 'cards': payload, 'catch': {'p1': [], 'p2': []},
                          'damage': Counter(), 'fixed': {}, 'counters': {}, 'timed_out': set(), 'fp': dict(fp)}
                frame = frames[before[event['id']]] if before[event['id']] >= 0 else {}
                for side in SIDES:
                    envelope = frame.get(side) or next(iter(frame.values()), None) or {}
                    battle['counters'][side] = counters(((envelope.get('state') or {}).get('players') or {}).get(side))
        if battle is None:
            continue
        if kind == 'battle_judged':
            battle['speed'], battle['result'] = payload.get('speed') or {}, payload.get('result') or {}
        elif kind == 'card_moved' and payload.get('reason') == 'catch' and payload.get('to_zone') == 'battle':
            battle['catch'][actor].append(instance)
        elif kind == 'speed_fixed':
            battle['fixed'][instance] = payload.get('speed')
        elif kind == 'decision_resolved' and payload.get('timed_out'):
            battle['timed_out'].add(actor)
        elif kind == 'damage_dealt' and actor in SIDES and payload.get('target') != actor:
            battle['damage'][actor] += int(payload.get('amount') or 0)
        elif kind == 'combo_started' and actor in SIDES:
            close(False)
            readied = (battle['cards'].get(actor) or {}).get('card_instance_id')
            source = payload.get('source_card_instance_id')
            other = 'p2' if actor == 'p1' else 'p1'

            def info(card_id):
                return cards.get(card_id) or {'code': '?', 'name': '?', 'frame': None}

            combo = {
                'record': meta['id'], 'date': (meta.get('finished_at') or '')[:10], 'side': actor,
                'player': meta['players'][actor], 'character': (meta['characters'][actor] or {}).get('name'),
                'rival': (meta['characters'][other] or {}).get('name'),
                'vs_ai': meta['controllers'][other] != 'human', 'won': meta['winner'] == actor,
                'release': meta['ruleset_version'],
                'judged': {**info(readied), 'speed': battle['speed'].get(actor)},
                'result': battle['result'].get(actor),
                'catch': [{**info(card), 'speed': battle['fixed'].get(card, info(card)['frame'])} for card in battle['catch'][actor]],
                'source': {**info(source), 'speed': battle['fixed'].get(source, info(source)['frame'])},
                'special': bool(payload.get('special')),
                'fp_before': battle['fp'][actor],  # 배틀 공개 직전(속도에 쓰기 전)
                'counters': battle['counters'].get(actor) or {}, 'route': [], 'combo_damage': 0,
                'total_damage': 0, 'timed_out': False,
            }
            combo['_base'] = battle['damage'][actor]
            combo['_first'] = {}
        elif combo and kind == 'combo_first_selected' and actor == combo['side']:
            combo['_first'][instance] = payload.get('combo_speed')
        elif combo and kind == 'combo_card_used' and actor == combo['side']:
            card = cards.get(instance) or {'code': '?', 'name': '?', 'frame': None}
            speed = combo['_first'].pop(instance, None)
            if speed is None:
                speed = battle['fixed'].pop(instance, None)
            combo['route'].append({**card, 'speed': card['frame'] if speed is None else speed, 'damage': payload.get('damage')})
        if combo:
            combo['total_damage'] = battle['damage'][combo['side']]
            combo['combo_damage'] = combo['total_damage'] - combo['_base']
            combo['timed_out'] = combo['side'] in battle['timed_out']
            if kind == 'combo_ended' and actor == combo['side']:
                close(True)
    close(False)
    for row in rows:
        row.pop('_base', None)
        row.pop('_first', None)
    return rows


def collect(workers):
    index = ARCHIVE / 'index.jsonl'
    if not index.exists():
        raise SystemExit(f'보관 사본이 없습니다: {ARCHIVE} (scripts/replay_archive.py로 받는다)')
    metas = [json.loads(line) for line in index.read_text(encoding='utf-8').splitlines() if line.strip()]
    metas = [meta for meta in metas if 'human' in meta['controllers'].values()]
    with ProcessPoolExecutor(workers) as pool:
        rows = [row for part in pool.map(extract, metas, chunksize=8) for row in part]
    return metas, rows


def step_text(card):
    if card['speed'] is None or card['speed'] == card['frame']:
        return card['name']
    return f"{card['name']} ({card['speed']}속도)"


def span(values):
    low, high = min(values), max(values)
    return f'{low}' if low == high else f'{low}~{high}'


def opening(row):
    if not row['catch']:
        return f"{row['source']['name']} {RESULTS.get(row['result'], row['result'])}"
    result = RESULTS.get(row['result'], '판정 후')
    return f"{row['judged']['name']} {result} → 캐치 {' → '.join(card['name'] for card in row['catch'])}"


def group_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        key = (row['character'], row['source']['code'], tuple((card['code'], card['speed']) for card in row['route']))
        groups[key].append(row)
    result = []
    for (character, _source, _route), uses in groups.items():
        # 상대를 쓰러뜨린 콤보: 도중에 게임이 끝나 더 이을 카드가 있었을 수 있다.
        lethal = sum(not row['finished'] and row['won'] for row in uses)
        common = set.intersection(*(set(row['counters']) for row in uses))
        seen = []
        for label in sorted(common):
            values = [row['counters'][label] for row in uses]
            seen.append(label if values[0] is True else f'{label} {span(values)}')
        result.append({
            'character': character, 'uses': uses, 'count': len(uses),
            'players': len({row['player'] for row in uses}), 'won': sum(row['won'] for row in uses),
            'lethal': lethal, 'damage': int(median(row['combo_damage'] for row in uses)),
            'total': int(median(row['total_damage'] for row in uses)),
            'openings': Counter(opening(row) for row in uses).most_common(),
            'route': [uses[0]['source']['name']] + [step_text(card) for card in uses[0]['route']],
            'fp': span([row['fp_before'] for row in uses]), 'state': ', '.join(seen),
            'last': max(row['date'] for row in uses), 'record': max(row['record'] for row in uses),
        })
    return result


def quote(text):
    return json.dumps(text, ensure_ascii=False)


def block(group):
    """``docs/characters/combos/*.toml``에 옮길 수 있는 콤보 하나."""
    openings = ' / '.join(text for text, _count in group['openings'][:3])
    note = (f"플레이어 {group['players']}명이 {group['count']}번 사용. 관측값: 배틀 전 FP {group['fp']}"
            + (f", {group['state']}" if group['state'] else '') + f". 최근 {group['last']}, 기록 {group['record']}")
    lines = ['[[combo]]', f"name = {quote(group['name'])}", f'condition = [{quote(openings)}]', 'route = [']
    lines += [f'    {quote(step)},' for step in group['route']]
    return lines + [']', f'note = {quote(note)}']


def write_report(metas, rows, cards):
    from battlelog.game.combo_book import parse_book

    by_character = defaultdict(list)
    for group in group_rows(rows):
        by_character[group['character']].append(group)
    order = sorted(by_character, key=lambda name: -sum(group['count'] for group in by_character[name]))
    dates = sorted((meta.get('finished_at') or '')[:10] for meta in metas)
    body, summary, problems, detailed = [], [], [], 0
    for character in order:
        groups = by_character[character]
        for group in groups:
            group['name'] = f"{group['route'][0]} → {group['route'][-1]} ({len(group['route'])}장)"
        repeated = sorted((g for g in groups if g['count'] > 1), key=lambda g: (-g['count'], -g['damage']))
        single = sorted((g for g in groups if g['count'] == 1), key=lambda g: (-g['damage'], g['route']))
        shown, rest = repeated + single[:SINGLE_LIMIT], single[SINGLE_LIMIT:]
        detailed += len(shown)
        uses = sum(group['count'] for group in groups)
        summary.append(f'| [{character}](#{character.lower()}) | {uses} | {len(groups)} | {len(repeated)} |')
        body += [f'## {character}', '', f'사용 {uses}번, 서로 다른 콤보 {len(groups)}개.', '']
        names = Counter(group['name'] for group in shown)
        for number, group in enumerate(shown, start=1):
            if names[group['name']] > 1:  # 이름은 캐릭터 파일 안에서 겹치지 않게
                group['name'] += f' #{number}'
            marks = f", 이 콤보로 끝낸 판 {group['lethal']}" if group['lethal'] else ''
            text = block(group)
            _book, errors = parse_book({'character': character, 'combo': [
                {'name': group['name'], 'route': group['route']}]}, cards)
            problems += [f'{character} {number}번: {error}' for error in errors]
            body += [
                f"### {character} {number}. {' → '.join(group['route'])}", '',
                f"사용 {group['count']}번 · {group['players']}명 · 이긴 판 {group['won']} · 콤보 데미지 {group['damage']} "
                f"(판정·캐치 포함 {group['total']}){marks}", '',
                '- [ ] 바로 사용  - [ ] 다듬기  - [ ] 버림', '', '```toml', *text, '```', '',
            ]
        if rest:
            body += [f'### {character}: 한 번만 나온 나머지 {len(rest)}개', '']
            body += [f"- {group['damage']} · {' → '.join(group['route'])}" for group in rest] + ['']
    repeated_total = sum(g['count'] > 1 for groups in by_character.values() for g in groups)
    distinct = sum(map(len, by_character.values()))
    head = [
        '# 플레이어가 실제로 쓴 콤보', '',
        f'{dates[0]}~{dates[-1]}에 끝난 대전 {len(metas):,}판에서 사람이 쓴 콤보 {len(rows):,}번을 모았습니다. '
        f'서로 다른 콤보는 {distinct}개이고, 그중 {repeated_total}개가 두 번 이상 나왔습니다. AI가 쓴 콤보는 뺐습니다.', '',
        '## 검토하는 법', '',
        '- 콤보마다 「바로 사용」, 「다듬기」, 「버림」 중 하나에 표시합니다. 다듬을 때는 아래 `toml` 블록을 고치면 됩니다.',
        '- 블록은 `docs/characters/combos/<캐릭터>.toml` 형식입니다. 쓸 수 있는 말은 [combos/README.md](combos/README.md)에 있습니다.',
        f'- 두 번 이상 나온 콤보를 많이 쓴 순서로 싣고, 한 번만 나온 콤보는 데미지가 큰 {SINGLE_LIMIT}개를 이어 싣습니다. 나머지는 캐릭터 끝에 한 줄씩 있습니다.', '',
        '## 읽을 때 주의', '',
        '- 루트의 첫 칸은 콤보를 연 카드입니다. 캐치로 연 콤보는 캐치한 카드가 첫 칸이고, 그 앞 과정은 `condition`에 있습니다.',
        '- 속도는 인쇄 속도와 다르게 쓴 칸에만 적었습니다.',
        '- 데미지는 여러 번 쓴 콤보면 중앙값입니다. 콤보 도중에 발동한 효과 데미지도 들어 있습니다.',
        '- `note`의 FP·카운터·상태는 그 콤보를 쓴 턴에 본 값입니다. 꼭 필요한 조건인지는 확인하지 않았습니다.',
        '- 「이 콤보로 끝낸 판」은 도중에 상대가 쓰러진 경우라 뒤에 더 이을 수 있었을지도 모릅니다.',
        '- 이긴 판 수는 표본이 작아 콤보의 강함을 뜻하지 않습니다. 예전 룰셋에서 나온 콤보도 지금 이어지는지 따로 확인하지 않았습니다.', '',
        '다시 만들기: `.venv\\Scripts\\python.exe scripts\\ai_research\\player_combos.py --out <새 파일>` (검토한 파일은 덮어쓰지 않습니다)', '',
        '| 캐릭터 | 사용 | 서로 다른 콤보 | 두 번 이상 |', '|---|---:|---:|---:|', *summary, '',
    ]
    return '\n'.join(head + body), detailed, problems


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--bundle', type=Path, default=DEFAULT_BUNDLE, help='카드 이름 검사에 쓸 대전 묶음')
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f'이미 있습니다: {args.out} (검토 내용을 지키려고 덮어쓰지 않습니다. --out으로 다른 파일을 주세요)')
    metas, rows = collect(args.workers)
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')
    cards = json.loads(args.bundle.read_text(encoding='utf-8'))['ruleset']['cards']
    text, detailed, problems = write_report(metas, rows, cards)
    args.out.write_text(text, encoding='utf-8')
    print(f'{len(metas)}판, 콤보 {len(rows)}번, 자세히 실은 콤보 {detailed}개 → {args.out}')
    for problem in problems:
        print('확인 필요:', problem)
