"""대전 한 건을 여러 기계가 나눠 갖기(작업 훔치기) — PC(조정자)와 원격 작업자(iMac 등)가 함께 쓴다.

작업 폴더(공유 폴더의 ``dist/<id>/``)에 판을 작은 묶음(``batches/*.json``)으로 놓고, 각 기계가 손이 비는 대로
묶음을 집어(rename) 둔다. 빠른 쪽이 자연히 더 많이 둔다. 결과는 ``results/<이름>.jsonl``에 판마다 한 줄.

- 조정자(``--coordinator``, PC): 자기 몫을 두면서 모든 결과를 모아 대전 로그 형식(``[n/N] 조합 판: 승자 (초)``)으로
  표준 출력에 쓴다. 집을 묶음이 없는데 남의 판이 아직 안 끝났으면 그 판도 같이 둔다(먼저 나온 결과를 쓴다 —
  같은 묶음·판 번호·시드면 결과가 같다). 그래서 원격이 느리거나 꺼져도 PC가 마저 끝낸다. 다 모이면 ``finished``를 둔다.
- 원격(기본): 묶음을 집어 두고, 묶음이 떨어지거나 ``finished``가 보이면 끝낸다.

작업 폴더 구성: ``job.json``(라벨·판 수·코드 해시), ``bundle.json``, ``batches/``, ``claimed/``, ``results/``, ``finished``.
"""

import argparse
import json
import os
import socket
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

if os.environ.get('DIST_DJANGO_DIR'):  # 작업 프로세스(spawn)도 같은 경로로 엔진을 불러온다
    sys.path.insert(0, os.environ['DIST_DJANGO_DIR'])


def _init(bundle_path):
    from battlelog.game.ai_audit import init_worker

    init_worker(bundle_path)


def _play(job):
    from battlelog.game.ai_audit import play_job

    result = play_job(job)
    return {'pair': result['pair'], 'game': result['game'], 'winner': result['winner'], 'reason': result['reason']}


class Board:
    def __init__(self, path, name):
        self.path = Path(path)
        self.name = name
        self.job = json.loads((self.path / 'job.json').read_text(encoding='utf-8'))
        (self.path / 'results').mkdir(exist_ok=True)
        (self.path / 'claimed').mkdir(exist_ok=True)
        self.out = open(self.path / 'results' / f'{name}.jsonl', 'a', encoding='utf-8')
        self.offsets = {}
        self.results = {}

    def claim(self):
        for batch in sorted((self.path / 'batches').glob('*.json')):
            target = self.path / 'claimed' / f'{batch.stem}__{self.name}.json'
            try:
                os.rename(batch, target)
            except OSError:
                continue
            try:
                return [tuple(item) for item in json.loads(target.read_text(encoding='utf-8'))]
            except (OSError, ValueError):
                continue
        return None

    def record(self, result):
        self.out.write(json.dumps({**result, 'host': self.name}, ensure_ascii=False) + '\n')
        self.out.flush()

    def collect(self):
        """모든 기계의 새 결과(완성된 줄만)를 읽는다. 처음 보는 (조합, 판)만 돌려준다."""
        fresh = []
        for path in sorted((self.path / 'results').glob('*.jsonl')):
            try:
                with open(path, 'rb') as fh:
                    fh.seek(self.offsets.get(path.name, 0))
                    data = fh.read()
            except OSError:
                continue
            end = data.rfind(b'\n') + 1
            self.offsets[path.name] = self.offsets.get(path.name, 0) + end
            for raw in data[:end].splitlines():
                try:
                    item = json.loads(raw.decode('utf-8'))
                except ValueError:
                    continue
                key = (item['pair'], item['game'])
                if key not in self.results:
                    self.results[key] = item
                    fresh.append(item)
        return fresh

    def finished(self):
        return (self.path / 'finished').exists()


def all_keys(job):
    return [(pair, game) for pair in job['pairs'] for game in range(job['first_game'], job['first_game'] + job['games'])]


