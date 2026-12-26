"""마이페이지: 덱 목록, 대회 기록, 업적, 꾸미기."""

import json
import re
from datetime import date

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse, reverse_lazy

from battlelog.models import SimulatorGameRecord
from card.models import Character
from common import customization, unlocks
from common.achievements import (
    ACHIEVEMENTS, NEW_LCDCS_1_TOURNAMENT_ID, PlayerStats, evaluate, unlocked_cosmetics,
)
from common.cosmetics import (
    ART_SLEEVE_CHARACTERS, CHARACTER_COLORS, NEUTRAL_CHARACTER_ID, PANELS, hunt_panel_key, player_card, player_card_view, readable_color,
    tutor_key,
    sleeve_for,
)
from common.models import UserAchievement, UserData
from deck.models import Deck, DeckLike
from statistic.models import Championship, CSDeck
from tournament.models import Tournament, TournamentMatch, TournamentParticipant, TournamentRound


def make_character(name, color='#336699', **values):
    return Character.objects.create(name=name, description='', color=color, datas={}, **values)


def record_game(self, winner='p1', player2=None, controller='ai', status='finished', character=None):
    return SimulatorGameRecord.objects.create(
        token=f'record-{SimulatorGameRecord.objects.count()}', player1_user=self.user, player2_user=player2,
        player2_controller=controller, winner=winner, status=status,
        player1_character={'id': character.id, 'name': character.name} if character else {},
    )


class ProfileTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('owner', password='test')
        cls.other = User.objects.create_user('visitor', password='test')
        cls.first = make_character('첫째')
        cls.second = make_character('둘째')

    def deck(self, name='덱', author=None, character=None, **values):
        return Deck.objects.create(name=name, author=author or self.user, character=character or self.first, **values)

    def page(self, viewer=None, target=None, **query):
        self.client.logout()
        if viewer:
            self.client.force_login(viewer)
        return self.client.get(reverse('common:userpage', args=[(target or self.user).id]), query)


class ProfileDeckTests(ProfileTestCase):
    def test_decks_are_paginated(self):
        for number in range(14):
            self.deck(f'덱 {number:02}')
        first = self.page(self.user)
        self.assertEqual(len(first.context['decks']), 12)
        self.assertContains(first, 'page=2')
        second = self.page(self.user, page=2)
        self.assertEqual([deck.name for deck in second.context['decks']], ['덱 01', '덱 00'])

    def test_pagination_keeps_filters(self):
        for number in range(14):
            self.deck(f'덱 {number:02}', character=self.second)
        response = self.page(self.user, character=self.second.id, sort='name')
        self.assertContains(response, f'character={self.second.id}&amp;sort=name&amp;page=2')

    def test_filters_and_sorts(self):
        plain = self.deck('가나다')
        tagged = self.deck('마바사', keyword='콤보', character=self.second)
        hidden = self.deck('아자차', visibility=Deck.VISIBILITY_PRIVATE)
        DeckLike.objects.create(deck=tagged, author=self.other, like=True)

        def names(**query):
            return [deck.name for deck in self.page(self.user, **query).context['decks']]

        self.assertEqual(names(), [hidden.name, tagged.name, plain.name])
        self.assertEqual(names(sort='oldest'), [plain.name, tagged.name, hidden.name])
        self.assertEqual(names(sort='name'), [plain.name, tagged.name, hidden.name])
        self.assertEqual(names(sort='likes')[0], tagged.name)
        self.assertEqual(names(q='콤보'), [tagged.name])
        self.assertEqual(names(character=self.second.id), [tagged.name])
        self.assertEqual(names(visibility='private'), [hidden.name])

    def test_bad_query_values_are_ignored(self):
        self.deck()
        response = self.page(self.user, character='x', visibility='?', sort='?', page='999', tab='?')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['decks']), 1)

    def test_visitor_sees_only_public_decks(self):
        self.deck('공개 덱')
        self.deck('숨긴 덱', visibility=Deck.VISIBILITY_PRIVATE, character=self.second)
        self.deck('링크 덱', visibility=Deck.VISIBILITY_UNLISTED)
        for viewer in (None, self.other):
            response = self.page(viewer, visibility='private')
            self.assertEqual([deck.name for deck in response.context['decks']], ['공개 덱'])
            self.assertEqual([item.pk for item in response.context['deck_characters']], [self.first.pk])

    def test_visitor_has_no_owner_tabs(self):
        response = self.page(self.other, tab='customize')
        self.assertEqual(response.context['tab'], 'decks')
        self.assertEqual([key for key, _ in response.context['tabs']], ['decks', 'tournaments', 'achievements'])
        self.assertNotContains(response, reverse('common:customize'))
        self.assertNotContains(response, reverse('common:deleteAccount'))


