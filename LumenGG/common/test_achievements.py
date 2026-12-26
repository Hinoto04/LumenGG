"""단계·히든 업적, 달성 비율, 칭호·대표 업적, 대전판·테두리, 캐릭터별 슬리브."""

from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from battlelog.models import SimulatorGameRecord
from battlelog.play_highlights import game_highlights
from card.models import Character
from common import achievements, cosmetics, customization, unlocks
from common.achievements import (
    ACHIEVEMENTS, PlayerStats, achievement_groups, evaluate, featured_row, ratio_text, unlocked_cosmetics,
)
from common.cosmetics import BOARDS, FRAMES, PANELS, PICTURE_PANELS, PICTURES, Picture, player_card, player_card_view
from common.language import ui_text
from common.models import UserAchievement, UserData

NOON = timezone.make_aware(datetime(2026, 12, 1, 12))


class AchievementTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('owner')
        cls.other = User.objects.create_user('visitor')
        cls.characters = [
            Character.objects.create(id=9000 + n, name=f'캐릭터{n}', description='', color='#336699', datas={}) for n in range(11)
        ]

    def game(self, won=True, rival=None, day=0, mine=0, theirs=1, reason='hp_zero', level='', turns=0, **facts):
        """하루에 한 판. ``rival``이 없으면 AI 대전이고 ``level``이 그 난이도다."""
        record = SimulatorGameRecord.objects.create(
            token=f'game-{SimulatorGameRecord.objects.count()}', player1_user=self.user, player2_user=rival,
            player2_controller='human' if rival else 'ai', winner='p1' if won else 'p2', status='finished', reason=reason,
            player1_character={'id': self.characters[mine].id}, player2_character={'id': self.characters[theirs].id},
            highlights={'p1': facts, 'p2': {}} if facts else None, ai_level=level, turns=turns,
        )
        # auto_now_add라 만든 뒤에 시간을 옮긴다. 같은 날의 판은 만든 순서대로 둔다.
        SimulatorGameRecord.objects.filter(pk=record.pk).update(started_at=NOON + timedelta(days=day, seconds=record.pk))
        return record

    def row(self, key, user=None, viewer=None, progress=True):
        user = user or self.user
        groups = achievement_groups(user, 'ko', progress=progress, viewer=viewer or user)
        return next((row for group in groups for row in group['rows'] if row['key'] == key), None)


class StageTests(AchievementTestCase):
    def test_next_stage_follows_an_earned_one(self):
        row = self.row('win_streak')
        self.assertEqual((row['stage'], row['stage_count'], row['goal'], row['earned']), (0, 4, 3, False))
        for _ in range(4):
            self.game(rival=self.other)
        self.assertIn('win_streak_3', evaluate(self.user))
        row = self.row('win_streak')
        self.assertEqual((row['stage'], row['value'], row['goal'], row['earned']), (1, 4, 5, False))
        self.assertIn('5번 연속', row['description'])
        self.assertTrue(row['stages'][0]['earned'] and not row['stages'][1]['earned'])
        self.game(rival=self.other)
        self.assertIn('win_streak_5', evaluate(self.user))

    def test_several_stages_can_be_earned_at_once(self):
        for _ in range(10):
            self.game(rival=self.other)
        fresh = [key for key in evaluate(self.user) if key.startswith('win_streak')]
        self.assertEqual(fresh, ['win_streak_3', 'win_streak_5', 'win_streak_10'])
        notices = {item['key']: item for item in unlocks.pending(self.user, 'ko')}
        self.assertEqual(notices['win_streak_5']['name'], '연승가도 2단계')
        self.assertEqual([item['name'] for item in notices['win_streak_5']['rewards'] if item['kind'] == 'title'], ['연승가도'])

    def test_stage_without_a_reward(self):
        with patch.dict(achievements.PICTURE_REWARDS, clear=True):
            row = self.row('attendance')
            self.assertEqual((row['stages'][0]['rewards'], row['rewards']), ([], []))
            # 앱 1.9.0까지는 보상이 하나 있다고 보고 그린다.
            self.assertEqual((row['reward']['kind'], row['reward']['name']), ('panel', '없음'))

    def test_finished_series_shows_the_last_stage(self):
        for tier in ACHIEVEMENTS['tournament_regular'].tiers:
            UserAchievement.objects.create(user=self.user, key=tier.key)
        row = self.row('tournament_regular')
        self.assertEqual((row['earned'], row['stage'], row['percent'], row['goal']), (True, 3, 100, 10))

    def test_stage_keys_are_unique_and_goals_rise(self):
        keys = [tier.key for item in ACHIEVEMENTS.values() for tier in item.tiers]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(len(key) <= 40 for key in keys))
        for item in ACHIEVEMENTS.values():
            goals = [tier.goal for tier in item.tiers]
            self.assertEqual(goals, sorted(set(goals)), item.key)


