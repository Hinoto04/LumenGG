"""닉네임: 아이디와 따로 두는, 화면에 보이는 이름."""

import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from card.models import Card, Character, CharacterComment
from common.cosmetics import player_card
from common.models import UserData
from common.nicknames import NicknameError, clean_nickname, set_nickname
from deck.models import CardInDeck, Deck
from tournament.models import Tournament, TournamentParticipant

API = '/api/mobile/v1'
PASSWORD = 'nickname-pass-739'


class NicknameTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('login-id', password=PASSWORD)
        self.other = User.objects.create_user('other-id', password=PASSWORD)
        # 로그인 없이 부른 API 횟수(요청 제한)가 같은 프로세스의 다른 테스트에 쌓이지 않게 한다.
        self.addCleanup(cache.clear)

    def assertRefused(self, value, message, **options):
        with self.assertRaisesMessage(NicknameError, message):
            clean_nickname(value, **(options or {'user': self.user}))


class NicknameRuleTests(NicknameTestCase):
    def test_default_is_the_login_id(self):
        self.assertEqual(self.user.nickname, 'login-id')
        UserData.objects.create(user=self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, 'login-id')

    def test_set_and_clear(self):
        set_nickname(self.user, '  루멘   마스터 ')
        self.assertEqual(self.user.nickname, '루멘 마스터')
        self.assertEqual(User.objects.get(pk=self.user.pk).nickname, '루멘 마스터')
        for empty in ('', '   ', None, 'login-id'):
            set_nickname(self.user, empty)
            self.assertEqual(self.user.nickname, 'login-id')
            self.assertIsNone(UserData.objects.get(user=self.user).nickname)

    def test_other_profile_settings_are_kept(self):
        UserData.objects.create(user=self.user, language='ja', sleeve='lumen')
        set_nickname(self.user, '이름')
        data = UserData.objects.get(user=self.user)
        self.assertEqual((data.language, data.sleeve, data.nickname), ('ja', 'lumen', '이름'))

    def test_nicknames_are_unique_regardless_of_case(self):
        set_nickname(self.other, 'Champion')
        self.assertRefused('champion', '이미 쓰고 있는 닉네임입니다.')
        # 자기 닉네임의 대소문자는 바꿀 수 있다.
        set_nickname(self.other, 'CHAMPION')
        self.assertEqual(self.other.nickname, 'CHAMPION')

    def test_someone_elses_login_id_cannot_be_used(self):
        self.assertRefused('Other-ID', '이미 쓰고 있는 닉네임입니다.')
        # 그 사람이 닉네임을 정했어도 마찬가지다. 비우면 다시 아이디로 보이기 때문이다.
        set_nickname(self.other, '다른 이름')
        self.assertRefused('other-id', '이미 쓰고 있는 닉네임입니다.')

    def test_several_accounts_without_a_nickname(self):
        for user in (self.user, self.other):
            set_nickname(user, '')
        self.assertEqual(UserData.objects.filter(nickname=None).count(), 2)

    def test_characters_and_length(self):
        self.assertEqual(clean_nickname('가' * 20, user=self.user), '가' * 20)
        self.assertRefused('가' * 21, '닉네임은 20자까지 쓸 수 있습니다.')
        # 전각 문자는 보통 글자로 바꾼다.
        self.assertEqual(clean_nickname('ＡＢＣ１', user=self.user), 'ABC1')
        for bad in ('<b>x</b>', '이름(린)', '"x"', "a'b", 'a&b', 'a\u200bb', 'a\u202eb', '\u3164', '\u115f', '가\u3164나', 'a/b', '😀'):
            self.assertRefused(bad, '닉네임에는 한글·영문·숫자와 공백')

    def test_long_login_id_may_stay_as_the_name(self):
        user = User.objects.create_user('x' * 46)
        self.assertIsNone(clean_nickname('x' * 46, user=user))
        self.assertEqual(user.nickname, 'x' * 46)

    def test_admin_uses_the_same_rules(self):
        data = UserData(user=self.user, nickname='other-id')
        with self.assertRaises(ValidationError):
            data.clean()
        data.nickname = ''
        data.clean()
        self.assertIsNone(data.nickname)


