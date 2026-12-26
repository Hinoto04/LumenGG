"""앱 마이페이지 API: 웹과 같은 규칙으로 꾸미기를 저장하고 해금을 알린다."""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from battlelog.models import SimulatorGameRecord
from card.models import Character
from common.models import UserAchievement, UserData
from deck.models import Deck
from tournament.models import Tournament, TournamentParticipant

API = '/api/mobile/v1'


class MobileProfileTests(TestCase):
    def setUp(self):
        self.user, self.other = [User.objects.create_user(name) for name in ('owner', 'other')]
        self.character = Character.objects.create(id=9001, name='둘째', description='', color='#336699', datas={})
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def win(self, count):
        for number in range(count):
            SimulatorGameRecord.objects.create(
                token=f'game-{number}', player1_user=self.user, player1_character={'id': self.character.id},
                player2_controller='ai', winner='p1', status='finished',
            )

    def test_login_is_required(self):
        for path in ('profile', 'unlocks'):
            self.assertEqual(APIClient().get(f'{API}/{path}').status_code, 401)

    def test_profile_shows_choices_progress_and_tournaments(self):
        self.win(2)
        Deck.objects.create(name='덱', author=self.user, character=self.character)
        tournament = Tournament.objects.create(name='나간 대회', organizer=self.other)
        TournamentParticipant.objects.create(tournament=tournament, user=self.user)
        Tournament.objects.create(name='연 대회', organizer=self.user)
        data = self.client.get(f'{API}/profile').json()
        self.assertEqual(data['selected'], {'panel': 'default', 'sleeve': 'default', 'character_id': None})
        # 열린 것만 고를 수 있고, 나머지는 업적의 보상으로만 보인다.
        self.assertEqual([row['key'] for row in data['panels']], ['default', 'blueprint', 'arena'])
        self.assertEqual([row['key'] for row in data['sleeves']], ['default', 'lumen'])
        self.assertEqual([group['key'] for group in data['achievement_groups']], ['battle', 'deck', 'tournament', 'study', 'activity', 'win', 'hunt'])
        rows = {row['key']: row for group in data['achievement_groups'] for row in group['rows']}
        self.assertEqual(rows['tournament_win']['reward']['key'], 'champion')
        # 배포된 앱은 설명과 묶음의 안내만 그리므로 각주도 그 글에 넣어 보낸다.
        self.assertEqual(rows['blitz']['description'], '5턴 이내에 이기기 ¹ ² ³')
        battle_group = next(group for group in data['achievement_groups'] if group['key'] == 'battle')
        self.assertIn('¹ 어려움 AI나', battle_group['note'])
        self.assertRegex(rows['first_deck']['earned_at'], r'^\d{4}-\d\d-\d\d$')
        sleeve = rows[f'win-{self.character.id}']
        self.assertEqual((sleeve['earned'], sleeve['value'], sleeve['goal']), (False, 2, 5))
        self.assertEqual(sleeve['reward']['key'], f'color-{self.character.id}')
        self.assertEqual(data['tournaments']['joined'][0]['tournament_id'], tournament.id)
        self.assertEqual(data['tournaments']['joined'][0]['result'], '참가 접수')
        self.assertEqual(data['tournaments']['hosted'][0]['name'], '연 대회')
        self.assertIn(self.character.id, [row['id'] for row in data['characters']])

    def test_own_hidden_achievement_and_old_app_fields(self):
        UserAchievement.objects.create(user=self.user, key='comeback')
        data = self.client.get(f'{API}/profile').json()
        rows = {row['key']: row for group in data['achievement_groups'] for row in group['rows']}
        self.assertIn('체력 1000 이하', rows['comeback']['description'])
        self.assertNotIn('finale', rows)
        # 1.9.0까지의 앱은 보상 하나(reward)를 패널이나 슬리브로만 그린다.
        self.assertEqual({row['reward']['kind'] for row in rows.values()} - {'panel', 'sleeve'}, set())
        self.assertTrue(all(row['reward']['name'] for row in rows.values()))

    def test_new_fields_are_saved_and_old_ones_kept(self):
        for key in ('comeback', f'win-{self.character.id}'):
            UserAchievement.objects.create(user=self.user, key=key)
        self.client.post(f'{API}/profile', {'panel': 'default', 'sleeve': 'lumen', 'character_id': self.character.id}, format='json')
        body = {'title': 'comeback', 'featured': 'comeback', 'character_sleeves': {str(self.character.id): f'color-{self.character.id}'}}
        saved = self.client.post(f'{API}/profile', body, format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        values = {item['field']: item['value'] for item in saved.json()['form']}
        self.assertEqual({key: values[key] for key in body}, body)
        self.assertEqual((values['sleeve'], saved.json()['selected']['character_id']), ('lumen', self.character.id))

    def test_save_and_locked_choices(self):
        locked = self.client.post(
            f'{API}/profile', {'panel': 'default', 'sleeve': f'color-{self.character.id}', 'character_id': None}, format='json',
        )
        self.assertEqual((locked.status_code, locked.json()), (400, ['아직 열리지 않은 슬리브입니다.']))
        self.win(5)
        self.client.get(f'{API}/profile')
        saved = self.client.post(
            f'{API}/profile',
            {'panel': 'arena', 'sleeve': f'color-{self.character.id}', 'character_id': self.character.id}, format='json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(
            saved.json()['selected'],
            {'panel': 'arena', 'sleeve': f'color-{self.character.id}', 'character_id': self.character.id},
        )
        self.assertEqual(UserData.objects.get(user=self.user).panel, 'arena')

    def test_bad_bodies(self):
        for body in ({}, {'panel': ['x'], 'sleeve': {}}, {'panel': 'default', 'sleeve': 'default', 'character_id': 'x'}):
            self.assertEqual(self.client.post(f'{API}/profile', body, format='json').status_code, 400, body)

    def test_unlocks_are_shared_with_the_site(self):
        self.win(5)
        keys = [item['key'] for item in self.client.get(f'{API}/unlocks?language=en').json()['unlocks']]
        self.assertEqual(keys, ['first_battle', f'win-{self.character.id}'])
        self.assertEqual(self.client.post(f'{API}/unlocks', {'seen': keys}, format='json').json(), {'marked': 2})
        self.assertEqual(self.client.get(f'{API}/unlocks').json()['unlocks'], [])
        self.assertFalse(UserAchievement.objects.filter(seen_at__isnull=True).exists())
