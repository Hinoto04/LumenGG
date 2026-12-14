"""카드 연출 그림 원본(play/effects-src/*.png) → play/public/effects/<이름>.webp

- 검은 바탕 그림(빛·연기·균열): 밝기를 불투명도로 바꿔 투명 webp로 만든다(unscreen). screen 합성이
  막히는 자리에서도 검은 바탕이 보이지 않고, 잘라 쓰지 않는 그림은 가장자리를 서서히 지운다.
- 초록 바탕 그림(다트·천 띠): 초록을 지워 투명 webp로 만든다(크로마키). 가장자리의 초록 번짐도 뺀다.
- Gemini 워터마크(✦, 오른쪽 아래 끝에서 약 115px)는 바탕색으로 메운다.
- 가로로 긴 그림(다트·가시·천 띠)은 내용에 맞춰 잘라, 끝(다트 촉)이 그림 끝과 맞게 한다.

  .venv\\Scripts\\python.exe scripts\\build_effects.py            # 쓰는 것 전부
  .venv\\Scripts\\python.exe scripts\\build_effects.py viola_dart  # 일부만

프롬프트와 파일 목록: docs/CARD_EFFECT_IMAGES.md
"""

import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageMath

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'play' / 'effects-src'
OUT = ROOT / 'play' / 'public' / 'effects'
QUALITY = 80

# 이름: (가로 최대 px, 내용에 맞춰 자르기)
TARGETS = {
    'viola_dart': (900, True),
    'viola_dart_flare': (640, False),
    'viola_dart_crack': (640, False),
    'viola_needle': (900, True),
    'viola_needle_burst': (640, False),
    'viola_charm_smoke': (560, False),
    'viola_ballare_ribbon': (1400, True),
    'viola_ballare_sparkle': (1400, True),
    'tao_paw': (480, True),
    'tao_guard_ripple': (720, False),
    'tao_beam': (1400, True),
    'wolf_moon': (720, False),
    'wolf_scar': (360, True),
    'wolf_claw': (1200, True),
    'yohan_oracle_circle': (720, False),
    'jezebel_spiderling': (360, True),
    'jezebel_web': (640, False),
    'rin_flame_burst': (720, False),
    'muyoung_feather': (900, True),
    'muyoung_slash': (1600, True),
    'bukuki_ice_burst': (640, False),
    'bukuki_snow': (1280, False),
    'bukuki_frost_edge': (480, False),
    'finf_assemble': (640, False),
    'finf_drill': (900, True),
    'minyeong_mark': (480, True),
    'cmyk_notes': (640, False),
    'nia_cannon': (1400, True),
    'hit_spark': (480, False),
}

# 좌우를 뒤집을 그림(코드는 그림의 왼쪽 끝이 출발점이라고 본다).
# 빔은 가는 쪽(왼쪽)에서 출발해 넓어지며 뻗는 것이 맞아 뒤집지 않는다.
FLIP: set[str] = set()

SPARKLE_FROM_EDGE = 115
SPARKLE_HALF = 62


def is_green(image: Image.Image) -> bool:
    r, g, b = image.getpixel((8, 8))[:3]
    return g > 200 and r < 120 and b < 120