class ProfileTournamentTests(ProfileTestCase):
    def tournament(self, name='대회', organizer=None, **values):
        return Tournament.objects.create(name=name, organizer=organizer or self.other, **values)

    def swiss(self, players=4, **values):
        """``self.user``가 모든 상대를 이긴 스위스 대회."""
        tournament = self.tournament(status=Tournament.STATUS_FINISHED, **values)
        entries = [TournamentParticipant.objects.create(tournament=tournament, user=self.user)]
        for number in range(players - 1):
            user = User.objects.create_user(f'player-{tournament.id}-{number}')
            entries.append(TournamentParticipant.objects.create(tournament=tournament, user=user))
        for number, rival in enumerate(entries[1:], start=1):
            round_obj = TournamentRound.objects.create(
                tournament=tournament, number=number, status=TournamentRound.STATUS_FINISHED,
            )
            TournamentMatch.objects.create(
                round=round_obj, table_no=1, player1=entries[0], player2=rival, winner=entries[0],
                status=TournamentMatch.STATUS_REPORTED,
            )
        return tournament, entries

    def test_hosted_and_joined_tournaments_are_listed(self):
        self.tournament('내가 연 대회', organizer=self.user)
        joined, _ = self.swiss(name='나간 대회')
        response = self.page(self.user, tab='tournaments')
        self.assertContains(response, '내가 연 대회')
        self.assertContains(response, '나간 대회')
        self.assertContains(response, reverse('tournament:detail', args=[joined.id]))
        row = response.context['joined'][0]
        self.assertEqual((row['result'], row['record']), ('우승', {'wins': 3, 'draws': 0, 'losses': 0}))

    def test_swiss_rank_and_dropped_entry(self):
        tournament, entries = self.swiss(name='순위 대회')
        loser = entries[1]
        response = self.page(self.user, target=loser.user, tab='tournaments')
        self.assertGreater(response.context['joined'][0]['rank'], 1)
        TournamentParticipant.objects.filter(pk=loser.pk).update(dropped=True)
        response = self.page(self.user, target=loser.user, tab='tournaments')
        self.assertEqual(response.context['joined'][0]['result'], '기권')

    def test_elimination_winner_and_runner_up(self):
        tournament = self.tournament(status=Tournament.STATUS_FINISHED, format=Tournament.FORMAT_ELIMINATION)
        winner = TournamentParticipant.objects.create(tournament=tournament, user=self.user)
        loser = TournamentParticipant.objects.create(tournament=tournament, user=self.other)
        final = TournamentRound.objects.create(
            tournament=tournament, number=1, stage=TournamentRound.STAGE_ELIMINATION, status=TournamentRound.STATUS_FINISHED,
        )
        TournamentMatch.objects.create(
            round=final, table_no=1, player1=loser, player2=winner, winner=winner, status=TournamentMatch.STATUS_REPORTED,
        )
        self.assertEqual(self.page(tab='tournaments').context['joined'][0]['result'], '우승')
        self.assertEqual(self.page(target=self.other, tab='tournaments').context['joined'][0]['result'], '준우승')

    def test_unlisted_tournaments_are_hidden_from_others(self):
        self.tournament('비밀 주최', organizer=self.user, visibility=Tournament.VISIBILITY_UNLISTED)
        joined = self.tournament('비밀 참가', visibility=Tournament.VISIBILITY_UNLISTED)
        TournamentParticipant.objects.create(tournament=joined, user=self.user)
        stranger = User.objects.create_user('stranger')
        for viewer in (None, stranger):
            response = self.page(viewer, tab='tournaments')
            self.assertNotContains(response, '비밀 주최')
            self.assertNotContains(response, '비밀 참가')
        mine = self.page(self.user, tab='tournaments')
        self.assertContains(mine, '비밀 주최')
        self.assertContains(mine, '비밀 참가')
        # 주최자는 자기 대회의 참가자 프로필에서도 그 대회를 본다.
        self.assertContains(self.page(self.other, tab='tournaments'), '비밀 참가')

    def test_submitted_deck_is_hidden_until_the_tournament_ends(self):
        deck = self.deck('비공개 전략', visibility=Deck.VISIBILITY_PUBLIC)
        tournament = self.tournament(status=Tournament.STATUS_RUNNING)
        entry = TournamentParticipant.objects.create(tournament=tournament, user=self.user, deck=deck)
        entry.deck_submissions.create(deck=deck, snapshot={'cards': []})
        self.assertNotContains(self.page(tab='tournaments'), '비공개 전략')
        self.assertContains(self.page(self.user, tab='tournaments'), '비공개 전략')
        Tournament.objects.filter(pk=tournament.pk).update(status=Tournament.STATUS_FINISHED)
        self.assertContains(self.page(tab='tournaments'), '비공개 전략')

    def test_statistic_rows_match_linked_account_or_exact_username(self):
        event = Championship.objects.create(name='오프라인 대회', description='', datetime=date(2025, 5, 1))
        deck = self.deck(author=self.other)
        CSDeck.objects.create(cs=event, deck=deck, place_num=1, user='닉네임', user_model=self.user)
        CSDeck.objects.create(cs=event, deck=deck, place_num=2, user='owner')
        CSDeck.objects.create(cs=event, deck=deck, place_num=3, user='owner2')
        CSDeck.objects.create(cs=event, deck=deck, place_num=4, user='owner', user_model=self.other)
        rows = self.page(self.user, tab='tournaments').context['joined']
        self.assertEqual({(row['result'], row['rank']) for row in rows}, {('우승', 0), ('', 2)})


