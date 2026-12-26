from django.db import models
from card.models import Card, Character
from django.contrib.auth.models import User
from django.utils import timezone
import datetime

# Create your models here.
class Pack(models.Model):
    name = models.CharField(max_length=100, default='')
    code = models.CharField(max_length=20, default='')
    released = models.DateField(null=True, blank=True, default=datetime.date(2024,2,20))

    class Meta:
        verbose_name = '팩'
        verbose_name_plural = '팩'

    def __str__(self):
        return self.code + ' - ' + self.name

class PackTranslation(models.Model):
    LANGUAGE_CHOICES = [
        ('en', 'English'),
        ('ja', '日本語'),
    ]

    pack = models.ForeignKey(Pack, on_delete=models.CASCADE, related_name='translations')
    language = models.CharField(max_length=5, choices=LANGUAGE_CHOICES)
    name = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name = '팩 번역'
        verbose_name_plural = '팩 번역'
        constraints = [
            models.UniqueConstraint(fields=['pack', 'language'], name='unique_pack_translation_language'),
        ]

    def __str__(self):
        return f'{self.pack.code} / {self.language}'

class CollectionCard(models.Model):
    ITEM_TYPE_CARD = 'card'
    ITEM_TYPE_SKIN = 'skin'
    ITEM_TYPE_TOKEN = 'token'
    ITEM_TYPE_OTHER = 'other'
    ITEM_TYPE_CHOICES = [
        (ITEM_TYPE_CARD, '카드'),
        (ITEM_TYPE_SKIN, '스킨'),
        (ITEM_TYPE_TOKEN, '토큰'),
        (ITEM_TYPE_OTHER, '기타'),
    ]

    card = models.ForeignKey(Card, null=True, blank=True, on_delete=models.DO_NOTHING, related_name='collection_card')
    character = models.ForeignKey(
        Character,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='collection_cards',
    )
    item_type = models.CharField(max_length=12, choices=ITEM_TYPE_CHOICES, default=ITEM_TYPE_CARD)
    rare = models.CharField(max_length=10, default='')
    code = models.CharField(max_length=20, default='')
    image = models.URLField(blank=True)
    img_sm = models.URLField(blank=True, default='')
    name = models.CharField(max_length=50, default='', blank=True)
    pack = models.ForeignKey(Pack, null=True, blank=True, on_delete=models.DO_NOTHING, related_name='collection_card')

    class Meta:
        verbose_name = '수집 카드'
        verbose_name_plural = '수집 카드'

    def __str__(self):
        return self.code + ' - ' + self.name + ' - ' + self.rare
    
    @property
    def isReleased(self):
        # 팩이나 발매일이 없는 카드는 발매일을 모르는 것이라 미발매로 본다.
        released = self.pack.released if self.pack else None
        return released is not None and timezone.now().date() >= released

# 사용자가 카드마다 붙이는 하트 분류. 0은 분류 없음, 1~5가 하트 색이다.
COLLECTION_CATEGORY_COUNT = 5
COLLECTION_CATEGORY_CHOICES = [(0, '분류 없음')] + [(n, f'분류 {n}') for n in range(1, COLLECTION_CATEGORY_COUNT + 1)]


class Collected(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='collection')
    card = models.ForeignKey(CollectionCard, on_delete=models.CASCADE, related_name='collected')
    amount = models.SmallIntegerField(default=0)
    category = models.PositiveSmallIntegerField(default=0, choices=COLLECTION_CATEGORY_CHOICES)

    class Meta:
        verbose_name = '수집 기록'
        verbose_name_plural = '수집 기록'
        constraints = [models.UniqueConstraint(fields=['user', 'card'], name='collection_user_card_unique')]

    def __str__(self):
        return self.user.username + ' <- ' + self.card.name + '-' + self.card.rare


class CollectedDuplicateArchive(models.Model):
    """Preserve every legacy row before deduplicating ownership quantities."""
    original_id = models.BigIntegerField()
    user_id_value = models.BigIntegerField()
    card_id_value = models.BigIntegerField()
    amount = models.SmallIntegerField()
