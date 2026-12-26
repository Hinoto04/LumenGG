import re
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from battlelog.models import SimulatorGameRecord
from card.character_insights import (
    SIMULATOR_STATS_CACHE_KEY,
    build_character_card_summary,
    build_character_decks_and_tournaments,
    build_character_mastery,
    build_character_qna_and_rules,
)
from card.models import Card, Character, CharacterComment
from card.views.character_views import (
    CHARACTER_GRAPH_COLORS,
    GRAPH_MAX_DELTA,
    adjust_character_graph,
    character_detail,
    character_graph_color,
)
from collection.models import Pack
from common.models import UserData
from deck.models import CardInDeck, Deck, DeckLike
from mobile_api.encyclopedia import _character_payload
from qna.models import QNA, QNARelation
from statistic.models import Championship, CSDeck
from tournament.models import Tournament, TournamentDeckSubmission, TournamentParticipant


class CharacterGraphColorTests(SimpleTestCase):
    def test_all_curated_colors_are_valid_hex(self):
        for character_id, color in CHARACTER_GRAPH_COLORS.items():
            self.assertIsInstance(character_id, int)
            self.assertRegex(color, r'^#[0-9a-f]{6}$')

    def test_curated_color_overrides_flat_db_color(self):
        self.assertEqual(character_graph_color(19, '#000000'), CHARACTER_GRAPH_COLORS[19])
        self.assertEqual(character_graph_color(24, '#ffffff'), CHARACTER_GRAPH_COLORS[24])
        self.assertEqual(character_graph_color(14, '#aaaaaa'), CHARACTER_GRAPH_COLORS[14])

    def test_unknown_character_falls_back_to_readable_db_color(self):
        fallback = character_graph_color(999, '#000000')
        self.assertTrue(re.fullmatch(r'#[0-9a-f]{6}', fallback))
        self.assertNotEqual(fallback, '#000000')


class CharacterGraphAdjustmentTests(SimpleTestCase):
    def test_no_comments_preserves_base_graph(self):
        adjusted, meta = adjust_character_graph([9, 8, 7, 5, 6], [])
        self.assertEqual(adjusted, [9, 8, 7, 5, 6])
        self.assertEqual(meta['base'], [9, 8, 7, 5, 6])
        self.assertEqual(meta['deltas'], [0, 0, 0, 0, 0])
        self.assertEqual(meta['counts'], [0, 0, 0, 0, 0])
        self.assertEqual(meta['total_evaluators'], 0)

    def test_few_extreme_votes_only_nudge_slightly(self):
        comments = [
            {'power': 10, 'combo': 10, 'reversal': None, 'safety': 10, 'tempo': 10},
            {'power': 10, 'combo': 10, 'reversal': 10, 'safety': 10, 'tempo': 10},
        ]
        adjusted, meta = adjust_character_graph([6, 6, 6, 6, 6], comments)
        self.assertEqual(adjusted, [6.3, 6.3, 6.2, 6.3, 6.3])
        self.assertEqual(meta['counts'], [2, 2, 1, 2, 2])
        self.assertEqual(meta['total_evaluators'], 2)

    def test_many_votes_are_capped_by_max_delta(self):
        comments = [
            {'power': 10, 'combo': 0, 'reversal': 10, 'safety': 5, 'tempo': -1}
            for _ in range(50)
        ]
        adjusted, meta = adjust_character_graph([5, 5, 5, 5, 5], comments)
        self.assertEqual(adjusted, [6, 4, 6, 5, 5])
        self.assertEqual(meta['deltas'], [GRAPH_MAX_DELTA, -GRAPH_MAX_DELTA, GRAPH_MAX_DELTA, 0, 0])
        self.assertEqual(meta['counts'], [50, 50, 50, 50, 0])

    def test_invalid_or_missing_base_graph_returns_safely(self):
        adjusted, meta = adjust_character_graph(None, [{'power': 8}])
        self.assertEqual(adjusted, [])
        self.assertEqual(meta['total_evaluators'], 0)

    def test_adjusted_value_stays_within_zero_to_ten(self):
        comments = [{'power': 10, 'combo': 0, 'reversal': 10, 'safety': 0, 'tempo': 5} for _ in range(30)]
        adjusted, _meta = adjust_character_graph([10, 0, 9.8, 0.2, 5], comments)
        self.assertEqual(adjusted, [10, 0, 9.9, 0.1, 5])
        edge, _meta = adjust_character_graph([9.95, 0.05, 5, 5, 5], comments)
        self.assertEqual(edge[0], 10)
        self.assertEqual(edge[1], 0)


