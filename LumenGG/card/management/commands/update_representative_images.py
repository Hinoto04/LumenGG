"""옛 템플릿인 카드의 대표 이미지를 새 템플릿 재록판 이미지로 바꾼다.

옛 템플릿은 위치 판정이 오른쪽 위에 있는 ST1~ST6·AWL·UNC 팩의 이미지다. LMI 팩부터
위치 판정이 속도와 함께 왼쪽 위로 옮겨졌다. 대표 이미지가 이미 새 템플릿이면 건드리지 않는다.
"""
import json
import re
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from card.models import Card
from collection.models import CollectionCard

OLD_TEMPLATE_CODE = re.compile(r'^(ST[1-6]|AWL|UNC)-')
# 일반 테두리판은 N이나 SR로도 나온다. 나머지는 그림이 카드 전체를 덮는 풀아트다.
FRAMED_RARES = {'N', 'SR'}
# 일반 테두리판이지만 원래 카드와 다른 그림을 쓰는 재록. 원래 그림의 재록이 있으면 그쪽을 쓴다.
ALTERNATE_ILLUSTRATIONS = {
    'CB01-AT-002', 'CB01-AT-003', 'CB01-AT-004', 'CB01-AT-005',
    'CB02-AT-046', 'CB02-AT-047', 'CB02-AT-048', 'CB02-AT-049', 'CB02-AT-050',
}
IMAGE_FIELDS = ('img', 'img_mid', 'img_sm')


def image_code(url):
    return PurePosixPath(urlparse(url or '').path).stem


def is_old_template(url):
    return bool(OLD_TEMPLATE_CODE.match(image_code(url)))


def choose_printing(printings, *, include_full_art=False):
    """새 템플릿 판본 중 대표로 쓸 것을 고른다.

    일반 테두리판 → 원래 그림 → 최근에 나온 판본(문구가 최신) 순으로 우선한다.
    """
    today = timezone.localdate()
    by_image = {}
    for printing in printings:
        released = printing.pack.released if printing.pack else None
        if not printing.image or is_old_template(printing.image) or not released or released > today:
            continue
        by_image.setdefault(printing.image, []).append(printing)

    choices = []
    for group in by_image.values():
        framed = any(printing.rare in FRAMED_RARES for printing in group)
        if not framed and not include_full_art:
            continue
        newest = max(group, key=lambda printing: printing.pack.released)
        original = image_code(newest.image) not in ALTERNATE_ILLUSTRATIONS
        choices.append(((framed, original, newest.pack.released, newest.code), newest))
    return max(choices, key=lambda choice: choice[0])[1] if choices else None


def image_exists(url):
    request = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status == 200
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def image_values(printing):
    middle = printing.img_sm or printing.image
    small = middle.replace('/webpsm/', '/webpmin/')
    # 예전 프로모·챔피언십 판본은 가장 작은 크기의 파일이 없다.
    if small != middle and not image_exists(small):
        small = middle
    return {'img': printing.image, 'img_mid': middle, 'img_sm': small}


class Command(BaseCommand):
    help = '옛 템플릿 카드의 대표 이미지를 새 템플릿 재록판으로 바꾼다. --apply가 없으면 미리보기만 한다.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='DB에 반영한다.')
        parser.add_argument('--include-full-art', action='store_true', help='풀아트 재록만 있는 카드도 바꾼다.')
        parser.add_argument('--backup', help='이전 값을 저장할 JSON 경로(기본: 저장소의 .temp 폴더)')
        parser.add_argument('--restore', help='백업 JSON의 값으로 되돌린다. --apply와 함께 쓴다.')

    def handle(self, *args, **options):
        if options['restore']:
            changes = self.restore_changes(options['restore'])
        else:
            changes = self.find_changes(options['include_full_art'])
        for card, values in changes:
            self.stdout.write(f"{card.code} {card.name}: {image_code(card.img)} → {image_code(values['img'])}")
        self.stdout.write(f'대상 {len(changes)}장')
        if not options['apply']:
            self.stdout.write('미리보기입니다. 반영하려면 --apply를 붙이세요.')
            return
        if not changes:
            return
        if not options['restore']:
            self.stdout.write(f"이전 값: {self.write_backup(changes, options['backup'])}")
        with transaction.atomic():
            for card, values in changes:
                Card.objects.filter(pk=card.pk).update(**values)
        self.stdout.write(self.style.SUCCESS(f'{len(changes)}장을 반영했습니다.'))

    def find_changes(self, include_full_art):
        printings = {}
        for printing in CollectionCard.objects.filter(card__isnull=False).select_related('pack'):
            printings.setdefault(printing.card_id, []).append(printing)
        changes = []
        for card in Card.objects.order_by('id'):
            if not is_old_template(card.img):
                continue
            printing = choose_printing(printings.get(card.pk, []), include_full_art=include_full_art)
            if printing:
                changes.append((card, image_values(printing)))
        return changes

    def restore_changes(self, path):
        try:
            saved = {row['id']: row for row in json.loads(Path(path).read_text(encoding='utf-8'))}
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise CommandError(f'백업을 읽지 못했습니다: {error}') from error
        return [
            (card, {field: saved[card.pk][field] for field in IMAGE_FIELDS})
            for card in Card.objects.filter(pk__in=saved).order_by('id')
        ]

    def write_backup(self, changes, path):
        if path:
            target = Path(path)
        else:
            stamp = timezone.localtime().strftime('%Y%m%d-%H%M%S')
            target = Path(settings.BASE_DIR).parent / '.temp' / f'representative-images-{stamp}.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = [{'id': card.pk, **{field: getattr(card, field) for field in IMAGE_FIELDS}} for card, _ in changes]
        target.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
        return target