class AchievementTests(ProfileTestCase):
    record = record_game

    def test_opening_my_page_records_achievements_once(self):
        self.deck()
        self.page(self.user)
        self.page(self.user)
        self.assertEqual(UserAchievement.objects.filter(user=self.user).count(), 1)

    def test_visiting_someone_else_does_not_record(self):
        self.deck()
        self.page(self.other)
        self.assertFalse(UserAchievement.objects.exists())

    def test_earned_achievement_survives_deck_deletion(self):
        deck = self.deck()
        evaluate(self.user)
        deck.deleted = True
        deck.save()
        self.assertEqual(evaluate(self.user), [])
        self.assertIn('blueprint', unlocked_cosmetics(self.user)['panel'])

    def test_battle_counts(self):
        for _ in range(10):
            self.record()
        self.record(status='playing')
        self.assertEqual(set(evaluate(self.user)), {'first_battle', 'ai_wins'})
        # 한 계정이 양쪽에 앉은 대전과 로그인하지 않은 상대는 대인전 승리로 세지 않는다.
        for _ in range(10):
            self.record(player2=self.user, controller='human')
            self.record(controller='human')
        self.assertEqual(evaluate(self.user), [])
        for _ in range(10):
            self.record(player2=self.other, controller='human')
        self.assertEqual(set(evaluate(self.user)), {'pvp_wins', 'win_streak_3', 'win_streak_5', 'win_streak_10'})

    def test_tournament_achievements(self):
        Tournament.objects.create(name='연 대회', organizer=self.user, status=Tournament.STATUS_FINISHED)
        small, _ = ProfileTournamentTests.swiss(self, players=3)
        self.assertEqual(set(evaluate(self.user)), {'tournament_host', 'tournament_join'})
        ProfileTournamentTests.swiss(self, players=4)
        self.assertEqual(set(evaluate(self.user)), {'tournament_win', 'undefeated_champ'})

    tournament = ProfileTournamentTests.tournament

    def test_achievement_tab(self):
        self.deck()
        mine = self.page(self.user, tab='achievements')
        self.assertContains(mine, '0 / 50')
        rows = {row['key']: row for group in mine.context['achievement_groups'] for row in group['rows']}
        self.assertEqual((rows['first_deck']['earned'], rows['deck_characters']['value']), (True, 1))
        other = self.page(self.other, tab='achievements')
        self.assertNotContains(other, '0 / 50')
        self.assertContains(other, '첫 설계')

    def test_achievement_categories(self):
        self.deck()
        UserAchievement.objects.create(user=self.user, key='comeback')
        page = self.page(self.user, tab='achievements')
        groups = {group['key']: group for group in page.context['achievement_groups']}
        self.assertEqual(groups['general']['earned'], sum(row['stage'] for row in groups['general']['rows']))
        self.assertEqual(groups['general']['total'], sum(row['stage_count'] for row in groups['general']['rows']))
        # 히든 업적은 이룬 것만 보이므로 전체 수를 알리지 않는다.
        self.assertEqual((groups['hidden']['earned'], groups['hidden']['total']), (1, None))
        self.assertContains(page, '<a href="#achievements-hidden">히든 업적 <small>1</small></a>', html=True)
        for key in groups:
            self.assertContains(page, f'href="#achievements-{key}"', count=1)
            self.assertContains(page, f'id="achievements-{key}"', count=1)


