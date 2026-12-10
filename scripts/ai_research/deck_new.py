"""새 덱 대전: 개발 DB에 덱이 없는 캐릭터(예: CMYK)의 덱을 카드 목록 파일로 만들어 묶음의 모든 덱과 붙인다.

    python scripts/ai_research/deck_new.py --character CMYK --deck-file docs/characters/decks/CMYK_새덱_A.txt --check
    python scripts/ai_research/deck_new.py --character CMYK --deck-file A.txt --games 8
    python scripts/ai_research/deck_new.py --character CMYK --deck-file B.txt --base-file A.txt --games 8   # A 대 B

덱 파일(한 줄에 하나, # 뒤는 주석). ``deck_ab.py`` 변형 파일의 「+」 줄과 같다:

    + DFR-AT-003 2          # 리스트에 2장
    + DFR-AT-010 1 손패     # 시작 패
    + CRS-AT-054 1 사이드   # 사이드 덱(특수 기술은 늘 사이드, 얼티밋은 늘 얼티밋 영역)

- 개발 DB(``.temp/play-dev/play.sqlite``)는 읽기만 한다. 덱을 DB에 쓰지 않는다.
- 특성 카드는 캐릭터 기본 특성. 레귤레이션은 묶음 덱 중 하나(``--regulation-deck``, 기본 41)의 것을 쓴다.
- 상대는 묶음에 있는 모든 p1 덱(22개). 시드는 ``new:<캐릭터>:<상대 덱>``이라 같은 상대에게는 두 덱 파일이 같은 시드를 쓴다.
- ``--base-file``이 없으면 승률만 낸다. 있으면 두 덱을 판별로 짝지어 z를 낸다(``profile_ab.py``와 같은 방식).
- ``--profile``은 두 쪽 p1에 쓴다(없으면 기본 프로필).
- ``--base-profile``은 기준 쪽 p1에만 쓴다(``none``이면 기본 프로필). ``--base-file``이 없으면 기준 덱은 ``--deck-file``과 같다.
  같은 덱의 프로필 있음/없음 비교: ``--deck-file A.txt --profile P.toml --base-profile none``.
- ``--save-bundle``은 대전하지 않고 새 덱(p1)의 조합 묶음을 저장한다(``decision_log.py --bundle``에 준다).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_pool import DEFAULT_BUNDLE, setup_dev_db  # noqa: E402
from deck_ab import WORK, composition_errors, parse_variant, start_state  # noqa: E402


def build_snapshot(character, ops, regulation):
    from card.models import Card
    from deck.traits import selected_trait
    from deck.validation import card_snapshot, fixed_placement

    trait = selected_trait(character.id)
    rows, catalog = {}, {}
    for sign, code, count, place in ops:
        if sign != '+':
            raise SystemExit(f'새 덱 파일에는 「+」 줄만 쓴다: - {code}')
        card = Card.objects.filter(code=code).first()
        if not card:
            raise SystemExit(f'카드 코드를 찾을 수 없습니다: {code}')
        catalog[str(card.id)] = card_snapshot(card)
        row = rows.setdefault(card.id, {'card_id': card.id, 'count': 0, 'hand': 0, 'side': 0})
        row['count'] += count
        if place == '손패':
            row['hand'] += count
        elif place == '사이드':
            row['side'] += count
        row.update(fixed_placement(card, row['count'], row['hand'], row['side']))
    if trait:
        catalog[str(trait.id)] = card_snapshot(trait)
    return {
        'schema_version': 2, 'deck_id': None, 'name': f'{character.name} 연구 덱',
        'character_id': character.id,
        'character': {
            'id': character.id, 'name': character.name, 'datas': character.datas,
            **{key: getattr(character, key, '') for key in ('img', 'sd_img', 'body_img', 'icon_img', 'color')},
        },
        'trait_card_id': trait.id if trait else None,
        'cards': list(rows.values()), 'reserve_cards': [], 'catalog': catalog,
        'regulation_version_id': regulation.pk if regulation else None,
        'regulation_rules': regulation.rules if regulation else None,
    }


def checked(path, character, regulation, ruleset):
    from deck.validation import validate

    text = Path(path).read_text(encoding='utf-8')
    snapshot = build_snapshot(character, parse_variant(text), regulation)
    report = validate(snapshot, ruleset=ruleset)
    print(f'{Path(path).name}: 기술 {sum(row["count"] for row in snapshot["cards"])}장')
    for item in report['issues']:
        print(f'  [{item["severity"]}] {item["message"]}')
    composition = composition_errors(snapshot, ruleset)
    for message in composition:
        print(f'  [error] {message}')
    if not report['is_valid'] or composition:
        raise SystemExit('덱 검증을 통과하지 못했습니다.')
    print('  검증 통과')
    return snapshot, text


def win_rate(log):
    games = wins = 0
    for line in Path(log).read_text(encoding='utf-8').splitlines():
        if '판: ' not in line:
            continue
        games += 1
        wins += '판: p1' in line
    return wins, games


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--character', required=True, help='캐릭터 이름(예: CMYK)')
    parser.add_argument('--deck-file', required=True)
    parser.add_argument('--base-file', help='비교할 기준 덱 파일')
    parser.add_argument('--profile', help='p1 프로필 TOML')
    parser.add_argument('--base-profile', help='기준 쪽 p1 프로필 TOML(none이면 기본 프로필). 없으면 --profile')
    parser.add_argument('--save-bundle', help='대전하지 않고 새 덱의 조합 묶음을 이 경로에 저장한다')
    parser.add_argument('--regulation-deck', type=int, default=41, help='레귤레이션을 빌려 올 개발 DB 덱 id')
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--games', type=int, default=8, help='상대 덱당 판 수')
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--check', action='store_true', help='검증만 하고 대전하지 않는다')
    args = parser.parse_args()
    setup_dev_db()
    from battlelog.automatic_services import automatic_mode_release
    from card.models import Character
    from deck.models import Deck
    from deck.validation import snapshot_deck

    import profile_ab

    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    release = automatic_mode_release()
    if release.content_hash != bundle['release']['content_hash']:
        raise SystemExit(f'개발 DB 릴리스({release.version})가 묶음({bundle["release"]["version"]})과 다릅니다. 묶음을 다시 만드세요.')
    character = Character.objects.filter(name=args.character).first()
    if not character:
        raise SystemExit(f'캐릭터를 찾을 수 없습니다: {args.character}')
    decks = {deck.id: deck for deck in Deck.objects.select_related('character', 'regulation_version').filter(deleted=False)}
    regulation = decks[args.regulation_deck].regulation_version
    if args.base_profile and not args.base_file:
        args.base_file = args.deck_file
    files = [('new', args.deck_file)] + ([('base', args.base_file)] if args.base_file else [])
    profiles = {'new': args.profile, 'base': args.profile}
    if args.base_profile:
        profiles['base'] = None if args.base_profile.lower() == 'none' else args.base_profile
    built = {key: checked(path, character, regulation, bundle['ruleset']) for key, path in files}
    if args.check:
        return

    opponents = sorted({int(label.split(':')[0]) for label in bundle['pairs']})
    rivals = {deck_id: snapshot_deck(decks[deck_id], regulation or decks[deck_id].regulation_version) for deck_id in opponents}
    WORK.mkdir(parents=True, exist_ok=True)
    span = f'new-{character.id}_g{args.first_game}-{args.games}_c{profile_ab.code_version()}'
    logs = {}
    for key, (snapshot, text) in built.items():
        pairs = {
            # 라벨 앞자리는 캐릭터마다 다르게 둔다(덱 id 0을 같이 쓰면 decision_log 기록 파일이 섞인다).
            f'{1000 + character.id}:{deck_id}': {
                'names': [character.name, decks[deck_id].character.name],
                'state': start_state(snapshot, rivals[deck_id], release, f'new:{character.id}:{deck_id}'),
            }
            for deck_id in opponents
        }
        profile = profiles[key]
        digest = hashlib.sha1((text + profile_ab.digest(profile)).encode()).hexdigest()[:8]
        tag = f'{span}_{Path(files[0][1] if key == "new" else args.base_file).stem}-{digest}'
        log = WORK / f'{tag}.log'
        logs[key] = log
        if args.save_bundle:
            if key == 'new':
                data = {**bundle, 'pairs': pairs, 'profiles': {}}
                Path(args.save_bundle).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
                print(f'묶음 저장: {args.save_bundle} ({len(pairs)}개 조합)')
            continue
        if profile_ab.done(log):
            print(f'있음: {log.name}')
            continue
        data = {**bundle, 'pairs': pairs, 'profiles': {}}
        if profile:
            parsed = profile_ab.parse_profile_text(Path(profile).read_text(encoding='utf-8'))
            data['profiles'] = {'p1': {'id': None, 'name': Path(profile).name, 'deck_id': None, **parsed}}
        bundle_path = WORK / f'{tag}.json'
        bundle_path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        print(f'대전: {tag} ({len(pairs)}개 상대 × {args.games}판)', flush=True)
        profile_ab.run(bundle_path, log, args.first_game, args.games, args.workers)
        bundle_path.unlink(missing_ok=True)
    if args.save_bundle:
        return
    for key, log in logs.items():
        wins, games = win_rate(log)
        print(f'{key}: {Path(log).name} 승률 {wins}/{games} = {wins / max(games, 1):.3f}')
    if 'base' in logs:
        profile_ab.compare(logs['base'], logs['new'])


if __name__ == '__main__':
    main()