class StatTests(AchievementTestCase):
    @property
    def stats(self):
        return PlayerStats(self.user)

    def test_win_streak_ignores_ai_and_breaks_on_a_loss(self):
        for won, rival in ((True, True), (True, True), (True, False), (False, False), (True, True), (False, True), (True, True)):
            self.game(won=won, rival=self.other if rival else None)
        self.assertEqual(self.stats.win_streak, 3)

    def test_attendance_counts_consecutive_days(self):
        for day in (0, 0, 1, 2, 4, 5):
            self.game(day=day)
        self.assertEqual(self.stats.attendance, 3)

    def test_opponents_are_distinct_signed_in_players(self):
        third = User.objects.create_user('third')
        for rival in (self.other, self.other, third, None):
            self.game(won=False, rival=rival)
        self.assertEqual(self.stats.opponents, 2)

    def test_characters_and_mirrors(self):
        for mine in range(10):
            self.game(mine=mine, theirs=0)
        self.game(won=False, mine=10, theirs=10)
        self.assertEqual((self.stats.winning_characters, self.stats.mirror_wins), (10, 1))

    def test_facts_of_a_game(self):
        self.game(taken=0, combo=3900)
        self.game(taken=0, reason='concede')
        self.game(won=False, taken=5000, combo=4000, low=100, ultimate=True)
        self.assertEqual(
            (self.stats.flawless_wins, self.stats.best_combo, self.stats.comebacks, self.stats.ultimate_finishes), (1, 4000, 0, 0),
        )
        self.game(taken=4000, low=1000, ultimate=True)
        self.game(taken=3900, low=1100)
        self.assertEqual((self.stats.comebacks, self.stats.ultimate_finishes), (1, 1))

    def test_records_without_facts(self):
        self.game()
        self.assertEqual((self.stats.flawless_wins, self.stats.best_combo, self.stats.comebacks), (0, 0, 0))


class HiddenTests(AchievementTestCase):
    def test_hidden_until_earned_and_condition_is_kept_from_others(self):
        page = self.client.get(reverse('common:userpage', args=[self.user.id]), {'tab': 'achievements'})
        self.assertNotContains(page, '기사회생')
        self.assertNotContains(page, '히든 업적')
        self.assertIsNone(self.row('comeback'))
        self.game(taken=4900, low=100)
        self.assertIn('comeback', evaluate(self.user))
        self.assertIn('체력 1000 이하', self.row('comeback')['description'])
        for viewer in (self.other, AnonymousUser()):
            row = self.row('comeback', viewer=viewer, progress=False)
            self.assertEqual((row['name'], row['description'], row['stages'][0]['description']), ('기사회생', '조건은 비밀입니다.', '조건은 비밀입니다.'))
        UserAchievement.objects.create(user=self.other, key='comeback')
        self.assertIn('체력 1000 이하', self.row('comeback', viewer=self.other, progress=False)['description'])

    def test_total_counts_stages_and_only_found_hidden_ones(self):
        def total():
            self.client.force_login(self.user)
            return self.client.get(reverse('common:mypage'), {'tab': 'achievements'}).context['achievement_total']

        before = total()
        self.game(taken=0)
        self.assertIn('flawless', evaluate(self.user))
        self.assertEqual(total(), before + 1)


