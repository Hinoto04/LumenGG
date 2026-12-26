"""Choose AI moves in worker processes, away from the websocket server.

Choosing a Ready card with engine evaluation runs dozens of battle
simulations. Doing that inside the Daphne process would hold Python's GIL
and slow every other connection, so ``choose_ai_decision`` sends the pure
computation to a process pool. The caller (``automatic_services``) still
writes the command and broadcasts it, so the channel layer and database
stay in the server process.

Settings
- ``LUMEN_AI_PROCESS_POOL`` (default ``True``): use worker processes.
  Tests set it to ``False`` and compute in-process.
- ``LUMEN_AI_WORKERS`` (default: half the CPUs, at least 1): how many AI
  decisions the server takes on at once (``idle``, ``LUMEN_AI_SHED_QUEUE``).
- ``LUMEN_AI_PARTS`` (default 2, never more than the CPUs): how many worker
  processes share the look-ahead table of one Ready, Get or discard
  (``split``) while no other decision is waiting. The pool has
  ``LUMEN_AI_WORKERS`` times this many processes; decisions that are not
  split use one each.
- ``LUMEN_AI_ENGINE_READY_EVAL`` (default ``True``): engine-simulated Ready
  cells. Under load (more queued decisions than ``LUMEN_AI_SHED_QUEUE``
  times the pool size) a decision falls back to base-stat cells.
- ``LUMEN_AI_VALUE_NET`` / ``LUMEN_AI_VALUE_GET_SCALE``: value-net bonus on
  get decisions (see ``game.ai_value.get_bonus_setting``). On by default.
- ``LUMEN_AI_NEURAL`` (default ``True``): decks whose profile turns on
  ``[neural]`` are played by the neural network (``game.neural_ai``).
"""

import multiprocessing
import os
import threading
import time
from concurrent.futures import CancelledError, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from django.conf import settings

from .game.ai_value import get_bonus_setting

SHED_QUEUE_FACTOR = 2
PARTS = 2
_pool = None
_pool_guard = threading.Lock()
_pending = 0
_stopping = False


class AIComputeStopping(Exception):
    """서버가 꺼지는 중이라 계산을 맡길 수 없다. 대전의 고장이 아니므로 다시 접속하면 이어서 둔다."""


