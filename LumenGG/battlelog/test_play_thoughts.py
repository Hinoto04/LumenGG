"""리플레이의 "AI 판단": 고를 때의 선택지와 확률(game.ai_thought), 브라우저가 보낸 값 거르기, 장면에 남기고 돌려주기(play_thoughts)."""

import json
from collections import Counter
from unittest.mock import patch

from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from . import ai_client, play_thoughts, test_play_records as records
from .game import ai_thought
from .game.ai import AIDecision
from .game.ai_player import decide_action
from .game.neural.export.light_agent import sample_policy_index
from .models import LumenSimulatorSession, SimulatorGameRecord
from .play_records import capture
from .test_ai_combo import combo_engine
from .test_neural_ai import effect_engine, get_engine, observe, ready_engine

HARD = {'level': 'hard', 'strength': 1.0}


def decide(engine, difficulty=HARD, seed='thought'):
    return decide_action(engine, observe(engine), 'p1', weights=None, seed=seed, difficulty=difficulty)


def by_code(thought):
    return {(option.get('codes') or [option.get('type')])[0]: option for option in thought['options']}


class ThoughtTests(SimpleTestCase):
    def check(self, decision):
        thought = decision.thought
        json.dumps(thought)
        self.assertEqual(sum(1 for option in thought['options'] if option.get('picked')), 1)
        self.assertAlmostEqual(sum(option['p'] for option in thought['options']), 1.0, delta=0.01)
        self.assertEqual(play_thoughts.clean(json.loads(json.dumps(thought))), thought)      # 거르면서 잃는 것이 없다
        return thought

    def test_a_ready_tells_the_odds_it_was_drawn_with(self):
        engine = ready_engine()
        seen, draw = [], sample_policy_index

        def spy(probs, key, **kwargs):
            seen.append((probs, kwargs))
            return draw(probs, key, **kwargs)

        with patch('battlelog.game.neural.export.light_agent.sample_policy_index', spy):
            decision = decide(engine)
        thought = self.check(decision)

        self.assertEqual((thought['kind'], thought['how']), ('ready', 'mix'))
        options = by_code(thought)
        self.assertTrue(options[decision.action['card']['code']]['picked'])
        self.assertEqual({item['code'] for item in thought['rival']}, {'P2-FAST', 'P2-GUARD'})
        # 실제로 뽑는 함수를 여러 번 돌린 비율과 같다.
        (probs, kwargs), = seen
        drawn = Counter(draw(probs, str(n), **kwargs) for n in range(4000))
        self.assertEqual(sorted(round(p, 1) for p in (n / 4000 for n in drawn.values())), sorted(round(o['p'], 1) for o in thought['options'] if o['p']))

    def test_the_odds_drop_what_is_never_drawn(self):
        self.assertEqual(ai_thought.drawn_odds([0.5, 0.46, 0.04], 1.0, 0.05), [0.5 / 0.96, 0.46 / 0.96, 0.0])

    def test_a_get_and_an_effect_tell_the_expected_wins(self):
        get = self.check(decide(get_engine()))
        self.assertEqual((get['kind'], get['how']), ('get', 'best'))
        options = by_code(get)
        self.assertGreater(options['P1-STRONG']['win'], options['P1-WEAK']['win'])

        effect = self.check(decide(effect_engine('opponent')))
        self.assertEqual((effect['kind'], effect['how']), ('decision', 'best'))
        self.assertTrue(all(option.get('win') is not None for option in effect['options']))
        self.assertTrue(effect['prompt'])

    def test_a_combo_tells_the_plan(self):
        engine = combo_engine()
        decision = decide(engine)
        self.assertEqual(decision.thought['kind'], 'combo')
        self.assertGreater(decision.thought['damage'], 0)
        self.assertTrue(decision.thought['route'])

    def test_the_rule_ai_tells_its_odds_too(self):
        for strength in (0.4, 1.0):
            thought = self.check(decide(ready_engine(), {'level': 'easy', 'strength': strength}))
            self.assertEqual((thought['kind'], thought['how']), ('ready', 'mix'))

    def test_what_a_browser_sends_is_cut_to_size(self):
        self.assertIsNone(play_thoughts.clean('x'))
        self.assertIsNone(play_thoughts.clean({'kind': 'ready', 'how': 'mix'}))
        self.assertIsNone(play_thoughts.clean({'kind': '<b>', 'how': 'mix', 'damage': 3}))
        found = play_thoughts.clean({
            'kind': 'ready', 'how': 'mix', 'evil': 'x' * 9999, 'damage': float('nan'), 'rival': [{'code': 3}, 'x'], 'route': 'abc',
            'options': [{'codes': ['c' * 999] * 99, 'label': 'l' * 999, 'p': 7, 'win': '1', 'picked': 1, 'more': {}}] * 99,
        })
        self.assertEqual(set(found), {'kind', 'how', 'options'})
        self.assertEqual(len(found['options']), play_thoughts.MAX_OPTIONS)
        self.assertEqual(found['options'][0], {'codes': ['c' * 40] * play_thoughts.MAX_CODES, 'label': 'l' * 120, 'p': 1.0})

    def test_the_thought_of_a_browser_answer_reaches_the_decision(self):
        session = LumenSimulatorSession(pk=987655)
        self.addCleanup(ai_client._hosts.clear)
        with patch.object(ai_client, 'offer', return_value={'version': 'v1'}):
            ai_client.register(session, 'tab', 'v1')
        thought = {'kind': 'ready', 'how': 'mix', 'options': [{'codes': ['A'], 'p': 0.7, 'picked': True}, {'codes': ['B'], 'p': 0.3}]}

        class Layer:
            async def send(self, channel, message):
                ai_client.answer(channel, {'id': message['id'], 'decision': {'action_id': 'abc', 'thought': thought}, 'ms': 1500})

        with patch.object(ai_client, 'get_channel_layer', return_value=Layer()):
            decision = ai_client.ask(session, {'state': {}}, 2.0)

        self.assertEqual(decision.details, {'client_ms': 1500})
        kept = play_thoughts.of_decision(decision, 'p2', 3)
        self.assertEqual(kept, {**thought, 'side': 'p2', 'turn': 3, 'by': 'client', 'ms': 1500})


