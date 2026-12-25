"""대전 서버(Daphne)가 종료 신호를 받으면 몇 초 안에 끝나게 한다.

파이썬은 끝나기 전에 스레드 풀의 스레드를 모두 기다린다. 그래서 아래 둘 중 하나만 있어도
Daphne가 끝나지 않고, systemd가 90초 뒤 강제로 끝낼 때까지 대전 연결이 끊긴다.

- 일하던 웹소켓 핸들러: 동기 컨슈머는 스레드에서 돌고 ``send_json``·``group_send``는 이벤트
  루프에 맡긴 뒤 답을 기다린다. Daphne는 접속만 취소하고 루프를 멈추므로, 그 뒤에 보내려는
  스레드는 오지 않을 답을 영원히 기다린다. ``FinishHandlerMixin``이 도는 핸들러를 적어 두고
  ``begin_shutdown``이 모두 끝날 때까지 루프를 붙잡아 둔다. (접속마다 기다려서는 안 된다.
  Daphne는 접속 하나만 먼저 취소돼도 나머지를 기다리지 않고 루프를 멈춘다.)
- AI 작업 프로세스: 계산이 끝나야 풀이 닫힌다. ``ai_compute.stop_workers``가 바로 끝낸다.

그래도 ``FORCE_EXIT_SECONDS`` 안에 끝나지 않으면 스레드가 멈춘 곳을 기록하고 끝낸다.
"""

import asyncio
import faulthandler
import logging
import os
import sys
import threading

from channels.exceptions import StopConsumer

from . import ai_compute

HANDLER_SECONDS = 5
FORCE_EXIT_SECONDS = 10

logger = logging.getLogger(__name__)


# 이벤트 루프 스레드에서만 만진다.
_running = set()
_stopping = False


class FinishHandlerMixin:
    """핸들러가 도는 동안을 적어 두어 서버가 끝나기 전에 기다리게 한다. 동기 컨슈머의 맨 앞에 둔다."""

    async def dispatch(self, message):
        if _stopping:
            raise StopConsumer()
        handling = asyncio.ensure_future(super().dispatch(message))
        _running.add(handling)
        handling.add_done_callback(_running.discard)
        # 접속이 취소돼도 스레드는 멈출 수 없다. 끝까지 돌게 두고 기록에 남긴다.
        await asyncio.shield(handling)


def _force_exit():
    logger.error('종료 신호 뒤 %s초가 지나도 끝나지 않아 강제로 끝냅니다.', FORCE_EXIT_SECONDS)
    try:
        faulthandler.dump_traceback(all_threads=True)
        sys.stdout.flush()
    finally:
        os._exit(1)


def begin_shutdown():
    """접속을 끊기 전에 불린다. 돌려준 Deferred가 끝날 때까지 이벤트 루프는 계속 돈다."""
    global _stopping
    _stopping = True
    timer = threading.Timer(FORCE_EXIT_SECONDS, _force_exit)
    timer.daemon = True
    timer.start()
    ai_compute.stop_workers()
    if not _running:
        return None
    from twisted.internet.defer import Deferred

    return Deferred.fromFuture(asyncio.ensure_future(asyncio.wait(set(_running), timeout=HANDLER_SECONDS)))


def install():
    """Daphne 안에서만 종료 처리를 건다. 다른 ASGI 서버에서는 아무것도 하지 않는다."""
    if 'daphne.server' not in sys.modules:
        return
    from twisted.internet import reactor

    reactor.addSystemEventTrigger('before', 'shutdown', begin_shutdown)
