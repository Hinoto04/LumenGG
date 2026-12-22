"""캐릭터별 콤보 루트 파일(docs/characters/combos/<캐릭터>.toml)을 만들고 검사한다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\combo_routes.py check            # 모든 파일 검사
    .venv\\Scripts\\python.exe scripts\\ai_research\\combo_routes.py check 비올라     # 한 캐릭터만
    .venv\\Scripts\\python.exe scripts\\ai_research\\combo_routes.py template         # 없는 캐릭터 파일만 새로 만든다
    .venv\\Scripts\\python.exe scripts\\ai_research\\combo_routes.py export           # AI가 읽는 ai_combo_routes.json을 만든다

카드 정보는 대전 묶음(기본 .temp/value-net/bundle_v3.json)에서 읽는다. 이미 있는 파일은 덮어쓰지 않는다.
형식은 docs/characters/combos/README.md.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'LumenGG'))

from battlelog.game.combo_book import COMMON_CHARACTER_ID, load_book, option_data, source_digest  # noqa: E402

COMBO_DIR = ROOT / 'docs' / 'characters' / 'combos'
ROUTES_PATH = ROOT / 'LumenGG' / 'battlelog' / 'game' / 'ai_combo_routes.json'
DEFAULT_BUNDLE = ROOT / '.temp' / 'value-net' / 'bundle_v3.json'

TEMPLATE_HEAD = '''# {name} 콤보 루트
# 쓰는 법: docs/characters/combos/README.md
# 검사: .venv\\Scripts\\python.exe scripts\\ai_research\\combo_routes.py check {name}

character = "{name}"

# ── 예시 (# 을 지우고 고쳐 쓰세요) ───────────────────────────────
# [[combo]]
# name = "기본 콤보"
# condition = ["FP 2 이상", "상대 손패 2장 이하"]   # 이 콤보를 노릴 상황(없으면 지워도 됨)
# route = [
#     "{first}",            # 카드 이름: 첫 칸은 히트해서 콤보를 연 카드
#     "10속도",               # 카드 조건: 10속도로 쓸 수 있는 아무 카드
#     "{second} | 중단 공격",  # 여러 후보: 하나만 맞으면 됨
# ]
# note = "비고: 왜 이 루트인지, 주의할 점, 근거(Q&A 번호 등)"

'''


def _attack_lines(cards):
    attacks = sorted((c for c in cards if c.get('type') == '공격'), key=lambda c: (c.get('frame') or 99, c['name']))
    return [
        f"#   {card['name']} | {card.get('frame')} | {card.get('pos')} | "
        f"{card.get('hit')}/{card.get('counter')} | {card.get('damage')}"
        for card in attacks
    ]


def card_reference(cards, character_id):
    own = [card for card in cards.values() if card.get('character_id') == character_id]
    lines = ['# ── 카드 참고 (자동 생성, 지워도 됨) ─────────────────────────────',
             '# 공격: 이름 | 속도 | 위치 | 히트/카운터 판정(콤보면 「콤보」) | 데미지']
    lines += _attack_lines(own)
    others = sorted((c for c in own if c.get('type') in ('수비', '특수')), key=lambda c: c['name'])
    if others:
        lines.append('# 수비·특수: ' + ', '.join(f"{c['name']}({c['type']})" for c in others))
    if character_id != COMMON_CHARACTER_ID:
        common = [card for card in cards.values() if card.get('character_id') == COMMON_CHARACTER_ID]
        lines += ['#', '# 공용 공격(모든 캐릭터):'] + _attack_lines(common)
    return '\n'.join(lines) + '\n'


def load_bundle(path):
    ruleset = json.loads(Path(path).read_text(encoding='utf-8'))['ruleset']
    return ruleset['cards'], ruleset['characters']


def make_templates(cards, characters):
    COMBO_DIR.mkdir(parents=True, exist_ok=True)
    made = []
    for key, character in sorted(characters.items(), key=lambda item: int(item[0])):
        name = character['name']
        path = COMBO_DIR / f'{name}.toml'
        if path.exists():
            continue
        attacks = sorted(
            (c for c in cards.values() if c.get('character_id') == int(key) and c.get('type') == '공격'),
            key=lambda c: c.get('frame') or 99,
        )
        openers = [c for c in attacks if c.get('hit') == '콤보'] or attacks
        first = openers[0]['name'] if openers else '카드 이름'
        second = attacks[-1]['name'] if attacks else '카드 이름'
        text = TEMPLATE_HEAD.format(name=name, first=first, second=second) + card_reference(cards, int(key))
        path.write_text(text, encoding='utf-8', newline='\n')
        made.append(name)
    print('새로 만든 파일: ' + (', '.join(made) if made else '없음(모두 이미 있음)'))


def check(cards, characters, names):
    paths = [COMBO_DIR / f'{name}.toml' for name in names] if names else sorted(COMBO_DIR.glob('*.toml'))
    failed = False
    for path in paths:
        if not path.exists():
            print(f'{path.stem}: 파일이 없습니다 ({path})')
            failed = True
            continue
        book, errors = load_book(path, cards, characters)
        print(f'== {book.character or path.stem}: 콤보 {len(book.combos)}개, 오류 {len(errors)}개')
        for error in errors:
            print(f'  ✗ {error}')
        for combo in book.combos:
            route = ' → '.join(' | '.join(option.describe() for option in step) for step in combo.route)
            print(f'  • {combo.name}: {route}')
            if combo.conditions:
                print(f"      조건: {' / '.join(combo.conditions)}")
            if combo.note:
                print(f'      비고: {combo.note}')
        failed = failed or bool(errors)
    return 1 if failed else 0


def export(cards, characters):
    """AI(``battlelog/game/ai_combo.py``)가 읽는 파일로 옮긴다. TOML을 고친 뒤에는 꼭 다시 돌린다."""
    result = {}
    for path in sorted(COMBO_DIR.glob('*.toml')):
        book, errors = load_book(path, cards, characters)
        if errors:
            print(f'{path.stem}: 오류가 있어 내보내지 않습니다. check로 확인하세요.')
            return 1
        if book.combos:
            result[str(book.character_id)] = {
                'character': book.character, 'source': source_digest(path),
                'combos': [{'name': combo.name, 'route': [[option_data(option) for option in step] for step in combo.route]}
                           for combo in book.combos],
            }
    ordered = dict(sorted(result.items(), key=lambda item: int(item[0])))
    text = json.dumps({'characters': ordered}, ensure_ascii=False, indent=1) + '\n'
    ROUTES_PATH.write_text(text, encoding='utf-8', newline='\n')
    print(f'{ROUTES_PATH.name}: 캐릭터 {len(ordered)}명, 콤보 {sum(len(item["combos"]) for item in ordered.values())}개')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('check', 'template', 'export'))
    parser.add_argument('names', nargs='*', help='캐릭터 이름(check에서 범위를 좁힐 때)')
    parser.add_argument('--bundle', default=str(DEFAULT_BUNDLE), help='카드 정보를 읽을 대전 묶음 JSON')
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    cards, characters = load_bundle(args.bundle)
    if args.command == 'template':
        make_templates(cards, characters)
        return 0
    if args.command == 'export':
        return export(cards, characters)
    return check(cards, characters, args.names)


if __name__ == '__main__':
    raise SystemExit(main())
