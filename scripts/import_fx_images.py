"""생성한 연출 그림을 게임에 넣는다. 밑그림(그려 달라고 붙이는 3×3 배치)도 만든다.

    python scripts/import_fx_images.py --refs              # docs/fx-art/ref-1.png … 밑그림을 만든다
    python scripts/import_fx_images.py 1 그림.png           # 1번 모음을 잘라 넣는다
    python scripts/import_fx_images.py 1 그림.png --only ice burst   # 그중 몇 칸만
    python scripts/import_fx_images.py --single ice 그림.png  # 한 칸짜리 그림
    python scripts/import_fx_images.py --sheet 표.jpg       # 지금 들어 있는 그림을 한눈에

그림은 흑백으로 바꿔 밝기만 쓴다(색은 카드마다 게임이 입힌다). 칸마다 예전 그림이 차지하던 자리와 크기에
맞추므로, 연출 묶음에 적힌 크기·각도는 그대로 쓸 수 있다. 넣은 이름은 play/src/anim/looks.ts의 PAINTED_ART에 적힌다.
처음 넣을 때 예전 그림을 docs/fx-art/before/에 남긴다.
"""
import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
EFFECTS = ROOT / 'play' / 'public' / 'effects'
LOOKS = ROOT / 'play' / 'src' / 'anim' / 'looks.ts'
ART = ROOT / 'docs' / 'fx-art'

# 비슷한 재질끼리 아홉씩. 많이 쓰이는 것이 앞에 온다. '-'가 붙은 칸은 자리만 채우고 넣지 않는다
SHEETS = [
    ['burst', 'ring', 'smoke', 'sweep', 'arc', 'cut', 'swirl', 'shards', 'crack'],
    ['blaze', 'flame', 'volt', 'lightning', 'beam', 'thrust', 'ice', 'splinter', 'splash'],
    ['shield', 'barrier', 'chain', 'lock', 'gear', 'reticle', 'dial', 'hourglass', 'rewind'],
    ['claws', 'fangs', 'fist', 'foot', 'thorns', 'web', 'wing', 'feather', 'skull'],
    ['dagger', 'sword', 'spear', 'trident', 'arrow', 'scythe', 'scissors', 'guillotine', 'rocket'],
    ['seal', 'dark_seal', 'bloom_seal', 'taiji', 'moon', 'crescent_moon', 'eye', 'star5', 'lantern'],
    ['rose', 'petals', 'butterfly', 'bird', 'dragon', 'snake', 'spider', 'droplet', 'snowflake'],
    ['cat', 'rabbit', 'pan', 'drum', 'note', 'staff', 'soundwave', 'card', 'mech'],
    ['chevron', 'fast', 'combo', 'swap', 'plus', 'star', 'lines', '-burst', '-smoke'],
]
CELL = 512


def light(image):
    return np.asarray(image.convert('L'), dtype=np.float32) / 255


def bounds(values, floor=0.16):
    """밝은 부분을 감싸는 네모. 흩어진 부스러기에 끌려가지 않게 밝기 합의 1%씩을 버린다."""
    mask = np.where(values > floor, values, 0)
    if mask.sum() <= 0:
        return None
    box = []
    for axis in (0, 1):
        sums = np.cumsum(mask.sum(axis=axis))
        box.append((int(np.searchsorted(sums, sums[-1] * 0.004)), int(np.searchsorted(sums, sums[-1] * 0.996)) + 1))
    (x0, x1), (y0, y1) = box
    return x0, y0, x1, y1


def original(name):
    kept = ART / 'before' / f'fx_{name}.webp'
    return kept if kept.exists() else EFFECTS / f'fx_{name}.webp'


