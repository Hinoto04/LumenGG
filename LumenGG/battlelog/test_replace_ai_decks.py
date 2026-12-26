"""AI 덱 교체 명령(replace_ai_decks): 미리보기, 저장, 되돌리기, 설정에서 없는 카드의 규칙 빼기."""
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from battlelog.game.ai_profile import parse_profile_text
from battlelog.management.commands.replace_ai_decks import prune_profile_text
from battlelog.models import SimulatorAIDeck
from card.models import Card, Character
from deck.models import CardInDeck, Deck, Regulation, RegulationVersion

PROFILE = '''# 머리말
style = "aggressive"

# ── 레디 ──

# 초반에 쓴다
[[situation]]
name = "초반"
when = { action = ["ready"], turn_max = 2 }
prefer = { "T-01" = 3, "T-02" = -1 }

# 이 규칙만의 설명
[[situation]]
name = "사라질 규칙"
prefer = { "T-02" = 2 }

[[situation]]
name = "가중치는 남는 규칙"
prefer = { "T-02" = 2 }
weights = { card_defense = 1.0 }

[[combo]]
name = "남는 콤보"
cards = ["T-01", "T-03"]

[[combo]]
name = "사라질 콤보"
cards = ["T-01", "T-02"]

[[effect]]
name = "들고 있을 때"
card = "T-01"
when = { i_hold = ["T-02", "T-03"] }
use = true

[prefer]
"T-02" = 1
"T-03" = 2

[safety]
avoid_certain_loss = true
'''


class PruneProfileTests(SimpleTestCase):
    def test_only_rules_about_missing_cards_are_dropped(self):
        codes = {'T-01', 'T-03', 'T-04'}
        text, dropped = prune_profile_text(PROFILE, codes)
        profile = parse_profile_text(text, allowed_codes=codes)

        self.assertEqual([s['name'] for s in profile['situations']], ['초반', '가중치는 남는 규칙'])
        self.assertEqual(profile['situations'][0]['prefer'], {'T-01': 3})
        self.assertEqual([c['name'] for c in profile['combos']], ['남는 콤보'])
        self.assertEqual(profile['effects'][0]['when'], {'i_hold': ['T-03']})
        self.assertEqual(profile['prefer'], {'T-03': 2})
        self.assertIn('# 초반에 쓴다', text)
        self.assertNotIn('이 규칙만의 설명', text)
        self.assertEqual(len(dropped), 6)

    def test_a_profile_that_fits_stays_the_same(self):
        self.assertEqual(prune_profile_text(PROFILE, {'T-01', 'T-02', 'T-03'}), (PROFILE, []))


class ReplaceAIDeckTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser('운영자', password='pw')
        other = User.objects.create_user('다른 사람', password='pw')
        self.character = Character.objects.create(name='시험', datas={'hand': {'5000': 5}})
        make = lambda code, **fields: Card.objects.create(**{
            'name': f'카드 {code}', 'code': code, 'character': self.character, 'type': '공격', 'frame': 5, 'damage': 300, 'pos': '상단', **fields,
        })
        self.trait = make('T-PS', type='특성', frame=None, damage=None, pos=None)
        self.cards = [make(f'T-{index:02d}') for index in range(23)]
        self.version = RegulationVersion.objects.create(
            regulation=Regulation.objects.create(name='금제'), version='1', rules={'bans': [{'card_ids': [self.cards[22].id], 'scope': 'registered'}]},
        )
        mine = self.deck(self.owner, range(20))
        SimulatorAIDeck.objects.create(name='운영자 AI', deck=mine, profile_text='')
        self.old = self.deck(other, range(20))
        self.ai = SimulatorAIDeck.objects.create(name='AI', deck=self.old, profile_text='[prefer]\n"T-01" = 2\n"T-05" = 1\n')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def deck(self, author, numbers):
        deck = Deck.objects.create(name='덱', author=author, character=self.character, trait_card=self.trait, regulation_version=self.version)
        CardInDeck.objects.bulk_create([
            CardInDeck(deck=deck, card=self.cards[n], count=1, hand=1 if i < 5 else 0, side=1 if i >= 14 else 0) for i, n in enumerate(numbers)
        ])
        return deck

    def run_command(self, numbers, *flags):
        path = self.folder / 'swap.json'
        path.write_text(json.dumps([{'ai_deck': self.ai.id, 'trait_code': 'T-PS', 'ultimate_code': None, 'note': '시험 교체', 'entries': [
            {'code': f'T-{n:02d}', 'count': 1, 'hand': 1 if i < 5 else 0, 'side': 1 if i >= 14 else 0} for i, n in enumerate(numbers)
        ]}]), encoding='utf-8')
        out = StringIO()
        call_command('replace_ai_decks', str(path), *flags, stdout=out)
        return out.getvalue()

    NEW = [0, 20, *range(2, 20)]          # T-01 대신 T-20

    def test_preview_only_reads(self):
        with CaptureQueriesContext(connection) as queries:
            out = self.run_command(self.NEW)

        self.assertEqual([q['sql'][:80] for q in queries if not q['sql'].startswith('SELECT')], [])

        self.assertIn('뺌: 카드 T-01', out)
        self.assertIn('넣음: 카드 T-20(손패 1)', out)
        self.assertIn('선호 T-01', out)
        self.assertIn('미리보기', out)
        self.ai.refresh_from_db()
        self.assertEqual((self.ai.deck_id, Deck.objects.count()), (self.old.id, 2))
        with self.assertRaisesMessage(CommandError, '--backup'):
            self.run_command(self.NEW, '--apply')

    def test_apply_makes_a_private_copy_and_restore_brings_the_old_deck_back(self):
        backup, before = self.folder / 'back.json', self.ai.profile_text
        self.run_command(self.NEW, '--apply', '--backup', str(backup))

        self.ai.refresh_from_db()
        deck = self.ai.deck
        self.assertNotEqual(deck.id, self.old.id)
        self.assertEqual((deck.author, deck.visibility, deck.private, deck.regulation_version), (self.owner, 'private', True, self.version))
        rows = {row.card.code: (row.count, row.hand, row.side) for row in deck.cids.select_related('card')}
        self.assertEqual((len(rows), rows['T-20'], rows['T-19']), (20, (1, 1, 0), (1, 0, 1)))
        self.assertNotIn('T-01', rows)
        self.assertEqual(self.ai.profile(check_codes=True)['prefer'], {'T-05': 1})
        self.assertEqual(self.old.cids.count(), 20)          # 다른 사람의 덱은 그대로

        call_command('replace_ai_decks', str(backup), '--restore', '--apply', stdout=StringIO())
        self.ai.refresh_from_db()
        self.assertEqual((self.ai.deck_id, self.ai.profile_text), (self.old.id, before))

    def test_a_banned_card_stops_everything(self):
        with self.assertRaisesMessage(CommandError, '덱 검사에 걸렸습니다'):
            self.run_command([22, *range(1, 20)], '--apply', '--backup', str(self.folder / 'b.json'))

        self.ai.refresh_from_db()
        self.assertEqual((self.ai.deck_id, Deck.objects.count()), (self.old.id, 2))
        self.assertFalse((self.folder / 'b.json').exists())
