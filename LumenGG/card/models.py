from django.db import models
from django.contrib.auth.models import User
from django.db.models import Avg
from django.utils import timezone


def default_effect_definition():
    """Return the explicit no-op definition used by the automatic simulator."""
    return {
        'schema_version': 1,
        'reviewed': False,
        'abilities': [],
    }

# Create your models here.
class Character(models.Model):
    name = models.CharField(max_length=100) #캐릭터명
    localization_key = models.CharField(max_length=50, blank=True, null=True, unique=True)
    description = models.TextField() #캐릭터 설명
    group = models.CharField(max_length=100) #캐릭터 소속 (루멘콘덴서, 뉴트럴 등)
    datas = models.JSONField(blank=True) #상세 페이지에서만 불러올 데이터
    img = models.URLField() #이미지 URL
    sd_img = models.URLField(default='', blank=True, null=True)
    icon_img = models.URLField(default='', blank=True, null=True)
    body_img = models.URLField(default='', blank=True, null=True)
    color = models.CharField(max_length=12, default="#ffffff")
    pack = models.ForeignKey('collection.Pack', on_delete=models.SET_NULL, null=True, blank=True, default=None)

    class Meta:
        verbose_name = '캐릭터'
        verbose_name_plural = '캐릭터'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.localization_key = self.localization_key or None
        super().save(*args, **kwargs)

class CharacterComment(models.Model):
    character = models.ForeignKey(Character, on_delete=models.CASCADE)
    author = models.ForeignKey(User, on_delete=models.DO_NOTHING)
    comment = models.TextField(blank=True)
    power = models.SmallIntegerField(default = None, null=True, blank=True)
    combo = models.SmallIntegerField(default = None, null=True, blank=True)
    reversal = models.SmallIntegerField(default = None, null=True, blank=True)
    safety = models.SmallIntegerField(default = None, null=True, blank=True)
    tempo = models.SmallIntegerField(default = None, null=True, blank=True)
    created = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '캐릭터 평가'
        verbose_name_plural = '캐릭터 평가'

    def __str__(self):
        return f"{self.author.username} → {self.character.name} : {self.power} {self.combo} {self.reversal} {self.safety} {self.tempo}"

