import re
from html import unescape

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from card.models import Card, Character
from common.seo import CANONICAL_ROUTES, NOINDEX_VIEWS
from deck.models import Deck
from qna.models import QNA

ORIGIN = 'https://lumen.hinoto.kr'


@override_settings(CANONICAL_ORIGIN=ORIGIN)
class SeoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.character = Character.objects.create(name='세츠메이', description='', group='루멘콘덴서', datas={'identity': []}, img='')
        cls.card = Card.objects.create(
            name='스탠딩 가드', code='ST1-011', character=cls.character, type='수비',
            g_top='방어', g_mid='방어', g_bot='X',
            text='[[state:frost]] 상태를 부여한다.\n"인용"과 <상단>을 쓴다.',
        )
        Card.objects.bulk_create([
            Card(name=f'목록 카드 {n}', code=f'LST-{n:03}', character=cls.character) for n in range(30)
        ])
        cls.user = User.objects.create_user('seo-user', password='pw')
        cls.deck = Deck.objects.create(name='공개 덱', author=cls.user, character=cls.character)
        cls.hidden = Deck.objects.create(
            name='비공개 덱', author=cls.user, character=cls.character, visibility=Deck.VISIBILITY_PRIVATE,
        )
        cls.qna = QNA.objects.create(title='질문', question='이것은?', answer='저것이다.')

    def canonicals(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return [unescape(href) for href in re.findall(r'<link rel="canonical" href="([^"]*)"', response.content.decode())]

    def description(self, url):
        found = re.findall(r'<meta name="description" content="([^"]*)"', self.client.get(url).content.decode())
        self.assertEqual(len(found), 1, url)
        return unescape(found[0])

    def test_every_card_address_points_to_the_numbered_page(self):
        expected = [f'{ORIGIN}/detail/{self.card.pk}/']
        for url in (
            f'/detail/{self.card.pk}/', f'/v2/detail/{self.card.pk}/', f'/legacy/detail/{self.card.pk}/',
            '/detail/스탠딩 가드/', '/legacy/detail/스탠딩 가드/', f'/detail/{self.card.pk}/?utm_source=x',
        ):
            with self.subTest(url=url):
                self.assertEqual(self.canonicals(url), expected)

    def test_other_duplicated_screens_share_one_address(self):
        user, deck, qna = self.user.pk, self.deck.pk, self.qna.pk
        for urls, path in (
            (('/', '/v2/', '/legacy/'), '/'),
            (('/character/', '/v2/character/', '/legacy/character/'), '/character/'),
            ((f'/deck/detail/{deck}', f'/deck/v2/detail/{deck}/', f'/deck/legacy/detail/{deck}'), f'/deck/detail/{deck}'),
            ((f'/qna/detail/{qna}/', f'/qna/v2/detail/{qna}/', f'/qna/legacy/detail/{qna}/'), f'/qna/detail/{qna}/'),
            ((f'/common/profile/{user}', '/common/profile/seo-user/', f'/common/legacy/profile/{user}',
              '/common/legacy/profile/seo-user/'), f'/common/profile/{user}'),
        ):
            for url in urls:
                with self.subTest(url=url):
                    self.assertEqual(self.canonicals(url), [ORIGIN + path])

    def test_list_pages_keep_their_own_address_but_filters_do_not(self):
        for url, path in (
            ('/?page=2', '/?page=2'), ('/?page=1', '/'), ('/?page=abc', '/'), ('/?page=²', '/'),
            ('/?framenum=&keyword=&page=2', '/?page=2'), ('/?keyword=목록&page=2', '/'),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.canonicals(url), [ORIGIN + path])

    def test_page_numbers_are_real_links_and_keep_the_filters(self):
        response = self.client.get('/', {'keyword': '목록', 'page': 2})
        hrefs = [unescape(href) for href in re.findall(r'<a href="(\?[^"]*)"', response.content.decode())]
        self.assertEqual(len(hrefs), 3)
        for number, href in enumerate(hrefs, start=1):
            page = self.client.get(f'/{href}')
            self.assertEqual(page.context['cards'].number, number)
            self.assertEqual(page.context['cards'].paginator.count, 30)
        for url in ('/', '/deck/', '/qna/', '/collection/'):
            self.assertNotContains(self.client.get(url), 'dynamicLink')

    def test_screens_without_search_value_are_excluded(self):
        for url in ('/common/login/', '/common/legacy/login/', '/common/signup/', '/password_reset/',
                    f'/comment/{self.card.pk}/', f'/deck/export/{self.deck.pk}', f'/character/{self.character.pk}'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.headers.get('X-Robots-Tag'), 'noindex')
                self.assertNotContains(response, 'rel="canonical"')
        for url in ('/', f'/detail/{self.card.pk}/', f'/deck/detail/{self.deck.pk}', f'/qna/detail/{self.qna.pk}/'):
            with self.subTest(url=url):
                self.assertNotIn('X-Robots-Tag', self.client.get(url).headers)

    def test_login_link_does_not_nest_the_return_address(self):
        page = self.client.get('/?page=2')
        self.assertContains(page, '<a href="/common/login/?next=/%3Fpage%3D2" rel="nofollow">')
        login = self.client.get('/common/login/', {'next': '/detail/10/'})
        self.assertContains(login, '<a href="/common/login/?next=/detail/10/" rel="nofollow">')
        self.assertContains(self.client.get('/common/login/'), '<a href="/common/login/" rel="nofollow">')
        legacy = self.client.get('/common/legacy/login/', {'next': '/legacy/'})
        self.assertContains(legacy, 'href="/common/legacy/login/?next=/legacy/"')

    def test_card_title_and_description_carry_the_character_and_stats(self):
        url = f'/detail/{self.card.pk}/'
        self.assertContains(self.client.get(url), '<title>스탠딩 가드 (세츠메이) | 루멘콘덴서 카드 - LumenDB</title>')
        text = self.description(url)
        self.assertTrue(text.startswith('세츠메이 · 수비 · 상단 방어 · 중단 방어 · 하단 X · ST1-011. '), text)
        self.assertIn('"인용"과 <상단>을 쓴다.', text)
        self.assertNotIn('[[', text)
        self.assertNotIn('\n', text)

    def test_attack_description_is_short_and_skips_empty_stats(self):
        card = Card.objects.create(
            name='긴 공격', code='LNG-001', character=self.character, type='공격',
            pos='하단', body='발', frame=6, damage=0, text='효과 ' * 200,
        )
        text = self.description(f'/detail/{card.pk}/')
        self.assertTrue(text.startswith('세츠메이 · 공격 · 하단 발 · 속도 6 · 대미지 0 · LNG-001. 효과'), text)
        self.assertLessEqual(len(text), 155)
        self.assertGreater(len(text), 145)
        self.assertTrue(text.endswith('…'))

    def test_deck_and_qna_have_one_description(self):
        self.assertIn('세츠메이', self.description(f'/deck/detail/{self.deck.pk}'))
        self.assertEqual(self.description(f'/qna/detail/{self.qna.pk}/'), '이것은? - 저것이다.')
        self.description('/')

    def test_sitemap_lists_only_canonical_pages(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        paths = [re.sub(r'^https?://[^/]+', '', loc) for loc in re.findall(r'<loc>(.*?)</loc>', body)]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn(f'/detail/{self.card.pk}/', paths)
        self.assertIn(f'/deck/detail/{self.deck.pk}', paths)
        self.assertNotIn(f'/deck/detail/{self.hidden.pk}', paths)
        self.assertFalse([path for path in paths if path.startswith('/common/') or 'legacy' in path])
        self.assertIn(f'<lastmod>{timezone.localtime(self.qna.created_at):%Y-%m-%d}</lastmod>', body)

    def test_route_names_exist(self):
        from django.urls import get_resolver

        def names(resolver, prefix=''):
            for item in resolver.url_patterns:
                if hasattr(item, 'url_patterns'):
                    yield from names(item, f'{prefix}{item.namespace}:' if item.namespace else prefix)
                elif item.name:
                    yield prefix + item.name

        known = set(names(get_resolver()))
        used = set(CANONICAL_ROUTES) | set(CANONICAL_ROUTES.values()) | NOINDEX_VIEWS
        self.assertEqual(used - known, set())
        self.assertEqual(reverse('card:detail', args=[self.card.pk]), f'/detail/{self.card.pk}/')
