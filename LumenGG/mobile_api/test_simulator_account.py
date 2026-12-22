"""앱이 WebView 대신 부르는 계정 요청과 전적 화면: 콤보 루트, 리플레이 저장·공개, 랜덤 관전."""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from battlelog import test_combo_research as combos
from battlelog import test_play_records as records
from battlelog.models import ComboResearchRoute, SavedReplay, SimulatorGameRecord
from battlelog.play_records import capture
from battlelog.realtime import broadcast_simulator_session

API = '/api/mobile/v1/simulator'


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class MobileComboRouteTests(TestCase):
    def setUp(self):
        self.author, self.other = [User.objects.create_user(name) for name in ('author', 'other')]
        draft = combos.extract_combo_drafts(combos.research_document())[0]
        self.body = {**draft, 'name': '은연 콤보', 'note': '', 'visibility': 'private'}

    def test_route_is_saved_edited_and_deleted_with_the_app_account(self):
        author, other = client_for(self.author), client_for(self.other)
        self.assertEqual(APIClient().post(f'{API}/combo-routes', self.body, format='json').status_code, 401)
        response = author.post(f'{API}/combo-routes', self.body, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        route = ComboResearchRoute.objects.get()
        self.assertEqual(route.author, self.author)
        url = f'{API}/combo-routes/{route.id}'

        self.assertEqual([r['id'] for r in author.get(f'{API}/combo-routes?mine=1').json()['routes']], [route.id])
        self.assertEqual(other.get(f'{API}/combo-routes').json()['routes'], [])
        self.assertEqual(other.post(url, {'name': 'x'}, format='json').status_code, 404)  # 비공개 루트

        self.assertEqual(author.post(url, {'name': '새 이름', 'visibility': 'public'}, format='json').status_code, 200)
        self.assertEqual(other.get(url).json()['route']['name'], '새 이름')
        self.assertEqual(other.post(url, {'delete': True}, format='json').status_code, 403)
        self.assertEqual(author.post(url, {'delete': True}, format='json').status_code, 200)
        self.assertFalse(ComboResearchRoute.objects.exists())


class MobileReplayTests(TestCase):
    setUp_regulation = records.PlayRecordTests.setUp_regulation
    setUp = records.PlayRecordTests.setUp
    start = records.PlayRecordTests.start
    act = records.PlayRecordTests.act
    concede = records.PlayRecordTests.concede

    def test_replay_is_saved_published_and_listed(self):
        session = self.start()
        broadcast_simulator_session(session)
        broadcast_simulator_session(self.concede(session))
        token = SimulatorGameRecord.objects.get().token
        player, watcher = client_for(self.user), client_for(User.objects.create_user('watcher'))

        self.assertEqual(player.get(f'{API}/replays/{token}/account').data, {'can_save': True, 'can_publish': True, 'saved': None})
        self.assertFalse(watcher.get(f'{API}/replays/{token}/account').data['can_publish'])
        self.assertEqual(APIClient().post(f'{API}/replays/{token}/save', {}, format='json').status_code, 401)
        self.assertEqual(watcher.post(f'{API}/replays/{token}/save', {'public': True}, format='json').status_code, 400)

        response = player.post(f'{API}/replays/{token}/save', {'title': '명경기', 'public': True, 'seat': 'p1'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(player.get(f'{API}/replays/{token}/account').data['saved']['title'], '명경기')
        saved = player.get(f'{API}/replays/saved').data['saved']
        self.assertEqual([row['title'] for row in saved], ['명경기'])
        self.assertTrue(saved[0]['replay_url'].startswith('http://testserver/battlelog/play/?replay='))
        public = watcher.get(f'{API}/replays/public?q=명경기&kind=pvp&offset=abc').data
        self.assertEqual([row['token'] for row in public['replays']], [token])
        self.assertIsNone(public['next_offset'])
        self.assertEqual(watcher.get(f'{API}/replays/public?kind=ai').data['replays'], [])

        self.assertEqual(player.post(f'{API}/replays/{token}/unsave', {}, format='json').status_code, 200)
        self.assertFalse(SavedReplay.objects.exists())

    def test_random_watch_gives_an_absolute_viewer_url(self):
        watcher = client_for(User.objects.create_user('watcher'))
        self.assertEqual(watcher.get(f'{API}/watch/random').status_code, 404)
        session = self.start()
        capture(session)
        self.assertEqual(watcher.get(f'{API}/quick/status').data['live'], 1)
        data = watcher.get(f'{API}/watch/random').data
        self.assertEqual(data['url'], f'http://testserver/battlelog/play/?game={session.view_token}')
        # 내가 앉은 게임은 관전 대상이 아니다.
        player = client_for(self.user)
        self.assertEqual(player.get(f'{API}/quick/status').data['live'], 0)
        self.assertEqual(player.get(f'{API}/watch/random').status_code, 404)

    def test_combo_page_opens_without_the_site_header(self):
        self.assertTemplateUsed(self.client.get('/battlelog/play/?combos=1'), 'battlelog/play.html')
        self.assertTemplateUsed(self.client.get('/battlelog/play/'), 'battlelog/play_lobby.html')
