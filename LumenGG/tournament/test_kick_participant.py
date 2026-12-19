"""운영자가 대회 시작 전에 참가자(노쇼 등)를 내보낸다(tournament/services.py kick_participant)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from battlelog.models import SimulatorAIDeck

from .ai_entries import add_ai_participants
from .models import Tournament, TournamentDeckSubmission, TournamentParticipant, TournamentRound
from .services import create_round, kick_participant
from .test_online import OnlineTournamentFixture


class KickParticipantTests(OnlineTournamentFixture, TestCase):
    def make_tournament(self, **fields):
        tournament = Tournament.objects.create(name='노쇼 정리', organizer=self.organizer, **fields)
        users = [self.user, self.guest, User.objects.create_user(f'noshow-{Tournament.objects.count()}')]
        entries = []
        for user in users:
            participant = TournamentParticipant.objects.create(tournament=tournament, user=user, deck=self.deck)
            TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
            entries.append(participant)
        return tournament, entries

    def kick_url(self, tournament, participant):
        return reverse('tournament:kickParticipant', kwargs={'id': tournament.id, 'participant_id': participant.id})

    def test_operator_kicks_a_no_show_so_no_bye_is_created(self):
        tournament, entries = self.make_tournament()
        noshow = entries[2]
        detail = reverse('tournament:detail', kwargs={'id': tournament.id})

        # 운영자가 아니면 내보낼 수 없고 버튼도 없다.
        self.client.force_login(self.guest)
        self.assertNotContains(self.client.get(detail), self.kick_url(tournament, noshow))
        self.assertEqual(self.client.post(self.kick_url(tournament, noshow)).status_code, 403)

        self.client.force_login(self.organizer)
        self.assertContains(self.client.get(detail), self.kick_url(tournament, noshow))
        self.client.post(self.kick_url(tournament, noshow))
        self.assertFalse(TournamentParticipant.objects.filter(pk=noshow.pk).exists())
        self.assertFalse(TournamentDeckSubmission.objects.filter(participant_id=noshow.pk).exists())
        self.assertTrue(User.objects.filter(pk=noshow.user_id).exists())

        # 남은 두 명이 맞붙고 부전승은 생기지 않는다.
        round_obj = create_round(tournament, TournamentRound.STAGE_SWISS)
        self.assertEqual(round_obj.matches.count(), 1)
        self.assertFalse(round_obj.matches.filter(player2__isnull=True).exists())

        # 시작한 뒤에는 내보낼 수 없고 버튼도 사라진다.
        self.assertNotContains(self.client.get(detail), self.kick_url(tournament, entries[0]))
        response = self.client.post(self.kick_url(tournament, entries[0]), follow=True)
        self.assertContains(response, '대회가 시작된 뒤에는 참가자를 내보낼 수 없습니다.')
        self.assertTrue(TournamentParticipant.objects.filter(pk=entries[0].pk).exists())

    def test_staff_can_kick_and_kicked_user_may_join_again(self):
        tournament, entries = self.make_tournament()
        staff = User.objects.create_user('staff-kicker', is_staff=True)
        self.client.force_login(staff)
        self.client.post(self.kick_url(tournament, entries[1]))
        self.assertFalse(TournamentParticipant.objects.filter(pk=entries[1].pk).exists())
        self.assertTrue(tournament.can_join)

    def test_ai_participant_is_removed_with_its_account(self):
        tournament = Tournament.objects.create(name='AI', organizer=self.organizer, play_mode=Tournament.PLAY_ONLINE)
        ai_deck = SimulatorAIDeck.objects.create(name='연습 AI', deck=self.deck)
        entry = add_ai_participants(tournament, ai_deck, 1)[0]
        kick_participant(tournament, entry)
        self.assertFalse(TournamentParticipant.objects.filter(pk=entry.pk).exists())
        self.assertFalse(User.objects.filter(pk=entry.user_id).exists())

    def test_other_tournaments_participant_is_refused(self):
        tournament, _ = self.make_tournament()
        other, other_entries = self.make_tournament()
        with self.assertRaises(ValueError):
            kick_participant(tournament, other_entries[0])
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.post(self.kick_url(tournament, other_entries[0])).status_code, 404)
