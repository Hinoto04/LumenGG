from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.db import transaction
from django_summernote.widgets import SummernoteWidget

from .models import (
    Rule,
    Rulebook,
    RulebookTranslation,
    RuleTranslation,
    RuleVisualGuide,
    RuleVisualGuideTranslation,
    UserData,
)
from .rulebooks import ordered_rule_tree
from .nicknames import NicknameError, check_username, clean_nickname, set_nickname

class LoginForm(forms.Form):
    username = forms.CharField(label="아이디", max_length=150)
    password = forms.CharField(label="비밀번호", widget=forms.PasswordInput)
    
    def clean(self):
        cleaned_data = super().clean()
        username = cleaned_data.get("username")
        password = cleaned_data.get("password")
        
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            self.add_error('username', '존재하지 않는 아이디입니다.')
            return cleaned_data
        else:
            if not user.check_password(password):
                self.add_error('password', '비밀번호가 틀렸습니다.')
        
        return cleaned_data

class UserForm(UserCreationForm):
    email = forms.EmailField(label="이메일")
    # 비워 두면 아이디로 표시한다. 길이도 clean_nickname이 확인한다(아이디와 같은 긴 이름은 괜찮다).
    nickname = forms.CharField(label="닉네임", required=False)
    
    class Meta:
        model = User
        fields = ("username", "password1", "password2", "email")

    def clean_username(self):
        username = super().clean_username()
        try:
            if username:
                check_username(username)
        except NicknameError as exc:
            raise forms.ValidationError(str(exc)) from None
        return username

    def clean(self):
        cleaned_data = super().clean()
        try:
            clean_nickname(cleaned_data.get('nickname'), username=cleaned_data.get('username') or '')
        except NicknameError as exc:
            self.add_error('nickname', str(exc))
        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit)
        if commit and self.cleaned_data.get('nickname'):
            set_nickname(user, self.cleaned_data['nickname'])
        return user

class UserDataForm(forms.ModelForm):
    class Meta:
        model = UserData
        fields = ("character", )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 비우는 것은 관리자 화면에서만 한다. 마이페이지에서는 캐릭터를 골라야 저장된다.
        self.fields['character'].required = True


class RuleParentChoiceField(forms.ModelChoiceField):
    def __init__(self, *args, **kwargs):
        self._label_map = {}
        super().__init__(*args, **kwargs)

    def set_label_map(self, label_map):
        self._label_map = label_map

    def label_from_instance(self, obj):
        if obj.pk in self._label_map:
            return self._label_map[obj.pk]
        translation = next(
            (item for item in obj.translations.all() if item.language == 'ko'),
            None,
        )
        title = translation.title if translation else obj.reference_name
        number = obj.full_number
        return f'{number} {title}'.strip()