class LimitedPanelTests(ProfileTestCase):
    """NEW LCDCS 1회 기념 패널: 그 대회(번호)에서 경기를 치른 사람만 받는다."""

    def setUp(self):
        self.event = Tournament.objects.create(
            id=NEW_LCDCS_1_TOURNAMENT_ID, name='NEW LCDCS 1회', organizer=self.other, status=Tournament.STATUS_FINISHED,
        )

    def enter(self, tournament=None, **values):
        return TournamentParticipant.objects.create(tournament=tournament or self.event, user=self.user, **values)

    def test_participants_get_it_and_others_do_not_see_it(self):
        self.enter()
        self.assertIn('new_lcdcs_1', evaluate(self.user))
        self.assertContains(self.page(self.user, tab='customize'), 'value="new_lcdcs_1"')
        self.assertContains(self.page(self.user, tab='achievements'), '대문을 연 사람')
        outsider = self.page(self.other, target=self.other, tab='customize')
        self.assertNotContains(outsider, 'new_lcdcs_1')
        self.assertNotContains(self.page(self.other, target=self.other, tab='achievements'), '대문을 연 사람')

    def test_total_counts_it_only_for_holders(self):
        before = self.page(self.user, tab='achievements').context['achievement_total']
        self.enter()
        self.assertEqual(self.page(self.user, tab='achievements').context['achievement_total'], before + 1)

    def test_same_name_tournament_does_not_give_it(self):
        self.enter(Tournament.objects.create(name='NEW LCDCS 1회', organizer=self.user, status=Tournament.STATUS_FINISHED))
        self.assertNotIn('new_lcdcs_1', evaluate(self.user))

    def test_withdrawing_before_any_match_does_not_count(self):
        entry = self.enter(dropped=True)
        self.assertNotIn('new_lcdcs_1', evaluate(self.user))
        round_obj = TournamentRound.objects.create(tournament=self.event, number=1)
        TournamentMatch.objects.create(
            round=round_obj, table_no=1, player1=TournamentParticipant.objects.create(tournament=self.event, user=self.other),
            player2=entry,
        )
        self.assertIn('new_lcdcs_1', evaluate(self.user))

    def test_locked_panel_cannot_be_saved(self):
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.user, panel='new_lcdcs_1', sleeve='default', character_id=None)


