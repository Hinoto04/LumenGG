"""유저 리플레이에서 한 캐릭터의 덱을 뽑아 ``deck_new.py`` 덱 파일로 만든다(연구 덱이 없는 캐릭터용).

    python scripts/ai_research/replay_decks.py CMYK
    python scripts/ai_research/replay_decks.py CMYK --out docs/characters/decks

- 보관 사본(``.data/replays``, ``scripts/replay_archive.py``)의 사람 플레이어 판만 본다. 운영 DB에 붙지 않는다.
- 판의 첫 장면에서 그 플레이어 시점의 리스트·패·사이드·얼티밋 영역을 읽는다(덱 전체가 보인다).
- 같은 카드 구성은 한 덱으로 묶어 판 수·승수를 센다. 판이 많은 덱부터 번호를 매긴다.
- 덱 파일 이름은 ``<캐릭터>_replay_<번호>.txt``. 플레이어 가명·기록 id는 파일에 적지 않는다.
"""
import argparse
import json
import lzma
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPLAYS = ROOT / '.data' / 'replays'
ZONES = {'list': '', 'hand': '손패', 'side': '사이드', 'ultimate': ''}


def deck_of(view, side):
    zones = (((view or {}).get('state') or {}).get('players') or {}).get(side, {}).get('zones') or {}
    rows = Counter()
    names = {}
    for zone, place in ZONES.items():
        for card in zones.get(zone) or []:
            code = card.get('code')
            if not code or card.get('kind') != 'card':
                return None
            rows[(code, place)] += 1
            names[code] = card.get('name') or ''
    return (tuple(sorted(rows.items())), names) if rows else None


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('character')
    parser.add_argument('--out', help='덱 파일을 쓸 폴더(없으면 화면에만)')
    parser.add_argument('--top', type=int, default=5)
    args = parser.parse_args()

    decks = defaultdict(lambda: {'games': 0, 'wins': 0, 'players': set(), 'names': {}})
    for line in (REPLAYS / 'index.jsonl').read_text(encoding='utf-8').splitlines():
        meta = json.loads(line)
        for side in ('p1', 'p2'):
            if meta['characters'][side]['name'] != args.character or meta['controllers'][side] != 'human':
                continue
            path = REPLAYS / meta['file']
            if not path.exists():
                continue
            frames = json.load(lzma.open(path, 'rt', encoding='utf-8')).get('frames') or []
            found = deck_of((frames[0] if frames else {}).get(side), side)
            if not found:
                continue
            key, names = found
            entry = decks[key]
            entry['games'] += 1
            entry['wins'] += meta.get('winner') == side
            entry['players'].add(meta['players'].get(side))
            entry['names'].update(names)
    ranked = sorted(decks.items(), key=lambda item: (-item[1]['games'], -len(item[1]['players'])))
    print(f'{args.character}: 사람 판에서 덱 {len(ranked)}종')
    for number, (key, entry) in enumerate(ranked[:args.top], 1):
        total = sum(count for _, count in key)
        print(f'\n#{number} 판 {entry["games"]}, 승 {entry["wins"]}, 플레이어 {len(entry["players"])}명, 카드 {total}장')
        lines = [f'# {args.character} 유저 리플레이 덱 #{number}: 판 {entry["games"]}, 승 {entry["wins"]}, '
                 f'플레이어 {len(entry["players"])}명 (scripts/ai_research/replay_decks.py)']
        for (code, place), count in key:
            line = f'+ {code} {count}{" " + place if place else ""}'
            lines.append(f'{line:<28}# {entry["names"].get(code, "")}')
        print('\n'.join(lines[1:]))
        if args.out:
            out = Path(args.out) / f'{args.character}_replay_{number}.txt'
            out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            print(f'→ {out}')


if __name__ == '__main__':
    main()
