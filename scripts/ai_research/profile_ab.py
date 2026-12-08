"""AI 프로필 대전 비교: 한 덱(p1)의 프로필을 기본 프로필과 같은 조합·같은 판 번호로 붙여 본다.

    python scripts/ai_research/profile_ab.py --deck 33 --profile docs/characters/profiles/delphi_33.toml
    python scripts/ai_research/profile_ab.py --deck 33 --profile new.toml --base-profile old.toml --games 40

- 묶음에서 p1 덱이 ``--deck``인 조합만 골라, 기준(``--base-profile`` 또는 기본 프로필)과 새 프로필 묶음을 만든다.
- 둘 다 ``audit_simulator_ai``로 두고, 판마다 p1 승패를 짝지어 비교한다.
  z = (진 판→이긴 판 − 이긴 판→진 판) / √(둘의 합). 대략 |z| ≥ 2면 우연으로 보기 어렵다.
- 결과는 ``.temp/ai-research/ab/``에 남는다. 같은 기준·판 범위의 기준 대전은 다시 두지 않는다.
- 대전 비교는 CPU를 많이 쓴다. 여러 세션이 동시에 돌리지 않게 한다(``--workers``로 줄일 수 있다).
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'LumenGG'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'LumenGG.test_settings')
import io, contextlib  # noqa: E402,E401
with contextlib.redirect_stdout(io.StringIO()):
    import django  # noqa: E402
    django.setup()
from battlelog.game.ai_profile import parse_profile_text  # noqa: E402

DEFAULT_BUNDLE = os.environ.get('AI_RESEARCH_BUNDLE') or str(ROOT / '.temp' / 'value-net' / 'bundle_v3.json')
WORK = ROOT / '.temp' / 'ai-research' / 'ab'
PYTHON = ROOT / '.venv' / 'Scripts' / 'python.exe'
LINE = re.compile(r'\] (\d+:\d+) (\d+)\S*: (\S+) \(')


def make_bundle(bundle, deck, profile_path, out):
    data = {**bundle, 'pairs': {k: v for k, v in bundle['pairs'].items() if k.split(':')[0] == str(deck)}}
    if not data['pairs']:
        raise SystemExit(f'묶음에 p1 덱 {deck}인 조합이 없습니다.')
    data['profiles'] = {}
    if profile_path:
        profile = parse_profile_text(Path(profile_path).read_text(encoding='utf-8'))
        data['profiles'] = {'p1': {'id': None, 'name': Path(profile_path).name, 'deck_id': int(deck), **profile}}
    out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return len(data['pairs'])


def run(bundle_path, log_path, first_game, games, workers):
    command = [
        str(PYTHON), 'manage.py', 'audit_simulator_ai', '--bundle', str(bundle_path),
        '--first-game', str(first_game), '--games', str(games), '--workers', str(workers),
        '--examples', '0', '--settings=LumenGG.test_settings',
    ]
    with open(log_path, 'w', encoding='utf-8') as fh:
        subprocess.run(command, cwd=ROOT / 'LumenGG', stdout=fh, stderr=subprocess.STDOUT, check=True,
                       env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})


def results(path):
    out = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        match = LINE.search(line)
        if match:
            out[(match.group(1), int(match.group(2)))] = match.group(3)
    return out


def compare(base_log, new_log):
    base, new = results(base_log), results(new_log)
    keys = sorted(set(base) & set(new))
    if not keys:
        raise SystemExit('비교할 판이 없습니다. 로그를 확인하세요.')
    gain = loss = base_wins = new_wins = 0
    per = defaultdict(lambda: [0, 0])
    for key in keys:
        b, n = base[key] == 'p1', new[key] == 'p1'
        base_wins += b
        new_wins += n
        if n and not b:
            gain += 1
            per[key[0]][0] += 1
        if b and not n:
            loss += 1
            per[key[0]][1] += 1
    z = (gain - loss) / math.sqrt(gain + loss) if gain + loss else 0.0
    print(f'판 {len(keys)}  기준 승률 {base_wins / len(keys):.3f}  새 승률 {new_wins / len(keys):.3f}  '
          f'진→이김 {gain}  이김→짐 {loss}  z = {z:+.2f}')
    ordered = sorted(per.items(), key=lambda item: item[1][0] - item[1][1])
    print('나빠진 조합(진→이김/이김→짐):', ', '.join(f'{p} {g}/{l}' for p, (g, l) in ordered[:5]))
    print('좋아진 조합(진→이김/이김→짐):', ', '.join(f'{p} {g}/{l}' for p, (g, l) in ordered[-5:]))
    return z


def digest(path):
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()[:8] if path else 'default'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--deck', required=True, help='묶음 속 p1 덱 id(개발 DB id)')
    parser.add_argument('--profile', required=True, help='시험할 프로필 TOML')
    parser.add_argument('--base-profile', help='기준 프로필 TOML(없으면 기본 프로필)')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=40, help='조합당 판 수')
    parser.add_argument('--workers', type=int, default=10)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')

    WORK.mkdir(parents=True, exist_ok=True)
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    span = f'{args.deck}_g{args.first_game}-{args.games}'
    base_tag = f'{span}_base-{digest(args.base_profile)}'
    new_tag = f'{span}_{Path(args.profile).stem}-{digest(args.profile)}'
    for tag, profile in ((base_tag, args.base_profile), (new_tag, args.profile)):
        log = WORK / f'{tag}.log'
        if log.exists() and results(log):
            print(f'있음: {log.name}')
            continue
        bundle_path = WORK / f'{tag}.json'
        pairs = make_bundle(bundle, args.deck, profile, bundle_path)
        print(f'대전: {tag} ({pairs}개 조합 × {args.games}판)', flush=True)
        run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink()
    compare(WORK / f'{base_tag}.log', WORK / f'{new_tag}.log')


if __name__ == '__main__':
    main()
