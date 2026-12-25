"""Contract tests for the game client protocol (docs/PLAY_PROTOCOL.md).

Set ``LUMEN_PLAY_FIXTURE_DIR`` to also write the envelopes these tests produce
as JSON fixtures for ``play/`` (see scripts/export-play-fixtures.ps1).
"""

import copy
import inspect
import json
import os
import re
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.routing import URLRouter
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse

from .automatic_services import (
    advance_ai_session, ai_policy_payload,
    automatic_session_settings, initialize_automatic_document, perform_automatic_command,
)
from .game.ai import DEFAULT_POLICY_WEIGHTS
from .game.engine import ACTION_UI_KINDS, AutomaticGameEngine, IllegalAction
from .models import LumenSimulatorSession, RulesetRelease, SimulatorAIPolicy
from .play_protocol import PLAY_PROTOCOL_VERSION, validate_play_envelope
from .routing import websocket_urlpatterns
from .simulator_services import _filtered_event, _render_payload_markup, serialize_simulator_session
from .test_automatic_engine import attack, base_state, defense, ruleset


FIXED_NOW = datetime(2026, 11, 9, 12, 0, tzinfo=dt_timezone.utc)
ROLES = (('p1', 'p1-play-token'), ('p2', 'p2-play-token'), ('viewer', ''))


# Display data for the synthetic cards, so fixtures look like real cards once
# sanitize_automatic_state() fills visible cards from the release by card_id.
PLAY_CARD_DISPLAY = {
    'P1-STRIKE': (101, '섬광 베기', '상대에게 빠르게 파고드는 기본 공격.'),
    'P1-LOW': (102, '하단 쓸기', '하단을 노리는 묵직한 공격.'),
    'P1-GUARD': (103, '반사 방어', '상단 공격을 막아낸다.'),
    'P1-RUSH': (104, '돌진', '거리를 좁히며 몰아친다.'),
    'P1-LIST': (105, '연속 찌르기', '리스트에서 획득할 수 있는 공격.'),
    'P1-LIST2': (106, '회전 차기', '리스트에서 획득할 수 있는 공격.'),
    'P2-STRIKE': (201, '그림자 일격', '그림자 속에서 날아드는 공격.'),
    'P2-GUARD': (202, '철벽', '상단과 중단을 막아낸다.'),
    'P2-HEAVY': (203, '대지 가르기', '느리지만 강한 공격.'),
    'P2-LIST': (204, '암영 표창', '리스트에서 획득할 수 있는 공격.'),
}


def _play_cards():
    p1_hand = [
        attack('p1-strike', 'p1', code='P1-STRIKE', frame=4, damage=500),
        attack('p1-low', 'p1', code='P1-LOW', frame=6, damage=300, position='하단'),
        attack('p1-rush', 'p1', code='P1-RUSH', frame=5, damage=400, position='중단'),
        defense('p1-guard', 'p1'),
    ]
    p1_hand[3]['code'] = 'P1-GUARD'
    p2_hand = [
        attack('p2-strike', 'p2', code='P2-STRIKE', frame=5, damage=400),
        attack('p2-heavy', 'p2', code='P2-HEAVY', frame=8, damage=800, position='중단'),
        defense('p2-guard', 'p2', mid='방어'),
    ]
    p2_hand[2]['code'] = 'P2-GUARD'
    p1_list = [
        attack('p1-list', 'p1', code='P1-LIST', frame=3, damage=200),
        attack('p1-list2', 'p1', code='P1-LIST2', frame=7, damage=600, position='상단'),
    ]
    p2_list = [attack('p2-list', 'p2', code='P2-LIST', frame=3, damage=200)]
    for card in p1_list + p2_list:
        card['face_up'] = True
    for card in (*p1_hand, *p2_hand, *p1_list, *p2_list):
        card_id, name, text = PLAY_CARD_DISPLAY[card['code']]
        card.update({'card_id': card_id, 'name': name, 'text': text})
    return p1_hand, p2_hand, p1_list, p2_list


def _play_ruleset(cards, characters):
    snapshot = ruleset(*cards)
    for card in cards:
        snapshot['cards'][card['code']].update({
            'id': card['card_id'], 'text': card.get('text') or '',
            'ultimate': bool(card.get('ultimate')),
        })
    snapshot['characters'] = characters
    return snapshot


def _real_sample():
    """Real cards exported by ``manage.py export_play_sample`` (optional)."""
    path = os.environ.get('LUMEN_PLAY_SAMPLE')
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _play_scenario(sample=None):
    """Return (initial state, ruleset snapshot, card metadata by card_id).

    Effects are left empty so the scripted game stays deterministic; only the
    display data (names, stats, text, images) come from the real cards.
    """
    state = base_state()
    cards = []
    characters = {}
    if sample:
        metadata = sample['cards']
        for side in ('p1', 'p2'):
            source = sample['players'][side]
            player = state['players'][side]
            player.update({
                'name': source['name'], 'initial_hp': source['initial_hp'],
                'hp': source['initial_hp'], 'character': source['character'],
            })
            characters[str(source['character']['id'])] = source['ruleset_character']
            for zone, zone_cards in source['zones'].items():
                player['zones'][zone] = zone_cards
                cards.extend(zone_cards)
        return state, _play_ruleset(cards, characters), metadata

    p1_hand, p2_hand, p1_list, p2_list = _play_cards()
    zones = {'p1': {'hand': p1_hand, 'list': p1_list}, 'p2': {'hand': p2_hand, 'list': p2_list}}
    for side, character_id, name, color in (
        ('p1', 1, '하이토', '#e0654a'), ('p2', 2, '루나', '#5a7be0'),
    ):
        player = state['players'][side]
        player['name'] = f'{name} 플레이어'
        player['initial_hp'] = 5000
        player['character'] = {
            'id': character_id, 'name': name, 'color': color, 'img': None, 'icon_img': None,
        }
        characters[str(character_id)] = {'name': name, 'datas': {}}
        for zone, zone_cards in zones[side].items():
            player['zones'][zone] = zone_cards
            cards.extend(zone_cards)
    metadata = {
        str(card['card_id']): {
            key: card.get(key)
            for key in (
                'card_id', 'name', 'code', 'type', 'frame', 'damage', 'pos', 'special',
                'g_top', 'g_mid', 'g_bot', 'text', 'detail_text', 'ultimate',
            )
        } | {'img': None, 'img_sm': None}
        for card in cards
    }
    return state, _play_ruleset(cards, characters), metadata


