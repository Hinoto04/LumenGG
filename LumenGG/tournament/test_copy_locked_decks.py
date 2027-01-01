"""지난 대회의 잠긴 덱을 복사본으로 바꾸는 명령(copy_locked_tournament_decks)."""
from datetime import date, timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from card.models import Card, Character
from common.achievements import PlayerStats
from deck.models import CardInDeck, Deck
from deck.services import is_deck_locked_by_tournament
from statistic.models import CSDeck, Championship

from .models import Tournament, TournamentDeckSubmission, TournamentParticipant


class CopyLockedDecksTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('alice')
        self.character = Character.objects.create(name='A', description='', group='', datas={}, img='')
        self.card = Card.objects.create(name='기술', character=self.character, type='공격', img='')
        self.made = timezone.now() - timedelta(days=90)
        self.tournament = Tournament.objects.create(name='지난 대회', organizer=self.user, status='finished')

    def deck(self, name, **values):
        deck = Deck.objects.create(name=name, author=self.user, character=self.character, locked=True, **values)
        CardInDeck.objects.create(deck=deck, card=self.card, count=7, hand=2)
        Deck.objects.filter(pk=deck.pk).update(created=self.made)
        deck.refresh_from_db()
        return deck

    def run_command(self, *args):
        out = StringIO()
        call_command('copy_locked_tournament_decks', *args, stdout=out)
        return out.getvalue()

    def test_preview_changes_nothing(self):
        deck = self.deck('제출 덱')
        participant = TournamentParticipant.objects.create(tournament=self.tournament, user=self.user, deck=deck)
        TournamentDeckSubmission.objects.create(participant=participant, deck=deck)
        self.assertIn('복사본 1개', self.run_command())
        self.assertEqual(Deck.objects.count(), 1)
        self.assertTrue(is_deck_locked_by_tournament(Deck.objects.get()))

    def test_submitted_deck_moves_to_a_locked_copy(self):
        deck = self.deck('제출 덱', visibility='private')
        participant = TournamentParticipant.objects.create(tournament=self.tournament, user=self.user, deck=deck)
        submission = TournamentDeckSubmission.objects.create(participant=participant, deck=deck)
        before = (submission.snapshot, submission.submitted_at)
        self.run_command('--apply')
        submission.refresh_from_db()
        participant.refresh_from_db()
        copied = submission.deck
        self.assertEqual((submission.source_deck, participant.deck), (deck, copied))
        self.assertEqual((submission.snapshot, submission.submitted_at), before)
        self.assertEqual((copied.name, copied.created, copied.visibility, copied.tournament_copy), ('[지난 대회] 제출 덱', self.made, 'private', True))
        self.assertIn('지난 대회', copied.tags)
        self.assertEqual((copied.cids.get().count, copied.cids.get().hand), (7, 2))
        deck.refresh_from_db()
        self.assertFalse(is_deck_locked_by_tournament(deck))
        self.assertTrue(is_deck_locked_by_tournament(copied))
        # 복사본은 작성한 덱 수에 넣지 않는다. 다시 실행하면 할 일이 없다.
        self.assertEqual(PlayerStats(self.user).decks, 1)
        self.assertIn('복사본 0개', self.run_command('--apply'))
        self.assertEqual(Deck.objects.count(), 2)

    def test_placed_deck_gets_one_copy_per_championship(self):
        deck = self.deck('입상 덱')
        spring, autumn = [Championship.objects.create(name=name, description='', datetime=date(2025, 1, 1)) for name in ('봄', '가을')]
        records = [CSDeck.objects.create(cs=cs, deck=deck, place_num=n) for n, cs in enumerate((spring, spring, autumn), start=1)]
        self.run_command('--apply')
        used = [CSDeck.objects.get(pk=record.pk).deck for record in records]
        self.assertEqual(used[0], used[1])
        self.assertEqual([used[0].name, used[2].name], ['[봄] 입상 덱', '[가을] 입상 덱'])
        self.assertEqual({copied.visibility for copied in used}, {'public'})
        self.assertFalse(is_deck_locked_by_tournament(Deck.objects.get(pk=deck.pk)))
        self.assertTrue(all(is_deck_locked_by_tournament(copied) for copied in used))

    def test_deleted_deck_is_kept_and_leftover_lock_is_released(self):
        deleted, leftover = self.deck('삭제한 덱', deleted=True), self.deck('표시만 남은 덱')
        cs = Championship.objects.create(name='봄', description='', datetime=date(2025, 1, 1))
        record = CSDeck.objects.create(cs=cs, deck=deleted)
        self.run_command('--apply')
        record.refresh_from_db()
        self.assertEqual(record.deck, deleted)
        self.assertFalse(Deck.objects.get(pk=leftover.pk).locked)
        self.assertEqual(Deck.objects.count(), 2)
