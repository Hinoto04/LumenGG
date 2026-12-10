"""AI 공통 기본 처리 대전 비교: p1만 예전 동작(``effects.common_defaults = false``)과 새 동작을 같은 판 번호로 짝지어 본다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\common_ab.py
    .venv\\Scripts\\python.exe scripts\\ai_research\\common_ab.py --first-game 4 --games 4

- 공통 기본 처리: ``ai._common_default_selections``(브레이크 보충 받기, 「버릴 패」·「획득」 선택),
  ``ai_decisions._effect_order_respecting_use``, ``ai_effect_defaults.toml``의 ``[[common_effect]]``.
- 기준 쪽 p1은 ``[effects] common_defaults = false`` 프로필, 새 쪽 p1은 프로필 없음(공통 처리 켜짐). p2는 둘 다 기본.
- 묶음의 모든 조합(p1 덱 × 상대)을 둔다. ``--decks``로 p1 덱을 좁힐 수 있다.
- 잠금·로그·비교는 ``profile_ab.py``와 같다(결과는 ``.temp/ai-research/ab/``).
"""
import argparse
import json
from pathlib import Path

from profile_ab import DEFAULT_BUNDLE, WORK, compare, done, parse_profile_text, run

LEGACY = parse_profile_text('[effects]\ncommon_defaults = false\n')


def make(bundle, decks, profile, out):
    pairs = {k: v for k, v in bundle['pairs'].items() if not decks or k.split(':')[0] in decks}
    profiles = {'p1': {'id': None, 'name': 'legacy-defaults', 'deck_id': None, **profile}} if profile else {}
    data = {**bundle, 'pairs': pairs, 'profiles': profiles}
    out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return len(pairs)


def main():
    import sys

    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--decks', help='p1 덱 id 목록(쉼표). 없으면 전부')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=4)
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--tag', default='v1', help='공통 처리 판(코드가 바뀌면 바꾼다)')
    parser.add_argument('--part', help='이 공통 처리 하나만 끈 쪽을 기준으로 둔다(replenish, discard, gain, effect_order, rules)')
    args = parser.parse_args()
    legacy = LEGACY
    if args.part:
        legacy = parse_profile_text(f'[effects]\ncommon_off = ["{args.part}"]\n')
        args.tag = f'{args.tag}-no{args.part}'

    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    decks = set(args.decks.split(',')) if args.decks else set()
    scope = '-'.join(sorted(decks, key=int)) if decks else 'all'
    span = f'common_{scope}_g{args.first_game}-{args.games}'
    tags = {'base': f'{span}_legacy-{args.tag}', 'new': f'{span}_common-{args.tag}'}
    WORK.mkdir(parents=True, exist_ok=True)
    for key, profile in (('base', legacy), ('new', None)):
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
