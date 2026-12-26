"""앱의 카드·Q&A·캐릭터 온라인 정보와 대회 통계(mobile_api/encyclopedia.py)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from card.models import Card, Character, CharacterComment
from collection.models import Pack
from deck.models import CardInDeck, Deck
from qna.models import QNA
from tournament.models import Tournament, TournamentDeckSubmission, TournamentParticipant

API = '/api/mobile/v1'


class MobileEncyclopediaTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='reader')
        self.other = User.objects.create_user(username='writer')
        today = timezone.localdate()
        pack = Pack.objects.create(name='팩', code='AAA', released=today - timedelta(days=10))
        soon = Pack.objects.create(name='다음 팩', code='BBB', released=today + timedelta(days=10))
        Character.objects.get_or_create(pk=1, defaults={'name': '세츠메이', 'description': '', 'group': '중립', 'datas': {}, 'img': ''})
        self.character = Character.objects.create(name='루나', description='', group='시험', datas={}, img='https://example.invalid/a.png', pack=pack)
        self.upcoming = Character.objects.create(name='미발매', description='', group='', datas={'identity': []}, img='', pack=soon)
        self.cards = [
            Card.objects.create(name=f'카드{n}', code=f'AAA-{n:03}', character=self.character, type='공격', text='콤보')
            for n in range(15)
        ]
        self.character.datas = {
            'graph': [5, 4, 3, 2, 1], 'playing': '<p>빠르다</p>', 'identity': [{'card': self.cards[0].id, 'text': '주력'}],
        }
        self.character.save()
        # DRF anon throttle은 테스트끼리 공유되므로 인증된 클라이언트를 쓴다.
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_card_info_has_adoption_and_rules(self):
        deck = Deck.objects.create(name='덱', author=self.other, character=self.character)
        CardInDeck.objects.bulk_create([CardInDeck(deck=deck, card=card, count=1) for card in self.cards])
        data = self.client.get(f'{API}/cards/{self.cards[0].id}/info?language=en').data
        self.assertEqual(data['adoption']['rate'], 100.0)
        self.assertEqual((data['adoption']['adopted'], data['adoption']['total']), (1, 1))
        self.assertIn('decks', data['adoption']['scope'])
        self.assertTrue(data['rules'])
        self.assertTrue(all(rule['href'].startswith('/rules/') for rule in data['rules']))
        self.assertEqual(self.client.get(f'{API}/cards/999999/info').status_code, 404)

    def test_qna_and_page_rule_links(self):
        qna = QNA.objects.create(title='디펜스 오버 질문', question='디펜스 오버는 언제 되나요?', answer='콤보 후')
        self.assertTrue(self.client.get(f'{API}/qna/{qna.id}/info').data['rules'])
        data = self.client.get(f'{API}/rule-links/simulator').data
        self.assertEqual(data['lab_tab'], 'battle')
        self.assertEqual(len(data['rules']), 4)
        self.assertEqual(self.client.get(f'{API}/rule-links/nope').status_code, 404)

    def test_character_info_and_comment(self):
        path = f'{API}/characters/{self.character.id}'
        data = self.client.get(path).data
        self.assertEqual(data['graph'], [5, 4, 3, 2, 1])
        self.assertEqual(data['key_cards'], [{'card_id': self.cards[0].id, 'name': '카드0', 'text': '주력'}])
        self.assertIsNone(data['my_comment'])
        self.assertEqual(self.client.get(f'{API}/characters/{self.upcoming.id}').status_code, 404)

        for power in (15, 7):  # 다시 쓰면 새로 생기지 않고 고쳐진다. 10점이 넘으면 10점.
            response = self.client.post(f'{path}/comment', {'comment': '좋다', 'power': power, 'combo': None}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['my_comment']['power'], min(power, 10))
        self.assertIsNone(response.data['my_comment']['combo'])
        self.assertEqual(CharacterComment.objects.count(), 1)
        self.assertEqual([row['author'] for row in response.data['comments']], ['reader'])
        self.assertEqual(self.client.post(f'{path}/comment', {'power': 'x'}, format='json').status_code, 400)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(f'{path}/comment', {'comment': 'x'}, format='json').status_code, 401)

    def test_tournament_stats_hide_unlisted_tournaments(self):
        open_cup = Tournament.objects.create(name='공개', organizer=self.other, status='finished', tags='#정기전/')
        Tournament.objects.create(name='비공개', organizer=self.other, visibility='unlisted', tags='#정기전/')
        entry = TournamentParticipant.objects.create(tournament=open_cup, user=self.other)
        deck = Deck.objects.create(name='덱', author=self.other, character=self.character)
        TournamentDeckSubmission.objects.create(participant=entry, deck=deck, slot=1)
        data = self.client.get(f'{API}/tournaments/stats').data
        self.assertEqual(data['summary']['tournament_count'], 1)
        self.assertEqual(data['tags'], [{'name': '정기전', 'count': 1}])
        self.assertEqual(data['characters'][0]['character_id'], self.character.id)
        self.assertEqual(data['characters'][0]['decks'], 1)
        tagged = self.client.get(f'{API}/tournaments/stats', {'tag': '정기전'}).data
        self.assertEqual([row['name'] for row in tagged['tournaments']], ['공개'])

    def test_rulebook_page_follows_app_language(self):
        self.client.get('/rules/?lang=ja')
        self.assertEqual(self.client.session['lumengg_language'], 'ja')
        self.client.get('/rules/?lang=xx')
        self.assertEqual(self.client.session['lumengg_language'], 'ja')