class NicknameSignupTests(NicknameTestCase):
    def signup(self, **values):
        data = {'username': 'newcomer', 'password1': PASSWORD, 'password2': PASSWORD, 'email': 'a@example.com'} | values
        return self.client.post(reverse('common:signup'), data)

    def test_signup_with_and_without_a_nickname(self):
        self.assertEqual(self.signup(nickname='새 친구').status_code, 302)
        self.assertEqual(User.objects.get(username='newcomer').nickname, '새 친구')
        self.client.logout()
        self.assertEqual(self.signup(username='second').status_code, 302)
        self.assertEqual(User.objects.get(username='second').nickname, 'second')

    def test_taken_names_are_refused_without_creating_an_account(self):
        set_nickname(self.other, 'taken')
        for values, message in (
            ({'nickname': 'TAKEN'}, '이미 쓰고 있는 닉네임입니다.'),
            ({'nickname': 'login-id'}, '이미 쓰고 있는 닉네임입니다.'),
            ({'username': 'Taken'}, '이미 쓰고 있는 이름입니다. 다른 아이디를 입력해주세요.'),
            ({'nickname': '<b>'}, '닉네임에는 한글·영문·숫자와 공백'),
        ):
            response = self.signup(**values)
            self.assertContains(response, message)
        self.assertEqual(User.objects.count(), 2)

    def test_duplicate_or_missing_login_id_still_shows_its_own_error(self):
        self.assertEqual(self.signup(username='LOGIN-ID').status_code, 200)
        self.assertEqual(self.signup(username='').status_code, 200)
        self.assertEqual(User.objects.count(), 2)

    def test_app_signup(self):
        client = APIClient()
        body = {'username': 'app-user', 'password': PASSWORD, 'email': 'a@example.com'}
        refused = client.post(f'{API}/auth/signup?language=en', body | {'nickname': 'other-id'}, format='json')
        self.assertEqual((refused.status_code, refused.json()), (400, ['That nickname is already taken.']))
        self.assertFalse(User.objects.filter(username='app-user').exists())
        # 배포된 앱은 nickname을 보내지 않는다.
        self.assertEqual(client.post(f'{API}/auth/signup', body, format='json').status_code, 201)
        self.assertEqual(User.objects.get(username='app-user').nickname, 'app-user')
        body = body | {'username': 'app-user-2', 'nickname': '앱 친구'}
        self.assertEqual(client.post(f'{API}/auth/signup', body, format='json').status_code, 201)
        self.assertEqual(User.objects.get(username='app-user-2').nickname, '앱 친구')


class NicknameChangeTests(NicknameTestCase):
    def test_account_tab(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('common:mypage'), {'tab': 'account'})
        self.assertContains(page, reverse('common:nickname'))
        saved = self.client.post(reverse('common:nickname'), {'nickname': '새 이름'}, follow=True)
        self.assertContains(saved, '닉네임을 바꿨습니다.')
        self.assertContains(saved, '<h1 class="v2-title">새 이름</h1>', html=True)
        self.assertContains(saved, 'login-id')
        refused = self.client.post(reverse('common:nickname'), {'nickname': 'other-id'}, follow=True)
        self.assertContains(refused, '이미 쓰고 있는 닉네임입니다.')
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, '새 이름')

    def test_login_is_required_and_uses_the_login_id(self):
        self.assertEqual(self.client.post(reverse('common:nickname'), {'nickname': 'x'}).status_code, 302)
        set_nickname(self.user, '새 이름')
        self.assertFalse(self.client.login(username='새 이름', password=PASSWORD))
        self.assertTrue(self.client.login(username='login-id', password=PASSWORD))

    def test_app_change(self):
        client = APIClient()
        self.assertEqual(client.post(f'{API}/auth/nickname', {'nickname': 'x'}, format='json').status_code, 401)
        client.force_authenticate(self.user)
        changed = client.post(f'{API}/auth/nickname', {'nickname': '앱 이름'}, format='json')
        self.assertEqual(changed.json(), {'user': {'id': self.user.id, 'username': 'login-id', 'nickname': '앱 이름'}})
        refused = client.post(f'{API}/auth/nickname', {'nickname': {'a': 1}}, format='json')
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(client.get(f'{API}/sync').json()['user']['nickname'], '앱 이름')
        self.assertEqual(client.get(f'{API}/profile').json()['nickname'], '앱 이름')


