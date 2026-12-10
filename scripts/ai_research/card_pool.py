"""캐릭터가 쓸 수 있는 카드 풀: 덱 구축을 연구할 때 "지금 덱에 없는 카드"까지 보기 위한 표.

    python scripts/ai_research/card_pool.py 델피
    python scripts/ai_research/card_pool.py 델피 --out docs/characters/pools/델피.md

- 개발 DB(``.temp/play-dev/play.sqlite``, 읽기만)에서 캐릭터 전용 카드와 공용 카드를 모은다.
- 자동 모드 릴리스(묶음의 룰셋)에 없는 카드는 「자동 미지원」으로 표시한다. 이런 카드는 대전 비교에 쓸 수 없다.
- 이 캐릭터의 연구 덱(묶음에 들어 있는 덱)마다 몇 장 넣었는지 함께 보여 준다.
- 덱 구성 규칙(장수, 다른 캐릭터 카드 허용 등)은 레귤레이션마다 다르다. 최종 판단은 ``deck_ab.py``의 검증에 맡긴다.
"""
import argparse
import contextlib
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV_DB = ROOT / '.temp' / 'play-dev' / 'play.sqlite'
DEFAULT_BUNDLE = os.environ.get('AI_RESEARCH_BUNDLE') or str(ROOT / '.temp' / 'value-net' / 'bundle_v3.json')
NEUTRAL_CHARACTER_ID = 1


def setup_dev_db():
    """개발 SQLite에만 붙는다(운영 DB에 붙으면 멈춘다). 읽기만 한다."""
    if not DEV_DB.exists():
        raise SystemExit(f'개발 DB가 없습니다: {DEV_DB} (scripts/serve-play-dev.ps1로 만든다)')
    sys.path.insert(0, str(ROOT / 'LumenGG'))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'LumenGG.test_settings'
    os.environ['LUMENGG_TEST_SQLITE_PATH'] = str(DEV_DB)
    with contextlib.redirect_stdout(io.StringIO()):
        import django
        django.setup()
    from django.db import connection

    if connection.vendor != 'sqlite' or Path(connection.settings_dict['NAME']).resolve() != DEV_DB.resolve():
        raise SystemExit(f'개발 DB가 아닌 곳에 연결되어 멈춥니다: {connection.settings_dict["NAME"]}')


def bundle_decks(bundle, character):
    """묶음에서 이 캐릭터의 p1 덱 id → {카드 코드: 장수}."""
    decks = {}
    for label, pair in bundle['pairs'].items():
        if pair['names'][0] != character:
            continue
        deck_id = label.split(':')[0]
        if deck_id in decks:
            continue
        player = pair['state']['players']['p1']
        counts = {}
        for zone in ('hand', 'list', 'side', 'ultimate', 'lumen', 'break'):
            for card in (player.get('zones') or {}).get(zone) or []:
                code = card.get('code')
                if code:
                    counts[code] = counts.get(code, 0) + 1
        decks[deck_id] = counts
    return decks


def card_row(card):
    kind = card.type or ''
    if card.ultimate:
        kind = f'얼티밋 {kind}'
    if '공격' in kind:
        stats = f'{card.frame}속 {card.damage} {card.pos or ""}{" " + card.special if card.special else ""} H{card.hit}/G{card.guard}/C{card.counter}'
    elif '수비' in kind:
        stats = f'상{card.g_top or "-"}/중{card.g_mid or "-"}/하{card.g_bot or "-"}'
    else:
        stats = ''
    return kind, stats


def main():
    # 도움말(-h)도 cp949 콘솔에서 깨지지 않게 먼저 UTF-8로 바꾼다.
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('character')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--out', help='마크다운으로 저장할 경로(없으면 화면에)')
    parser.add_argument('--no-neutral', action='store_true', help='공용 카드 빼기')
    args = parser.parse_args()
    setup_dev_db()
    from card.models import Card, Character

    from battlelog.game.card_identity import is_passive_card

    character = Character.objects.get(name=args.character)
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    released = set((bundle['ruleset'].get('cards') or {}).keys())
    decks = bundle_decks(bundle, args.character)
    owners = [character.id] if args.no_neutral else [character.id, NEUTRAL_CHARACTER_ID]
    cards = Card.objects.filter(character_id__in=owners).exclude(code__isnull=True).exclude(code='').order_by('character_id', 'code')

    deck_ids = sorted(decks, key=int)
    lines = [
        f'# {args.character} 카드 풀',
        '',
        f'- 릴리스 {bundle["release"]["version"]}, 개발 DB 기준. 덱 열은 묶음의 연구 덱(개발 id)에 넣은 장수.',
        '- 「자동 미지원」은 자동 모드 릴리스에 없는 카드라 대전 비교에 쓸 수 없다.',
        '',
        '| 코드 | 이름 | 소속 | 종류 | 수치 | ' + ' | '.join(f'덱 {d}' for d in deck_ids) + ' | 비고 | 효과 |',
        '|---|---|---|---|---|' + '---|' * len(deck_ids) + '---|---|',
    ]
    for card in cards:
        kind, stats = card_row(card)
        if is_passive_card(card):
            kind = '특성'
        owner = '전용' if card.character_id == character.id else '공용'
        counts = ' | '.join(str(decks[d].get(card.code, '') or '') for d in deck_ids)
        note = '' if card.code in released else '자동 미지원'
        text = ' '.join((card.text or '').split())
        lines.append(f'| {card.code} | {card.name} | {owner} | {kind} | {stats} | {counts} | {note} | {text} |')
    output = '\n'.join(lines) + '\n'
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(output, encoding='utf-8')
        print(f'{args.out}: {cards.count()}장')
    else:
        print(output)


if __name__ == '__main__':
    main()