def worker_count():
    configured = getattr(settings, 'LUMEN_AI_WORKERS', None)
    if configured:
        return max(1, int(configured))
    return max(1, (os.cpu_count() or 2) // 2)


def part_count():
    """수읽기 하나를 나눠 맡을 작업 프로세스 수.

    라이브 서버에서 레디 하나에 4초를 다 써도 배틀을 가운데값 37칸(아래 10%는 17칸)만 봐서, 다 볼 때보다 레디마다 승률 0.25%p를 잃었다.
    둘이 나누면 0.06%p다(실제 사람 레디 3,000번으로 셈, 2026-12-26).
    """
    configured = getattr(settings, 'LUMEN_AI_PARTS', None)
    return max(1, min(PARTS if configured is None else int(configured), os.cpu_count() or 1))


def _init_worker(settings_module):
    if hasattr(os, 'nice'):
        os.nice(5)          # 두 코어를 다 쓰는 몇 초 동안에도 웹 요청이 먼저다
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', settings_module)
    import django

    django.setup()


def _get_pool():
    # spawn: 리눅스 기본값인 fork로 띄우면 워커가 Daphne 프로세스의 열린 MySQL 소켓을
    # 물려받아 부모와 같은 연결로 동시에 질의하게 되고, 첫 질의부터
    # "Lost connection to MySQL server during query"(2013)로 끊긴다. 새 프로세스로
    # 띄워 워커마다 자기 연결을 쓰게 한다.
    global _pool
    with _pool_guard:
        if _stopping:
            raise AIComputeStopping('server is shutting down')
        if _pool is None:
            _pool = ProcessPoolExecutor(
                max_workers=worker_count() * part_count(),
                mp_context=multiprocessing.get_context('spawn'),
                initializer=_init_worker,
                initargs=(os.environ.get('DJANGO_SETTINGS_MODULE', 'LumenGG.settings'),),
            )
        return _pool


def _discard_pool(pool):
    global _pool
    with _pool_guard:
        if _pool is pool:
            _pool = None


def stop_workers():
    """서버가 꺼진다. 하던 계산을 버리고 작업 프로세스를 바로 끝내며, 새 풀은 만들지 않는다.

    종료 신호 뒤에 재시도가 띄운 워커는 신호를 받은 적이 없어, 두면 계산이 끝날 때까지
    서버가 끝나지 않는다. 기다리던 ``choose_ai_decision``은 ``AIComputeStopping``을 낸다.
    """
    global _pool, _stopping
    with _pool_guard:
        _stopping = True
        pool, _pool = _pool, None
    if pool is None:
        return
    processes = pool._processes  # shutdown()이 풀에서 지우므로 먼저 잡아 둔다.
    # 먼저 닫아야 이 뒤에 들어온 submit이 워커를 새로 띄우지 못한다.
    pool.shutdown(wait=False, cancel_futures=True)
    for process in list((processes or {}).values()):
        process.kill()


def _submit(pool, job, parts):
    """``parts``가 둘 이상이면 수읽기 표를 나눠 만들고, 합쳐서 고른다."""
    if parts < 2:
        return pool.submit(compute_decision, job).result()
    started, tables = time.monotonic(), []
    for share in [pool.submit(compute_part, job, part, parts) for part in range(parts)]:
        kind, found = share.result()
        if kind == 'decision':          # 수읽기가 필요 없는 판단이었다. 나머지 몫도 같은 답이라 기다리지 않는다
            return found
        tables.append(found)
    decision = pool.submit(compute_whole, job, tables).result()
    look = ((decision.details or {}) if decision else {}).get('look')
    if look:
        look.update(sec=round(time.monotonic() - started, 2), workers=parts)
    return decision


def _compute_in_pool(job, parts=1):
    """작업 프로세스에서 계산한다.

    워커가 죽은 풀은 다시 쓸 수 없으므로 버리고 새 풀에서 한 번 더 계산한다. 서버를 재시작하면
    워커가 먼저 종료 신호를 받아 계산이 끊긴다(자동 판정 오류 #65·#66).
    """
    for attempt in range(2):
        pool = _get_pool()
        try:
            return _submit(pool, job, parts)
        except BrokenProcessPool:
            _discard_pool(pool)
            if _stopping:
                raise AIComputeStopping('server is shutting down') from None
            if attempt:
                raise
        except CancelledError as exc:
            raise AIComputeStopping('server is shutting down') from exc
        except RuntimeError as exc:
            message = str(exc)
            if 'cannot schedule new futures' in message or 'interpreter shutdown' in message:
                raise AIComputeStopping(message) from exc
            raise


def pending_decisions():
    return _pending


def idle():
    """지금 맡기면 줄을 서지 않고 바로 계산하는지."""
    return _pending < worker_count()


def _engine_eval_allowed():
    if not getattr(settings, 'LUMEN_AI_ENGINE_READY_EVAL', True):
        return False
    factor = getattr(settings, 'LUMEN_AI_SHED_QUEUE', SHED_QUEUE_FACTOR)
    return _pending < worker_count() * factor


def _worker_ruleset(release_id):
    """Load a released ruleset inside a long-lived worker process.

    Workers query the database only when a release is not cached yet (for
    example right after a new release is published). By then their MySQL
    connection has usually been idle past ``wait_timeout`` and the server has
    dropped it ("Lost connection to MySQL server during query"). Request
    signals that normally recycle connections never run here, so drop the
    connection after use and retry once on a broken one.
    """
    from django.db import connection
    from django.db.utils import InterfaceError, OperationalError

    from .automatic_services import _cached_ruleset

    for attempt in range(2):
        try:
            return _cached_ruleset(release_id)
        except (OperationalError, InterfaceError):
            if attempt:
                raise
        finally:
            connection.close()


def compute_decision(job):
    """Pure computation: build the engine from ``job`` and choose a move.

    The same code runs in the player's browser for some Ready decisions
    (``ai_client``), so it lives in ``game.ai_job`` without Django.
    """
    from .game.ai_job import decide_job

    return decide_job(job, _worker_ruleset(job['release_id']))


def compute_part(job, part, parts):
    """One share of the look-ahead table (``game.ai_job.decide_part``)."""
    from .game.ai_job import decide_part

    return decide_part(job, _worker_ruleset(job['release_id']), part, parts)


def compute_whole(job, tables):
    """The decision from the shares (``game.ai_job.decide_whole``)."""
    from .game.ai_job import decide_whole

    return decide_whole(job, _worker_ruleset(job['release_id']), tables)


def choose_ai_decision(job, *, split=False):
    """Decision for one AI seat; ``job`` holds only plain data.

    Uses the process pool unless ``LUMEN_AI_PROCESS_POOL`` is off. ``split``: the
    caller knows this is a long look-ahead, so several workers may share it when
    nothing else is waiting.
    """
    global _pending
    job = {
        **job,
        'engine_eval': bool(job.get('engine_eval', True)) and _engine_eval_allowed(),
        'ready_eval': job.get('ready_eval') or getattr(settings, 'LUMEN_AI_READY_EVAL', 'table'),
        'table_engine_cells': getattr(settings, 'LUMEN_AI_TABLE_ENGINE_CELLS', False),
        'value_get': get_bonus_setting(),
    }
    if not getattr(settings, 'LUMEN_AI_PROCESS_POOL', True):
        return compute_decision(job)
    with _pool_guard:
        _pending += 1
        parts = part_count() if split and _pending <= worker_count() else 1
    try:
        return _compute_in_pool(job, parts)
    finally:
        with _pool_guard:
            _pending -= 1
