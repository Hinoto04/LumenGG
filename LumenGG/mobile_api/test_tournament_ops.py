"""앱의 대회 둘러보기·참가 신청·운영자 도구(mobile_api/tournament_ops.py)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from card.models import Character
from deck.models import Deck
from tournament import test_third_place as third_place_tests
from tournament.models import Tournament, TournamentDeckSubmission, TournamentMatch, TournamentParticipant, TournamentRound

API = '/api/mobile/v1/tournaments'


class MobileTournamentOpsTests(TestCase):
    def setUp(self):
        self.host, self.alice, self.bob, self.carol = [
            User.objects.create_user(username=name) for name in ('organizer', 'alice', 'bob', 'carol')
        ]
        self.character = Character.objects.create(name='A', description='', group='', datas={'hand': {'5000': 5}})
        self.public = Tournament.objects.create(name='공개 대회', organizer=self.host, decklist_required_count=1)
        self.unlisted = Tournament.objects.create(name='비공개 대회', organizer=self.host, visibility='unlisted')
        self.decks = {
            user.username: Deck.objects.create(name=f'{user.username} 덱', author=user, character=self.character, visibility='private')
            for user in (self.alice, self.bob, self.carol)
        }
        # DRF anon throttle은 테스트끼리 공유되므로 인증된 클라이언트를 기본으로 쓴다.
        self.client = APIClient()
        self.client.force_authenticate(self.alice)

    def join(self, user, tournament=None, **body):
        self.client.force_authenticate(user)
        tournament = tournament or self.public
        body.setdefault('deck_ids', [self.decks[user.username].id])
        return self.client.post(f'{API}/{tournament.id}/join', body, format='json')

    def test_browse_lists_visible_tournaments_with_my_flags(self):
        self.assertEqual(self.join(self.alice).status_code, 200)
        rows = self.client.get(f'{API}/browse').data['tournaments']
        self.assertEqual([row['id'] for row in rows], [self.public.id])
        self.assertTrue(rows[0]['joined'])
        self.assertFalse(rows[0]['is_operator'])
        self.assertEqual(rows[0]['participant_count'], 1)

        self.client.force_authenticate(self.host)
        operating = self.client.get(f'{API}/browse?scope=operating').data['tournaments']
        self.assertEqual({row['id'] for row in operating}, {self.public.id, self.unlisted.id})
        self.assertTrue(all(row['is_operator'] for row in operating))
        self.assertEqual(self.client.get(f'{API}/browse?status=finished').data['tournaments'], [])

    def test_join_code_finds_unlisted_tournament(self):
        code = self.unlisted.join_code.lower()
        response = self.client.get(f'{API}/join-code/ {code} ')
        self.assertEqual(response.data['id'], self.unlisted.id)
        self.assertEqual(self.client.get(f'{API}/join-code/NOPE').status_code, 400)

    def test_overview_shows_info_to_outsiders_and_hides_operator_tools(self):
        self.join(self.bob)
        self.client.force_authenticate(self.carol)
        data = self.client.get(f'{API}/{self.public.id}/overview').data
        self.assertEqual(data['name'], '공개 대회')
        self.assertIsNone(data['me'])
        self.assertIsNone(data['operator'])
        self.assertTrue(data['registration']['open'])
        self.assertEqual(data['registration']['decklist_required_count'], 1)
        # 접수 중에는 누가 신청했는지 운영자만 본다. 인원만 보인다.
        self.assertEqual((data['standings'], data['participants_hidden'], data['participant_count']), ([], True, 1))
        self.join(self.carol)
        data = self.client.get(f'{API}/{self.public.id}/overview').data
        self.assertEqual([row['name'] for row in data['standings']], ['carol'])

        # 시작한 뒤에는 모두 보이지만, 덱 리스트는 대회가 끝나야 보인다.
        Tournament.objects.filter(pk=self.public.pk).update(status='running')
        data = self.client.get(f'{API}/{self.public.id}/overview').data
        self.assertEqual({row['name'] for row in data['standings']}, {'bob', 'carol'})
        self.assertFalse(data['participants_hidden'])
        self.assertEqual([row['decks'] for row in data['standings']], [[], []])

        self.client.force_authenticate(self.host)
        data = self.client.get(f'{API}/{self.unlisted.id}/overview').data
        self.assertEqual(data['operator']['join_code'], self.unlisted.join_code)
        self.assertTrue(data['operator']['can_start_round'])
        self.assertEqual(data['operator']['round_form']['stages'][0]['value'], 'swiss')

    def test_join_submits_deck_and_can_be_edited_and_dropped(self):
        response = self.join(self.alice, display_name='앨리스')
        self.assertEqual(response.status_code, 200, response.data)
        me = response.data['tournament']['me']
        self.assertEqual(me['name'], '앨리스')
        # 고른 덱의 대회용 복사본이 제출된다. 타인의 덱을 세는 copied_decks는 예전 앱을 위해 그대로 둔다.
        submission = TournamentDeckSubmission.objects.get(participant__user=self.alice)
        self.assertEqual(submission.source_deck, self.decks['alice'])
        self.assertEqual([(d['deck_id'], d['is_copy']) for d in me['decks']], [(submission.deck_id, True)])
        self.assertEqual((response.data['copied_decks'], response.data['submitted_copies']), (0, 1))
        self.assertTrue(me['can_drop'])

        # 덱 없이 신청하면 웹 양식과 같은 오류를 돌려준다.
        response = self.join(self.alice, deck_ids=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn('덱', response.data['detail'])

        response = self.client.post(f'{API}/{self.public.id}/drop')
        self.assertTrue(response.data['tournament']['me']['dropped'])
        self.assertFalse(response.data['tournament']['joined'])

    def test_join_copies_other_users_public_deck(self):
        shared = Deck.objects.create(name='공개 덱', author=self.bob, character=self.character, visibility='public')
        response = self.join(self.alice, deck_ids=[shared.id])
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['copied_decks'], 1)
        submission = TournamentDeckSubmission.objects.get(participant__user=self.alice)
        self.assertEqual(submission.deck.author, self.alice)
        # 남의 비공개 덱은 제출할 수 없다.
        self.assertEqual(self.join(self.carol, deck_ids=[self.decks['bob'].id]).status_code, 400)

    def test_unlisted_join_requires_code(self):
        self.unlisted.decklist_required_count = 0
        self.unlisted.save()
        response = self.join(self.alice, tournament=self.unlisted, deck_ids=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn('참가 코드', response.data['detail'])
        response = self.join(self.alice, tournament=self.unlisted, deck_ids=[], join_code=self.unlisted.join_code)
        self.assertEqual(response.status_code, 200, response.data)

    def test_join_is_refused_after_registration(self):
        self.public.status = 'running'
        self.public.save()
        self.assertEqual(self.join(self.alice).status_code, 400)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(f'{API}/{self.public.id}/join', {}, format='json').status_code, 401)

    def test_operator_starts_round_corrects_result_and_finishes(self):
        for user in (self.alice, self.bob):
            self.assertEqual(self.join(user).status_code, 200)

        self.client.force_authenticate(self.alice)
        self.assertEqual(self.client.post(f'{API}/{self.public.id}/rounds', {}, format='json').status_code, 403)

        self.client.force_authenticate(self.host)
        response = self.client.post(f'{API}/{self.public.id}/rounds', {'set_count': 3}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        rounds = response.data['tournament']['rounds']
        self.assertEqual(len(rounds), 1)
        self.assertEqual(rounds[0]['set_count'], 3)
        self.assertFalse(response.data['tournament']['operator']['can_start_round'])
        match = rounds[0]['matches'][0]
        self.assertTrue(match['can_report'])
        self.assertEqual(self.client.post(f'{API}/{self.public.id}/rounds', {}, format='json').status_code, 400)

        path = f'{API}/{self.public.id}/matches/{match["id"]}/result'
        bad = self.client.post(path, {'winner': 'p1', 'player1_score': 0, 'player2_score': 1}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('승자', bad.data['detail'])
        response = self.client.post(path, {'winner': 'p1', 'player1_score': 2, 'player2_score': 1}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        finished_round = response.data['tournament']['rounds'][0]
        self.assertEqual(finished_round['status'], 'finished')
        self.assertEqual(response.data['tournament']['standings'][0]['wins'], 1)
        # 라운드가 끝나면 웹처럼 결과를 고칠 수 없다.
        response = self.client.post(path, {'winner': 'p2', 'player1_score': 1, 'player2_score': 2}, format='json')
        self.assertEqual(response.status_code, 400)

        response = self.client.post(f'{API}/{self.public.id}/finish')
        self.assertEqual(response.data['tournament']['status'], 'finished')
        self.assertIsNotNone(response.data['tournament']['standings'][0]['decks'])

    def test_operator_can_correct_reported_result_while_round_runs(self):
        alice = TournamentParticipant.objects.create(tournament=self.public, user=self.alice)
        bob = TournamentParticipant.objects.create(tournament=self.public, user=self.bob)
        carol = TournamentParticipant.objects.create(tournament=self.public, user=self.carol)
        round_obj = TournamentRound.objects.create(tournament=self.public, number=1, set_count=1)
        match = TournamentMatch.objects.create(round=round_obj, table_no=1, player1=alice, player2=bob)
        TournamentMatch.objects.create(round=round_obj, table_no=2, player1=carol, player2=None)
        self.public.status = 'running'
        self.public.save()
        path = f'{API}/{self.public.id}/matches/{match.id}/result'

        # 참가자(오프라인 대회)는 미제출 경기만, 남의 경기는 못 고친다.
        self.client.force_authenticate(self.carol)
        self.assertEqual(self.client.post(path, {'winner': 'p1', 'player1_score': 1, 'player2_score': 0}, format='json').status_code, 403)
        self.client.force_authenticate(self.alice)
        self.assertEqual(self.client.post(path, {'winner': 'p1', 'player1_score': 1, 'player2_score': 0}, format='json').status_code, 200)
        self.assertEqual(self.client.post(path, {'winner': 'p2', 'player1_score': 0, 'player2_score': 1}, format='json').status_code, 403)

        self.client.force_authenticate(self.host)
        response = self.client.post(path, {'winner': 'p2', 'player1_score': 0, 'player2_score': 1}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        match.refresh_from_db()
        self.assertEqual(match.winner_id, bob.id)

    def test_sudden_death_waits_for_round_time(self):
        alice = TournamentParticipant.objects.create(tournament=self.public, user=self.alice)
        bob = TournamentParticipant.objects.create(tournament=self.public, user=self.bob)
        round_obj = TournamentRound.objects.create(tournament=self.public, number=1, duration_minutes=30)
        TournamentMatch.objects.create(round=round_obj, table_no=1, player1=alice, player2=bob)
        self.client.force_authenticate(self.host)
        path = f'{API}/{self.public.id}/rounds/{round_obj.id}/sudden-death'
        response = self.client.post(path)
        self.assertEqual(response.status_code, 400)
        self.assertIn('라운드 시간', response.data['detail'])

        TournamentRound.objects.filter(pk=round_obj.pk).update(started_at=timezone.now() - timedelta(minutes=31))
        response = self.client.post(path)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data['converted']) + response.data['already'], 1)

    def test_watch_is_for_operators_of_online_tournaments(self):
        alice = TournamentParticipant.objects.create(tournament=self.public, user=self.alice)
        bob = TournamentParticipant.objects.create(tournament=self.public, user=self.bob)
        round_obj = TournamentRound.objects.create(tournament=self.public, number=1)
        match = TournamentMatch.objects.create(round=round_obj, table_no=1, player1=alice, player2=bob)
        path = f'{API}/{self.public.id}/matches/{match.id}/watch'
        self.assertEqual(self.client.post(path).status_code, 403)
        self.client.force_authenticate(self.host)
        response = self.client.post(path)
        self.assertEqual(response.status_code, 400)
        self.assertIn('온라인', response.data['detail'])


class MobileOperatorExtraTests(third_place_tests.OnlineTournamentFixture, TestCase):
    make_tournament = third_place_tests.ThirdPlaceMatchTests.make_tournament
    report = third_place_tests.ThirdPlaceMatchTests.report
    play_semifinal = third_place_tests.ThirdPlaceMatchTests.play_semifinal

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_operator_adds_the_third_place_match_once(self):
        tournament = self.make_tournament()
        losers = self.play_semifinal(tournament)
        operator, url = self.client_for(self.organizer), f'{API}/{tournament.id}'
        self.assertIsNone(operator.get(f'{url}/overview').data['operator']['third_place'])
        third_place_tests.create_round(tournament, third_place_tests.ELIMINATION)
        pair = operator.get(f'{url}/overview').data['operator']['third_place']
        self.assertEqual([pair['p1']['id'], pair['p2']['id']], [p.id for p in losers])

        self.assertEqual(self.client_for(self.guest).post(f'{url}/third-place').status_code, 403)
        response = operator.post(f'{url}/third-place')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['tournament']['operator']['third_place'])
        self.assertEqual([m['third_place'] for m in response.data['tournament']['rounds'][0]['matches']], [False, True])
        self.assertEqual(operator.post(f'{url}/third-place').status_code, 400)

    def test_operator_kicks_only_before_the_start(self):
        tournament = self.make_tournament(players=3)
        operator, url = self.client_for(self.organizer), f'{API}/{tournament.id}'
        kickable = operator.get(f'{url}/overview').data['operator']['kickable']
        self.assertEqual(len(kickable), 3)
        kick = f"{url}/participants/{kickable[2]['id']}/kick"
        self.assertEqual(self.client_for(self.guest).post(kick).status_code, 403)
        response = operator.post(kick)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data['tournament']['operator']['kickable']), 2)

        third_place_tests.create_round(tournament, third_place_tests.ELIMINATION)
        self.assertEqual(operator.get(f'{url}/overview').data['operator']['kickable'], [])
        self.assertEqual(operator.post(f"{url}/participants/{kickable[0]['id']}/kick").status_code, 400)
        self.assertEqual(TournamentParticipant.objects.filter(tournament=tournament).count(), 2)
