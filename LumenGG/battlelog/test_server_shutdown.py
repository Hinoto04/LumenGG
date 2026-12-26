"""Daphne가 종료 신호를 받으면 몇 초 안에 끝나는지(server_shutdown, ai_compute.stop_workers)."""

import asyncio
import os
import tempfile
import threading
import time
from unittest.mock import Mock, patch

from asgiref.sync import async_to_sync
from channels.generic.websocket import JsonWebsocketConsumer
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, override_settings

from mobile_api.consumers import MobileCalculatorConsumer

from . import ai_compute, consumers, server_shutdown
from .consumers import ThreadPoolDispatchMixin
from .server_shutdown import FinishHandlerMixin


def _compute_forever(job):
    """작업 프로세스에서 도는 오래 걸리는 계산. 시작했다고 파일로 알린다."""
    with open(job['started'], 'a', encoding='utf-8') as file:
        file.write(f'{os.getpid()}\n')
    time.sleep(60)


class FinishHandlerTests(SimpleTestCase):
    def setUp(self):
        for target, name, value in (
            (server_shutdown, '_stopping', False), (server_shutdown, '_running', set()),
            (server_shutdown.threading, 'Timer', Mock()), (ai_compute, 'stop_workers', Mock()),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def stop_during_handler(self, *, release_after):
        """접속 둘 중 하나의 핸들러가 도는 중에 서버를 끈다. (핸들러가 끝까지 갔는지, 걸린 시간)을 돌려준다."""
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        class SlowConsumer(FinishHandlerMixin, ThreadPoolDispatchMixin, JsonWebsocketConsumer):
            def receive_json(self, content, **kwargs):
                started.set()
                release.wait(10)
                self.send_json({'late': True})  # 루프가 멈춰 있으면 여기서 영원히 기다린다.
                finished.set()

        async def scenario():
            idle, busy = (WebsocketCommunicator(SlowConsumer.as_asgi(), '/') for _ in range(2))
            await idle.connect()
            await busy.connect()
            await busy.send_json_to({})
            while not started.is_set():
                await asyncio.sleep(0.01)
            asyncio.get_running_loop().call_later(release_after, release.set)
            began = time.monotonic()
            waiting = server_shutdown.begin_shutdown()
            for communicator in (idle, busy):
                communicator.future.cancel()  # Daphne의 kill_all_applications가 하는 일
            await waiting.asFuture(asyncio.get_running_loop())
            spent, done = time.monotonic() - began, finished.is_set()
            release.set()
            while not finished.is_set():  # 시간이 다 된 경우에도 스레드를 남기지 않는다.
                await asyncio.sleep(0.01)
            return done, spent

        return async_to_sync(scenario)()

    def test_server_waits_for_the_running_handler(self):
        done, _spent = self.stop_during_handler(release_after=0.3)
        self.assertTrue(done)

    def test_wait_for_the_handler_is_bounded(self):
        with patch.object(server_shutdown, 'HANDLER_SECONDS', 0.2):
            done, spent = self.stop_during_handler(release_after=5)
        self.assertFalse(done)
        self.assertLess(spent, 3)

    def test_no_handler_starts_after_shutdown_begins(self):
        connected = Mock()

        class Consumer(FinishHandlerMixin, JsonWebsocketConsumer):
            def connect(self):
                connected()

        async def scenario():
            self.assertIsNone(server_shutdown.begin_shutdown())
            communicator = WebsocketCommunicator(Consumer.as_asgi(), '/')
            await communicator.send_input({'type': 'websocket.connect'})
            await communicator.wait(1)

        async_to_sync(scenario)()
        connected.assert_not_called()

    def test_every_sync_consumer_finishes_its_handler_first(self):
        for consumer in (
            consumers.BattleSessionConsumer, consumers.TournamentBattleStateConsumer,
            consumers.LumenSimulatorConsumer, MobileCalculatorConsumer,
        ):
            with self.subTest(consumer=consumer.__name__):
                self.assertIs(consumer.dispatch, FinishHandlerMixin.dispatch)


class StopWorkersTests(SimpleTestCase):
    def setUp(self):
        for name, value in (('_pool', None), ('_stopping', False)):
            patcher = patch.object(ai_compute, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @override_settings(LUMEN_AI_PROCESS_POOL=True, LUMEN_AI_WORKERS=1, LUMEN_AI_PARTS=1)
    def test_running_and_queued_decisions_stop_without_a_new_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            started = os.path.join(directory, 'started')
            results = []

            def decide():
                try:
                    results.append(ai_compute.choose_ai_decision({'started': started}))
                except Exception as exc:  # noqa: BLE001 - 어떤 오류로 끝났는지 아래에서 확인한다
                    results.append(exc)

            with patch.object(ai_compute, 'compute_decision', _compute_forever):
                threads = [threading.Thread(target=decide, daemon=True) for _ in range(4)]
                for thread in threads:
                    thread.start()
                deadline = time.monotonic() + 40
                while not os.path.exists(started) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(os.path.exists(started), '작업 프로세스가 시작되지 않았습니다.')
                pool = ai_compute._pool
                manager = pool._executor_manager_thread
                ai_compute.stop_workers()
                for thread in [*threads, manager]:
                    thread.join(10)
                    self.assertFalse(thread.is_alive())
            with open(started, encoding='utf-8') as file:
                self.assertEqual(len(file.readlines()), 1)
        self.assertEqual([type(result) for result in results], [ai_compute.AIComputeStopping] * 4)
        self.assertIsNone(ai_compute._pool)

    @override_settings(LUMEN_AI_PROCESS_POOL=True)
    def test_no_pool_is_created_after_stopping(self):
        ai_compute.stop_workers()
        with patch.object(ai_compute, 'ProcessPoolExecutor') as created:
            with self.assertRaises(ai_compute.AIComputeStopping):
                ai_compute.choose_ai_decision({'role': 'p2'})
        created.assert_not_called()


class ShutdownHookTests(SimpleTestCase):
    def test_hook_is_only_installed_inside_daphne(self):
        reactor = Mock()
        with patch.dict('sys.modules', {'daphne.server': Mock(), 'twisted.internet': Mock(reactor=reactor)}):
            server_shutdown.install()
        reactor.addSystemEventTrigger.assert_called_once_with('before', 'shutdown', server_shutdown.begin_shutdown)

    def test_shutdown_stops_workers_and_arms_the_forced_exit(self):
        with patch.object(server_shutdown, '_stopping', False), \
                patch.object(server_shutdown.threading, 'Timer') as timer, \
                patch.object(server_shutdown.ai_compute, 'stop_workers') as stop:
            server_shutdown.begin_shutdown()
        timer.assert_called_once_with(server_shutdown.FORCE_EXIT_SECONDS, server_shutdown._force_exit)
        self.assertTrue(timer.return_value.daemon)
        timer.return_value.start.assert_called_once_with()
        stop.assert_called_once_with()
