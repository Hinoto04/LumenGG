"""온라인 대회 AI 참가자(tournament/ai_entries.py, battlelog/tournament_ai.py)."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from battlelog.models import LumenSimulatorSession, SimulatorAIDeck
from battlelog.play_match import match_view
from deck.models import Deck

from .ai_entries import AI_USERNAME_PREFIX, AIEntryError, add_ai_participants
from .models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound
from .services import create_round
from .test_online import OnlineTournamentFixture


class AIParticipantTests(OnlineTournamentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.ai_deck = SimulatorAIDeck.objects.create(name='연습 AI', deck=self.deck)

    def ai_act(self, session, side, action_type):
        import uuid

        from battlelog.automatic_services import automatic_observation, perform_automatic_command

        action = next(a for a in automatic_observation(session, side, include_state=False)['legal_actions'] if a['type'] == action_type)
        return perform_automatic_command(session, {
            'command_id': str(uuid.uuid4()), 'action_id': action['action_id'], 'expected_version': session.version,
            'seat': side, 'seat_token': self.token(session, side),
        }, allow_ai=True)

    def empty_tournament(self, **fields):
        return Tournament.objects.create(
            name='AI 시험', organizer=self.organizer, play_mode=Tournament.PLAY_ONLINE, **fields,
        )

    def human(self, tournament, user):
        participant = TournamentParticipant.objects.create(tournament=tournament, user=user, deck=self.deck)
        TournamentDeckSubmission.objects.create(participant=participant, deck=self.deck, slot=1)
        return participant

    def test_operator_adds_and_removes_ai_participants(self):
        tournament = self.empty_tournament()
        url = reverse('tournament:addAIParticipants', kwargs={'id': tournament.id})

        self.client.force_login(self.guest)
        self.assertEqual(self.client.post(url, {'ai_deck': self.ai_deck.id, 'count': 2}).status_code, 403)

        self.client.force_login(self.organizer)
        self.client.post(url, {'ai_deck': self.ai_deck.id, 'count': 2})
        entries = list(tournament.participants.select_related('user').order_by('id'))
        self.assertEqual([entry.name for entry in entries], ['연습 AI (AI)', '연습 AI (AI) 2'])
        for entry in entries:
            self.assertTrue(entry.is_ai)
            self.assertFalse(entry.user.is_active)
            self.assertFalse(entry.user.has_usable_password())
            self.assertTrue(entry.user.username.startswith(AI_USERNAME_PREFIX))
            self.assertEqual(list(entry.deck_submissions.values_list('deck_id', flat=True)), [self.deck.id])

        detail = self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id}))
        self.assertContains(detail, 'data-ai-participants')

        removed = entries[0]
        self.client.post(reverse('tournament:removeAIParticipant', kwargs={'id': tournament.id, 'participant_id': removed.id}))
        self.assertFalse(TournamentParticipant.objects.filter(pk=removed.pk).exists())
        self.assertFalse(User.objects.filter(pk=removed.user_id).exists())

        # 대회를 지우면 남은 AI 전용 계정도 지운다.
        remaining = entries[1].user_id
        self.client.post(reverse('tournament:delete', kwargs={'id': tournament.id}))
        self.assertFalse(User.objects.filter(pk=remaining).exists())

    def test_ai_participants_need_an_online_tournament_in_registration(self):
        offline = Tournament.objects.create(name='오프라인', organizer=self.organizer)
        with self.assertRaises(AIEntryError):
            add_ai_participants(offline, self.ai_deck)
        running = self.empty_tournament(status=Tournament.STATUS_RUNNING)
        with self.assertRaises(AIEntryError):
            add_ai_participants(running, self.ai_deck)
        limited = self.empty_tournament(max_players=2)
        self.human(limited, self.user)
        with self.assertRaises(AIEntryError):
            add_ai_participants(limited, self.ai_deck, count=2)
        self.assertEqual(len(add_ai_participants(limited, self.ai_deck)), 1)

    def test_ai_enters_with_one_deck_even_when_more_are_required(self):
        from .services import revalidate_submissions

        tournament = self.empty_tournament(decklist_required_count=2)
        add_ai_participants(tournament, self.ai_deck, count=2)
        self.assertEqual(revalidate_submissions(tournament, require_all=True), [])

    def test_human_against_ai_gets_an_ai_seat_with_the_ai_deck_profile(self):
        tournament = self.empty_tournament()
        self.human(tournament, self.user)
        ai_entry, = add_ai_participants(tournament, self.ai_deck)

        round_obj = create_round(tournament, TournamentRound.STAGE_SWISS)

        self.assertEqual(getattr(round_obj, 'online_errors', []), [])
        match = round_obj.matches.select_related('simulator_session').get()
        session = match.simulator_session
        ai_side = 'p1' if match.player1_id == ai_entry.id else 'p2'
        human_side = 'p2' if ai_side == 'p1' else 'p1'
        self.assertEqual(getattr(session, f'player{ai_side[1]}_controller'), 'ai')
        self.assertEqual(getattr(session, f'player{human_side[1]}_controller'), 'human')
        self.assertEqual(session.document['ai_decks'][ai_side]['id'], self.ai_deck.id)
        self.assertEqual(session.document['seat_users'], {human_side: self.user.id})
        self.assertTrue(session.document['preparation']['players'][ai_side]['ready'])
        self.assertFalse(session.document['preparation']['players'][human_side]['ready'])
        # AI 덱 원본은 대회 덱으로 복사·잠금·태그하지 않는다.
        self.assertFalse(Deck.objects.filter(author=ai_entry.user).exists())

    def test_ai_against_ai_plays_the_match_to_a_recorded_result(self):
        tournament = self.empty_tournament()
        add_ai_participants(tournament, self.ai_deck, count=2)
        played = []

        def p1_concedes(session, **kwargs):
            # 시험용 덱은 승부가 나지 않으므로 AI 수 대신 p1이 항복한다. 진행 흐름(준비 확정 → 결과 → 다음 게임)을 본다.
            played.append(session.document['preparation']['game_number'])
            for seat, action_type in (('p1', 'confirm_opening_review'), ('p2', 'confirm_opening_review'), ('p1', 'concede')):
                session = self.ai_act(session, seat, action_type)
            return session

        with patch('battlelog.automatic_services.advance_ai_session', side_effect=p1_concedes):
            with self.captureOnCommitCallbacks(execute=True):
                round_obj = create_round(tournament, TournamentRound.STAGE_SWISS, set_count=3)

        match = TournamentMatch.objects.select_related('simulator_session').get(round=round_obj)
        session = match.simulator_session
        self.assertEqual((session.player1_controller, session.player2_controller), ('ai', 'ai'))
        self.assertEqual(set(session.document['ai_decks']), {'p1', 'p2'})
        self.assertEqual(played, [1, 2])
        self.assertTrue(match_view(session.document)['over'])
        self.assertEqual(match.status, TournamentMatch.STATUS_REPORTED)
        self.assertEqual((match.player1_score, match.player2_score, match.winner_id), (0, 2, match.player2_id))
        self.deck.refresh_from_db()
        self.assertFalse(self.deck.locked)

    def test_ai_only_match_stops_when_the_operator_switches_to_manual(self):
        from battlelog.tournament_ai import run_ai_only_match

        tournament = self.empty_tournament()
        add_ai_participants(tournament, self.ai_deck, count=2)
        round_obj = create_round(tournament, TournamentRound.STAGE_SWISS)
        session = round_obj.matches.get().simulator_session
        LumenSimulatorSession.objects.filter(pk=session.pk).update(mode=LumenSimulatorSession.MODE_MANUAL)

        with patch('battlelog.automatic_services.advance_ai_session') as advance:
            run_ai_only_match(session.pk)

        advance.assert_not_called()