class RuleForm(forms.ModelForm):
    parent = RuleParentChoiceField(
        queryset=Rule.objects.none(),
        required=False,
        label='상위 규칙',
        empty_label='최상위 규칙',
    )

    class Meta:
        model = Rule
        fields = (
            'rulebook',
            'parent',
            'reference_name',
            'number_label',
            'show_number',
            'reference_targets',
            'priority',
            'show_in_toc',
            'is_public',
        )
        labels = {
            'rulebook': '룰북',
            'reference_name': '참조명',
            'number_label': '사용자 지정 번호',
            'show_number': '번호 표시',
            'reference_targets': '참조 규칙',
            'priority': '우선순위',
            'show_in_toc': '목차에 표시',
            'is_public': '공개',
        }
        widgets = {
            'reference_name': forms.TextInput(attrs={'placeholder': '예: damage-resolution'}),
            'number_label': forms.TextInput(attrs={'placeholder': '비우면 자동 번호 (예: 0, T)'}),
            'reference_targets': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': '["rule-processing-unit", "rule-priority"]',
                'data-ref-targets-input': '1',
            }),
            'priority': forms.NumberInput(attrs={'min': 0, 'step': 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        rulebook_id = self.data.get('rulebook') or self.initial.get('rulebook')
        if hasattr(rulebook_id, 'pk'):
            rulebook_id = rulebook_id.pk
        if not rulebook_id and self.instance and self.instance.pk:
            rulebook_id = self.instance.rulebook_id

        parent_queryset = Rule.objects.none()
        if rulebook_id:
            all_book_rules = list(
                Rule.objects
                .filter(rulebook_id=rulebook_id)
                .prefetch_related('translations')
                .select_related('parent')
            )
            tree_rows = ordered_rule_tree(all_book_rules)
            excluded_ids = set()
            if self.instance and self.instance.pk:
                excluded_ids.add(self.instance.pk)
                pending_ids = [self.instance.pk]
                children_by_parent = {}
                for item in all_book_rules:
                    children_by_parent.setdefault(item.parent_id, []).append(item.pk)
                while pending_ids:
                    next_ids = []
                    for pid in pending_ids:
                        for cid in children_by_parent.get(pid, []):
                            if cid not in excluded_ids:
                                excluded_ids.add(cid)
                                next_ids.append(cid)
                    pending_ids = next_ids

            label_map = {}
            ordered_choices = [('', self.fields['parent'].empty_label)]
            for row in tree_rows:
                item = row['rule']
                if item.pk in excluded_ids:
                    continue
                korean = next(
                    (t for t in item.translations.all() if t.language == 'ko'),
                    None,
                )
                title = korean.title if korean else item.reference_name
                indent = '　' * min(row['depth'], 4)
                prefix = f'{row["number"]} ' if row['number'] else ''
                label = f'{indent}{prefix}{title}'.strip()
                label_map[item.pk] = label
                ordered_choices.append((item.pk, label))

            self.fields['parent'].set_label_map(label_map)
            parent_queryset = (
                Rule.objects
                .filter(rulebook_id=rulebook_id)
                .exclude(pk__in=excluded_ids)
                .prefetch_related('translations')
            )
            self.fields['parent'].queryset = parent_queryset
            self.fields['parent'].choices = ordered_choices
        else:
            self.fields['parent'].queryset = parent_queryset

    def clean_reference_targets(self):
        references = self.cleaned_data.get('reference_targets') or []
        if not isinstance(references, list):
            raise forms.ValidationError('참조 규칙은 JSON 문자열 배열이어야 합니다.')

        rules = Rule.objects.values_list(
            'pk', 'reference_name', 'reference_aliases'
        )
        aliases = {
            key: (rule_id, reference_name)
            for rule_id, reference_name, old_references in rules
            for key in [reference_name, *(old_references or [])]
            if key
        }
        normalized = []
        missing = []
        for reference in references:
            if not isinstance(reference, str) or not reference.strip():
                raise forms.ValidationError('각 참조 규칙은 비어 있지 않은 문자열이어야 합니다.')
            reference = reference.strip()
            target = aliases.get(reference)
            if target is None:
                missing.append(reference)
                continue
            target_id, canonical = target
            if self.instance.pk and target_id == self.instance.pk:
                raise forms.ValidationError('규칙 자신을 참조 규칙으로 지정할 수 없습니다.')
            if canonical not in normalized:
                normalized.append(canonical)
        if missing:
            raise forms.ValidationError(
                f'존재하지 않는 참조 키: {", ".join(missing)}'
            )
        return normalized

    def clean(self):
        cleaned_data = super().clean()
        rulebook = cleaned_data.get('rulebook')
        if (
            self.instance
            and self.instance.pk
            and rulebook
            and rulebook.pk != self.instance.rulebook_id
            and self.instance.children.exists()
        ):
            self.add_error('rulebook', '하위 규칙이 있는 규칙은 다른 룰북으로 직접 이동할 수 없습니다.')
        return cleaned_data


class RuleTranslationForm(forms.ModelForm):
    class Meta:
        model = RuleTranslation
        fields = ('title', 'plain_summary', 'content')
        labels = {
            'title': '규칙 제목',
            'plain_summary': '쉽게 말하면 (선택)',
            'content': '규칙 본문 (공식 문구)',
        }
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': '규칙 제목'}),
            'plain_summary': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': '일반 유저를 위한 1~2문장 쉬운 설명 (공식 본문 위에 따로 표시됩니다)',
            }),
            'content': SummernoteWidget(attrs={
                'summernote': {
                    'width': '100%',
                    'height': '360px',
                },
            }),
        }

    def __init__(self, *args, language='ko', **kwargs):
        self.language = language
        super().__init__(*args, **kwargs)
        self.fields['title'].required = language == 'ko'

    def save_for_rule(self, rule):
        instance = self.save(commit=False)
        instance.rule = rule
        instance.language = self.language
        if not instance.title and not instance.plain_summary and not instance.content and self.language != 'ko':
            if instance.pk:
                instance.delete()
            return None
        instance.save()
        return instance


