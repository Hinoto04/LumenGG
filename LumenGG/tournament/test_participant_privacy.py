"""접수 중에는 누가 어떤 덱으로 신청했는지 운영자만 본다(tournament/views.py participants_hidden)."""

from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase
from django.urls import reverse

from .history import joined_tournaments
from .models import Tournament, TournamentDeckSubmission, TournamentParticipant
from .test_online import OnlineTournamentFixture


class ParticipantPrivacyTests(OnlineTournamentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.tournament = Tournament.objects.create(name='가림 시험', organizer=self.organizer, decklist_required_count=1)
        self.entries = []
        for user, name in ((self.user, '참가자하나'), (self.guest, '참가자둘')):
            entry = TournamentParticipant.objects.create(tournament=self.tournament, user=user, display_name=name, deck=self.deck)
            self.entries.append((entry, TournamentDeckSubmission.objects.create(participant=entry, deck=self.deck, slot=1)))
        self.deck.visibility = 'public'
        self.deck.save()
        self.outsider = User.objects.create_user('outsider')
        self.staff = User.objects.create_user('privacy-staff', is_staff=True)

    def names_seen_by(self, user):
        self.client.logout()
        if user:
            self.client.force_login(user)
        response = self.client.get(reverse('tournament:detail', kwargs={'id': self.tournament.id}))
        self.assertEqual(response.context['participant_count'], 2)
        return {row['participant'].name for row in response.context['standings']}

    def set_status(self, status):
        Tournament.objects.filter(pk=self.tournament.pk).update(status=status)

    def submission_status(self, user):
        self.client.force_login(user)
        return self.client.get(reverse('tournament:submission', args=[self.tournament.id, self.entries[1][1].id])).status_code

    def test_participants_are_hidden_until_the_start(self):
        both = {'참가자하나', '참가자둘'}
        for viewer, expected in (
            (None, set()), (self.outsider, set()), (self.user, {'참가자하나'}), (self.organizer, both), (self.staff, both),
        ):
            with self.subTest(viewer=viewer):
                self.assertEqual(self.names_seen_by(viewer), expected)
        self.set_status(Tournament.STATUS_RUNNING)
        for viewer in (None, self.outsider, self.user):
            with self.subTest(started=viewer):
                self.assertEqual(self.names_seen_by(viewer), both)

    def test_submitted_deck_page_opens_after_the_end(self):
        for status, expected in ((Tournament.STATUS_REGISTRATION, 403), (Tournament.STATUS_RUNNING, 403), (Tournament.STATUS_FINISHED, 200)):
            self.set_status(status)
            with self.subTest(status=status):
                self.assertEqual(self.submission_status(self.outsider), expected)
                self.assertEqual(self.submission_status(self.guest), 200)
                self.assertEqual(self.submission_status(self.organizer), 200)

    def test_profile_hides_entries_until_the_start(self):
        def seen(viewer):
            return len(joined_tournaments(self.guest, viewer))

        self.assertEqual([seen(v) for v in (AnonymousUser(), self.outsider, self.guest, self.organizer, self.staff)], [0, 0, 1, 1, 1])
        self.set_status(Tournament.STATUS_RUNNING)
        self.assertEqual(seen(self.outsider), 1)
