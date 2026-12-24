import tempfile
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from card.models import Card, Character
from collection.models import CollectionCard, Pack

BASE = 'https://images.hinoto.kr/lumendb'
EXISTS = 'card.management.commands.update_representative_images.image_exists'


class UpdateRepresentativeImagesTests(TestCase):
    def setUp(self):
        self.character = Character.objects.create(name='세츠메이', description='', group='', datas={}, img='')
        self.packs = {}

    def add_card(self, code, *printings):
        card = Card.objects.create(
            name=code, code=code, character=self.character,
            **{field: f'{BASE}/{size}/{code}.webp' for field, size in
               (('img', 'webp'), ('img_mid', 'webpsm'), ('img_sm', 'webpmin'))},
        )
        for print_code, rare, released in printings:
            pack = Pack.objects.create(name=print_code, code=print_code.split('-')[0], released=released)
            CollectionCard.objects.create(
                card=card, pack=pack, code=print_code, rare=rare,
                image=f'{BASE}/webp/{print_code}.webp', img_sm=f'{BASE}/webpsm/{print_code}.webp',
            )
        return card

    def run_command(self, *args, exists=True):
        with patch(EXISTS, return_value=exists):
            call_command('update_representative_images', *args, stdout=StringIO())

    def apply(self, *args, exists=True):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        backup = str(Path(folder.name) / 'backup.json')
        self.run_command('--apply', '--backup', backup, *args, exists=exists)
        return backup

    def assertImage(self, card, code, small='webpmin'):
        card.refresh_from_db()
        self.assertEqual(
            (card.img, card.img_mid, card.img_sm),
            (f'{BASE}/webp/{code}.webp', f'{BASE}/webpsm/{code}.webp', f'{BASE}/{small}/{code}.webp'),
        )

    def test_prefers_newest_framed_printing_with_original_illustration(self):
        card = self.add_card(
            'ST1-016',
            ('CRS-AT-900', 'SR', date(2025, 2, 12)),
            ('CB01-AT-039', 'SR', date(2025, 8, 26)),
            ('CB02-AT-046', 'N', date(2025, 11, 25)),
            ('DFR-AT-900', 'AN', date(2026, 5, 22)),
        )
        self.apply()
        self.assertImage(card, 'CB01-AT-039')

    def test_preview_changes_nothing_and_backup_restores(self):
        card = self.add_card('ST1-001', ('LMI-AT-015', 'SR', date(2024, 10, 31)))
        self.run_command()
        self.assertImage(card, 'ST1-001')
        backup = self.apply()
        self.assertImage(card, 'LMI-AT-015')
        self.run_command('--restore', backup, '--apply')
        self.assertImage(card, 'ST1-001')

    def test_leaves_new_template_old_reprint_and_unreleased_cards(self):
        new = self.add_card('LMI-AT-001', ('CB03-AT-001', 'N', date(2026, 8, 28)))
        old = self.add_card('ST1-002', ('UNC-AT-900', 'SR', date(2024, 7, 26)))
        future = self.add_card('ST1-003', ('CB05-AT-001', 'N', timezone.localdate() + timedelta(days=1)))
        self.apply()
        self.assertImage(new, 'LMI-AT-001')
        self.assertImage(old, 'ST1-002')
        self.assertImage(future, 'ST1-003')

    def test_full_art_is_optional_and_missing_small_file_uses_middle_size(self):
        card = self.add_card('ST2-003', ('CRS-PR-002', 'EXR', date(2025, 2, 12)))
        self.apply()
        self.assertImage(card, 'ST2-003')
        self.apply('--include-full-art', exists=False)
        self.assertImage(card, 'CRS-PR-002', small='webpsm')