class RatioTests(AchievementTestCase):
    def test_ratio_of_the_stage_reached(self):
        users = [self.user, self.other, *(User.objects.create_user(f'u{n}') for n in range(6))]
        User.objects.create_user('blocked', is_active=False)
        for user in users[:4]:
            UserAchievement.objects.create(user=user, key='win_streak_3')
        UserAchievement.objects.create(user=self.user, key='win_streak_5')
        # 아직 하나도 못 이룬 사람은 첫 단계, 이룬 사람은 지금까지 이룬 단계의 비율을 본다.
        self.assertEqual(self.row('win_streak', user=users[-1])['ratio_text'], '50%')
        self.assertEqual(self.row('win_streak', user=self.other)['ratio_text'], '50%')
        self.assertEqual(self.row('win_streak')['ratio_text'], '12.5%')
        self.assertEqual(self.row('first_deck')['ratio_text'], '0%')

    def test_small_ratio_does_not_read_as_zero(self):
        self.assertEqual((ratio_text(.04, 'ko'), ratio_text(.04, 'en'), ratio_text(100, 'ko')), ('0.1% 미만', 'under 0.1%', '100%'))


class TitleTests(AchievementTestCase):
    def test_title_and_featured_achievement_on_the_profile(self):
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.user, title='win_streak_3')
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.user, featured='win_streak')
        UserAchievement.objects.create(user=self.user, key='win_streak_3')
        customization.save(self.user, title='win_streak_3', featured='win_streak')
        page = self.client.get(reverse('common:userpage', args=[self.user.id]))
        self.assertContains(page, '기세 오른 자')
        self.assertContains(page, '연승가도 1단계')
        # 단계가 오르면 대표 업적도 함께 오른다. 칭호는 고른 것이 그대로다.
        UserAchievement.objects.create(user=self.user, key='win_streak_5')
        self.assertEqual(featured_row(self.user, 'win_streak', 'ko', viewer=self.other)['name'], '연승가도 2단계')

    def test_character_expert_title(self):
        expert = Character.objects.filter(pk=2).first() or Character.objects.create(id=2, name='니아', description='', color='#fff', datas={})
        UserAchievement.objects.create(user=self.user, key='mission-2')
        customization.save(self.user, title='mission-2')
        self.assertContains(self.client.get(reverse('common:userpage', args=[self.user.id])), f'{expert.name} 달인')

    def test_featured_hidden_achievement_keeps_its_secret(self):
        UserAchievement.objects.create(user=self.user, key='finale')
        customization.save(self.user, featured='finale')
        self.assertIn('얼티밋', featured_row(self.user, 'finale', 'ko', viewer=self.user)['description'])
        self.assertEqual(featured_row(self.user, 'finale', 'ko', viewer=self.other)['description'], '조건은 비밀입니다.')

    def test_values_can_be_saved_separately(self):
        customization.save(self.user, sleeve='lumen')
        UserAchievement.objects.create(user=self.user, key='first_battle')
        customization.save(self.user, panel='arena')
        data = UserData.objects.get(user=self.user)
        self.assertEqual((data.sleeve, data.panel), ('lumen', 'arena'))


