"""덱 준비 제한 시간(preparation_timer.py)."""

import copy
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import Client, TestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from deck import test_regulations as fixtures
from deck.validation import baseline, validate

from . import preparation_timer as timer
from . import test_play_rooms as room_tests
from .automatic_services import settle_automatic_session
from .models import LumenSimulatorSession, SimulatorRoom
from .preparation_services import perform_simulator_preparation
from .simulator_services import create_simulator_session, serialize_simulator_session


class PreparationTimerTests(TestCase):
    setUp = fixtures.RegulationTests.setUp

    def session(self, match_format='bo3'):
        session = create_simulator_session('A', 'B', self.deck, self.deck, match_format=match_format)
        # 규칙 릴리스 없이 준비 흐름만 본다(시작한 게임은 수동 상태로 만들어진다).
        session.document['preparation_seconds'] = timer.PREPARATION_SECONDS
        timer.arm_preparation(session.document, session.document['preparation'])
        session.save()
        return session

    def prepare(self, session, side, action='ready', **extra):
        return perform_simulator_preparation(session, {
            'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
            'preparation_action': action, 'seat': side,
            'seat_token': session.player1_token if side == 'p1' else session.player2_token, **extra,
        })

    def after(self, session, seconds):
        deadline = parse_datetime(session.document['preparation']['deadline'])
        return timer.expire_preparation(session, now=deadline + timedelta(seconds=seconds))

    def finish(self, session):
        session.document['state']['engine'] = {'status': 'finished', 'winner': 'p1'}
        session.save()
        return session

    def test_ninety_seconds_are_shown_and_grace_waits_for_the_last_draft(self):
        session = self.session()
        clock = serialize_simulator_session(session, 'p1', session.player1_token)['preparation']['clock']
        self.assertEqual(clock['duration_seconds'], 90)
        self.assertGreater(clock['remaining_ms'], 90000)
        self.assertIs(self.after(session, timer.PREPARATION_GRACE_SECONDS - 1), session)
        started = self.after(session, timer.PREPARATION_GRACE_SECONDS)
        self.assertEqual(started.document['preparation']['status'], 'playing')
        self.assertEqual(started.document['state']['players']['p1']['hp'], 5000)
        self.assertIsNone(serialize_simulator_session(started)['preparation'].get('clock'))

    def test_ready_and_cancel_do_not_move_the_deadline(self):
        session = self.session()
        deadline = session.document['preparation']['deadline']
        for action in ('ready', 'cancel', 'ready'):
            session = self.prepare(session, 'p1', action)
            self.assertEqual(session.document['preparation']['deadline'], deadline)

    def test_saved_setup_is_kept_and_missing_hand_cards_are_filled(self):
        session = self.session()
        active = copy.deepcopy(session.document['preparation']['players']['p1']['active'])
        kept = next(row for row in active['cards'] if row.get('hand'))
        dropped = [row for row in active['cards'] if row.get('hand') and row is not kept]
        for row in dropped:
            row['hand'] = 0
        session = self.prepare(session, 'p1', 'save', active=active)
        started = self.after(session, 5)
        player = started.document['preparation']['players']['p1']
        self.assertEqual(started.document['preparation']['status'], 'playing')
        self.assertTrue(validate(player['registered'], stage='setup', active=player['active'])['is_valid'])
        row = next(row for row in player['active']['cards'] if row['card_id'] == kept['card_id'])
        self.assertEqual(row['hand'], kept['hand'])

    def test_fill_setup_repairs_empty_and_overfull_placements(self):
        registered = self.session().document['preparation']['players']['p1']['registered']
        for hand, side in ((0, 0), (1, 0), (0, 1)):
            active = baseline(registered)
            for row in active['cards']:
                row.update(hand=hand, side=side)
            filled = timer.fill_setup(registered, active)
            report = validate(registered, stage='setup', active=filled)
            self.assertTrue(report['is_valid'], (hand, side, report['issues']))

    def test_next_game_gets_a_new_limit_but_not_against_a_player_who_left(self):
        for match_format, starts in (('bo3', True), ('endless', False)):
            with self.subTest(match_format):
                session = self.finish(self.after(self.session(match_format), 5))
                before = timezone.now()
                session = self.prepare(session, 'p1', 'next_game')
                self.assertGreater(parse_datetime(session.document['preparation']['deadline']), before + timedelta(seconds=90))
                session = self.prepare(session, 'p1')
                with patch('battlelog.presence.simulator_presence_counts', return_value={'p1': 1, 'p2': 0}):
                    result = self.after(session, 5)
                self.assertEqual(result.document['preparation']['status'], 'playing' if starts else 'editing')
                with patch('battlelog.presence.simulator_presence_counts', return_value={'p1': 1, 'p2': 1}):
                    self.assertEqual(self.after(result, 5).document['preparation']['status'], 'playing')

    def test_deck_change_guarantees_time_only_once_per_player(self):
        now = timezone.now()
        preparation = {'deadline': (now + timedelta(seconds=2)).isoformat()}
        timer.extend_for_deck_change(preparation, 'p1', now=now)
        extended = preparation['deadline']
        self.assertEqual(parse_datetime(extended), now + timedelta(seconds=30))
        timer.extend_for_deck_change(preparation, 'p1', now=now + timedelta(seconds=20))
        self.assertEqual(preparation['deadline'], extended)

    def test_sessions_without_a_limit_never_expire(self):
        session = create_simulator_session('A', 'B', self.deck, self.deck)
        self.assertNotIn('clock', serialize_simulator_session(session)['preparation'])
        self.assertIs(timer.expire_preparation(session, now=timezone.now() + timedelta(days=1)), session)

    def test_reading_the_state_settles_an_expired_preparation(self):
        session = self.session()
        session.document['preparation']['deadline'] = '2000-01-01T00:00:00+00:00'
        session.save()
        settled, changed = settle_automatic_session(session)
        self.assertTrue(changed)
        self.assertEqual(settled.document['preparation']['status'], 'playing')


class RoomPreparationTimerTests(TestCase):
    """방·퀵 매치는 준비 제한 시간을 켠다. 레디 제한이 없는 방은 켜지 않는다."""

    setUp = room_tests.PlayRoomTests.setUp

    def enabled(self, **changes):
        session = LumenSimulatorSession(
            mode='automatic', view_token=uuid.uuid4().hex, player1_token=uuid.uuid4().hex, player2_token=uuid.uuid4().hex,
            document={'preparation': {'status': 'editing'}, 'pending_settings': {'ready_timeout_seconds': 10}},
        )
        for key, value in changes.items():
            if key == 'mode':
                session.mode = value
            else:
                session.document['pending_settings'][key] = value
        session.save()
        return 'deadline' in timer.enable_preparation_timer(session).document['preparation']

    def test_conditions(self):
        self.assertTrue(self.enabled())
        self.assertFalse(self.enabled(ready_timeout_seconds=None))
        self.assertFalse(self.enabled(mode='manual'))

    def test_rooms_ask_for_the_limit(self):
        post = room_tests.PlayRoomTests.post
        with patch('battlelog.play_rooms.enable_preparation_timer', side_effect=lambda session: session) as enable:
            for deck in self.decks[:2]:
                post(self, Client(), 'playQuick', {'deck_id': deck.id})
        enable.assert_called_once()
        self.assertEqual(SimulatorRoom.objects.filter(status='started').count(), 1)
