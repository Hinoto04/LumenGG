"""제미나이에서 받은 대전판·초상 테두리·프로필 패널 그림 → LumenGG/static/common/boards, frames, panels/<이름>.webp

받은 그림을 .temp/gemini-art/에 board_<이름>.png, frame_<이름>.png, panel_<이름>.png(jpg·webp도 된다)로 넣고 돌린다.
프롬프트는 docs/gemini/PROFILE_BOARDS.md, PROFILE_FRAMES.md, PROFILE_ACHIEVEMENTS.md이고 이름은 common/cosmetics.py의 PICTURES, PICTURE_PANELS와 같다.
그림이 들어간 것만 사이트에 나타난다(서버를 다시 시작해야 읽는다).

  .venv\\Scripts\\python.exe scripts\\build_profile_art.py                      # 있는 것 전부
  .venv\\Scripts\\python.exe scripts\\build_profile_art.py frame_flame          # 일부만
  .venv\\Scripts\\python.exe scripts\\build_profile_art.py --preview .temp/art.png  # 어두운 바탕에 얹은 모습도 저장

- 대전판: 21:9로 자르고 너비 1600으로 줄인다. 오른쪽 아래의 Gemini 표시(✦)는 둘레 색으로 메우고,
  그림마다 크게 다른 밝기를 비슷하게 맞춘다(어두운 그림은 대전 화면에서 보이지 않는다).
- 테두리: 바탕색(네 귀퉁이의 색)을 투명하게 지우고, 가운데 구멍을 찾아 지름이 그림 너비의 64%가 되도록 맞춘다.
  화면은 이 비율을 믿고 얼굴 둘레에 겹친다(static/v2/profile.css, play/src/styles.css, mobile/src/profile-swatches.ts).
- 패널: 높이를 다 쓰고, 4:1에 모자라는 너비는 이름이 놓이는 왼쪽에 어둠을 이어 붙인다.
- 테두리의 고리가 두꺼워 구멍이 너무 작으면 고리를 바깥으로 얇게 눌러 구멍을 넓힌다.
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_backdrops import remove_sparkle  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / '.temp' / 'gemini-art'
STATIC = ROOT / 'LumenGG' / 'static' / 'common'
COSMETICS = ROOT / 'LumenGG' / 'common' / 'cosmetics.py'
BOARD_SIZE = (1600, 686)
BOARD_BRIGHT = 60
PANEL_SIZE = (1440, 360)
FRAME_SIZE = 384
FRAME_WORK = 1024
HOLE = .64
# 구멍이 이보다 작으면 얼굴을 너무 가린다. 그럴 때 넓힐 크기
HOLE_MINIMUM, HOLE_WIDENED = .5, .6
# 큰 그림(21:9는 너비 2986)의 Gemini 표시 자리. 작은 그림(1493, 1024)에서는 오른쪽·아래에서 120픽셀 들어온 곳에 있다.
BOARD_SPARKLE = {'from_edge': 112 / 2986, 'half': 62 / 2986}
SMALL_WIDTH, SMALL_SPARKLE_EDGE, SMALL_SPARKLE_HALF = 2000, 120, 27


class ArtError(ValueError):
    pass


def _open_wide(path, keep_corner=False):
    """21:9 그림을 열어 Gemini 표시를 지운다."""
    image = Image.open(path).convert('RGB')
    if keep_corner:
        return image
    if image.width < SMALL_WIDTH:
        return remove_sparkle(image, SMALL_SPARKLE_EDGE / image.width, SMALL_SPARKLE_HALF / image.width)
    return remove_sparkle(image, **BOARD_SPARKLE)


def build_panel(path, keep_corner=False):
    image = _open_wide(path, keep_corner=keep_corner)
    width, height = image.size
    full = round(height * PANEL_SIZE[0] / PANEL_SIZE[1])
    edge = np.asarray(image)[:, :max(1, width // 50)]
    canvas = Image.new('RGB', (max(full, width), height), tuple(int(value) for value in np.median(edge, axis=(0, 1))))
    fade = np.clip(np.arange(width) / (width * .3), 0, 1)
    fade = Image.fromarray((fade * fade * (3 - 2 * fade) * 255).astype(np.uint8)[None]).resize((width, height))
    canvas.paste(image, (canvas.width - width, 0), fade)
    return canvas.crop((canvas.width - full, 0, canvas.width, height)).resize(PANEL_SIZE, Image.Resampling.LANCZOS)


def build_board(path, keep_corner=False):
    image = _open_wide(path, keep_corner=keep_corner)
    width, height = image.size
    ratio = BOARD_SIZE[0] / BOARD_SIZE[1]
    if width / height > ratio:
        crop = round(height * ratio)
        image = image.crop(((width - crop) // 2, 0, (width - crop) // 2 + crop, height))
    else:
        crop = round(width / ratio)
        image = image.crop((0, (height - crop) // 2, width, (height - crop) // 2 + crop))
    image = image.resize(BOARD_SIZE, Image.Resampling.LANCZOS)
    bright = np.percentile(np.asarray(image.convert('L')), 90)
    gain = min(max(BOARD_BRIGHT / max(bright, 1), .5), 2.3)
    return image.point(lambda value: min(255, round(value * gain)))


def _cut_background(image):
    """네 귀퉁이의 색을 바탕색으로 보고 지운다. 가장자리에 섞인 바탕색도 함께 뺀다(초록 테가 남지 않게)."""
    pixels = np.asarray(image.convert('RGB'), dtype=np.float32)
    size = max(4, image.width // 40)
    corners = np.concatenate([pixels[y, x].reshape(-1, 3) for y in (slice(0, size), slice(-size, None)) for x in (slice(0, size), slice(-size, None))])
    key = np.median(corners, axis=0)
    strong, weak = key > 128, key <= 128
    if not strong.any() or not weak.any():
        raise ArtError('바탕이 초록이나 자홍 단색이 아닙니다.')
    # 바탕색이 센 채널이 약한 채널보다 얼마나 더 센가: 바탕이면 1, 테두리 그림이면 0에 가깝다.
    spill = (pixels[..., strong].min(axis=-1) - pixels[..., weak].max(axis=-1)) / (key[strong].min() - key[weak].max())
    alpha = 1 - np.clip((spill - .12) / .5, 0, 1)
    # 남은 점에서 바탕색을 덜어 낸다.
    limit = pixels[..., weak].max(axis=-1, keepdims=True)
    cleaned = pixels.copy()
    cleaned[..., strong] = np.where((spill > .04)[..., None], np.minimum(pixels[..., strong], limit), pixels[..., strong])
    return Image.fromarray(np.dstack([cleaned, alpha * 255]).round().astype(np.uint8), 'RGBA')


def _hole(alpha):
    """가운데 구멍의 중심과 반지름. 가운데에서 사방으로 처음 만나는 테두리 안쪽에 원을 맞춘다."""
    size = alpha.shape[0]
    solid = alpha > 128
    ys, xs = np.nonzero(solid)
    if not len(xs):
        raise ArtError('테두리가 없습니다.')
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    angles = np.linspace(0, 2 * np.pi, 720, endpoint=False)
    reach = np.arange(0, size * .7, .5)
    for _ in range(6):
        px = (cx + np.outer(np.cos(angles), reach)).round().astype(int)
        py = (cy + np.outer(np.sin(angles), reach)).round().astype(int)
        inside = (px >= 0) & (px < size) & (py >= 0) & (py < size)
        hits = inside & solid[py.clip(0, size - 1), px.clip(0, size - 1)]
        found, distance = hits.any(axis=1), reach[hits.argmax(axis=1)]
        # 월계관처럼 조금 열린 고리는 괜찮다.
        if found.mean() < .9:
            raise ArtError('고리가 크게 끊긴 그림입니다.')
        x, y = (cx + np.cos(angles) * distance)[found], (cy + np.sin(angles) * distance)[found]
        a, b, _c = np.linalg.lstsq(np.c_[x, y, np.ones(len(x))], x ** 2 + y ** 2, rcond=None)[0]
        cx, cy = a / 2, b / 2
    low, radius, high = np.percentile(distance[found], (25, 50, 75))
    if low < radius * .85 or high > radius * 1.1 or radius < size * .15:
        raise ArtError(f'가운데 구멍이 둥글지 않거나 너무 작습니다(반지름 {low:.0f}~{high:.0f}).')
    return cx, cy, radius


def _widen_hole(image, radius):
    """가운데에서 ``radius``까지인 구멍을 ``HOLE_WIDENED``로 넓힌다. 바깥 끝은 그대로 두고 그 사이의 고리와 장식만 눌린다."""
    size = image.width
    half = size / 2
    y, x = np.mgrid[:size, :size] + .5 - half
    distance = np.maximum(np.hypot(x, y), 1e-3)
    source = np.interp(distance / half, (0, HOLE_WIDENED, 1, 2), (0, radius / half, 1, 2)) * half
    pixels = np.asarray(image, dtype=np.float32)
    # 투명한 점의 색이 섞이지 않게 알파를 곱한 채로 가까운 네 점을 섞는다.
    pixels = np.dstack([pixels[..., :3] * pixels[..., 3:] / 255, pixels[..., 3]])
    sx, sy = np.clip(x / distance * source + half - .5, 0, size - 1.001), np.clip(y / distance * source + half - .5, 0, size - 1.001)
    left, top = sx.astype(int), sy.astype(int)
    fx, fy = (sx - left)[..., None], (sy - top)[..., None]
    mixed = (
        (pixels[top, left] * (1 - fx) + pixels[top, left + 1] * fx) * (1 - fy)
        + (pixels[top + 1, left] * (1 - fx) + pixels[top + 1, left + 1] * fx) * fy
    )
    color = mixed[..., :3] * 255 / np.maximum(mixed[..., 3:], 1)
    return Image.fromarray(np.dstack([color, mixed[..., 3]]).round().clip(0, 255).astype(np.uint8), 'RGBA')


def build_frame(path, keep_corner=False):
    original = Image.open(path).convert('RGB')
    source = original.resize((FRAME_WORK, FRAME_WORK), Image.Resampling.LANCZOS)
    pixels = np.asarray(_cut_background(source)).copy()
    if not keep_corner:
        # 오른쪽 아래의 Gemini 표시(✦)를 비운다. 둥근 테두리는 이 귀퉁이에 닿지 않는다.
        corner = round(FRAME_WORK * ((SMALL_SPARKLE_EDGE + SMALL_SPARKLE_HALF) / original.width if original.width < SMALL_WIDTH else 1 / 12))
        pixels[-corner:, -corner:] = 0
    cx, cy, radius = _hole(pixels[..., 3])
    # 구멍이 가운데에 오고 지름이 HOLE이 되도록 자른다. 장식이 더 뻗은 그림은 다 들어오도록 넓게 잡는다(그만큼 얼굴을 조금 덮는다).
    ys, xs = np.nonzero(pixels[..., 3] > 128)
    half = max(radius / HOLE, cx - xs.min(), xs.max() + 1 - cx, cy - ys.min(), ys.max() + 1 - cy)
    box = tuple(round(value) for value in (cx - half, cy - half, cx + half, cy + half))
    print(f'  {path.stem}: 구멍 {radius / half:.0%}')
    image = Image.fromarray(pixels, 'RGBA').crop(box)
    if radius / half < HOLE_MINIMUM:
        image = _widen_hole(image, radius)
        print(f'  {path.stem}: 구멍이 작아 {HOLE_WIDENED:.0%}로 넓혔습니다.')
    return image.resize((FRAME_SIZE, FRAME_SIZE), Image.Resampling.LANCZOS)


KINDS = {
    'board': (build_board, 'boards', {'quality': 74}), 'frame': (build_frame, 'frames', {'quality': 86}),
    'panel': (build_panel, 'panels', {'quality': 86}),
}


def preview(built, path):
    boards = [image for name, image in built if name.startswith('board_')]
    frames = [image for name, image in built if name.startswith('frame_')]
    panels = [image for name, image in built if name.startswith('panel_')]
    sheet = Image.new('RGB', (1040, 40 + 240 * len(boards) + 180 * len(panels) + 200 * ((len(frames) + 4) // 5)), '#141414')
    y = 20
    for image in panels:
        # 전체와, 마이페이지 배너처럼 위아래가 잘린 모습
        sheet.paste(image.resize((520, 130)), (20, y))
        sheet.paste(image.crop((0, 60, 1440, 300)).resize((460, 77)), (560, y))
        y += 180
    for image in boards:
        shade = Image.blend(image, Image.new('RGB', image.size, '#101014'), .3)
        sheet.paste(shade.resize((520, 223)), (20, y))
        # PC는 가운데 높이만, 휴대폰은 가운데 너비만 보인다.
        width, height = image.size
        sheet.paste(shade.crop((0, height * 3 // 10, width, height * 7 // 10)).resize((460, 79)), (560, y))
        sheet.paste(shade.crop((width * 7 // 24, 0, width * 17 // 24, height)).resize((138, 142)), (560, y + 81))
        y += 240
    for index, image in enumerate(frames):
        cell = Image.new('RGB', (180, 180), '#24262e')
        ImageDraw.Draw(cell).ellipse((32, 32, 148, 148), fill='#6b7080')
        cell.paste(image.resize((180, 180)), (0, 0), image.resize((180, 180)))
        small = image.resize((60, 60))
        cell.paste(small, (120, 120), small)
        sheet.paste(cell, (20 + index % 5 * 200, y + index // 5 * 200))
    sheet.save(path)
    print(f'미리보기: {path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('names', nargs='*', help='board_<이름>, frame_<이름>, panel_<이름>. 비우면 있는 것 전부')
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=STATIC)
    parser.add_argument('--preview', type=Path)
    parser.add_argument('--keep-corner', action='store_true', help='오른쪽 아래 워터마크 자리를 메우지 않는다.')
    args = parser.parse_args()
    paths = sorted(
        path for path in args.source.glob('*')
        if path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp') and path.stem.split('_')[0] in KINDS
        and (not args.names or path.stem in args.names)
    ) if args.source.is_dir() else []
    if not paths:
        sys.exit(f'{args.source}에 board_*.png, frame_*.png, panel_*.png가 없습니다.')
    cosmetics = COSMETICS.read_text(encoding='utf-8')
    known = {'_'.join(pair) for pair in re.findall(r"Picture\('(\w+)', '(\w+)'", cosmetics)}
    known |= {f'panel_{key}' for key in re.findall(r"_picture_panel\('(\w+)'", cosmetics)}
    built, failed = [], 0
    for path in paths:
        kind, name = path.stem.split('_', 1)
        build, folder, options = KINDS[kind]
        if path.stem not in known:
            failed += 1
            print(f'실패 {path.name}: 목록에 없는 이름입니다. 문서에 적힌 파일 이름과 맞춰 주세요.')
            continue
        try:
            image = build(path, keep_corner=args.keep_corner)
        except ArtError as exc:
            failed += 1
            print(f'실패 {path.name}: {exc}')
            continue
        target = args.out / folder / f'{name}.webp'
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target, 'WEBP', method=6, **options)
        built.append((path.stem, image))
        print(f'{path.name} → {target.name} ({target.stat().st_size / 1024:.0f}KB)')
    if args.preview and built:
        preview(built, args.preview)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
