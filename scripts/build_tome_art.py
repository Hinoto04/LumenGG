"""비전서(튜토리얼 제작자 보상) 그림 두 장 → 캐릭터마다 카드 뒷면과 프로필 패널 한 장씩

제미나이에서 받은 그림을 .temp/gemini-art/에 tome_cover.png(책 표지), tome_pages.png(펼친 책)로 넣고 돌린다(jpg·webp도 된다).
프롬프트는 docs/gemini/PROFILE_TOME.md이다. 결과가 있는 캐릭터 것만 사이트에 나타난다(서버를 다시 시작해야 읽는다).

  .venv\\Scripts\\python.exe scripts\\build_tome_art.py --preview .temp\\tome.png          # 있는 그림으로 전부
  .venv\\Scripts\\python.exe scripts\\build_tome_art.py --only 7 24                        # 캐릭터 일부만
  .venv\\Scripts\\python.exe scripts\\build_tome_art.py --cover-emblem .5 .47 .4           # 문양 자리: 가로, 세로, 지름(그림 너비 기준)

- 두 그림 모두 물들일 곳(가죽, 책에서 나오는 빛)은 색이 없는 회색으로, 그대로 둘 곳(금장식, 종이, 촛불)은 노란 계열로 받는다.
  색이 없는 점만 캐릭터 색으로 물들이므로 그림 두 장으로 모든 캐릭터 것을 만든다.
- 문양은 카드의 캐릭터 마크(scripts/assets/marks/<캐릭터 id>.png, build_character_marks.py로 만든다)를 쓴다.
  표지에는 금박으로 찍고, 패널에는 빛으로 띄운다.
- 새 캐릭터는 common/cosmetics.py의 CHARACTER_COLORS에 더하고 마크를 만든 뒤 다시 돌린다.
"""

import argparse
import colorsys
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_backdrops import remove_sparkle  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / '.temp' / 'gemini-art'
STATIC = ROOT / 'LumenGG' / 'static' / 'common'
MARKS = ROOT / 'scripts' / 'assets' / 'marks'
COSMETICS = ROOT / 'LumenGG' / 'common' / 'cosmetics.py'
COVER_SIZE = (392, 532)
PANEL_SIZE = (1440, 360)
# 문양의 자리: (가로, 세로, 지름). 가로·세로는 다 자른 그림의 비율이고 지름은 너비의 비율이다.
COVER_EMBLEM = (.5, .5, .55)
PANEL_EMBLEM = (.836, .398, .088)
# 표지는 닳은 가장자리를 이만큼 잘라 낸다. 책 그림은 이 높이만 쓴다(배너에서 위아래가 더 잘려도 책이 다 보이게).
COVER_INSET = .02
PAGES_BAND = (.09, .89)
# 21:9 그림의 Gemini 표시(✦) 자리. build_profile_art.py의 대전판과 같다.
PAGES_SPARKLE = {'from_edge': 112 / 2986, 'half': 62 / 2986}
GOLD = np.array([[.30, .19, .06], [.78, .59, .26], [1., .93, .68]])


def character_colors():
    block = re.search(r'CHARACTER_COLORS = \{(.*?)\n\}', COSMETICS.read_text(encoding='utf-8'), re.S).group(1)
    return {int(pk): color for pk, color in re.findall(r"(\d+): '(#[0-9a-f]{6})'", block)}


def _rgb(color):
    return np.array([int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)])


