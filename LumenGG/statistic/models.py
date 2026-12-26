from django.db import models
from deck.models import Deck

from django.contrib.auth.models import User

# Create your models here.
class Championship(models.Model):
    name = models.CharField(max_length=50)
    description = models.TextField()
    datetime = models.DateField(auto_created=True)
    decks = models.ManyToManyField(Deck, through="CSDeck")

    class Meta:
        verbose_name = '대회 기록'
        verbose_name_plural = '대회 기록'

    def __str__(self):
        return self.name

class CSDeck(models.Model):
    cs = models.ForeignKey(Championship, on_delete=models.CASCADE)
    deck = models.ForeignKey(Deck, on_delete=models.CASCADE, related_name='csdecks')
    place_num = models.SmallIntegerField(default=0, blank=True, null=True)
    user = models.CharField(max_length=30, default='', blank=True)
    user_model = models.ForeignKey(User, default=None, null=True, blank=True, on_delete=models.SET_NULL, related_name='css')

    class Meta:
        verbose_name = '대회 입상 덱'
        verbose_name_plural = '대회 입상 덱'

    def __str__(self):
        return self.cs.name + ' - ' + str(self.place_num) + ' - ' + self.deck.name