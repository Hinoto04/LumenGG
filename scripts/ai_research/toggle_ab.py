"""AI 설정 하나를 바꾼 대전 비교: p1만 기준 프로필과 새 프로필로 같은 판 번호를 짝지어 둔다. 모든 덱 조합.

    .venv\\Scripts\\python.exe scripts\\ai_research\\toggle_ab.py --name combo-starter --base "[weights]`ncombo_starter = 0"
    .venv\\Scripts\\python.exe scripts\\ai_research\\toggle_ab.py --name combo-starter-6 --base "[weights]`ncombo_starter = 0" --new "[weights]`ncombo_starter = 6"

- ``--base``·``--new``: p1 프로필 TOML(줄바꿈은 ``\\n``으로 써도 된다). ``--new``가 없으면 기본 프로필.
- p2는 둘 다 기본. 잠금·로그·비교는 ``profile_ab.py``와 같다(결과는 ``.temp/ai-research/ab/``).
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
    parser.add_argument('--name', required=True, help='비교 이름(로그 파일 이름에 쓴다)')
    parser.add_argument('--base', default='', help='기준 p1 프로필 TOML(없으면 기본)')
    parser.add_argument('--new', help='새 p1 프로필 TOML(없으면 기본)')
    parser.add_argument('--base-difficulty', help='기준 p1 난이도(easy/normal/hard, ai_difficulty)')
    parser.add_argument('--new-difficulty', help='새 p1 난이도')
    parser.add_argument('--decks', help='p1 덱 id 목록(쉼표). 없으면 전부')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=2)
    parser.add_argument('--workers', type=int, default=10)
    args = parser.parse_args()

    base = parse_profile_text(args.base.replace('\\n', '\n'))
    new = parse_profile_text(args.new.replace('\\n', '\n')) if args.new else None
    from battlelog.game.ai_difficulty import fixed_difficulty

    if args.base_difficulty:
        base = {**base, 'difficulty': fixed_difficulty(args.base_difficulty)}
    if args.new_difficulty:
        new = {**(new or parse_profile_text('')), 'difficulty': fixed_difficulty(args.new_difficulty)}
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    decks = set(args.decks.split(',')) if args.decks else set()
    scope = '-'.join(sorted(decks, key=int)) if decks else 'all'
    span = f'{args.name}_{scope}_g{args.first_game}-{args.games}'
    tags = {'base': f'{span}_base', 'new': f'{span}_new'}
    WORK.mkdir(parents=True, exist_ok=True)
    for key, profile in (('base', base), ('new', new)):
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