class CharacterSleeveTests(ProfileTestCase):
    """캐릭터 슬리브: 5승이면 단색, 플레이어 상대로 50승이면 카드 일러스트."""

    record = record_game

    def rows(self, group, viewer=None):
        groups = self.page(viewer or self.user, tab='achievements').context['achievement_groups']
        return {row['key']: row for item in groups if item['key'] == group for row in item['rows']}

    def test_five_wins_unlock_the_solid_sleeve(self):
        key, sleeve = f'win-{self.second.id}', f'color-{self.second.id}'
        for _ in range(4):
            self.record(character=self.second)
        # 진 판, 끝나지 않은 판, 다른 캐릭터로 이긴 판은 세지 않는다.
        self.record(character=self.second, winner='p2')
        self.record(character=self.second, status='playing')
        self.record(character=self.first)
        self.assertNotIn(key, evaluate(self.user))
        self.assertNotIn(sleeve, unlocked_cosmetics(self.user)['sleeve'])
        # 어느 자리에 앉았든 센다.
        SimulatorGameRecord.objects.create(
            token='as-p2', player1_user=self.other, player2_user=self.user, player2_character={'id': self.second.id},
            winner='p2', status='finished',
        )
        self.assertIn(key, evaluate(self.user))
        self.assertIn(sleeve, unlocked_cosmetics(self.user)['sleeve'])
        self.assertNotIn(f'color-{self.first.id}', unlocked_cosmetics(self.user)['sleeve'])
        # 일러스트 슬리브는 플레이어 상대로 50승이라 아직이다.
        self.assertNotIn(f'art-{self.second.id}', unlocked_cosmetics(self.user)['sleeve'])
        self.assertFalse(any(PlayerStats(self.other).character_wins.values()))

    def test_neutral_character_has_no_sleeve(self):
        neutral = Character.objects.filter(pk=NEUTRAL_CHARACTER_ID).first() or make_character('중립', id=NEUTRAL_CHARACTER_ID)
        for _ in range(5):
            self.record(character=neutral)
        self.assertNotIn(f'win-{neutral.id}', evaluate(self.user))
        self.assertNotIn(f'win-{neutral.id}', self.rows('win'))

    def test_locked_cosmetics_appear_only_as_achievement_rewards(self):
        self.record(character=self.second)
        response = self.page(self.user, tab='customize')
        fields = {item['field']: [row['key'] for row in item['options']] for item in response.context['fields']}
        self.assertEqual(fields['panel'], ['default', 'arena'])
        self.assertEqual(fields['sleeve'], ['default', 'lumen'])
        self.assertNotContains(response, '챔피언')
        row = self.rows('win')[f'win-{self.second.id}']
        self.assertEqual((row['earned'], row['value'], row['goal']), (False, 1, 5))
        self.assertEqual((row['reward']['key'], row['reward']['name']), (f'color-{self.second.id}', '둘째 단색'))
        self.assertContains(self.page(self.user, tab='achievements'), '챔피언')

    def test_fifty_wins_against_players_unlock_the_illustration_sleeve(self):
        nia = Character.objects.filter(pk=2).first() or make_character('니아', id=2)
        # AI와 로그인하지 않은 상대, 두 자리에 모두 앉은 대전, 진 판은 세지 않는다.
        for _ in range(50):
            self.record(character=nia)
        self.record(character=nia, controller='human')
        self.record(character=nia, player2=self.user, controller='human')
        self.record(character=nia, player2=self.other, controller='human', winner='p2')
        for _ in range(49):
            self.record(character=nia, player2=self.other, controller='human')
        self.assertNotIn('mission-2', evaluate(self.user))
        row = self.rows('mission')['mission-2']
        self.assertEqual((row['name'], row['earned'], row['value'], row['goal']), (f'{nia.name} 달인', False, 49, 50))
        self.assertEqual(row['reward']['name'], f'{nia.name} 일러스트')
        self.assertIn('char-2.webp', row['reward']['background'])
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.user, panel='default', sleeve='art-2', character_id=None)
        self.record(character=nia, player2=self.other, controller='human')
        self.assertIn('mission-2', evaluate(self.user))
        self.assertIn('mission-2', [item['key'] for item in unlocks.pending(self.user, 'ko')])
        customization.save(self.user, panel='default', sleeve='art-2', character_id=None)
        self.user.refresh_from_db()
        self.assertIn('art-2', [row['key'] for row in customization.options(self.user, 'ko')['sleeves']])
        self.assertIn('char-2.webp', player_card_view(player_card(self.user))['sleeve']['background'])

    def test_character_without_a_picture_has_only_the_solid_sleeve(self):
        newcomer = make_character('새 캐릭터', id=9001)
        for _ in range(50):
            self.record(character=newcomer, player2=self.other, controller='human')
        fresh = evaluate(self.user)
        self.assertIn('win-9001', fresh)
        self.assertNotIn('mission-9001', fresh)
        self.assertNotIn('mission-9001', self.rows('mission'))

    def test_every_illustration_has_a_picture(self):
        for character_id in ART_SLEEVE_CHARACTERS:
            self.assertTrue(finders.find(f'common/sleeves/char-{character_id}.webp'), character_id)