class PayloadMarkupRenderingTests(SimpleTestCase):
    """다국어용 [[kind:slug]] 마크업이 화면으로 나가는 문자열에 남지 않는다."""

    def test_display_text_is_rendered_but_action_payload_is_echoed_verbatim(self):
        payload = {
            'state': {'players': {'p1': {'zones': {'hand': [{'text': '[[term_missing:charge_up]] 효과'}]}}}},
            'pending_decision': {
                'prompt': '[[unknown_kind:first_choice]]를 고르세요',
                'options': [{'id': 'opt-1', 'label': '[[token-card:spare_part]] 생성'}],
            },
            'preparation': {'players': {'p1': {'registered': {'catalog': {'7': {'text': '[[plain_slug]]'}}}}}},
            'legal_actions': [{
                'type': 'activate', 'label': '[[unknown_kind:boost_mode]] 발동',
                'payload': {'note': '[[keep:me]]'},
            }],
        }
        rendered = _render_payload_markup(payload)
        card = rendered['state']['players']['p1']['zones']['hand'][0]
        self.assertEqual(card['text'], '[[term_missing:charge_up]] 효과')
        self.assertEqual(card['text_label'], 'charge up 효과')
        catalog_card = rendered['preparation']['players']['p1']['registered']['catalog']['7']
        self.assertEqual(catalog_card['text_label'], 'plain slug')
        for raw in (card, catalog_card):
            raw.pop('text')
        text = json.dumps(
            {key: value for key, value in rendered.items() if key != 'legal_actions'},
            ensure_ascii=False,
        )
        self.assertNotIn('[[', text)
        self.assertIn('first choice', rendered['pending_decision']['prompt'])
        self.assertEqual(rendered['pending_decision']['options'][0]['id'], 'opt-1')
        action = rendered['legal_actions'][0]
        self.assertNotIn('[[', action['label'])
        self.assertEqual(action['payload'], {'note': '[[keep:me]]'})
        # 원본은 바꾸지 않는다(세션 문서를 그대로 넘겨받는 경우가 있다).
        self.assertIn('[[', payload['pending_decision']['prompt'])


class PlayActionUiTableTests(SimpleTestCase):
    def test_every_dispatched_action_type_has_an_ui_kind(self):
        source = inspect.getsource(AutomaticGameEngine._dispatch)
        dispatched = set(re.findall(r"action_type == '([a-z_]+)'", source))
        for group in re.findall(r"action_type in \{([^}]*)\}", source):
            dispatched.update(re.findall(r"'([a-z_]+)'", group))

        self.assertTrue(dispatched)
        self.assertEqual(sorted(dispatched - set(ACTION_UI_KINDS)), [])

    def test_card_action_without_a_card_is_shown_as_a_button(self):
        # 시크릿 타임(Q-AUTO-007): 무작위 뒷면 캐치는 캐치를 정한 뒤에 카드를 뽑는다.
        engine = AutomaticGameEngine.initialize(base_state(), ruleset(), seed='random-catch-ui')
        [action] = engine._with_action_ui('p1', [engine._action(
            'play_catch_card', label='무작위 뒷면 카드로 캐치', payload={'random_pick': True},
        )])
        self.assertEqual(action['ui'], {'kind': 'secondary', 'cards': []})


class PlayPrivateEventTests(SimpleTestCase):
    def test_hidden_card_move_keeps_zones_but_not_identity(self):
        event = {
            'id': 'e1', 'type': 'card_moved', 'actor': 'p1', 'visibility': 'private',
            'payload': {
                'card_instance_id': 'secret-id', 'card_id': 7, 'card_code': 'SECRET',
                'card_label': '비밀 카드', 'reason': 'effect',
                'from_player': 'p1', 'from_zone': 'hand',
                'to_player': 'p1', 'to_zone': 'list',
            },
            'created_at': FIXED_NOW.isoformat(),
        }

        filtered = _filtered_event(event, base_state(), 'p2')

        self.assertEqual(filtered['type'], 'private_event')
        self.assertEqual(filtered['payload'], {
            'redacted': True, 'event_type': 'card_moved',
            'from_player': 'p1', 'from_zone': 'hand',
            'to_player': 'p1', 'to_zone': 'list',
        })
        self.assertEqual(_filtered_event(event, base_state(), 'p1')['payload']['card_label'], '비밀 카드')

    def test_unlisted_private_event_type_is_fully_redacted(self):
        event = {
            'id': 'e2', 'type': 'yohan_declare', 'actor': 'p1', 'visibility': 'private',
            'payload': {'declaration': 'secret'}, 'created_at': FIXED_NOW.isoformat(),
        }

        filtered = _filtered_event(event, base_state(), 'viewer')

        self.assertEqual(filtered['payload'], {'redacted': True})


