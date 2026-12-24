"""AI 대전 비교를 PC 대신 iMac에서 돌린다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\mac_games.py run option_ab.py old,plan 100
    .venv\\Scripts\\python.exe scripts\\ai_research\\mac_games.py run-conai eval.component_ab runs/x.pt ready,combo 100 {w}
    .venv\\Scripts\\python.exe scripts\\ai_research\\mac_games.py status
    .venv\\Scripts\\python.exe scripts\\ai_research\\mac_games.py stop

- ``run``: 지금 작업 트리의 코드(커밋하지 않은 것 포함)를 Mac의 ``~/lumen-ab``에 복사하고 백그라운드로 시작한다.
  리그가 쓰는 ``~/Github``의 저장소는 건드리지 않는다. git이 무시하는 파일(``SECRET_KEYS.py`` 등)은 보내지 않는다.
- ``run-conai``: LumenConAI 코드도 함께 복사하고 그 폴더에서 모듈을 돌린다. ``{w}``는 작업자 수로 바뀌고,
  인자에 적은 체크포인트(.pt)가 PC에 있으면 함께 보낸다.
- 리그에 양보하도록 낮은 우선순위(nice)로 돌린다. 작업자는 기본 3개, ``--workers``로 바꾼다(메모리 8GB).
- ``status``: 진행 상황을 보이고 결과 파일을 ``.temp/ai-research/combo/mac/``으로 받아 온다.
- ``stop``: 작업 폴더가 ``~/lumen-ab``인 프로세스만 멈춘다.
"""

import argparse
import io
import re
import shlex
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONAI = ROOT.parent / 'LumenConAI'
SSH = [r'C:\Windows\System32\OpenSSH\ssh.exe', '-o', 'ConnectTimeout=8', 'imac']
SCOPE = ('LumenGG', 'scripts/ai_research', 'docs/characters')
SKIP = ('LumenGG/static/', 'LumenGG/media/', '.claude/', 'runs/', 'datasets/', 'exchange/')
BUNDLE = '.temp/value-net/bundle_v3.json'
CONAI_DATA = ('datasets/v1/catalog.npz', 'exchange/rosters/roster_v8_19.json')
RESULTS = ROOT / '.temp' / 'ai-research' / 'combo' / 'mac'
# Django는 LumenGG 환경, NumPy는 LumenConAI 환경에 있다.
PYTHON = (
    'PYTHONPATH=$(ls -d ~/Github/LumenConAI/.venv/lib/python3*/site-packages) PYTHONIOENCODING=utf-8 '
    '~/Github/LumenGG/.venv/bin/python -u'
)
CONAI_PYTHON = (
    'PYTHONPATH=. OMP_NUM_THREADS=1 PYTORCH_ENABLE_MPS_FALLBACK=1 PYTHONIOENCODING=utf-8 '
    '~/Github/LumenConAI/.venv/bin/python -u -W ignore::RuntimeWarning -m'
)
# 작업 폴더가 ~/lumen-ab인 프로세스 번호
MINE = '''for p in $(pgrep -f "[Pp]ython|run.sh"); do
lsof -a -p $p -d cwd -Fn 2>/dev/null | grep -q "^n$HOME/lumen-ab" && echo $p; done; true'''


def ssh(command, data=None):
    return subprocess.run([*SSH, command], input=data, stdout=subprocess.PIPE, check=True).stdout


def files(root, scope):
    listed = subprocess.run(
        ['git', 'ls-files', '-z', '-co', '--exclude-standard', '--', *scope], cwd=root, stdout=subprocess.PIPE, check=True,
    ).stdout.decode('utf-8').split('\0')
    return [name for name in listed if name and not name.startswith(SKIP) and 'SECRET' not in name and (root / name).is_file()]


def pack(root, names):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz', compresslevel=3) as archive:
        for name in names:
            archive.add(root / name, arcname=name)
    return buffer.getvalue()


def send_code():
    if ssh(MINE).strip():
        raise SystemExit('이미 돌고 있습니다. status로 보거나 stop으로 멈추세요.')
    data = pack(ROOT, [*files(ROOT, SCOPE), BUNDLE])
    ssh('rm -rf ~/lumen-ab/code && mkdir -p ~/lumen-ab/code && tar -xzf - -C ~/lumen-ab/code', data)


def start(folder, command, workers):
    body = f'cd ~/lumen-ab/{folder} && W={workers} {command}\necho "[끝] 종료 코드 $?"\n'
    ssh('cat > ~/lumen-ab/run.sh', body.encode('utf-8'))
    ssh('cd ~/lumen-ab && nohup nice -n 15 /bin/bash run.sh > run.log 2>&1 < /dev/null &')
    print(f'Mac에서 시작했습니다(작업자 {workers}개).')


def run(script, args, workers):
    send_code()
    start('code', f'{PYTHON} ' + ' '.join(shlex.quote(v) for v in (f'scripts/ai_research/{script}', *args)), workers)


def run_conai(module, args, workers):
    send_code()
    names = files(CONAI, ('.',)) + [name for name in CONAI_DATA if (CONAI / name).is_file()]
    names += sorted({path for arg in args for path in re.findall(r'[^,@]+\.pt', arg) if (CONAI / path).is_file()})
    # 결과(runs)는 남기고 코드만 덮어쓴다. 설정의 ../LumenGG가 방금 보낸 코드를 가리키게 한다.
    ssh('mkdir -p ~/lumen-ab/LumenConAI && ln -sfn ~/lumen-ab/code ~/lumen-ab/LumenGG && '
        'tar -xzf - -C ~/lumen-ab/LumenConAI', pack(CONAI, names))
    start('LumenConAI', f'{CONAI_PYTHON} ' + ' '.join(
        shlex.quote(v.replace('{w}', str(workers))) for v in (module, *args)), workers)


def status():
    print('실행 중' if ssh(MINE).strip() else '멈춤')
    print(ssh('tail -40 ~/lumen-ab/run.log').decode('utf-8', 'replace'))
    data = ssh('cd ~/lumen-ab/code/.temp/ai-research/combo 2>/dev/null && tar -cf - *.jsonl 2>/dev/null || true')
    if data:
        RESULTS.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(RESULTS, filter='data')


def stop():
    ssh(f'kill $({MINE}) 2>/dev/null; sleep 1; kill -9 $({MINE}) 2>/dev/null; true')
    print('멈췄습니다.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('run', 'run-conai', 'status', 'stop'))
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('rest', nargs='*')
    options = parser.parse_args()
    if options.command.startswith('run'):
        (run if options.command == 'run' else run_conai)(options.rest[0], options.rest[1:], options.workers)
    else:
        {'status': status, 'stop': stop}[options.command]()