class PictureTests(AchievementTestCase):
    """대전판과 테두리는 그림을 넣으면 살아난다."""

    def with_pictures(self):
        board, frame = (next(item for item in PICTURES if item.kind == kind) for kind in ('board', 'frame'))
        rewards = {**achievements.PICTURE_REWARDS, board.achievement: [('board', board)], frame.achievement: [('frame', frame)]}
        for target, values in ((BOARDS, {board.key: board}), (FRAMES, {frame.key: frame}), (achievements.PICTURE_REWARDS, rewards)):
            patcher = patch.dict(target, values)
            patcher.start()
            self.addCleanup(patcher.stop)
        return board, frame

    def test_every_picture_belongs_to_an_existing_stage(self):
        stages = {tier.key for item in ACHIEVEMENTS.values() for tier in item.tiers}
        for item in (*PICTURES, *PICTURE_PANELS, *(panel for panel in PANELS.values() if panel.achievement and not panel.character)):
            self.assertIn(item.achievement, stages, item.key)
        self.assertEqual(len({(item.kind, item.key) for item in PICTURES}), len(PICTURES))

    def test_missing_picture_is_not_ready(self):
        self.assertFalse(Picture('board', 'no-such-picture', 'x', 'comeback').ready)

    def test_board_and_frame(self):
        board, frame = self.with_pictures()
        for name, item in (('board', board), ('frame', frame)):
            with self.assertRaises(customization.CustomizationError):
                customization.save(self.user, **{name: item.key})
        self.assertNotIn('board', [item['field'] for item in customization.form(self.user, 'ko')])
        for item in (board, frame):
            UserAchievement.objects.create(user=self.user, key=item.achievement)
        self.assertIn('board', [item['field'] for item in customization.form(self.user, 'ko')])
        customization.save(self.user, board=board.key, frame=frame.key)
        self.user.refresh_from_db()
        view = player_card_view(player_card(self.user))
        self.assertIn(f'boards/{board.key}.webp', view['board']['background'])
        self.assertIn(f'frames/{frame.key}.webp', view['frame']['image'])

    def test_guests_and_old_cards_use_the_default(self):
        view = player_card_view({'name': 'x', 'panel': 'gone', 'sleeve': 'gone'})
        self.assertEqual((view['board']['background'], view['frame']['image']), ('', ''))


class CharacterSleeveChoiceTests(AchievementTestCase):
    def test_sleeve_follows_the_character(self):
        first, second = self.characters[:2]
        key = f'color-{first.id}'
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.user, character_sleeves={str(second.id): key})
        UserAchievement.objects.create(user=self.user, key=f'win-{first.id}')
        customization.save(self.user, sleeve='lumen', character_sleeves={str(second.id): key, str(first.id): ''})
        self.assertEqual(UserData.objects.get(user=self.user).character_sleeves, {str(second.id): key})
        self.user.refresh_from_db()
        card = player_card(self.user)
        self.assertEqual(player_card_view(card, second.id)['sleeve']['key'], key)
        self.assertIn('linear-gradient', player_card_view(card, second.id)['sleeve']['background'])
        for character_id in (first.id, None, 1):
            self.assertEqual(player_card_view(card, character_id)['sleeve']['key'], 'lumen')

    def test_bad_values(self):
        for value in ('x', ['x'], {'x': 'lumen'}, {'999999': 'lumen'}, {str(self.characters[0].id): 'art-2'}, {str(self.characters[0].id): {}, 'y': 1}):
            with self.assertRaises(customization.CustomizationError, msg=value):
                customization.save(self.user, character_sleeves=value)
        self.assertFalse(UserData.objects.filter(user=self.user).exists())

    def test_web_form(self):
        self.client.force_login(self.user)
        character = self.characters[0]
        page = self.client.post(reverse('common:customize'), {'sleeve': 'default', f'sleeve-{character.id}': 'lumen'}, follow=True)
        self.assertContains(page, '꾸미기를 저장했습니다.')
        self.assertEqual(UserData.objects.get(user=self.user).character_sleeves, {str(character.id): 'lumen'})


