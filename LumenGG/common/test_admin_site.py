"""관리자 화면 공통: 메뉴, None·빈 JSON 입력, 한국어 칸 이름."""

from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.db import models
from django.test import RequestFactory, TestCase
from django.urls import reverse

from card.models import Card, Character
from collection.models import CollectionCard, Pack

from .admin_base import AdminJSONFormField
from .admin_site import NAV, LumenAdminSite
from .models import SiteSettings, UserData


class AdminSiteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_superuser('운영자')
        cls.pack = Pack.objects.create(name='첫 팩', code='AAA')
        cls.character = Character.objects.create(name='리타', description='설명', group='루멘콘덴서', datas={'hp': 1}, img='https://example.com/a.png', pack=cls.pack)
        cls.card = Card.objects.create(name='숏클러치', code='AAA-001', character=cls.character, type='공격', frame=3)

    def setUp(self):
        self.client.force_login(self.staff)

    def form_data(self, url, **changes):
        """화면에 나온 양식 그대로의 POST 자료에 ``changes``를 덮어쓴다."""
        context = self.client.get(url).context
        forms = [context['adminform'].form]
        for inline in context['inline_admin_formsets']:
            forms += [inline.formset.management_form, *inline.formset.forms]
        data = {}
        for form in forms:
            for bound in form:
                value = bound.value()
                widget = bound.field.widget
                if hasattr(widget, 'decompress') and not isinstance(value, (list, tuple)):
                    names = getattr(widget, 'widgets_names', [f'_{index}' for index in range(len(widget.widgets))])
                    data.update({f'{bound.html_name}{name}': part for name, part in zip(names, widget.decompress(value)) if part is not None})
                elif value is True:
                    data[bound.html_name] = 'on'
                elif value is not None and value is not False:
                    data[bound.html_name] = value
        return {**data, **changes}

    def save(self, url, **changes):
        response = self.client.post(url, self.form_data(url, **changes))
        if response.status_code == 200:
            context = response.context
            self.fail([context['adminform'].form.errors, *(inline.formset.errors for inline in context['inline_admin_formsets'])])
        return response

    # ------------------------------------------------------------ None

    def test_every_nullable_field_can_be_left_empty(self):
        """DB가 비워 둘 수 있는 칸은 관리자 화면에서도 비울 수 있어야 한다. 새 모델·칸도 여기서 걸린다."""
        blocked = []
        for model, model_admin in admin.site._registry.items():
            for owner in (model, *(inline.model for inline in model_admin.inlines)):
                for field in owner._meta.concrete_fields:
                    if owner._meta.app_label in ('auth', 'token_blacklist', 'django_summernote') or not field.editable:
                        continue
                    if field.null and not field.blank:
                        blocked.append(f'{owner._meta.label}.{field.name}')
        self.assertEqual(blocked, [])

    def test_user_without_favorites_can_be_saved(self):
        user = User.objects.create_user('신입')
        UserData.objects.create(user=user, character=self.character, card1=self.card)
        url = reverse('admin:auth_user_change', args=[user.pk])
        self.save(url, **{'data-0-character': '', 'data-0-card1': ''})
        data = UserData.objects.get(user=user)
        self.assertEqual((data.character, data.card1, data.card2, data.nickname), (None, None, None, None))

    def test_collection_card_without_card_or_pack(self):
        item = CollectionCard.objects.create(name='증정 스킨', code='PR-001', rare='SP', card=self.card, pack=self.pack, item_type='skin')
        self.save(reverse('admin:collection_collectioncard_change', args=[item.pk]), card='', pack='')
        item.refresh_from_db()
        self.assertEqual((item.card, item.pack), (None, None))
        self.assertFalse(item.isReleased)

    def test_card_numbers_and_texts_are_saved_as_none(self):
        self.card.pos, self.card.special, self.card.hit = '상단', '잡기', '3'
        self.card.save()
        self.save(reverse('admin:card_card_change', args=[self.card.pk]), frame='', damage='', pos='', special='', hit='', g_top='')
        self.card.refresh_from_db()
        self.assertEqual([getattr(self.card, name) for name in ('frame', 'damage', 'pos', 'special', 'hit', 'g_top')], [None] * 6)

    def test_clearing_a_not_null_field_is_a_form_error(self):
        url = reverse('admin:card_card_change', args=[self.card.pk])
        response = self.client.post(url, self.form_data(url, character=''))
        self.assertEqual(list(response.context['adminform'].form.errors), ['character'])

    def test_no_field_accepts_an_empty_value_the_database_refuses(self):
        request = RequestFactory().get('/')
        request.user = self.staff
        loose = []
        for model, model_admin in admin.site._registry.items():
            if model._meta.app_label in ('auth', 'token_blacklist', 'django_summernote'):
                continue
            for field in model._meta.concrete_fields:
                if field.null or not field.editable or field.primary_key or field.empty_strings_allowed or isinstance(field, (models.BooleanField, models.JSONField)):
                    continue
                formfield = model_admin.formfield_for_dbfield(field, request)
                if formfield is not None and not formfield.required:
                    loose.append(f'{model._meta.label}.{field.name}')
        self.assertEqual(loose, [])

    def test_mypage_still_needs_a_character(self):
        from .forms import UserDataForm

        self.assertFalse(UserDataForm({'character': ''}).is_valid())

    # ------------------------------------------------------------ JSON

    def test_cleared_json_becomes_the_default(self):
        self.save(reverse('admin:card_card_change', args=[self.card.pk]), trait_config='')
        self.card.refresh_from_db()
        self.assertEqual(self.card.trait_config, {})

    def test_empty_json_object_is_a_value(self):
        self.save(reverse('admin:card_character_change', args=[self.character.pk]), datas='{}')
        self.character.refresh_from_db()
        self.assertEqual(self.character.datas, {})

    def test_json_without_a_default_still_needs_a_value(self):
        setting = SiteSettings.objects.create(name='설정', setting=[1])
        url = reverse('admin:common_sitesettings_change', args=[setting.pk])
        response = self.client.post(url, {'name': '설정', 'setting': ''})
        self.assertIn('setting', response.context['adminform'].form.errors)
        self.save(url, setting='[]')
        setting.refresh_from_db()
        self.assertEqual(setting.setting, [])

    def test_nullable_json_keeps_none(self):
        self.assertIsNone(AdminJSONFormField(required=False).clean(''))
        self.assertIsNone(AdminJSONFormField(required=False).clean('null'))

    # ------------------------------------------------------------ 화면

    def test_every_page_opens(self):
        for model, model_admin in admin.site._registry.items():
            name = f'admin:{model._meta.app_label}_{model._meta.model_name}'
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f'{name}_changelist')).status_code, 200)
                request = RequestFactory().get('/')
                request.user = self.staff
                if model_admin.has_add_permission(request):
                    self.assertEqual(self.client.get(reverse(f'{name}_add')).status_code, 200)

    def test_deck_card_list_does_not_join_whole_decks_and_cards(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from deck.models import CardInDeck, Deck, ReserveCardInDeck

        for number in range(3):
            deck = Deck.objects.create(name=f'덱{number}', author=self.staff, character=self.character)
            CardInDeck.objects.create(deck=deck, card=self.card, count=2)
            ReserveCardInDeck.objects.create(deck=deck, card=self.card)
        for name in ('cardindeck', 'reservecardindeck'):
            with self.subTest(name=name), CaptureQueriesContext(connection) as queries:
                page = self.client.get(reverse(f'admin:deck_{name}_changelist'))
                self.assertContains(page, '덱2 by 운영자')
                self.assertContains(page, 'AAA-001 / 숏클러치')
            sql = [query['sql'] for query in queries.captured_queries]
            rows = [text for text in sql if f'FROM "deck_{name}"' in text]
            self.assertEqual([text for text in rows if 'JOIN' in text], [])
            self.assertFalse([text for text in sql if 'effect_definition' in text])
            # 줄마다 덱이나 카드를 다시 읽지 않는다.
            self.assertEqual(sum('FROM "deck_deck"' in text for text in sql), 1)
            self.assertEqual(sum('FROM "card_card"' in text for text in sql), 1)
        self.assertEqual(self.client.get(reverse('admin:deck_cardindeck_changelist'), {'q': '덱1'}).context['cl'].result_count, 1)

    def test_no_list_needs_database_time_zones(self):
        """운영 MariaDB에는 시간대 표가 없어 시각 칸의 ``date_hierarchy``는 오류를 낸다. SQLite 테스트로는 드러나지 않는다."""
        broken = [
            model._meta.label for model, model_admin in admin.site._registry.items()
            if model_admin.date_hierarchy and isinstance(model._meta.get_field(model_admin.date_hierarchy), models.DateTimeField)
        ]
        self.assertEqual(broken, [])

    def test_korean_names_on_list_and_form(self):
        self.assertContains(self.client.get(reverse('admin:card_card_changelist')), '일련번호')
        page = self.client.get(reverse('admin:card_card_change', args=[self.card.pk]))
        self.assertContains(page, '상단 방어')
        self.assertContains(page, 'data-nullable')

    def test_related_fields_are_searched(self):
        page = self.client.get(reverse('admin:deck_deck_add'))
        self.assertEqual(page.context['adminform'].form.fields['trait_card'].widget.widget.__class__.__name__, 'AutocompleteSelect')

    def test_menu_groups_and_permissions(self):
        self.assertIsInstance(admin.site._wrapped if hasattr(admin.site, '_wrapped') else admin.site, LumenAdminSite)
        page = self.client.get(reverse('admin:index'))
        self.assertEqual([group['name'] for group in page.context['app_list']][:len(NAV)], [name for name, _models in NAV])
        self.assertContains(page, reverse('admin:stats_cards'))
        registered = {model._meta.label_lower for model in admin.site._registry}
        self.assertEqual({label for _name, labels in NAV for label in labels} - registered, set())

        helper = User.objects.create_user('도우미', is_staff=True)
        helper.user_permissions.add(Permission.objects.get(codename='view_card', content_type__app_label='card'))
        self.client.force_login(helper)
        page = self.client.get(reverse('admin:index'))
        self.assertEqual([group['name'] for group in page.context['app_list']], ['카드·캐릭터'])
        self.assertEqual(page.context['stats_nav'], [])
        self.assertIsNone(page.context['dashboard']['games'])
        self.assertEqual([task['name'] for task in page.context['dashboard']['tasks']], ['미검수 카드'])

    def test_dashboard_failure_keeps_the_menu(self):
        from unittest.mock import patch

        with patch('statistic.admin_views._tasks', side_effect=RuntimeError('고장')), self.assertLogs('statistic.admin_views', 'ERROR'):
            page = self.client.get(reverse('admin:index'))
        self.assertContains(page, '요약을 만들지 못했습니다')
        self.assertContains(page, reverse('admin:card_card_changelist'))

    def test_json_fields_are_the_only_ones_with_the_json_form(self):
        request = RequestFactory().get('/')
        request.user = self.staff
        model_admin = admin.site._registry[Character]
        for field in Character._meta.concrete_fields:
            formfield = model_admin.formfield_for_dbfield(field, request)
            self.assertEqual(isinstance(formfield, AdminJSONFormField), isinstance(field, models.JSONField), field.name)