def fit(name, cell):
    """한 칸을 예전 그림의 자리·크기에 맞춰 옮긴 흑백 그림."""
    old = Image.open(original(name)).convert('L')
    values = light(cell)
    # 바탕의 옅은 회색을 검게 내리고, 밝은 곳은 끝까지 올린다
    low = float(np.percentile(values, 35)) + 0.02
    high = float(np.percentile(values, 99.7))
    values = np.clip((values - low) / max(0.2, high - low), 0, 1) ** 1.05
    # 칸 가장자리로 갈수록 어둡게: 옆 칸에서 넘어온 빛과 잘린 자국을 지운다
    h, w = values.shape
    yy, xx = np.mgrid[0:h, 0:w]
    edge = np.minimum.reduce([xx, yy, w - 1 - xx, h - 1 - yy]) / (min(w, h) * 0.05)
    values = values * np.clip(edge, 0, 1)
    source, target = bounds(values), bounds(light(old))
    picture = Image.fromarray((values * 255).astype(np.uint8))
    if not source or not target:
        raise SystemExit(f'{name}: 그림에서 밝은 부분을 찾지 못했습니다.')
    sw, sh = source[2] - source[0], source[3] - source[1]
    tw, th = target[2] - target[0], target[3] - target[1]
    # 예전 그림이 차지하던 네모에 비율을 지켜 꽉 차게 넣는다(길쭉한 것은 긴 쪽을 맞춘다)
    scale = min(tw / sw, th / sh) if 0.6 < (tw / th) / (sw / sh) < 1.7 else max(min(tw / sw, th / sh), 0.92 * min(old.width / sw, old.height / sh))
    big = 2 if max(old.size) <= 512 else 1
    canvas = Image.new('L', (old.width * big // 1, old.height * big // 1), 0)
    size = (max(1, round(w * scale * big)), max(1, round(h * scale * big)))
    moved = picture.resize(size, Image.LANCZOS)
    cx = (target[0] + target[2]) / 2 * big - (source[0] + source[2]) / 2 * scale * big
    cy = (target[1] + target[3]) / 2 * big - (source[1] + source[3]) / 2 * scale * big
    canvas.paste(moved, (round(cx), round(cy)))
    return canvas if big == 1 else canvas.resize((old.width * 3 // 2, old.height * 3 // 2), Image.LANCZOS)


def save(name, cell):
    keep = ART / 'before' / f'fx_{name}.webp'
    if not keep.exists():
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_bytes((EFFECTS / f'fx_{name}.webp').read_bytes())
    made = fit(name, cell)
    made.convert('RGB').save(EFFECTS / f'fx_{name}.webp', quality=82, method=6)
    print(f'  {name}: {made.size} {(EFFECTS / f"fx_{name}.webp").stat().st_size // 1024}KB')


def mark(names):
    """넣은 이름을 looks.ts에 적는다."""
    text = LOOKS.read_text(encoding='utf8')
    found = re.search(r'(PAINTED_ART = new Set<string>\(\[)([^\]]*)(\]\))', text)
    have = set(re.findall(r'"([a-z0-9_]+)"', found[2])) | set(names)
    listed = ', '.join(f'"{name}"' for name in sorted(have))
    LOOKS.write_text(text[:found.start()] + found[1] + listed + found[3] + text[found.end():], encoding='utf8', newline='')


def refs():
    ART.mkdir(parents=True, exist_ok=True)
    for number, names in enumerate(SHEETS, 1):
        sheet = Image.new('L', (CELL * 3, CELL * 3), 0)
        for index, name in enumerate(names):
            picture = Image.open(original(name.lstrip('-'))).convert('L')
            room = CELL * 0.8
            scale = min(room / picture.width, room / picture.height)
            picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)
            sheet.paste(picture, (index % 3 * CELL + (CELL - picture.width) // 2, index // 3 * CELL + (CELL - picture.height) // 2))
        sheet.save(ART / f'ref-{number}.png')
    print(f'{ART}에 밑그림 {len(SHEETS)}장')


def overview(path):
    files = sorted(EFFECTS.glob('fx_*.webp'))
    tile = 170
    sheet = Image.new('RGB', (10 * tile, -(-len(files) // 10) * (tile + 14)), (12, 13, 18))
    for index, file in enumerate(files):
        picture = Image.open(file).convert('RGB')
        picture.thumbnail((tile - 6, tile - 6))
        x, y = index % 10 * tile, index // 10 * (tile + 14)
        sheet.paste(picture, (x + (tile - picture.width) // 2, y + 14))
        ImageDraw.Draw(sheet).text((x + 3, y + 1), file.stem[3:], fill=(255, 220, 130))
    sheet.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('number', nargs='?', type=int, help='모음 번호(1부터)')
    parser.add_argument('image', nargs='?')
    parser.add_argument('--only', nargs='*', help='이 칸만 넣는다')
    parser.add_argument('--single', nargs=2, metavar=('이름', '그림'))
    parser.add_argument('--refs', action='store_true')
    parser.add_argument('--sheet')
    args = parser.parse_args()
    if args.refs:
        refs()
    elif args.sheet:
        overview(args.sheet)
    elif args.single:
        save(args.single[0], Image.open(args.single[1]))
        mark([args.single[0]])
    elif args.number and args.image:
        picture = Image.open(args.image).convert('RGB')
        w, h = picture.width / 3, picture.height / 3
        done = []
        for index, name in enumerate(SHEETS[args.number - 1]):
            if name.startswith('-') or (args.only and name not in args.only):
                continue
            x, y = index % 3 * w, index // 3 * h
            cell = picture.crop((round(x), round(y), round(x + w), round(y + h)))
            if index == 8:
                # 오른쪽 아래 구석의 생성 표시(반투명 별)를 지운다
                mask_file = ART / 'watermark-mask.png'
                if picture.size == (2048, 2048) and mask_file.exists():
                    ox, oy = 1886 - round(x), 1886 - round(y)
                    arr = np.asarray(cell.convert('L'), dtype=np.float32)
                    wm = np.asarray(Image.open(mask_file).convert('L'), dtype=np.float32)
                    mh, mw = wm.shape
                    sub = arr[oy:oy + mh, ox:ox + mw]
                    alpha = wm / 255.0
                    clean = np.clip((sub - wm) / np.maximum(0.05, 1.0 - alpha), 0, 255)
                    arr[oy:oy + mh, ox:ox + mw] = np.where(wm > 0, clean, sub)
                    cell = Image.fromarray(arr.astype(np.uint8))
                else:
                    ImageDraw.Draw(cell).rectangle((cell.width * 0.86, cell.height * 0.86, cell.width, cell.height), fill=0)
            save(name, cell)
            done.append(name)
        mark(done)
    else:
        parser.error('모음 번호와 그림을 주세요(--help 참고).')


if __name__ == '__main__':
    main()