class CharacterDetailGraphIntegrationTests(TestCase):
    def setUp(self):
        cache.delete(SIMULATOR_STATS_CACHE_KEY)
        today = timezone.localdate()
        pack = Pack.objects.create(name='DFR', code='DFR', released=today - timedelta(days=1))
        self.character = Character.objects.create(
            pk=19,
            name='CMYK',
            description='합주 캐릭터',
            group='루멘콘덴서',
            datas={
                'graph': [6, 6, 6, 6, 6],
                'hand': {'5000': 6, '4000': 7},
                'identity': [],
                'playing': '합주',
            },
            color='#000000',
            img='https://example.invalid/cmyk.webp',
            icon_img='https://example.invalid/cmyk_icon.webp',
            pack=pack,
        )
        self.rival = Character.objects.create(
            pk=4,
            name='델피',
            description='정비 소녀',
            group='뉴트럴',
            datas={'graph': [7, 9, 7, 9, 8], 'identity': [], 'playing': '흘리기'},
            color='#00d9ff',
            img='https://example.invalid/delphi.webp',
            icon_img='https://example.invalid/delphi_icon.webp',
            pack=pack,
        )
        self.user_a = User.objects.create_user(username='eval-a-login')
        UserData.objects.create(user=self.user_a, nickname='장인A', character=self.character)
        self.user_b = User.objects.create_user(username='eval-b-login')
        UserData.objects.create(user=self.user_b, nickname='유저B')
        self.user_c = User.objects.create_user(username='eval-c-login')
        UserData.objects.create(user=self.user_c, nickname='유저C')
        self._seq = 0

    def _record_game(self, *, p1_user, p1_char, p2_user, p2_char, winner, p2_controller='human', turns=6, status=SimulatorGameRecord.STATUS_FINISHED):
        self._seq += 1
        return SimulatorGameRecord.objects.create(
            token=f'tok-{self._seq}',
            player1_user=p1_user,
            player2_user=p2_user,
            player1_name='p1',
            player2_name='p2',
            player1_controller='human',
            player2_controller=p2_controller,
            player1_character={'id': p1_char.id, 'name': p1_char.name},
            player2_character={'id': p2_char.id, 'name': p2_char.name},
            status=status,
            winner=winner,
            turns=turns,
        )

    def test_detail_and_mobile_payload_use_curated_color_and_adjusted_graph(self):
        CharacterComment.objects.create(
            character=self.character, author=self.user_a, comment='빠름',
            power=8, combo=8, reversal=7, safety=6, tempo=8,
        )
        CharacterComment.objects.create(
            character=self.character, author=self.user_b, comment='좋음',
            power=6, combo=7, reversal=5, safety=3, tempo=8,
        )

        detail = character_detail(self.character, 'ko', self.user_a, use_cache=False)
        self.assertEqual(detail['char']['color'], CHARACTER_GRAPH_COLORS[19])
        self.assertEqual(detail['char']['datas']['graph'], [6.1, 6.1, 6, 5.9, 6.2])
        self.assertEqual(detail['graphMeta']['base'], [6, 6, 6, 6, 6])
        self.assertEqual(detail['graphMeta']['total_evaluators'], 2)
        self.assertIn('insights', detail)

        # 원본 모델 인스턴스의 datas와 color는 변하지 않아야 한다.
        self.character.refresh_from_db()
        self.assertEqual(self.character.datas['graph'], [6, 6, 6, 6, 6])
        self.assertEqual(self.character.color, '#000000')

        payload = _character_payload(self.character, 'ko', self.user_a)
        self.assertEqual(payload['color'], CHARACTER_GRAPH_COLORS[19])
        self.assertEqual(payload['graph'], [6.1, 6.1, 6, 5.9, 6.2])

    def test_mastery_ranking_filters_ai_self_play_and_ranks_with_wilson_lower_bound(self):
        # 장인A: 대인전 10승 2패 (상대 델피) -> 높은 윌슨 하한
        for _ in range(10):
            self._record_game(p1_user=self.user_a, p1_char=self.character, p2_user=self.user_b, p2_char=self.rival, winner='p1', turns=5)
        for _ in range(2):
            self._record_game(p1_user=self.user_a, p1_char=self.character, p2_user=self.user_b, p2_char=self.rival, winner='p2', turns=7)
        # 유저B: 대인전 2승 0패 -> 최소 5판 미만이라 PvP 랭킹 제외
        for _ in range(2):
            self._record_game(p1_user=self.user_b, p1_char=self.character, p2_user=self.user_c, p2_char=self.rival, winner='p1')
        # 유저B: AI전 5승 0패 -> AI 포함 탭에서는 랭킹 진입
        for _ in range(5):
            self._record_game(p1_user=self.user_b, p1_char=self.character, p2_user=None, p2_char=self.rival, winner='p1', p2_controller='ai')
        # 유저C: 대인전 1승 4패 (장인A 대비 낮은 윌슨 하한)
        self._record_game(p1_user=self.user_c, p1_char=self.character, p2_user=self.user_a, p2_char=self.rival, winner='p1')
        for _ in range(4):
            self._record_game(p1_user=self.user_c, p1_char=self.character, p2_user=self.user_a, p2_char=self.rival, winner='p2')
        # 미러전: 캐릭터 종합 승률에서는 빠지고 mirrors에 잡히며, 개인 장인 랭킹에는 포함된다.
        self._record_game(p1_user=self.user_a, p1_char=self.character, p2_user=self.user_c, p2_char=self.character, winner='p1')
        # 본인끼리 둔 게임과 중단 게임은 제외한다.
        self._record_game(p1_user=self.user_a, p1_char=self.character, p2_user=self.user_a, p2_char=self.rival, winner='p1')
        self._record_game(p1_user=self.user_a, p1_char=self.character, p2_user=self.user_b, p2_char=self.rival, winner='p1', status=SimulatorGameRecord.STATUS_ABANDONED)

        mastery = build_character_mastery(self.character.id, 'ko', use_cache=False)
        self.assertEqual([row['name'] for row in mastery['pvp']], ['장인A', '유저C'])
        self.assertEqual(mastery['pvp'][0]['wins'], 11)
        self.assertEqual(mastery['pvp'][0]['losses'], 2)
        self.assertEqual(mastery['pvp'][0]['icon_img'], 'https://example.invalid/cmyk_icon.webp')
        self.assertNotIn('eval-a-login', mastery['pvp'][0]['name'])
        self.assertEqual([row['name'] for row in mastery['all']], ['유저B', '장인A', '유저C'])
        self.assertEqual(mastery['summary']['mirrors'], 2)
        self.assertEqual(mastery['summary']['wins'], 13)
        self.assertEqual(mastery['summary']['losses'], 6)
        self.assertEqual(mastery['rivals'][0]['character_id'], self.rival.id)

    def test_card_summary_decks_tournaments_and_qna(self):
        passive = Card.objects.create(name='잼 데이', code='DFR-PS-1', character=self.character, type='특성', text='합주한다')
        cards = [
            Card.objects.create(
                name=f'공격{i}', code=f'DFR-AT-{i:03}', character=self.character,
                type='공격', pos=('상단' if i < 10 else '중단' if i < 16 else '하단'),
                frame=6 + (i % 3), damage=400 + (i % 2) * 200, ultimate=(i == 0),
            )
            for i in range(20)
        ]
        summary = build_character_card_summary(self.character, 'ko')
        self.assertEqual(summary['total'], 20)
        self.assertEqual(summary['ultimate_count'], 1)
        self.assertEqual(summary['types']['passive'], 1)
        self.assertEqual([p['count'] for p in summary['positions']], [10, 6, 4])
        self.assertEqual(summary['avg_frame'], 7.0)
        self.assertEqual(summary['avg_damage'], 500)

        public_deck = Deck.objects.create(name='공개 합주', author=self.user_a, character=self.character, visibility=Deck.VISIBILITY_PUBLIC)
        private_deck = Deck.objects.create(name='비밀 합주', author=self.user_a, character=self.character, visibility=Deck.VISIBILITY_PRIVATE)
        CardInDeck.objects.bulk_create([CardInDeck(deck=public_deck, card=card, count=1) for card in cards])
        CardInDeck.objects.create(deck=public_deck, card=passive, count=1)
        DeckLike.objects.create(deck=public_deck, author=self.user_b, like=True)

        cs = Championship.objects.create(name='테스트 CS', description='', datetime=timezone.localdate())
        CSDeck.objects.create(cs=cs, deck=public_deck, place_num=1, user_model=self.user_a)
        CSDeck.objects.create(cs=cs, deck=private_deck, place_num=2, user='외부인')

        cup = Tournament.objects.create(name='공개 대회', organizer=self.user_a, visibility=Tournament.VISIBILITY_PUBLIC)
        entry = TournamentParticipant.objects.create(tournament=cup, user=self.user_a)
        TournamentDeckSubmission.objects.create(participant=entry, deck=public_deck, slot=1)

        meta = build_character_decks_and_tournaments(self.character, 'ko')
        self.assertEqual(meta['deck_count'], 1)
        self.assertEqual(meta['qualified_deck_count'], 1)
        self.assertEqual(meta['decks'][0]['name'], '공개 합주')
        self.assertEqual(meta['decks'][0]['likes'], 1)
        self.assertEqual(len(meta['top_cards']), 5)
        self.assertEqual(meta['cs_total'], 2)
        self.assertEqual(meta['submission_count'], 1)
        self.assertTrue(meta['tournaments'][0]['deck_url'])
        self.assertEqual(meta['tournaments'][1]['deck_url'], '')

        qna = QNA.objects.create(title='합주 판정 질문', question='Q', answer='A', faq=True)
        QNARelation.objects.create(qna=qna, card=cards[0])
        refs = build_character_qna_and_rules(self.character, 'ko', identity_card_ids=[cards[0].id])
        self.assertEqual(refs['qnas'][0]['title'], '합주 판정 질문')
        self.assertTrue(refs['qnas'][0]['faq'])

    def test_character_page_and_comment_delete_endpoint(self):
        CharacterComment.objects.create(character=self.character, author=self.user_a, comment='내 글', power=7)
        CharacterComment.objects.create(character=self.character, author=self.user_b, comment='남의 글', power=8)

        page = self.client.get(reverse('card:character'), {'id': self.character.id})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '시뮬레이터 장인 랭킹')
        self.assertContains(page, 'data-delete-comment-url')

        detail_resp = self.client.get(reverse('card:charDetail', args=[self.character.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertIn('insights', detail_resp.json())

        # 비로그인 삭제는 401
        self.assertEqual(self.client.post(reverse('card:deleteCharComment'), {'character': self.character.id}).status_code, 401)
        self.client.force_login(self.user_a)
        self.assertEqual(self.client.post(reverse('card:deleteCharComment'), {'character': 'bad'}).status_code, 400)
        deleted = self.client.post(reverse('card:deleteCharComment'), {'character': self.character.id})
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()['deleted'])
        # 다른 사용자의 코멘트는 그대로 남아 있어야 한다.
        self.assertEqual(CharacterComment.objects.filter(character=self.character).count(), 1)
        self.assertEqual(CharacterComment.objects.get(character=self.character).author, self.user_b)
