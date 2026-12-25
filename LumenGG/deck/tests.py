from django.contrib.auth.models import User
from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import date
import importlib

from card.models import Card, Character
from common.models import SiteSettings
from collection.models import CollectionCard, Pack
from deck.models import CardInDeck, Deck, DeckLike, Regulation, RegulationVersion, ReserveCardInDeck


class DeckBuilderV2Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('builder', password='test-password')
        self.character = Character.objects.create(name='Tester', color='#123456', datas={})
        SiteSettings.objects.create(name='갯수예외처리카드', setting={})
        self.client.force_login(self.user)

    def test_desktop_builder_has_scroll_picker_and_reserve_zone(self):
        response = self.client.get(reverse('deck:create'), HTTP_USER_AGENT='Desktop')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="v2-deck-character-picker"')
        self.assertContains(response, 'grid-template-columns: repeat(2, var(--size))')
        self.assertContains(response, 'id="v2ZoneReserve"')
        self.assertContains(response, 'id="ReserveCount"')
        self.assertContains(response, 'data-reserve-toggle')
        self.assertContains(response, 'data-reserve-zone hidden')
        self.assertContains(response, '>무금제<')
        self.assertNotContains(response, '어떠한 덱 구성 규칙도 적용하지 않음')
        self.assertContains(response, 'v2-deck-extensions is-inline')
        self.assertNotContains(response, '규정 작성·복사')

    def test_builder_hides_setsumei_and_starts_without_character_selection(self):
        Character.objects.create(name='세츠메이', color='#ffffff', datas={})

        response = self.client.get(reverse('deck:create'), HTTP_USER_AGENT='Desktop')

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'aria-label="세츠메이"')
        self.assertNotContains(response, 'name="char" value="1" aria-label="Tester" checked')

    def test_trait_options_are_ordered_by_first_release(self):
        later = Card.objects.create(name='나중 특성', code='TST-PS-002', character=self.character, type='특성')
        earlier = Card.objects.create(name='먼저 특성', code='TST-PS-001', character=self.character, type='특성')
        late_pack = Pack.objects.create(name='나중 팩', code='LATE', released='2026-02-01')
        early_pack = Pack.objects.create(name='먼저 팩', code='EARLY', released='2025-01-01')
        CollectionCard.objects.create(card=later, pack=late_pack, code='LATE-PS')
        CollectionCard.objects.create(card=earlier, pack=early_pack, code='EARLY-PS')

        response = self.client.get(reverse('deck:options'))

        self.assertEqual(response.status_code, 200)
        traits = [item for item in response.json()['traits'] if item['character_id'] == self.character.pk]
        self.assertEqual([item['id'] for item in traits], [earlier.pk, later.pk])

    def test_options_include_public_regulation_versions(self):
        regulation = Regulation.objects.create(name='26.12 금제')
        version = RegulationVersion.objects.create(
            regulation=regulation,
            version='1',
            effective_date=date(2026, 12, 1),
            rules={},
        )

        response = self.client.get(reverse('deck:options'))

        self.assertEqual(response.status_code, 200)
        item = next(item for item in response.json()['versions'] if item['id'] == version.pk)
        self.assertEqual(item['name'], '26.12 금제')
        self.assertEqual(item['effective_date'], '2026-12-01')
        self.assertNotIn('기본 규정', [item['name'] for item in response.json()['versions']])

    def test_character_page_uses_minyeongi_character_icon(self):
        from collection.models import Pack
        pack = Pack.objects.create(name='CB03', code='CB03', released=date(2026, 1, 1))
        Character.objects.create(
            name='미녕이', localization_key='minyeongi', color='#ffffff', datas={}, pack=pack,
            icon_img='https://images.example/CharacterIcon/CB03.webp',
        )

        response = self.client.get(reverse('card:character'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'https://images.example/CharacterIcon/CB03.webp')

    def test_mobile_builder_has_scroll_picker_and_reserve_zone(self):
        response = self.client.get(reverse('deck:createMobile'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="v2-deck-character-picker"')
        self.assertContains(response, 'id="v2ZoneReserve"')
        self.assertContains(response, 'data-reserve-toggle')
        self.assertContains(response, 'data-reserve-zone hidden')
        self.assertNotContains(response, 'data-mobile-character-select')

    def test_deck_search_has_stable_filters_without_import_action(self):
        response = self.client.get(reverse('deck:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="v2-search-row v2-deck-search-row"')
        self.assertContains(response, 'id="v2DeckSearchCharacterPicker"')
        self.assertContains(response, 'type="checkbox" name="char"')
        self.assertContains(response, 'data-trait-filter-field hidden')
        self.assertContains(response, 'data-trait-filter')
        self.assertContains(response, 'data-regulation-filter')
        self.assertContains(response, '<option value="">전체</option>', count=2, html=True)
        self.assertNotContains(response, '>통계<')
        self.assertNotContains(response, 'id="v2FilterToggle"')
        self.assertNotContains(response, reverse('deck:importV2'))

    def test_deck_search_trait_filter_appears_after_character_and_defaults_to_all(self):
        first_trait = Card.objects.create(
            name='첫 특성', code='TST-PS-101', character=self.character, type='특성',
        )
        second_trait = Card.objects.create(
            name='둘째 특성', code='TST-PS-102', character=self.character, type='특성',
        )
        first_deck = Deck.objects.create(
            name='첫 특성 덱', author=self.user, character=self.character, trait_card=first_trait,
        )
        second_deck = Deck.objects.create(
            name='둘째 특성 덱', author=self.user, character=self.character, trait_card=second_trait,
        )

        all_traits = self.client.get(reverse('deck:index'), {'char': self.character.pk})
        self.assertNotContains(all_traits, 'data-trait-filter-field hidden')
        self.assertContains(all_traits, first_deck.name)
        self.assertContains(all_traits, second_deck.name)

        one_trait = self.client.get(reverse('deck:index'), {
            'char': self.character.pk,
            'trait_card_id': first_trait.pk,
        })
        self.assertContains(one_trait, first_deck.name)
        self.assertNotContains(one_trait, second_deck.name)

    def test_deck_search_filters_unrestricted_and_named_regulations(self):
        regulation = Regulation.objects.create(name='검색 금제')
        version = RegulationVersion.objects.create(
            regulation=regulation,
            version='1',
            rules={},
        )
        unrestricted = Deck.objects.create(
            name='Unrestricted result', author=self.user, character=self.character,
        )
        regulated = Deck.objects.create(
            name='Regulated result', author=self.user, character=self.character,
            regulation_version=version,
        )

        response = self.client.get(reverse('deck:index'), {'regulation_version_id': 'unrestricted'})
        self.assertContains(response, unrestricted.name)
        self.assertNotContains(response, regulated.name)

        response = self.client.get(reverse('deck:index'), {'regulation_version_id': version.pk})
        self.assertNotContains(response, unrestricted.name)
        self.assertContains(response, regulated.name)

    def test_deck_list_picks_the_page_before_loading_deck_details(self):
        from datetime import timedelta
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        cards = [Card.objects.create(name=f'List card {i}', character=self.character, type='공격') for i in range(15)]
        voters = [User.objects.create_user(f'voter{i}') for i in range(2)]
        decks = []
        for number in range(20):
            deck = Deck.objects.create(name=f'목록 덱 {number}', author=self.user, character=self.character, version='AAA' if number % 2 else 'BBB')
            Deck.objects.filter(pk=deck.pk).update(created=timezone.now() - timedelta(days=number))
            CardInDeck.objects.bulk_create([CardInDeck(deck=deck, card=card) for card in cards])
            decks.append(deck.pk)
        DeckLike.objects.bulk_create([DeckLike(deck_id=decks[19], author=voter, like=True) for voter in voters])
        DeckLike.objects.create(deck_id=decks[5], author=voters[0], like=True)
        self.client.logout()

        def shown(**query):
            response = self.client.get(reverse('deck:index'), query)
            self.assertEqual(response.context['decks'].paginator.count, 20)
            return [deck.pk for deck in response.context['decks']]

        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(shown(), decks[:18])
        # 덱 전체를 묶는 조회에는 작성자·캐릭터·카드의 긴 열이 붙지 않는다.
        grouped = [q['sql'] for q in queries if 'GROUP BY' in q['sql'] and 'HAVING' in q['sql']]
        self.assertTrue(grouped)
        self.assertFalse([sql for sql in grouped if 'card_character' in sql or 'auth_user' in sql])
        self.assertEqual(shown(page='2'), decks[18:])
        self.assertEqual(shown(sort='like')[:3], [decks[19], decks[5], decks[0]])
        self.assertEqual(shown(sort='version'), (decks[0::2] + decks[1::2])[:18])

    def test_bookmark_filter_and_mark_in_deck_list(self):
        other = User.objects.create_user('other_builder', password='test-password')
        cards = [Card.objects.create(name=f'Bookmark card {i}', character=self.character, type='공격') for i in range(15)]

        def full_deck(name, author, visibility):
            deck = Deck.objects.create(name=name, author=author, character=self.character, visibility=visibility)
            CardInDeck.objects.bulk_create([CardInDeck(deck=deck, card=card, count=1) for card in cards])
            return deck

        public = full_deck('Public bookmarked', other, 'public')
        unlisted = full_deck('Unlisted bookmarked', other, 'unlisted')
        private = full_deck('Private bookmarked', other, 'private')
        plain = full_deck('Plain public', other, 'public')
        own = Deck.objects.create(name='Own bookmarked', author=self.user, character=self.character, visibility='private')
        for deck in [public, unlisted, private, own]:
            DeckLike.objects.create(deck=deck, author=self.user, bookmark=True)
        DeckLike.objects.create(deck=plain, author=other, bookmark=True)

        response = self.client.get(reverse('deck:index'))
        self.assertContains(response, 'name="bookmarked"')
        self.assertNotIn(unlisted, list(response.context['decks']))
        self.assertContains(response, 'v2-deck-bookmark-mark', count=2)  # public, own

        response = self.client.get(reverse('deck:index'), {'bookmarked': '1'})
        self.assertTrue(response.context['bookmark_filter'])
        self.assertEqual({deck.pk for deck in response.context['decks']}, {public.pk, unlisted.pk, own.pk})
        self.assertContains(response, 'v2-deck-bookmark-mark', count=3)

        self.client.logout()
        response = self.client.get(reverse('deck:index'), {'bookmarked': '1'})
        self.assertNotContains(response, 'name="bookmarked"')
        self.assertFalse(response.context['bookmark_filter'])
        self.assertEqual({deck.pk for deck in response.context['decks']}, {public.pk, plain.pk})

    def test_basic_regulation_data_migration_converts_decks_to_unrestricted(self):
        regulation = Regulation.objects.create(name='기본 규정')
        version = RegulationVersion.objects.create(regulation=regulation, version='1', rules={})
        deck = Deck.objects.create(
            name='기본 규정 덱', author=self.user, character=self.character,
            regulation_version=version,
        )
        migration = importlib.import_module('deck.migrations.0017_unrestrict_basic_regulation_decks')

        migration.unrestrict_basic_regulation_decks(apps, None)

        deck.refresh_from_db()
        self.assertIsNone(deck.regulation_version_id)

    def test_detail_places_reserve_zone_in_deck_board(self):
        character = Character.objects.first()
        regulation = Regulation.objects.create(name='테스트 금제', owner=self.user)
        regulation_version = RegulationVersion.objects.create(
            regulation=regulation,
            version='2026.10',
            rules={},
        )
        deck = Deck.objects.create(
            name='Reserve layout',
            author=self.user,
            character=character,
            regulation_version=regulation_version,
        )
        reserve = Card.objects.create(
            name='Reserve Card',
            character=character,
            img='https://example.com/reserve.webp',
            img_mid='https://example.com/reserve-mid.webp',
        )
        ReserveCardInDeck.objects.create(deck=deck, card=reserve, count=2)

        response = self.client.get(reverse('deck:detail', args=[deck.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="v2-deck-zone v2-deck-zone-reserve"')
        self.assertContains(response, 'v2-deck-reserve-item', count=2)
        self.assertContains(response, '2장')
        self.assertContains(response, '금제 · 테스트 금제')

    def test_detail_hides_empty_reserve_zone(self):
        character = Character.objects.first()
        deck = Deck.objects.create(name='No reserve', author=self.user, character=character)

        response = self.client.get(reverse('deck:detail', args=[deck.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="Reserve"')
        self.assertNotContains(response, 'data-deck-copy-zone="교체 덱"')
        self.assertContains(response, '금제 · 무금제')


class DeckCardSearchCharacterTests(TestCase):
    """덱 작성·수정 화면의 카드 검색에서 캐릭터 이름으로 그 캐릭터 카드만 찾는다."""

    @classmethod
    def setUpTestData(cls):
        def character(pk, name):
            return Character.objects.update_or_create(
                pk=pk, defaults={'name': name, 'color': '#123456', 'datas': {}},
            )[0]

        cls.neutral = character(1, '세츠메이')
        cls.nia = character(2, '니아')
        cls.root = character(3, '루트')
        cls.kimera = character(15, '키메라')
        for owner, names in (
            (cls.neutral, ['로우킥', '니아의 선물']),
            (cls.nia, ['레피 스크류', '니 부스팅']),
            (cls.root, ['파이어 킥']),
            (cls.kimera, ['키메라 킥']),
        ):
            for name in names:
                Card.objects.create(name=name, character=owner, type='공격', img='', img_mid='')

    def search(self, keyword, **params):
        response = self.client.get(reverse('deck:createSearch'), {'keyword': keyword, **params})
        self.assertEqual(response.status_code, 200)
        return [card['name'] for card in response.json()]

    def test_character_name_shows_only_that_characters_cards(self):
        self.assertEqual(self.search('니아', char='2', neutral='1'), ['레피 스크류', '니 부스팅'])

    def test_neutral_name_works_without_the_neutral_checkbox(self):
        self.assertEqual(self.search('세츠메이', char='2'), ['로우킥', '니아의 선물'])

    def test_character_name_combines_with_card_name(self):
        self.assertEqual(self.search('니아 스크류', char='2', neutral='1'), ['레피 스크류'])

    def test_unusable_character_name_stays_a_card_search(self):
        self.assertEqual(self.search('니아', char='3', neutral='1'), ['니아의 선물'])
        self.assertEqual(self.search('루트', char='2', neutral='1'), [])

    def test_kimera_can_look_up_other_characters(self):
        self.assertEqual(self.search('루트', char='15', neutral='1'), ['파이어 킥'])

    def test_plain_card_name_search_is_unchanged(self):
        self.assertEqual(self.search('킥', char='3', neutral='1'), ['로우킥', '파이어 킥'])
