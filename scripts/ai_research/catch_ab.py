"""가치망 캐치 비교(``ai._value_catch_plan``) 대전 비교: p1에만 켜고 같은 판 번호로 짝지어 본다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\catch_ab.py --margin 0.02
    .venv\\Scripts\\python.exe scripts\\ai_research\\catch_ab.py --margin 0.05 --games 4 --first-game 0

- 기준과 새 쪽 모두 p1은 운영처럼 가치망 겟 가산(배율 60)을 켠다. 새 쪽만 캐치 비교(``--catch-scale``, ``--margin``)를 더한다.
- 묶음의 모든 조합(p1 덱 22개 × 상대)을 둔다. ``--decks``로 p1 덱을 좁힐 수 있다.
- 잠금·로그·비교는 ``profile_ab.py``와 같다(결과는 ``.temp/ai-research/ab/``).
"""
import argparse
import json
from pathlib import Path

from profile_ab import DEFAULT_BUNDLE, WORK, compare, done, run



def make(bundle, decks, value_net, out):
    pairs = {k: v for k, v in bundle['pairs'].items() if not decks or k.split(':')[0] in decks}
    data = {**bundle, 'pairs': pairs, 'profiles': {}, 'ready_eval': {'p1': {'value_net': value_net}}}
    out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return len(pairs)


def main():
    import sys

    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--margin', type=float, default=0.02)
    parser.add_argument('--catch-scale', type=float, default=60.0)
    parser.add_argument('--decks', help='p1 덱 id 목록(쉼표). 없으면 전부')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=4)
    parser.add_argument('--workers', type=int, default=10)
    args = parser.parse_args()

    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    decks = set(args.decks.split(',')) if args.decks else set()
    scope = '-'.join(sorted(decks, key=int)) if decks else 'all'
    span = f'catch_{scope}_g{args.first_game}-{args.games}'
    base = {'path': 'default', 'get_scale': 60.0}
    new = {**base, 'catch_scale': args.catch_scale, 'catch_margin': args.margin}
    WORK.mkdir(parents=True, exist_ok=True)
    tags = {'base': f'{span}_get60', 'new': f'{span}_get60-catch{args.catch_scale:g}-m{args.margin:g}'}
    for key, value_net in (('base', base), ('new', new)):
        log = WORK / f'{tags[key]}.log'
        if done(log):
            print(f'있음: {log.name}')
            continue
        bundle_path = WORK / f'{tags[key]}.json'
        pairs = make(bundle, decks, value_net, bundle_path)
        print(f'대전: {tags[key]} ({pairs}개 조합 × {args.games}판)', flush=True)
        run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink(missing_ok=True)
    compare(WORK / f'{tags["base"]}.log', WORK / f'{tags["new"]}.log')


if __name__ == '__main__':
    main()
