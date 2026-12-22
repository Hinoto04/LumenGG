"""콤보 루트 연구(훈련장): 판정 기록에서 루트 초안을 뽑고, 루트를 저장·공유한다."""

import json

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from card.models import Card, Character
from common.models import SiteSettings

from .combo_export import condition_lines
from .combo_research import ComboRouteError, clean_conditions, clean_submission, extract_combo_drafts
from .game.engine import AutomaticGameEngine
from .models import ComboResearchRoute


def card(instance_id, code, name, frame, zone, type_='공격', pos=None, keyword=''):
    return {
        'instance_id': instance_id, 'code': code, 'name': name, 'frame': frame, 'type': type_, 'zone': zone,
        'pos': pos, 'keyword': keyword,
    }


def event(id_, type_, actor, **payload):
    return {'id': id_, 'type': type_, 'actor': actor, 'payload': payload}


PASSIVE_STATE = {
    'hidden_bond': {'count': 2, 'label': 'hidden_bond', 'display_label': '은연'},
    'spider_token': {'count': 3, 'label': '거미 토큰', 'token_key': 'spider', 'derived': True},
    'frost': {'value': False, 'label': 'frost', 'display_label': '서리'},
    'charge': {'value': True, 'label': 'charge', 'display_label': '차지'},
}


