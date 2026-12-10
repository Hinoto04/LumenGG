"""덱 변형 대전 비교: 한 덱(p1)의 카드를 바꾼 변형을 원래 덱과 같은 상대·같은 판 번호로 붙여 본다.

    python scripts/ai_research/deck_ab.py --deck 33 --variant docs/characters/decks/델피_33_킥추가.txt
    python scripts/ai_research/deck_ab.py --deck 33 --variant v.txt --profile docs/characters/profiles/delphi_33.toml
    python scripts/ai_research/deck_ab.py --deck 33 --variant v.txt --check     # 검증만(대전 없이)

변형 파일(한 줄에 하나, # 뒤는 주석):

    - AWL-AT-055 1          # 원래 덱에서 1장 뺀다
    + CB04-AT-040 1         # 1장 넣는다(리스트)
    + DFR-AT-010 1 손패     # 시작 패에 넣는다(사이드도 같은 식)

- 원래 덱은 개발 DB(``.temp/play-dev/play.sqlite``, 읽기만)의 덱이다. 바꾼 덱은 DB에 쓰지 않는다.
- 바꾼 덱은 덱 검증(레귤레이션, 자동 모드 지원 카드, 장수·배치 규칙)을 통과해야 한다.
- 원래 덱·바꾼 덱 조합을 같은 상대·같은 시드로 지금 코드에서 새로 만든다(묶음에서는 조합 목록과 룰셋만 쓴다).
  카드 배치를 바꾸려면 넣을 때 손패·사이드를 적는다(안 적으면 리스트). ``--check``가 장수·배치 규칙을 검사한다.
  두 쪽 모두 같은 프로필
  (``--profile`` 또는 기본 프로필)로 두고 판별로 짝지어 z를 낸다(``profile_ab.py``와 같은 방식).
- 카드가 바뀌면 덱을 섞은 결과도 바뀌므로 프로필 비교보다 판별 짝의 잡음이 크다. 판 수를 넉넉히 둔다.
- 프로필이 뺀 카드를 가리키면 그 규칙은 쓰이지 않는다. 넣은 카드를 위한 규칙은 변형용 프로필에 따로 쓴다
  (``--variant-profile``).
"""
import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_pool import DEFAULT_BUNDLE, ROOT, setup_dev_db  # noqa: E402

WORK = ROOT / '.temp' / 'ai-research' / 'ab'
LINE = re.compile(r'^([+-])\s*(\S+)\s+(\d+)\s*(손패|사이드)?$')


def parse_variant(text):
    ops = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        match = LINE.match(line)
        if not match:
            raise SystemExit(f'변형 파일 {number}번째 줄을 읽을 수 없습니다: {raw}')
        sign, code, count, place = match.groups()
        ops.append((sign, code, int(count), place))
    if not ops:
        raise SystemExit('변형 파일에 바꿀 카드가 없습니다.')
    return ops


def apply_variant(snapshot, ops):
    """``snapshot_deck`` 결과에 넣고 빼기를 적용한 새 스냅숏과 바뀐 내용 설명."""
    from card.models import Card
    from deck.validation import card_snapshot, fixed_placement

    result = copy.deepcopy(snapshot)
    rows = {row['card_id']: dict(row) for row in result['cards']}
    notes = []
    for sign, code, count, place in ops:
        card = Card.objects.filter(code=code).first()
        if not card:
            raise SystemExit(f'카드 코드를 찾을 수 없습니다: {code}')
        result['catalog'][str(card.id)] = card_snapshot(card)
        if sign == '-':
            row = rows.get(card.id)
            if not row or row['count'] < count:
                raise SystemExit(f'원래 덱에 {card.name}({code})이 {count}장 없습니다.')
            row['count'] -= count
            extra = row.get('hand', 0) + row.get('side', 0) - row['count']
            for key in ('side', 'hand'):
                cut = min(max(extra, 0), row.get(key, 0))
                row[key] = row.get(key, 0) - cut
                extra -= cut
            if row['count'] == 0:
                del rows[card.id]
            notes.append(f'-{card.name}×{count}')
        else:
            row = rows.setdefault(card.id, {'card_id': card.id, 'count': 0, 'hand': 0, 'side': 0})
            row['count'] += count
            if place == '손패':
                row['hand'] = row.get('hand', 0) + count
            elif place == '사이드':
                row['side'] = row.get('side', 0) + count
            row.update(fixed_placement(card, row['count'], row.get('hand', 0), row.get('side', 0)))
            notes.append(f'+{card.name}×{count}{" " + place if place else ""}')
    result['cards'] = list(rows.values())
    return result, notes


def composition_errors(snapshot, ruleset):
    """덱 구성 규칙(장수·캐릭터 카드 수·시작 배치). ``validate``는 레귤레이션이 없는 덱이면 이 검사를 건너뛴다."""
    from types import SimpleNamespace

    from deck.game_validation import validate_automatic_deck

    catalog = snapshot['catalog']
    character = SimpleNamespace(**snapshot['character'])
    trait_id = snapshot.get('trait_card_id')
    trait = SimpleNamespace(**catalog[str(trait_id)]) if str(trait_id) in catalog else None
    deck = SimpleNamespace(character_id=snapshot['character_id'], character=character, schema_version=2, trait_card=trait)
    rows = [
        SimpleNamespace(card=SimpleNamespace(**catalog[str(row['card_id'])]), count=row['count'],
                        hand=row.get('hand', 0), side=row.get('side', 0))
        for row in snapshot['cards']
    ]
    return list(validate_automatic_deck(deck, entries=rows, ruleset=ruleset, check_setup=True).errors)


