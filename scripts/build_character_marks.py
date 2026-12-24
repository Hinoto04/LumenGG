"""기술 카드의 효과 글 뒤에 깔린 캐릭터 마크 → scripts/assets/marks/<캐릭터 id>.png (검은 바탕에 흰 마크)

새 디자인의 카드는 효과 글 뒤에 그 캐릭터의 마크가 흐리게 깔려 있다. 글자는 카드마다 자리가 다르므로 같은 캐릭터의 카드를
여러 장 겹치면 글자를 지우고 마크만 남길 수 있다. 결과는 비전서(scripts/build_tome_art.py)의 문양으로 쓴다.

카드 목록은 개발용 묶음에서 읽는다. 새 캐릭터가 나오면 묶음을 새로 받은 뒤(scripts/serve-play-dev.ps1 -Refresh) 그 캐릭터만 만든다.

  .venv\\Scripts\\python.exe scripts\\build_character_marks.py --only 25 --preview .temp\\marks.png
"""

import argparse
import io
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / '.temp' / 'play-dev' / 'bundle.json'
OUT = ROOT / 'scripts' / 'assets' / 'marks'
CARD = (980, 1330)
# 마크가 깔린 자리(CARD 크기 기준)
BOX = (210, 922, 770, 1200)
# 그 자리의 밝기: 바탕, 마크, 이보다 밝으면 글자
GROUND, LEVEL, TEXT = 6, 57, 72
SHIFT = 5
# 이보다 작은 조각은 글자 자국으로 본다. 마크 자체에 더 작은 조각이 있거나(루트의 볼트, 레브의 빛살) 큰 자국이 남는 캐릭터는 따로 정한다.
SMALLEST = 45
SMALLEST_BY_CHARACTER = {3: 20, 10: 12, 19: 120}
NEUTRAL_CHARACTER_ID = 1
# 예전 디자인에는 마크가 깔려 있지 않다. 재록판 그림을 쓰는 카드가 있어 카드 코드가 아니라 그림 이름으로 가린다.
OLD_DESIGN = re.compile(r'/(ST\d|AWL|UNC)-[^/]*$')
SIZE = 512
SCALE = 4


def card_images(path):
    """캐릭터 id → 새 디자인 카드의 그림 주소"""
    found = {}
    for card in json.loads(path.read_text(encoding='utf-8'))['cards']:
        fields = card['fields']
        url, character = fields.get('img') or '', fields.get('character')
        if character and character != NEUTRAL_CHARACTER_ID and url and not OLD_DESIGN.search(url) and fields.get('type') != '토큰':
            found.setdefault(character, set()).add(url)
    return found


def region(url):
    """카드에서 마크가 깔린 자리의 밝기. 크기 비율이나 바탕이 다른 그림(풀아트 등)은 None."""
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    image = Image.open(io.BytesIO(urllib.request.urlopen(request, timeout=30).read())).convert('L')
    if abs(image.width / image.height - CARD[0] / CARD[1]) > .01:
        return None
    pixels = np.asarray(image.resize(CARD, Image.Resampling.LANCZOS).crop(BOX), dtype=np.float32)
    return pixels if np.median(pixels) < 40 else None


def shifted(layer, dx, dy):
    return np.roll(layer, (dy, dx), axis=(0, 1))


def aligned(layers):
    """카드마다 인쇄 자리가 몇 픽셀씩 다르므로 겹치기 전에 맞춘다. 마크가 다른 자리에 있는 그림은 뺀다."""
    # 글자(밝은 값)는 견주지 않는다.
    marks = [np.where(layer > TEXT, GROUND, layer) for layer in layers]
    guide = np.median(marks, axis=0)
    steps = [(dx, dy) for dx in range(-SHIFT, SHIFT + 1) for dy in range(-SHIFT, SHIFT + 1)]
    for _ in range(2):
        best = [min(steps, key=lambda step: np.abs(shifted(mark, *step) - guide)[::2, ::2].mean()) for mark in marks]
        guide = np.median([shifted(mark, *step) for mark, step in zip(marks, best)], axis=0)
    return [shifted(layer, *step) for layer, step in zip(layers, best)]


def drop_specks(solid, smallest):
    """남은 글자·숫자 자국을 지운다: 납작한 줄과 ``smallest``보다 작은 조각."""
    left, keep = solid.copy(), np.zeros_like(solid)
    while left.any():
        stack = [tuple(np.argwhere(left)[0])]
        left[stack[0]] = False
        piece = []
        while stack:
            y, x = stack.pop()
            piece.append((y, x))
            for near in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= near[0] < left.shape[0] and 0 <= near[1] < left.shape[1] and left[near]:
                    left[near] = False
                    stack.append(near)
        height, width = np.ptp(piece, axis=0) + 1
        if len(piece) >= smallest and not (height < 8 and width > height * 6):
            keep[tuple(np.transpose(piece))] = True
    return keep


def clean_mark(layers, smallest):
    few = len(layers) < 6
    stack = np.stack(layers if few else aligned(layers))
    if few:  # 카드가 몇 장뿐이면 중간값에 글자가 남으므로 가장 어두운 값을 쓴다.
        level = stack.min(axis=0)
    else:
        # 모든 카드에서 글자인 점은 남은 값이 없으므로 가장 어두운 값을 하나 둔다.
        level = np.nanmedian(np.where((stack > TEXT) & (stack > stack.min(axis=0)), np.nan, stack), axis=0)
    mark = np.clip((level - GROUND) / (LEVEL - GROUND), 0, 1)
    keep = drop_specks(mark > .4, 200 if few else smallest)
    grown = np.asarray(Image.fromarray(keep).convert('L').filter(ImageFilter.MaxFilter(3))) > 0
    image = Image.fromarray((mark * grown * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(3))
    image = image.resize((image.width * SCALE, image.height * SCALE), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(SCALE * .7))
    return np.clip((np.asarray(image, dtype=np.float32) / 255 - .46) * 6 + .5, 0, 1)


def square(mark):
    """마크를 가운데에 둔 정사각형"""
    ys, xs = np.nonzero(mark > .5)
    side = round(max(np.ptp(xs), np.ptp(ys)) * 1.08)
    canvas = Image.new('L', (side, side))
    picture = Image.fromarray((mark * 255).astype(np.uint8)).crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    canvas.paste(picture, ((side - picture.width) // 2, (side - picture.height) // 2))
    return canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', type=int, metavar='ID', help='이 캐릭터만 만든다')
    parser.add_argument('--bundle', type=Path, default=BUNDLE)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--preview', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    images = {pk: sorted(urls) for pk, urls in sorted(card_images(args.bundle).items()) if not args.only or pk in args.only}
    marks = {}
    with ThreadPoolExecutor(8) as pool:
        for pk, urls in images.items():
            layers = [layer for layer in pool.map(region, urls) if layer is not None]
            marks[pk] = square(clean_mark(layers, SMALLEST_BY_CHARACTER.get(pk, SMALLEST)))
            marks[pk].save(args.out / f'{pk}.png', optimize=True)
            print(f'{pk}: 카드 {len(layers)}장')
    if args.preview:
        sheet = Image.new('L', (5 * 300, -(-len(marks) // 5) * 300), 60)
        for index, mark in enumerate(marks.values()):
            sheet.paste(mark.resize((294, 294), Image.Resampling.LANCZOS), (index % 5 * 300 + 3, index // 5 * 300 + 3))
        sheet.save(args.preview)


if __name__ == '__main__':
    main()