def research_document():
    """p1: 배드 캐쳐(시동기) 히트 → 캐치로 레그 돌 → 콤보 퀵 악센트(6속도 선택) → 아리나 바트망.
    루멘 존의 「거미」 효과가 콤보 중 발동하고, 아리나 효과로 리스트 카드를 고른다."""
    zones = {
        'battle': [card('a1', 'ST6-005', '배드 캐쳐', 9, 'battle'), card('a2', 'ST6-008', '레그 돌', 12, 'battle')],
        'hand': [card('a4', 'ST6-007', '아리나 바트망', 11, 'hand', pos='중단', keyword='비올라/그랩/콤보 변속/')],
        'list': [card('a3', 'UNC-AT-038', '퀵 악센트', 5, 'list'), card('a6', 'ST6-001', '쉐도우 컷', 5, 'list')],
        'lumen': [card('a5', 'TK-1', '「거미」', None, 'lumen', '토큰')],
        'passive': [card('ps', 'ST6-PS1', '매튜드', None, 'passive', '특성')],
    }
    snapshot_catch = {
        'side': 'p1', 'hp': 4000, 'fp': 5, 'initial_hp': 5000, 'passive_state': PASSIVE_STATE,
        'zones': {'a1': 'battle', 'a2': 'hand', 'a3': 'list', 'a4': 'hand', 'a5': 'lumen', 'ps': 'passive'},
        'battle': ['a1'], 'counter_max': {'hidden_bond': 3},
    }
    snapshot_judged = {
        **snapshot_catch, 'fp': 6,
        'passive_state': {**PASSIVE_STATE, 'hidden_bond': {'count': 1, 'label': 'hidden_bond', 'display_label': '은연'}},
    }
    snapshot_combo = {
        **snapshot_catch, 'fp': 3,
        'zones': {**snapshot_catch['zones'], 'a2': 'battle'}, 'battle': ['a1', 'a2'],
    }
    events = [
        event('e1', 'battle_revealed', 'system', p1={'card_instance_id': 'a1', 'card_code': 'ST6-005', 'card_label': '배드 캐쳐'},
              p2={'card_instance_id': 'b1', 'card_code': 'ST1-011', 'card_label': '스탠딩 가드'}),
        event('e2', 'battle_judged', 'system', speed={'p1': 9, 'p2': 3}),
        event('e2a', 'decision_resolved', 'p1', kind='optional_effect', prompt='발동?', selected=['accept']),
        event('e3', 'effect_resolved', 'p1', card_instance_id='a1', card_code='ST6-005', card_label='배드 캐쳐',
              ability_id='st6-005-n1', effect_label='히트 시 은연 1개'),
        event('e3a', 'decision_resolved', 'p1', kind='effect_choice', prompt='보낼 카드', selected=['a6'],
              selected_options=[{'id': 'a6', 'label': '쉐도우 컷', 'card_instance_id': 'a6', 'card_code': 'ST6-001'}]),
        event('e3b', 'decision_resolved', 'p1', kind='effect_choice', prompt='캐치할 카드', selected=['a2'],
              selected_options=[{'id': 'a2', 'label': '레그 돌', 'card_instance_id': 'a2', 'card_code': 'ST6-008'}]),
        event('e3c', 'decision_resolved', 'p1', kind='effect_choice', prompt='속도', selected=['6'],
              selected_options=[{'id': '6', 'label': '6속도'}]),
        event('e4', 'effect_resolved', 'p2', card_instance_id='b1', card_code='ST1-011', card_label='스탠딩 가드',
              ability_id='x', effect_label='상대 효과'),
        event('e4a', 'damage_dealt', 'p1', target='p2', amount=500, source='battle'),
        event('e4b', 'damage_dealt', 'p1', target='p2', amount=100, source='effect'),
        event('e4c', 'damage_dealt', 'p2', target='p1', amount=50, source='effect'),
        event('e5', 'catch_started', 'p1', owner='p1'),
        event('e6', 'card_moved', 'p1', card_instance_id='a2', from_zone='hand', to_zone='battle', to_player='p1',
              reason='catch', card_code='ST6-008', card_label='레그 돌'),
        event('e7', 'speed_fixed', 'p1', card_instance_id='a2', speed=10),
        event('e8', 'catch_ended', 'p1'),
        event('e9', 'combo_started', 'p1', source_card_instance_id='a2'),
        event('e10', 'combo_first_selected', 'p1', card_instance_id='a3', combo_speed=6),
        event('e11', 'combo_card_used', 'p1', card_instance_id='a3', damage=400),
        event('e12', 'damage_dealt', 'p1', target='p2', amount=400, source='combo'),
        event('e13', 'effect_resolved', 'p1', card_instance_id='a5', card_code='TK-1', card_label='「거미」',
              ability_id='tk-1-n1', effect_label='콤보 시 데미지 +100'),
        event('e14', 'combo_card_used', 'p1', card_instance_id='a4', damage=600),
        event('e15', 'effect_resolved', 'p1', card_instance_id='a4', card_code='ST6-007', card_label='아리나 바트망',
              ability_id='st6-007-n1', effect_label='리스트에서 기술 1장을 패로'),
        event('e16', 'decision_resolved', 'p1', kind='effect_choice', prompt='가져올 기술', selected=['a6'],
              selected_options=[{'id': 'a6', 'label': '쉐도우 컷'}]),
        event('e17', 'damage_dealt', 'p1', target='p2', amount=600, source='combo'),
        event('e18', 'combo_ended', 'p1', used=['a3', 'a4']),
    ]
    return {
        'state': {
            'players': {
                'p1': {'character': {'id': 7, 'name': '비올라'}, 'zones': zones},
                'p2': {'character': {'id': 1, 'name': '세츠메이'}, 'zones': {}},
            },
            'engine': {'research_snapshots': {'e2:p1': snapshot_judged, 'e5': snapshot_catch, 'e9': snapshot_combo}},
        },
        'events': events,
    }


