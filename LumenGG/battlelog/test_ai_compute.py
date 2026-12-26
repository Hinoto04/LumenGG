"""AI 결정 계산을 작업 프로세스로 보내는 경로(ai_compute)와 부하 시 엔진 평가 생략."""

from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from . import ai_compute


class ImmediatePool:
    """submit 즉시 실행해 Future를 돌려주는 테스트용 풀."""

    def __init__(self):
        self.pending_seen = []

    def submit(self, fn, *args):
        self.pending_seen.append(ai_compute.pending_decisions())
        future = Future()
        future.set_result(fn(*args))
        return future


class AIComputeTests(SimpleTestCase):
    def test_in_process_when_the_pool_is_off(self):
        with patch.object(ai_compute, 'compute_decision', return_value='decided') as compute:
            self.assertEqual(ai_compute.choose_ai_decision({'role': 'p2'}), 'decided')

        self.assertTrue(compute.call_args.args[0]['engine_eval'])

    @override_settings(LUMEN_AI_PROCESS_POOL=True, LUMEN_AI_WORKERS=2)
    def test_pool_path_counts_pending_decisions(self):
        pool = ImmediatePool()
        with patch.object(ai_compute, '_get_pool', return_value=pool), \
                patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job['role']):
            self.assertEqual(ai_compute.choose_ai_decision({'role': 'p2'}), 'p2')

        self.assertEqual(pool.pending_seen, [1])
        self.assertEqual(ai_compute.pending_decisions(), 0)

    @override_settings(LUMEN_AI_WORKERS=2, LUMEN_AI_SHED_QUEUE=2)
    def test_engine_evaluation_is_shed_under_load(self):
        with patch.object(ai_compute, '_pending', 4), \
                patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job['engine_eval']):
            self.assertFalse(ai_compute.choose_ai_decision({'role': 'p2'}))
        with patch.object(ai_compute, '_pending', 3), \
                patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job['engine_eval']):
            self.assertTrue(ai_compute.choose_ai_decision({'role': 'p2'}))

    @override_settings(LUMEN_AI_ENGINE_READY_EVAL=False)
    def test_engine_evaluation_can_be_turned_off(self):
        with patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job['engine_eval']):
            self.assertFalse(ai_compute.choose_ai_decision({'role': 'p2'}))

    @override_settings(LUMEN_AI_WORKERS=None)
    def test_default_worker_count_is_half_the_cpus(self):
        with patch('os.cpu_count', return_value=8):
            self.assertEqual(ai_compute.worker_count(), 4)
        with patch('os.cpu_count', return_value=1):
            self.assertEqual(ai_compute.worker_count(), 1)

    def test_table_evaluation_is_the_default_without_engine_cells(self):
        with patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job):
            job = ai_compute.choose_ai_decision({'role': 'p2'})

        self.assertEqual(job['ready_eval'], 'table')
        self.assertFalse(job['table_engine_cells'])

    @override_settings(LUMEN_AI_READY_EVAL='engine', LUMEN_AI_TABLE_ENGINE_CELLS=True)
    def test_ready_evaluation_follows_settings(self):
        with patch.object(ai_compute, 'compute_decision', side_effect=lambda job: job):
            job = ai_compute.choose_ai_decision({'role': 'p2'})

        self.assertEqual(job['ready_eval'], 'engine')
        self.assertTrue(job['table_engine_cells'])


@override_settings(LUMEN_AI_PROCESS_POOL=True, LUMEN_AI_WORKERS=1, LUMEN_AI_PARTS=2)
class SharedLookTests(SimpleTestCase):
    """수읽기 하나를 작업 프로세스 둘이 나눠 계산한다."""

    def compute(self, *, parts, split=True, pending=0):
        calls, pool = [], ImmediatePool()

        def part(job, index, count):
            calls.append((index, count))
            return parts[index]

        def whole(job, tables):
            calls.append(tables)
            return SimpleNamespace(details={'look': {'cols': 6, 'cells': 50, 'sec': 0.0}})

        with patch.object(ai_compute, '_get_pool', return_value=pool), patch('os.cpu_count', return_value=2), patch.object(ai_compute, '_pending', pending), \
                patch.object(ai_compute, 'compute_part', part), patch.object(ai_compute, 'compute_whole', whole), \
                patch.object(ai_compute, 'compute_decision', side_effect=lambda job: calls.append('alone') or SimpleNamespace(details={})):
            return ai_compute.choose_ai_decision({'role': 'p2'}, split=split), calls

    def test_two_shares_are_joined_and_the_time_is_noted(self):
        decision, calls = self.compute(parts=[('table', 'one'), ('table', 'two')])
        self.assertEqual(calls, [(0, 2), (1, 2), ['one', 'two']])
        self.assertEqual(decision.details['look']['workers'], 2)
        self.assertGreaterEqual(decision.details['look']['sec'], 0.0)

    def test_a_decision_without_a_table_needs_no_joining(self):
        decision, calls = self.compute(parts=[('decision', 'pass'), ('decision', 'pass')])
        self.assertEqual((decision, calls), ('pass', [(0, 2), (1, 2)]))

    def test_short_decisions_and_a_busy_server_use_one_worker(self):
        self.assertEqual(self.compute(parts=[], split=False)[1], ['alone'])
        self.assertEqual(self.compute(parts=[], pending=1)[1], ['alone'])          # 다른 대전의 계산이 기다리고 있다

    def test_the_parts_never_outnumber_the_cpus(self):
        with patch('os.cpu_count', return_value=1):
            self.assertEqual(ai_compute.part_count(), 1)
        with patch('os.cpu_count', return_value=8), override_settings(LUMEN_AI_PARTS=None):
            self.assertEqual(ai_compute.part_count(), ai_compute.PARTS)


class RestartingPoolTests(SimpleTestCase):
    """서버 재시작으로 계산이 끊겨도 대전을 수동 모드로 넘기지 않는다(자동 판정 오류 #65·#66)."""

    class BrokenPool:
        def submit(self, fn, job):
            future = Future()
            future.set_exception(BrokenProcessPool('terminated abruptly'))
            return future

    class ClosedPool:
        def submit(self, fn, job):
            raise RuntimeError('cannot schedule new futures after shutdown')

    @override_settings(LUMEN_AI_PROCESS_POOL=True)
    def test_broken_pool_is_replaced_and_retried_once(self):
        broken = self.BrokenPool()
        with patch.object(ai_compute, '_pool', broken), \
                patch.object(ai_compute, 'ProcessPoolExecutor', return_value=ImmediatePool()) as created, \
                patch.object(ai_compute, 'compute_decision', return_value='decided'):
            self.assertEqual(ai_compute.choose_ai_decision({'role': 'p2'}), 'decided')
        created.assert_called_once()
        self.assertEqual(ai_compute.pending_decisions(), 0)

    @override_settings(LUMEN_AI_PROCESS_POOL=True)
    def test_repeated_crash_is_still_reported(self):
        with patch.object(ai_compute, '_pool', None), \
                patch.object(ai_compute, 'ProcessPoolExecutor', side_effect=lambda **_: self.BrokenPool()):
            with self.assertRaises(BrokenProcessPool):
                ai_compute.choose_ai_decision({'role': 'p2'})

    @override_settings(LUMEN_AI_PROCESS_POOL=True)
    def test_closed_pool_means_the_server_is_stopping(self):
        with patch.object(ai_compute, '_pool', self.ClosedPool()):
            with self.assertRaises(ai_compute.AIComputeStopping):
                ai_compute.choose_ai_decision({'role': 'p2'})
