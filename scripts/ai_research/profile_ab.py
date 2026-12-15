"""AI 프로필 대전 비교: 한 덱(p1)의 프로필을 기본 프로필과 같은 조합·같은 판 번호로 붙여 본다.

    python scripts/ai_research/profile_ab.py --deck 33 --profile docs/characters/profiles/delphi_33.toml
    python scripts/ai_research/profile_ab.py --deck 33 --profile new.toml --base-profile old.toml --games 40

- 묶음에서 p1 덱이 ``--deck``인 조합만 골라, 기준(``--base-profile`` 또는 기본 프로필)과 새 프로필 묶음을 만든다.
- 둘 다 ``audit_simulator_ai``로 두고, 판마다 p1 승패를 짝지어 비교한다.
  z = (진 판→이긴 판 − 이긴 판→진 판) / √(둘의 합). 대략 |z| ≥ 2면 우연으로 보기 어렵다.
- 결과는 ``.temp/ai-research/ab/``에 남는다. 같은 기준·판 범위의 기준 대전은 다시 두지 않는다.
- 대전 비교는 CPU를 다 쓰므로 이 PC에서 한 번에 하나만 돈다. 다른 세션이 돌리는 중이면 잠금(``.temp/ai-research/ab/.running.lock``)이 풀릴 때까지 기다린다.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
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


LOCK = WORK / '.running.lock'
STALE_LOCK_SECONDS = 3 * 3600


def _lock_owner():
    try:
        return LOCK.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return '?'


def _remove_lock():
    # 윈도에서는 다른 프로세스가 잠금 파일을 읽는 순간 지우기가 실패할 수 있어 몇 번 다시 시도한다.
    for _attempt in range(20):
        try:
            LOCK.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.1)


QUEUE = WORK / '.queue'
# 기다리는 프로세스는 번호표를 이 간격마다 갱신한다. 이보다 오래 갱신되지 않은 번호표는 죽은 프로세스로 본다.
TICKET_STALE_SECONDS = 120


def _live_tickets():
    tickets = []
    for path in QUEUE.glob('*.ticket'):
        try:
            if time.time() - path.stat().st_mtime > TICKET_STALE_SECONDS:
                path.unlink(missing_ok=True)
                continue
        except OSError:
            continue
        tickets.append(path)
    return sorted(tickets, key=lambda path: path.name)


@contextlib.contextmanager
def cpu_turn(label, poll_seconds=15):
    """대전 비교는 CPU를 다 쓰므로 이 PC에서 한 번에 하나만 돌린다(다른 세션이 돌리는 중이면 기다린다).

    기다리는 프로세스는 ``.queue``에 번호표(도착 시각)를 두고, 가장 먼저 온 번호표의 프로세스만 잠금을 시도한다.
    번호표가 없던 예전 방식은 15초마다 다시 시도하는 경쟁이라, 오래 기다린 프로세스가 몇 시간씩 밀렸다.
    """
    WORK.mkdir(parents=True, exist_ok=True)
    QUEUE.mkdir(parents=True, exist_ok=True)
    ticket = QUEUE / f'{time.time_ns():020d}-{os.getpid()}.ticket'
    ticket.write_text(label, encoding='utf-8')
    waited = False
    try:
        while True:
            try:
                os.utime(ticket)
            except OSError:
                ticket.write_text(label, encoding='utf-8')
            tickets = _live_tickets()
            if not tickets or tickets[0].name == ticket.name:
                try:
                    fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    break
                except (FileExistsError, PermissionError):
                    try:
                        age = time.time() - LOCK.stat().st_mtime
                    except OSError:
                        continue
                    if age > STALE_LOCK_SECONDS:
                        print(f'오래된 잠금을 지웁니다: {_lock_owner()}', flush=True)
                        _remove_lock()
                        continue
            if not waited:
                ahead = max(0, [path.name for path in tickets].index(ticket.name)) if ticket in tickets else 0
                print(f'다른 대전 비교가 끝나기를 기다립니다: {_lock_owner()} (앞에 {ahead}건)', flush=True)
                waited = True
            time.sleep(poll_seconds)
    finally:
        ticket.unlink(missing_ok=True)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fh.write(f'{label} (pid {os.getpid()}, {time.strftime("%H:%M:%S")} 시작)')
    try:
        yield
    finally:
        _remove_lock()


PYPY = ROOT / '.temp' / 'pypy' / 'venv' / 'Scripts' / 'python.exe'
PYPY_SETTINGS = 'LumenGG.ai_research_settings'
CPYTHON_SETTINGS = 'LumenGG.test_settings'
# 어느 쪽이 빠른지 한 번 잰 결과. 엔진의 복사 구현(fastcopy.py)이 바뀌면 다시 잰다.
PYTHON_CHOICE = ROOT / '.temp' / 'ai-research' / 'python_choice.json'
BENCH_PAIRS = 4
# 실제 대전 비교는 프로세스마다 수십 판을 두므로 PyPy JIT 예열 판은 빼고 잰다.
BENCH_WARMUP = 2
# 한 프로세스로 조합 몇 개를 1판씩 두고, 예열 판을 뺀 시간을 찍는다(판 결과는 버린다).
BENCH_SCRIPT = r"""
import sys, time, django
django.setup()
from battlelog.game import ai_audit
ai_audit.init_worker(sys.argv[1])
warmup, count = int(sys.argv[2]), int(sys.argv[3])
labels = sorted(ai_audit._WORKER['pairs'])
labels = (labels * (1 + (warmup + count) // max(1, len(labels))))[:warmup + count]
for index, label in enumerate(labels):
    if index == warmup:
        started = time.perf_counter()
    ai_audit.play_job((label, index, 'python-bench'))
print('BENCH', time.perf_counter() - started, count)
"""


def _choice_key():
    """측정 결과가 유효한 조건: 두 인터프리터 경로와 엔진 복사 구현."""
    fastcopy = ROOT / 'LumenGG' / 'battlelog' / 'game' / 'fastcopy.py'
    copy_impl = hashlib.sha1(fastcopy.read_bytes()).hexdigest()[:12] if fastcopy.exists() else 'stdlib'
    return f'{PYTHON}|{PYPY}|{copy_impl}|warmup{BENCH_WARMUP}'


def _bench(python, settings, bundle_path):
    """판당 초. 실패하면 None."""
    env = {**{k: v for k, v in os.environ.items() if k != 'LUMENGG_TEST_SQLITE_PATH'},
           'PYTHONIOENCODING': 'utf-8', 'DJANGO_SETTINGS_MODULE': settings}
    try:
        finished = subprocess.run([str(python), '-c', BENCH_SCRIPT, str(bundle_path), str(BENCH_WARMUP),
                                   str(BENCH_PAIRS)],
                                  cwd=ROOT / 'LumenGG', env=env, capture_output=True, text=True,
                                  encoding='utf-8', errors='replace', timeout=1800)
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r'^BENCH (\S+) (\d+)$', finished.stdout or '', re.M)
    if finished.returncode or not match or not int(match.group(2)):
        return None
    return float(match.group(1)) / int(match.group(2))


def _saved_choice():
    try:
        saved = json.loads(PYTHON_CHOICE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return saved if saved.get('key') == _choice_key() and saved.get('choice') in ('pypy', 'cpython') else None


def battle_python(bundle_path=None):
    """대전을 돌릴 (Python, 설정). PyPy와 CPython 중 한 번 재 둔 빠른 쪽을 쓴다.

    - ``AI_RESEARCH_PYTHON=cpython`` / ``pypy``면 재지 않고 그쪽을 쓴다.
    - PyPy가 없으면 CPython. 설치는 docs/characters/README.md 「대전 비교」 참고.
    - 잰 결과는 ``.temp/ai-research/python_choice.json``에 남는다. 엔진 복사 구현(fastcopy.py)이 바뀌거나
      파일을 지우면 다음 대전 비교가 ``bundle_path``로 조합 몇 개를 두 쪽 다 두어 다시 잰다
      (CPU를 다 쓰므로 대전 비교 잠금을 쥔 채로 부른다). 잰 결과가 없고 ``bundle_path``도 없으면 PyPy.
    """
    forced = os.environ.get('AI_RESEARCH_PYTHON', '').lower()
    if forced == 'cpython' or not PYPY.exists():
        return PYTHON, CPYTHON_SETTINGS
    if forced == 'pypy':
        return PYPY, PYPY_SETTINGS
    saved = _saved_choice()
    if saved is None and bundle_path is not None:
        print(f'PyPy와 CPython 중 빠른 쪽을 한 번 잽니다(예열 {BENCH_WARMUP}판 뒤 {BENCH_PAIRS}판씩)…', flush=True)
        timings = {
            'cpython': _bench(PYTHON, CPYTHON_SETTINGS, bundle_path),
            'pypy': _bench(PYPY, PYPY_SETTINGS, bundle_path),
        }
        measured = {name: value for name, value in timings.items() if value is not None}
        if measured:
            saved = {
                'key': _choice_key(), 'choice': min(measured, key=measured.get),
                'seconds_per_game': {name: round(value, 2) for name, value in measured.items()},
                'measured_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'bundle': str(bundle_path),
            }
            PYTHON_CHOICE.parent.mkdir(parents=True, exist_ok=True)
            PYTHON_CHOICE.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding='utf-8')
            print(f'판당 초 {saved["seconds_per_game"]} → {saved["choice"]}', flush=True)
    if saved is not None and saved['choice'] == 'cpython':
        return PYTHON, CPYTHON_SETTINGS
    return PYPY, PYPY_SETTINGS


def run(bundle_path, log_path, first_game, games, workers):
    # PYTHONUNBUFFERED: 진행 줄이 로그에 바로 찍혀 대기열 모니터가 진행률을 볼 수 있다.
    env = {**{k: v for k, v in os.environ.items() if k != 'LUMENGG_TEST_SQLITE_PATH'}, 'PYTHONIOENCODING': 'utf-8',
           'PYTHONUNBUFFERED': '1'}
    with cpu_turn(Path(log_path).stem):
        # 기다리는 동안 다른 세션이 같은 대전(같은 기준 등)을 끝냈을 수 있다(잠금을 쥔 지금은 쓰는 중인 로그가 없다).
        if Path(log_path).exists() and results(log_path):
            print(f'있음(기다리는 동안 끝남): {Path(log_path).name}', flush=True)
            return
        # 잠금을 쥔 뒤에 고른다: 아직 재지 않았으면 다른 대전 비교가 없는 지금 두 쪽을 잰다.
        python, settings = battle_python(bundle_path)

        def make_command(first, count):
            return [
                str(python), 'manage.py', 'audit_simulator_ai', '--bundle', str(bundle_path),
                '--first-game', str(first), '--games', str(count), '--workers', str(workers),
                '--examples', '0', f'--settings={settings}',
            ]

        header = f'대전 Python: {"PyPy" if python == PYPY else "CPython"} ({python})\n'
        # 공유 폴더에 살아 있는 원격 작업자(iMac 등)가 있으면 판을 나눠 둔다. 없으면 아무것도 하지 않는다.
        try:
            import remote_share
        except ImportError:
            remote_share = None
        if remote_share and remote_share.run_split(make_command, log_path, bundle_path, first_game, games, header,
                                                   ROOT / 'LumenGG', env):
            return
        with open(log_path, 'w', encoding='utf-8') as fh:
            fh.write(header)
            fh.flush()
            subprocess.run(make_command(first_game, games), cwd=ROOT / 'LumenGG', stdout=fh,
                           stderr=subprocess.STDOUT, check=True, env=env)


def done(log_path):
    """이미 끝난 대전 로그인가. 다른 세션이 지금 쓰고 있는 로그(잠금 주인이 이 로그)는 끝나지 않은 것으로 본다."""
    log_path = Path(log_path)
    if not log_path.exists() or not results(log_path):
        return False
    return not (LOCK.exists() and _lock_owner().startswith(f'{log_path.stem} '))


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


def same_run(span, profile_digest):
    """같은 판 범위·같은 프로필 내용으로 이미 끝난 ``profile_ab`` 로그(덱 비교 로그는 시작 상태가 달라 제외)."""
    for path in sorted(WORK.glob(f'{span}_*-{profile_digest}.log')):
        if '_deckbase-' not in path.name and done(path):
            return path
    return None


def digest(path):
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()[:8] if path else 'default'


def code_version():
    """AI·엔진 코드의 짧은 해시. 공통 코드가 바뀌면 예전 기준 대전 로그를 다시 쓰지 않게 로그 이름에 넣는다."""
    game = ROOT / 'LumenGG' / 'battlelog' / 'game'
    files = sorted([*game.glob('ai*.py'), *game.glob('ai*.toml'), game / 'engine.py', game / 'effects.py'])
    sha = hashlib.sha1()
    for path in files:
        if path.exists():
            sha.update(path.name.encode())
            sha.update(path.read_bytes())
    return sha.hexdigest()[:6]


def main():
    # 도움말(-h)도 cp949 콘솔에서 깨지지 않게 먼저 UTF-8로 바꾼다.
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--deck', required=True, help='묶음 속 p1 덱 id(개발 DB id)')
    parser.add_argument('--profile', required=True, help='시험할 프로필 TOML')
    parser.add_argument('--base-profile', help='기준 프로필 TOML(없으면 기본 프로필)')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=40, help='조합당 판 수')
    parser.add_argument('--workers', type=int, default=10)
    args = parser.parse_args()
    # 신경망 AI 덱([neural])이 실패해 조용히 규칙 AI로 두면 기준과 결과가 같아진다. 비교에서는 오류로 드러낸다.
    os.environ['LUMEN_AI_NEURAL_STRICT'] = '1'

    WORK.mkdir(parents=True, exist_ok=True)
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    span = f'{args.deck}_g{args.first_game}-{args.games}_c{code_version()}'
    base_tag = f'{span}_base-{digest(args.base_profile)}'
    new_tag = f'{span}_{Path(args.profile).stem}-{digest(args.profile)}'
    for tag, profile in ((base_tag, args.base_profile), (new_tag, args.profile)):
        log = WORK / f'{tag}.log'
        if done(log):
            print(f'있음: {log.name}')
            continue
        same = same_run(span, digest(profile))
        if same:
            # 같은 프로필 내용·같은 판 범위를 이미 둔 로그(예: 앞서 새 프로필로 잰 것을 이번에 기준으로 쓸 때)를 다시 쓴다.
            shutil.copyfile(same, log)
            print(f'있음: {log.name} ← {same.name}')
            continue
        bundle_path = WORK / f'{tag}.json'
        pairs = make_bundle(bundle, args.deck, profile, bundle_path)
        print(f'대전: {tag} ({pairs}개 조합 × {args.games}판)', flush=True)
        run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink(missing_ok=True)
    compare(WORK / f'{base_tag}.log', WORK / f'{new_tag}.log')


if __name__ == '__main__':
    main()