class CharacterChallengeTests(AchievementTestCase):
    def test_best_game_counts_and_collections_add_up(self):
        self.game(won=False, feats={'over_max': 9, 'calling_cards': ['a', 'b', 'c']})
        self.game(won=False, feats={'over_max': 7, 'calling_cards': ['c', 'd', 'e']})
        stats = PlayerStats(self.user)
        self.assertEqual([stats.count(ACHIEVEMENTS[key]) for key in ('over_max', 'calling_cards', 'furnace')], [9, 5, 0])
        self.assertFalse({'over_max', 'calling_cards'} & set(evaluate(self.user)))
        self.game(won=False, feats={'over_max': 10, 'calling_cards': ['f']})
        self.assertTrue({'over_max', 'calling_cards'} <= set(evaluate(self.user)))
        self.assertIn('over_max', unlocked_cosmetics(self.user)['title'])
        self.assertEqual(featured_row(self.user, 'over_max', 'ko', viewer=self.user)['description'], '니아로 루멘 존에 니아 기술을 10장 이상 모으기')

    def test_they_stay_hidden_until_earned(self):
        self.assertEqual(sum(item.feat for item in ACHIEVEMENTS.values()), 19)
        self.assertTrue(all(item.hidden for item in ACHIEVEMENTS.values() if item.feat))
        self.game(won=False, feats={'over_max': 9})
        self.assertIsNone(self.row('over_max'))
        self.game(won=False, feats={'over_max': 10})
        evaluate(self.user)
        groups = {group['key']: group for group in achievement_groups(self.user, 'ko', progress=True, viewer=self.user)}
        self.assertEqual([row['key'] for row in groups['hidden']['rows']], ['over_max'])
        # 이루지 못한 사람에게는 이름만 보이고 조건은 가린다.
        seen = self.row('over_max', viewer=self.other, progress=False)
        self.assertEqual((seen['name'], seen['description']), ('오버 맥스', '조건은 비밀입니다.'))
        self.assertEqual(featured_row(self.user, 'over_max', 'ko', viewer=self.other)['description'], '조건은 비밀입니다.')

    def test_names_and_conditions_are_translated(self):
        for item in ACHIEVEMENTS.values():
            for text in (item.name, item.description, item.tiers[0].title) if item.feat else ():
                for language in ('en', 'ja'):
                    # N.A.B.I처럼 같은 이름을 빼면 번역문에 한글이 남지 않는다.
                    self.assertNotRegex(ui_text(text, language), '[가-힣]', (item.key, language))


