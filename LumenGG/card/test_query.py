"""카드 검색창의 조건 검색('5 상단 손'). 공통 사례는 docs/card-query-cases.json."""
import json
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from .models import Card, Character
from .search import filter_cards


class CardQueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.character = Character.objects.create(name='조건검색캐릭터', description='', group='', datas={}, img='')
        cls.other = Character.objects.create(name='다른캐릭터', description='', group='', datas={}, img='')
        source = Path(settings.BASE_DIR).parent / 'docs' / 'card-query-cases.json'
        cls.shared = json.loads(source.read_text(encoding='utf-8'))
        cls.cards = [Card.objects.create(character=cls.character, **card) for card in cls.shared['cards']]

    def test_shared_cases(self):
        for case in self.shared['cases']:
            with self.subTest(query=case['query']):
                self.assertEqual([card.name for card in filter_cards(self.cards, case['query'])], case['names'])

    def test_character_name_combines_with_filters(self):
        twin = Card.objects.create(name='다른 상단기', character=self.other, type='공격', frame=5, pos='상단', body='손')
        found = filter_cards([*self.cards, twin], '다른캐릭터 5 상단', characters=Character.objects.all())
        self.assertEqual(found, [twin])

    def test_deck_builder_and_card_list_read_filters(self):
        response = self.client.get(reverse('deck:createSearch'), {'keyword': '5 상단 손', 'char': self.character.pk})
        self.assertEqual([card['name'] for card in response.json()], ['레피 스크류'])
        response = self.client.get(reverse('card:index'), {'keyword': '조건검색캐릭터 5 상단 손'})
        self.assertContains(response, '레피 스크류')
        self.assertNotContains(response, '하이 킥')

    def test_other_card_searches_read_filters(self):
        response = self.client.get(reverse('battlelog:cardLoad'), {'keyword': '5 상단 손'})
        self.assertEqual([card['name'] for card in response.json()], ['레피 스크류'])
        response = self.client.get(reverse('qna:cardSearch'), {'keyword': '5 상단 손'})
        self.assertEqual([row['fields']['name'] for row in json.loads(response.json())], ['레피 스크류'])