class ExtractDraftTests(SimpleTestCase):
    def test_route_includes_starter_catch_combo_and_effects(self):
        drafts = extract_combo_drafts(research_document())

        self.assertEqual(len(drafts), 1)
        draft = drafts[0]
        self.assertEqual(draft['character'], {'id': 7, 'name': '비올라'})
        # 시동기 500 + 시동기 효과 100 + 콤보 400·600(내가 받은 데미지는 빼고)
        self.assertEqual(draft['damage'], 1600)
        route = draft['route']
        self.assertEqual([step['damage'] for step in route], [500, None, 400, None, 600])
        self.assertEqual(
            [(step['kind'], step['name'], step['speed'], step['speed_chosen']) for step in route],
            [
                ('starter', '배드 캐쳐', 9, False),
                ('catch', '레그 돌', 10, True),
                ('combo', '퀵 악센트', 6, False),
                ('effect', '「거미」', None, False),
                ('combo', '아리나 바트망', 11, False),
            ],
        )
        # 판정 때 시동기 효과(상대 효과는 넣지 않는다), 콤보 중 카드 효과와 고른 선택지
        self.assertEqual([e['label'] for e in route[0]['effects']], ['히트 시 은연 1개'])
        # 발동 여부는 빼고, 효과에서 고른 것만 그 효과의 단계에 붙는다.
        # 루트에 안 쓰는 카드를 고른 선택은 AI가 고르고(free), 루트 카드(캐치)를 고른 선택과 카드가 아닌 선택은 고정이다.
        self.assertEqual(route[0]['choices'], [
            {'prompt': '보낼 카드', 'selected': ['쉐도우 컷'], 'cards': True, 'free': True},
            {'prompt': '캐치할 카드', 'selected': ['레그 돌'], 'cards': True, 'free': False},
            {'prompt': '속도', 'selected': ['6속도'], 'cards': False, 'free': False},
        ])
        self.assertEqual(route[4]['effects'][0]['label'], '리스트에서 기술 1장을 패로')
        # 선택지에 카드 정보가 없으면 카드 선택으로 보지 않는다.
        self.assertEqual(route[4]['choices'], [{'prompt': '가져올 기술', 'selected': ['쉐도우 컷'], 'cards': False, 'free': False}])
        self.assertNotIn('instance_id', route[0])

    def test_reused_battle_card_is_recorded_each_time(self):
        """템포 드 두처럼 배틀 존의 카드를 다시 쓰면 두 번째 사용도 새 단계로 남는다(효과는 그 사용에 붙는다)."""
        document = research_document()
        events = document['events']
        end = next(i for i, item in enumerate(events) if item['type'] == 'combo_ended')
        events[end:end] = [
            event('r1', 'combo_card_used', 'p1', card_instance_id='a3', damage=300),
            event('r2', 'effect_resolved', 'p1', card_instance_id='a3', card_code='UNC-AT-038', card_label='퀵 악센트',
                  ability_id='reuse', effect_label='배틀 존에서 다시 사용'),
            event('r3', 'damage_dealt', 'p1', target='p2', amount=300, source='combo'),
        ]

        route = extract_combo_drafts(document)[0]['route']

        combos = [(step['name'], step['speed'], step['damage']) for step in route if step['kind'] == 'combo']
        self.assertEqual(combos, [('퀵 악센트', 6, 400), ('아리나 바트망', 11, 600), ('퀵 악센트', 5, 300)])
        self.assertEqual(route[-1]['effects'], [{'label': '배틀 존에서 다시 사용', 'ability_id': 'reuse'}])
        self.assertEqual(route[2]['effects'], [])

    def test_conditions_record_start_state_and_card_zones(self):
        conditions = extract_combo_drafts(research_document())[0]['conditions']

        # 체력·FP 조건은 처음에 막대 전체(최소~최대)다. FP는 음수도 된다.
        self.assertEqual(conditions['hp'], {'value': 4000, 'min': 0, 'max': 5000, 'limit': 5000, 'floor': 0})
        self.assertEqual(conditions['fp'], {'value': 6, 'min': -10, 'max': 20, 'limit': 20, 'floor': -10})
        # 판정 때(시동기 효과 전) 상태: FP 6, 은연 1
        self.assertEqual(conditions['fp']['value'], 6)
        self.assertEqual(conditions['starter'], {'code': 'ST6-005', 'name': '배드 캐쳐'})
        # 캐치 카드는 캐치 전 영역(패), 콤보 카드는 그때 영역, 효과를 낸 루멘 존 카드도 조건. 특성은 넣지 않는다.
        self.assertEqual(
            [(c['name'], c['role'], c['zones']) for c in conditions['cards']],
            [('레그 돌', 'route', ['hand']), ('퀵 악센트', 'route', ['list']),
             ('아리나 바트망', 'route', ['hand']), ('「거미」', 'effect', ['lumen'])],
        )
        self.assertEqual(
            [(c['key'], c['kind'], c['min'], c['max'], c['limit']) for c in conditions['counters']],
            # 은연은 효과가 정한 최대치(3)까지만, 최대치를 모르는 토큰은 0~19·무한
            [('hidden_bond', 'counter', 1, 1, 3), ('spider_token', 'token', 3, 3, None)],
        )
        self.assertEqual(
            [(s['label'], s['value'], s['require']) for s in conditions['states']],
            [('차지', True, 'on'), ('서리', False, 'any')],
        )

    def test_mutual_combo_without_cards_is_not_a_draft(self):
        document = research_document()
        document['events'] = document['events'][:2] + [
            event('m1', 'combo_started', 'p1', mutual=True), event('m2', 'combo_ended', 'p1', used=[]),
        ]
        self.assertEqual(extract_combo_drafts(document), [])