class PlayEnvelopeContractTests(TestCase):
    max_steps = 24

    def setUp(self):
        state, snapshot, self.card_metadata = _play_scenario(_real_sample())
        self.release = RulesetRelease.objects.create(
            version='play-protocol-v1',
            snapshot=snapshot,
            content_hash='b' * 64,
            source_manifest={},
        )
        with patch('django.utils.timezone.now', return_value=FIXED_NOW):
            document = initialize_automatic_document(state, self.release, seed='play-protocol')
        self.session = LumenSimulatorSession.objects.create(
            view_token='play-protocol-view',
            player1_token=ROLES[0][1],
            player2_token=ROLES[1][1],
            mode=LumenSimulatorSession.MODE_AUTOMATIC,
            player1_controller=LumenSimulatorSession.CONTROLLER_HUMAN,
            player2_controller=LumenSimulatorSession.CONTROLLER_HUMAN,
            ruleset_release=self.release,
            document=document,
        )

    def envelopes(self):
        return {
            role: serialize_simulator_session(self.session, role, token)
            for role, token in ROLES
        }

    def choose(self, envelope):
        actions = envelope['legal_actions']
        for kind in ('decision', 'card', 'primary', 'secondary'):
            action = next((item for item in actions if item['ui']['kind'] == kind), None)
            if action is None:
                continue
            selections = {}
            if kind == 'decision':
                decision = envelope['pending_decision'] or {}
                default = decision.get('default') or []
                minimum = max(1, int(decision.get('minimum') or 1))
                selections = {'selected': default or [
                    option['id'] for option in (action.get('options') or [])[:minimum]
                ]}
            return action, selections
        return None, None

    def play(self):
        """Yield (step, envelopes) until the game ends or max_steps is hit."""
        for step in range(self.max_steps):
            with patch('django.utils.timezone.now', return_value=FIXED_NOW):
                envelopes = self.envelopes()
            yield step, envelopes
            if envelopes['viewer']['engine_status'].get('status') != 'running':
                return
            for role, token in ROLES[:2]:
                action, selections = self.choose(envelopes[role])
                if action is not None:
                    break
            else:
                return
            with patch('django.utils.timezone.now', return_value=FIXED_NOW):
                self.session = perform_automatic_command(self.session, {
                    'command_id': f'play-step-{step}',
                    'action_id': action['action_id'],
                    'expected_version': self.session.version,
                    'selections': selections,
                    'seat': role, 'seat_token': token,
                })

    def test_scripted_game_envelopes_satisfy_the_contract(self):
        fixture_dir = os.environ.get('LUMEN_PLAY_FIXTURE_DIR')
        seen_kinds = set()
        seen_phases = set()
        hidden_moves = 0
        steps = 0
        for step, envelopes in self.play():
            steps += 1
            for role, envelope in envelopes.items():
                errors = validate_play_envelope(envelope)
                self.assertEqual(errors, [], f'step {step} role {role}: {errors[:5]}')
                self.assertEqual(envelope['protocol_version'], PLAY_PROTOCOL_VERSION)
                seen_kinds.update(action['ui']['kind'] for action in envelope['legal_actions'])
                seen_phases.add(envelope['state']['phase'])
                if role == 'viewer':
                    self.assertEqual(envelope['legal_actions'], [])
                    hidden_moves += sum(
                        1 for event in envelope['events']
                        if event['payload'].get('event_type') == 'card_moved'
                    )
            if fixture_dir:
                self.write_fixture(Path(fixture_dir), step, envelopes)

        self.assertGreater(steps, 3)
        self.assertTrue({'card', 'primary'} <= seen_kinds, seen_kinds)
        self.assertTrue({'lumen', 'ready'} <= seen_phases, seen_phases)
        self.assertGreater(hidden_moves, 0)

    def test_card_refs_point_at_the_acting_players_own_cards(self):
        for _step, envelopes in self.play():
            for role in ('p1', 'p2'):
                for action in envelopes[role]['legal_actions']:
                    for ref in action['ui']['cards']:
                        self.assertEqual(ref['owner'], role, action['type'])
                        self.assertIn('instance_id', ref)

    def write_fixture(self, directory, step, envelopes):
        directory.mkdir(parents=True, exist_ok=True)
        if step == 0:
            # Same shape as GET simulator/<token>/card-metadata/ → {"cards": {...}}
            (directory / 'cards.json').write_text(
                json.dumps({'cards': self.card_metadata}, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8',
            )
        phase = envelopes['viewer']['state']['phase']
        engine_step = envelopes['viewer']['engine_status'].get('step') or 'none'
        name = f'step-{step:02d}-{phase}-{engine_step}.json'
        (directory / name).write_text(
            json.dumps(envelopes, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
            encoding='utf-8',
        )


class PlayBundleExportTests(TestCase):
    def test_bundle_export_refuses_without_a_validated_release(self):
        with self.assertRaisesMessage(CommandError, '자동 룰셋'):
            call_command('export_play_bundle', out=os.devnull)


class PlayClockBroadcastTests(TransactionTestCase):
    """A seat's state read that settles an elapsed timer must reach every client."""

    def setUp(self):
        p1_card = attack('clock-p1-card', 'p1', code='CLOCK-P1')
        p2_card = attack('clock-p2-card', 'p2', code='CLOCK-P2')
        release = RulesetRelease.objects.create(
            version='play-clock-v1', snapshot=ruleset(p1_card, p2_card),
            content_hash='c' * 64, source_manifest={},
        )
        document = initialize_automatic_document(
            base_state([p1_card], [p2_card]), release, seed='play-clock',
            settings=automatic_session_settings(ready_timeout_seconds=15, effect_timeout_seconds=None),
        )
        session = LumenSimulatorSession.objects.create(
            view_token='play-clock-view', player1_token='clock-p1', player2_token='clock-p2',
            mode=LumenSimulatorSession.MODE_AUTOMATIC, ruleset_release=release, document=document,
        )
        # 게임 시작 효과 전에 양쪽이 서로의 시작 패를 확인한다.
        for seat, token in (('p1', 'clock-p1'), ('p2', 'clock-p2')):
            envelope = serialize_simulator_session(session, seat, token)
            confirm = next(action for action in envelope['legal_actions'] if action['type'] == 'confirm_opening_review')
            session = perform_automatic_command(session, {
                'command_id': f'clock-review-{seat}', 'action_id': confirm['action_id'],
                'expected_version': session.version, 'selections': {},
                'seat': seat, 'seat_token': token,
            })
        envelope = serialize_simulator_session(session, 'p1', 'clock-p1')
        ready = next(action for action in envelope['legal_actions'] if action['type'] == 'ready_card')
        session = perform_automatic_command(session, {
            'command_id': 'clock-ready', 'action_id': ready['action_id'],
            'expected_version': session.version, 'selections': {},
            'seat': 'p1', 'seat_token': 'clock-p1',
        })
        clock = session.document['state']['engine']['clock']
        self.assertEqual(clock['owner'], 'p2')
        # p2's ready timer ran out while nobody was asking for the state.
        clock['deadline'] = '2000-01-01T00:00:00+00:00'
        session.save(update_fields=['document'])
        self.version = session.version

    def test_settling_a_timer_on_connect_notifies_spectators(self):
        # 두 접속이 스레드 둘에서 접속 표시를 함께 쓰면 메모리 SQLite가 가끔 'table is locked'를 낸다.
        # 여기서 보려는 것은 타이머 정산 알림이므로 접속 표시는 기록하지 않는다.
        with patch('battlelog.consumers.register_presence'), patch('battlelog.consumers.unregister_presence'):
            async_to_sync(self._exercise)()

    async def _exercise(self):
        app = URLRouter(websocket_urlpatterns)
        viewer = WebsocketCommunicator(app, '/ws/battlelog/simulator/play-clock-view/')
        self.assertTrue((await viewer.connect())[0])
        try:
            first = await viewer.receive_json_from(timeout=2)
            self.assertEqual(first['type'], 'state')
            self.assertEqual(first['state']['version'], self.version)

            seat = WebsocketCommunicator(app, '/ws/battlelog/simulator/play-clock-view/?seat=p2&seat_token=clock-p2')
            self.assertTrue((await seat.connect())[0])
            try:
                for _attempt in range(6):
                    message = await viewer.receive_json_from(timeout=2)
                    if message['type'] == 'state_dirty':
                        break
                else:
                    self.fail('관전자가 state_dirty를 받지 못했습니다.')
                self.assertGreater(message['version'], self.version)
            finally:
                await seat.disconnect()
        finally:
            await viewer.disconnect()


class AiTimeoutSettlementTests(TransactionTestCase):
    """레디 시간 초과 정산으로 AI 좌석에 선택이 생기면 AI가 바로 처리해야 한다.

    마감 직후 도착한 사람의 명령은 정산 때문에 거절되는데, 예전에는 그 경로에서 AI를
    진행하지 않아 AI가 ``no_response_card`` 선택 중으로 새로고침 전까지 멈췄다.
    """

    def setUp(self):
        p1_cards = [attack('ai-to-p1-a', 'p1', code='AITO-P1A'), attack('ai-to-p1-b', 'p1', code='AITO-P1B')]
        p2_cards = [attack('ai-to-p2-a', 'p2', code='AITO-P2A'), attack('ai-to-p2-b', 'p2', code='AITO-P2B')]
        release = RulesetRelease.objects.create(
            version='ai-timeout-v1', snapshot=ruleset(*p1_cards, *p2_cards),
            content_hash='e' * 64, source_manifest={},
        )
        document = initialize_automatic_document(
            base_state(p1_cards, p2_cards), release, seed='ai-timeout',
            settings=automatic_session_settings(ready_timeout_seconds=10),
        )
        # TransactionTestCase는 테스트마다 마이그레이션 데이터를 지우므로 정책을 직접 만든다.
        policy = SimulatorAIPolicy.objects.create(
            name='Timeout AI', version='ai-timeout-policy', weights=copy.deepcopy(DEFAULT_POLICY_WEIGHTS),
        )
        document['ai_policy'] = ai_policy_payload(policy)
        session = LumenSimulatorSession.objects.create(
            view_token='ai-timeout-view', player1_token='ai-timeout-p1', player2_token='ai-timeout-p2',
            mode=LumenSimulatorSession.MODE_AUTOMATIC,
            player2_controller=LumenSimulatorSession.CONTROLLER_AI,
            ruleset_release=release, ai_policy=policy, document=document,
        )
        envelope = serialize_simulator_session(session, 'p1', 'ai-timeout-p1')
        confirm = next(action for action in envelope['legal_actions'] if action['type'] == 'confirm_opening_review')
        session = perform_automatic_command(session, {
            'command_id': 'ai-timeout-review', 'action_id': confirm['action_id'],
            'expected_version': session.version, 'selections': {},
            'seat': 'p1', 'seat_token': 'ai-timeout-p1',
        })
        session = advance_ai_session(session)
        engine_state = session.document['state']['engine']
        self.assertEqual(session.document['state']['phase'], 'ready')
        self.assertIn('p2', engine_state['ready_cards'])
        self.assertEqual(engine_state['clock']['owner'], 'p1')
        # p1이 레디하려던 행동. 마감이 지난 뒤에 도착한다.
        envelope = serialize_simulator_session(session, 'p1', 'ai-timeout-p1')
        ready = next(action for action in envelope['legal_actions'] if action['type'] == 'ready_card')
        self.late_command = {
            'command_id': 'ai-timeout-late-ready', 'action_id': ready['action_id'],
            'expected_version': session.version, 'selections': {},
        }

    def expire_p1_ready_clock(self):
        session = LumenSimulatorSession.objects.get(view_token='ai-timeout-view')
        session.document['state']['engine']['clock']['deadline'] = '2000-01-01T00:00:00+00:00'
        session.save(update_fields=['document'])
        return session.version

    def assert_ai_resolved_no_response_choice(self, expired_version):
        session = LumenSimulatorSession.objects.get(view_token='ai-timeout-view')
        self.assertEqual(session.mode, LumenSimulatorSession.MODE_AUTOMATIC)
        requested = [
            event for event in session.document['events']
            if event.get('type') == 'decision_requested'
            and (event.get('payload') or {}).get('kind') == 'no_response_card'
        ]
        self.assertTrue(requested, '시간 초과 정산이 AI 좌석에 강제 레디 선택을 만들지 않았습니다.')
        pending = session.document['state']['engine'].get('pending_decision') or {}
        self.assertNotEqual(
            (pending.get('owner'), pending.get('kind')), ('p2', 'no_response_card'),
            'AI가 강제 레디 선택을 처리하지 않고 멈췄습니다.',
        )
        # 정산(+1) 뒤에 AI 명령이 적어도 하나 더 실행되었다.
        self.assertGreaterEqual(session.version, expired_version + 2)

    def test_late_http_command_still_lets_ai_resolve_timeout_choice(self):
        expired_version = self.expire_p1_ready_clock()
        response = self.client.post(
            reverse('battlelog:simulatorCommand', kwargs={'view_token': 'ai-timeout-view'}),
            data=json.dumps({**self.late_command, 'seat': 'p1', 'seat_token': 'ai-timeout-p1'}),
            content_type='application/json',
        )
        self.assertIn(response.status_code, (400, 409))
        self.assertIn(response.json().get('code'), ('stale_state', 'illegal_action'))
        self.assert_ai_resolved_no_response_choice(expired_version)

    def test_late_socket_command_still_lets_ai_resolve_timeout_choice(self):
        async_to_sync(self._exercise_socket)()

    async def _exercise_socket(self):
        app = URLRouter(websocket_urlpatterns)
        seat = WebsocketCommunicator(app, '/ws/battlelog/simulator/ai-timeout-view/?seat=p1&seat_token=ai-timeout-p1')
        self.assertTrue((await seat.connect())[0])
        try:
            first = await seat.receive_json_from(timeout=2)
            self.assertEqual(first['type'], 'state')
            # 접속 때 상태를 읽은 뒤에 마감이 지난다(클라이언트가 아직 다시 묻지 않음).
            expired_version = await database_sync_to_async(self.expire_p1_ready_clock)()
            await seat.send_json_to({
                'type': 'command', 'request_id': 'late-ready', 'payload': self.late_command,
            })
            for _attempt in range(10):
                message = await seat.receive_json_from(timeout=2)
                if message.get('request_id') == 'late-ready':
                    break
            else:
                self.fail('늦은 명령에 대한 응답을 받지 못했습니다.')
            self.assertEqual(message['type'], 'error')
            self.assertIn(message.get('code'), ('stale_state', 'illegal_action'))
            await database_sync_to_async(self.assert_ai_resolved_no_response_choice)(expired_version)
        finally:
            await seat.disconnect()


class ReconnectAfterInFlightCommandTests(TransactionTestCase):
    """퀵 매치 도중 명령을 보낸 직후 연결이 끊겼다가 다시 붙어도 계속 둘 수 있어야 한다.

    응답(ack)을 받기 전에 끊기면 클라이언트는 명령이 서버에 닿았는지 모른다. 다시 붙은
    좌석은 접속 직후 받은 상태로 이어 가야 하고, 그 상태에는 다음 행동(레디·효과 선언)이
    들어 있어야 한다. 예전 클라이언트는 끊기기 전 예측을 버리지 않아 이 행동 목록을 비웠다.
    """

    VIEW = 'reconnect-view'
    TOKENS = {'p1': 'reconnect-p1', 'p2': 'reconnect-p2'}

    def setUp(self):
        p1_cards = [attack('rc-p1-a', 'p1', code='RC-P1A'), attack('rc-p1-b', 'p1', code='RC-P1B')]
        p2_cards = [attack('rc-p2-a', 'p2', code='RC-P2A'), attack('rc-p2-b', 'p2', code='RC-P2B')]
        release = RulesetRelease.objects.create(
            version='reconnect-v1', snapshot=ruleset(*p1_cards, *p2_cards),
            content_hash='f' * 64, source_manifest={},
        )
        document = initialize_automatic_document(
            base_state(p1_cards, p2_cards), release, seed='reconnect',
            settings=automatic_session_settings(ready_timeout_seconds=10, effect_timeout_seconds=30),
        )
        document['match'] = {'format': 'single'}
        session = LumenSimulatorSession.objects.create(
            view_token=self.VIEW, player1_token=self.TOKENS['p1'], player2_token=self.TOKENS['p2'],
            mode=LumenSimulatorSession.MODE_AUTOMATIC, ruleset_release=release, document=document,
        )
        for seat, token in self.TOKENS.items():
            envelope = serialize_simulator_session(session, seat, token)
            confirm = next(action for action in envelope['legal_actions'] if action['type'] == 'confirm_opening_review')
            session = perform_automatic_command(session, {
                'command_id': f'reconnect-review-{seat}', 'action_id': confirm['action_id'],
                'expected_version': session.version, 'selections': {},
                'seat': seat, 'seat_token': token,
            })
        self.assertEqual(session.document['state']['phase'], 'ready')

    def url(self, seat):
        return f'/ws/battlelog/simulator/{self.VIEW}/?seat={seat}&seat_token={self.TOKENS[seat]}'

    @staticmethod
    async def receive_until(communicator, predicate, attempts=12):
        for _attempt in range(attempts):
            message = await communicator.receive_json_from(timeout=2)
            if predicate(message):
                return message
        raise AssertionError('기다린 메시지를 받지 못했습니다.')

    def test_seat_can_keep_playing_after_reconnecting_mid_command(self):
        async_to_sync(self._exercise)()

    async def _exercise(self):
        app = URLRouter(websocket_urlpatterns)
        p1 = WebsocketCommunicator(app, self.url('p1'))
        self.assertTrue((await p1.connect())[0])
        first = await p1.receive_json_from(timeout=2)
        self.assertEqual(first['type'], 'state')
        ready = next(action for action in first['state']['legal_actions'] if action['type'] == 'ready_card')
        in_flight = {
            'command_id': 'reconnect-ready-p1', 'action_id': ready['action_id'],
            'expected_version': first['state']['version'], 'selections': {},
        }
        await p1.send_json_to({'type': 'command', 'request_id': 'in-flight', 'payload': in_flight})
        # 명령은 서버에 닿았지만 클라이언트는 ack를 처리하기 전에 끊긴다.
        await self.receive_until(p1, lambda message: message.get('request_id') == 'in-flight')
        await p1.disconnect()

        p1 = WebsocketCommunicator(app, self.url('p1'))
        self.assertTrue((await p1.connect())[0])
        p2 = None
        try:
            again = await p1.receive_json_from(timeout=2)
            self.assertEqual(again['type'], 'state')
            self.assertEqual(again['state']['role'], 'p1')
            # 끊기기 전 명령이 반영된 최신 상태를 받는다.
            self.assertGreater(again['state']['version'], first['state']['version'])
            # 끊기기 전 화면으로 같은 행동을 다시 보내면 최신 상태와 함께 거절된다.
            await p1.send_json_to({'type': 'command', 'request_id': 'replayed', 'payload': {
                **in_flight, 'command_id': 'reconnect-ready-p1-retry',
            }})
            refused = await self.receive_until(p1, lambda message: message.get('request_id') == 'replayed')
            self.assertEqual(refused['type'], 'error')
            self.assertIn(refused.get('code'), ('stale_state', 'illegal_action'))

            p2 = WebsocketCommunicator(app, self.url('p2'))
            self.assertTrue((await p2.connect())[0])
            p2_state = await self.receive_until(p2, lambda message: message['type'] == 'state')
            p2_ready = next(action for action in p2_state['state']['legal_actions'] if action['type'] == 'ready_card')
            await p2.send_json_to({'type': 'command', 'request_id': 'p2-ready', 'payload': {
                'command_id': 'reconnect-ready-p2', 'action_id': p2_ready['action_id'],
                'expected_version': p2_state['state']['version'], 'selections': {},
            }})
            acked = await self.receive_until(p2, lambda message: message.get('request_id') == 'p2-ready')
            self.assertEqual(acked['type'], 'command_ack', acked)

            # 다시 붙은 p1 소켓도 새 소식을 받고, 받은 상태로 다음 행동을 할 수 있다.
            await self.receive_until(p1, lambda message: message['type'] == 'state_dirty')
            await p1.send_json_to({'type': 'state', 'request_id': 'after-ready'})
            latest = await self.receive_until(p1, lambda message: message.get('request_id') == 'after-ready')
            self.assertEqual(latest['state']['engine_status']['status'], 'running')
            playable = [action for action in latest['state']['legal_actions'] if action['type'] != 'concede']
            self.assertTrue(playable, '다시 붙은 좌석에 할 수 있는 행동이 없습니다.')
            action = playable[0]
            selections = {'selected': [action['options'][0]['id']]} if action.get('options') else {}
            await p1.send_json_to({'type': 'command', 'request_id': 'p1-next', 'payload': {
                'command_id': 'reconnect-next-p1', 'action_id': action['action_id'],
                'expected_version': latest['state']['version'], 'selections': selections,
            }})
            result = await self.receive_until(p1, lambda message: message.get('request_id') == 'p1-next')
            self.assertEqual(result['type'], 'command_ack', result)
        finally:
            await p1.disconnect()
            if p2 is not None:
                await p2.disconnect()


class GetPhaseSkipRuleTests(SimpleTestCase):
    """Comprehensive rules 4.5.3: only a hand at the hand limit may skip the get action."""

    def engine(self, hand_size):
        from datetime import datetime, timezone as tz

        hand = [attack(f'get-hand-{index}', 'p1') for index in range(hand_size)]
        listed = attack('get-list', 'p1')
        listed['face_up'] = True
        state = base_state(hand, [])
        state['players']['p1']['zones']['list'] = [listed]
        state['players']['p1']['character'] = {'id': 1, 'name': 'Get', 'hand_table': {'5000': 4}}
        engine = AutomaticGameEngine.initialize(
            state, ruleset(*hand, listed), now=datetime(2026, 11, 9, tzinfo=tz.utc), seed='get-skip',
        )
        engine.state['phase'] = 'get'
        engine.engine_state.update({'step': 'get_actions', 'current_actor': 'p1', 'get_order': ['p1'], 'get_done': []})
        return engine

    def types(self, engine):
        return [action['type'] for action in engine.legal_actions('p1')]

    def test_below_the_hand_limit_the_card_must_be_taken(self):
        types = self.types(self.engine(hand_size=2))
        self.assertIn('select_get_card', types)
        self.assertNotIn('pass_phase', types)

    def test_at_the_hand_limit_the_get_may_be_skipped(self):
        types = self.types(self.engine(hand_size=4))
        self.assertIn('select_get_card', types)
        self.assertIn('pass_phase', types)


class DecisionDestinationTests(SimpleTestCase):
    """ui.to_zone tells the game client where chosen cards go (drag and drop)."""

    def destination(self, continuation):
        engine = AutomaticGameEngine.initialize(base_state(), ruleset(), seed='destination')
        return engine._decision_destination({'continuation': continuation})

    def test_known_moves(self):
        self.assertEqual(self.destination({'type': 'hand_limit_discard'}), 'list')
        # 버리기는 카드마다 정한다(특수 기술 → 브레이크 존, 그 밖 → 리스트).
        self.assertEqual(self.destination({'type': 'play_cost', 'cost': {'operation': 'discard'}}), 'discard')
        for kind in ('defense_cost', 'combo_speed_cost', 'battle_reveal_play_cost'):
            self.assertEqual(self.destination({'type': kind, 'cost': {'operation': 'move_card', 'to_zone': 'lumen'}}), 'lumen')
        self.assertEqual(self.destination({'type': 'effect_choice', 'effects': [{'op': 'force_ready'}]}), 'battle')
        self.assertEqual(self.destination({'type': 'play_cost', 'cost': {'operation': 'move_card', 'to_zone': 'lumen'}}), 'lumen')
        self.assertEqual(self.destination({'type': 'effect_choice', 'effects': [
            {'op': 'request_amount'}, {'op': 'move_card', 'to_zone': 'lumen'},
        ]}), 'lumen')
        self.assertEqual(self.destination({'type': 'effect_choice', 'effects': [{'op': 'break_card'}]}), 'break')

    def test_discard_hint_is_per_card(self):
        normal = attack('discard-normal', 'p1')
        special = attack('discard-special', 'p1')
        special['type'] = '특수'
        engine = AutomaticGameEngine.initialize(base_state([normal, special], []), ruleset(normal, special), seed='discard-hint')
        options = [{'id': 'discard-normal'}, {'id': 'discard-special'}]
        engine._attach_option_ui('p1', options, 'discard')
        self.assertEqual([option['ui']['to_zone'] for option in options], ['list', 'break'])

    def test_side_replenishment_moves_side_to_list(self):
        self.assertEqual(self.destination({'type': 'break_replenish'}), 'list')
        spare = attack('side-spare', 'p1')
        state = base_state()
        state['players']['p1']['zones']['side'] = [spare]
        engine = AutomaticGameEngine.initialize(state, ruleset(spare), seed='replenish')
        engine._start_break_replenishment('p1')
        options = {option['id']: option for option in engine.observe('p1')['pending_decision']['options']}
        self.assertEqual(options['side-spare']['ui']['card']['zone'], 'side')
        self.assertEqual(options['side-spare']['ui']['to_zone'], 'list')
        # "보충하지 않음"은 카드가 아니므로 도착 존이 없다(위쪽 안내의 버튼).
        self.assertEqual(options['decline']['ui'], {})

    def test_unknown_moves_have_no_hint(self):
        self.assertIsNone(self.destination({'type': 'optional_effect'}))
        self.assertIsNone(self.destination({'type': 'effect_choice', 'effects': [{'op': 'reveal'}]}))


class ComboWithoutPairDoesNotStallTests(SimpleTestCase):
    """A Combo judgment without a legal two-card pair must not freeze the match.

    The empty Combo is closed through the combo_end pipeline; the engine has to
    keep going afterwards (previously it stopped with no legal action for anyone).
    """

    def act(self, engine, role, action_type):
        action = next(item for item in engine.legal_actions(role) if item['type'] == action_type)
        engine.submit_action(role, action['action_id'])

    def test_match_continues_after_skipped_combo(self):
        from datetime import datetime, timezone as tz

        fast = attack('combo-fast', 'p1', frame=3, damage=300, counter='콤보')
        slow = attack('combo-slow', 'p2', frame=9, damage=300)
        engine = AutomaticGameEngine.initialize(
            base_state([fast], [slow]), ruleset(fast, slow),
            now=datetime(2026, 11, 10, tzinfo=tz.utc), seed='combo-without-pair',
        )
        self.act(engine, 'p1', 'pass_phase')
        self.act(engine, 'p2', 'pass_phase')
        self.act(engine, 'p1', 'ready_card')
        self.act(engine, 'p2', 'ready_card')

        self.assertTrue(any(
            event['type'] == 'combo_skipped'
            and event['payload'].get('reason') == 'normal_combo_requires_two_cards'
            for event in engine.events
        ))
        self.assertNotEqual(engine.engine_state.get('step'), 'combo_end')
        self.assertIsNone(engine.engine_state.get('pipeline'))
        playable = [
            action['type']
            for role in ('p1', 'p2')
            for action in engine.legal_actions(role)
            if action['type'] != 'concede'
        ]
        self.assertTrue(playable, engine.engine_state.get('step'))


class UnavailableBranchOptionTests(TestCase):
    """막혀서 고를 수 없는 효과 선택지는 사라지지 않고 이유와 함께 보인다(제출은 여전히 불가)."""

    def test_blocked_break_option_is_shown_with_reason(self):
        technique = attack('nya-tech', 'p1')
        technique['character_key'] = 'nya'
        technique['face_up'] = True
        shield = attack('exceed', 'p1')
        shield.update({'name': '프로토콜: 익시드', 'character_key': 'nya', 'face_up': True})
        state = base_state([attack('spare-a', 'p1'), attack('spare-b', 'p1')], [])
        state['players']['p1']['zones']['lumen'] = [technique, shield]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(technique, shield),
            now=datetime(2026, 11, 10, tzinfo=dt_timezone.utc), seed="unavailable-branch",
        )
        engine.engine_state.setdefault('replacements', []).append({
            'op': 'prevent', 'kind': 'break', 'player': 'p1',
            'where': {'character_key': 'nya'}, 'target_zones': ['lumen'],
            'duration': 'continuous', 'controller_only': True, 'scope': 'all',
            'controller': 'p1', 'source': 'exceed',
        })
        break_selector = {
            'kind': 'card', 'player': {'controller': True}, 'zones': ['lumen'],
            'min': 1, 'max': 1, 'where': {'character_key': 'nya', 'is_technique': True},
            'as_operation': 'break_card',
        }
        send_selector = {
            'kind': 'card', 'player': {'controller': True}, 'zones': ['hand'],
            'min': 2, 'max': 2, 'where': {'is_technique': True},
        }
        engine.resolver.execute_effects([{
            'op': 'choose_effect', 'player': {'controller': True}, 'prompt': '유지 비용',
            'options': [
                {'id': 'break_nya', 'label': '루멘 존의 냐 기술 브레이크',
                 'selector_available': break_selector, 'effects': []},
                {'id': 'send_two', 'label': '기술 2장 이동',
                 'selector_available': send_selector, 'effects': []},
            ],
        }], {'controller': 'p1', 'source_card_instance_id': 'exceed'})

        decision = engine.observe('p1')['pending_decision']
        self.assertEqual([option['id'] for option in decision['options']], ['send_two'])
        self.assertEqual(decision['unavailable_options'], [{
            'id': 'break_nya', 'label': '루멘 존의 냐 기술 브레이크',
            'reason': '「프로토콜: 익시드」 효과로 브레이크할 수 없습니다.',
        }])
        with self.assertRaises(IllegalAction):
            engine._submit_decision('p1', decision['id'], ['break_nya'])


class ComboPairPresentedTogetherTests(SimpleTestCase):
    """1·2콤보는 함께 배틀 존에 놓인 뒤 각각의 효과를 처리한다(2콤보가 손패에 남아 있지 않는다)."""

    def setup_combo(self):
        starter = attack('pair-starter', 'p1', frame=5, hit='콤보')
        first = attack('pair-first', 'p1', frame=5)
        second = attack('pair-second', 'p1', frame=6)
        opposing = attack('pair-opposing', 'p2', frame=7)
        state = base_state([], [])
        state['phase'] = 'battle'
        state['players']['p1']['zones']['battle'] = [starter]
        state['players']['p1']['zones']['hand'] = [first, second]
        state['players']['p2']['zones']['battle'] = [opposing]
        engine = AutomaticGameEngine.initialize(
            state, ruleset(starter, first, second, opposing), seed='combo-presented',
        )
        engine.state['phase'] = 'battle'
        engine.engine_state['battle'] = {
            'p1': {'instance_id': 'pair-starter', 'card': starter},
            'p2': {'instance_id': 'pair-opposing', 'card': opposing},
        }
        engine.grant_combo('p1', source='pair-starter')
        return engine

    def test_second_card_is_on_battle_zone_before_first_resolves(self):
        engine = self.setup_combo()
        engine._play_combo('p1', ['pair-first', 'pair-second'])
        engine._continue()
        events = engine.events
        index = {
            ('moved', event['payload']['card_instance_id'], event['payload'].get('reason')): position
            for position, event in enumerate(events) if event['type'] == 'card_moved'
        }
        first_used = next(
            position for position, event in enumerate(events)
            if event['type'] == 'combo_card_used' and event['payload']['card_instance_id'] == 'pair-first'
        )
        # 2콤보 카드는 1콤보 효과 처리 전에 이미 배틀 존에 있다.
        self.assertLess(index[('moved', 'pair-second', 'combo_presented')], first_used)
        # 자기 차례에는 다시 옮기지 않고(손패를 거치지 않음) 그대로 사용한다.
        self.assertNotIn(('moved', 'pair-second', 'combo'), index)
        self.assertEqual(
            [event['payload']['card_instance_id'] for event in events if event['type'] == 'combo_card_used'],
            ['pair-first', 'pair-second'],
        )

    def test_unused_presented_card_returns_when_combo_ends(self):
        engine = self.setup_combo()
        combo = engine.engine_state['combo']
        engine._present_combo_cards('p1', combo, ['pair-second'])
        self.assertEqual(engine._find_location('pair-second')[1], 'battle')
        engine.end_combo()
        self.assertEqual(engine._find_location('pair-second')[1], 'hand')


class ClockGraceAndTimerChoiceTests(SimpleTestCase):
    """0초 직전에 낸 행동이 늦게 도착해도 받아 주는 여유 시간, 레디 10초 선택지."""

    def test_timeout_waits_for_grace_period(self):
        from datetime import timedelta
        from .game.engine import CLOCK_GRACE_SECONDS

        engine = AutomaticGameEngine.initialize(base_state(), ruleset(), seed='grace')
        engine.create_decision(
            owner='p1', kind='effect_choice', prompt='고르기',
            options=[{'id': 'a'}, {'id': 'b'}], minimum=1, maximum=1, default=['a'], continuation={},
        )
        clock = engine.engine_state['clock']
        self.assertEqual(clock['grace_seconds'], CLOCK_GRACE_SECONDS)
        deadline = datetime.fromisoformat(clock['deadline'])
        # 0초가 지났어도 여유 시간 안에는 시간 초과로 처리하지 않는다(행동을 받을 수 있다).
        engine.now = deadline + timedelta(seconds=CLOCK_GRACE_SECONDS - 0.5)
        self.assertFalse(engine.reconcile_clock())
        self.assertIsNotNone(engine.engine_state['pending_decision'])
        engine.now = deadline + timedelta(seconds=CLOCK_GRACE_SECONDS + 0.1)
        self.assertTrue(engine.reconcile_clock())
        self.assertIsNone(engine.engine_state['pending_decision'])

    def test_ready_clock_waits_longer_after_zero(self):
        """레디는 화면에서 0이 되기 직전에 낸 것이 지연으로 늦게 도착해도 받아 준다."""
        from datetime import timedelta
        from .game.engine import CLOCK_GRACE_SECONDS, READY_CLOCK_GRACE_SECONDS

        self.assertGreater(READY_CLOCK_GRACE_SECONDS, CLOCK_GRACE_SECONDS)
        p1, p2 = attack('p1-a', 'p1'), attack('p2-a', 'p2')
        engine = AutomaticGameEngine.initialize(
            base_state([p1], [p2]), ruleset(p1, p2), seed='ready-grace',
            settings={'ready_timeout_seconds': 10},
        )
        for role in ('p1', 'p2'):
            action = next(item for item in engine.legal_actions(role) if item['type'] == 'pass_phase')
            engine.submit_action(role, action['action_id'])
        self.assertEqual(engine.state['phase'], 'ready')
        action = next(item for item in engine.legal_actions('p2') if item['type'] == 'ready_card')
        engine.submit_action('p2', action['action_id'])
        clock = engine.engine_state['clock']
        self.assertEqual((clock['kind'], clock['grace_seconds']), ('ready', READY_CLOCK_GRACE_SECONDS))
        deadline = datetime.fromisoformat(clock['deadline'])
        engine.now = deadline + timedelta(seconds=READY_CLOCK_GRACE_SECONDS - 0.5)
        self.assertFalse(engine.reconcile_clock())
        # 이전 여유(2초)로 저장된 시계도 레디면 지금 기준으로 기다린다.
        clock['grace_seconds'] = CLOCK_GRACE_SECONDS
        self.assertFalse(engine.reconcile_clock())
        # 명령이 마감 안에 도착했다면, 잠금을 기다리다 처리 시각이 늦어도 받아 준다.
        engine.now = deadline + timedelta(seconds=READY_CLOCK_GRACE_SECONDS + 20)
        self.assertFalse(engine.reconcile_clock(at=deadline + timedelta(seconds=1)))
        self.assertEqual(engine.state['phase'], 'ready')
        self.assertTrue(engine.reconcile_clock())

    def test_ten_second_ready_and_thirty_second_effect_are_allowed(self):
        from .automatic_services import automatic_session_settings

        settings = automatic_session_settings(ready_timeout_seconds='10', effect_timeout_seconds='30')
        self.assertEqual(settings['ready_timeout_seconds'], 10)
        self.assertEqual(settings['effect_timeout_seconds'], 30)


class ActionClockTests(SimpleTestCase):
    """레디가 아닌 모든 행동에 효과 처리 제한 시간. 행동할 때마다 새로 세고, 화면 표시 뒤부터 흐른다."""

    start = datetime(2026, 8, 17, tzinfo=dt_timezone.utc)

    def engine(self):
        p1, p2 = attack('p1-a', 'p1'), attack('p2-a', 'p2')
        return AutomaticGameEngine.initialize(
            base_state([p1], [p2]), ruleset(p1, p2), now=self.start, seed='action-clock',
            settings={'ready_timeout_seconds': 10, 'effect_timeout_seconds': 30},
        )

    def act(self, engine, role, action_type):
        action = next(item for item in engine.legal_actions(role) if item['type'] == action_type)
        engine.submit_action(role, action['action_id'])

    def test_phase_end_window_has_effect_clock_for_both_players(self):
        engine = self.engine()
        clock = engine.engine_state['clock']
        self.assertEqual((clock['kind'], clock['owner'], clock['duration_seconds']), ('action', 'both', 30))
        self.assertFalse(clock['seen'])

    def test_each_action_restarts_the_clock(self):
        from datetime import timedelta

        engine = self.engine()
        first = engine.engine_state['clock']['id']
        engine.now = self.start + timedelta(seconds=20)
        self.act(engine, 'p1', 'pass_phase')
        clock = engine.engine_state['clock']
        # 남은 상대에게 새 30초가 걸린다(이전 시계의 남은 시간을 이어 쓰지 않는다).
        self.assertNotEqual(clock['id'], first)
        self.assertEqual(clock['owner'], 'p2')
        self.assertEqual(clock['duration_seconds'], 30)

    def test_staging_a_combo_card_keeps_the_same_clock(self):
        """콤보 첫 카드를 놓고 되돌리기를 되풀이해도 제한 시간이 새로 채워지지 않는다."""
        from datetime import timedelta
        from unittest.mock import patch
        from .game.engine import CLOCK_GRACE_SECONDS, acknowledge_clock

        engine = self.engine()
        engine.state['phase'] = 'battle'
        engine.engine_state.update(step='combo', combo={'owner': 'p1', 'used': [], 'cards': []})
        staged = [{'type': 'select_combo_first', 'action_id': 'first', 'payload': {'card_instance_id': 'p1-a', 'combo_speed': 5}}]
        cancel = [{'type': 'cancel_combo_first', 'action_id': 'cancel', 'payload': {}}]

        def actions(_role, **_kwargs):
            return cancel if engine.engine_state['combo'].get('initial_selection') else staged

        with patch.object(engine, 'legal_actions', side_effect=actions), \
                patch.object(engine, '_combo_actions', return_value=[{'type': 'select_combo_followup'}]), \
                patch.object(engine, '_continue_steps'):
            engine._clear_clock()
            engine._sync_action_clock()
            clock_id = engine.engine_state['clock']['id']
            acknowledge_clock(engine.engine_state, 'p1', clock_id, self.start)
            deadline = engine.engine_state['clock']['deadline']
            for step in range(6):
                engine.now = self.start + timedelta(seconds=4 * (step + 1))
                engine.submit_action('p1', 'cancel' if step % 2 else 'first')
                self.assertEqual(engine.engine_state['clock']['id'], clock_id)
                self.assertEqual(engine.engine_state['clock']['deadline'], deadline)
            engine.now = self.start + timedelta(seconds=30 + CLOCK_GRACE_SECONDS)
            with patch.object(engine, 'end_combo') as end_combo:
                self.assertTrue(engine.reconcile_clock())
            end_combo.assert_called_once_with()

    def test_clock_counts_from_when_the_owner_saw_it(self):
        from datetime import timedelta
        from .game.engine import CLOCK_ACK_WAIT_SECONDS, acknowledge_clock

        engine = self.engine()
        clock = engine.engine_state['clock']
        # 표시 알림 전에는 대기 여유만큼 더 기다린다.
        self.assertEqual(
            datetime.fromisoformat(clock['deadline']),
            self.start + timedelta(seconds=30 + CLOCK_ACK_WAIT_SECONDS),
        )
        seen_at = self.start + timedelta(seconds=4)
        self.assertFalse(acknowledge_clock(engine.engine_state, 'p1', 'wrong-id', seen_at))
        self.assertTrue(acknowledge_clock(engine.engine_state, 'p1', clock['id'], seen_at))
        self.assertEqual(datetime.fromisoformat(clock['deadline']), seen_at + timedelta(seconds=30))
        self.assertTrue(clock['seen'])
        # 두 번째 알림은 무시한다.
        self.assertFalse(acknowledge_clock(engine.engine_state, 'p2', clock['id'], seen_at + timedelta(seconds=9)))

    def test_ready_clock_after_opponent_ready_starts_when_seen(self):
        from datetime import timedelta
        from .game.engine import acknowledge_clock

        engine = self.engine()
        self.act(engine, 'p1', 'pass_phase')
        self.act(engine, 'p2', 'pass_phase')
        self.assertEqual(engine.state['phase'], 'ready')
        self.act(engine, 'p2', 'ready_card')
        clock = engine.engine_state['clock']
        self.assertEqual((clock['kind'], clock['owner'], clock['duration_seconds']), ('ready', 'p1', 10))
        # 상대 레디 소식이 7초 늦게 도착해 화면에 표시되어도 10초가 온전히 남는다.
        seen_at = self.start + timedelta(seconds=7)
        acknowledge_clock(engine.engine_state, 'p1', clock['id'], seen_at)
        engine.now = seen_at
        self.assertEqual(engine.observe('p1')['clocks']['remaining_ms'], 10000)

    def test_timeout_ends_the_window_with_the_default_action(self):
        from datetime import timedelta
        from .game.engine import CLOCK_ACK_WAIT_SECONDS, CLOCK_GRACE_SECONDS

        engine = self.engine()
        engine.now = self.start + timedelta(seconds=30 + CLOCK_ACK_WAIT_SECONDS + CLOCK_GRACE_SECONDS + 1)
        self.assertTrue(engine.reconcile_clock())
        # 두 플레이어 모두 페이즈 종료로 처리되어 다음 페이즈로 넘어간다.
        self.assertNotEqual(engine.state['phase'], 'lumen')
        self.assertEqual(
            sorted(event['actor'] for event in engine.events if event['type'] == 'action_timeout'),
            ['p1', 'p2'],
        )

    def test_unlimited_effect_time_has_no_action_clock(self):
        p1, p2 = attack('p1-u', 'p1'), attack('p2-u', 'p2')
        engine = AutomaticGameEngine.initialize(
            base_state([p1], [p2]), ruleset(p1, p2), now=self.start, seed='unlimited-action',
            settings={'ready_timeout_seconds': None, 'effect_timeout_seconds': None},
        )
        self.assertIsNone(engine.engine_state['clock'])


class OpeningReviewRevealsHandsTests(SimpleTestCase):
    """상대 시작 패 확인 단계에서는 두 플레이어가 서로의 손패를 본다(관전자는 보지 않는다)."""

    def state(self, stage):
        from .simulator_services import _filtered_state

        raw = base_state([attack('p1-h', 'p1')], [attack('p2-h', 'p2')])
        raw['engine'] = {'startup_stage': stage}
        return lambda role: _filtered_state(raw, role, include_database_hand_limits=False)

    def test_players_see_each_other_hand_during_review(self):
        view = self.state('opening_review')
        opponent_hand = view('p1')['players']['p2']['zones']['hand']
        self.assertFalse(opponent_hand[0]['hidden'])
        self.assertEqual(opponent_hand[0]['instance_id'], 'p2-h')
        self.assertTrue(view('viewer')['players']['p2']['zones']['hand'][0]['hidden'])

    def test_hand_is_hidden_again_after_review(self):
        view = self.state(None)
        self.assertTrue(view('p1')['players']['p2']['zones']['hand'][0]['hidden'])


class RevealedHandCardStaysKnownTests(SimpleTestCase):
    """요한 예지 등으로 공개된 손패를 레디하면 배틀 존에서도 무슨 카드인지 보인다(규칙상 앞면은 아니다)."""

    def test_readied_revealed_card_is_known_but_face_down(self):
        from .simulator_services import _filtered_state

        card = attack('seen-card', 'p2')
        engine = AutomaticGameEngine.initialize(base_state([], [card]), ruleset(card), seed='known')
        engine.set_card_visibility('seen-card', True)
        engine.move_card('seen-card', 'battle', reason='ready')
        moved = engine._find_card('seen-card')
        self.assertFalse(moved['face_up'])
        self.assertTrue(moved['publicly_known'])
        view = _filtered_state(engine.state, 'p1', include_database_hand_limits=False)
        slot = view['players']['p2']['zones']['battle'][0]
        self.assertFalse(slot['hidden'])
        self.assertTrue(slot['publicly_known'])

    def test_unrevealed_ready_stays_hidden_and_hide_clears_flag(self):
        from .simulator_services import _filtered_state

        secret = attack('secret-card', 'p2')
        engine = AutomaticGameEngine.initialize(base_state([], [secret]), ruleset(secret), seed='secret')
        engine.move_card('secret-card', 'battle', reason='ready')
        view = _filtered_state(engine.state, 'p1', include_database_hand_limits=False)
        self.assertTrue(view['players']['p2']['zones']['battle'][0]['hidden'])

        engine.move_card('secret-card', 'hand', reason='test')
        engine.set_card_visibility('secret-card', True)
        engine.move_card('secret-card', 'battle', reason='ready')
        engine.set_card_visibility('secret-card', False)
        self.assertNotIn('publicly_known', engine._find_card('secret-card'))


class StatChangeSourceCardTests(SimpleTestCase):
    """HP·FP 변화 이벤트는 원인 카드를 알려 준다(대전 화면이 그 카드 자리에서 숫자를 띄운다)."""

    def setup_engine(self):
        starter = attack('stat-source', 'p1', frame=5)
        state = base_state([], [])
        state['players']['p1']['zones']['battle'] = [starter]
        return AutomaticGameEngine.initialize(state, ruleset(starter), seed='stat-source')

    def last_event(self, engine, event_type):
        return [event for event in engine.events if event['type'] == event_type][-1]

    def test_damage_and_fp_carry_source_card(self):
        engine = self.setup_engine()
        context = {'controller': 'p1', 'source_card_instance_id': 'stat-source'}
        engine.deal_damage('p2', 300, source='effect', context=context)
        engine.change_fp('p1', 2, source='effect', context=context)
        self.assertEqual(self.last_event(engine, 'hp_changed')['payload']['source_card_instance_id'], 'stat-source')
        self.assertEqual(self.last_event(engine, 'fp_changed')['payload']['source_card_instance_id'], 'stat-source')

    def test_change_without_source_card_keeps_old_payload(self):
        engine = self.setup_engine()
        engine.change_fp('p1', 2, source='combo_cleanup')
        self.assertNotIn('source_card_instance_id', self.last_event(engine, 'fp_changed')['payload'])
