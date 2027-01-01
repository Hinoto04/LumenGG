"""대회가 끝나기 전에는 제출용 복사본을 덱 번호로 열 수 없다(deck/services.py hidden_tournament_copies)."""
from django.contrib.auth.models import AnonymousUser, User
from django.urls import reverse
from rest_framework.test import APIClient

from battlelog.simulator_services import can_view_deck_for_simulator
from deck.models import Deck, DeckLike
from deck.services import is_hidden_tournament_copy
from django.test import TestCase

from .forms import TournamentJoinForm
from .models import Tournament, TournamentDeckSubmission
from .services import kick_participant, tag_submitted_decks
from .test_deck_copies import DeckCopyTests


class HiddenCopyTests(TestCase):
    setUp = DeckCopyTests.setUp
    join = DeckCopyTests.join

    def paths_open_to(self, user, deck):
        """덱 번호로 여는 경로마다 그 덱이 나오는지."""
        self.client.logout()
        api = APIClient()
        if user.is_authenticated:
            self.client.force_login(user)
            api.force_authenticate(user)
        result = {
            'detail': self.client.get(reverse('deck:detail', args=[deck.pk])).status_code == 200,
            'app': api.get(f'/api/mobile/v1/decks/{deck.pk}').status_code == 200,
            'deckLoad': self.client.get(reverse('battlelog:deckLoad'), {'id': deck.pk}).json()['status'] == '200',
            'simulator': can_view_deck_for_simulator(user, deck),
        }
        if user.is_authenticated:
            rows = self.client.get(reverse('tournament:deckSearch'), {'q': deck.pk}).json()
            result['search'] = deck.pk in [row['id'] for row in rows]
            result['submit'] = TournamentJoinForm(user=user, tournament=self.tournament)._can_submit_deck(deck)
        return result

    def assert_open(self, user, deck, expected, **exceptions):
        for path, opened in self.paths_open_to(user, deck).items():
            with self.subTest(user=str(user), path=path):
                self.assertEqual(opened, exceptions.get(path, expected))

    def test_copy_is_hidden_by_number_until_the_end(self):
        _response, submission = self.join(self.alice)
        copy = submission.deck
        self.assertEqual(copy.visibility, Deck.VISIBILITY_UNLISTED)
        for status in (Tournament.STATUS_REGISTRATION, Tournament.STATUS_RUNNING):
            Tournament.objects.filter(pk=self.tournament.pk).update(status=status)
            self.assert_open(AnonymousUser(), copy, False)
            self.assert_open(self.bob, copy, False)
            self.assert_open(self.alice, copy, True)
            self.assert_open(self.host, copy, True)
            self.assertFalse(is_hidden_tournament_copy(User(is_staff=True), copy))
        # 원본은 그대로 열린다.
        self.assert_open(self.bob, self.decks[self.alice], True)

        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.STATUS_FINISHED)
        tag_submitted_decks(self.tournament)
        copy.refresh_from_db()
        self.assert_open(self.bob, copy, True)

    def test_bookmarked_copy_is_not_listed(self):
        _response, submission = self.join(self.alice)
        DeckLike.objects.create(deck=submission.deck, author=self.bob, bookmark=True)
        self.client.force_login(self.bob)
        name = submission.deck.name
        self.assertNotContains(self.client.get(reverse('deck:index'), {'bookmarked': '1'}), name)
        api = APIClient()
        api.force_authenticate(self.bob)
        self.assertEqual(api.get('/api/mobile/v1/decks', {'bookmarked': '1'}).data['count'], 0)

    def test_old_copy_without_source_is_hidden_by_its_name(self):
        _response, submission = self.join(self.alice)
        TournamentDeckSubmission.objects.filter(pk=submission.pk).update(source_deck=None)
        self.assertTrue(is_hidden_tournament_copy(self.bob, submission.deck))
        Deck.objects.filter(pk=submission.deck_id).update(name='복사본이 아닌 덱')
        self.assertFalse(is_hidden_tournament_copy(self.bob, submission.deck))

    def test_deck_load_refuses_private_and_deleted_decks(self):
        deck = self.decks[self.alice]

        def status(user, deck_id=deck.pk):
            self.client.logout()
            if user:
                self.client.force_login(user)
            return self.client.get(reverse('battlelog:deckLoad'), {'id': deck_id}).json()['status']

        self.assertEqual(status(None), '200')
        deck.visibility = Deck.VISIBILITY_PRIVATE
        deck.save()
        self.assertEqual([status(None), status(self.bob), status(self.alice)], ['404', '404', '200'])
        Deck.objects.filter(pk=deck.pk).update(deleted=True)
        self.assertEqual([status(self.alice), status(self.alice, 'abc'), status(self.alice, '')], ['404'] * 3)

    def test_replaced_and_kicked_copies_become_private(self):
        _response, first = self.join(self.alice)
        _response, second = self.join(self.alice, self.decks[self.alice])
        self.assertEqual(Deck.objects.get(pk=first.deck_id).visibility, Deck.VISIBILITY_PRIVATE)
        kick_participant(self.tournament, second.participant)
        kicked = Deck.objects.get(pk=second.deck_id)
        self.assertEqual((kicked.visibility, kicked.private), (Deck.VISIBILITY_PRIVATE, True))
        self.assertEqual(Deck.objects.get(pk=self.decks[self.alice].pk).visibility, Deck.VISIBILITY_PUBLIC)