class NicknameDisplayTests(NicknameTestCase):
    """닉네임을 정한 사람의 아이디는 다른 사람에게 보이지 않는다."""

    def setUp(self):
        super().setUp()
        set_nickname(self.user, '보이는이름')
        self.character = Character.objects.create(name='시험', description='', color='#336699', datas={'identity': []})
        self.cards = [Card.objects.create(name=f'카드 {n}', character=self.character) for n in range(15)]
        self.deck = self.make_deck(self.user)
        self.tournament = Tournament.objects.create(name='대회', organizer=self.user)
        TournamentParticipant.objects.create(tournament=self.tournament, user=self.user)

    def make_deck(self, author):
        """덱 목록은 카드가 15종 이상인 덱만 보여 준다."""
        deck = Deck.objects.create(
            name='공개 덱', author=author, character=self.character, visibility=Deck.VISIBILITY_PUBLIC,
        )
        CardInDeck.objects.bulk_create([CardInDeck(deck=deck, card=card, count=1) for card in self.cards])
        return deck

    def assertNicknameOnly(self, response):
        self.assertEqual(response.status_code, 200, response.content[:300])
        text = response.content.decode()
        if 'json' in response['Content-Type']:
            text = json.dumps(response.json(), ensure_ascii=False)
        self.assertIn('보이는이름', text)
        self.assertNotIn('login-id', text)

    def test_pages(self):
        for url in (
            reverse('common:userpage', args=[self.user.id]),
            reverse('deck:index'),
            reverse('deck:detail', args=[self.deck.id]),
            reverse('tournament:index'),
            reverse('tournament:detail', args=[self.tournament.id]),
        ):
            with self.subTest(url=url):
                self.assertNicknameOnly(self.client.get(url))

    def test_character_comments(self):
        CharacterComment.objects.create(author=self.user, character=self.character, comment='좋아요')
        CharacterComment.objects.create(author=self.other, character=self.character, comment='글쎄요')
        response = self.client.get(reverse('card:charDetail', args=[self.character.id]))
        names = {item['author_name'] for item in response.json()['comments']}
        self.assertEqual(names, {'보이는이름', 'other-id'})

    def test_app_payloads(self):
        client = APIClient()
        for path in ('decks', f'decks/{self.deck.id}', 'tournaments/browse', f'tournaments/{self.tournament.id}/overview'):
            with self.subTest(path=path):
                self.assertNicknameOnly(client.get(f'{API}/{path}'))

    def test_battle_name(self):
        self.assertEqual(player_card(self.user)['name'], '보이는이름')

    def test_search_follows_the_shown_name(self):
        def found(query):
            return bool(APIClient().get(f'{API}/decks', {'q': query}).json()['decks'])

        self.assertTrue(found('보이는'))
        self.assertFalse(found('login-id'))
        set_nickname(self.user, '')
        self.assertTrue(found('login-id'))

    def test_profile_link_by_name(self):
        self.assertEqual(self.client.get(reverse('common:nameToProfile', args=['보이는이름'])).status_code, 200)
        self.assertEqual(self.client.get(reverse('common:nameToProfile', args=['login-id'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('common:nameToProfile', args=['other-id'])).status_code, 200)

    def test_deck_list_reads_names_in_one_query(self):
        def queries():
            with CaptureQueriesContext(connection) as counted:
                self.client.get(reverse('deck:index'))
            return len(counted)

        before = queries()
        self.assertGreater(before, 0)
        for number in range(6):
            user = User.objects.create_user(f'author-{number}')
            if number % 2:
                set_nickname(user, f'작성자 {number}')
            self.make_deck(user)
        self.assertEqual(queries(), before)

