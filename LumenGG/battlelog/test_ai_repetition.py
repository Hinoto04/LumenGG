"""상대 반복 읽기: 상대가 최근 배틀에 거듭 낸 카드에 대한 최선 대응을 레디 행렬 균형에 섞는다.

AI 대 AI 감사(2026-12-02): FP 열세에서 균형은 다운 가드와 니야아앙을 반반 섞었는데, 상대 AI가
배드맨 퍼니시(중단)만 거듭 내서 다운 가드가 세 번 연속 맞는 일이 많았다.
"""

from django.test import SimpleTestCase

from .game.ai_matrix import read_repetition, recent_column_weights


def memory(*codes):
    return {'memory': {'rival_recent_readies': list(codes)}}


class RecentColumnWeightTests(SimpleTestCase):
    def setUp(self):
        self.options = [{'code': 'MID'}, {'code': 'LOW'}, {'code': 'GUARD'}]

    def test_recent_readies_weigh_more(self):
        weights = recent_column_weights(memory('LOW', 'MID', 'MID'), self.options)

        self.assertEqual(weights, [1.5, 0.25, 0.0])

    def test_cards_the_rival_cannot_ready_now_are_ignored(self):
        self.assertEqual(recent_column_weights(memory('GONE', 'GONE'), self.options), [0.0, 0.0, 0.0])
        self.assertEqual(recent_column_weights({}, self.options), [0.0, 0.0, 0.0])


class ReadRepetitionTests(SimpleTestCase):
    # 행: 다운 가드(중단에 짐), 니야아앙(중단을 막음). 열: 중단 공격, 하단 공격.
    MATRIX = [[-2.0, 1.0], [0.7, -1.3]]

    def test_no_history_keeps_the_equilibrium(self):
        self.assertEqual(read_repetition(self.MATRIX, [0.5, 0.5], [0.0, 0.0]), ([0.5, 0.5], 0.0))

    def test_repeated_mid_attack_shifts_to_the_answer(self):
        mixed, share = read_repetition(self.MATRIX, [0.5, 0.5], [1.75, 0.0])

        self.assertAlmostEqual(share, 1.75 / 3.75)
        self.assertGreater(mixed[1], 0.7)
        self.assertAlmostEqual(sum(mixed), 1.0)

    def test_profile_strength(self):
        from .game.ai_profile import normalize_profile, ProfileError

        self.assertEqual(read_repetition(self.MATRIX, [0.5, 0.5], [1.75, 0.0], 0.0), ([0.5, 0.5], 0.0))
        self.assertEqual(normalize_profile({})['ready'], {'repetition': 0.0})
        self.assertEqual(normalize_profile({'ready': {'repetition': 2}})['ready'], {'repetition': 2.0})
        with self.assertRaises(ProfileError):
            normalize_profile({'ready': {'repetition': -1}})
