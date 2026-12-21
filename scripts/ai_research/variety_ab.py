"""자기 패턴 숨기기 대전 비교: p1만 예전 동작(``ready.variety = 0``)과 기본값을 같은 판 번호로 짝지어 본다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\variety_ab.py --games 2
    .venv\\Scripts\\python.exe scripts\\ai_research\\variety_ab.py --variety 1.2 --games 2

- 자기 패턴 숨기기: ``ai_matrix.vary_own_pattern``(최근 자기가 낸 레디 카드의 확률을 낮춘다).
- 기준 쪽 p1은 ``[ready] variety = 0`` 프로필, 새 쪽 p1은 ``--variety``(없으면 기본값). p2는 둘 다 기본.
- AI끼리는 상대가 패턴을 읽지 않으므로 승률이 그대로면(|z| < 2) 손해 없이 덜 읽히게 된 것으로 본다.
- 잠금·로그·비교는 ``profile_ab.py``와 같다(결과는 ``.temp/ai-research/ab/``).
"""
import argparse
import json
from pathlib import Path

from common_ab import make
from profile_ab import DEFAULT_BUNDLE, WORK, compare, done, parse_profile_text, run


def main():
    import sys

    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--decks', help='p1 덱 id 목록(쉼표). 없으면 전부')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=2)
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--variety', type=float, help='새 쪽 세기(없으면 기본값)')
    parser.add_argument('--tag', default='v1', help='코드가 바뀌면 바꾼다')
    args = parser.parse_args()

    off = parse_profile_text('[ready]\nvariety = 0\n')
    new = parse_profile_text(f'[ready]\nvariety = {args.variety}\n') if args.variety is not None else None
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    decks = set(args.decks.split(',')) if args.decks else set()
    scope = '-'.join(sorted(decks, key=int)) if decks else 'all'
    span = f'variety_{scope}_g{args.first_game}-{args.games}'
    label = 'default' if args.variety is None else f'{args.variety:g}'
    tags = {'base': f'{span}_off-{args.tag}', 'new': f'{span}_{label}-{args.tag}'}
    WORK.mkdir(parents=True, exist_ok=True)
    for key, profile in (('base', off), ('new', new)):
        log = WORK / f'{tags[key]}.log'
        if done(log):
            print(f'있음: {log.name}')
            continue
        bundle_path = WORK / f'{tags[key]}.json'
        pairs = make(bundle, decks, profile, bundle_path)
        print(f'대전: {tags[key]} ({pairs}개 조합 × {args.games}판)', flush=True)
        run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink(missing_ok=True)
    compare(WORK / f'{tags["base"]}.log', WORK / f'{tags["new"]}.log')


if __name__ == '__main__':
    main()