class EngineSnapshotTests(SimpleTestCase):
    def state(self, research):
        return {
            'players': {
                side: {
                    'hp': 3000, 'fp': 4, 'initial_hp': 5000,
                    'passive_state': {'hidden_bond': {'count': 1, 'label': 'hidden_bond'}},
                    'zones': {'battle': [{'instance_id': f'{side}-1', 'code': 'X'}], 'hand': [{'instance_id': f'{side}-2'}]},
                }
                for side in ('p1', 'p2')
            },
            'engine': {'settings': {'combo_research': research}},
        }

    def test_combo_start_records_player_snapshot_only_when_enabled(self):
        ruleset = {'cards': {'X': {'effect_definition': {'abilities': [{'effects': [
            {'op': 'change_counter', 'counter': 'hidden_bond', 'amount': 1, 'max': 3},
            {'op': 'change_counter', 'counter': 'hidden_bond', 'amount': -1},
        ]}]}}}}
        engine = AutomaticGameEngine(self.state(True), ruleset)
        started = engine.emit('combo_started', 'p1', {})
        engine.emit('combo_card_used', 'p1', {})
        snapshot = engine.engine_state['research_snapshots'][started['id']]
        self.assertEqual(len(engine.engine_state['research_snapshots']), 1)
        self.assertEqual((snapshot['hp'], snapshot['fp']), (3000, 4))
        self.assertEqual(snapshot['zones'], {'p1-1': 'battle', 'p1-2': 'hand'})
        self.assertEqual(snapshot['battle'], ['p1-1'])
        self.assertEqual(snapshot['passive_state']['hidden_bond']['count'], 1)
        self.assertEqual(snapshot['counter_max'], {'hidden_bond': 3})

        judged = engine.emit('battle_judged', 'system', {})
        self.assertIn(f"{judged['id']}:p2", engine.engine_state['research_snapshots'])
        self.assertEqual(len(engine.engine_state['research_snapshots']), 3)

        plain = AutomaticGameEngine(self.state(False), {'cards': {}})
        plain.emit('combo_started', 'p1', {})
        self.assertNotIn('research_snapshots', plain.engine_state)


class CleanSubmissionTests(SimpleTestCase):
    def body(self, **changes):
        draft = extract_combo_drafts(research_document())[0]
        return {'name': '은연 콤보', 'note': '비고', 'visibility': 'private', **draft, **changes}

    def test_accepts_a_draft_with_widened_ranges(self):
        body = self.body()
        body['conditions']['fp'].update(min=2, max=9)
        body['conditions']['cards'][0]['zones'] = ['hand', 'list']
        body['conditions']['counters'][0].update(min=1, max=None)
        body['conditions']['states'][1]['require'] = 'off'
        fields = clean_submission(body)

        self.assertFalse(fields['is_public'])
        self.assertEqual(fields['conditions']['fp'], {'value': 6, 'min': 2, 'max': 9, 'limit': 20, 'floor': -10})
        # 최대치(3)가 있는 카운터는 무한을 최대치로 바꾼다.
        self.assertEqual(fields['conditions']['counters'][0]['max'], 3)
        self.assertEqual(fields['conditions']['cards'][0]['zones'], ['hand', 'list'])
        self.assertEqual(fields['conditions']['states'][1]['require'], 'off')
        self.assertEqual(fields['route'][2]['speed'], 6)

    def test_negative_fp_and_counter_limit(self):
        body = self.body()
        body['conditions']['fp'].update(min=-3, max=0)
        self.assertEqual(clean_submission(body)['conditions']['fp']['min'], -3)
        body['conditions']['fp'].update(min=-11)
        with self.assertRaises(ComboRouteError):
            clean_submission(body)
        body = self.body()
        body['conditions']['counters'][0].update(max=4)  # 은연 최대치 3을 넘는다
        with self.assertRaises(ComboRouteError):
            clean_submission(body)

    def test_rejects_bad_input(self):
        with self.assertRaises(ComboRouteError):
            clean_submission(self.body(name=' '))
        body = self.body()
        body['conditions']['hp'].update(min=4500, max=4000)
        with self.assertRaises(ComboRouteError):
            clean_submission(body)
        body = self.body()
        body['conditions']['counters'][0]['max'] = 25
        with self.assertRaises(ComboRouteError):
            clean_submission(body)
        body = self.body()
        body['conditions']['cards'][0]['zones'] = []
        with self.assertRaises(ComboRouteError):
            clean_submission(body)
        body['conditions']['cards'][0]['enabled'] = False
        self.assertFalse(clean_conditions(body['conditions'])['cards'][0]['enabled'])
        with self.assertRaises(ComboRouteError):
            clean_submission(self.body(route=[r for r in self.body()['route'] if r['kind'] != 'combo']))


