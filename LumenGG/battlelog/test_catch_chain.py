"""편의성 · 귀섬 연속 캐치: 고른 장수만큼 한 명령으로 이어서 캐치한다(selections.catch_chain)."""

from django.test import SimpleTestCase

from .game.drafts import build_effect_draft
from .game.engine import AutomaticGameEngine
from .test_automatic_engine import attack, base_state, defense, ruleset
from .test_reported_fixes import SAFETY_DISTANCE_TEXT

GWISEOM_TEXT = (
    '이 기술은 덱에 5장까지 넣을 수 있다.\n'
    '이 기술은 레디할 수 없다.\n'
    '①캐치 시, 루멘 존의 이 기술로 캐치할 수 있다.\n'
    '②사용 후, 이 기술을 사이드 덱으로 보낸다.\n'
    '그 후, 1FP를 얻는다.'
)


def chain_engine(*, my_frame=5, their_frame=6, distance=True, gwiseom=5, hp=5000, battle_end=False):
    """p1이 히트로 FP를 얻어 루멘 존의 귀섬으로 캐치할 수 있는 배틀을 연다."""
    mine = attack('mine', 'p1', code='MINE', frame=my_frame, hit='3', counter='3')
    costs = [defense(f'cost-{index}', 'p1') for index in range(2)]
    theirs = attack('theirs', 'p2', code='THEIRS', frame=their_frame)
    theirs['guard'] = '-3'
    blades = []
    for index in range(gwiseom):
        blade = attack(f'gwiseom-{index}', 'p1', code='RFS-AT-002', frame=1, damage=100)
        blade['face_up'] = True
        blades.append(blade)
    state = base_state([mine, *costs], [theirs], hp=hp)
    state['players']['p1']['zones']['lumen'] = list(blades)
    rules = ruleset(mine, *costs, theirs, *blades)
    rules['cards']['THEIRS']['guard'] = '-3'
    rules['cards']['RFS-AT-002']['effect_definition'] = build_effect_draft('RFS-AT-002', GWISEOM_TEXT)
    if battle_end:
        # 연속 캐치가 끝난 뒤 처리하는 효과
        rules['cards']['MINE']['effect_definition'] = {
            'schema_version': 1,
            'abilities': [{
                'id': 'mine-n1', 'kind': 'effect', 'mode': 'optional', 'timing': 'cleanup',
                'label': '배틀 페이즈 종료 시', 'trigger': {'event': 'battle_end'},
                'active_zones': ['battle'],
                'effects': [{'op': 'change_hp', 'player': {'controller': True}, 'amount': 100}],
            }],
        }
    if distance:
        state['players']['p1']['zones']['lumen'].append({
            'instance_id': 'p1-distance', 'kind': 'card', 'owner': 'p1',
            'code': 'CB03-AT-034', 'name': '세이프티 디스턴스', 'type': '특수', 'face_up': True,
        })
        rules['cards']['CB03-AT-034'] = {
            'code': 'CB03-AT-034', 'name': '세이프티 디스턴스', 'type': '특수',
            'effect_definition': build_effect_draft('CB03-AT-034', SAFETY_DISTANCE_TEXT),
        }
    engine = AutomaticGameEngine.initialize(state, rules, seed='catch-chain', run_startup=False)
    act(engine, 'p1', 'pass_phase')
    act(engine, 'p2', 'pass_phase')
    act(engine, 'p1', 'ready_card', 'mine')
    act(engine, 'p2', 'ready_card')
    return engine


def act(engine, role, kind, pick=None, **selections):
    engine.submit_action(role, next(
        action for action in engine.legal_actions(role)
        if action['type'] == kind and (pick is None or action['payload'].get('card_instance_id') == pick)
    )['action_id'], selections)


def decide(engine, choice, mute=False, role='p1'):
    act(engine, role, 'submit_decision', selected=[choice], **({'mute_turn': True} if mute else {}))


def pending(engine):
    return engine.engine_state.get('pending_decision') or {}


def zone(engine, name, side='p1'):
    return [card['instance_id'] for card in engine.state['players'][side]['zones'][name]]


def catches(engine):
    return [
        event['payload']['card_instance_id'] for event in engine.events
        if event['type'] == 'card_moved' and event['payload'].get('reason') == 'catch'
    ]


def blades(engine, name='lumen'):
    return [card for card in zone(engine, name) if card.startswith('gwiseom')]


