from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.db import models
from django_summernote.widgets import SummernoteWidget

from card.models import Character

from .admin_base import LumenModelAdmin, LumenStackedInline, LumenTabularInline
from .achievements import ACHIEVEMENTS, HUNT, MISSION, TUTOR, TUTOR_TITLE, TUTOR_TITLES, WIN, character_key, describe
from .cosmetics import NEUTRAL_CHARACTER_ID
from .models import (
    Rule,
    Rulebook,
    RulebookTranslation,
    RuleTranslation,
    RuleVisualGuide,
    RuleVisualGuideTranslation,
    SiteSettings,
    TermTranslation,
    TranslationSource,
    TranslationValue,
    UserAchievement,
    UserData,
)

# Register your models here.
class UserDataInline(LumenStackedInline):
    model = UserData
    can_delete = False
    verbose_name_plural = '회원 정보'
    fields = ('nickname', 'language', 'character', 'panel', 'board', 'frame', 'sleeve', 'character_sleeves', 'title', 'featured', 'card1', 'card2', 'card3')
    
    autocomplete_fields = ('user', 'character', 'card1', 'card2', 'card3')
class UserAdmin(LumenModelAdmin, BaseUserAdmin):
    inlines = [UserDataInline]
    list_display = ('username', 'nickname', 'email', 'is_staff')
    list_select_related = ('data',)
    search_fields = (*BaseUserAdmin.search_fields, 'data__nickname')

admin.site.unregister(User)
admin.site.register(User, UserAdmin)
admin.site.register(SiteSettings, LumenModelAdmin)


class TutorChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, character):
        return f'{character.name} — 「{TUTOR_TITLES.get(character.pk, TUTOR_TITLE).format(name=character.name)}」'


def _manual_choices():
    return [('', '---------'), *((item.key, f'{item.name} — {item.description}') for item in ACHIEVEMENTS.values() if item.manual)]