class ComboRouteTestCase(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.author = users.create_user('author', password='x')
        self.other = users.create_user('other', password='x')
        self.staff = users.create_user('staff', password='x', is_staff=True)

    def post(self, url, body):
        return self.client.post(url, data=json.dumps(body), content_type='application/json')

    def save(self, **changes):
        draft = extract_combo_drafts(research_document())[0]
        body = {'name': '은연 콤보', 'note': '비고', 'visibility': 'public', 'release_version': 'r1', **draft, **changes}
        return self.post(reverse('battlelog:playComboRoutes'), body)


class ComboRouteAPITests(ComboRouteTestCase):
    def test_save_needs_login_and_lists_public_and_own(self):
        self.assertEqual(self.save().status_code, 401)
        self.client.force_login(self.author)
        response = self.save()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['route']['can_edit'])
        self.save(name='비공개', visibility='private')
        route = ComboResearchRoute.objects.get(name='은연 콤보')
        self.assertEqual((route.character_id, route.release_version, route.damage), (7, 'r1', 1600))

        mine = self.client.get(reverse('battlelog:playComboRoutes'), {'mine': '1'}).json()['routes']
        self.assertEqual({row['name'] for row in mine}, {'은연 콤보', '비공개'})
        self.client.force_login(self.other)
        rows = self.client.get(reverse('battlelog:playComboRoutes'), {'character': '7'}).json()['routes']
        self.assertEqual([row['name'] for row in rows], ['은연 콤보'])
        self.assertFalse(rows[0]['can_edit'])
        self.assertEqual(rows[0]['author'], 'author')
        self.assertEqual(self.client.get(reverse('battlelog:playComboRoutes'), {'character': '3'}).json()['routes'], [])
        private = ComboResearchRoute.objects.get(name='비공개')
        self.assertEqual(self.client.get(reverse('battlelog:playComboRoute', args=[private.id])).status_code, 404)

    def test_only_author_or_staff_edits_and_deletes(self):
        self.client.force_login(self.author)
        route_id = self.save().json()['route']['id']
        url = reverse('battlelog:playComboRoute', args=[route_id])

        self.client.force_login(self.other)
        self.assertEqual(self.post(url, {'name': '가로채기'}).status_code, 403)

        self.client.force_login(self.author)
        response = self.post(url, {'name': '새 이름', 'visibility': 'private'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['route']['name'], '새 이름')
        self.assertEqual(response.json()['route']['visibility'], 'private')
        self.assertEqual(response.json()['route']['note'], '비고')

        # 루트를 고칠 때는 선택의 AI 판단(free)만 바뀌고 단계는 그대로다.
        saved = response.json()['route']['route']
        changed = json.loads(json.dumps(saved))
        changed[0]['choices'][0]['free'] = False
        changed[0]['choices'][2]['free'] = True  # 카드가 아닌 선택은 free가 될 수 없다
        changed[0]['name'] = '바꿔치기'
        route = self.post(url, {'route': changed}).json()['route']['route']
        self.assertEqual([c['free'] for c in route[0]['choices']], [False, False, False])
        self.assertEqual(route[0]['name'], '배드 캐쳐')

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 404)  # 비공개는 운영진 목록에도 없다
        self.client.force_login(self.author)
        self.post(url, {'visibility': 'public'})
        self.client.force_login(self.staff)
        self.assertTrue(self.post(url, {'delete': True}).json()['deleted'])
        self.assertFalse(ComboResearchRoute.objects.exists())

    def test_drafts_need_a_seat_of_a_practice_session(self):
        from .models import LumenSimulatorSession

        session = LumenSimulatorSession.objects.create(view_token='research', player1_token='a', player2_token='b')
        url = reverse('battlelog:playComboDrafts', args=['research'])
        self.assertEqual(self.post(url, {'seat': 'p1', 'seat_token': 'wrong'}).status_code, 403)
        self.assertEqual(self.post(url, {'seat': 'p1', 'seat_token': 'a'}).status_code, 409)

        session.document = {**research_document(), 'practice': {'enabled': True}}
        session.save(update_fields=['document'])
        data = self.post(url, {'seat': 'p2', 'seat_token': 'b'}).json()
        self.assertEqual([draft['number'] for draft in data['drafts']], [1])
        self.assertEqual(data['drafts'][0]['side'], 'p1')