class CatchChainTests(SimpleTestCase):
    def opened(self, *, mute=True, **kwargs):
        """첫 기술의 세이프티 디스턴스를 넘기고(mute면 이번 턴 발동하지 않기) 캐치 창까지 간다."""
        engine = chain_engine(**kwargs)
        if pending(engine):
            decide(engine, *(('accept', True) if mute else ('decline',)))
        self.assertEqual(engine.engine_state['step'], 'catch')
        return engine

    def test_safety_distance_asks_on_every_catch(self):
        engine = self.opened(mute=False)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0')
        self.assertEqual(pending(engine)['source']['card_code'], 'CB03-AT-034')

    def test_one_command_catches_the_chosen_number(self):
        engine = self.opened()
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 3})
        self.assertEqual(len(catches(engine)), 3)
        self.assertEqual((len(blades(engine)), len(blades(engine, 'side'))), (2, 3))
        # 고른 장수를 다 쓰면 다음 캐치는 다시 직접 고른다.
        self.assertEqual(engine.engine_state['step'], 'catch')
        self.assertNotIn('catch_chain', engine.engine_state)
        self.assertFalse(pending(engine))
        self.assertIn('p1-distance', zone(engine, 'lumen'))

    def test_result_equals_catching_one_by_one(self):
        chained = self.opened(battle_end=True)
        act(chained, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 5})
        single = self.opened(battle_end=True)
        for index in range(5):
            act(single, 'p1', 'play_catch_card', f'gwiseom-{index}')
        # 마지막 귀섬까지 처리한 뒤 배틀 종료 시 효과를 똑같이 묻는다.
        for engine in (chained, single):
            self.assertEqual(pending(engine)['source']['card_code'], 'MINE')
            decide(engine, 'accept')
            self.assertNotIn('catch_chain', engine.engine_state)
        self.assertEqual(chained.state['players'], single.state['players'])
        self.assertEqual(chained.state['phase'], single.state['phase'])

        def log(engine):
            return [
                (event['type'], event['actor'], event['payload'].get('after'), event['payload'].get('card_instance_id'))
                for event in engine.events
                if event['type'] not in {'command', 'clock_started', 'clock_stopped', 'catch_chain_started'}
            ]
        self.assertEqual(log(chained), log(single))

    def test_waits_for_a_real_choice_then_goes_on(self):
        # 세이프티 디스턴스는 캐치마다 묻고, 답하면 남은 장수를 이어 간다.
        engine = self.opened(mute=False)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 3})
        for made in (1, 2, 3):
            self.assertEqual(len(catches(engine)), made)
            self.assertEqual(pending(engine)['source']['card_code'], 'CB03-AT-034')
            decide(engine, 'decline')
        self.assertEqual(len(catches(engine)), 3)
        self.assertEqual(engine.engine_state['step'], 'catch')
        self.assertNotIn('catch_chain', engine.engine_state)

    def test_muting_in_the_middle_finishes_the_rest(self):
        engine = self.opened(mute=False)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 3})
        self.assertEqual(len(catches(engine)), 1)
        decide(engine, 'accept', True)
        self.assertEqual(len(catches(engine)), 3)
        self.assertFalse(pending(engine))
        self.assertIn('p1-distance', zone(engine, 'lumen'))

    def test_accepting_in_the_middle_goes_on(self):
        engine = self.opened(mute=False)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 3})
        self.assertEqual(len(catches(engine)), 1)
        decide(engine, 'accept')
        while pending(engine):
            decide(engine, pending(engine)['options'][0]['id'])
        self.assertEqual(len(catches(engine)), 3)

    def test_lethal_catch_ends_the_game(self):
        engine = self.opened(hp=600)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 5})
        self.assertEqual(engine.engine_state['status'], 'finished')
        self.assertEqual(len(catches(engine)), 2)
        self.assertNotIn('catch_chain', engine.engine_state)

    def test_count_is_limited_and_bad_requests_play_one(self):
        engine = self.opened(gwiseom=2)
        act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain={'count': 99})
        started = next(event for event in engine.events if event['type'] == 'catch_chain_started')
        self.assertEqual(started['payload'], {'card_code': 'RFS-AT-002', 'count': 2})
        self.assertEqual(len(catches(engine)), 2)
        for bad in ({'count': 1}, {'count': 'x'}, 3, {'auto': []}):
            engine = self.opened(distance=False)
            act(engine, 'p1', 'play_catch_card', 'gwiseom-0', catch_chain=bad)
            self.assertEqual(len(catches(engine)), 1, bad)
