"""대회가 움직이면 앱 알림을 보낸다. 웹·앱·계산기·시뮬레이터·관리자 화면 어디서 바꿔도 여기를 지난다."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from tournament.models import Tournament, TournamentMatch, TournamentRound

from .push import schedule


@receiver(post_save, sender=Tournament)
def push_tournament_change(sender, instance, **kwargs):
    if instance.status != Tournament.STATUS_REGISTRATION:
        schedule(instance.pk, urgent=instance.status == Tournament.STATUS_FINISHED)


@receiver(post_save, sender=TournamentRound)
def push_round_change(sender, instance, **kwargs):
    schedule(instance.tournament_id, urgent=True)


@receiver(post_save, sender=TournamentMatch)
def push_match_change(sender, instance, created, **kwargs):
    # 라운드를 만들 때의 매치는 라운드 저장이 함께 알린다.
    if not created:
        schedule(instance.round.tournament_id)