class ComboExportTests(ComboRouteTestCase):
    """글로 내보내기(combo_export.py)."""

    def export(self, *routes, **options):
        ids = ','.join(str(route.id) for route in routes)
        return self.client.get(reverse('battlelog:playComboExport'), {'ids': ids, **options})

    def make(self, **changes):
        self.client.force_login(self.author)
        response = self.save(**changes)
        self.assertEqual(response.status_code, 201, response.content)
        return ComboResearchRoute.objects.get(pk=response.json()['route']['id'])

    def test_user_text_is_escaped(self):
        draft = extract_combo_drafts(research_document())[0]
        draft['route'][0]['name'] = '<img src=x onerror=alert(1)>'
        draft['conditions']['cards'][0]['name'] = '<b>카드</b>'
        route = self.make(**draft, name='<script>alert(1)</script>', note='첫 줄\n<i>둘째</i>')
        data = self.export(route).json()
        for raw in ('<script', '<img src=x', '<b>카드', '<i>'):
            self.assertNotIn(raw, data['html'])
        self.assertIn('첫 줄<br>&lt;i&gt;둘째&lt;/i&gt;', data['html'])
        self.assertIn('<script>alert(1)</script>', data['text'])

    def test_only_narrowed_conditions_are_written(self):
        conditions = extract_combo_drafts(research_document())[0]['conditions']
        conditions['fp'].update(min=2)
        conditions['hp'].update(max=3000)
        conditions['counters'][0].update(min=1, max=3)
        conditions['counters'][1]['enabled'] = False
        for state in conditions['states']:
            state['require'] = 'any'
        conditions['states'][0]['require'] = 'off'
        for item in conditions['cards'][1:]:
            item['enabled'] = False
        conditions['cards'][0]['zones'] = ['hand', 'list']
        lines = condition_lines(clean_conditions(conditions))
        self.assertEqual(lines, [
            '내 체력 3000 이하', 'FP 2 이상', f"손패·리스트에 「{conditions['cards'][0]['name']}」",
            f"{conditions['counters'][0]['label']} 1 이상", f"{conditions['states'][0]['label']} 꺼짐",
        ])

    def test_options_order_and_visibility(self):
        first, hidden = self.make(name='첫째'), self.make(name='숨김', visibility='private')
        text = self.export(hidden, first).json()['text']
        self.assertLess(text.index('숨김'), text.index('첫째'))
        self.assertIn('비고', text)
        self.assertIn('콤보 시작 조건', text)
        bare = self.export(first, note='0', conditions='0', effects='0').json()
        for heading in ('비고', '콤보 시작 조건', '효과와 선택'):
            self.assertNotIn(heading, bare['text'])
            self.assertNotIn(heading, bare['html'])
        self.client.force_login(self.other)
        self.assertEqual(self.export(hidden, first).json()['count'], 1)
        self.assertEqual(self.export(hidden).status_code, 404)
        self.assertEqual(self.client.get(reverse('battlelog:playComboExport'), {'ids': 'x,9²'}).status_code, 404)

    def test_cards_link_and_show_images(self):
        character = Character.objects.create(name='A', description='', group='', datas={})
        step = extract_combo_drafts(research_document())[0]['route'][0]
        item = Card.objects.create(name=step['name'], code=step['code'], character=character, img_mid='https://images.hinoto.kr/a.webp')
        route = self.make()
        html = self.export(route).json()['html']
        self.assertIn(f'href="https://lumen.hinoto.kr/detail/{item.id}/"', html)
        self.assertIn('src="https://images.hinoto.kr/a.webp"', html)
        self.assertNotIn('<img', self.export(route, images='0').json()['html'])


    def test_old_routes_add_the_printed_starter_damage(self):
        """시동기 데미지를 적기 전에 저장한 루트는 카드에 적힌 데미지를 더한 어림값이다."""
        route = self.make()
        self.assertIn('데미지 1600 ', self.export(route).json()['text'])
        route.route[0]['damage'] = None
        route.damage = 1000
        route.save()
        character = Character.objects.create(name='A', description='', group='', datas={})
        Card.objects.create(name='배드 캐쳐', code=route.route[0]['code'], character=character, damage=300)
        self.assertIn('데미지 약 1300 ', self.export(route).json()['text'])
        row = self.client.get(reverse('battlelog:playComboRoutes')).json()['routes'][0]
        self.assertEqual((row['damage'], row['damage_estimated']), (1300, True))
        # 고쳐 저장해도 어림값이 저장값에 더해지지 않는다.
        url = reverse('battlelog:playComboRoute', args=[route.id])
        self.assertEqual(self.post(url, {'name': '새 이름'}).json()['route']['damage'], 1300)
        route.refresh_from_db()
        self.assertEqual(route.damage, 1000)

    def test_deck_editors_offer_the_picker(self):
        SiteSettings.objects.create(name='갯수예외처리카드', setting={})
        self.client.force_login(self.author)
        for agent in ('Desktop', 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile'):
            response = self.client.get(reverse('deck:create'), HTTP_USER_AGENT=agent, follow=True)
            self.assertContains(response, 'data-combo-insert')
            self.assertContains(response, reverse('battlelog:playComboExport'))


class CardRuleTests(SimpleTestCase):
    def test_card_condition_carries_traits_and_default_rule(self):
        cards = extract_combo_drafts(research_document())[0]['conditions']['cards']
        arina = next(c for c in cards if c['name'] == '아리나 바트망')

        self.assertEqual(arina['match'], 'name')
        self.assertEqual(arina['traits'], {
            'speed': 11, 'positions': ['중단'], 'type': '공격', 'keywords': ['비올라', '그랩', '콤보 변속'],
        })
        self.assertEqual(arina['rule'], {
            'speed_min': 11, 'speed_max': 11, 'positions': ['중단'], 'types': ['공격'], 'keywords': [],
        })

    def test_clean_rule_condition_and_describe(self):
        draft = extract_combo_drafts(research_document())[0]
        conditions = draft['conditions']
        arina = next(c for c in conditions['cards'] if c['name'] == '아리나 바트망')
        arina['match'] = 'rule'
        arina['rule'] = {'speed_min': 9, 'speed_max': 11, 'positions': ['중단', '하단', '엉뚱'], 'types': ['공격'],
                         'keywords': ['그랩']}

        cleaned = next(c for c in clean_conditions(conditions)['cards'] if c['name'] == '아리나 바트망')
        self.assertEqual(cleaned['match'], 'rule')
        self.assertEqual(cleaned['rule']['positions'], ['중단', '하단'])
        self.assertEqual(cleaned['rule_text'], '9~11속도 중단 하단 공격 #그랩')

        arina['rule'] = {'speed_min': 12, 'speed_max': 9}
        with self.assertRaises(ComboRouteError):
            clean_conditions(conditions)