class PlayChallengeTests(AchievementTestCase):
    """어려움 AI와 로그인한 다른 플레이어를 상대한 대전만 세는 업적."""

    NEW = 30  # NOON에서 이만큼 지난 날은 COUNT_SINCE 뒤다

    @property
    def stats(self):
        return PlayerStats(self.user)

    def test_only_hard_ai_and_players_count_even_in_the_past(self):
        for options in ({'level': 'hard'}, {'rival': self.other}, {'level': 'normal'}, {'level': 'fit'}, {}):
            self.game(won=False, dealt=3000, healed=200, blocked=100, scenes=2, full_frame=1, mind_control=1, **options)
        stats = self.stats
        self.assertEqual((stats.dealt, stats.healed, stats.blocked, stats.scenes), (6000, 400, 200, 4))
        self.assertEqual((stats.full_frame_catches, stats.mind_controls), (2, 2))
        fresh = evaluate(self.user)
        self.assertEqual({'mind_control', 'full_frame_catch', 'scene_stealer_1'} & set(fresh), {'mind_control', 'full_frame_catch', 'scene_stealer_1'})
        self.assertNotIn('scene_stealer_5', fresh)
        self.assertIn('100,000', self.row('total_damage')['description'])

    def test_new_wins_start_at_the_update(self):
        self.game(level='hard', turns=3)
        self.assertEqual((self.stats.hard_ai_wins, self.stats.blitz_wins, dict(self.stats.hunts)), (0, 0, {}))
        self.game(level='hard', turns=6, day=self.NEW)
        self.game(level='normal', turns=3, day=self.NEW)
        self.game(level='hard', turns=3, day=self.NEW, reason='concede')
        self.game(level='hard', won=False, turns=3, day=self.NEW)
        self.assertEqual((self.stats.hard_ai_wins, self.stats.blitz_wins), (2, 0))
        self.game(rival=self.other, turns=5, day=self.NEW, theirs=2)
        self.assertEqual((self.stats.hard_ai_wins, self.stats.blitz_wins), (2, 1))
        self.assertEqual(dict(self.stats.hunts), {self.characters[1].id: 2, self.characters[2].id: 1})

    def test_champions_are_counted_once_each(self):
        champions = [User.objects.create_user(f'champion{n}') for n in range(5)]
        for user in champions:
            UserAchievement.objects.create(user=user, key='tournament_win')
        for rival in (champions[0], *champions[:4], self.other):
            self.game(rival=rival, day=self.NEW)
        self.assertEqual(self.stats.champions_beaten, 4)
        self.assertNotIn('champion_killer', evaluate(self.user))
        self.game(rival=champions[4], day=self.NEW)
        self.assertIn('champion_killer', evaluate(self.user))

    def test_hunter_stages_titles_and_names(self):
        target = self.characters[3]
        for _ in range(5):
            self.game(level='hard', theirs=3, day=self.NEW)
        key = f'hunt-{target.id}'
        self.assertEqual([item for item in evaluate(self.user) if item.startswith('hunt')], [f'{key}_5'])
        row = self.row(key)
        self.assertEqual((row['name'], row['stage'], row['value'], row['goal']), (f'{target.name} 사냥꾼', 1, 5, 10))
        customization.save(self.user, title=f'{key}_5', featured=key)
        self.assertEqual(unlocks.pending(self.user, 'ko')[-1]['name'], f'{target.name} 사냥꾼 1단계')
        self.assertEqual(featured_row(self.user, key, 'ko', viewer=self.other)['stage'], 1)
        self.assertContains(self.client.get(reverse('common:userpage', args=[self.user.id])), f'{target.name} 사냥꾼')
        # 칭호가 없는 단계는 칭호로 고를 수 없다.
        UserAchievement.objects.create(user=self.user, key=f'{key}_10')
        self.assertEqual({item for item in unlocked_cosmetics(self.user)['title'] if item.startswith('hunt')}, {f'{key}_5'})

    def test_hunter_poster_opens_at_the_last_stage(self):
        viola = Character.objects.filter(pk=7).first() or Character.objects.create(id=7, name='비올라', description='', color='#fff', datas={})
        panel = cosmetics._hunt_panel(viola.id)
        self.assertEqual(panel.achievement, achievements.hunt_stage_key(viola.id, achievements.HUNT_STAGES[-1][0]))
        with patch.dict(PANELS, {panel.key: panel}), patch.dict(achievements.PICTURE_REWARDS, {panel.achievement: [('panel', panel)]}):
            self.assertEqual(self.row(f'hunt-{viola.id}')['stages'][-1]['rewards'][0]['name'], f'{viola.name} 수배서')
            UserAchievement.objects.create(user=self.user, key=panel.achievement)
            choices = {item['key']: item['name'] for item in customization.options(self.user, 'ko')['panels']}
            self.assertEqual(choices[panel.key], f'{viola.name} 수배서')

    def test_waiting_for_a_quick_match(self):
        from battlelog.models import SimulatorRoom

        def wait(minutes, start=self.NEW, **fields):
            room = SimulatorRoom.objects.create(
                code=f'Q{SimulatorRoom.objects.count()}', kind=fields.pop('kind', 'quick'), host_token=str(SimulatorRoom.objects.count()),
                host_user=self.user, expires_at=NOON,
            )
            begun = NOON + timedelta(days=start)
            SimulatorRoom.objects.filter(pk=room.pk).update(created_at=begun, host_seen_at=begun + timedelta(minutes=minutes), **fields)

        self.assertEqual(self.stats.quick_wait_minutes, 0)
        wait(45, start=0)
        wait(45, kind='room')
        wait(9)
        wait(20, waiting_since=NOON + timedelta(days=self.NEW, minutes=15))
        self.assertEqual(self.stats.quick_wait_minutes, 9)
        self.assertNotIn('anyone_there_10', evaluate(self.user))
        wait(30)
        self.assertEqual([key for key in evaluate(self.user) if key.startswith('anyone')], ['anyone_there_10', 'anyone_there_30'])

    def test_names_and_conditions_are_translated(self):
        keys = (
            'human_era', 'champion_killer', 'blitz', 'iron_wall', 'total_damage', 'total_heal', 'anyone_there', 'mind_control',
            'full_frame_catch', 'scene_stealer',
        )
        items = [ACHIEVEMENTS[key] for key in keys]
        texts = [text for item in items for text in (item.name, item.description, *(tier.title for tier in item.tiers)) if text]
        texts += [item.name for item in (*PICTURES, *PICTURE_PANELS)]
        texts += [title for _, title in achievements.HUNT_STAGES if title]
        texts += [table[achievements.HUNT] for table in (achievements.CHARACTER_NAMES, achievements.CHARACTER_DESCRIPTIONS, achievements.LOOK_NAMES)]
        texts += achievements.FOOTNOTES
        texts += [text for key, *group in achievements.GROUPS if key == achievements.HUNT for text in group]
        for text in texts:
            for language in ('en', 'ja'):
                self.assertNotRegex(ui_text(text, language), '[가-힣]', (text, language))
                self.assertEqual('{count' in ui_text(text, language), '{count' in text, text)


