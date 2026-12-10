"""대전 비교를 공유 폴더로 원격 작업자(iMac 등)와 나눠 두기 — PC 쪽.

``profile_ab.run``이 잠금을 쥔 뒤 이 모듈의 ``run_split``을 부른다. 살아 있는 작업자가 없으면 아무것도 하지 않고
지금처럼 PC 혼자 둔다. 있으면 조합마다 판 범위를 나눠(예: PC 0~27판, iMac 28~39판) 동시에 두고 로그를 합친다.
같은 묶음·판 번호·시드면 어느 기계·Python에서나 같은 판이 나온다(``check``로 확인).

공유 폴더 지정: 환경 변수 ``AI_RESEARCH_SHARE`` 또는 ``.temp/ai-research/remote.json``의 ``{"share": "F:\\\\LumenShare"}``.

    .venv\\Scripts\\python.exe scripts\\ai_research\\remote_share.py status          # 작업자·작업 상태
    .venv\\Scripts\\python.exe scripts\\ai_research\\remote_share.py check --deck 37 # PC와 작업자가 같은 판을 내는지

공유 폴더 구성(작업 id는 ASCII, 라벨은 내용에만 둔다 — 맥 SMB의 한글 파일 이름 정규화를 피한다):
    remote_worker.py          작업자 스크립트(PC가 최신으로 복사)
    code/<해시>.zip           엔진 코드 묶음(LumenGG의 .py·.json·.toml, SECRET_KEYS 제외)
    jobs/<id>.json            맡길 작업. 작업자가 claimed/로 옮기면(rename) 집은 것
    jobs/<id>.bundle.json     그 작업의 묶음
    running/<id>.log          작업자가 두는 중인 로그(몇 초마다 갱신)
    done/<id>.log|.failed|.cancelled  결과
    cancel/<id>               PC가 거둬 가는 표시
    workers/<이름>.json       작업자 심장 박동(5초마다)
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DJANGO_DIR = ROOT / 'LumenGG'
CONFIG = ROOT / '.temp' / 'ai-research' / 'remote.json'
STATE = ROOT / '.temp' / 'ai-research' / 'remote_state.json'
WORKER_SCRIPT = Path(__file__).with_name('remote_worker.py')
DIST_DRIVER = Path(__file__).with_name('dist_driver.py')
BATCH_GAMES = 4  # 나눠 갖기 묶음 크기(판). 작을수록 끝물이 고르지만 공유 폴더 왕래가 는다
WORKER_ALIVE_SECONDS = 30
DEFAULT_LOCAL_RATE = 1.6    # 판/초, PC 작업자 10개(PyPy, 시작 준비 포함한 실제 대전 평균)
DEFAULT_REMOTE_RATE = 0.8   # 판/초, 처음 보는 작업자(재 보면 갱신)
CODE_SUFFIXES = {'.py', '.json', '.toml'}
CODE_SKIP_DIRS = {'static', 'staticfiles', 'media', 'logs', 'templates', 'nginx', 'shell', '__pycache__', '.temp',
                  'node_modules'}
CODE_SKIP_FILES = {'SECRET_KEYS.py', 'db.sqlite3'}


# ---------------------------------------------------------------- 설정·상태

def share_dir():
    path = os.environ.get('AI_RESEARCH_SHARE')
    if not path and CONFIG.exists():
        try:
            config = json.loads(CONFIG.read_text(encoding='utf-8'))
            if config.get('enabled', True):
                path = config.get('share')
        except (OSError, ValueError):
            path = None
    if path and Path(path).is_dir():
        return Path(path)
    return None


def _read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, path)


def local_rate():
    return (_read_json(STATE, {}) or {}).get('local_rate') or DEFAULT_LOCAL_RATE


def save_local_rate(rate):
    state = _read_json(STATE, {}) or {}
    state['local_rate'] = rate
    STATE.parent.mkdir(parents=True, exist_ok=True)
    _write_json(STATE, state)


def workers(share, alive_only=True):
    found = []
    for path in sorted((share / 'workers').glob('*.json')):
        beat = _read_json(path)
        if not beat:  # 작업자가 파일을 바꿔 쓰는 순간에 읽으면 잠깐 없거나 비어 있다
            time.sleep(0.3)
            beat = _read_json(path)
        if not beat:
            continue
        beat['age'] = time.time() - beat.get('time', 0)
        if alive_only and beat['age'] > WORKER_ALIVE_SECONDS:
            continue
        found.append(beat)
    return found


def _ensure_layout(share):
    for name in ('jobs', 'claimed', 'running', 'done', 'cancel', 'workers', 'code', 'dist'):
        (share / name).mkdir(parents=True, exist_ok=True)


def publish_worker_script(share):
    target = share / 'remote_worker.py'
    source = WORKER_SCRIPT.read_bytes()
    try:
        if target.read_bytes() == source:
            return
    except OSError:
        pass
    tmp = target.with_name(f'remote_worker.{os.getpid()}.tmp')
    tmp.write_bytes(source)
    os.replace(tmp, target)


def code_files():
    files = []
    for dirpath, dirnames, filenames in os.walk(DJANGO_DIR):
        dirnames[:] = sorted(d for d in dirnames if d not in CODE_SKIP_DIRS and not d.startswith('.'))
        for name in sorted(filenames):
            if name in CODE_SKIP_FILES or Path(name).suffix not in CODE_SUFFIXES:
                continue
            path = Path(dirpath) / name
            files.append((path.relative_to(DJANGO_DIR).as_posix(), path))
    return files


def code_snapshot(share):
    """지금 작업 트리의 엔진 코드 해시. 공유 폴더에 그 묶음이 없으면 만든다."""
    files = [(f'LumenGG/{rel}', path) for rel, path in code_files()]
    files.append(('dist_driver.py', DIST_DRIVER))  # 나눠 갖기 드라이버(원격 작업자가 이 묶음에서 실행)
    digest = hashlib.sha1()
    contents = []
    for rel, path in files:
        data = path.read_bytes()
        digest.update(rel.encode('utf-8') + b'\0' + hashlib.sha1(data).digest())
        contents.append((rel, data))
    code_hash = digest.hexdigest()[:16]
    target = share / 'code' / f'{code_hash}.zip'
    if not target.exists():
        tmp = target.with_name(f'{code_hash}.{os.getpid()}.tmp')
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for rel, data in contents:
                archive.writestr(rel, data)
        os.replace(tmp, target)
        olds = sorted((share / 'code').glob('*.zip'), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in olds[5:]:
            old.unlink(missing_ok=True)
    return code_hash


# ---------------------------------------------------------------- 작업 하나

class RemoteJob:
    def __init__(self, share, label, bundle_path, first_game, games, total, code_hash):
        self.share = share
        self.id = f'{time.strftime("%Y%m%d-%H%M%S")}-{os.getpid()}'
        self.label = label
        self.data = {'id': self.id, 'label': label, 'first_game': first_game, 'games': games, 'total': total,
                     'code': code_hash, 'created': time.time()}
        shutil.copyfile(bundle_path, share / 'jobs' / f'{self.id}.bundle.json')
        _write_json(share / 'jobs' / f'{self.id}.json', self.data)  # 마지막에 써야 작업자가 묶음 없이 집지 않는다

    def path(self, folder, suffix):
        return self.share / folder / f'{self.id}{suffix}'

    def state(self):
        if self.path('done', '.log').exists():
            return 'done'
        if self.path('done', '.failed').exists() or self.path('done', '.cancelled').exists():
            return 'failed'
        if self.path('jobs', '.json').exists():
            return 'pending'
        if self.path('claimed', '.json').exists():
            return 'claimed'
        return 'lost'

    def withdraw(self):
        """아직 안 집은 작업을 거둔다(rename이라 작업자의 집기와 하나만 성공한다). 거뒀으면 True."""
        try:
            os.rename(self.path('jobs', '.json'), self.path('cancel', '.json'))
            return True
        except OSError:
            return False

    def take_back(self):
        """맡긴 작업을 거둔다. 아직 안 집었으면 옮겨서 막고, 집었으면 취소 표시를 둬 작업자가 멈추게 한다."""
        if not self.withdraw():
            try:
                self.path('cancel', '').write_text('cancel', encoding='utf-8')
                self.cancel_sent = True
            except OSError:
                pass

    def progress(self):
        try:
            text = self.path('running', '.log').read_text(encoding='utf-8', errors='replace')
        except OSError:
            return 0
        return sum(1 for line in text.splitlines() if line.startswith('[') and '판:' in line)

    def result_text(self):
        return self.path('done', '.log').read_text(encoding='utf-8', errors='replace')

    cancel_sent = False

    def cleanup(self):
        """작업 파일을 치운다. 작업자에게 취소를 보냈으면 그 표시는 남긴다(작업자가 보고 멈추도록, sweep이 나중에 치운다)."""
        for folder, suffix in (('jobs', '.json'), ('jobs', '.bundle.json'), ('claimed', '.json'), ('running', '.log'),
                               ('done', '.log'), ('done', '.failed'), ('done', '.cancelled'), ('cancel', ''),
                               ('cancel', '.json')):
            if folder == 'cancel' and suffix == '' and self.cancel_sent:
                continue
            try:
                self.path(folder, suffix).unlink(missing_ok=True)
            except OSError:
                pass


def _say(text):
    print(text, flush=True)


_last_seen = {}


def _worker_alive(share, name):
    """작업자가 살아 있나. 한 번 못 읽은 것으로 끊겼다고 보지 않고, WORKER_ALIVE_SECONDS 동안 안 보일 때만 끊김."""
    if any(beat['name'] == name for beat in workers(share)):
        _last_seen[name] = time.time()
        return True
    seen = _last_seen.setdefault(name, time.time())
    return time.time() - seen <= WORKER_ALIVE_SECONDS


def wait_remote(job, worker_name, pc_redo_seconds, out=_say):
    """작업자 몫을 기다린다. 결과 로그 글 또는 None(PC가 직접 둘 것)."""
    waited_from = time.time()
    last_progress, last_progress_at = -1, time.time()
    while True:
        state = job.state()
        if state == 'done':
            return job.result_text()
        if state in ('failed', 'lost'):
            out(f'원격 작업이 실패했습니다({state}). PC가 그 몫을 둡니다.')
            return None
        if state == 'pending':
            if job.withdraw():
                out('원격 작업자가 작업을 집지 않았습니다. PC가 그 몫을 둡니다.')
                return None
            continue  # 막 집었다 — 기다린다
        # claimed
        if not _worker_alive(job.share, worker_name):
            out('원격 작업자 응답이 끊겼습니다. PC가 그 몫을 둡니다.')
            job.take_back()
            return None
        done = job.progress()
        if done != last_progress:
            last_progress, last_progress_at = done, time.time()
        total = job.data['total']
        elapsed = time.time() - waited_from
        rate = (done / elapsed) if elapsed > 30 and done else None
        remote_left = (total - done) / rate if rate else None
        # 원격이 남은 시간이 PC가 처음부터 다시 두는 시간보다 길면 거둔다(멈춘 채 5분이 지나도).
        if (remote_left and remote_left > pc_redo_seconds * 1.2 and elapsed > 60) or time.time() - last_progress_at > 300:
            out(f'원격 작업이 느립니다({done}/{total}판). PC가 그 몫을 둡니다.')
            job.take_back()
            return None
        time.sleep(3)


def _option(command, name, default=None):
    for index, item in enumerate(command):
        if item == name and index + 1 < len(command):
            return command[index + 1]
        if item.startswith(name + '='):
            return item.split('=', 1)[1]
    return default


def run_split(make_command, log_path, bundle_path, first_game, games, header, cwd, env, out=_say, stream=None):
    """살아 있는 원격 작업자가 있으면 대전 한 건을 나눠 갖기로 둔다(``dist_driver.py``). 없으면 False(PC 혼자 둘 것).

    판을 BATCH_GAMES판 묶음으로 공유 폴더에 놓고 PC와 작업자가 손이 비는 대로 집어 간다. 묶음이 떨어졌는데 남의 판이
    남아 있으면 PC가 그 판도 같이 둔다(먼저 나온 결과를 쓴다). 그래서 어느 쪽이 먼저 끝나도 쉬지 않고, 작업자가
    끊겨도 PC가 마저 끝낸다. ``stream``을 주면 ``log_path``를 열지 않고 그 열린 출력에 쓴다.
    """
    if os.environ.get('AI_RESEARCH_NO_SPLIT'):
        return False
    share = share_dir()
    if share is None:
        return False
    try:
        _ensure_layout(share)
        publish_worker_script(share)
        sweep(share)
        if not [beat for beat in workers(share) if not beat.get('current')]:
            return False
        bundle = _read_json(bundle_path, {})
        pairs = list((bundle.get('pairs') or {}).keys())
        if not pairs:
            return False
        sample = make_command(first_game, games)
        python, settings = sample[0], _option(sample, '--settings', 'LumenGG.ai_research_settings')
        local_workers = _option(sample, '--workers', '10')
        job_id = f'{time.strftime("%Y%m%d-%H%M%S")}-{os.getpid()}'
        job_dir = share / 'dist' / job_id
        (job_dir / 'batches').mkdir(parents=True)
        shutil.copyfile(bundle_path, job_dir / 'bundle.json')
        keys = [(pair, game) for pair in pairs for game in range(first_game, first_game + games)]
        for index in range(0, len(keys), BATCH_GAMES):
            _write_json(job_dir / 'batches' / f'{index // BATCH_GAMES:05d}.json', keys[index:index + BATCH_GAMES])
        _write_json(job_dir / 'job.json', {  # 마지막에 써야 작업자가 묶음이 다 놓인 뒤에 들어온다
            'id': job_id, 'label': Path(log_path).stem, 'pairs': pairs, 'first_game': first_game, 'games': games,
            'total': len(keys), 'batch': BATCH_GAMES, 'code': code_snapshot(share), 'seed': 'audit',
            'created': time.time(),
        })
    except Exception as error:  # 공유 폴더 문제로 대전이 막히면 안 된다
        out(f'원격 분업 준비 실패, PC 혼자 둡니다: {error!r}')
        return False

    command = [python, str(DIST_DRIVER), '--job-dir', str(job_dir), '--name', 'pc', '--workers', str(local_workers),
               '--django-dir', str(DJANGO_DIR), '--settings', settings, '--coordinator']
    child_env = {**env, 'AI_RESEARCH_NO_SPLIT': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'}
    out(f'분산: {len(keys)}판을 {BATCH_GAMES}판 묶음으로 원격 작업자와 나눠 가짐 ({job_id})')
    try:
        with (open(log_path, 'w', encoding='utf-8') if stream is None else _Borrowed(stream)) as fh:
            fh.write(header)
            fh.flush()
            started = time.time()
            subprocess.run(command, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, check=True, env=child_env)
            elapsed = time.time() - started
            mine = _count_lines(job_dir / 'results' / 'pc.jsonl')
            if mine >= 200 and elapsed > 30:
                save_local_rate(mine / elapsed)
    finally:
        try:
            (job_dir / 'finished').write_text('done', encoding='utf-8')  # 실패해도 작업자가 멈추게
            os.rename(job_dir, share / 'dist' / f'_done_{job_id}')
        except OSError:
            pass
    return True


def _count_lines(path):
    try:
        with open(path, 'rb') as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


class _Borrowed:
    """열린 출력을 with 문에서 쓰되 닫지 않는다."""

    def __init__(self, stream):
        self.stream = stream

    def __enter__(self):
        return self.stream

    def __exit__(self, *_exc):
        self.stream.flush()
        return False


def sweep(share, max_age=3600):
    """오래된 찌꺼기(거둔 뒤 남은 파일, 끝난 나눠 갖기 폴더)를 치운다."""
    now = time.time()
    for path in (share / 'dist').glob('*'):
        try:
            age = now - path.stat().st_mtime
        except OSError:
            continue
        if (path.name.startswith('_done_') and age > 600) or age > 6 * 3600:
            shutil.rmtree(path, ignore_errors=True)
    for folder in ('jobs', 'claimed', 'running', 'done', 'cancel'):
        for path in (share / folder).glob('*'):
            try:
                if now - path.stat().st_mtime > max_age:
                    path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- 명령

def cmd_status(_args):
    share = share_dir()
    if share is None:
        print(f'공유 폴더가 설정되지 않았습니다(AI_RESEARCH_SHARE 또는 {CONFIG}).')
        return
    _ensure_layout(share)
    publish_worker_script(share)
    print(f'공유 폴더: {share}')
    print(f'PC 속도(최근): 초당 {local_rate():.2f}판')
    for beat in workers(share, alive_only=False):
        alive = '살아 있음' if beat['age'] <= WORKER_ALIVE_SECONDS else f'{beat["age"]:.0f}초 전 끊김'
        current = beat.get('current')
        doing = f', 작업 {current["label"]} {beat.get("progress") or 0}/{current["total"]}판' if current else ''
        rate = f'초당 {beat["rate"]:.2f}판' if beat.get('rate') else '속도 모름'
        print(f'- {beat["name"]} ({beat.get("host")}): {alive}, {beat.get("python")}, 작업자 {beat.get("workers")}개, {rate}{doing}')
    for folder in ('jobs', 'claimed', 'running', 'done', 'cancel'):
        names = [p.name for p in (share / folder).glob('*')]
        if names:
            print(f'{folder}: {", ".join(sorted(names))}')


def cmd_check(args):
    """같은 판을 PC와 원격 작업자가 각각 두어 결과가 같은지 본다(조합마다 --games판)."""
    share = share_dir()
    if share is None:
        raise SystemExit('공유 폴더가 설정되지 않았습니다.')
    _ensure_layout(share)
    publish_worker_script(share)
    alive = workers(share)
    if not alive:
        raise SystemExit('살아 있는 원격 작업자가 없습니다. iMac에서 remote_worker.py를 먼저 실행하세요.')
    sys.path.insert(0, str(Path(__file__).parent))
    import profile_ab  # noqa: E402  (Django 설정)

    work = ROOT / '.temp' / 'ai-research' / 'remote-check'
    work.mkdir(parents=True, exist_ok=True)
    bundle_path = work / f'check-{args.deck}.json'
    bundle = json.loads(Path(args.bundle or profile_ab.DEFAULT_BUNDLE).read_text(encoding='utf-8'))
    pairs = profile_ab.make_bundle(bundle, args.deck, None, bundle_path)
    job = RemoteJob(share, f'check-{args.deck}', bundle_path, args.first_game, args.games, pairs * args.games,
                    code_snapshot(share))
    print(f'원격에 맡김: {pairs}개 조합 × {args.games}판 (작업 {job.id})', flush=True)
    python, settings = profile_ab.battle_python()
    local_log = work / f'check-{args.deck}-pc.log'
    with open(local_log, 'w', encoding='utf-8') as fh:
        subprocess.run([str(python), 'manage.py', 'audit_simulator_ai', '--bundle', str(bundle_path),
                        '--first-game', str(args.first_game), '--games', str(args.games), '--workers',
                        str(args.workers), '--examples', '0', f'--settings={settings}'],
                       cwd=DJANGO_DIR, stdout=fh, stderr=subprocess.STDOUT, check=True,
                       env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    print('PC 몫 끝, 원격 기다림…', flush=True)
    deadline = time.time() + args.timeout
    while job.state() in ('pending', 'claimed') and time.time() < deadline:
        time.sleep(3)
    state = job.state()
    if state != 'done':
        job.take_back()
        raise SystemExit(f'원격 작업이 끝나지 않았습니다({state}).')
    remote_log = work / f'check-{args.deck}-remote.log'
    remote_log.write_text(job.result_text(), encoding='utf-8')
    job.cleanup()
    pc, remote = profile_ab.results(local_log), profile_ab.results(remote_log)
    same = sum(1 for key in pc if remote.get(key) == pc[key])
    print(f'PC {len(pc)}판, 원격 {len(remote)}판, 결과가 같은 판 {same}')
    diff = [key for key in set(pc) | set(remote) if pc.get(key) != remote.get(key)]
    if diff:
        print('다른 판:', ', '.join(f'{p} {g}판 PC={pc.get((p, g))} 원격={remote.get((p, g))}' for p, g in sorted(diff)[:20]))
        raise SystemExit(1)
    print('모두 같습니다. 이 작업자와 판을 나눠 둘 수 있습니다.')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status', help='작업자·작업 상태')
    check = sub.add_parser('check', help='PC와 원격 작업자가 같은 판을 내는지 확인')
    check.add_argument('--deck', default='37')
    check.add_argument('--games', type=int, default=1)
    check.add_argument('--first-game', type=int, default=0)
    check.add_argument('--workers', type=int, default=4)
    check.add_argument('--bundle')
    check.add_argument('--timeout', type=int, default=1800)
    args = parser.parse_args()
    {'status': cmd_status, 'check': cmd_check}[args.command](args)


if __name__ == '__main__':
    main()
