"""서든 데스를 새 게임처럼 다시 준비하고 시작한다(sudden_death.py, 룰 5.2, Q&A 46). 디펜스 오버 연속(Q&A 45)."""

import copy
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from deck import test_regulations as fixtures
from deck.models import ReserveCardInDeck
from deck.regulations import DEFAULT_RULES
from deck.validation import baseline, setup_sizes, snapshot_deck, validate

from . import preparation_timer, sudden_death
from .automatic_services import automatic_observation, perform_automatic_command
from .game.engine import AutomaticGameEngine
from .models import SimulatorGameRecord
from .play_records import capture, load_replay
from .preparation_services import perform_simulator_preparation
from .simulator_services import create_simulator_session, serialize_simulator_session
from .test_automatic_engine import attack, base_state, defense, ruleset

GAME_START_COUNTER = {
    'id': 'test-game-start', 'label': '시작', 'kind': 'effect', 'mode': 'mandatory', 'timing': 'trigger',
    'visibility': 'public', 'active_zones': ['passive'], 'trigger': {'event': 'game_start'},
    'effects': [{'op': 'change_counter', 'player': {'controller': True}, 'counter': 'test_mark', 'amount': 2}],
}


class SuddenDeathSetupTests(TestCase):
    setUp_regulation = fixtures.RegulationTests.setUp

    def setUp(self):
        from .game.catalog import build_ruleset_snapshot
        from .models import RulesetRelease

        self.setUp_regulation()
        self.character.datas = {'hand': {'5000': 5, '1000': 9}}
        self.character.save()
        self.reserve = self.cards[20]
        ReserveCardInDeck.objects.create(deck=self.deck, card=self.reserve)
        self.guest = User.objects.create_user('guest')
        snapshot = build_ruleset_snapshot()
        snapshot['cards'][self.trait.code]['effect_definition'].setdefault('abilities', []).append(copy.deepcopy(GAME_START_COUNTER))
        release = RulesetRelease.objects.create(version='test-sudden', content_hash='d' * 64, snapshot=snapshot)
        patcher = patch('battlelog.automatic_services.automatic_mode_release', return_value=release)
        patcher.start()
        self.addCleanup(patcher.stop)

    def token(self, session, side):
        return session.player1_token if side == 'p1' else session.player2_token

    def prepare(self, session, side, action='ready', **extra):
        return perform_simulator_preparation(session, {
            'request_id': str(uuid.uuid4()), 'expected_version': session.document['preparation']['version'],
            'preparation_action': action, 'seat': side, 'seat_token': self.token(session, side), **extra,
        })

    def act(self, session, side, action_type):
        action = next(
            a for a in automatic_observation(session, side, include_state=False)['legal_actions'] if a['type'] == action_type
        )
        return perform_automatic_command(session, {
            'command_id': str(uuid.uuid4()), 'action_id': action['action_id'], 'expected_version': session.version,
            'seat': side, 'seat_token': self.token(session, side),
        })

    def start(self):
        session = create_simulator_session(
            'A', 'B', self.deck, self.deck, mode='automatic', seat_users={'p1': self.user.id, 'p2': self.guest.id},
        )
        for side in ('p1', 'p2'):
            session = self.prepare(session, side)
        for side in ('p1', 'p2'):
            session = self.act(session, side, 'confirm_opening_review')
        return session

    def knock_out(self, session, *, timed=False):
        """양쪽 체력이 0인 채로 배틀을 끝내 서든 데스에 들어간다."""
        if timed:
            session.document['preparation_seconds'] = preparation_timer.PREPARATION_SECONDS
        for player in session.document['state']['players'].values():
            player.update(hp=0, fp=3)
        session.save()
        session = self.act(session, 'p1', 'ready_card')
        return self.act(session, 'p2', 'ready_card')

    def chosen(self, session, side='p1', skip=0):
        """시작 패 9장을 뒤쪽 카드부터 직접 고른 배치."""
        active = copy.deepcopy(session.document['preparation']['players'][side]['active'])
        order = list(reversed(active['cards']))
        for index, row in enumerate(order):
            row.update(hand=int(index < 9 - skip), side=int(index >= 14))
        return active

    def test_double_knock_out_reopens_the_setup_of_the_same_game(self):
        session = self.start()
        priority = session.document['state']['priority_player']
        session = self.knock_out(session)

        preparation = session.document['preparation']
        self.assertEqual((preparation['status'], preparation['game_number']), ('editing', 1))
        self.assertFalse(any(player['ready'] for player in preparation['players'].values()))
        payload = serialize_simulator_session(session, 'p1', session.player1_token)
        self.assertEqual(payload['preparation']['sudden_death'], {'hand': {'p1': 9, 'p2': 9}, 'list': {'p1': 5, 'p2': 5}})
        self.assertEqual(payload['legal_actions'], [])
        self.assertFalse(payload['can_submit_commands'])
        # 하던 게임의 판을 보내므로 상대의 비공개 카드는 계속 가린다.
        self.assertTrue(all(card['hidden'] for card in payload['state']['players']['p2']['zones']['hand']))
        self.assertNotIn('random_seed', payload['state'])

        # 5장만 고른 처음 배치로는 시작할 수 없다.
        with self.assertRaisesMessage(ValueError, '정확히 9장'):
            self.prepare(session, 'p1')
        with self.assertRaisesMessage(ValueError, '정확히 9장'):
            self.prepare(session, 'p1', active=self.chosen(session, skip=1))

        hands = {}
        for side in ('p1', 'p2'):
            active = self.chosen(session, side)
            hands[side] = sorted(row['card_id'] for row in active['cards'] if row['hand'])
            session = self.prepare(session, side, active=active)

        state, engine = session.document['state'], session.document['state']['engine']
        self.assertEqual(session.document['preparation']['status'], 'playing')
        self.assertNotIn('sudden_death', session.document['preparation'])
        self.assertTrue(engine['sudden_death'])
        self.assertEqual(engine['sudden_death_turns_remaining'], 3)
        self.assertEqual((state['turn'], state['priority_player']), (1, priority))
        for side in ('p1', 'p2'):
            player = state['players'][side]
            self.assertEqual((player['hp'], player['fp']), (1000, 0))
            self.assertEqual(sorted(card['card_id'] for card in player['zones']['hand']), hands[side])
            self.assertEqual([len(player['zones'][zone]) for zone in ('list', 'side', 'battle', 'break')], [5, 6, 0, 0])

    def test_game_start_effects_run_again_after_both_check_the_opening_hands(self):
        session = self.start()
        self.assertEqual(session.document['state']['players']['p1']['passive_state']['test_mark']['count'], 2)
        session.document['state']['players']['p1']['passive_state']['test_mark']['count'] = 7
        session = self.knock_out(session)
        for side in ('p1', 'p2'):
            session = self.prepare(session, side, active=self.chosen(session, side))
        self.assertEqual(session.document['state']['engine']['startup_stage'], 'opening_review')
        self.assertFalse(session.document['state']['players']['p1']['passive_state'].get('test_mark', {}).get('count'))
        payload = serialize_simulator_session(session, 'p1', session.player1_token)
        self.assertFalse(any(card['hidden'] for card in payload['state']['players']['p2']['zones']['hand']))
        for side in ('p1', 'p2'):
            session = self.act(session, side, 'confirm_opening_review')
        state = session.document['state']
        self.assertEqual([state['players'][s]['passive_state']['test_mark']['count'] for s in ('p1', 'p2')], [2, 2])
        self.assertEqual(state['phase'], 'ready')

    def test_reserve_cards_can_be_swapped_in_but_not_another_deck(self):
        session = self.knock_out(self.start())
        with self.assertRaisesMessage(ValueError, '덱은'):
            self.prepare(session, 'p1', 'select_deck', deck_id=self.deck.id)
        active = self.chosen(session)
        active['cards'] = active['cards'][1:] + [{'card_id': self.reserve.id, 'count': 1, 'hand': 0, 'side': 1}]
        session = self.prepare(session, 'p1', active=active)
        session = self.prepare(session, 'p2', active=self.chosen(session, 'p2'))
        side = [card['card_id'] for card in session.document['state']['players']['p1']['zones']['side']]
        self.assertIn(self.reserve.id, side)

    def test_time_limit_fills_the_missing_hand_cards(self):
        session = self.knock_out(self.start(), timed=True)
        deadline = parse_datetime(session.document['preparation']['deadline'])
        self.assertGreater(deadline, timezone.now() + timedelta(seconds=80))
        with patch('battlelog.presence.simulator_presence_counts', return_value={'p1': 0, 'p2': 0}):
            session = preparation_timer.expire_preparation(session, now=deadline + timedelta(seconds=5))
        self.assertTrue(session.document['state']['engine']['sudden_death'])
        self.assertEqual([len(session.document['state']['players'][s]['zones']['hand']) for s in ('p1', 'p2')], [9, 9])
        self.assertEqual([len(session.document['state']['players'][s]['zones']['side']) for s in ('p1', 'p2')], [6, 6])

    def test_ai_seat_is_ready_at_once(self):
        session = self.start()
        session.player2_controller = 'ai'
        document = session.document
        document['state']['engine']['sudden_death_setup'] = True
        self.assertTrue(sudden_death.open_setup(session, document, session.ruleset_release.snapshot))
        human, ai = (document['preparation']['players'][side] for side in ('p1', 'p2'))
        self.assertFalse(human['ready'])
        self.assertTrue(ai['ready'])
        self.assertEqual([sum(row[key] for row in ai['active']['cards']) for key in ('hand', 'side')], [9, 6])
        self.assertTrue(validate(ai['registered'], stage='setup', active=ai['active'], sudden_death=True)['is_valid'])

    def test_one_record_covers_the_game_and_its_sudden_death(self):
        session = self.start()
        capture(session)
        session = self.knock_out(session)
        capture(session)
        for side in ('p1', 'p2'):
            session = self.prepare(session, side, active=self.chosen(session, side))
            capture(session)
        for side in ('p1', 'p2'):
            session = self.act(session, side, 'confirm_opening_review')
        capture(self.act(session, 'p1', 'concede'))
        record = SimulatorGameRecord.objects.get()
        self.assertEqual((record.status, record.winner), ('finished', 'p2'))
        frames = [frame['p1'] for frame in load_replay(record)]
        self.assertEqual({frame['preparation']['status'] for frame in frames}, {'playing'})
        self.assertTrue(any(frame['engine_status']['step'] == 'sudden_death_setup' for frame in frames))

    def test_finished_sudden_death_leads_to_a_normal_next_game(self):
        session = self.knock_out(self.start())
        for side in ('p1', 'p2'):
            session = self.prepare(session, side, active=self.chosen(session, side))
        for side in ('p1', 'p2'):
            session = self.act(session, side, 'confirm_opening_review')
        session = self.prepare(self.act(session, 'p1', 'concede'), 'p2', 'next_game')
        preparation = session.document['preparation']
        self.assertEqual(preparation['game_number'], 2)
        self.assertNotIn('sudden_death', preparation)
        self.assertEqual(sum(row['hand'] for row in preparation['players']['p1']['active']['cards']), 5)

    def test_practice_deals_the_hands_itself(self):
        session = self.start()
        session.document['practice'] = {'enabled': True}
        self.assertFalse(sudden_death.players_set_up(session.document))

    def test_side_deck_keeps_its_normal_size(self):
        registered = {**snapshot_deck(self.deck), 'regulation_rules': {**DEFAULT_RULES, 'reserve_limit': 1}}

        def setup(side_count):
            active = baseline(registered)
            for index, row in enumerate(active['cards']):
                row.update(hand=int(index < 9), side=int(index >= 20 - side_count))
            return validate(registered, stage='setup', active=active, sudden_death=True)

        self.assertTrue(setup(6)['is_valid'], setup(6)['issues'])
        # 리스트를 9장으로 채우고 사이드를 2장으로 줄이면 안 된다.
        self.assertEqual(
            [issue['message'] for issue in setup(2)['issues']], ['시작 리스트는 정확히 5장이어야 합니다. (현재 9장)'],
        )

    def test_hand_size_follows_the_limit_and_the_cards_that_can_be_placed(self):
        registered = snapshot_deck(self.deck)
        active = baseline(registered)
        self.assertEqual(setup_sizes(registered, active), (5, 9))
        self.assertEqual(setup_sizes(registered, active, sudden_death=True), (9, 5))
        # 특수 기술은 사이드에만 둘 수 있다. 사이드에 다 들어가면 그대로이고, 넘치면 리스트가 줄어든다.
        for row in active['cards'][:5]:
            registered['catalog'][str(row['card_id'])]['type'] = '특수'
        self.assertEqual(setup_sizes(registered, active, sudden_death=True), (9, 5))
        for row in active['cards'][5:8]:
            registered['catalog'][str(row['card_id'])]['type'] = '특수'
        self.assertEqual(setup_sizes(registered, active, sudden_death=True), (9, 3))
        self.assertTrue(validate(
            registered, stage='setup', sudden_death=True,
            active=preparation_timer.fill_setup(registered, active, sudden_death=True),
        )['is_valid'])


