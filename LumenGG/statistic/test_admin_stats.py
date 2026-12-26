"""관리자 통계: 승률·상성·채용률 계산과 화면."""

from datetime import UTC, date, datetime, timedelta

from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from battlelog.models import SimulatorAIDeck, SimulatorGameRecord
from card.models import Card, Character
from deck.models import CardInDeck, Deck

from . import card_usage, play_stats
from .play_stats import Period, Tally, recent


class TallyTests(SimpleTestCase):
    def test_rate_ignores_draws(self):
        tally = Tally(3, 1, 4)
        self.assertEqual((tally.games, tally.decided, tally.rate), (8, 4, 0.75))
        self.assertIsNone(Tally(0, 0, 2).rate)

    def test_wilson_interval(self):
        low, high = Tally(50, 50).interval
        self.assertAlmostEqual(low, 0.4038, places=3)
        self.assertAlmostEqual(high, 0.5962, places=3)
        self.assertEqual(Tally(5, 0).interval[1], 1.0)

    def test_levels_are_compared_with_their_targets(self):
        """운영자가 정한 목표: 쉬움 40% 미만, 보통과 자동 맞춤 40~60%, 어려움은 제한 없음. 구간이 목표에 걸치면 벗어났다고 하지 않는다."""
        target = play_stats.target_of
        self.assertEqual([target(level, Tally())['text'] for level in ('easy', 'normal', 'hard', 'fit')], ['40% 미만', '40~60%', '제한 없음', '40~60%'])
        self.assertIsNone(target('', Tally(5, 5)))
        self.assertFalse(target('normal', Tally(3, 1))['off'])       # 75%지만 판이 적다
        self.assertTrue(target('normal', Tally(75, 25))['off'])
        self.assertTrue(target('normal', Tally(20, 80))['off'])
        self.assertTrue(target('easy', Tally(60, 40))['off'])
        self.assertFalse(target('easy', Tally(10, 90))['off'])
        self.assertFalse(target('hard', Tally(99, 1))['off'])

    def test_long_trends_are_weekly(self):
        axis, bucket = play_stats.buckets(Period(date(2026, 12, 1), date(2026, 12, 7)), [])
        self.assertEqual((len(axis), bucket(date(2026, 12, 3))), (7, date(2026, 12, 3)))
        axis, bucket = play_stats.buckets(Period(date(2026, 10, 1), date(2026, 12, 26)), [])
        self.assertEqual(axis[0], date(2026, 9, 28))
        self.assertEqual(bucket(date(2026, 12, 26)), date(2026, 12, 21))
        self.assertIn(bucket(date(2026, 12, 26)), axis)

    def test_previous_period(self):
        self.assertEqual(Period(date(2026, 12, 11), date(2026, 12, 20)).previous(), Period(date(2026, 12, 1), date(2026, 12, 10)))
        self.assertIsNone(Period(None, date(2026, 12, 20)).previous())


class StatsData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_superuser('운영자')
        cls.kim, cls.lee = User.objects.create_user('kim'), User.objects.create_user('lee')
        cls.rita, cls.lev, cls.neutral = (
            Character.objects.create(name=name, description='', group='', datas={}, img='') for name in ('리타', '레브', '세츠메이')
        )
        cls.common = Card.objects.create(name='공용기', code='N-1', character=cls.neutral, type='공격')
        cls.own = Card.objects.create(name='리타기', code='R-1', character=cls.rita, type='수비')
        cls.trait = Card.objects.create(name='리타 특성', code='R-PS', character=cls.rita, type='특성')

    def setUp(self):
        cache.clear()

    def seat(self, character):
        return {'id': character.id, 'name': character.name}

    def game(self, p1, c1, p2, c2, winner, *, days=0, level='', requested='', decks=None, status='finished'):
        """``p2``가 문자열이면 그 이름의 AI다."""
        ai = isinstance(p2, str)
        record = SimulatorGameRecord.objects.create(
            token=f'game-{SimulatorGameRecord.objects.count()}', player1_user=p1, player2_user=None if ai else p2,
            player1_name=f'{p1.username}({c1.name})' if p1 else '손님', player2_name=f'{p2}({c2.name})' if ai else p2.username,
            player2_controller='ai' if ai else 'human', player1_character=self.seat(c1), player2_character=self.seat(c2),
            status=status, winner=winner, reason='hp_zero', turns=5, ai_level=level, ai_requested=requested, decks=decks,
        )
        # 자정 근처에 돌려도 날짜가 바뀌지 않게 정오로 둔다.
        noon = timezone.make_aware(datetime.combine(timezone.localdate() - timedelta(days=days), datetime.min.time())) + timedelta(hours=12)
        SimulatorGameRecord.objects.filter(pk=record.pk).update(started_at=noon)
        return record

    def deck(self, author, character, cards, *, days=0, trait=None, **values):
        deck = Deck.objects.create(name='덱', author=author, character=character, trait_card=trait, **values)
        CardInDeck.objects.bulk_create([CardInDeck(deck=deck, card=card, count=count, hand=hand) for card, count, hand in cards])
        Deck.objects.filter(pk=deck.pk).update(created=timezone.now() - timedelta(days=days))
        return deck