class UnlockNoticeTests(ProfileTestCase):
    record = record_game
    url = reverse_lazy('common:unlocks')

    def post(self, body=None, user=None):
        self.client.logout()
        if user:
            self.client.force_login(user)
        return self.client.post(self.url, json.dumps(body or {}), content_type='application/json').json()

    def test_unlock_is_announced_until_seen(self):
        for _ in range(5):
            self.record(character=self.second)
        data = self.post(user=self.user)
        self.assertEqual([item['key'] for item in data['unlocks']], ['first_battle', f'win-{self.second.id}'])
        panel, sleeve = (item['reward'] for item in data['unlocks'])
        self.assertEqual((panel['kind'], panel['key'], panel['name']), ('panel', 'arena', '투기장'))
        self.assertEqual((sleeve['kind'], sleeve['name']), ('sleeve', '둘째 단색'))
        self.assertTrue(sleeve['background'])
        # 보기 전까지는 다음 화면에서도 나온다.
        self.assertEqual(len(self.post(user=self.user)['unlocks']), 2)
        self.assertEqual(self.post({'seen': ['first_battle']}, self.user)['marked'], 1)
        self.assertEqual([item['key'] for item in self.post(user=self.user)['unlocks']], [f'win-{self.second.id}'])

    def test_unlock_made_while_away_is_announced_on_the_next_visit(self):
        deck = self.deck()
        self.post({'seen': [item['key'] for item in self.post(user=self.user)['unlocks']]}, self.user)
        for number in range(10):
            DeckLike.objects.create(deck=deck, author=User.objects.create_user(f'fan-{number}'), like=True)
        self.assertEqual([item['key'] for item in self.post(user=self.user)['unlocks']], ['deck_likes'])

    def test_opening_my_page_does_not_swallow_the_notice(self):
        self.deck()
        self.page(self.user)
        self.assertEqual([item['key'] for item in self.post(user=self.user)['unlocks']], ['first_deck'])

    def test_anonymous_and_broken_requests(self):
        self.assertEqual(self.post(), {'ok': True, 'unlocks': []})
        self.assertEqual(self.post({'game': 'nope', 'seat': 'p1', 'seat_token': 'x', 'seen': ['first_deck']})['unlocks'], [])
        self.assertEqual(self.post({'seen': 'first_deck'}, self.user)['marked'], 0)
        self.assertEqual(self.post({'seen': [{'a': 1}, None]}, self.user)['marked'], 0)
        response = self.client.post(self.url, 'x', content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_one_account_cannot_mark_another(self):
        self.deck()
        unlocks.pending(self.user, 'ko')
        self.assertEqual(self.post({'seen': ['first_deck']}, self.other)['marked'], 0)

    def test_script_is_loaded_only_when_signed_in(self):
        self.assertContains(self.page(self.user), 'common/unlocks.js')
        self.assertNotContains(self.page(), 'common/unlocks.js')

    def test_notice_is_translated(self):
        self.deck()
        item = unlocks.pending(self.user, 'en')[0]
        self.assertEqual((item['name'], item['reward']['name']), ('First Blueprint', 'Blueprint'))


class CustomizeTests(ProfileTestCase):
    def save(self, **values):
        self.client.force_login(self.user)
        data = {'panel': 'default', 'sleeve': 'default', 'character': ''} | values
        return self.client.post(reverse('common:customize'), data, follow=True)

    def test_locked_panel_is_refused(self):
        self.save(panel='champion', sleeve='lumen')
        self.assertFalse(UserData.objects.filter(user=self.user).exists())

    def test_save_unlocked_panel_sleeve_and_character(self):
        sleeve = f'color-{self.second.id}'
        for key in ('tournament_win', f'win-{self.second.id}'):
            UserAchievement.objects.create(user=self.user, key=key)
        response = self.save(panel='champion', sleeve=sleeve, character=self.second.id)
        data = UserData.objects.get(user=self.user)
        self.assertEqual((data.panel, data.sleeve, data.character), ('champion', sleeve, self.second))
        self.assertEqual({item['field']: item['value'] for item in response.context['fields']}['sleeve'], sleeve)
        self.assertContains(response, 'has-panel')

    def test_locked_sleeve_is_refused(self):
        self.assertContains(self.save(sleeve=f'color-{self.second.id}'), '아직 열리지 않은 슬리브입니다.')
        self.assertFalse(UserData.objects.filter(user=self.user).exists())

    def test_unknown_values_are_refused(self):
        for values in ({'sleeve': 'color-999999'}, {'sleeve': 'art-2'}, {'sleeve': 'url(x)'}, {'panel': 'nope'}, {'character': '999999'}, {'character': 'x'}):
            self.save(**values)
        self.assertFalse(UserData.objects.filter(user=self.user).exists())

    def test_saving_keeps_language(self):
        UserData.objects.create(user=self.user, language='ja')
        self.save(sleeve='lumen')
        self.assertEqual(UserData.objects.get(user=self.user).language, 'ja')

    def test_login_is_required(self):
        self.client.logout()
        self.assertEqual(self.client.post(reverse('common:customize'), {}).status_code, 302)
        self.assertEqual(self.client.get(reverse('common:customize')).status_code, 302)


class CosmeticsTests(ProfileTestCase):
    def test_an_achievement_opens_at_most_one_panel(self):
        opened = [panel.achievement for panel in PANELS.values() if panel.achievement]
        self.assertEqual(len(opened), len(set(opened)))
        stages = {tier.key for item in ACHIEVEMENTS.values() for tier in item.tiers}
        self.assertLessEqual(set(opened), stages | {key(pk) for pk in CHARACTER_COLORS for key in (tutor_key, hunt_panel_key)})

    def test_panel_pictures_exist(self):
        for panel in PANELS.values():
            for path in re.findall(r'url\("/static/([^"]+)"\)', panel.background):
                self.assertTrue(finders.find(path), path)
            self.assertEqual(bool(panel.background), 'url(' in panel.background, panel.key)

    def test_new_character_gets_a_readable_color(self):
        character = make_character('새 캐릭터', '#000000', id=9001)
        self.assertNotIn(character.id, CHARACTER_COLORS)
        sleeve = sleeve_for(f'color-{character.id}', character.color)
        self.assertIn(readable_color('#000000'), sleeve['background'])
        self.assertNotIn('#000000 48%', sleeve['background'])
        self.assertTrue(readable_color('red; } body {').startswith('#'))

    def test_player_card(self):
        self.assertIsNone(player_card(None))
        plain = player_card_view(player_card(self.user))
        self.assertEqual((plain['name'], plain['panel']['background'], plain['sleeve']['key']), ('owner', '', 'default'))
        character = make_character('새 캐릭터', '#a040a0', id=9001)
        UserData.objects.create(user=self.user, panel='arena', sleeve=f'color-{character.id}')
        self.user.refresh_from_db()
        # 열지 못한 슬리브(모두 열려 있던 첫 버전에서 고른 것)는 대전에 쓰지 않는다.
        self.assertEqual(player_card(self.user)['sleeve'], 'default')
        for key in (f'win-{character.id}', 'first_battle'):
            UserAchievement.objects.create(user=self.user, key=key)
        view = player_card_view(player_card(self.user))
        self.assertEqual(view['panel']['key'], 'arena')
        self.assertIn('linear-gradient', view['sleeve']['background'])

    def test_removed_keys_fall_back_to_default(self):
        view = player_card_view({'name': 'x', 'panel': 'gone', 'sleeve': 'gone'})
        self.assertEqual((view['panel']['key'], view['sleeve']['key']), ('default', 'default'))
        for key in ('color-999999', 'art-999999', 'art-1'):
            self.assertEqual(sleeve_for(key)['key'], 'default')

    def test_solid_and_illustration_sleeves_look_different(self):
        self.assertIn('repeating-linear-gradient', sleeve_for('color-2')['background'])
        self.assertIn('char-2.webp', sleeve_for('art-2')['background'])