def kill_pool(pool):
    for process in list(getattr(pool, '_processes', {}).values()):
        try:
            process.kill()
        except Exception:
            pass
    pool.shutdown(wait=False, cancel_futures=True)


def run(args):
    board = Board(args.job_dir, args.name)
    job = board.job
    seed = job.get('seed', 'audit')
    keys = all_keys(job)
    total = len(keys)
    coordinator = args.coordinator
    started = time.monotonic()
    os.environ['DIST_DJANGO_DIR'] = str(Path(args.django_dir).resolve())
    sys.path.insert(0, os.environ['DIST_DJANGO_DIR'])
    os.environ['DJANGO_SETTINGS_MODULE'] = args.settings
    pool = ProcessPoolExecutor(max_workers=args.workers, initializer=_init, initargs=(str(board.path / 'bundle.json'),))
    pending = {}  # future -> key
    written = 0
    mine = 0
    no_more_batches = False
    if coordinator:
        print(f'분산: 판을 {job["batch"]}판 묶음으로 나눠 가짐(이 PC {args.name}, 작업자 {args.workers}개)', flush=True)
        print(f'{total}판을 프로세스 {args.workers}개로 둡니다.', flush=True)
    try:
        while True:
            if board.finished() and not coordinator:
                break
            # 손이 비는 만큼 묶음을 집는다(작업자 수 + 2판까지만 미리 받아 끝물에 남의 몫을 덜 잡아 둔다).
            while not no_more_batches and len(pending) < args.workers + 2:
                batch = board.claim()
                if batch is None:
                    no_more_batches = True
                    break
                for pair, game in batch:
                    pending[pool.submit(_play, (pair, game, seed))] = (pair, game)
            if coordinator:
                for item in board.collect():
                    written += 1
                    outcome = item['winner'] or item['reason']
                    print(f'[{written}/{total}] {item["pair"]} {item["game"]}판: {outcome} '
                          f'({time.monotonic() - started:.0f}초)', flush=True)
                if written >= total:
                    break
                if no_more_batches and len(pending) < args.workers:
                    # 남의 몫 중 아직 결과가 없는 판을 같이 둔다(먼저 나온 결과를 쓴다).
                    running = set(pending.values())
                    for key in keys:
                        if len(pending) >= args.workers:
                            break
                        if key not in board.results and key not in running:
                            pending[pool.submit(_play, (key[0], key[1], seed))] = key
                            running.add(key)
            elif no_more_batches and not pending:
                break
            if not pending:
                time.sleep(0.5)
                continue
            done, _ = wait(list(pending), timeout=1.0, return_when=FIRST_COMPLETED)
            for future in done:
                key = pending.pop(future)
                try:
                    result = future.result()
                except Exception as exc:  # 작업 프로세스가 죽은 경우 등
                    result = {'pair': key[0], 'game': key[1], 'winner': None,
                              'reason': f'engine_error: {type(exc).__name__}: {exc}'}
                if coordinator and key in board.results:
                    continue  # 남이 먼저 끝낸 판
                board.record(result)
                mine += 1
        if coordinator:
            (board.path / 'finished').write_text('done', encoding='utf-8')
            hosts = {}
            for item in board.results.values():
                hosts[item.get('host')] = hosts.get(item.get('host'), 0) + 1
            elapsed = time.monotonic() - started
            print('분산 결과: ' + ', '.join(f'{host} {count}판' for host, count in sorted(hosts.items())), flush=True)
            print(f'\n걸린 시간 {elapsed:.0f}초 (판당 {elapsed / max(1, total):.1f}초)', flush=True)
    finally:
        kill_pool(pool)
        board.out.close()


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--job-dir', required=True)
    parser.add_argument('--name', default=socket.gethostname().split('.')[0].lower())
    parser.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument('--django-dir', required=True, help='manage.py가 있는 폴더')
    parser.add_argument('--settings', default='LumenGG.ai_research_settings')
    parser.add_argument('--coordinator', action='store_true')
    run(parser.parse_args())


if __name__ == '__main__':
    main()