class PlayStatsTests(StatsData):
    def test_ai_rate_by_level(self):
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2', level='hard', requested='auto')
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1', level='hard', requested='hard')
        self.game(self.lee, self.lev, 'ROUTE', self.lev, 'p2')
        self.game(self.kim, self.rita, self.lee, self.lev, 'p1')
        self.game(self.kim, self.rita, 'ROUTE', self.lev, '', status='abandoned')
        games = play_stats.load_games(recent(7), kind='ai')
        self.assertEqual(len(games), 3)
        self.assertAlmostEqual(play_stats.ai_tally(games).rate, 2 / 3)
        self.assertEqual(games[0].ai.name, 'ROUTE')
        self.assertEqual(len(play_stats.load_games(recent(7), level='hard')), 2)
        self.assertEqual(len(play_stats.load_games(recent(7), level='')), 1)
        self.assertEqual(len(play_stats.load_games(recent(7), kind='pvp')), 1)

    def test_versus_counts_both_sides_and_skips_mirrors(self):
        self.game(self.kim, self.rita, self.lee, self.lev, 'p1')
        self.game(self.kim, self.lev, self.lee, self.rita, 'p1')
        self.game(self.kim, self.rita, self.lee, self.lev, 'p1')
        self.game(self.kim, self.rita, self.lee, self.rita, 'p1')
        games = play_stats.load_games(recent(7))
        table, names = play_stats.versus(games)
        self.assertEqual((table[self.rita.id, self.lev.id].wins, table[self.rita.id, self.lev.id].losses), (2, 1))
        self.assertEqual((table[self.lev.id, self.rita.id].wins, table[self.lev.id, self.rita.id].losses), (1, 2))
        self.assertEqual(names[self.rita.id], '리타')
        totals, mirrors, picks = play_stats.character_totals(games)
        self.assertEqual((totals[self.rita.id].decided, mirrors[self.rita.id], picks[self.rita.id]), (3, 2, 5))

    def test_versus_ai_is_from_the_player_side(self):
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2')
        table, _names = play_stats.versus_ai(play_stats.load_games(recent(7)))
        self.assertEqual({key: (tally.wins, tally.losses) for key, tally in table.items()}, {(self.rita.id, self.lev.id): (0, 1)})

    def test_player_rows_split_people_and_ai(self):
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1')
        self.game(self.kim, self.rita, self.lee, self.lev, 'p2')
        self.game(None, self.rita, self.lee, self.lev, 'p2')
        rows = play_stats.player_rows(play_stats.load_games(recent(7)))
        self.assertEqual(set(rows), {self.kim.id, self.lee.id})
        kim = rows[self.kim.id]
        self.assertEqual((kim.total.games, kim.pvp.losses, kim.ai.wins), (2, 1, 1))
        self.assertEqual(rows[self.lee.id].pvp.wins, 2)

    def test_excluding_staff_keeps_games_with_guests(self):
        self.game(self.staff, self.rita, 'ROUTE', self.lev, 'p1')
        self.game(self.kim, self.rita, self.staff, self.lev, 'p1')
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1')
        self.game(None, self.rita, self.lee, self.lev, 'p1')
        self.assertEqual(len(play_stats.load_games(recent(7), exclude_staff=True)), 2)

    def test_period_uses_local_days(self):
        record = self.game(self.kim, self.rita, self.lee, self.lev, 'p1')
        # 한국 시각 12월 2일 00:30은 UTC로는 12월 1일이다.
        SimulatorGameRecord.objects.filter(pk=record.pk).update(started_at=datetime(2026, 12, 1, 15, 30, tzinfo=UTC))
        self.assertEqual(len(play_stats.load_games(Period(date(2026, 12, 2), date(2026, 12, 2)))), 1)
        self.assertEqual(len(play_stats.load_games(Period(date(2026, 12, 1), date(2026, 12, 1)))), 0)