def _step(low, high, value):
    """low에서 0, high에서 1이 되는 부드러운 계단"""
    x = np.clip((value - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def leather_color(color):
    """표지 가죽의 색. 금장식이 돋보이게 어둡게 하되, 검은 필드에 묻히지 않고 서로 구별되게 둔다.

    밝은 색(타오·이오몽·부쿠키)은 어둡게 하면 쨍해져 다른 캐릭터와 비슷해지므로 채도를 더 낮춘다.
    금색에 가까운 색(키스·리타)은 금장식이 묻히지 않게 더 어둡게 한다.
    """
    hue, light, saturation = colorsys.rgb_to_hls(*_rgb(color))
    depth = .72 if .08 < hue < .17 and saturation > .4 else 1
    return np.array(colorsys.hls_to_rgb(hue, (.21 + .33 * light) * depth, saturation * .55 if light > .7 else min(saturation, .66)))


def _shade(light, color, middle):
    """밝기 → 색. ``middle``에서 ``color``가 되고, 더 밝으면 흰색에 가까워진다."""
    light = light[..., None] / middle
    return np.where(light <= 1, color * light, color + (1 - color) * np.clip((light - 1) * middle / (1 - middle), 0, 1))


def _warmth(pixels):
    """(색이 있는 정도, 가장 밝은 채널)"""
    top = pixels.max(axis=-1)
    return (top - pixels.min(axis=-1)) / np.maximum(top, 1e-3), top


def tint_leather(image, color, middle):
    """색이 없는 가죽만 물들이고, 금장식은 작은 카드에서도 보이게 밝힌다."""
    pixels = np.asarray(image, dtype=np.float32) / 255
    saturation, _top = _warmth(pixels)
    gold = _step(.18, .36, saturation)[..., None]
    return np.clip(pixels * 1.5, 0, 1) * gold + _shade(pixels @ (.299, .587, .114), color, middle) * (1 - gold)


def tint_light(image, color):
    """책 그림의 빛과 어둠을 물들인다. 종이는 제 색을 남기고 빛만 조금 받는다.

    어두운 곳은 색이 없는 몫만 물들이고 노란 몫(촛불 빛, 나무)은 그 위에 더한다. 그래야 촛불 둘레가 끊기지 않는다.
    """
    pixels = np.asarray(image, dtype=np.float32) / 255
    saturation, top = _warmth(pixels)
    gray = pixels.min(axis=-1)
    dark = _shade(gray, color, .45) + (pixels - gray[..., None])
    paper = _step(.07, .2, saturation)[..., None] * .82
    bright = pixels * paper + _shade(pixels @ (.299, .587, .114), color, .8) * (1 - paper)
    mix = _step(.25, .5, top)[..., None]
    return dark * (1 - mix) + bright * mix


def emblem(character_id, size):
    """캐릭터 마크(L, ``size`` 정사각형). 가운데에서 가장 먼 점이 원판 안에 들도록 크기를 맞춘다."""
    mark = Image.open(MARKS / f'{character_id}.png').convert('L')
    ys, xs = np.nonzero(np.asarray(mark) > 128)
    x, y = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    half = np.hypot(xs - x, ys - y).max() / .88
    canvas = Image.new('L', (round(half * 2),) * 2)
    canvas.paste(mark, (round(half - x), round(half - y)))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _place(mask, shape, x, y):
    """문양 그림을 ``shape`` 크기의 빈 바탕에 가운데가 (x, y)가 되도록 놓는다."""
    canvas = Image.new('L', (shape[1], shape[0]))
    canvas.paste(mask, (round(x - mask.width / 2), round(y - mask.height / 2)))
    return canvas


def _blur(image, radius):
    return np.asarray(image.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32) / 255


def stamp_gold(pixels, mask):
    """금박. 왼쪽 위에서 빛이 오는 것처럼 가장자리를 밝히고, 가죽에 눌린 그림자를 둔다."""
    unit = pixels.shape[1] / 392
    shape = np.asarray(mask, dtype=np.float32)[..., None] / 255
    height = _blur(mask, 1.6 * unit)
    slope = height - np.roll(height, (round(2 * unit), round(2 * unit)), axis=(0, 1))
    y = np.linspace(.08, -.08, pixels.shape[0])[:, None]
    level = np.clip(.52 + slope * 1.1 + y, 0, 1)
    gold = np.stack([np.interp(level, (0, .5, 1), GOLD[:, channel]) for channel in range(3)], axis=-1)
    shadow = np.roll(_blur(mask, 2.4 * unit), (round(2 * unit), round(1.5 * unit)), axis=(0, 1))[..., None] * .62
    return pixels * (1 - shadow) * (1 - shape) + gold * shape


def float_light(pixels, mask, color):
    """책 위에 빛으로 떠 있는 문양"""
    unit = pixels.shape[1] / 1440
    shape = np.asarray(mask, dtype=np.float32)[..., None] / 255
    glow = np.clip(_blur(mask, 16 * unit) * 1.2 + _blur(mask, 5 * unit) * .7, 0, 1)[..., None] * color
    core = shape * (color + (1 - color) * .72)
    return 1 - (1 - np.clip(pixels, 0, 1)) * (1 - glow * .8) * (1 - core * .95)


def _crop(image, size):
    """가운데를 기준으로 비율을 맞춰 자른다."""
    width, height = image.size
    ratio = size[0] / size[1]
    crop = (round(height * ratio), height) if width / height > ratio else (width, round(width / ratio))
    left, top = (width - crop[0]) // 2, (height - crop[1]) // 2
    return image.crop((left, top, left + crop[0], top + crop[1]))


def prepare_cover(path):
    """표지는 좌우가 같으므로 오른쪽 아래의 Gemini 표시(✦)를 왼쪽 아래를 뒤집은 것으로 덮는다."""
    image = Image.open(path).convert('RGB')
    width, height = image.size
    size = round(width * .16)
    corner = image.crop((0, height - size, size, height)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    fade = Image.new('L', (size, size), 0)
    edge = size // 6
    fade.paste(255, (edge, edge, size, size))
    image.paste(corner, (width - size, height - size), fade.filter(ImageFilter.GaussianBlur(edge / 3)))
    inset = round(width * COVER_INSET)
    image = image.crop((inset, inset, width - inset, height - inset))
    return _crop(image, COVER_SIZE).resize((COVER_SIZE[0] * 2, COVER_SIZE[1] * 2), Image.Resampling.LANCZOS)


def prepare_pages(path):
    """``PAGES_BAND`` 높이만 쓰고, 4:1에 모자라는 너비는 왼쪽에 어둠을 이어 붙인다(그만큼 책이 작아지고 오른쪽으로 간다)."""
    image = remove_sparkle(Image.open(path).convert('RGB'), **PAGES_SPARKLE)
    width, height = image.size
    image = image.crop((0, round(height * PAGES_BAND[0]), width, round(height * PAGES_BAND[1])))
    full = round(image.height * PANEL_SIZE[0] / PANEL_SIZE[1])
    dark = tuple(int(value) for value in np.median(np.asarray(image)[:, :width // 50], axis=(0, 1)))
    canvas = Image.new('RGB', (max(full, width), image.height), dark)
    fade = Image.fromarray((_step(0, width * .3, np.arange(width)) * 255).astype(np.uint8)[None]).resize((width, image.height))
    canvas.paste(image, (canvas.width - width, 0), fade)
    return canvas.crop((canvas.width - full, 0, canvas.width, canvas.height)).resize(PANEL_SIZE, Image.Resampling.LANCZOS)


def _finish(pixels, size):
    image = Image.fromarray((np.clip(pixels, 0, 1) * 255).round().astype(np.uint8))
    return image if image.size == size else image.resize(size, Image.Resampling.LANCZOS)


def neutral_middle(image):
    """가죽의 가운데 밝기. 그림마다 회색의 밝기가 달라도 같은 색이 나오게 한다."""
    pixels = np.asarray(image, dtype=np.float32) / 255
    top = pixels.max(axis=-1)
    neutral = ((top - pixels.min(axis=-1)) < top * .2) & (top > .08)
    if neutral.mean() < .2:
        raise ValueError('색이 없는 회색 가죽이 거의 없습니다. 표지의 가죽이 회색인지 확인해 주세요.')
    return float(np.median(top[neutral]))


def build_cover(base, middle, character_id, color, place):
    pixels = tint_leather(base, leather_color(color), middle)
    x, y, diameter = place
    mask = emblem(character_id, round(base.width * diameter))
    return _finish(stamp_gold(pixels, _place(mask, pixels.shape, base.width * x, base.height * y)), COVER_SIZE)


def build_panel(base, character_id, color, place):
    rgb = _rgb(color)
    pixels = tint_light(base, rgb)
    x, y, diameter = place
    mask = emblem(character_id, round(base.width * diameter))
    return _finish(float_light(pixels, _place(mask, pixels.shape, base.width * x, base.height * y), rgb), PANEL_SIZE)


def preview(covers, panels, path):
    """실제 크기의 뒷면(카드 78px)과 패널(마이페이지 배너처럼 위아래가 잘린 모습)을 함께 본다."""
    columns, rows = 7, -(-len(covers) // 7)
    sheet = Image.new('RGB', (1440, 20 + rows * 290 + -(-len(panels) // 2) * 132), '#141414')
    for index, image in enumerate(covers.values()):
        x, y = 20 + index % columns * 203, 20 + index // columns * 290
        sheet.paste(image.resize((190, 258), Image.Resampling.LANCZOS), (x, y))
        sheet.paste(image.resize((60, 81), Image.Resampling.LANCZOS), (x + 136, y + 183))
    top = 20 + rows * 290
    for index, image in enumerate(panels.values()):
        banner = image.crop((0, 60, 1440, 300)).resize((690, 115), Image.Resampling.LANCZOS)
        sheet.paste(banner, (20 + index % 2 * 710, top + index // 2 * 132))
    sheet.save(path)
    print(f'미리보기: {path}')


def find(source, name):
    return next((path for path in sorted(source.glob(f'{name}.*')) if path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', type=int, metavar='ID', help='이 캐릭터만 만든다')
    parser.add_argument('--cover-emblem', nargs=3, type=float, default=COVER_EMBLEM, metavar=('X', 'Y', '지름'))
    parser.add_argument('--panel-emblem', nargs=3, type=float, default=PANEL_EMBLEM, metavar=('X', 'Y', '지름'))
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=STATIC)
    parser.add_argument('--preview', type=Path)
    args = parser.parse_args()
    cover, pages = find(args.source, 'tome_cover'), find(args.source, 'tome_pages')
    if not cover and not pages:
        sys.exit(f'{args.source}에 tome_cover.png나 tome_pages.png가 없습니다.')
    colors = character_colors()
    missing = [pk for pk in colors if not (MARKS / f'{pk}.png').is_file()]
    if missing:
        sys.exit(f'마크가 없는 캐릭터가 있습니다: {missing}. build_character_marks.py로 만들어 주세요.')
    characters = [pk for pk in colors if not args.only or pk in args.only]
    covers, panels = {}, {}
    if cover:
        base = prepare_cover(cover)
        try:
            middle = neutral_middle(base)
        except ValueError as exc:
            sys.exit(f'{cover.name}: {exc}')
        covers = {pk: build_cover(base, middle, pk, colors[pk], args.cover_emblem) for pk in characters}
    if pages:
        base = prepare_pages(pages)
        panels = {pk: build_panel(base, pk, colors[pk], args.panel_emblem) for pk in characters}
    for folder, images, quality in (('sleeves', covers, 84), ('panels', panels, 90)):
        for pk, image in images.items():
            target = args.out / folder / f'tome-{pk}.webp'
            target.parent.mkdir(parents=True, exist_ok=True)
            image.save(target, 'WEBP', quality=quality, method=6)
        if images:
            size = sum((args.out / folder / f'tome-{pk}.webp').stat().st_size for pk in images)
            print(f'{folder}: {len(images)}장, 평균 {size / len(images) / 1024:.0f}KB')
    if args.preview:
        preview(covers, panels, args.preview)


if __name__ == '__main__':
    main()