def start_state(snapshot1, snapshot2, release, seed):
    from battlelog.automatic_services import initialize_automatic_document
    from battlelog.preparation import create_preparation
    from battlelog.preparation_services import state_from_preparation

    preparation = create_preparation({'p1': snapshot1, 'p2': snapshot2}, ai_sides=['p1', 'p2'])
    state = state_from_preparation(preparation, {'p1': snapshot1['character']['name'], 'p2': snapshot2['character']['name']})
    return initialize_automatic_document(state, release, seed=seed)['state']


def main():
    # 도움말(-h)도 cp949 콘솔에서 깨지지 않게 먼저 UTF-8로 바꾼다.
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--deck', required=True, help='원래 덱(개발 DB id, 묶음의 p1 덱)')
    parser.add_argument('--variant', required=True, help='변형 파일')
    parser.add_argument('--profile', help='두 쪽에 쓸 프로필 TOML(없으면 기본 프로필)')
    parser.add_argument('--variant-profile', help='바꾼 덱에만 쓸 프로필(없으면 --profile)')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=40)
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--check', action='store_true', help='검증만 하고 대전하지 않는다')
    args = parser.parse_args()
    setup_dev_db()
    from battlelog.automatic_services import automatic_mode_release
    from deck.models import Deck
    from deck.validation import snapshot_deck, validate

    import profile_ab

    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    release = automatic_mode_release()
    if release.content_hash != bundle['release']['content_hash']:
        raise SystemExit(f'개발 DB 릴리스({release.version})가 묶음({bundle["release"]["version"]})과 다릅니다. 묶음을 다시 만드세요.')
    decks = {deck.id: deck for deck in Deck.objects.select_related('character', 'regulation_version').filter(deleted=False)}
    base_deck = decks[int(args.deck)]
    variant_text = Path(args.variant).read_text(encoding='utf-8')
    original = snapshot_deck(base_deck, base_deck.regulation_version)
    snapshot, notes = apply_variant(original, parse_variant(variant_text))
    report = validate(snapshot, ruleset=bundle['ruleset'])
    print(f'덱 {args.deck} 「{base_deck.name}」 변형: {", ".join(notes)}')
    for item in report['issues']:
        print(f'  [{item["severity"]}] {item["message"]}')
    composition = composition_errors(snapshot, bundle['ruleset'])
    for message in composition:
        print(f'  [error] {message}')
    if not report['is_valid'] or composition:
        raise SystemExit('덱 검증을 통과하지 못했습니다.')
    print(f'  검증 통과(기술 {sum(r["count"] for r in snapshot["cards"])}장)')
    if args.check:
        return

    WORK.mkdir(parents=True, exist_ok=True)
    # 원래 덱 조합도 지금 코드로 다시 만든다(묶음을 만든 뒤 엔진 시작 상태의 필드가 바뀌었을 수 있다).
    # 덱이 같으면 묶음의 상태와 카드 배치·섞은 순서가 같다(같은 시드).
    labels = [k for k in bundle['pairs'] if k.split(':')[0] == str(args.deck)]
    pairs, variant_pairs = {}, {}
    for label in labels:
        opponent = decks[int(label.split(':')[1])]
        rival = snapshot_deck(opponent, base_deck.regulation_version or opponent.regulation_version)
        seed = f'audit:{args.deck}:{opponent.id}'
        names = bundle['pairs'][label]['names']
        pairs[label] = {'names': names, 'state': start_state(original, rival, release, seed)}
        variant_pairs[label] = {'names': names, 'state': start_state(snapshot, rival, release, seed)}
    print(f'  조합 {len(labels)}개 준비')

    span = f'{args.deck}_g{args.first_game}-{args.games}_c{profile_ab.code_version()}'
    # 프로필은 경로가 아니라 내용으로 구분한다(같은 파일을 고친 뒤 예전 결과를 다시 쓰지 않게).
    variant_profile = args.variant_profile or args.profile
    digest = hashlib.sha1((variant_text + profile_ab.digest(variant_profile)).encode()).hexdigest()[:8]
    base_tag = f'{span}_deckbase-{release.content_hash[:6]}-{profile_ab.digest(args.profile)}'
    new_tag = f'{span}_{Path(args.variant).stem}-{digest}'
    for tag, chosen, profile in ((base_tag, pairs, args.profile), (new_tag, variant_pairs, args.variant_profile or args.profile)):
        log = WORK / f'{tag}.log'
        if profile_ab.done(log):
            print(f'있음: {log.name}')
            continue
        data = {**bundle, 'pairs': chosen, 'profiles': {}}
        if profile:
            parsed = profile_ab.parse_profile_text(Path(profile).read_text(encoding='utf-8'))
            data['profiles'] = {'p1': {'id': None, 'name': Path(profile).name, 'deck_id': int(args.deck), **parsed}}
        bundle_path = WORK / f'{tag}.json'
        bundle_path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        print(f'대전: {tag} ({len(chosen)}개 조합 × {args.games}판)', flush=True)
        profile_ab.run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink(missing_ok=True)
    profile_ab.compare(WORK / f'{base_tag}.log', WORK / f'{new_tag}.log')


if __name__ == '__main__':
    main()