class CardUsageTests(StatsData):
    def test_made_decks(self):
        self.deck(self.kim, self.rita, [(self.common, 19, 2), (self.own, 1, 0)], trait=self.trait)
        self.deck(self.lee, self.rita, [(self.common, 20, 0)], visibility=Deck.VISIBILITY_PRIVATE)
        self.deck(self.lee, self.rita, [(self.own, 3, 0)])  # 만들다 만 덱
        self.deck(self.lee, self.rita, [(self.own, 20, 0)], deleted=True)
        self.deck(self.lee, self.lev, [(self.own, 20, 0)])
        self.deck(self.lee, self.rita, [(self.own, 20, 0)], days=40)
        entries = card_usage.deck_entries(card_usage.DECKS, recent(30), character_id=self.rita.id)
        before = card_usage.deck_entries(card_usage.DECKS, recent(30).previous(), character_id=self.rita.id)
        rows = {row.card['name']: row for row in card_usage.card_rows(entries, before)}
        self.assertEqual({name: row.rate for name, row in rows.items()}, {'공용기': 1.0, '리타기': 0.5, '리타 특성': 0.5})
        self.assertEqual((rows['공용기'].average, rows['공용기'].copies, rows['공용기'].hand_rate), (19.5, [(19, 1), (20, 1)], 0.5))
        self.assertEqual((rows['공용기'].change, rows['리타기'].change), (1.0, -0.5))
        self.assertEqual(len(card_usage.deck_entries(card_usage.DECKS, recent(30), character_id=self.rita.id, public_only=True)), 1)

    def test_last_deck_per_author(self):
        self.deck(self.kim, self.rita, [(self.common, 20, 0)], days=3)
        self.deck(self.kim, self.rita, [(self.own, 20, 0)], days=1)
        self.deck(self.kim, self.lev, [(self.common, 20, 0)], days=2)
        entries = card_usage.deck_entries(card_usage.DECKS, recent(30), latest_only=True)
        self.assertEqual({entry.character_id: list(entry.cards) for entry in entries}, {self.lev.id: [self.common.id], self.rita.id: [self.own.id]})

    def test_decks_used_in_games(self):
        with_own = {'id': 1, 'name': '가', 'trait': self.trait.id, 'cards': {str(self.common.id): 2, str(self.own.id): 1}}
        without = {'id': 1, 'name': '가', 'trait': self.trait.id, 'cards': {str(self.common.id): 3}}
        for winner in ('p1', 'p1', 'p2'):
            self.game(self.kim, self.rita, 'ROUTE', self.lev, winner, decks={'p1': with_own, 'p2': {'id': 9, 'name': 'AI', 'cards': {str(self.own.id): 1}}})
        self.game(self.kim, self.rita, self.lee, self.lev, 'p2', decks={'p1': without, 'p2': {'id': 3, 'name': '구성 모름'}})
        self.game(self.kim, self.rita, self.lee, self.lev, 'p2')
        entries = card_usage.deck_entries(card_usage.GAMES, recent(7))
        rows = {row.card['name']: row for row in card_usage.card_rows(entries)}
        self.assertEqual(len(entries), 2)
        self.assertEqual((rows['리타기'].rate, rows['리타기'].games.wins, rows['리타기'].games.losses), (0.5, 2, 1))
        self.assertEqual((rows['공용기'].rate, rows['공용기'].games.decided, rows['공용기'].average), (1.0, 4, 2.5))
        self.assertEqual(card_usage.usage_by_character(entries, self.own.id), [(self.rita.id, 1, 2, 0.5)])


    def test_trend_counts_a_used_deck_on_every_day_it_was_played(self):
        deck = {'p1': {'id': 1, 'cards': {str(self.common.id): 20}}}
        for days in (4, 4, 1):
            self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1', days=days, decks=deck)
        self.game(self.lee, self.rita, 'ROUTE', self.lev, 'p1', days=1, decks={'p1': {'id': 2, 'cards': {str(self.own.id): 20}}})
        period = recent(5)
        trend = card_usage.usage_trend(period, card_usage.deck_entries(card_usage.GAMES, period), self.common.id)
        self.assertEqual(trend['series'][0]['values'], [1.0, None, None, 0.5, None])
        self.assertEqual(trend['series'][0]['counts'], [1, 0, 0, 2, 0])