class ThoughtRecordTests(TestCase):
    setUp_regulation = records.PlayRecordTests.setUp_regulation
    setUp = records.PlayRecordTests.setUp
    start = records.PlayRecordTests.start
    act = records.PlayRecordTests.act
    concede = records.PlayRecordTests.concede

    def thought(self, side='p2'):
        code = next(iter(self.release.snapshot['cards']))
        return code, play_thoughts.of_decision(AIDecision(action={}, selections={}, score=0, thought={
            'kind': 'ready', 'how': 'mix', 'options': [{'codes': [code], 'p': 0.7, 'picked': True}, {'codes': ['없는 카드'], 'p': 0.3}],
        }), side, 1)

    def replay(self, record):
        return Client().get(reverse('battlelog:playReplay', args=[record.token])).json()

    def test_a_thought_is_kept_with_the_scene_it_led_to(self):
        session = self.start()
        capture(session)
        code, thought = self.thought()
        session = self.act(session, 'p1', 'confirm_opening_review')
        session.ai_thoughts = [thought]
        capture(session)
        capture(session)      # 한 번만 남는다
        session = self.act(session, 'p2', 'confirm_opening_review')
        capture(session)
        capture(self.act(session, 'p1', 'concede'))
        record = SimulatorGameRecord.objects.get(session=session)

        data = self.replay(record)
        at, = data['ai']['thoughts']
        self.assertLess(int(at), len(data['frames']))
        self.assertEqual(data['ai']['thoughts'][at], [thought])
        self.assertEqual(data['ai']['cards'], {code: {'card_id': self.release.snapshot['cards'][code]['id'], 'name': self.release.snapshot['cards'][code]['name']}})
        self.assertNotIn('ai', data['frames'][int(at)])

    def test_a_scene_a_human_command_already_took_gets_the_thought(self):
        session = self.start()
        capture(session)
        _code, thought = self.thought()
        session.ai_thoughts = [thought]
        capture(session)      # 새 이벤트가 없다
        capture(self.concede(session))

        self.assertEqual(self.replay(SimulatorGameRecord.objects.get(session=session))['ai']['thoughts'], {'0': [thought]})

    def test_tournament_games_and_games_without_an_ai_have_none(self):
        session = self.start()
        capture(session)
        capture(self.concede(session))
        self.assertIsNone(self.replay(SimulatorGameRecord.objects.get(session=session))['ai'])

        session.document['tournament'] = {'id': 1}
        session.ai_thoughts = [self.thought()[1]]
        from .play_records import _taken_thoughts

        self.assertEqual(_taken_thoughts(session), [])
