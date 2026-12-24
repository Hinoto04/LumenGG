"""비전서: 캐릭터 튜토리얼을 만든 사람에게 운영진이 주는 칭호·패널·슬리브."""

from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase
from django.urls import reverse

from card.models import Character
from common import achievements, cosmetics, customization, unlocks
from common.achievements import CHARACTER_NAMES, TUTOR, TUTOR_TITLE, TUTOR_TITLES, achievement_groups, evaluate, unlocked_cosmetics
from common.cosmetics import CHARACTER_COLORS, PANELS, player_card, player_card_view
from common.language import ui_text
from common.models import UserAchievement

VIOLA = 7


class TomeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user('author')
        cls.other = User.objects.create_user('visitor')
        cls.staff = User.objects.create_superuser('staff')
        cls.neutral = Character.objects.create(id=cosmetics.NEUTRAL_CHARACTER_ID, name='세츠메이', description='', datas={})
        cls.viola = Character.objects.create(id=VIOLA, name='비올라', description='', color='#9a62dd', datas={})
        cls.wolf = Character.objects.create(id=6, name='울프', description='', color='#8195bd', datas={})

    def with_pictures(self):
        """비올라의 비전서 그림이 들어온 것으로 본다."""
        panel = cosmetics._tome_panel(VIOLA)
        for patcher in (
            patch.object(cosmetics, 'TOME_SLEEVES', {VIOLA}), patch.object(achievements, 'TOME_SLEEVES', {VIOLA}),
            patch.dict(PANELS, {panel.key: panel}), patch.dict(achievements.PICTURE_REWARDS, {panel.achievement: [('panel', panel)]}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def without_pictures(self):
        for patcher in (
            patch.object(cosmetics, 'TOME_SLEEVES', set()), patch.object(achievements, 'TOME_SLEEVES', set()),
            patch.dict(PANELS), patch.dict(achievements.PICTURE_REWARDS),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        for key in [key for key, panel in PANELS.items() if panel.character]:
            achievements.PICTURE_REWARDS.pop(PANELS.pop(key).achievement, None)

    def give(self, user=None, character=None):
        self.client.force_login(self.staff)
        return self.client.post(
            reverse('admin:common_userachievement_add'), {'user': (user or self.author).id, 'character': (character or self.viola).id},
        )

    def groups(self, viewer, target=None):
        return {
            group['key']: group['rows']
            for group in achievement_groups(target or self.author, 'ko', progress=viewer == self.author, viewer=viewer)
        }

    def test_staff_gives_it_by_picking_a_person_and_a_character(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('admin:common_userachievement_add'))
        self.assertContains(page, '비올라 — 「은연의 안무가」')
        self.assertNotContains(page, '세츠메이')
        self.assertEqual(self.give().status_code, 302)
        self.assertEqual(UserAchievement.objects.get().key, 'tutor-7')
        self.assertContains(self.give(), 'author님은 이미 비올라의 비전서를 받았습니다.')
        self.assertEqual(UserAchievement.objects.count(), 1)
        self.assertEqual(self.give(character=self.wolf).status_code, 302)
        page = self.client.get(reverse('admin:common_userachievement_changelist'), {'kind': TUTOR})
        self.assertContains(page, '비올라')
        self.assertContains(page, '울프')

    def test_existing_records_can_still_be_opened(self):
        record = UserAchievement.objects.create(user=self.author, key='comeback')
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse('admin:common_userachievement_change', args=[record.pk])), 'comeback')
        self.assertEqual(self.client.get(reverse('admin:common_userachievement_changelist')).status_code, 200)

    def test_it_is_never_earned_by_playing(self):
        self.assertNotIn('tutor-7', evaluate(self.author))
        self.assertNotIn(TUTOR, self.groups(self.author))
        self.assertNotIn('tutor-7', unlocked_cosmetics(self.author)['title'])

    def test_title_works_before_the_pictures_arrive(self):
        self.without_pictures()
        self.give()
        [notice] = [row for row in unlocks.pending(self.author, 'ko') if row['key'] == 'tutor-7']
        self.assertEqual((notice['name'], notice['description']), ('비올라의 비전서', '비올라 튜토리얼 만들기'))
        self.assertEqual([(item['kind'], item['name']) for item in notice['rewards']], [('title', '은연의 안무가')])
        customization.save(self.author, title='tutor-7', featured='tutor-7')
        for name, value in (('panel', 'tome-7'), ('sleeve', 'tome-7')):
            with self.assertRaises(customization.CustomizationError):
                customization.save(self.author, **{name: value})

    def test_pictures_open_a_panel_and_a_sleeve(self):
        self.with_pictures()
        self.give()
        [row] = self.groups(self.author)[TUTOR]
        self.assertEqual(
            [(item['kind'], item['key'], item['name']) for item in row['rewards']],
            [('panel', 'tome-7', '비올라 비전서'), ('sleeve', 'tome-7', '비올라 비전서'), ('title', 'tutor-7', '은연의 안무가')],
        )
        self.assertEqual((row['earned'], row['value'], row['goal'], row['percent']), (True, 1, 1, 100))
        fields = {field['field']: field for field in customization.form(self.author, 'en')}
        for name in ('panel', 'sleeve'):
            self.assertIn(('tome-7', 'Viola Secret Manual'), [(option['key'], option['name']) for option in fields[name]['options']])
        customization.save(self.author, panel='tome-7', sleeve='tome-7', title='tutor-7', character_sleeves={'6': 'tome-7'})
        look = player_card_view(player_card(self.author), 6)
        self.assertIn('panels/tome-7.webp', look['panel']['background'])
        self.assertIn('sleeves/tome-7.webp', look['sleeve']['background'])
        with self.assertRaises(customization.CustomizationError):
            customization.save(self.other, sleeve='tome-7')

    def test_only_those_who_received_it_have_the_group(self):
        self.give()
        for viewer in (self.other, AnonymousUser()):
            [row] = self.groups(viewer)[TUTOR]
            self.assertEqual((row['name'], row['description']), ('비올라의 비전서', '비올라 튜토리얼 만들기'))
        self.assertNotIn(TUTOR, self.groups(self.other, target=self.other))

    def test_a_new_character_has_a_plain_title(self):
        newcomer = Character.objects.create(id=9001, name='새 캐릭터', description='', datas={})
        self.give(character=newcomer)
        self.assertEqual(achievements.title_choices(['tutor-9001'], 'ko'), [{'key': 'tutor-9001', 'name': '새 캐릭터 교관'}])

    def test_every_character_has_its_own_title_in_every_language(self):
        self.assertEqual(TUTOR_TITLES.keys(), CHARACTER_COLORS.keys())
        self.assertEqual(len(set(TUTOR_TITLES.values())), len(TUTOR_TITLES))
        group = next(group for group in achievements.GROUPS if group[0] == TUTOR)
        texts = (*TUTOR_TITLES.values(), TUTOR_TITLE, CHARACTER_NAMES[TUTOR], *group[1:])
        for text in texts:
            for language in ('en', 'ja'):
                self.assertNotRegex(ui_text(text, language), '[가-힣]', language)


class TomeArtTests(TestCase):
    """그림을 만드는 도구와 제미나이 문서가 코드의 캐릭터 목록과 어긋나지 않는지."""

    root = Path(settings.BASE_DIR).parent

    def test_every_character_has_a_mark_and_pictures(self):
        for pk in CHARACTER_COLORS:
            self.assertTrue((self.root / f'scripts/assets/marks/{pk}.png').is_file(), pk)
            for folder in ('sleeves', 'panels'):
                self.assertTrue((Path(settings.BASE_DIR) / f'static/common/{folder}/tome-{pk}.webp').is_file(), (folder, pk))

    def test_prompt_names_the_files_the_tool_reads(self):
        text = (self.root / 'docs/gemini/PROFILE_TOME.md').read_text(encoding='utf-8')
        for name in ('tome_cover', 'tome_pages'):
            self.assertIn(f'`{name}`: ', text)
