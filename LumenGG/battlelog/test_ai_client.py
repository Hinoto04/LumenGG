"""AI의 레디 판단을 플레이어 브라우저에 맡기는 경로(ai_client, ai_client_files, game.ai_job). docs/CLIENT_AI.md"""

import ast
import asyncio
import io
import json
import subprocess
import sys
import tempfile
import threading
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

from asgiref.sync import async_to_sync, sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from . import ai_client, ai_client_files, automatic_services
from . import test_automatic_engine as engine_tests
from .ai_compute import choose_ai_decision
from .game import ai_job, neural_ai
from .game.neural.play_ai import ready_lookahead
from .game.ai_difficulty import HARD_NEURAL
from .models import LumenSimulatorSession
from .play_start import start_session
from .routing import websocket_urlpatterns
from .simulator_services import serialize_simulator_session
from .test_neural_ai import ready_engine

GAME = 'battlelog.game'


def ready_job(engine, role='p1'):
    return {
        'state': json.loads(json.dumps(engine.state)), 'version': engine.version, 'now': engine.now.isoformat(),
        'engine_seed': 'client-test', 'role': role, 'weights': None, 'profile': None, 'seed': 'client-test',
        'engine_eval': True, 'difficulty': {'level': 'hard', 'strength': 1.0},
    }


