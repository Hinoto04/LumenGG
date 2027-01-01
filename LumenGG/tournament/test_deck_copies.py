"""대회에 덱을 제출하면 대회용 복사본을 만들고, 원본은 계속 고칠 수 있다."""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from card.models import Card, Character
from deck.models import CardInDeck, Deck
from deck.services import is_deck_locked_by_tournament

from .models import Tournament, TournamentDeckSubmission, TournamentParticipant
from .services import create_round, tag_submitted_decks


class DeckCopyTests(TestCase):
    def setUp(self):
        self.host, self.alice, self.bob = [User.objects.create_user(username=name) for name in ('host', 'alice', 'bob')]
        self.character = Character.objects.create(name='A', description='', group='', datas={'hand': {'5000': 5}}, img='')
        self.card = Card.objects.create(name='기술', character=self.character, type='공격', img='')
        self.tournament = Tournament.objects.create(
            name='봄 대회', organizer=self.host, decklist_required_count=1, tags='공식/시즌3',
        )
        self.decks = {}
        for user in (self.alice, self.bob):
            deck = Deck.objects.create(name=f'{user.username} 덱', author=user, character=self.character, tags='연습')
            CardInDeck.objects.create(deck=deck, card=self.card, count=5)
            self.decks[user] = deck

    def join(self, user, deck=None):
        self.client.force_login(user)
        response = self.client.post(
            reverse('tournament:join', args=[self.tournament.pk]), {'deck_1': (deck or self.decks[user]).pk}, follow=True,
        )
        return response, TournamentDeckSubmission.objects.get(participant__user=user)

    def edit(self, user, deck, count):
        self.client.force_login(user)
        return self.client.post(reverse('deck:update', args=[deck.pk]), json.dumps({
            'name': deck.name, 'char': self.character.pk, 'description': '', 'keyword': '', 'visibility': deck.visibility,
            'deck': [[self.card.pk, {'count': count, 'hand': 0, 'side': 0}]],
        }), content_type='application/json')

    def test_submission_is_a_tagged_copy_and_the_page_says_so(self):
        response, submission = self.join(self.alice)
        original = self.decks[self.alice]
        self.assertNotEqual(submission.deck_id, original.pk)
        self.assertEqual(submission.source_deck, original)
        self.assertEqual(submission.participant.deck_id, submission.deck_id)
        self.assertEqual(submission.deck.name, '[봄 대회] alice 덱')
        self.assertEqual(submission.deck.tags.split('/')[0], '연습')
        self.assertLessEqual({'봄 대회', '공식', '시즌3'}, set(submission.deck.tags.split('/')))
        self.assertEqual(submission.deck.cids.get().count, 5)
        # 대회가 끝나기 전에는 공개 덱 목록에 나오지 않는다.
        self.assertEqual(submission.deck.visibility, Deck.VISIBILITY_UNLISTED)
        self.assertContains(response, '원본이 아니라 복사본을 수정')
        self.assertContains(response, reverse('deck:update', args=[submission.deck_id]))
        original.refresh_from_db()
        self.assertEqual(original.tags, '연습')

    def test_resaving_keeps_the_copy_and_changing_releases_it(self):
        _response, first = self.join(self.alice)
        _response, again = self.join(self.alice, first.deck)
        self.assertEqual(again.deck_id, first.deck_id)
        self.assertEqual(again.source_deck, self.decks[self.alice])
        _response, changed = self.join(self.alice, self.decks[self.alice])
        self.assertNotEqual(changed.deck_id, first.deck_id)
        released = Deck.objects.get(pk=first.deck_id)
        self.assertFalse(released.deleted)
        self.assertEqual(released.tags, '연습')

    def test_editing_the_copy_updates_the_submission_until_the_start(self):
        _response, submission = self.join(self.alice)
        self.join(self.bob)
        self.assertEqual(self.edit(self.alice, submission.deck, 6).json()['status'], 100)
        submission.refresh_from_db()
        self.assertEqual(submission.snapshot['cards'][0]['count'], 6)

        create_round(self.tournament, 'swiss')
        submission.refresh_from_db()
        self.assertEqual(submission.snapshot['cards'][0]['count'], 6)
        self.assertTrue(is_deck_locked_by_tournament(submission.deck))
        self.assertContains(self.edit(self.alice, submission.deck, 7), '수정하실 수 없습니다')
        self.assertEqual(submission.deck.cids.get().count, 6)

        original = self.decks[self.alice]
        self.assertFalse(is_deck_locked_by_tournament(original))
        self.assertEqual(self.edit(self.alice, original, 8).json()['status'], 100)

    def test_submitted_copy_cannot_be_deleted_before_dropping(self):
        _response, submission = self.join(self.alice)
        self.client.get(reverse('deck:delete', args=[submission.deck_id]))
        self.assertFalse(Deck.objects.get(pk=submission.deck_id).deleted)
        self.client.post(reverse('tournament:drop', args=[self.tournament.pk]))
        self.client.get(reverse('deck:delete', args=[submission.deck_id]))
        self.assertTrue(Deck.objects.get(pk=submission.deck_id).deleted)

    def test_private_deck_stays_private_and_public_deck_opens_at_the_end(self):
        Deck.objects.filter(pk=self.decks[self.bob].pk).update(visibility=Deck.VISIBILITY_PRIVATE, private=True)
        _response, mine = self.join(self.alice)
        _response, other = self.join(self.bob)
        self.assertEqual(other.deck.visibility, Deck.VISIBILITY_PRIVATE)
        tag_submitted_decks(self.tournament)
        mine.deck.refresh_from_db()
        other.deck.refresh_from_db()
        self.assertEqual(mine.deck.visibility, Deck.VISIBILITY_PUBLIC)
        self.assertEqual(other.deck.visibility, Deck.VISIBILITY_PRIVATE)

    def test_decks_submitted_before_copies_existed_are_copied_at_the_start(self):
        for user, deck in self.decks.items():
            participant = TournamentParticipant.objects.create(tournament=self.tournament, user=user, deck=deck)
            TournamentDeckSubmission.objects.create(participant=participant, deck=deck)
        create_round(self.tournament, 'swiss')
        for user, deck in self.decks.items():
            submission = TournamentDeckSubmission.objects.get(participant__user=user)
            self.assertEqual(submission.source_deck, deck)
            self.assertEqual(submission.participant.deck_id, submission.deck_id)
            self.assertFalse(is_deck_locked_by_tournament(deck))
