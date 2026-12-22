import tomllib
from pathlib import Path

from django.test import SimpleTestCase

from .game.combo_book import ComboBookError, load_book, parse_book, parse_condition

CARDS = {
    'UNC-AT-038': {'code': 'UNC-AT-038', 'name': '퀵 악센트', 'character_id': 7},
    'CB04-AT-041': {'code': 'CB04-AT-041', 'name': '더스트 스윕', 'character_id': 1},
    'ST6-006': {'code': 'ST6-006', 'name': '푸에테 앙 루멘', 'character_id': 7},
    'ST2-001': {'code': 'ST2-001', 'name': '루트킷', 'character_id': 3},
}
CHARACTERS = {'1': {'name': '세츠메이'}, '3': {'name': '루트'}, '7': {'name': '비올라'}}

BOOK = '''
character = "비올라"

[[combo]]
name = "기본"
condition = "FP 3 이상"
route = ["퀵 악센트 (6속도)", "10속도", "더스트 스윕 | 푸에테 앙 루멘 | 12속도 이상 중단 공격", "#콤보 시동기 하단"]
note = "비고"

[[combo]]
name = "틀린 카드"
route = ["퀵 악센트", "없는 카드"]

[[combo]]
name = "다른 캐릭터"
route = ["루트킷"]
'''


class ComboBookTests(SimpleTestCase):
    def test_parses_names_conditions_and_alternatives(self):
        book, errors = parse_book(tomllib.loads(BOOK), CARDS, CHARACTERS)

        self.assertEqual(book.character_id, 7)
        self.assertEqual(len(book.combos), 1)
        combo = book.combos[0]
        self.assertEqual(combo.conditions, ['FP 3 이상'])
        self.assertEqual(combo.note, '비고')
        first, any_ten, third, fourth = combo.route
        self.assertEqual(first[0].codes, ('UNC-AT-038',))
        self.assertEqual((first[0].condition.speed_min, first[0].condition.speed_max), (6, 6))
        self.assertEqual(any_ten[0].codes, ())
        self.assertEqual(any_ten[0].condition.speed_min, 10)
        self.assertEqual([option.codes for option in third], [('CB04-AT-041',), ('ST6-006',), ()])
        self.assertEqual(third[2].condition.speed_min, 12)
        self.assertIsNone(third[2].condition.speed_max)
        self.assertEqual(third[2].condition.positions, ('중단',))
        self.assertEqual(fourth[0].condition.keywords, ('콤보 시동기',))
        self.assertEqual(fourth[0].condition.positions, ('하단',))

        self.assertEqual(len(errors), 2)
        self.assertIn('2번째 칸', errors[0])
        self.assertIn('없는 카드', errors[0])
        self.assertIn('다른 캐릭터의 카드', errors[1])

    def test_chimera_may_use_other_characters_attacks_except_ultimates(self):
        cards = {
            'A': {'code': 'A', 'name': '루트킷', 'character_id': 3, 'type': '공격', 'ultimate': False},
            'B': {'code': 'B', 'name': '남의 수비', 'character_id': 3, 'type': '수비', 'ultimate': False},
            'C': {'code': 'C', 'name': '남의 얼티밋', 'character_id': 3, 'type': '공격', 'ultimate': True},
        }
        combos = [{'name': card['name'], 'route': [card['name']]} for card in cards.values()]

        book, errors = parse_book({'character': '키메라', 'combo': combos}, cards, {'15': {'name': '키메라'}})

        self.assertEqual([combo.name for combo in book.combos], ['루트킷'])
        self.assertEqual(len(errors), 2)

    def test_condition_words(self):
        condition = parse_condition('9~11속도 하단 공격')
        self.assertEqual((condition.speed_min, condition.speed_max), (9, 11))
        self.assertEqual(condition.card_types, ('공격',))
        self.assertEqual(parse_condition('12속도 이하').speed_max, 12)
        self.assertTrue(parse_condition('아무 카드').is_empty())
        with self.assertRaises(ComboBookError):
            parse_condition('11~9속도')
        with self.assertRaises(ComboBookError):
            parse_condition('빠른 카드')

    def test_unknown_field_is_reported(self):
        _, errors = parse_book({'character': '비올라', 'combo': [{'name': 'a', 'route': ['10속도'], 'memo': 'x'}]},
                               CARDS, CHARACTERS)
        self.assertIn('memo', errors[0])

    def test_character_files_parse(self):
        # 여기에는 카드 목록이 없다. 조건으로 읽히지 않는 칸은 카드 이름으로 보고 형식만 확인한다.
        # 이름이 실제 카드인지는 combo_routes.py check가 대전 묶음으로 검사한다.
        def names(path):
            for combo in tomllib.loads(path.read_text(encoding='utf-8')).get('combo') or []:
                for option in (part.strip() for step in combo['route'] for part in step.split('|')):
                    try:
                        parse_condition(option)
                    except ComboBookError:
                        yield option.split(' (')[0]

        directory = Path(__file__).resolve().parents[2] / 'docs' / 'characters' / 'combos'
        paths = sorted(directory.glob('*.toml'))
        self.assertTrue(paths)
        for path in paths:
            cards = {name: {'code': name, 'name': name} for name in names(path)}
            book, errors = load_book(path, cards, None)
            self.assertEqual(errors, [], path.name)
            self.assertEqual(book.character, path.stem)