def fill_sparkle(image: Image.Image, color) -> None:
    w, h = image.size
    cx, cy = w - SPARKLE_FROM_EDGE, h - SPARKLE_FROM_EDGE
    box = (cx - SPARKLE_HALF, cy - SPARKLE_HALF, cx + SPARKLE_HALF, cy + SPARKLE_HALF)
    if color is not None:
        image.paste(color, box)
        return
    # 연기 위라면 네 변 색으로 보간하는 대신 주변을 크게 흐려 덮는다
    pad = SPARKLE_HALF
    around = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
    blurred = image.crop(around).filter(ImageFilter.GaussianBlur(28))
    mask = Image.new('L', blurred.size, 0)
    mask.paste(255, (pad // 2, pad // 2, blurred.width - pad // 2, blurred.height - pad // 2))
    image.paste(blurred, around[:2], mask.filter(ImageFilter.GaussianBlur(12)))


def chroma_key(image: Image.Image) -> Image.Image:
    """초록이 빨강·파랑보다 얼마나 센지로 투명도를 정하고, 남은 초록 번짐을 뺀다."""
    rgb = image.convert('RGB')
    r, g, b = rgb.split()
    rb = ImageChops.lighter(r, b)
    excess = ImageChops.subtract(g, rb)  # 0~255
    # excess 25 이하는 불투명, 110 이상은 투명
    alpha = excess.point(lambda v: 255 if v <= 25 else 0 if v >= 110 else round(255 * (110 - v) / 85))
    alpha = alpha.filter(ImageFilter.MinFilter(3))
    g2 = ImageChops.darker(g, rb.point(lambda v: min(255, v + 12)))  # despill
    out = Image.merge('RGBA', (r, g2, b, alpha))
    return out


NOISE_FLOOR = 12  # 검은 바탕의 잡티(0~12)는 완전히 투명하게
EDGE_FEATHER = 0.035
COLOR_BLUR = 3  # 잘라 쓰지 않는 정사각 그림은 가장자리를 이만큼 서서히 지운다


def unscreen(image: Image.Image, feather: bool) -> Image.Image:
    """검은 바탕 그림을 투명 그림으로 바꾼다.

    밝기(가장 센 채널)를 불투명도로, 그 값으로 나눈 색을 본래 색으로 삼는다. 검은 바탕 위에
    그대로 그리면 원본과 같고, screen 합성이 막히는 곳(부모가 따로 합성 묶음을 만들 때)에서도
    검은 네모가 보이지 않는다. 가장자리에서 빛이 잘린 경계선도 없앤다.
    """
    rgb = image.convert('RGB')
    r, g, b = rgb.split()
    peak = ImageChops.lighter(ImageChops.lighter(r, g), b)
    span = 255 - NOISE_FLOOR
    alpha = peak.point(lambda v: 0 if v <= NOISE_FLOOR else round(255 * (v - NOISE_FLOOR) / span))

    # 색 = 채널 / 밝기 (밝기 0이면 검정)
    # 빛 그림의 색은 넓게 부드럽게 바뀌고 세부는 밝기(불투명도)에 있다. 색을 조금 흐려 나누면
    # 어두운 곳의 잡티가 강한 색 얼룩으로 커지지 않고, 파일도 작아진다.
    soft = rgb.filter(ImageFilter.GaussianBlur(COLOR_BLUR))
    sr, sg, sb = soft.split()
    speak = ImageChops.lighter(ImageChops.lighter(sr, sg), sb)
    color = [ImageMath.lambda_eval(lambda e: e['convert'](e['min'](e['c'] * 255 / e['max'](e['p'], 1), 255), 'L'),
                                   c=channel, p=speak) for channel in (sr, sg, sb)]
    if feather:
        w, h = image.size
        band = max(1.0, min(w, h) * EDGE_FEATHER)
        alpha = ImageChops.multiply(alpha, edge_ramp(w, h, band))
    return Image.merge('RGBA', (*color, alpha))


def edge_ramp(w: int, h: int, band: float) -> Image.Image:
    """가장자리에서 0, 안쪽 band px부터 255가 되는 부드러운 테두리 마스크."""
    def ramp(n: int) -> list[int]:
        values = []
        for i in range(n):
            t = min(1.0, min(i, n - 1 - i) / band)
            values.append(round(255 * t * t * (3 - 2 * t)))
        return values
    xs = Image.new('L', (w, 1)); xs.putdata(ramp(w))
    ys = Image.new('L', (1, h)); ys.putdata(ramp(h))
    return ImageChops.multiply(xs.resize((w, h), Image.NEAREST), ys.resize((w, h), Image.NEAREST))


def crop_to_content(image: Image.Image, keyed: bool) -> Image.Image:
    if keyed:
        mask = image.getchannel('A').point(lambda v: 255 if v > 16 else 0)
    else:
        mask = image.convert('L').point(lambda v: 255 if v > 14 else 0)
    box = mask.getbbox()
    if not box:
        return image
    pad = 12
    return image.crop((max(0, box[0] - pad), max(0, box[1] - pad),
                       min(image.width, box[2] + pad), min(image.height, box[3] + pad)))


def build(path: Path, width: int, crop: bool) -> Path:
    image = Image.open(path).convert('RGB')
    keyed = is_green(image)
    if keyed:
        fill_sparkle(image, image.getpixel((8, 8)))
        image = chroma_key(image)
    else:
        corner = image.crop((image.width - 300, image.height - 300, image.width - 200, image.height - 200))
        dark = max(corner.convert('L').getextrema()) < 30
        fill_sparkle(image, (0, 0, 0) if dark else None)
        image = unscreen(image, feather=not crop)
        keyed = True  # 이제 투명도로 내용 범위를 잰다
    if path.stem in FLIP:
        image = image.transpose(Image.FLIP_LEFT_RIGHT)
    if crop:
        image = crop_to_content(image, keyed)
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
    target = OUT / f'{path.stem}.webp'
    image.save(target, 'WEBP', quality=QUALITY, alpha_quality=50, method=6)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('names', nargs='*', help='변환할 이름(확장자 제외). 비우면 전부')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    names = args.names or list(TARGETS)
    for name in names:
        path = SRC / f'{name}.png'
        if name not in TARGETS or not path.exists():
            print(f'건너뜀: {name}')
            continue
        target = build(path, *TARGETS[name])
        with Image.open(target) as im:
            size = im.size
        print(f'{path.name} → {target.relative_to(ROOT)} {size} ({target.stat().st_size // 1024}KB)')


if __name__ == '__main__':
    main()
