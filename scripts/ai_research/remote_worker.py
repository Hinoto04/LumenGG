"""대전 비교 원격 작업자(iMac 등). 공유 폴더의 대전 몫을 집어 두고 결과 로그를 돌려준다.

표준 라이브러리만 쓴다. PC의 ``profile_ab.py``가 이 파일을 공유 폴더에 최신으로 복사해 두므로 거기서 바로 실행한다.

    ~/lumen-worker/pypy-venv/bin/python /Volumes/LumenShare/remote_worker.py --name imac --workers 5

- 대전은 ``--python``(기본: 이 스크립트를 돌리는 Python)으로 ``manage.py audit_simulator_ai``를 돌린다.
- 엔진 코드는 PC가 공유 폴더에 넣은 코드 묶음(``code/<해시>.zip``)을 ``--cache``에 풀어 쓴다. git이 필요 없다.
- 공유 폴더 구성과 규약은 ``scripts/ai_research/remote_share.py`` 참고. 이 파일이 바뀌면 쉬는 동안 스스로 다시 시작한다.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import traceback
import zipfile
from pathlib import Path

HEARTBEAT_SECONDS = 5
SECRET_STUB = (
    "# 원격 작업자용 가짜 값(대전에는 DB·메일이 필요 없다)\n"
    "SECRET_KEY = 'remote-worker-not-secret'\n"
    "DATABASES = {}\n"
    "EMAIL_USER = ''\n"
    "EMAIL_PASSWORD = ''\n"
)


def write_json(path, data):
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, path)


def copy_atomic(source, target):
    tmp = target.with_name(target.name + f'.{os.getpid()}.tmp')
    shutil.copyfile(source, tmp)
    os.replace(tmp, target)


def file_digest(path):
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


class Worker:
    def __init__(self, args):
        self.share = Path(args.share).expanduser()
        self.name = args.name
        self.python = args.python or sys.executable
        self.workers = args.workers
        self.cache = Path(args.cache).expanduser()
        self.cache.mkdir(parents=True, exist_ok=True)
        self.rate = None  # 판/초(최근 작업)
        self.current = None
        self.progress = None
        self.started = time.time()
        self.script = Path(__file__).resolve()
        self.script_digest = file_digest(self.script)
        self.last_beat = 0
        self.joined = set()
        for name in ('jobs', 'claimed', 'running', 'done', 'cancel', 'workers', 'code', 'dist'):
            (self.share / name).mkdir(parents=True, exist_ok=True)
        state = self.cache / 'state.json'
        if state.exists():
            try:
                self.rate = json.loads(state.read_text(encoding='utf-8')).get('rate')
            except (OSError, ValueError):
                pass

    def log(self, text):
        print(f'[{time.strftime("%H:%M:%S")}] {text}', flush=True)

    def beat(self, force=False):
        if not force and time.time() - self.last_beat < HEARTBEAT_SECONDS:
            return
        self.last_beat = time.time()
        write_json(self.share / 'workers' / f'{self.name}.json', {
            'name': self.name, 'host': socket.gethostname(), 'time': time.time(), 'started': self.started,
            'cpus': os.cpu_count(), 'workers': self.workers, 'rate': self.rate,
            'python': f'{platform.python_implementation()} {platform.python_version()}',
            'engine_python': self.python, 'current': self.current, 'progress': self.progress,
        })

    def code_dir(self, digest):
        target = self.cache / 'code' / digest
        if (target / '.ready').exists():
            return target
        zip_path = self.share / 'code' / f'{digest}.zip'
        self.log(f'코드 묶음 풀기: {digest[:10]}')
        tmp = self.cache / 'code' / f'{digest}.{os.getpid()}.tmp'
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(tmp)
        (tmp / 'LumenGG' / 'SECRET_KEYS.py').write_text(SECRET_STUB, encoding='utf-8')
        (tmp / '.ready').write_text('ok', encoding='utf-8')
        shutil.rmtree(target, ignore_errors=True)
        os.replace(tmp, target)
        # 오래된 코드는 최근 3개만 남긴다.
        olds = sorted((p for p in (self.cache / 'code').iterdir() if p.is_dir() and (p / '.ready').exists()),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        for old in olds[3:]:
            shutil.rmtree(old, ignore_errors=True)
        return target

    def claim(self):
        for job_file in sorted((self.share / 'jobs').glob('*.json')):
            if job_file.name.endswith('.bundle.json'):
                continue
            claimed = self.share / 'claimed' / job_file.name
            try:
                os.rename(job_file, claimed)  # 원자적: PC의 거둬 가기(jobs → cancel)와 하나만 성공한다
            except OSError:
                continue  # PC가 거둬 갔거나 다른 작업자가 먼저 집었다
            try:
                return json.loads(claimed.read_text(encoding='utf-8')), claimed
            except (OSError, ValueError):
                continue
        return None, None

    def run_job(self, job, claimed):
        job_id = job['id']
        self.current = {'id': job_id, 'label': job['label'], 'first_game': job['first_game'], 'games': job['games'],
                        'total': job['total'], 'claimed': time.time()}
        self.progress = 0
        self.beat(force=True)
        self.log(f'작업: {job["label"]} 판 {job["first_game"]}~{job["first_game"] + job["games"] - 1} ({job["total"]}판)')
        running = self.share / 'running' / f'{job_id}.log'
        work = self.cache / 'jobs'
        work.mkdir(exist_ok=True)
        local_log = work / f'{job_id}.log'
        try:
            code = self.code_dir(job['code'])
            bundle = work / f'{job_id}.bundle.json'
            shutil.copyfile(self.share / 'jobs' / f'{job_id}.bundle.json', bundle)
            command = [
                self.python, 'manage.py', 'audit_simulator_ai', '--bundle', str(bundle),
                '--first-game', str(job['first_game']), '--games', str(job['games']), '--workers', str(self.workers),
                '--examples', '0', '--settings=LumenGG.ai_research_settings',
            ]
            env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1', 'AI_RESEARCH_PYTHON': 'cpython', 'AI_RESEARCH_NO_SPLIT': '1',
                   'DJANGO_SETTINGS_MODULE': 'LumenGG.ai_research_settings'}
            env.pop('LUMENGG_TEST_SQLITE_PATH', None)
            started = time.time()
            with open(local_log, 'w', encoding='utf-8') as fh:
                fh.write(f'대전 Python: {self.python} ({self.name})\n')
                fh.flush()
                proc = subprocess.Popen(command, cwd=code / 'LumenGG', stdout=fh, stderr=subprocess.STDOUT, env=env)
                cancelled = False
                last_copy = 0
                while proc.poll() is None:
                    time.sleep(1)
                    if (self.share / 'cancel' / job_id).exists():
                        proc.kill()
                        cancelled = True
                        break
                    if time.time() - last_copy >= HEARTBEAT_SECONDS:
                        last_copy = time.time()
                        fh.flush()
                        self.progress = count_games(local_log)
                        copy_atomic(local_log, running)
                        self.beat(force=True)
                proc.wait()
            elapsed = time.time() - started
            if cancelled:
                self.log('PC가 작업을 거둬 갔습니다.')
                (self.share / 'done' / f'{job_id}.cancelled').write_text('cancelled', encoding='utf-8')
                return
            games = count_games(local_log)
            if proc.returncode == 0:
                copy_atomic(local_log, self.share / 'done' / f'{job_id}.log')
                if games and elapsed > 0:
                    self.rate = games / elapsed
                    write_json(self.cache / 'state.json', {'rate': self.rate})
                self.log(f'끝: {games}판 {elapsed:.0f}초 (초당 {games / max(elapsed, 1):.2f}판)')
            else:
                tail = local_log.read_text(encoding='utf-8', errors='replace')[-4000:]
                (self.share / 'done' / f'{job_id}.failed').write_text(tail, encoding='utf-8')
                self.log(f'실패(종료 코드 {proc.returncode})')
        except Exception:
            text = traceback.format_exc()
            self.log(text)
            try:
                (self.share / 'done' / f'{job_id}.failed').write_text(text, encoding='utf-8')
            except OSError:
                pass
        finally:
            for path in (running, work / f'{job_id}.bundle.json'):
                try:
                    path.unlink()
                except OSError:
                    pass
            self.current = None
            self.progress = None
            self.beat(force=True)

    def open_dist_job(self):
        """함께 둘 나눠 갖기 작업(dist/<id>/job.json, 아직 안 끝나고 안 들어간 것)."""
        for job_file in sorted((self.share / 'dist').glob('*/job.json')):
            job_dir = job_file.parent
            if job_dir.name.startswith('_') or job_dir.name in self.joined or (job_dir / 'finished').exists():
                continue
            if not any((job_dir / 'batches').glob('*.json')):
                continue
            try:
                return job_dir, json.loads(job_file.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
        return None, None

    def run_dist(self, job_dir, job):
        self.joined.add(job_dir.name)
        self.current = {'id': job['id'], 'label': job['label'], 'total': job['total'], 'claimed': time.time(),
                        'mode': 'dist'}
        self.progress = 0
        self.beat(force=True)
        self.log(f'나눠 갖기 참여: {job["label"]} ({job["total"]}판)')
        mine_file = job_dir / 'results' / f'{self.name}.jsonl'
        started = time.time()
        try:
            code = self.code_dir(job['code'])
            command = [self.python, str(code / 'dist_driver.py'), '--job-dir', str(job_dir), '--name', self.name,
                       '--workers', str(self.workers), '--django-dir', str(code / 'LumenGG'),
                       '--settings', 'LumenGG.ai_research_settings']
            env = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1', 'AI_RESEARCH_NO_SPLIT': '1'}
            env.pop('LUMENGG_TEST_SQLITE_PATH', None)
            log_path = self.cache / 'dist.log'
            with open(log_path, 'w', encoding='utf-8') as fh:
                proc = subprocess.Popen(command, cwd=code / 'LumenGG', stdout=fh, stderr=subprocess.STDOUT, env=env)
                while proc.poll() is None:
                    time.sleep(1)
                    self.progress = count_lines(mine_file)
                    self.beat()
                proc.wait()
            mine = count_lines(mine_file)
            elapsed = time.time() - started
            if proc.returncode:
                tail = log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
                self.log(f'나눠 갖기 실패(종료 코드 {proc.returncode}):\n{tail}')
            elif mine >= 40 and elapsed > 30:
                self.rate = mine / elapsed
                write_json(self.cache / 'state.json', {'rate': self.rate})
            self.log(f'나눠 갖기 끝: 내가 둔 판 {mine}, {elapsed:.0f}초')
        except Exception:
            self.log(traceback.format_exc())
        finally:
            self.current = None
            self.progress = None
            self.beat(force=True)

    def updated(self):
        return file_digest(self.script) not in (None, self.script_digest)

    def loop(self):
        self.log(f'작업자 {self.name}: 공유 폴더 {self.share}, 대전 Python {self.python}, 작업자 {self.workers}개')
        while True:
            try:
                self.beat()
                if self.updated():
                    self.log('작업자 스크립트가 바뀌어 다시 시작합니다.')
                    os.execv(sys.executable, [sys.executable, str(self.script), *sys.argv[1:]])
                job_dir, dist_job = self.open_dist_job()
                if job_dir:
                    self.run_dist(job_dir, dist_job)
                    continue
                job, claimed = self.claim()
                if job:
                    self.run_job(job, claimed)
                    continue
            except OSError as error:  # 공유 폴더가 잠시 끊겨도 계속 돈다
                self.log(f'공유 폴더 오류: {error}')
                time.sleep(10)
            time.sleep(2)


def count_lines(path):
    try:
        with open(path, 'rb') as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def count_games(path):
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return 0
    return sum(1 for line in text.splitlines() if line.startswith('[') and '판:' in line)


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--share', default=str(Path(__file__).resolve().parent), help='공유 폴더(기본: 이 파일이 있는 폴더)')
    parser.add_argument('--name', default=socket.gethostname().split('.')[0].lower())
    parser.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 2), help='대전 프로세스 수')
    parser.add_argument('--python', help='대전을 돌릴 Python(기본: 이 스크립트를 돌리는 Python)')
    parser.add_argument('--cache', default='~/lumen-worker/cache', help='코드 묶음을 풀어 둘 로컬 폴더')
    Worker(parser.parse_args()).loop()


if __name__ == '__main__':
    main()
