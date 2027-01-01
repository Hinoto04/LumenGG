"""지난 대회에 묶여 수정할 수 없는 덱을 대회용 복사본으로 바꾸고 원본의 잠금을 푼다.

제출할 때 복사본을 만들기 전(c0751da)에는 낸 덱 자체가 잠겼다. 이 명령은 시작했거나 끝난 대회의 제출 덱과
통계의 대회 입상 덱(``statistic.CSDeck``)마다 잠긴 복사본을 만들어 기록을 그쪽으로 옮긴다.

- 복사본은 원본의 작성일을 물려받아 덱 목록의 최신순 앞으로 나오지 않는다. 끝난 대회면 공개 범위도 그대로다.
- 제출 기록의 스냅숏과 제출 시각은 건드리지 않는다. 삭제한 덱은 그대로 둔다.
- 기록 없이 잠금 표시만 남은 덱은 복사하지 않고 잠금만 푼다.
- 다시 실행해도 이미 바꾼 기록은 건너뛴다. 기본은 미리보기이고 ``--apply``를 줘야 저장한다.
"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.db import transaction

from deck.models import Deck
from statistic.models import CSDeck
from tournament.models import Tournament, TournamentDeckSubmission, TournamentParticipant
from tournament.services import copy_deck_for_tournament_submission

STARTED = (Tournament.STATUS_RUNNING, Tournament.STATUS_FINISHED)


def _locked_copy(deck, user, tournament, *, finished):
    copied = copy_deck_for_tournament_submission(deck, user, tournament)
    changes = {'locked': True, 'created': deck.created}
    if finished and deck.author_id == user.pk:
        changes.update(visibility=deck.visibility, private=deck.private)
    Deck.objects.filter(pk=copied.pk).update(**changes)
    return copied


class Command(BaseCommand):
    help = '지난 대회에 묶여 잠긴 덱을 대회용 복사본으로 바꾸고 원본의 잠금을 푼다(기본은 미리보기).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='실제로 저장한다.')

    def handle(self, *args, apply, **options):
        with transaction.atomic():
            self._convert()
            if not apply:
                transaction.set_rollback(True)
        self.stdout.write('저장했습니다.' if apply else '미리보기입니다. 아무것도 저장하지 않았습니다.')

    def _convert(self):
        originals, skipped, copies = set(), 0, 0
        submissions = TournamentDeckSubmission.objects.filter(
            participant__tournament__status__in=STARTED, participant__ai_deck__isnull=True,
        ).select_related('deck__author', 'deck__character', 'participant__user', 'participant__tournament').order_by('pk')
        for submission in submissions:
            deck, participant = submission.deck, submission.participant
            if submission.is_copy or deck.tournament_copy:
                continue
            if deck.deleted:
                skipped += 1
                self.stdout.write(f'건너뜀(삭제한 덱) 제출 {submission.pk}: #{deck.pk} {deck.name}')
                continue
            tournament = participant.tournament
            copied = _locked_copy(deck, participant.user, tournament, finished=tournament.status == Tournament.STATUS_FINISHED)
            # save()는 제출 시각을 바꾸고 빈 스냅숏을 새로 만들므로 번호만 바꾼다.
            TournamentDeckSubmission.objects.filter(pk=submission.pk).update(deck=copied, source_deck=deck)
            TournamentParticipant.objects.filter(pk=participant.pk, deck=deck).update(deck=copied)
            originals.add(deck.pk)
            copies += 1
            self.stdout.write(f'제출 {submission.pk}: #{deck.pk} → #{copied.pk} {copied.name}')

        # 한 대회에 같은 덱이 여러 번 올라 있으면 복사본 하나를 함께 쓴다.
        placed = {}
        for record in CSDeck.objects.select_related('deck__author', 'deck__character', 'cs').order_by('pk'):
            deck = record.deck
            if deck.tournament_copy:
                continue
            if deck.deleted:
                skipped += 1
                self.stdout.write(f'건너뜀(삭제한 덱) 입상 {record.pk}: #{deck.pk} {deck.name}')
                continue
            copied = placed.get((record.cs_id, deck.pk))
            if copied is None:
                label = SimpleNamespace(name=record.cs.name, tag_list=[])
                copied = placed[record.cs_id, deck.pk] = _locked_copy(deck, deck.author, label, finished=True)
                copies += 1
            CSDeck.objects.filter(pk=record.pk).update(deck=copied)
            originals.add(deck.pk)
            self.stdout.write(f'입상 {record.pk}: #{deck.pk} → #{copied.pk} {copied.name}')

        flagged = Deck.objects.filter(locked=True, tournament_copy=False).exclude(
            pk__in=CSDeck.objects.values('deck_id'),
        ).exclude(
            pk__in=TournamentDeckSubmission.objects.filter(
                participant__tournament__status__in=STARTED, participant__ai_deck__isnull=True,
            ).values('deck_id'),
        )
        leftover = list(flagged.exclude(pk__in=originals).values_list('pk', 'name'))
        for pk, name in leftover:
            self.stdout.write(f'잠금만 풂: #{pk} {name}')
        flagged.update(locked=False)
        self.stdout.write(
            f'복사본 {copies}개, 수정할 수 있게 된 원본 {len(originals) + len(leftover)}개'
            f'(기록 없이 잠겨 있던 덱 {len(leftover)}개 포함), 건너뛴 기록 {skipped}개',
        )