class GiveTomeForm(forms.ModelForm):
    """튜토리얼 제작자 비전서나 기여 업적(버그 헌터·번역 등)을 준다. 받은 사람은 다음에 접속할 때 알림을 본다."""

    character = TutorChoiceField(
        Character.objects.exclude(pk=NEUTRAL_CHARACTER_ID).order_by('id'), label='만든 튜토리얼', required=False,
        help_text='그 캐릭터의 비전서 칭호·프로필 패널·카드 슬리브가 열립니다. 여러 명이 함께 만들었으면 한 명씩 추가하세요. '
                  '대전으로 이루는 업적은 저절로 기록되므로 여기서 주지 않습니다.',
    )
    special = forms.ChoiceField(
        choices=(), label='기여·기념 업적', required=False,
        help_text='비전서 대신 버그 헌터·바벨의 기록관·룰 해석관·공식 심판관을 줄 때 고릅니다.',
    )

    class Meta:
        model = UserAchievement
        fields = ('user',)
        labels = {'user': '받는 사람'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['special'].choices = _manual_choices()

    def clean(self):
        values = super().clean()
        user, character, special = values.get('user'), values.get('character'), values.get('special')
        if bool(character) == bool(special):
            raise forms.ValidationError('만든 튜토리얼과 기여·기념 업적 중 하나만 골라 주세요.')
        if user and character:
            self.instance.key = character_key(TUTOR, character.pk)
            if UserAchievement.objects.filter(user=user, key=self.instance.key).exists():
                raise forms.ValidationError(f'{user.nickname}님은 이미 {character.name}의 비전서를 받았습니다.')
        elif user and special:
            self.instance.key = special
            name = ACHIEVEMENTS[special].name
            if UserAchievement.objects.filter(user=user, key=special).exists():
                raise forms.ValidationError(f'{user.nickname}님은 이미 {name} 업적을 받았습니다.')
        return values


class AchievementKindFilter(admin.SimpleListFilter):
    title = '종류'
    parameter_name = 'kind'

    def lookups(self, request, model_admin):
        return [(TUTOR, '비전서'), ('contrib', '기여·기념'), (WIN, '캐릭터 숙련'), (MISSION, '캐릭터 달인'), (HUNT, '캐릭터 사냥꾼')]

    def queryset(self, request, queryset):
        value = self.value()
        if not value:
            return queryset
        if value == 'contrib':
            return queryset.filter(key__in=[item.key for item in ACHIEVEMENTS.values() if item.group == 'contrib'])
        return queryset.filter(key__startswith=f'{value}-')


class AchievementFilter(admin.SimpleListFilter):
    title = '업적'
    parameter_name = 'key'

    def lookups(self, request, model_admin):
        keys = list(UserAchievement.objects.order_by('key').values_list('key', flat=True).distinct())
        names = achievement_names(keys)
        return sorted(((key, names.get(key, key)) for key in keys), key=lambda choice: choice[1])

    def queryset(self, request, queryset):
        return queryset.filter(key=self.value()) if self.value() else queryset


def achievement_names(keys):
    return {row['key']: row['name'] for row in describe(keys, 'ko')}


class UserAchievementAdmin(LumenModelAdmin):
    """추가는 비전서를 주는 화면이다. 잘못 줬으면 그 줄을 지운다."""

    list_display = ('user', 'name', 'earned_at', 'seen_at')
    list_filter = (AchievementKindFilter, AchievementFilter)
    list_select_related = ('user',)
    search_fields = ('user__username', 'user__data__nickname')
    autocomplete_fields = ('user',)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs['form'] = GiveTomeForm
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        return ('user', 'character', 'special') if obj is None else ('user', 'key', 'seen_at')

    @admin.display(description='업적', ordering='key')
    def name(self, achievement):
        return self._names.get(achievement.key, achievement.key)

    def get_queryset(self, request):
        # 목록의 업적 이름. 줄마다 조회하지 않게 한 번에 읽어 둔다.
        queryset = super().get_queryset(request)
        self._names = achievement_names(list(queryset.order_by().values_list('key', flat=True).distinct()))
        return queryset


admin.site.register(UserAchievement, UserAchievementAdmin)

class TermTranslationAdmin(LumenModelAdmin):
    list_display = ('source', 'language', 'text', 'category')
    list_filter = ('language', 'category')
    search_fields = ('source', 'text', 'note')
    ordering = ('category', 'source', 'language')

admin.site.register(TermTranslation, TermTranslationAdmin)


class TranslationValueInline(LumenTabularInline):
    model = TranslationValue


class TranslationSourceAdmin(LumenModelAdmin):
    list_display = ('key', 'category', 'field_name', 'source_text', 'is_active')
    list_filter = ('category', 'is_active')
    search_fields = ('key', 'source_text', 'note', 'values__text')
    readonly_fields = ('content_type', 'object_id')
    inlines = [TranslationValueInline]
    ordering = ('category', 'key')


class TranslationValueAdmin(LumenModelAdmin):
    list_display = ('source', 'language', 'status', 'updated_at')
    list_filter = ('language', 'status', 'source__category')
    search_fields = ('source__key', 'source__source_text', 'text')
    autocomplete_fields = ('source',)


admin.site.register(TranslationSource, TranslationSourceAdmin)
admin.site.register(TranslationValue, TranslationValueAdmin)


class RulebookTranslationInline(LumenStackedInline):
    model = RulebookTranslation


@admin.register(Rulebook)
class RulebookAdmin(LumenModelAdmin):
    list_display = ('slug', 'kicker', 'sort_order', 'searchable', 'is_public', 'updated_on')
    list_editable = ('sort_order', 'is_public')
    search_fields = ('slug', 'translations__title', 'translations__summary')
    inlines = (RulebookTranslationInline,)


class RuleTranslationInline(LumenStackedInline):
    model = RuleTranslation
    formfield_overrides = {
        models.TextField: {'widget': SummernoteWidget},
    }


@admin.register(Rule)
class RuleAdmin(LumenModelAdmin):
    list_display = (
        'reference_name',
        'display_number',
        'rulebook',
        'parent',
        'priority',
        'show_in_toc',
        'is_public',
        'updated_at',
    )
    list_filter = ('rulebook', 'show_in_toc', 'is_public')
    list_editable = ('priority', 'show_in_toc', 'is_public')
    search_fields = (
        'reference_name',
        'reference_targets',
        'translations__title',
        'translations__content',
    )
    autocomplete_fields = ('rulebook', 'parent')
    readonly_fields = ('reference_aliases',)
    inlines = (RuleTranslationInline,)

    @admin.display(description='규칙 번호')
    def display_number(self, obj):
        return obj.full_number


class RuleVisualGuideTranslationInline(LumenStackedInline):
    model = RuleVisualGuideTranslation
    formfield_overrides = {
        models.TextField: {'widget': SummernoteWidget},
    }


@admin.register(RuleVisualGuide)
class RuleVisualGuideAdmin(LumenModelAdmin):
    list_display = ('display_title', 'rulebook', 'rule', 'style_key', 'priority', 'is_public', 'updated_at')
    list_editable = ('priority', 'is_public')
    list_filter = ('is_public', 'rulebook', 'style_key')
    search_fields = ('translations__title', 'translations__content', 'rule__reference_name')
    autocomplete_fields = ('rulebook', 'rule')
    inlines = (RuleVisualGuideTranslationInline,)

    @admin.display(description='비주얼 가이드')
    def display_title(self, obj):
        translation = obj.translations.filter(language='ko').first()
        return translation.title if translation else f'비주얼 가이드 {obj.pk}'