class StatsPageTests(StatsData):
    PAGES = ('stats', 'stats_ai', 'stats_players', 'stats_characters', 'stats_cards')

    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def fill(self):
        deck = {'id': 5, 'name': '<b>덱</b>', 'trait': self.trait.id, 'cards': {str(self.common.id): 20}}
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2', level='hard', requested='auto', decks={'p1': deck})
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1', days=9)
        self.game(self.kim, self.rita, self.lee, self.lev, 'p1', decks={'p1': deck})
        self.game(self.kim, self.rita, self.lee, self.rita, 'p1')
        self.deck(self.kim, self.rita, [(self.common, 20, 0)], trait=self.trait)

    def pages(self):
        yield from (reverse(f'admin:{name}') for name in self.PAGES)
        yield reverse('admin:stats_player', args=[self.kim.id])
        yield reverse('admin:stats_character', args=[self.rita.id])
        yield reverse('admin:index')

    def test_pages_open_with_and_without_data(self):
        for filled in (False, True):
            if filled:
                self.fill()
                cache.clear()
            for url in self.pages():
                for query in ('', '?period=all', '?period=7&kind=ai&staff=no', '?from=2026-12-01&to=2026-11-01&period=custom'):
                    with self.subTest(url=url, query=query, filled=filled):
                        self.assertEqual(self.client.get(url + query).status_code, 200)

    def test_broken_queries_fall_back(self):
        self.fill()
        for query in ('?period=abc&kind=zzz&level=none', '?period=custom&from=어제', '?card=99999999999999999999&character=x&source=?', '?min=-3&q=%00', '?card=²', '?old=yes&level=easy'):
            for url in self.pages():
                with self.subTest(url=url, query=query):
                    self.assertEqual(self.client.get(url + query).status_code, 200)

    def test_ai_page_shows_the_ai_side(self):
        self.fill()
        page = self.client.get(reverse('admin:stats_ai'), {'level': 'hard'})
        self.assertEqual(page.context['summary']['ai'].rate, 1.0)
        self.assertEqual([(row['name'], row['auto']) for row in page.context['levels']], [('어려움', 1)])
        self.assertContains(page, 'ROUTE')

    def ai_deck(self, name, **values):
        deck = Deck.objects.create(name=name, author=self.staff, character=self.lev)
        return SimulatorAIDeck.objects.create(name=name, deck=deck, **values)

    def test_ai_page_keeps_only_the_registered_ai(self):
        self.ai_deck('ROUTE')
        self.ai_deck('NEW')
        self.ai_deck('OLD', is_active=False)
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2', level='hard')
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1', level='normal')
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1')
        self.game(self.kim, self.rita, 'OLD', self.lev, 'p1')
        self.game(self.kim, self.rita, 'ROUTE - PS', self.lev, 'p1')
        url = reverse('admin:stats_ai')
        page = self.client.get(url)
        # 위의 숫자와 표가 같은 판을 센다. 아직 겨룬 적 없는 AI도 줄은 있다.
        self.assertEqual((page.context['summary']['games'], page.context['hidden']), (3, 2))
        self.assertEqual([(row['name'], row['tally'].games) for row in page.context['opponents']], [('ROUTE', 3), ('NEW', 0)])
        self.assertContains(page, '예전 AI의 2판은 뺐습니다')
        page = self.client.get(url, {'old': 'yes'})
        self.assertEqual(page.context['summary']['games'], 5)
        self.assertEqual({row['name'] for row in page.context['opponents'] if row['gone']}, {'OLD', 'ROUTE - PS'})

    def test_ai_page_without_registered_ai_shows_every_game(self):
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2')
        page = self.client.get(reverse('admin:stats_ai'))
        self.assertEqual((page.context['summary']['games'], page.context['hidden']), (1, 0))

    def test_ai_rates_are_split_by_level(self):
        self.ai_deck('ROUTE')
        for winner, level in (('p2', 'hard'), ('p2', 'hard'), ('p1', 'hard'), ('p1', 'easy'), ('p2', '')):
            self.game(self.kim, self.rita, 'ROUTE', self.lev, winner, level=level)
        page = self.client.get(reverse('admin:stats_ai'))
        self.assertEqual(page.context['columns'], ['쉬움', '보통', '어려움', '자동 맞춤', '기록 없음'])
        for table in ('opponents', 'against'):
            row = page.context[table][0]
            self.assertEqual((row['tally'].wins, row['tally'].losses), (3, 2))
            self.assertEqual([tally and (tally.wins, tally.losses) for tally in row['levels']], [(0, 1), None, (2, 1), None, (1, 0)])
        # 난이도 하나로 거르면 나눌 칸이 없다.
        self.assertEqual(self.client.get(reverse('admin:stats_ai'), {'level': 'hard'}).context['columns'], [])

    def test_fitted_games_are_not_mixed_into_the_normal_level(self):
        """자동이 세 난이도 사이에 맞춘 판은 "보통"의 승률에 섞지 않는다."""
        self.client.force_login(self.staff)
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1', level='normal', requested='normal')
        for _ in range(3):
            self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p2', level='fit', requested='auto')
        page = self.client.get(reverse('admin:stats_ai'))
        rows = {row['name']: (row['tally'].wins, row['tally'].losses, row['target']['text']) for row in page.context['levels']}
        self.assertEqual(rows, {'보통': (0, 1, '40~60%'), '자동 맞춤': (3, 0, '40~60%')})
        self.assertContains(page, '세 난이도 사이의 세기로 둔 판')
        self.assertEqual([row['name'] for row in self.client.get(reverse('admin:stats_ai'), {'level': 'fit'}).context['levels']], ['자동 맞춤'])

    def test_picked_characters_tell_people_and_ai_apart(self):
        self.game(self.kim, self.rita, 'ROUTE', self.lev, 'p1')
        self.game(self.kim, self.rita, 'ROUTE', self.rita, 'p2')
        self.game(self.kim, self.rita, self.lee, self.lev, 'p2')
        url = reverse('admin:stats')
        rows = {row['name']: row for row in self.client.get(url).context['picks']}
        rita, lev = rows['리타'], rows['레브']
        self.assertEqual((rita['count'], rita['pvp'], rita['ai'], lev['count'], lev['ai']), (3, 1, 2, 1, 0))
        self.assertEqual((rita['pvp_tally'].losses, rita['ai_tally'].wins, rita['ai_tally'].losses, lev['pvp_tally'].wins), (1, 1, 0, 1))
        self.assertContains(self.client.get(url), '사람 상대 승률')
        page = self.client.get(url, {'kind': 'pvp'})
        self.assertContains(page, 'AI 상대 대전은 들어 있지 않습니다')
        self.assertNotContains(page, 'AI 상대 승률')
        self.assertNotContains(self.client.get(url, {'kind': 'ai'}), '사람 상대 승률')

    def test_player_search_and_detail(self):
        self.fill()
        page = self.client.get(reverse('admin:stats_players'), {'q': 'KIM', 'min': 2})
        self.assertEqual([item['name'] for item in page.context['players']], ['kim'])
        page = self.client.get(reverse('admin:stats_player', args=[self.kim.id]))
        self.assertEqual((page.context['total'].wins, page.context['total'].losses), (3, 1))
        self.assertEqual(self.client.get(reverse('admin:stats_player', args=[999999])).status_code, 404)

    def test_card_focus(self):
        self.fill()
        for source in card_usage.SOURCES:
            page = self.client.get(reverse('admin:stats_cards'), {'character': self.rita.id, 'card': self.common.id, 'source': source})
            self.assertEqual(page.context['focus']['card']['name'], '공용기')
            if source != card_usage.TOURNAMENT:
                self.assertEqual(page.context['focus']['row'].rate, 1.0)
        page = self.client.get(reverse('admin:stats_cards'), {'card': self.common.id, 'source': 'games'})
        self.assertNotContains(page, '<b>덱</b>')

    def test_pages_need_permission(self):
        helper = User.objects.create_user('도우미', is_staff=True)
        self.client.force_login(helper)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(f'admin:{name}')).status_code, 403, name)
        helper.user_permissions.add(Permission.objects.get(codename='view_deck'))
        self.assertEqual(self.client.get(reverse('admin:stats_cards')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:stats')).status_code, 403)
        self.client.force_login(self.kim)
        self.assertRedirects(
            self.client.get(reverse('admin:stats')), f"{reverse('admin:login')}?next={reverse('admin:stats')}", fetch_redirect_response=False,
        )

    def test_replay_bodies_are_not_read(self):
        self.fill()
        with self.assertNumQueries(1) as queries:
            play_stats.load_games(recent(30))
        self.assertNotIn('replay', queries.captured_queries[0]['sql'])