class ClientFileTests(SimpleTestCase):
    def test_every_module_the_ai_imports_is_in_the_bundle(self):
        """함수 안에서 나중에 import하는 모듈까지 따라간다. 빠지면 그 판단이 나올 때 브라우저에서만 실패한다."""
        folder = ai_client_files.GAME_DIR.parents[1]
        found, waiting = set(), [f'{GAME}.ai_job']
        while waiting:
            name = waiting.pop()
            path = folder.joinpath(*name.split('.'))
            path = path.with_suffix('.py') if path.with_suffix('.py').is_file() else path / '__init__.py'
            if name in found or not path.is_file():
                continue
            found.add(name)
            package = name if path.name == '__init__.py' else name.rpartition('.')[0]
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    waiting += [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    base = package.split('.')[:len(package.split('.')) - node.level + 1] if node.level else []
                    base = '.'.join([*base, *([node.module] if node.module else [])])
                    waiting += [base, *(f'{base}.{alias.name}' for alias in node.names)]
        needed = {
            f'{name[len(GAME) + 1:]}.py' for name in found
            if name.startswith(f'{GAME}.') and not name.startswith(f'{GAME}.neural.') and name != f'{GAME}.neural'
        }

        self.assertIn('ai_positions.py', needed)
        self.assertEqual(needed - set(ai_client_files.GAME_FILES), set())

    def test_the_bundle_decides_like_the_server_without_django(self):
        engine = ready_engine()
        job = ready_job(engine)
        expected = ai_job.decide_job(json.loads(json.dumps(job)), engine.ruleset)
        with tempfile.TemporaryDirectory() as folder:
            for _digest, data in (ai_client_files.engine_file(), ai_client_files.model_file(ai_job.neural_options(job['difficulty'])['model'])):
                zipfile.ZipFile(io.BytesIO(data)).extractall(folder)
            Path(folder, 'ruleset.bin').write_bytes(zlib.compress(json.dumps(engine.ruleset).encode()))
            Path(folder, 'job.txt').write_text(ai_job.pack(job), encoding='ascii')
            Path(folder, 'run.py').write_text(
                'import sys\n'
                'class NoDjango:\n'
                '    def find_spec(self, name, path=None, target=None):\n'
                '        if name.split(".")[0] == "django": raise ModuleNotFoundError(name)\n'
                'sys.meta_path.insert(0, NoDjango())\n'
                'from battlelog.game import ai_job\n'
                'ai_job.load_ruleset("release", "ruleset.bin")\n'
                f'ai_job.warm_up({json.dumps(json.dumps(ai_job.neural_options(job["difficulty"])))})\n'
                'from battlelog.game import neural_ai\n'
                'assert len(neural_ai._agents) == 1\n'
                'print(ai_job.run_packed("release", open("job.txt").read()))\n'
                'assert len(neural_ai._agents) == 1, "판단이 미리 읽은 신경망을 쓰지 않았다"\n',
                encoding='utf-8',
            )
            result = subprocess.run([sys.executable, 'run.py'], cwd=folder, capture_output=True, text=True, timeout=120)

        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertEqual((answer['action_id'], answer['type']), (expected.action['action_id'], 'ready_card'))
        self.assertEqual(answer['thought'], json.loads(json.dumps(expected.thought)))      # 리플레이에 남길 확률도 같다

    def test_workers_that_share_the_table_choose_like_one(self):
        """코어가 넉넉한 브라우저는 워커 여럿이 표를 나눠 만들고, 하나가 합쳐서 고른다."""
        engine = ready_engine()
        job = ready_job(engine)
        # 느린 컴퓨터에서도 표를 다 채우게 시간을 넉넉히 준다. 모자라면 합친 뒤에 남은 칸을 더 재므로 하나가 둔 것과 견줄 수 없다.
        with patch.object(neural_ai, 'LOOK_SECONDS', 60.0), patch.dict(ai_job._rulesets, {'release': engine.ruleset}):
            expected, text = ai_job.decide_job(json.loads(json.dumps(job)), engine.ruleset), ai_job.pack(job)
            shares = [json.loads(ai_job.run_part('release', text, part, 2)) for part in range(2)]
            self.assertEqual([list(share) for share in shares], [['table'], ['table']])
            tables = [share['table'] for share in shares]
            seen = sorted((line, column) for table in tables for line, column, *_rest in table['seen'])
            self.assertEqual(seen, [(line, column) for line in range(len(tables[0]['ids'])) for column in range(len(tables[0]['rivals']))])      # 겹치지 않고 빠짐없이
            with patch.object(ready_lookahead, 'play_battle', side_effect=AssertionError('표를 다시 만들었다')):
                answer = json.loads(ai_job.run_packed('release', text, json.dumps(tables)))

        self.assertEqual((answer['action_id'], answer['type']), (expected.action['action_id'], 'ready_card'))
        self.assertEqual(answer['cols'], expected.details['look']['cols'])

    def test_shares_of_another_position_are_ignored(self):
        engine = ready_engine()
        job = ready_job(engine)
        expected, text = ai_job.decide_job(json.loads(json.dumps(job)), engine.ruleset), ai_job.pack(job)
        with patch.dict(ai_job._rulesets, {'release': engine.ruleset}):
            strange = [{'ids': ['없는 카드'], 'rivals': [], 'rows': [], 'cols': 0, 'cut': False, 'grid': []}]
            answer = json.loads(ai_job.run_packed('release', text, json.dumps(strange)))

        self.assertEqual(answer['action_id'], expected.action['action_id'])

    def test_a_decision_without_a_table_is_answered_by_the_share(self):
        engine = ready_engine()
        job = {**ready_job(engine), 'difficulty': {'level': 'easy', 'strength': 0.4}}
        expected, text = ai_job.decide_job(json.loads(json.dumps(job)), engine.ruleset), ai_job.pack(job)
        with patch.dict(ai_job._rulesets, {'release': engine.ruleset}):
            share = json.loads(ai_job.run_part('release', text, 1, 3))

        self.assertEqual(share['decision']['action_id'], expected.action['action_id'])

    def test_the_same_files_always_get_the_same_address(self):
        first = ai_client_files.engine_file()
        ai_client_files.engine_file.cache_clear()

        self.assertEqual(ai_client_files.engine_file()[0], first[0])


class AskTests(SimpleTestCase):
    """브라우저에 맡기고 기다리는 부분. 채널 대신 ``send``를 바꿔 답을 흉내 낸다."""

    def setUp(self):
        self.session = LumenSimulatorSession(pk=987654)
        self.addCleanup(ai_client._hosts.clear)
        with patch.object(ai_client, 'offer', return_value={'version': 'v1'}):
            self.assertTrue(ai_client.register(self.session, 'tab', 'v1'))

    def ask(self, on_job, seconds=2.0, **kwargs):
        class Layer:
            async def send(self, channel, message):
                on_job(channel, message)

        with patch.object(ai_client, 'get_channel_layer', return_value=Layer()):
            return ai_client.ask(self.session, {'state': {}}, seconds, **kwargs)

    def test_the_browser_answer_becomes_the_decision(self):
        decision = self.ask(lambda channel, message: ai_client.answer(
            channel, {'id': message['id'], 'decision': {'action_id': 'abc'}, 'ms': 1234}))

        self.assertEqual(decision.action, {'action_id': 'abc', 'type': 'ready_card'})
        self.assertEqual(decision.details, {'client_ms': 1234})

    def test_a_get_is_asked_the_same_way(self):
        decision = self.ask(lambda channel, message: ai_client.answer(
            channel, {'id': message['id'], 'decision': {'action_id': 'abc'}, 'ms': 5}), kind='select_get_card')

        self.assertEqual(decision.action, {'action_id': 'abc', 'type': 'select_get_card'})

    def test_a_discard_brings_the_chosen_cards_along(self):
        for sent, kept in (({'selected': ['card-1']}, {'selected': ['card-1']}), ({}, {}), (None, {}), ({'selected': 'card-1'}, {}), ({'selected': ['x' * 99] * 20}, {'selected': ['x' * 64] * 8})):
            decision = self.ask(lambda channel, message: ai_client.answer(
                channel, {'id': message['id'], 'decision': {'action_id': 'abc', 'selections': sent}, 'ms': 5}), kind='submit_decision')

            self.assertEqual((decision.action['type'], decision.selections), ('submit_decision', kept))

    def test_answers_from_another_connection_are_ignored(self):
        decision = self.ask(lambda _channel, message: ai_client.answer(
            'someone-else', {'id': message['id'], 'decision': {'action_id': 'abc'}}), seconds=0.05)

        self.assertIsNone(decision)

    def test_two_missed_answers_stop_asking_this_connection(self):
        asked = []
        for _turn in range(3):
            self.assertIsNone(self.ask(lambda *args: asked.append(args), seconds=0.02))

        self.assertEqual(len(asked), ai_client.MAX_STRIKES)

    def slow_answer(self, sent, ms=5000, cells=15):
        """맡으면 ``ms``에 배틀 ``cells``번을 둬 본 답을 주는 브라우저. 받은 것은 ``sent``에 남긴다."""
        def on_job(channel, message):
            sent.append(message['type'])
            if message['type'] == 'ai.job':
                ai_client.answer(channel, {'id': message['id'], 'decision': {'action_id': 'abc', 'cols': 3, 'cells': cells}, 'ms': ms})
        return on_job

    def test_a_slow_device_hands_over_to_an_idle_server(self):
        # 라이브 #2937, #2942: 휴대폰이 5초에 배틀을 열다섯 번 남짓 둬 보고 가장 위험한 카드를 골랐다. 서버는 2.8초에 서른 번을 둔다.
        sent = []
        for _ in range(ai_client.SLOW_ANSWERS):
            self.assertEqual(self.ask(self.slow_answer(sent)).action['action_id'], 'abc')
        self.assertEqual(sent, ['ai.job', 'ai.job', 'ai.slow'])

        self.assertIsNone(self.ask(self.slow_answer(sent)))          # 서버가 계산한다
        self.assertEqual(len(sent), 3)
        with patch('battlelog.ai_compute._pending', 1), patch('battlelog.ai_compute.worker_count', return_value=1):
            self.assertIsNotNone(self.ask(self.slow_answer(sent)))   # 서버가 바쁘면 느려도 맡긴다
        self.assertEqual(sent[3:], ['ai.job'])                       # 느리다는 말은 한 번만 한다

    def test_a_device_as_fast_as_the_server_keeps_the_work(self):
        sent = []
        # 둬 본 배틀이 거의 없는 답(수읽기가 필요 없거나 손패가 두 장뿐인 판단)은 준비 시간이 대부분이라 세지 않는다.
        for ms, cells in ((2900, 32), (4400, 40), (300, 0), (9000, 0), (2000, 4)):
            for _ in range(3):
                self.assertIsNotNone(self.ask(self.slow_answer(sent, ms, cells)))
        self.assertEqual(set(sent), {'ai.job'})

    def test_a_device_remembered_as_slow_starts_with_the_server(self):
        with patch.object(ai_client, 'offer', return_value={'version': 'v1'}):
            ai_client.register(self.session, 'tab', 'v1', slow=True)

        self.assertIsNone(self.ask(self.fail))

    def test_a_lost_slow_notice_keeps_the_answer(self):
        sent = []
        self.ask(self.slow_answer(sent))

        def on_job(channel, message):
            if message['type'] == 'ai.slow':
                raise RuntimeError('접속이 끊겼다')
            self.slow_answer(sent)(channel, message)

        with self.assertLogs('battlelog.ai_client', 'ERROR'):
            decision = self.ask(on_job)
        self.assertEqual(decision.action['action_id'], 'abc')
        self.assertIn(self.session.id, ai_client._hosts)

    def test_closing_the_tab_releases_the_waiting_thread(self):
        started = threading.Event()

        def close_later(channel, _message):
            started.set()
            threading.Timer(0.05, ai_client.unregister, [channel]).start()

        self.assertIsNone(self.ask(close_later, seconds=30))
        self.assertTrue(started.is_set())
        self.assertNotIn(self.session.id, ai_client._hosts)

    def test_a_broken_channel_never_breaks_the_match(self):
        def broken(*_args):
            raise RuntimeError('채널이 가득 찼다')

        with self.assertLogs('battlelog.ai_client', level='ERROR'):
            self.assertIsNone(self.ask(broken))
        self.assertNotIn(self.session.id, ai_client._hosts)

    def test_an_outdated_page_is_not_accepted(self):
        with patch.object(ai_client, 'offer', return_value={'version': 'v2'}):
            self.assertFalse(ai_client.register(self.session, 'old-tab', 'v1'))


class AIClientSessionTests(TestCase):
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def new_session(self, difficulty='hard'):
        session = start_session(
            self.user, player1_deck_id=self.decks[0].id, player2_deck_id=self.decks[1].id,
            mode='automatic', opponent='ai', ai_difficulty=difficulty,
        )
        return LumenSimulatorSession.objects.get(pk=session.pk)

    def at_ai_ready(self, session):
        """AI가 레디할 차례까지 사람이 진행한다."""
        for _step in range(12):
            session = automatic_services.advance_ai_session(session) if not self.ai_must_ready(session) else session
            if self.ai_must_ready(session):
                return session
            observation = automatic_services.automatic_observation(session, 'p1')
            action = next(a for a in observation['legal_actions'] if a['type'] in ('confirm_opening_review', 'pass_phase'))
            session = automatic_services.perform_automatic_command(session, {
                'command_id': f'human-{session.version}', 'expected_version': session.version, 'action_id': action['action_id'],
                'selections': {}, 'seat': 'p1', 'seat_token': session.player1_token,
            })
        self.fail('AI의 레디 차례가 오지 않았습니다.')

    @staticmethod
    def ai_must_ready(session):
        return automatic_services._awaiting_ready(session.document['state'], 'p2')

    def ai_ready_action(self, session, index=0):
        observation = automatic_services.automatic_observation(session, 'p2')
        return [a for a in observation['legal_actions'] if a['type'] == 'ready_card'][index]

    def test_only_games_with_a_look_ahead_against_a_person_are_offered(self):
        hard = self.new_session()
        files = serialize_simulator_session(hard, 'p1', hard.player1_token)['ai_client']
        self.assertTrue(files['engine'].startswith('/battlelog/play/ai/engine/'))
        self.assertIsNone(serialize_simulator_session(hard)['ai_client'], '관전자에게는 주지 않는다')
        self.assertIsNotNone(ai_client.offer(self.new_session('normal')))
        self.assertIsNone(ai_client.offer(self.new_session('easy')), '쉬움은 판단이 짧아 서버가 한다')

        hard.document['tournament'] = {'id': 1}
        self.assertIsNone(ai_client.offer(hard), '대회 매치는 서버가 계산한다')
        del hard.document['tournament']
        with override_settings(LUMEN_AI_CLIENT=False):
            self.assertIsNone(ai_client.offer(hard))

    def test_a_missing_file_never_blocks_the_game_state(self):
        session = self.new_session()
        with patch.object(ai_client.ai_client_files, 'model_file', side_effect=KeyError('model')), \
                self.assertLogs('battlelog.ai_client', level='ERROR'):
            envelope = serialize_simulator_session(session, 'p1', session.player1_token)

        self.assertIsNone(envelope['ai_client'])
        self.assertIn('legal_actions', envelope)

    def test_files_are_served_by_content_address(self):
        files = ai_client.offer(self.new_session())
        for kind in ('engine', 'model', 'ruleset'):
            response = self.client.get(files[kind])
            self.assertEqual(response.status_code, 200)
            self.assertIn('immutable', response['Cache-Control'])
        self.assertEqual(json.loads(zlib.decompress(response.content))['version'], self.release.version)

        stale = reverse('battlelog:playAIFile', kwargs={'kind': 'engine', 'name': 'engine', 'digest': '0' * 16})
        self.assertEqual(self.client.get(stale).status_code, 404)
        self.assertEqual(self.client.get(files['model'].replace(HARD_NEURAL['model'], 'nothing')).status_code, 404)

    def test_the_ai_readies_the_card_the_browser_picked(self):
        session = self.at_ai_ready(self.new_session())
        action = self.ai_ready_action(session, index=-1)
        picked = ai_client.AIDecision({'action_id': action['action_id'], 'type': 'ready_card'}, {}, 0.0, {'client_ms': 812})

        with patch.object(ai_client, 'ask', return_value=picked) as ask, \
                patch('battlelog.ai_compute.choose_ai_decision', side_effect=choose_ai_decision) as server, \
                patch('battlelog.automatic_services._ready_think_seconds', return_value=0.0):
            session = automatic_services.advance_ai_session(session, think=True)

        ask.assert_called_once()
        server.assert_called()         # 레디 뒤에 더 할 일이 있는지는 서버가 본다
        engine = session.document['state']['engine']
        self.assertEqual(engine['ready_cards']['p2'], action['payload']['card_instance_id'])
        self.assertTrue(any(
            str(item.get('command_id')).endswith(':client812') for item in session.document['command_log']
        ))

    def test_the_ai_takes_the_card_the_browser_picked(self):
        session, asked = self.new_session(), []

        def ask(session, _job, _seconds, kind='ready_card'):
            """레디는 서버에 맡기고 겟만 마지막 후보를 고른다."""
            actions = [a for a in automatic_services.automatic_observation(session, 'p2')['legal_actions'] if a['type'] == 'select_get_card']
            if kind != 'select_get_card' or not actions:
                return None
            asked.append(actions[-1]['payload']['card_instance_id'])
            return ai_client.AIDecision({'action_id': actions[-1]['action_id'], 'type': kind}, {}, 0.0, {'client_ms': 7})

        idle = {'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind'}
        with patch.object(ai_client, 'ask', side_effect=ask), patch('battlelog.automatic_services._ready_think_seconds', return_value=0.0):
            for _step in range(40):
                session = automatic_services.advance_ai_session(session, think=True)
                if asked or session.document['state']['engine']['status'] != 'running':
                    break
                action = next(a for a in automatic_services.automatic_observation(session, 'p1')['legal_actions'] if a['type'] not in idle)
                needed = [option['id'] for option in action.get('options') or []][:action.get('minimum') or 0]
                session = automatic_services.perform_automatic_command(session, {
                    'command_id': f'human-{session.version}', 'expected_version': session.version, 'action_id': action['action_id'],
                    'selections': {'selected': needed} if needed else {}, 'seat': 'p1', 'seat_token': session.player1_token,
                })

        self.assertTrue(asked, 'AI의 겟을 브라우저에 맡기지 않았다')
        self.assertTrue(any(str(item.get('command_id')).endswith(':client7') for item in session.document['command_log']))

    def test_a_get_is_only_asked_when_the_ai_looks_ahead(self):
        old = {'neural': {'enabled': True, 'model': 'gen21', 'search': False}}
        for level, looks in (('hard', True), ('normal', True), ('easy', False)):
            self.assertEqual(ai_client.looks_ahead({'ai_difficulty': {'level': level}, 'ai_deck': old}), looks, level)
        self.assertFalse(ai_client.looks_ahead({}))

        state = {'phase': 'get', 'engine': {'step': 'get_actions', 'current_actor': 'p2'}}
        self.assertTrue(automatic_services._awaiting_get(state, 'p2'))
        self.assertFalse(automatic_services._awaiting_get(state, 'p1'))
        self.assertFalse(automatic_services._awaiting_get({**state, 'phase': 'ready'}, 'p2'))
        self.assertFalse(automatic_services._awaiting_get({**state, 'engine': {**state['engine'], 'pending_decision': {'owner': 'p2'}}}, 'p2'))

    def test_a_hand_limit_discard_is_recognised(self):
        pending = {'kind': 'hand_limit_discard', 'owner': 'p2'}
        self.assertTrue(automatic_services._awaiting_discard({'engine': {'pending_decision': pending}}, 'p2'))
        self.assertFalse(automatic_services._awaiting_discard({'engine': {'pending_decision': pending}}, 'p1'))
        self.assertFalse(automatic_services._awaiting_discard({'engine': {'pending_decision': {**pending, 'kind': 'effect_choice'}}}, 'p2'))
        self.assertFalse(automatic_services._awaiting_discard({'engine': {'pending_decision': pending, 'clock': {'paused': True}}}, 'p2'))
        self.assertFalse(automatic_services._awaiting_discard({}, 'p2'))

    def test_an_illegal_browser_answer_falls_back_to_the_server(self):
        session = self.at_ai_ready(self.new_session())
        wrong = ai_client.AIDecision({'action_id': 'nonsense', 'type': 'ready_card'}, {}, 0.0, {'client_ms': 5})
        ai_client._hosts[session.id] = ai_client._Host('tab')
        self.addCleanup(ai_client._hosts.clear)

        with patch.object(ai_client, '_ask', side_effect=lambda session, *_args: wrong if session.id in ai_client._hosts else None), \
                patch('battlelog.automatic_services._ready_think_seconds', return_value=0.0):
            session = automatic_services.advance_ai_session(session, think=True)

        self.assertEqual(session.mode, LumenSimulatorSession.MODE_AUTOMATIC)
        self.assertIn('p2', session.document['state']['engine']['ready_cards'])
        self.assertNotIn(session.id, ai_client._hosts)

    def test_a_ready_is_computed_once_even_if_the_human_readies_meanwhile(self):
        session = self.at_ai_ready(self.new_session())
        ready_jobs, clock = [], {'now': 0.0}

        def human_readies(seconds):
            """AI가 생각하는 동안 사람이 먼저 레디한다."""
            clock['now'] += seconds
            latest = LumenSimulatorSession.objects.get(pk=session.pk)
            action = next(a for a in automatic_services.automatic_observation(latest, 'p1')['legal_actions'] if a['type'] == 'ready_card')
            automatic_services.perform_automatic_command(latest, {
                'command_id': 'human-ready', 'expected_version': latest.version, 'action_id': action['action_id'],
                'selections': {}, 'seat': 'p1', 'seat_token': latest.player1_token,
            })

        def count(job, **how):
            if automatic_services._awaiting_ready(job['state'], 'p2'):
                ready_jobs.append(job['version'])
            return choose_ai_decision(job, **how)

        with patch('battlelog.ai_compute.choose_ai_decision', side_effect=count), \
                patch('battlelog.automatic_services._ready_think_seconds', return_value=3.0), \
                patch('battlelog.automatic_services.time.monotonic', side_effect=lambda: clock['now']), \
                patch('battlelog.automatic_services.time.sleep', side_effect=human_readies):
            advanced = automatic_services.advance_ai_session(session, think=True)

        self.assertGreater(clock['now'], 0)
        self.assertEqual(len(ready_jobs), 1)
        self.assertEqual(advanced.mode, LumenSimulatorSession.MODE_AUTOMATIC)
        self.assertNotEqual(advanced.document['state']['phase'], 'ready')


class AIClientSocketTests(TransactionTestCase):
    """웹소켓으로 준비를 알리고, 작업을 받아 답하는 한 바퀴."""

    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def test_job_and_answer_travel_over_the_socket(self):
        from .game.ai import DEFAULT_POLICY_WEIGHTS
        from .models import SimulatorAIPolicy

        # TransactionTestCase는 테스트마다 마이그레이션 데이터를 지우므로 정책을 직접 만든다.
        SimulatorAIPolicy.objects.create(name='Client AI', version='client-policy', weights=DEFAULT_POLICY_WEIGHTS, is_active=True)
        self.session = start_session(
            self.user, player1_deck_id=self.decks[0].id, player2_deck_id=self.decks[1].id,
            mode='automatic', opponent='ai', ai_difficulty='hard',
        )
        async_to_sync(self.exercise)()

    async def exercise(self):
        session = self.session
        url = f'/ws/battlelog/simulator/{session.view_token}/?seat=p1&seat_token={session.player1_token}'
        tab = WebsocketCommunicator(URLRouter(websocket_urlpatterns), url)
        self.assertTrue((await tab.connect())[0])
        try:
            offer = (await self.receive(tab, 'state'))['state']['ai_client']
            await tab.send_json_to({'type': 'ai_host', 'version': offer['version']})
            for _attempt in range(100):
                if session.id in ai_client._hosts:
                    break
                await asyncio.sleep(0.02)
            asking = sync_to_async(ai_client.ask, thread_sensitive=False)(session, {'state': {'turn': 3}}, 5)
            task = asyncio.ensure_future(asking)
            job = await self.receive(tab, 'ai_job')
            self.assertEqual(ai_job.unpack(job['data']), {'state': {'turn': 3}})
            await tab.send_json_to({'type': 'ai_answer', 'id': job['id'], 'decision': {'action_id': 'xyz'}, 'ms': 40})
            decision = await task
            self.assertEqual((decision.action['action_id'], decision.details), ('xyz', {'client_ms': 40}))

            # 느린 답이 이어지면 화면에 알리고, 화면은 다음 대전부터 slow로 등록한다.
            for _ in range(ai_client.SLOW_ANSWERS):
                task = asyncio.ensure_future(sync_to_async(ai_client.ask, thread_sensitive=False)(session, {'state': {}}, 5))
                job = await self.receive(tab, 'ai_job')
                await tab.send_json_to({'type': 'ai_answer', 'id': job['id'], 'decision': {'action_id': 'xyz', 'cols': 2, 'cells': 12}, 'ms': 5000})
                await task
            await self.receive(tab, 'ai_slow')
            first = ai_client._hosts[session.id]
            await tab.send_json_to({'type': 'ai_host', 'version': offer['version'], 'slow': True})
            for _attempt in range(100):
                if ai_client._hosts[session.id] is not first:
                    break
                await asyncio.sleep(0.02)
            again = ai_client._hosts[session.id]
            self.assertIsNot(again, first)
            self.assertEqual(again.slow, ai_client.SLOW_ANSWERS)
        finally:
            await tab.disconnect()
        self.assertNotIn(session.id, ai_client._hosts)

    async def receive(self, tab, kind):
        for _attempt in range(12):
            message = await tab.receive_json_from(timeout=5)
            if message['type'] == kind:
                return message
        self.fail(f'{kind} 메시지를 받지 못했습니다.')
