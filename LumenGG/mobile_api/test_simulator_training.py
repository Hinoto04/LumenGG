"""앱의 훈련장(sessions opponent=practice)과 튜토리얼(simulator/tutorials, simulator/tutorial)."""
from django.test import TestCase
from rest_framework.test import APIClient

from battlelog import test_automatic_engine as engine_tests
from battlelog import test_tutorial
from battlelog.models import LumenSimulatorSession
from battlelog.tutorial import tutorial_of


class MobilePracticeTests(TestCase):
    # 웹 훈련장 테스트와 같은 준비: 검증된 카드 릴리스, AI 정책, 덱 두 개.
    setUp = engine_tests.SimulatorAIHTTPTests.setUp

    def test_practice_session_through_app_api(self):
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.post('/api/mobile/v1/simulator/sessions', {
            'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'practice',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['practice'])
        self.assertTrue(response.data['urls']['p1'].startswith('http://testserver/battlelog/play/?game='))
        self.assertNotIn('p2', response.data['urls'])
        session = LumenSimulatorSession.objects.get(view_token=response.data['view_token'])
        self.assertEqual(session.document['seat_users'], {'p1': self.user.id, 'p2': self.user.id})

        client.force_authenticate(None)
        response = client.post('/api/mobile/v1/simulator/sessions', {
            'p1_deck': self.decks[0].id, 'p2_deck': self.decks[1].id, 'opponent': 'practice',
        }, format='json')
        self.assertEqual(response.status_code, 403)


class MobileTutorialTests(test_tutorial.TutorialTestBase):
    def test_lists_and_starts_lesson(self):
        client = APIClient()
        client.force_authenticate(self.user)
        rows = client.get('/api/mobile/v1/simulator/tutorials?language=en').data['tutorials']
        self.assertEqual(rows[0]['id'], 'basic-1')
        self.assertTrue(rows[0]['available'])
        self.assertTrue(all(row['title'] for row in rows))

        response = client.post('/api/mobile/v1/simulator/tutorial', {'lesson': 'basic-1'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['urls']['p1'].startswith('http://testserver/battlelog/play/?game='))
        session = LumenSimulatorSession.objects.get(view_token=response.data['view_token'])
        self.assertEqual(tutorial_of(session.document)['lesson'], 'basic-1')

        self.assertEqual(client.post('/api/mobile/v1/simulator/tutorial', {'lesson': 'nope'}, format='json').status_code, 503)
