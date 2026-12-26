"""수배서(캐릭터 사냥꾼 50승 보상) 그림 한 장 → 캐릭터마다 프로필 패널 한 장씩

제미나이에서 받은 그림을 .temp/gemini-art/에 hunt_poster.png로 넣고 돌린다(jpg·webp도 된다).
프롬프트는 docs/gemini/PROFILE_ACHIEVEMENTS.md의 마지막 그림이다. 결과가 있는 캐릭터 것만 사이트에 나타난다(서버를 다시 시작해야 읽는다).

  .venv\\Scripts\\python.exe scripts\\build_hunt_art.py --preview .temp\\hunt.png
  .venv\\Scripts\\python.exe scripts\\build_hunt_art.py --only 7 24                 # 캐릭터 일부만
  .venv\\Scripts\\python.exe scripts\\build_hunt_art.py --emblem .875 .51 .085       # 문양 자리: 가로, 세로, 지름(다 자른 그림 기준)

- 색이 없는 회색(벽·어둠·쇠)만 캐릭터 색으로 물들이고, 종이에는 카드의 캐릭터 마크(scripts/assets/marks)를 잉크로 찍는다.
  물들이는 방법과 마크는 비전서(build_tome_art.py)와 같다.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_profile_art import build_panel as prepare  # noqa: E402
from build_tome_art import MARKS, SOURCE, STATIC, _blur, _finish, _place, _rgb, character_colors, emblem, find, tint_light  # noqa: E402

PANEL_SIZE = (1440, 360)
EMBLEM = (.875, .51, .085)


def stamp_ink(pixels, mask, color):
    """종이에 찍은 도장. 캐릭터 색을 어둡게 한 잉크이고 가장자리가 조금 번진다."""
    shape = np.asarray(mask, dtype=np.float32) / 255
    ink = np.maximum(shape * .88, _blur(mask, 2.2) * .5)[..., None]
    return pixels * (1 - ink) + pixels * (color * .42 + .04) * ink


def build(base, character_id, color, place):
    rgb = _rgb(color)
    pixels = np.clip(tint_light(base, rgb), 0, 1)
    x, y, diameter = place
    mask = emblem(character_id, round(base.width * diameter))
    return _finish(stamp_ink(pixels, _place(mask, pixels.shape, base.width * x, base.height * y), rgb), PANEL_SIZE)


def preview(panels, path):
    """마이페이지 배너처럼 위아래가 잘린 모습"""
    sheet = Image.new('RGB', (1440, 20 + -(-len(panels) // 2) * 132), '#141414')
    for index, image in enumerate(panels.values()):
        banner = image.crop((0, 60, 1440, 300)).resize((690, 115), Image.Resampling.LANCZOS)
        sheet.paste(banner, (20 + index % 2 * 710, 20 + index // 2 * 132))
    sheet.save(path)
    print(f'미리보기: {path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', type=int, metavar='ID', help='이 캐릭터만 만든다')
    parser.add_argument('--emblem', nargs=3, type=float, default=EMBLEM, metavar=('X', 'Y', '지름'))
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--out', type=Path, default=STATIC)
    parser.add_argument('--preview', type=Path)
    args = parser.parse_args()
    poster = find(args.source, 'hunt_poster')
    if not poster:
        sys.exit(f'{args.source}에 hunt_poster.png가 없습니다.')
    colors = character_colors()
    missing = [pk for pk in colors if not (MARKS / f'{pk}.png').is_file()]
    if missing:
        sys.exit(f'마크가 없는 캐릭터가 있습니다: {missing}. build_character_marks.py로 만들어 주세요.')
    base = prepare(poster)
    panels = {pk: build(base, pk, color, args.emblem) for pk, color in colors.items() if not args.only or pk in args.only}
    folder = args.out / 'panels'
    folder.mkdir(parents=True, exist_ok=True)
    for pk, image in panels.items():
        image.save(folder / f'hunt-{pk}.webp', 'WEBP', quality=88, method=6)
    size = sum((folder / f'hunt-{pk}.webp').stat().st_size for pk in panels)
    print(f'panels: {len(panels)}장, 평균 {size / max(len(panels), 1) / 1024:.0f}KB')
    if args.preview:
        preview(panels, args.preview)


if __name__ == '__main__':
    main()
