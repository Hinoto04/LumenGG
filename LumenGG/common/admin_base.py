"""관리자 화면 공통 바탕. 사이트의 ModelAdmin과 인라인은 여기 것을 쓴다.

- 비워 둘 수 있는 칸(NULL)은 화면에서도 비울 수 있다. 칸 옆의 "비우기" 단추는 ``data-nullable``을 보고 화면이 붙인다
  (``static/admin-theme/admin.js``).
- 거꾸로 DB가 비워 둘 수 없는 숫자·날짜·연결 칸은 모델에 ``blank=True``가 적혀 있어도 필수다(비우면 저장할 때 오류가 난다).
- JSON 칸을 비우고 저장하면 NULL 대신 그 칸의 기본값이 들어가고, ``{}``·``[]``도 값으로 받는다.
- 다른 표를 가리키는 칸은 검색해서 고른다. 전체 목록을 펼치면 카드·회원이 수천 줄이라 화면이 느리다.
- 칸 이름은 ``common.admin_labels``의 한국어 이름을 쓴다.
"""
from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import AdminTextareaWidget
from django.db import models
from django.utils.text import capfirst

from .admin_labels import field_labels


class AdminJSONFormField(forms.JSONField):
    """빈 JSON(``{}``·``[]``)을 값으로 받고, 비운 칸은 모델의 기본값으로 바꾼다."""

    empty_values = [None, '']

    def __init__(self, *args, empty_default=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.empty_default = empty_default

    def clean(self, value):
        value = super().clean(value)
        return self.empty_default() if value is None and self.empty_default else value


def _widget_attrs(formfield):
    """연결 칸은 추가·수정 단추가 붙은 겉 위젯 안에 진짜 위젯이 있다."""
    return getattr(formfield.widget, 'widget', formfield.widget).attrs


class LumenAdminMixin:
    """``ModelAdmin``과 인라인이 함께 쓰는 칸 규칙."""

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if isinstance(db_field, models.JSONField):
            kwargs.setdefault('form_class', AdminJSONFormField)
            kwargs.setdefault('widget', AdminTextareaWidget({'class': 'vLargeTextField la-json', 'spellcheck': 'false'}))
            if not db_field.null:
                has_default = db_field.has_default()
                kwargs.setdefault('empty_default', db_field.get_default if has_default else None)
                kwargs.setdefault('required', not has_default)
        elif not db_field.null and not db_field.empty_strings_allowed and not db_field.many_to_many and not isinstance(db_field, models.BooleanField):
            kwargs.setdefault('required', True)
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if formfield is not None and db_field.null and not formfield.required:
            _widget_attrs(formfield)['data-nullable'] = 'true'
        return formfield

    def get_autocomplete_fields(self, request):
        """따로 정하지 않은 연결 칸도, 상대 모델이 검색을 지원하면 검색해서 고르게 한다."""
        chosen = list(super().get_autocomplete_fields(request))
        skip = {*chosen, *self.raw_id_fields, *self.radio_fields, *self.filter_horizontal, *self.filter_vertical}
        for field in self.model._meta.get_fields():
            if field.auto_created or field.name in skip or not (field.many_to_one or field.one_to_one or field.many_to_many):
                continue
            related = self.admin_site._registry.get(field.related_model)
            if related and related.get_search_fields(request) and related.has_view_permission(request):
                chosen.append(field.name)
        return chosen


class LumenModelAdmin(LumenAdminMixin, admin.ModelAdmin):
    list_per_page = 50
    # 검색 결과 옆의 전체 건수. 큰 표에서 매번 다 세지 않는다.
    show_full_result_count = False

    def get_form(self, request, obj=None, change=False, **kwargs):
        # 양식이 직접 정한 이름이 먼저다.
        own = getattr(getattr(kwargs.get('form', self.form), '_meta', None), 'labels', None)
        kwargs.setdefault('labels', {**field_labels(self.model), **(own or {})})
        return super().get_form(request, obj, change=change, **kwargs)

    def changelist_view(self, request, extra_context=None):
        # "변경할 카드 선택" 대신 무엇의 목록인지만 적는다.
        title = capfirst(self.opts.verbose_name_plural)
        return super().changelist_view(request, {'title': title, **(extra_context or {})})

    def get_changelist_instance(self, request):
        changelist = super().get_changelist_instance(request)
        labels = field_labels(self.model)
        changelist.column_labels = labels
        for spec in changelist.filter_specs:
            title = labels.get(getattr(spec, 'field_path', None))
            if title:
                spec.title = title
        return changelist


class _LumenInlineMixin(LumenAdminMixin):
    extra = 0

    def get_formset(self, request, obj=None, **kwargs):
        kwargs.setdefault('labels', field_labels(self.model))
        return super().get_formset(request, obj, **kwargs)


class LumenTabularInline(_LumenInlineMixin, admin.TabularInline):
    pass


class LumenStackedInline(_LumenInlineMixin, admin.StackedInline):
    pass