class RulebookMetaForm(forms.ModelForm):
    class Meta:
        model = Rulebook
        fields = ('kicker', 'version', 'updated_on', 'searchable', 'is_public')
        labels = {
            'kicker': '영문 분류 라벨',
            'version': '버전',
            'updated_on': '갱신일',
            'searchable': '본문 검색 사용',
            'is_public': '공개',
        }
        widgets = {
            'updated_on': forms.DateInput(attrs={'type': 'date'}),
        }


class RulebookTranslationForm(forms.ModelForm):
    class Meta:
        model = RulebookTranslation
        fields = ('title', 'short_title', 'summary')
        labels = {
            'title': '룰북 제목',
            'short_title': '짧은 제목',
            'summary': '한 줄 소개',
        }
        widgets = {
            'summary': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, language='ko', **kwargs):
        self.language = language
        super().__init__(*args, **kwargs)
        self.fields['title'].required = language == 'ko'

    def save_for_book(self, book):
        instance = self.save(commit=False)
        instance.rulebook = book
        instance.language = self.language
        if not instance.title and not instance.short_title and not instance.summary and self.language != 'ko':
            if instance.pk:
                instance.delete()
            return None
        instance.save()
        return instance


class RuleVisualGuideForm(forms.ModelForm):
    class Meta:
        model = RuleVisualGuide
        fields = ('priority', 'style_key', 'is_public', 'css', 'javascript')
        labels = {
            'priority': '우선순위',
            'style_key': '스타일 식별자',
            'is_public': '공개',
            'css': '이 가이드의 추가 CSS',
            'javascript': '이 가이드의 추가 JavaScript',
        }
        widgets = {
            'priority': forms.NumberInput(attrs={'min': 0, 'step': 1}),
            'style_key': forms.TextInput(attrs={'placeholder': '예: field, cards, phases'}),
            'css': forms.Textarea(attrs={
                'class': 'v2-rule-code-editor',
                'rows': 10,
                'spellcheck': 'false',
                'placeholder': '.my-visual { ... }',
            }),
            'javascript': forms.Textarea(attrs={
                'class': 'v2-rule-code-editor',
                'rows': 14,
                'spellcheck': 'false',
                'placeholder': 'document.querySelector(...);',
            }),
        }


class RuleVisualGuideTranslationForm(forms.ModelForm):
    class Meta:
        model = RuleVisualGuideTranslation
        fields = ('title', 'content')
        labels = {
            'title': '전환 버튼 이름',
            'content': '비주얼 가이드 HTML',
        }
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': '예: 플레이어 보드'}),
            'content': SummernoteWidget(attrs={
                'summernote': {
                    'width': '100%',
                    'height': '420px',
                },
            }),
        }

    def __init__(self, *args, language='ko', **kwargs):
        self.language = language
        super().__init__(*args, **kwargs)
        self.fields['title'].required = language == 'ko'

    def save_for_guide(self, guide):
        instance = self.save(commit=False)
        instance.guide = guide
        instance.language = self.language
        if not instance.title and not instance.content and self.language != 'ko':
            if instance.pk:
                instance.delete()
            return None
        instance.save()
        return instance


class RulebookVisualAssetsForm(forms.ModelForm):
    class Meta:
        model = Rulebook
        fields = ('visual_css', 'visual_javascript')
        labels = {
            'visual_css': '공통 CSS',
            'visual_javascript': '공통 JavaScript',
        }
        widgets = {
            'visual_css': forms.Textarea(attrs={
                'class': 'v2-rule-code-editor',
                'rows': 24,
                'spellcheck': 'false',
            }),
            'visual_javascript': forms.Textarea(attrs={
                'class': 'v2-rule-code-editor',
                'rows': 24,
                'spellcheck': 'false',
            }),
        }