class FootnoteTests(AchievementTestCase):
    def groups(self, viewer=None):
        rows = achievement_groups(self.user, 'ko', progress=viewer is None, viewer=viewer or self.user)
        return {group['key']: group for group in rows}

    def test_shared_conditions_are_footnotes_numbered_per_group(self):
        UserAchievement.objects.create(user=self.user, key='anyone_there_10')
        groups = self.groups()
        self.assertEqual([item['text'] for item in groups['general']['footnotes']], list(achievements.FOOTNOTES))
        rows = {row['key']: row for group in groups.values() for row in group['rows']}
        self.assertEqual([rows[key]['notes'] for key in ('first_deck', 'iron_wall', 'human_era', 'blitz')], [[], [1], [2], [1, 2, 3]])
        self.assertEqual(rows['blitz']['description'], '5턴 이내에 이기기')
        # 묶음에서 쓰는 각주만 1번부터 적는다.
        self.assertEqual(groups['hidden']['footnotes'], [{'number': 1, 'text': achievements.SINCE}])
        self.assertEqual((rows['anyone_there']['notes'], groups['win']['footnotes']), ([1], []))

    def test_a_secret_condition_has_no_footnote(self):
        UserAchievement.objects.create(user=self.user, key='mind_control')
        hidden = self.groups(viewer=self.other)['hidden']
        self.assertEqual((hidden['footnotes'], hidden['rows'][0]['notes']), ([], []))


class AdminListTests(AchievementTestCase):
    def test_every_achievement_is_listed(self):
        url = reverse('admin:achievements')
        self.client.force_login(self.user)
        self.assertNotEqual(self.client.get(url).status_code, 200)
        self.client.force_login(User.objects.create_superuser('staff'))
        for key in ('comeback', f'hunt-{self.characters[0].id}_5', 'gone_key'):
            UserAchievement.objects.create(user=self.user, key=key)
        page = self.client.get(url)
        listed = {stage['key'] for group in page.context['groups'] for row in group['rows'] for stage in row['stages']}
        self.assertLessEqual({tier.key for item in ACHIEVEMENTS.values() for tier in item.tiers}, listed)
        self.assertIn(f'win-{self.characters[0].id}', listed)
        # 히든 업적의 조건도 보이고, 이룬 사람은 목록으로 이어진다.
        self.assertContains(page, '체력 1000 이하까지 몰렸다가')
        self.assertContains(page, '?key=comeback')
        self.assertContains(page, 'gone_key')
        found = self.client.get(url, {'q': '텟-카이'}).context['groups']
        self.assertEqual([row['key'] for group in found for row in group['rows']], ['iron_wall'])
        people = self.client.get(reverse('admin:common_userachievement_changelist'), {'key': f'hunt-{self.characters[0].id}_5'})
        self.assertContains(people, f'{self.characters[0].name} 사냥꾼 1단계')
        self.assertEqual(people.context['cl'].result_count, 1)

    def test_missing_pictures_are_pointed_out(self):
        self.client.force_login(User.objects.create_superuser('staff'))
        with patch.dict(BOARDS):
            BOARDS.pop('theater', None)
            self.assertContains(self.client.get(reverse('admin:achievements'), {'q': 'scene_stealer'}), '그림 준비 중')


class CommandTests(AchievementTestCase):
    def test_evaluate_everyone(self):
        self.game()
        out = StringIO()
        call_command('evaluate_achievements', stdout=out)
        self.assertIn('first_battle: 1', out.getvalue())
        self.assertFalse(UserAchievement.objects.exists())
        call_command('evaluate_achievements', '--apply', stdout=out)
        self.assertTrue(UserAchievement.objects.filter(user=self.user, key='first_battle', seen_at=None).exists())