class Card(models.Model):
    name = models.CharField(max_length=100, blank=True) #카드명
    ruby = models.CharField(blank=True, max_length=100) #카드 루비(읽는 법)
    frame = models.SmallIntegerField(null=True, blank=True) #속도
    damage = models.IntegerField(null=True, blank=True) #대미지
    pos = models.CharField(max_length=3, null=True, blank=True) #판정 (상단, 중단, 하단)
    body = models.CharField(default='', max_length=10, null=True, blank=True) #부위 (손, 발)
    text = models.TextField(blank=True) #카드 효과
    detail_text = models.TextField(blank=True, default='') #보충 설명
    hit = models.CharField(default=0, max_length=4, null=True, blank=True) #히트 시 프레임
    guard = models.CharField(default=0, max_length=4, null=True, blank=True) #가드 시
    counter = models.CharField(default=0, max_length=4, null=True, blank=True) #카운터 시
    special = models.CharField(null=True, blank=True, max_length=20) #특수판정
    g_top = models.CharField(null=True, blank=True, max_length=5) #상단방어
    g_mid = models.CharField(null=True, blank=True, max_length=5) #중단방어
    g_bot = models.CharField(null=True, blank=True, max_length=5) #하단방어
    type = models.CharField(default="공격", max_length=10, blank=True) #카드 종류 (공격, 수비, 특수 기술, 패시브)
    ultimate = models.BooleanField(default=False) #얼티밋 여부
    code = models.CharField(max_length=25, blank=True, null=True, unique=True) #카드 일련번호 (UNC-AT-000)
    character = models.ForeignKey(Character, on_delete=models.PROTECT, related_name='cards', blank=True) #캐릭터
    img = models.URLField(blank=True) #이미지 URL
    img_mid = models.URLField(blank=True, default='') #이미지 URL (중간 사이즈)
    img_sm = models.URLField(blank=True, default='') #이미지 URL (작은 사이즈)
    hiddenKeyword = models.CharField(blank=True, default='', max_length=255) #이 카드를 찾기 위한 키워드
    keyword = models.CharField(blank=True, default='', max_length=255) #이 카드를 찾기 위한 키워드
    search = models.CharField(blank=True, default='', max_length=255) #이 카드가 찾는 관련 카드 키워드
    effect_definition = models.JSONField(default=default_effect_definition, blank=True)
    trait_config = models.JSONField(default=dict, blank=True)
    effect_revision = models.PositiveIntegerField(default=1)
    effect_updated_at = models.DateTimeField(default=timezone.now)
    
    def __str__(self):
        return f'{self.code or ""} / {self.name}'

    def save(self, *args, **kwargs):
        self.code = self.code or None
        update_fields = kwargs.get('update_fields')
        tracks_effect = update_fields is None or 'effect_definition' in update_fields
        if self.pk and tracks_effect:
            previous = type(self).objects.filter(pk=self.pk).values('effect_definition', 'effect_revision').first()
            if previous and previous['effect_definition'] != self.effect_definition:
                self.effect_revision = int(previous['effect_revision'] or 0) + 1
                self.effect_updated_at = timezone.now()
                if update_fields is not None:
                    kwargs['update_fields'] = set(update_fields) | {'effect_definition', 'effect_revision', 'effect_updated_at'}
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = '카드'
        verbose_name_plural = '카드'
        permissions = [
            ("tag_update", "태그 수정")
        ]
    
    @property
    def score(self):
        return self.comments.aggregate(avg_score=Avg('score'))['avg_score']

class CharacterTranslation(models.Model):
    LANGUAGE_CHOICES = [
        ('en', 'English'),
        ('ja', '日本語'),
    ]

    character = models.ForeignKey(Character, on_delete=models.CASCADE, related_name='translations')
    language = models.CharField(max_length=5, choices=LANGUAGE_CHOICES)
    name = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    group = models.CharField(max_length=100, blank=True)
    datas = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = '캐릭터 번역'
        verbose_name_plural = '캐릭터 번역'
        constraints = [
            models.UniqueConstraint(fields=['character', 'language'], name='unique_character_translation_language'),
        ]

    def __str__(self):
        return f'{self.character.name} / {self.language}'

class CardTranslation(models.Model):
    LANGUAGE_CHOICES = [
        ('en', 'English'),
        ('ja', '日本語'),
    ]

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name='translations')
    language = models.CharField(max_length=5, choices=LANGUAGE_CHOICES)
    name = models.CharField(max_length=100, blank=True)
    ruby = models.CharField(blank=True, max_length=100)
    text = models.TextField(blank=True)
    detail_text = models.TextField(blank=True)
    keyword = models.CharField(blank=True, default='', max_length=255)
    hiddenKeyword = models.CharField(blank=True, default='', max_length=255)
    search = models.CharField(blank=True, default='', max_length=255)

    class Meta:
        verbose_name = '카드 번역'
        verbose_name_plural = '카드 번역'
        constraints = [
            models.UniqueConstraint(fields=['card', 'language'], name='unique_card_translation_language'),
        ]

    def __str__(self):
        return f'{self.card.code} / {self.language}'

class Tag(models.Model):
    name = models.CharField(max_length=20) #태그명
    description = models.TextField() #태그 설명

class CardComment(models.Model):
    score = models.SmallIntegerField(default = 5)
    comment = models.CharField(max_length=200, default='', blank=True)
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name='card_comments')
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name='comments')
    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '카드 평가'
        verbose_name_plural = '카드 평가'

    def __str__(self):
        return f"{self.author} -> {self.card.name} : {self.score}, {self.comment}"
