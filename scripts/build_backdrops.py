"""패시브 배경 원본(play/backdrops-src/*.png|jpg|webp) → play/public/backdrops/<이름>.webp

Gemini에서 받은 원본은 2~3MB짜리 PNG라 앱 WebView에서 무겁다. 가로 1600px, webp 품질 72로 줄인다.
Gemini 앱은 오른쪽 아래에 보이는 워터마크(✦)를 넣으므로, 그 자리를 둘레 색으로 메운다.

  .venv\\Scripts\\python.exe scripts\\build_backdrops.py            # 전부
  .venv\\Scripts\\python.exe scripts\\build_backdrops.py rita_guardian  # 일부만
  .venv\\Scripts\\python.exe scripts\\build_backdrops.py --keep-corner  # 워터마크 지우기 끄기

프롬프트와 파일 이름 목록: docs/PASSIVE_BACKDROPS.md
"""

import argparse
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'play' / 'backdrops-src'
OUT = ROOT / 'play' / 'public' / 'backdrops'
WIDTH = 1600
QUALITY = 72
# Gemini 워터마크(✦)의 중심: 오른쪽·아래 끝에서 그림 너비의 약 4%(3061x1312 원본에서 121px) 안쪽.
# 이 근처를 둘레 색으로 메운다. 그림 크기가 달라도 너비 비율로 맞춘다.
SPARKLE_FROM_EDGE = 121 / 3061
SPARKLE_HALF = 46 / 3061


def remove_sparkle(image: Image.Image, from_edge: float = SPARKLE_FROM_EDGE, half: float = SPARKLE_HALF) -> Image.Image:
    """워터마크 칸을 네 변의 색으로 보간해 메운다(검은 사각형으로 덮으면 불꽃·안개 위에 구멍이 보인다)."""
    w, h = image.size
    c = round(w * from_edge)
    r = max(8, round(w * half))
    x0, y0, x1, y1 = w - c - r, h - c - r, w - c + r, h - c + r
    px = image.load()
    top = [px[x, y0 - 1] for x in range(x0, x1)]
    bottom = [px[x, y1] for x in range(x0, x1)]
    left = [px[x0 - 1, y] for y in range(y0, y1)]
    right = [px[x1, y] for y in range(y0, y1)]
    size = x1 - x0
    for j in range(size):
        for i in range(size):
            # 각 변까지의 거리 역수로 가중 평균
            dl, dr, dt, db = i + 1, size - i, j + 1, size - j
            weights = (1 / dl, 1 / dr, 1 / dt, 1 / db)
            colors = (left[j], right[j], top[i], bottom[i])
            total = sum(weights)
            px[x0 + i, y0 + j] = tuple(
                round(sum(wt * col[k] for wt, col in zip(weights, colors)) / total) for k in range(3)
            )
    # 메운 칸의 결이 매끄럽게 이어지도록 살짝 흐린다
    box = (x0 - 4, y0 - 4, x1 + 4, y1 + 4)
    image.paste(image.crop(box).filter(ImageFilter.GaussianBlur(3)), box[:2])
    return image


def build(path: Path, keep_corner: bool) -> Path:
    image = Image.open(path).convert('RGB')
    if not keep_corner:
        image = remove_sparkle(image)
    if image.width > WIDTH:
        image = image.resize((WIDTH, round(image.height * WIDTH / image.width)), Image.LANCZOS)
    target = OUT / f'{path.stem}.webp'
    image.save(target, 'WEBP', quality=QUALITY, method=6)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('names', nargs='*', help='변환할 이름(확장자 제외). 비우면 전부')
    parser.add_argument('--keep-corner', action='store_true', help='워터마크 자리를 메우지 않는다')
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in SRC.glob('*') if p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'})
    if args.names:
        files = [p for p in files if p.stem in set(args.names)]
    if not files:
        print(f'변환할 원본이 없습니다: {SRC}')
        return
    for path in files:
        target = build(path, args.keep_corner)
        print(f'{path.name} → {target.relative_to(ROOT)} ({target.stat().st_size // 1024}KB)')


if __name__ == '__main__':
    main()
