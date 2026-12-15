"""연출 편집기(Fx Studio)에서 내보낸 .fxpack.json을 저장소에 반영할 준비를 한다. 설명: docs/PLAY_FX_STUDIO.md

    python scripts/import_fxpack.py <파일> [--apply] [--force]

- 파일에 담긴 그림(assets, data URL)을 play/public/effects/<이름>.webp로 꺼낸다.
  같은 이름의 그림이 이미 있으면 --force 없이는 덮어쓰지 않는다.
- 묶음(pack)의 카드·상태·세트·이동 규칙을 요약하고, 같은 캐릭터의 기존 묶음(play/src/fx/packs/<slug>.ts)과
  겹치는 카드 코드를 알려 준다. 묶음 코드는 사람이(또는 Claude가) 합친다.
- --apply 없이는 아무것도 쓰지 않는다(무엇을 할지만 보여 준다).
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EFFECTS = ROOT / "play" / "public" / "effects"
PACKS = ROOT / "play" / "src" / "fx" / "packs"
LOADER = ROOT / "play" / "src" / "fx" / "loader.ts"
NAME = re.compile(r"^[a-z0-9_]+$")


def slug_of(character: str) -> str | None:
    text = LOADER.read_text(encoding="utf-8")
    for key, slug in re.findall(r'^\s*"?([^":\s]+)"?\s*:\s*"([a-z0-9_-]+)",\s*$', text, re.M):
        if key == character:
            return slug
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply", action="store_true", help="그림 파일을 실제로 쓴다")
    parser.add_argument("--force", action="store_true", help="같은 이름의 그림을 덮어쓴다")
    args = parser.parse_args()

    data = json.loads(args.file.read_text(encoding="utf-8"))
    pack = data.get("pack", data) if data.get("format") == "lumen-fxpack" else data
    assets: dict[str, str] = data.get("assets", {}) if data.get("format") == "lumen-fxpack" else {}
    character = pack.get("character", "?")
    slug = slug_of(character)
    print(f"캐릭터: {character}  묶음 파일: {'packs/' + slug + '.ts' if slug else '(새 캐릭터 - loader.ts PACK_OF에 추가 필요)'}")

    existing = ""
    if slug and (PACKS / f"{slug}.ts").exists():
        existing = (PACKS / f"{slug}.ts").read_text(encoding="utf-8")
    for code, card in (pack.get("cards") or {}).items():
        hooks = [hook for hook in ("judged", "hit", "fpLoss", "moved", "combo", "comboOpen") if hook in card]
        steps = sum(len(card[hook].get("steps", [])) for hook in hooks)
        mark = "변경" if f'"{code}"' in existing else "새 카드"
        print(f"  카드 {code} {card.get('name', '')}: {', '.join(hooks)} · 단계 {steps} · {mark}")
    for key, state in (pack.get("states") or {}).items():
        print(f"  상태 {key} {state.get('name', '')}: onset {len(state.get('onset') or [])}")
    if pack.get("attached"):
        print(f"  세트: {pack['attached'].get('name', '')}")
    for rule in pack.get("moves") or []:
        print(f"  이동 규칙: {rule.get('name', '')}")
    for name in sorted((pack.get("presets") or {}).keys()):
        print(f"  프리셋: {name}")

    problems = 0
    for name, url in sorted(assets.items()):
        target = EFFECTS / f"{name}.webp"
        if not NAME.match(name):
            print(f"  ! 그림 이름이 올바르지 않음: {name}")
            problems += 1
            continue
        match = re.match(r"^data:image/webp;base64,(.+)$", url)
        if not match:
            print(f"  ! webp data URL이 아님: {name}")
            problems += 1
            continue
        raw = base64.b64decode(match.group(1))
        if target.exists() and not args.force:
            print(f"  ! 이미 있는 그림이라 건너뜀(--force로 덮어쓰기): effects/{name}.webp")
            problems += 1
            continue
        print(f"  그림 effects/{name}.webp ({len(raw) // 1024}KB){'' if args.apply else ' (쓰지 않음)'}")
        if args.apply:
            target.write_bytes(raw)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
