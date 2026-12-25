"""AI가 상대의 버릇을 기억하는 곳(ai_habits.py): 레디마다 예상을 적어 두고, 공개된 카드와 견줘 세고, 끝난 판을 계정의 기억에 더한다."""

import json
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from . import ai_client, ai_habits, automatic_services
from . import test_ai_client as client_tests
from .models import LumenSimulatorSession, SimulatorRivalHabits

CARDS = {'GUARD': {'type': '수비'}, 'JAB': {'type': '공격', 'frame': 5}, 'SLAM': {'type': '공격', 'frame': 12}}
USUAL = {'GUARD': 0.5, 'JAB': 0.25, 'SLAM': 0.25}


def total(habits, key):
    """(낸 횟수, 예상 횟수)"""
    return tuple(round(sum(part), 3) for part in habits[key])


class HabitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('habit')
        patcher = patch.object(ai_habits, '_cards', return_value=CARDS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(ai_habits._games.clear)

    def session(self, number=1, pk=1, user=True, **document):
        return SimpleNamespace(id=pk, document={
            'seat_users': {'p1': self.user.id} if user else {}, 'preparation': {'game_number': number}, 'state': self.state(), **document,
        })

    @staticmethod
    def state(turn=1, played=(), hand=('GUARD', 'JAB', 'SLAM'), fp=0):
        return {
            'turn': turn, 'players': {'p1': {'fp': fp, 'zones': {'hand': [{'code': c} for c in hand], 'battle': []}}, 'p2': {'fp': 0, 'zones': {}, 'character': {'id': 11}}},
            'engine': {'battle_result_history': [
                {'turn': n, 'player': side, 'card': {'code': code if side == 'p1' else 'X'}} for n, code in enumerate(played, 1) for side in ('p2', 'p1')
            ]},
        }

    def play(self, session, *cards):
        """AI(p2)가 턴마다 예상을 적고, 사람(p1)이 ``cards``를 차례로 낸다."""
        for turn, _card in enumerate(cards, 1):
            ai_habits.note(session, 'p2', self.state(turn), USUAL)
        session.document['state'] = self.state(len(cards) + 1, cards)
        return session

    def test_nothing_is_known_at_first(self):
        self.assertIsNone(ai_habits.known(self.session(), 'p2'))

    def test_cards_shown_in_battle_are_counted_against_the_forecast(self):
        session = self.play(self.session(), 'JAB', 'JAB')

        habits = ai_habits.known(session, 'p2')

        self.assertEqual(total(habits, 'JAB'), (2.0, 0.5))
        self.assertEqual(total(habits, 'GUARD'), (0.0, 1.0))
        self.assertEqual(total(habits, '#1'), (2.0, 0.5))          # 빠른 공격
        json.dumps(habits)          # 브라우저로도 보낸다

    def test_a_ready_that_has_not_been_shown_is_not_counted_yet(self):
        session = self.play(self.session(), 'JAB')
        ai_habits.note(session, 'p2', self.state(2), USUAL)

        self.assertEqual(total(ai_habits.known(session, 'p2'), 'JAB'), (1.0, 0.25))

    def test_only_what_the_rival_holds_now_is_sent(self):
        session = self.play(self.session(), 'JAB')
        session.document['state'] = self.state(2, ('JAB',), hand=('GUARD',))

        self.assertEqual({key for key in ai_habits.known(session, 'p2') if not key.startswith('#')}, {'GUARD'})

    def test_a_finished_game_is_remembered_by_the_account(self):
        first = self.play(self.session(), 'JAB', 'JAB')
        ai_habits.learn(first, first.document['state'])
        ai_habits.learn(first, first.document['state'])          # 한 판은 한 번만 센다

        row = SimulatorRivalHabits.objects.get(user=self.user)
        self.assertEqual((row.games, total(row.habits, 'JAB')), (1, (2.0, 0.5)))
        later = self.play(self.session(pk=2), 'GUARD')
        self.assertEqual(total(ai_habits.known(later, 'p2'), 'JAB'), (2.0, 0.75))          # 지난 판 + 이번 판

    def test_each_game_of_a_session_is_its_own(self):
        first = self.play(self.session(), 'JAB')
        ai_habits.learn(first, first.document['state'])

        self.assertEqual(total(ai_habits.known(self.session(number=2), 'p2'), 'JAB'), (1.0, 0.25))

    def test_a_guest_is_known_only_during_the_game(self):
        session = self.play(self.session(user=False), 'JAB')
        self.assertIsNotNone(ai_habits.known(session, 'p2'))
        ai_habits.learn(session, session.document['state'])

        self.assertFalse(SimulatorRivalHabits.objects.exists())

    def test_tournament_games_are_not_used(self):
        session = self.play(self.session(tournament={'id': 1}), 'JAB')

        self.assertIsNone(ai_habits.known(session, 'p2'))
        ai_habits.learn(session, session.document['state'])
        self.assertFalse(SimulatorRivalHabits.objects.exists())

    def test_the_cards_the_ai_opened_with_are_remembered_for_its_character(self):
        for pk in range(1, 7):
            session = self.play(self.session(pk=pk), 'JAB')
            session.document['state']['engine']['battle_result_history'][0]['card']['code'] = f'OPEN-{pk}'
            ai_habits.learn(session, session.document['state'])

        row = SimulatorRivalHabits.objects.get(user=self.user)
        self.assertEqual(row.habits['@11'], ['OPEN-3', 'OPEN-4', 'OPEN-5', 'OPEN-6'])          # 요즘 네 판만
        fresh = self.session(pk=9)
        self.assertEqual(ai_habits.known(fresh, 'p2')['@openings'], ['OPEN-3', 'OPEN-4', 'OPEN-5', 'OPEN-6'])
        fresh.document['state']['players']['p2']['character']['id'] = 12
        self.assertNotIn('@openings', ai_habits.known(fresh, 'p2'))          # 다른 캐릭터로 처음 만났다

    def test_an_old_memory_fades(self):
        with patch.object(ai_habits, 'MAX_READIES', 3):
            session = self.play(self.session(), 'JAB', 'JAB', 'JAB', 'JAB')
            ai_habits.learn(session, session.document['state'])

        habits = SimulatorRivalHabits.objects.get().habits
        self.assertEqual(total(habits, 'JAB'), (2.0, 0.5))
        self.assertEqual(habits['@11'], ['X'])          # 첫 카드는 숫자가 아니라 그대로 둔다

    def test_trouble_never_stops_the_game(self):
        with patch.object(ai_habits, '_cards', side_effect=KeyError('rules')), self.assertLogs('battlelog.ai_habits', level='ERROR'):
            self.assertIsNone(ai_habits.known(self.play(self.session(), 'JAB'), 'p2'))


class HabitGameTests(TestCase):
    """실제 AI 대전에서: 어려움 AI가 레디하며 적은 예상이 다음 레디의 계산에 버릇으로 들어간다."""
    setUp_session = client_tests.AIClientSessionTests.setUp
    new_session = client_tests.AIClientSessionTests.new_session
    at_ai_ready = client_tests.AIClientSessionTests.at_ai_ready
    ai_must_ready = staticmethod(client_tests.AIClientSessionTests.ai_must_ready)

    def setUp(self):
        self.setUp_session()
        ai_habits._games.clear()          # 다른 테스트가 같은 번호의 세션을 두었을 수 있다
        self.addCleanup(ai_habits._games.clear)

    def human(self, session, kind):
        action = next(a for a in automatic_services.automatic_observation(session, 'p1')['legal_actions'] if a['type'] == kind)
        return automatic_services.perform_automatic_command(session, {
            'command_id': f'human-{session.version}', 'expected_version': session.version, 'action_id': action['action_id'],
            'selections': {}, 'seat': 'p1', 'seat_token': session.player1_token,
        }), action

    def test_the_ai_learns_from_the_first_battle_to_the_next_ready(self):
        session = self.at_ai_ready(self.new_session())
        hand = {card['code'] for card in session.document['state']['players']['p1']['zones']['hand']}
        role, seen = 'p2', []

        session = automatic_services.advance_ai_session(session)

        game = ai_habits._game(session, role)
        self.assertEqual(list(game.notes), [1])
        self.assertLessEqual(set(game.notes[1][1]), hand)
        self.assertAlmostEqual(sum(game.notes[1][1].values()), 1.0, delta=0.01)
        session, action = self.human(session, 'ready_card')
        code = action['card']['code']
        self.assertEqual(sum(ai_habits._counted({}, game.notes, session.document['state'], 'p1', ai_habits._cards(session))[code][0]), 1.0)
        self.assertIsNone(automatic_services._ai_decision_job(session, role, {}, None)['habits'], '레디할 때만 버릇을 읽는다')
        with patch.object(automatic_services, '_awaiting_ready', return_value=True):
            job = automatic_services._ai_decision_job(session, role, {}, None)
        self.assertTrue(job['habits'] is None or set(job['habits']) & {'#0', '#1', '#2', '#3', '#4'})

    def test_the_answer_of_the_browser_brings_the_forecast_along(self):
        session = LumenSimulatorSession(pk=55)
        with patch.object(ai_client, 'offer', return_value={'version': 'v1'}):
            ai_client.register(session, 'tab', 'v1')
        self.addCleanup(ai_client._hosts.clear)

        def layer(answer):
            class Layer:
                async def send(self, channel, message):
                    ai_client.answer(channel, {'id': message['id'], 'decision': {'action_id': 'abc', 'usual': answer}, 'ms': 5})
            return Layer()

        for sent, kept in (({'A': 0.6, 'B': 0.4}, {'A': 0.6, 'B': 0.4}), ({'A': 7, 'B': 'x', 'C': True, 'D': 0.2}, {'D': 0.2}), ('엉뚱한 값', None), ({str(n): 0.1 for n in range(99)}, 16)):
            with patch.object(ai_client, 'get_channel_layer', return_value=layer(sent)):
                usual = ai_client.ask(session, {'state': {}}, 1.0).details.get('usual')
            self.assertEqual(len(usual) if isinstance(kept, int) else usual, kept)
