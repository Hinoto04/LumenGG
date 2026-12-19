"""온라인 대회 설정의 레디·효과 발동 제한 시간이 대회 대전 세션에 들어간다."""

from django.test import TestCase
from django.urls import reverse

from battlelog.simulator_services import serialize_simulator_session

from .forms import TournamentForm
from .models import Tournament
from .test_online import OnlineTournamentFixture


class OnlineTimeoutTests(OnlineTournamentFixture, TestCase):
    def timer_settings(self, session):
        session = self.ready(session)
        return serialize_simulator_session(session)['timer_settings']

    def test_defaults_follow_the_floor_rule(self):
        tournament = self.tournament()
        self.assertEqual((tournament.online_ready_timeout_seconds, tournament.online_effect_timeout_seconds), (10, 60))
        _, match = self.start_round(tournament)
        self.assertEqual(
            self.timer_settings(match.simulator_session),
            {'ready_timeout_seconds': 10, 'effect_timeout_seconds': 60},
        )

    def test_tournament_settings_are_used_for_the_session(self):
        tournament = self.tournament(online_ready_timeout_seconds=30, online_effect_timeout_seconds=0)
        _, match = self.start_round(tournament)
        # 0은 제한 없음
        self.assertEqual(
            self.timer_settings(match.simulator_session),
            {'ready_timeout_seconds': 30, 'effect_timeout_seconds': None},
        )

    def test_settings_form_and_detail_chip(self):
        form = TournamentForm(language='ko', user=self.organizer)
        self.assertIn('online_ready_timeout_seconds', form.fields)
        values = [value for value, _ in form.fields['online_effect_timeout_seconds'].choices]
        self.assertEqual(values, [10, 15, 30, 45, 60, 90, 120, 0])

        tournament = self.tournament(online_ready_timeout_seconds=15, online_effect_timeout_seconds=90)
        response = self.client.get(reverse('tournament:detail', kwargs={'id': tournament.id}))
        self.assertContains(response, '레디 15초 · 효과 90초')

        offline = Tournament.objects.create(name='오프라인', organizer=self.organizer)
        self.assertNotContains(self.client.get(reverse('tournament:detail', kwargs={'id': offline.id})), '레디 10초')

    def test_create_page_has_the_fields(self):
        self.client.force_login(self.organizer)
        response = self.client.get(reverse('tournament:create'))
        self.assertContains(response, 'name="online_ready_timeout_seconds"')
        self.assertContains(response, 'name="online_effect_timeout_seconds"')

    def test_missing_fields_keep_current_values(self):
        base = {
            'name': '검증', 'play_mode': 'online', 'event_date': '2026-12-20T10:00', 'format': 'swiss',
            'elimination_mode': 'single', 'visibility': 'public', 'decklist_required_count': 1,
            'round_duration_minutes': 30, 'round_set_count': 1, 'later_round_set_count': 3, 'tiebreaker': 'buchholz',
            'win_points': 3, 'draw_points': 1, 'loss_points': 0,
        }
        form = TournamentForm(base, user=self.organizer)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            (form.cleaned_data['online_ready_timeout_seconds'], form.cleaned_data['online_effect_timeout_seconds']),
            (10, 60),
        )
        tournament = self.tournament(online_ready_timeout_seconds=45, online_effect_timeout_seconds=0)
        form = TournamentForm(base, instance=tournament, user=self.organizer)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            (form.cleaned_data['online_ready_timeout_seconds'], form.cleaned_data['online_effect_timeout_seconds']),
            (45, 0),
        )
        form = TournamentForm({**base, 'online_ready_timeout_seconds': 7}, user=self.organizer)
        self.assertFalse(form.is_valid())