class HeadlessSuddenDeathTests(SimpleTestCase):
    """준비 화면이 없는 대전(훈련장·수읽기)에서도 게임 시작부터 다시 진행한다."""

    def engine(self):
        cards = {side: [attack(f'{side}-{n}', side) for n in range(20)] for side in ('p1', 'p2')}
        rules = ruleset(*cards['p1'], *cards['p2'])
        rules['cards']['TRAIT'] = {
            'code': 'TRAIT', 'name': '특성', 'type': '특성',
            'effect_definition': {**copy.deepcopy(rules['cards']['P1-0']['effect_definition']), 'abilities': [copy.deepcopy(GAME_START_COUNTER)]},
        }
        state = base_state(cards['p1'], cards['p2'])
        state['players']['p1']['zones']['passive'] = [{
            'instance_id': 'trait', 'kind': 'card', 'owner': 'p1', 'code': 'TRAIT', 'name': '특성', 'type': '특성', 'face_up': True,
        }]
        return AutomaticGameEngine.initialize(state, rules, seed='headless-sudden')

    def test_sudden_death_starts_after_the_running_effect_and_replays_game_start(self):
        engine = self.engine()
        engine.state['players']['p1']['passive_state']['test_mark']['count'] = 9
        engine.engine_state['modifiers'] = [{'duration': 'turn'}]
        engine.engine_state['shields']['p1'] = [{'amount': 500}]
        token = engine.create_token('p1', {'code': '', 'name': '토큰', 'zone': 'lumen'})
        for side in ('p1', 'p2'):
            engine.state['players'][side]['hp'] = 0
        engine._check_victory()
        # 처리 중이던 효과의 나머지는 새 게임이 아니라 끝난 판에 적용된다.
        engine.change_fp('p1', 5, source='effect')
        engine._continue()

        player = engine.state['players']['p1']
        self.assertEqual((player['hp'], player['fp']), (1000, 0))
        self.assertEqual(player['passive_state']['test_mark']['count'], 2)
        limit = len(player['zones']['hand'])
        self.assertEqual([len(player['zones'][zone]) for zone in ('list', 'side')], [14 - limit, 6])
        self.assertEqual(engine.engine_state['modifiers'], [])
        self.assertEqual(engine.engine_state['shields']['p1'], [])
        self.assertFalse(any(
            card.get('instance_id') == token['instance_id'] for cards in player['zones'].values() for card in cards
        ))
        self.assertEqual(sum(event['type'] == 'sudden_death_started' for event in engine.events), 1)