def frame(*events, hp=(5000, 5000), cards=()):
    players = {side: {'hp': value, 'zones': {'battle': []}} for side, value in zip(('p1', 'p2'), hp)}
    players['p1']['zones']['battle'] = [{'instance_id': key, 'ultimate': ultimate} for key, ultimate in cards]
    return {'p1': {'state': {'players': players}, 'events': [{'type': kind, 'actor': actor, 'payload': payload} for kind, actor, payload in events]}}


def hit(target, before, amount, source='battle', card=None):
    attacker = 'p2' if target == 'p1' else 'p1'
    after = max(0, before - amount)
    payload = {'before': before, 'after': after, 'amount': -amount, 'source': source} | ({'source_card_instance_id': card} if card else {})
    return [('hp_changed', target, payload), ('damage_dealt', attacker, {'target': target, 'amount': amount})]


class HighlightTests(TestCase):
    def test_combo_includes_the_opening_hit_of_that_battle_only(self):
        facts = game_highlights([
            frame(('battle_revealed', 'system', {}), *hit('p2', 5000, 700)),
            frame(('battle_revealed', 'system', {}), *hit('p2', 4300, 500), ('combo_started', 'p1', {}), *hit('p2', 3800, 400), *hit('p2', 3400, 300), ('combo_ended', 'p1', {}), *hit('p2', 3100, 900)),
        ])
        self.assertEqual(facts['p1']['combo'], 1200)
        self.assertNotIn('combo', facts['p2'])
        self.assertEqual((facts['p1']['taken'], facts['p2']['taken']), (0, 2800))

    def test_lowest_hp_counts_only_while_behind(self):
        facts = game_highlights([frame(*hit('p1', 5000, 4200), *hit('p2', 5000, 4900), *hit('p1', 800, 200))])
        self.assertEqual((facts['p1']['low'], facts['p2']['low']), (800, 100))

    def test_paid_hp_is_not_damage(self):
        facts = game_highlights([frame(('hp_changed', 'p1', {'before': 5000, 'after': 4500, 'amount': -500, 'source': 'cost'}))])
        self.assertEqual(facts['p1']['taken'], 0)

    def test_ultimate_finish(self):
        def finish(card, ultimate, **options):
            return game_highlights([frame(*hit('p2', 300, 500, card=card, **options), hp=(100, 300), cards=[('p1-card-1', ultimate)])])['p1']

        self.assertTrue(finish('p1-card-1', True)['ultimate'])
        self.assertNotIn('ultimate', finish('p1-card-1', False))
        self.assertNotIn('ultimate', finish('p2-card-1', True))

    def test_old_records_use_the_card_that_was_played(self):
        events = [('battle_revealed', 'system', {'p1': {'card_instance_id': 'p1-card-1'}}), *hit('p2', 300, 500)]
        self.assertTrue(game_highlights([frame(*events, cards=[('p1-card-1', True)])])['p1']['ultimate'])

    def test_no_frames(self):
        self.assertEqual(game_highlights([]), {'p1': {'taken': 0}, 'p2': {'taken': 0}})


class PictureRequestTests(TestCase):
    """제미나이에 넣는 문서와 코드의 목록이 어긋나지 않는지."""

    def test_every_picture_has_a_prompt(self):
        import re
        from pathlib import Path

        from django.conf import settings

        folder = Path(settings.BASE_DIR).parent / 'docs' / 'gemini'
        texts = [(folder / name).read_text(encoding='utf-8') for name in ('PROFILE_BOARDS.md', 'PROFILE_FRAMES.md', 'PROFILE_ACHIEVEMENTS.md')]
        asked = [re.findall(r'^## \d+\. `(\w+)`: ', text, re.M) for text in texts]
        for text, names in zip(texts, asked):
            self.assertIn(f'({len(names)} images)', text.splitlines()[0])
        wanted = [f'{item.kind}_{item.key}' for item in (*PICTURES, *PICTURE_PANELS)] + ['hunt_poster']
        self.assertEqual(sorted(name for names in asked for name in names), sorted(wanted))
