"""훈련장(play_practice): 한 사람이 양쪽 카드를 배치하고 자동 판정에서 양쪽 행동을 모두 낸다."""

import json
import uuid

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse

from .game.catalog import _json_hash
from .automatic_services import _cached_ruleset, perform_automatic_command
from .models import LumenSimulatorSession, RulesetRelease
from .play_practice import (
    PENDING_HOST, set_practice_card,
    put_back_outside_card, return_to_arrangement, start_practice_battle, take_outside_card,
)
from .play_protocol import validate_play_envelope
from .simulator_services import perform_simulator_action, serialize_simulator_session
from . import test_automatic_engine as engine_tests


class PracticeTests(TestCase):
    # A validated full-card release, an active AI policy and two schema-1 decks.
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def create(self, **body):
        self.client.force_login(self.user)
        payload = {'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'practice', **body}
        response = self.client.post(
            reverse('battlelog:playNew'), data=json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        return LumenSimulatorSession.objects.get(view_token=data['view_token']), data

    def envelope(self, session, seat='p1'):
        session.refresh_from_db()
        token = session.player1_token if seat == 'p1' else session.player2_token
        return serialize_simulator_session(session, seat, token)

    def move(self, session, instance_id, zone):
        perform_simulator_action(session, {
            'action': 'move_card', 'seat': 'p1', 'seat_token': session.player1_token,
            'payload': {'card_instance_id': instance_id, 'to_zone': zone},
        })

    def put_attacks_in_battle(self, session):
        state = session.document['state']
        for side in ('p1', 'p2'):
            card = next(
                card for card in state['players'][side]['zones']['hand']
                if '공격' in str(card.get('type'))
            )
            self.move(session, card['instance_id'], 'battle')
        session.refresh_from_db()

    def test_practice_session_opens_in_arrangement_with_both_sides_revealed(self):
        session, data = self.create()

        self.assertEqual(session.mode, LumenSimulatorSession.MODE_MANUAL)
        self.assertTrue(data['practice'])
        self.assertNotIn('p2', data['seats'])
        self.assertEqual(session.document['seat_users'], {'p1': self.user.id, 'p2': self.user.id})
        envelope = self.envelope(session)
        self.assertEqual(envelope['practice']['stage'], 'arrange')
        self.assertFalse(envelope['practice']['can_start'])
        self.assertEqual(len(envelope['practice']['start_issues']), 2)
        rival_hand = envelope['state']['players']['p2']['zones']['hand']
        self.assertTrue(rival_hand)
        self.assertTrue(all(not card['hidden'] and card.get('card_id') for card in rival_hand))
        # 일반 대전 envelope에는 훈련장 정보가 없다.
        other = LumenSimulatorSession.objects.create(view_token='not-practice', player1_token='a', player2_token='b')
        self.assertIsNone(serialize_simulator_session(other, 'p1', 'a')['practice'])

    def test_practice_needs_login(self):
        payload = {'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'practice'}
        response = self.client.post(
            reverse('battlelog:playNew'), data=json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_battle_starts_only_with_one_technique_in_each_battle_zone(self):
        session, _ = self.create()
        with self.assertRaisesMessage(ValueError, '배틀 존에 기술이 1장'):
            start_practice_battle(session, 'p1', session.player1_token)

        self.put_attacks_in_battle(session)
        self.assertTrue(self.envelope(session)['practice']['can_start'])
        with self.assertRaises(PermissionDenied):
            start_practice_battle(session, 'p1', 'wrong-token')
        session = start_practice_battle(session, 'p1', session.player1_token, priority_player='p2')

        self.assertEqual(session.mode, LumenSimulatorSession.MODE_AUTOMATIC)
        self.assertEqual(session.document['practice']['stage'], 'battle')
        self.assertEqual(session.document['practice']['priority_player'], 'p2')
        envelope = self.envelope(session)
        self.assertEqual(validate_play_envelope(envelope), [])
        self.assertEqual(envelope['practice']['stage'], 'battle')
        self.assertFalse(envelope['practice']['can_start'])

    def play_until_both_sides_act(self, session, limit=60):
        """판정이 끝나 다음 턴 레디처럼 양쪽이 함께 행동할 수 있을 때까지 한 자리(p1)의 화면에서 진행한다.

        단계 넘기기처럼 양쪽이 같은 행동은 action_id도 같으므로, 상대에게만 있는 행동(레디할 카드 등)이
        생길 때까지 간다.
        """
        for _ in range(limit):
            envelope = self.envelope(session)
            own = {a['action_id'] for a in envelope['legal_actions'] if a['seat'] == 'p1'}
            if any(a['seat'] == 'p2' and a['action_id'] not in own for a in envelope['legal_actions']) and own:
                return envelope
            self.assertNotIn('p2', {a['seat'] for a in envelope['legal_actions'] if a['type'] == 'concede'})
            self.assertTrue(envelope['legal_actions'], envelope['engine_status'])
            action = next(a for a in envelope['legal_actions'] if a['type'] != 'concede')
            session = self.submit(session, envelope, action)
        self.fail('양쪽이 함께 행동하는 상황에 이르지 못했습니다.')

    def submit(self, session, envelope, action, selections=None):
        decision = envelope.get('pending_decision') or {}
        if selections is None and action['ui']['kind'] == 'decision':
            options = action.get('options') or decision.get('options') or []
            selections = {'selected': [option['id'] for option in options[:max(1, int(decision.get('minimum') or 1))]]}
        return perform_automatic_command(session, {
            'command_id': str(uuid.uuid4()), 'action_id': action['action_id'],
            'expected_version': envelope['version'], 'selections': selections or {},
            'seat': 'p1', 'seat_token': session.player1_token, 'act_as': action['seat'],
        })

    def test_one_seat_sees_and_submits_both_sides_actions(self):
        session, _ = self.create()
        self.put_attacks_in_battle(session)
        session = start_practice_battle(session, 'p1', session.player1_token)

        envelope = self.play_until_both_sides_act(session)

        self.assertEqual(validate_play_envelope(envelope), [])
        own = {action['action_id'] for action in envelope['legal_actions'] if action['seat'] == 'p1'}
        rival_action = next(
            action for action in envelope['legal_actions']
            if action['seat'] == 'p2' and action['action_id'] not in own
        )
        session = self.submit(session, envelope, rival_action)
        last = session.document['command_log'][-1]
        self.assertEqual(last['actor'], 'p2')
        self.assertEqual(last['action_id'], rival_action['action_id'])

    def test_act_as_is_ignored_outside_practice(self):
        session, _ = self.create()
        self.put_attacks_in_battle(session)
        session = start_practice_battle(session, 'p1', session.player1_token)
        envelope = self.play_until_both_sides_act(session)
        own = {action['action_id'] for action in envelope['legal_actions'] if action['seat'] == 'p1'}
        # 단계 넘기기처럼 양쪽이 같은 행동은 action_id도 같다. 상대에게만 있는 행동(레디할 카드)을 고른다.
        rival_action = next(
            action for action in envelope['legal_actions']
            if action['seat'] == 'p2' and action['action_id'] not in own
        )
        document = dict(session.document)
        document['practice'] = {**document['practice'], 'enabled': False}
        LumenSimulatorSession.objects.filter(pk=session.pk).update(document=document)
        session.refresh_from_db()
        plain = serialize_simulator_session(session, 'p1', session.player1_token)
        self.assertNotIn('seat', plain['legal_actions'][0])
        self.assertNotIn(rival_action['action_id'], {action['action_id'] for action in plain['legal_actions']})
        from .game.engine import IllegalAction

        with self.assertRaises(IllegalAction):
            self.submit(session, envelope, rival_action)

    def test_return_to_arrangement_keeps_the_board_or_restores_the_start(self):
        session, _ = self.create()
        self.put_attacks_in_battle(session)
        before = {
            side: [card['instance_id'] for card in session.document['state']['players'][side]['zones']['battle']]
            for side in ('p1', 'p2')
        }
        session = start_practice_battle(session, 'p1', session.player1_token)
        events_before = self.envelope(session)['event_count']

        session = return_to_arrangement(session, 'p1', session.player1_token)
        self.assertEqual(session.mode, LumenSimulatorSession.MODE_MANUAL)
        envelope = self.envelope(session)
        self.assertEqual(envelope['practice']['stage'], 'arrange')
        self.assertTrue(envelope['practice']['has_arrangement'])
        self.assertGreaterEqual(envelope['event_count'], events_before)
        self.assertNotIn('engine', session.document['state'])
        with self.assertRaisesMessage(ValueError, '이미 배치 중'):
            return_to_arrangement(session, 'p1', session.player1_token)

        # 배치 중에 카드를 옮겨도 판정 전 배치로 되돌릴 수 있다.
        self.move(session, before['p1'][0], 'break')
        session = return_to_arrangement(session, 'p1', session.player1_token, restore=True)
        restored = {
            side: [card['instance_id'] for card in session.document['state']['players'][side]['zones']['battle']]
            for side in ('p1', 'p2')
        }
        self.assertEqual(restored, before)
        # 되돌린 배치로 다시 판정할 수 있다.
        session = start_practice_battle(session, 'p1', session.player1_token)
        self.assertEqual(session.mode, LumenSimulatorSession.MODE_AUTOMATIC)

    def test_counter_set_in_arrangement_is_the_engine_counter(self):
        """캐릭터 정보에서 늘린 카운터(예전 계산기 키 silver_counter의 value)가 자동 판정의 은연(hidden_bond)
        개수가 되어 「은연이 있어야 사용」 조건을 채운다."""
        session, _ = self.create()
        self.put_attacks_in_battle(session)
        perform_simulator_action(session, {
            'action': 'passive', 'seat': 'p1', 'seat_token': session.player1_token,
            'payload': {'target': 'p1', 'key': 'silver_counter', 'value': 2, 'label': '은연 카운터'},
        })
        session.refresh_from_db()
        session = start_practice_battle(session, 'p1', session.player1_token)

        passive_state = session.document['state']['players']['p1']['passive_state']
        self.assertNotIn('silver_counter', passive_state)
        self.assertEqual(passive_state['hidden_bond']['count'], 2)
        self.assertNotIn('value', passive_state['hidden_bond'])

        # 배치로 돌아와도 같은 은연 개수가 남는다(화면은 silver_counter 컨트롤이 hidden_bond를 읽는다).
        session = return_to_arrangement(session, 'p1', session.player1_token)
        passive_state = session.document['state']['players']['p1']['passive_state']
        self.assertEqual(passive_state['hidden_bond']['count'], 2)

    def test_outside_holds_every_usable_card_up_to_its_limit(self):
        from card.models import Card
        from deck.game_validation import NEUTRAL_CHARACTER_ID

        session, _ = self.create()
        outside = session.document['practice']['outside']
        released = session.ruleset_release.snapshot['cards']
        for side, deck in zip(('p1', 'p2'), self.decks):
            codes = {card['code'] for card in outside[side]}
            self.assertTrue(codes)
            # 덱에 넣을 수 있는 카드(자기 캐릭터·중립, 릴리스에 있는 것)만 들어 있다.
            allowed = set(Card.objects.filter(
                character_id__in=[deck.character_id, NEUTRAL_CHARACTER_ID],
            ).values_list('code', flat=True))
            self.assertTrue(codes <= allowed & set(released))
            self.assertFalse(any(card['type'] == '특성' for card in outside[side]))
            ultimates = set(Card.objects.filter(
                character_id=deck.character_id, ultimate=True, code__in=list(released),
            ).values_list('name', flat=True))
            self.assertEqual(ultimates, {card['name'] for card in outside[side] if card['ultimate']})
            self.assertEqual(len({card['instance_id'] for card in outside[side]}), len(outside[side]))
            # 덱에 넣은 카드는 같은 이름 제한 장수만큼 미리 들어 있다.
            for entry in deck.cids.select_related('card'):
                if entry.card.code in released and not entry.card.ultimate:
                    pooled = sum(1 for card in outside[side] if card['code'] == entry.card.code)
                    self.assertGreaterEqual(pooled, int(entry.count))
        groups = self.envelope(session)['practice']['outside']['p1']
        self.assertEqual(sum(group['count'] for group in groups), len(outside['p1']))

    def test_take_card_from_outside_and_put_it_back(self):
        session, _ = self.create()
        pool = session.document['practice']['outside']['p2']
        card = next(card for card in pool if '공격' in str(card.get('type')))
        size = len(pool)
        with self.assertRaises(PermissionDenied):
            take_outside_card(session, 'p1', 'wrong', card_instance_id=card['instance_id'], to_zone='battle')
        with self.assertRaisesMessage(ValueError, '영역이 올바르지'):
            take_outside_card(session, 'p1', session.player1_token, card_instance_id=card['instance_id'], to_zone='passive')
        session = take_outside_card(
            session, 'p1', session.player1_token, card_instance_id=card['instance_id'], to_zone='battle',
        )
        battle = session.document['state']['players']['p2']['zones']['battle']
        self.assertIn(card['instance_id'], [item['instance_id'] for item in battle])
        self.assertEqual(len(session.document['practice']['outside']['p2']), size - 1)
        # 수동 모드의 되돌리기(initial_state + events)와 어긋나지 않는다.
        self.assertEqual(session.document['events'], [])
        self.assertEqual(session.document['initial_state'], session.document['state'])

        # 꺼낸 카드로 판정을 시작하고, 판정 전 배치로 돌아가면 게임 바깥도 그때로 돌아간다.
        p1_attack = next(
            item for item in session.document['state']['players']['p1']['zones']['hand']
            if '공격' in str(item.get('type'))
        )
        self.move(session, p1_attack['instance_id'], 'battle')
        session = start_practice_battle(session, 'p1', session.player1_token)
        with self.assertRaisesMessage(ValueError, '배치 중에만'):
            take_outside_card(session, 'p1', session.player1_token, card_instance_id=pool[-1]['instance_id'], to_zone='hand')
        session = return_to_arrangement(session, 'p1', session.player1_token, restore=True)
        session = put_back_outside_card(session, 'p1', session.player1_token, card_instance_id=card['instance_id'])
        self.assertEqual(len(session.document['practice']['outside']['p2']), size)
        session = return_to_arrangement(session, 'p1', session.player1_token, restore=True)
        self.assertEqual(len(session.document['practice']['outside']['p2']), size - 1)
        self.assertIn(
            card['instance_id'],
            [item['instance_id'] for item in session.document['state']['players']['p2']['zones']['battle']],
        )

    def create_with_start_tokens(self, *, cmyk=False):
        """AIH-019가 게임 시작 시 뉴 싱글 10장과 개러지 3장을 만들게 한다."""
        from card.models import Card

        snapshot = self.release.snapshot
        definitions = {
            'TOK-SINGLE': {'card_form': {
                'active_zones': ['hand'], 'token_key': 'new_single', 'frame': 1, 'type': '공격',
            }},
            'TOK-GARAGE': {'token_key': 'garage', 'token_usage': ['token', 'counter']},
        }
        for index, (code, definition) in enumerate(definitions.items()):
            card = Card.objects.create(name=code, code=code, character=self.character, type='토큰')
            snapshot['cards'].pop(f'AI-DUMMY-{100 + index}')
            snapshot['cards'][code] = {
                'id': card.id, 'code': code, 'name': code, 'type': '토큰', 'character_id': self.character.id,
                'effect_definition': {'schema_version': 1, 'reviewed': True, 'abilities': [], **definition},
            }
        snapshot['cards']['AIH-019']['effect_definition'] = {
            'schema_version': 1, 'reviewed': True, 'abilities': [{
                'id': 'start-tokens', 'kind': 'effect', 'mode': 'mandatory', 'visibility': 'public',
                'trigger': {'event': 'game_start'}, 'timing': 'game_start', 'source_refs': {'rulebook_pages': [36]},
                'effects': [
                    {'op': 'create_token', 'repeat': 10, 'zone': 'lumen', 'code': 'TOK-SINGLE', 'card': {'token_key': 'new_single'}},
                    {'op': 'create_token', 'repeat': 3, 'zone': 'lumen', 'card': {'token_key': 'garage'}},
                ],
            }],
        }
        if cmyk:
            return self.create_cmyk()
        RulesetRelease.objects.filter(pk=self.release.pk).update(snapshot=snapshot, content_hash=_json_hash(snapshot))
        _cached_ruleset.cache_clear()
        return self.create()[0]

    def token(self, session, side, code):
        return next((
            card for card in self.envelope(session)['practice']['outside'][side] if card['code'] == code
        ), None)

    def take(self, session, card, zone):
        return take_outside_card(
            session, 'p1', session.player1_token, card_instance_id=card['instance_id'], to_zone=zone,
        )

    def test_game_start_tokens_can_be_taken_from_outside(self):
        session = self.create_with_start_tokens()
        single, garage = self.token(session, 'p1', 'TOK-SINGLE'), self.token(session, 'p1', 'TOK-GARAGE')
        self.assertEqual((single['count'], single['zones']), (10, ['lumen', 'hand', 'list']))
        self.assertEqual((garage['count'], garage['zones']), (3, ['lumen', 'list']))
        validate_play_envelope(self.envelope(session))
        with self.assertRaisesMessage(ValueError, '그 영역에 놓을 수 없습니다'):
            self.take(session, garage, 'hand')
        for left in (2, 1, 0):
            session = self.take(session, self.token(session, 'p1', 'TOK-GARAGE'), 'lumen')
            self.assertEqual((self.token(session, 'p1', 'TOK-GARAGE') or {'count': 0})['count'], left)
        self.assertEqual(self.token(session, 'p2', 'TOK-GARAGE')['count'], 3)
        placed = self.zone(session, 'p1', 'lumen')
        self.assertEqual(len({card['instance_id'] for card in placed}), 3)
        self.assertEqual({(card['kind'], card['token_key']) for card in placed}, {('token', 'garage')})
        self.assertNotIn('count', placed[0])

        # 되돌리거나 소멸하면 다시 꺼낼 수 있고, 남은 토큰과 id가 겹치지 않는다.
        session = put_back_outside_card(
            session, 'p1', session.player1_token, card_instance_id=placed[0]['instance_id'],
        )
        self.move(session, placed[1]['instance_id'], 'break')
        self.assertEqual(self.token(session, 'p1', 'TOK-GARAGE')['count'], 2)
        session = self.take(session, self.token(session, 'p1', 'TOK-GARAGE'), 'lumen')
        self.assertEqual(len({card['instance_id'] for card in self.zone(session, 'p1', 'lumen')}), 2)

        # 판정에서는 엔진이 만든 토큰과 같다. 패의 뉴 싱글은 기술로 취급된다.
        session = self.take(session, self.token(session, 'p1', 'TOK-SINGLE'), 'hand')
        self.put_attacks_in_battle(session)
        session = start_practice_battle(session, 'p1', session.player1_token)
        garages = [card for card in self.zone(session, 'p1', 'lumen') if card.get('token_key') == 'garage']
        self.assertEqual([card['token_usage'] for card in garages], [['token', 'counter']] * 2)
        held = next(card for card in self.zone(session, 'p1', 'hand') if card['kind'] == 'token')
        self.assertEqual((held['type'], held['frame'], held['token_key']), ('공격', 1, 'new_single'))
        session = return_to_arrangement(session, 'p1', session.player1_token)
        self.assertEqual(self.token(session, 'p1', 'TOK-SINGLE')['count'], 9)

    def test_new_single_can_be_set_before_the_battle(self):
        session = self.create_with_start_tokens(cmyk=True)
        single = self.token(session, 'p1', 'TOK-SINGLE')
        settable = self.envelope(session)['practice']['settable']
        self.assertIn(single['instance_id'], settable)
        self.assertNotIn(self.token(session, 'p1', 'TOK-GARAGE')['instance_id'], settable)
        self.move(session, self.hand_card(session, 'p1', 'AIH-001'), 'battle')
        self.move(session, self.hand_card(session, 'p2', 'AIH-002'), 'battle')
        session.refresh_from_db()
        session = self.set_card(session, single['instance_id'])
        session = start_practice_battle(session, 'p1', session.player1_token)
        self.assertEqual(self.set_damage(session), [-100])
        token = next(
            card for zone in ('battle', 'list', 'hand') for card in self.zone(session, 'p1', zone)
            if card.get('kind') == 'token'
        )
        self.assertEqual((token['type'], token['frame']), ('공격', 1))

    def test_create_all_new_singles_fills_up_to_ten(self):
        """CMYK의 "10장 생성"은 게임 바깥에서 꺼낸 만큼 빼고 만들고, 만든 토큰도 엔진이 뉴 싱글로 안다."""
        session = self.create_with_start_tokens(cmyk=True)
        session = self.take(session, self.token(session, 'p1', 'TOK-SINGLE'), 'hand')
        perform_simulator_action(session, {
            'action': 'cmyk_new_single', 'seat': 'p1', 'seat_token': session.player1_token,
            'payload': {'target': 'p1'},
        })
        session.refresh_from_db()
        lumen = self.zone(session, 'p1', 'lumen')
        self.assertEqual([card['token_key'] for card in lumen], ['new_single'] * 9)

    def test_garage_counter_that_the_engine_ignores_is_hidden(self):
        self.character.datas = {**self.character.datas, 'battle_passive_ui': {
            'template': 'battlelog/passive_ui/configurable.html',
            'options': {'controls': [
                {'type': 'toggle', 'key': 'down_stance', 'label': '다운 스탠스'},
                {'type': 'counter', 'key': 'garage_token', 'label': '개러지 토큰', 'max': 3},
            ]},
        }}
        self.character.save()
        session = self.create_with_start_tokens()
        controls = self.envelope(session)['state']['players']['p1']['character']['passive_ui']['options']['controls']
        self.assertEqual([control['key'] for control in controls], ['down_stance'])

    def test_practice_is_not_recorded_or_listed_as_an_active_game(self):
        from .play_active import active_games
        from .play_records import _recordable

        session, _ = self.create()
        self.put_attacks_in_battle(session)
        session = start_practice_battle(session, 'p1', session.player1_token)
        self.assertFalse(_recordable(session))
        self.assertEqual(active_games(self.user), [])

    def test_rival_triggered_effect_is_offered_to_the_practicing_seat(self):
        snapshot = self.release.snapshot
        snapshot['cards']['AIH-001']['effect_definition'] = {
            'schema_version': 1, 'reviewed': True,
            'abilities': [{
                'id': 'practice-optional-damage', 'kind': 'effect', 'mode': 'optional', 'visibility': 'public',
                'trigger': {'event': 'use'}, 'timing': 'use', 'source_refs': {'rulebook_pages': [36]},
                'effects': [{'op': 'change_hp', 'player': {'opponent': True}, 'amount': -200}],
            }],
        }
        # 게시된 릴리스는 save()로 바꿀 수 없으므로 테스트에서만 직접 고친다.
        RulesetRelease.objects.filter(pk=self.release.pk).update(snapshot=snapshot, content_hash=_json_hash(snapshot))
        _cached_ruleset.cache_clear()
        session, _ = self.create()
        hands = {side: session.document['state']['players'][side]['zones']['hand'] for side in ('p1', 'p2')}
        by_code = {
            side: {card.get('code') or card.get('card_id'): card['instance_id'] for card in cards}
            for side, cards in hands.items()
        }
        codes = {card.id: card.code for card in self.cards}

        def instance(side, code):
            return next(
                card['instance_id'] for card in hands[side]
                if card.get('code') == code or codes.get(card.get('card_id')) == code
            )

        self.assertTrue(by_code['p1'])
        self.move(session, instance('p1', 'AIH-002'), 'battle')
        self.move(session, instance('p2', 'AIH-001'), 'battle')
        session.refresh_from_db()
        session = start_practice_battle(session, 'p1', session.player1_token)

        envelope = self.envelope(session)
        self.assertEqual(validate_play_envelope(envelope), [])
        decision = envelope['pending_decision']
        self.assertEqual(decision['owner'], 'p2')
        self.assertIn('accept', {option['id'] for option in decision['options']})
        action = next(a for a in envelope['legal_actions'] if a['ui']['kind'] == 'decision')
        self.assertEqual(action['seat'], 'p2')
        hp_before = envelope['state']['players']['p1']['hp']

        session = self.submit(session, envelope, action, {'selected': ['accept']})

        # 효과 200 다음에 판정에서 p2의 공격(AIH-001, 210)도 맞는다.
        self.assertEqual(session.document['state']['players']['p1']['hp'], hp_before - 200 - 210)
        self.assertIn('practice-optional-damage', json.dumps(session.document['events'], ensure_ascii=False))
        self.assertEqual(session.document['command_log'][-1]['actor'], 'p2')

    def create_cmyk(self):
        """캐릭터 이름을 CMYK로 바꾸고, AIH-001은 사용 시 (세트된 기술 수 × 100)만큼 상대 HP를 줄이게 한다."""
        self.character.name = 'CMYK'
        self.character.save()
        snapshot = self.release.snapshot
        for released in (snapshot.get('characters') or {}).values():
            if released.get('id') == self.character.id:
                released['name'] = 'CMYK'
        snapshot['cards']['AIH-001']['effect_definition'] = {
            'schema_version': 1, 'reviewed': True,
            'abilities': [{
                'id': f'practice-set-{count}', 'kind': 'effect', 'mode': 'mandatory', 'visibility': 'public',
                'trigger': {'event': 'use'}, 'timing': 'use', 'source_refs': {'rulebook_pages': [36]},
                'condition': {
                    'op': 'equals', 'right': count,
                    'left': {
                        'op': 'attached_count', 'player': {'controller': True},
                        'host': {'path': 'context.source_card_instance_id'},
                    },
                },
                'effects': [{'op': 'change_hp', 'player': {'opponent': True}, 'amount': -100 * count}],
            } for count in (1, 2, 3)],
        }
        RulesetRelease.objects.filter(pk=self.release.pk).update(snapshot=snapshot, content_hash=_json_hash(snapshot))
        _cached_ruleset.cache_clear()
        return self.create()[0]

    def zone(self, session, side, zone):
        return session.document['state']['players'][side]['zones'][zone]

    def hand_card(self, session, side, code):
        card_id = next(card.id for card in self.cards if card.code == code)
        return next(card['instance_id'] for card in self.zone(session, side, 'hand') if card['card_id'] == card_id)

    def set_card(self, session, instance_id, attached=True):
        return set_practice_card(
            session, 'p1', session.player1_token, card_instance_id=instance_id, attached=attached,
        )

    def set_damage(self, session):
        """세트 효과(practice-set-*)가 준 데미지. 기술 데미지는 210·220이라 100의 배수가 아니다."""
        return [
            event['payload'].get('amount') for event in session.document['events']
            if event['type'] == 'hp_changed' and event['payload']['amount'] % 100 == 0
        ]

    def test_cmyk_starts_the_battle_with_techniques_already_set(self):
        session = self.create_cmyk()
        host = self.hand_card(session, 'p1', 'AIH-001')
        first = self.hand_card(session, 'p1', 'AIH-002')
        second = self.hand_card(session, 'p1', 'AIH-003')
        outside = session.document['practice']['outside']['p1'][0]['instance_id']
        settable = self.envelope(session)['practice']['settable']
        self.assertTrue({host, first, second, outside} <= set(settable))

        # 기술보다 먼저 세트해도 되고, 게임 바깥에서 바로 세트할 수도 있다.
        session = self.set_card(session, first)
        self.assertEqual(self.zone(session, 'p1', 'battle')[0]['attached_to'], PENDING_HOST)
        self.move(session, host, 'battle')
        session.refresh_from_db()
        session = self.set_card(session, second)
        session = self.set_card(session, outside)
        with self.assertRaisesMessage(ValueError, '3장까지만'):
            self.set_card(session, self.hand_card(session, 'p1', 'AIH-004'))
        self.move(session, self.hand_card(session, 'p2', 'AIH-002'), 'battle')
        session.refresh_from_db()
        self.assertTrue(self.envelope(session)['practice']['can_start'])

        session = start_practice_battle(session, 'p1', session.player1_token)
        self.assertEqual(self.set_damage(session), [-300])

        # 배틀이 끝나면 레디에서 세트한 것처럼 패로 돌아온다.
        self.play_until_both_sides_act(session)
        session.refresh_from_db()
        hand = {card['instance_id']: card for card in self.zone(session, 'p1', 'hand')}
        for instance_id in (first, second, outside):
            self.assertIn(instance_id, hand)
            self.assertNotIn('attached_to', hand[instance_id])

    def test_set_follows_the_technique_in_the_battle_zone_and_can_be_removed(self):
        session = self.create_cmyk()
        old, new, card = (self.hand_card(session, 'p1', f'AIH-00{index}') for index in (2, 1, 3))
        self.move(session, old, 'battle')
        session.refresh_from_db()
        session = self.set_card(session, card)
        self.move(session, old, 'hand')
        self.move(session, new, 'battle')
        self.move(session, self.hand_card(session, 'p2', 'AIH-002'), 'battle')
        session.refresh_from_db()
        session = start_practice_battle(session, 'p1', session.player1_token)
        self.assertEqual(self.set_damage(session), [-100])
        # 판정 전 배치로 돌아가면 세트도 그대로다.
        session = return_to_arrangement(session, 'p1', session.player1_token, restore=True)
        self.assertEqual(
            [item['instance_id'] for item in self.zone(session, 'p1', 'battle') if item.get('attached_to')], [card],
        )
        # 세트를 풀면 배틀 존의 기술이 2장이 되어 시작할 수 없다.
        session = self.set_card(session, card, attached=False)
        self.assertFalse(self.envelope(session)['practice']['can_start'])

    def test_only_cmyk_techniques_can_be_set(self):
        session, _ = self.create()
        card = self.hand_card(session, 'p1', 'AIH-001')
        self.assertEqual(self.envelope(session)['practice']['settable'], [])
        with self.assertRaisesMessage(ValueError, 'CMYK의 기술만'):
            self.set_card(session, card)
        with self.assertRaises(PermissionDenied):
            set_practice_card(session, 'p1', 'wrong', card_instance_id=card)