class ConsecutiveDefenseOverTests(SimpleTestCase):
    """디펜스 오버는 세 번째 배틀부터 조건이 이어지는 동안 배틀마다 발생한다(룰 9.4.2, Q&A 45)."""

    def test_defense_over_repeats_until_the_condition_breaks(self):
        p1 = [defense(f'p1-{n}', 'p1') for n in range(8)]
        p2 = [defense(f'p2-{n}', 'p2') for n in range(8)]
        engine = AutomaticGameEngine.initialize(
            base_state(p1, p2), ruleset(*p1, *p2), seed='defense-over-again', settings={'auto_advance_empty_phases': True},
        )

        def battle():
            before = sum(event['type'] == 'defense_over' for event in engine.events)
            turn = engine.state['turn']
            for side in ('p1', 'p2'):
                ready = next(a for a in engine.legal_actions(side) if a['type'] == 'ready_card')
                engine.submit_action(side, ready['action_id'])
            for _ in range(40):
                if engine.state['turn'] > turn and engine.state['phase'] == 'ready':
                    break
                side, action = next(
                    (side, action) for side in ('p1', 'p2') for action in engine.legal_actions(side)
                    if action['type'] in ('pass_phase', 'submit_decision')
                )
                options = action.get('options') or []
                engine.submit_action(side, action['action_id'], {'selected': [o['id'] for o in options[:action.get('minimum') or 0]]})
            return sum(event['type'] == 'defense_over' for event in engine.events) - before

        self.assertEqual([battle() for _ in range(5)], [0, 0, 1, 1, 1])
        self.assertEqual([len(engine.state['players'][side]['zones']['break']) for side in ('p1', 'p2')], [3, 3])

        # 조건이 한 번 깨지면 처음부터 다시 센다.
        quiet = {'p1': {'card': p1[0]}, 'p2': {'card': p2[0]}, 'defense_over_activity': False}
        self.assertTrue(engine._record_defense_over(quiet))
        self.assertFalse(engine._record_defense_over({**quiet, 'defense_over_activity': True}))
        self.assertEqual([engine._record_defense_over(quiet) for _ in range(4)], [False, False, True, True])
