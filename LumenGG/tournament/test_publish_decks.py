"""대회가 끝난 뒤 제출 덱을 공개한다(tournament/services.py publish_submitted_decks)."""
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from deck.models import Deck

from .models import Tournament
from .test_deck_copies import DeckCopyTests


class PublishDeckTests(TestCase):
    join = DeckCopyTests.join

    def setUp(self):
        DeckCopyTests.setUp(self)
        # alice는 일부 공개, bob은 비공개 덱을 낸다.
        Deck.objects.filter(pk=self.decks[self.alice].pk).update(visibility=Deck.VISIBILITY_UNLISTED)
        Deck.objects.filter(pk=self.decks[self.bob].pk).update(visibility=Deck.VISIBILITY_PRIVATE, private=True)
        self.entries = {user: self.join(user)[1] for user in (self.alice, self.bob)}
        self.url = reverse('tournament:publishDecks', args=[self.tournament.pk])
        self.api_url = f'/api/mobile/v1/tournaments/{self.tournament.pk}'

    def finish(self):
        self.client.force_login(self.host)
        self.client.post(reverse('tournament:finish', args=[self.tournament.pk]))

    def visibility(self, user):
        return Deck.objects.get(pk=self.entries[user].deck_id).visibility

    def visibility_url(self, user):
        return reverse('tournament:submissionVisibility', args=[self.tournament.pk, self.entries[user].pk])

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_operator_publishes_after_the_end_and_private_decks_stay(self):
        self.client.force_login(self.host)
        self.client.post(self.url)
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_UNLISTED)

        self.finish()
        page = self.client.get(reverse('tournament:detail', args=[self.tournament.pk]))
        self.assertEqual((page.context['publishable_deck_count'], page.context['private_deck_count']), (1, 1))
        self.assertContains(page, self.url)
        self.client.post(self.url)
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_PUBLIC)
        self.assertEqual(self.visibility(self.bob), Deck.VISIBILITY_PRIVATE)
        # 원본은 바뀌지 않는다.
        self.decks[self.alice].refresh_from_db()
        self.assertEqual(self.decks[self.alice].visibility, Deck.VISIBILITY_UNLISTED)
        listed = APIClient().get('/api/mobile/v1/decks').json()['decks']
        self.assertEqual([row['id'] for row in listed], [self.entries[self.alice].deck_id])

    def test_only_the_operator_can_publish(self):
        self.finish()
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('tournament:detail', args=[self.tournament.pk])), self.url)
        self.assertEqual(self.api(self.alice).post(f'{self.api_url}/publish-decks').status_code, 403)
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_UNLISTED)

    def test_dropped_entries_and_original_decks_are_not_published(self):
        original = self.decks[self.bob]
        Deck.objects.filter(pk=original.pk).update(visibility=Deck.VISIBILITY_UNLISTED, private=False)
        type(self.entries[self.bob]).objects.filter(pk=self.entries[self.bob].pk).update(deck=original, source_deck=None)
        entry = self.entries[self.alice].participant
        entry.dropped = True
        entry.save()
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.STATUS_FINISHED)
        self.client.force_login(self.host)
        self.client.post(self.url)
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_UNLISTED)
        original.refresh_from_db()
        self.assertEqual(original.visibility, Deck.VISIBILITY_UNLISTED)

    def test_author_changes_the_visibility_of_the_locked_deck(self):
        self.client.force_login(self.bob)
        self.client.post(self.visibility_url(self.bob), {'visibility': 'public'})
        self.assertEqual(self.visibility(self.bob), Deck.VISIBILITY_PRIVATE)

        self.finish()
        # 주최자도 다른 사람의 덱은 하나씩 바꿀 수 없다.
        self.assertEqual(self.client.post(self.visibility_url(self.bob), {'visibility': 'public'}).status_code, 403)
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse('tournament:detail', args=[self.tournament.pk])), self.visibility_url(self.bob))
        self.client.post(self.visibility_url(self.bob), {'visibility': 'everyone'})
        self.assertEqual(self.visibility(self.bob), Deck.VISIBILITY_PRIVATE)
        self.client.post(self.visibility_url(self.bob), {'visibility': 'public'})
        deck = Deck.objects.get(pk=self.entries[self.bob].deck_id)
        self.assertEqual((deck.visibility, deck.private, deck.locked), (Deck.VISIBILITY_PUBLIC, False, True))

    def test_finishing_again_keeps_the_choice(self):
        Deck.objects.filter(pk=self.decks[self.alice].pk).update(visibility=Deck.VISIBILITY_PUBLIC)
        self.finish()
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_PUBLIC)
        self.client.force_login(self.alice)
        self.client.post(self.visibility_url(self.alice), {'visibility': 'unlisted'})
        self.finish()
        self.assertEqual(self.visibility(self.alice), Deck.VISIBILITY_UNLISTED)

    def test_app(self):
        host, bob = self.api(self.host), self.api(self.bob)
        self.assertEqual(host.post(f'{self.api_url}/publish-decks').status_code, 400)
        self.assertIsNone(host.get(f'{self.api_url}/overview').json()['operator']['submitted_decks'])
        self.assertFalse(bob.get(f'{self.api_url}/overview').json()['me']['decks'][0]['can_set_visibility'])
        self.finish()
        self.assertEqual(host.get(f'{self.api_url}/overview').json()['operator']['submitted_decks'], {'unlisted': 1, 'private': 1})
        result = host.post(f'{self.api_url}/publish-decks').json()
        self.assertEqual((result['published'], result['tournament']['operator']['submitted_decks']), (1, {'unlisted': 0, 'private': 1}))

        url = f'{self.api_url}/submissions/{self.entries[self.bob].pk}/visibility'
        self.assertEqual(host.post(url, {'visibility': 'public'}, format='json').status_code, 403)
        self.assertEqual(bob.post(url, {'visibility': 'x'}, format='json').status_code, 400)
        row = bob.post(url, {'visibility': 'public'}, format='json').json()['tournament']['me']['decks'][0]
        self.assertEqual((row['visibility'], row['can_set_visibility']), ('public', True))
