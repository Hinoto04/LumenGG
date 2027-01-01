"""Snapshot-based draft, registration, replacement and setup validation."""
import copy
from collections import Counter
from types import SimpleNamespace
from card.models import Card
from battlelog.game.card_identity import is_passive_card
from .regulations import DEFAULT_RULES

CARD_FIELDS = ('id', 'name', 'code', 'character_id', 'type', 'ultimate', 'text', 'detail_text', 'effect_definition', 'trait_config', 'frame', 'damage', 'pos', 'body', 'special', 'hit', 'guard', 'counter', 'g_top', 'g_mid', 'g_bot', 'img', 'img_mid', 'img_sm')


def fixed_placement(card, count, hand, side):
    if getattr(card, 'ultimate', False):
        return {'hand': 0, 'side': 0}
    if not is_passive_card(card) and '특수' in str(getattr(card, 'type', '') or ''):
        return {'hand': 0, 'side': count}
    return {'hand': hand, 'side': side}


def card_snapshot(card):
    return {key: copy.deepcopy(getattr(card, key, None)) for key in CARD_FIELDS}


def snapshot_deck(deck, regulation=None):
    from .traits import selected_trait
    trait = deck.trait_card or selected_trait(deck.character_id)
    entries = list(deck.cids.select_related('card'))
    reserve = list(deck.reserve_entries.select_related('card'))
    cards = {str(row.card_id): card_snapshot(row.card) for row in entries + reserve}
    if trait:
        cards[str(trait.id)] = card_snapshot(trait)
    version = regulation if regulation is not None else deck.regulation_version
    return {'schema_version': 2, 'deck_id': deck.pk, 'name': deck.name,
            'character_id': deck.character_id, 'character': {'id': deck.character_id, 'name': deck.character.name, 'datas': copy.deepcopy(deck.character.datas), **{k: getattr(deck.character, k, '') for k in ('img', 'sd_img', 'body_img', 'icon_img', 'color')}},
            'trait_card_id': trait.id if trait else None,
            # 예전 덱은 얼티밋·특수 기술 위치를 다르게 저장한 경우가 있다.
            # 얼티밋은 항상 얼티밋 영역, 특수 기술은 항상 사이드 덱이다(룰북 p20).
            'cards': [{'card_id': e.card_id, 'count': e.count, **fixed_placement(e.card, e.count, e.hand, e.side)} for e in entries],
            'reserve_cards': [{'card_id': e.card_id, 'count': e.count} for e in reserve],
            'catalog': cards, 'regulation_version_id': version.pk if version else None,
            'regulation_rules': copy.deepcopy(version.rules) if version else None}


def baseline(snapshot):
    return {key: copy.deepcopy(snapshot.get(key)) for key in ('character_id', 'trait_card_id', 'cards')}


def snapshot_candidate(data, user):
    from card.models import Character
    from .regulations import accessible_versions
    character = Character.objects.get(pk=data.get('character_id'))
    entries, reserve = data.get('cards', []), data.get('reserve_cards', [])
    if not isinstance(entries, list) or not isinstance(reserve, list) or len(entries) + len(reserve) > 1000:
        raise ValueError('Invalid card list.')
    ids = {row['card_id'] for row in entries + reserve}
    if data.get('trait_card_id'):
        ids.add(data['trait_card_id'])
    cards = Card.objects.in_bulk(ids)
    version = accessible_versions(user).filter(pk=data.get('regulation_version_id')).first()
    if not version and data.get('deck_id'):
        from .models import Deck
        from .views.views import can_view_deck
        context = Deck.objects.filter(pk=data['deck_id'], deleted=False, regulation_version_id=data.get('regulation_version_id')).first()
        if context and can_view_deck(user, context):
            version = context.regulation_version
    if data.get('regulation_version_id') and not version:
        raise ValueError('Unavailable regulation.')
    return {'schema_version': 2, 'character_id': character.pk, 'character': {'id': character.pk, 'name': character.name, 'datas': character.datas},
            'trait_card_id': data.get('trait_card_id'), 'cards': entries, 'reserve_cards': reserve,
            'catalog': {str(pk): card_snapshot(card) for pk, card in cards.items()},
            'regulation_version_id': version.pk if version else None, 'regulation_rules': version.rules if version else None}


SUDDEN_DEATH_HP = 1000


def _hand_limit_at(character_data, hp):
    """체력 ``hp``에서의 패 상한. 표가 없으면 기본 시작 패 5장."""
    table = {}
    for threshold, limit in ((character_data or {}).get('hand') or {}).items():
        try:
            table[int(threshold)] = int(limit)
        except (TypeError, ValueError):
            continue
    if not table:
        return 5
    return next((table[key] for key in sorted(table) if hp <= key), table[max(table)])


def setup_sizes(registered, active, ruleset=None, *, sudden_death=False):
    """시작 손패·리스트 장수(캐릭터·카드의 덱 규칙 포함).

    ``sudden_death``: 서든 데스의 시작 패는 체력 1000에서의 패 상한만큼이다(룰 5.2.2). 사이드 덱은 보통 준비와
    같은 장수(20장 덱이면 6장)이므로 패가 늘어난 만큼 리스트가 줄어든다. 손패·리스트에 둘 수 있는 기술(특수
    기술·얼티밋 제외)이 모자라면 있는 만큼만 손패, 리스트 순으로 채운다.

    무금제 덱은 기술 카드가 20장이 아닐 수 있다. 손패 5장·리스트 9장을 먼저 채우고 나머지를 사이드에 둔다.
    """
    from .game_validation import _card_definition, _character_deck_rules, merge_deck_rules

    catalog = registered['catalog']
    trait = catalog.get(str(active.get('trait_card_id')))
    deck = SimpleNamespace(
        character_id=registered['character_id'], character=SimpleNamespace(**registered['character']),
        schema_version=2, trait_card=SimpleNamespace(**trait) if trait else None,
    )
    rows = [row for row in active.get('cards') or [] if str(row['card_id']) in catalog]
    rules = merge_deck_rules(
        _character_deck_rules(deck, ruleset),
        *(
            (_card_definition(SimpleNamespace(**catalog[str(row['card_id'])]), ruleset) or {}).get(
                'deck_rules_when_included',
            ) or {}
            for row in rows
        ),
    )
    hand, listed = int(rules.get('opening_hand_size', 5)), int(rules.get('opening_list_size', 9))
    placeable = 0
    for row in rows:
        card = catalog[str(row['card_id'])]
        if not card.get('ultimate') and '특수' not in str(card.get('type') or '') and isinstance(row.get('count'), int):
            placeable += row['count']
    if not sudden_death:
        if registered.get('regulation_rules') is None:
            hand = min(hand, placeable)
            listed = min(listed, placeable - hand)
        return hand, listed
    released = ((ruleset or {}).get('characters') or {}).get(str(registered['character_id'])) or {}
    data = {
        **((released.get('datas') if released else registered['character'].get('datas')) or {}),
        **((trait or {}).get('trait_config') or {}),
    }
    placed = min(hand + listed, placeable)
    hand = min(_hand_limit_at(data, SUDDEN_DEATH_HP), placeable)
    return hand, max(placed - hand, 0)


def validate(snapshot, *, stage='registration', active=None, ruleset=None, sudden_death=False):
    if stage not in ('draft', 'registration', 'replacement', 'setup'):
        raise ValueError('Invalid validation stage.')
    issues = []
    def issue(code, message, ids=(), *, severity='error'):
        issues.append({'code': code, 'severity': severity, 'card_ids': list(ids), 'message': message})
    catalog = snapshot.get('catalog') or {}
    unrestricted = snapshot.get('regulation_rules') is None
    policy = {**DEFAULT_RULES, **(snapshot.get('regulation_rules') or {})}
    current = active if active is not None else baseline(snapshot)
    if not isinstance(current, dict) or current.get('character_id') != snapshot.get('character_id'):
        issue('character_fixed', '등록한 캐릭터는 교체할 수 없습니다.')
        current = baseline(snapshot)
    def counts(rows, *, placement=False):
        result = Counter()
        if not isinstance(rows, list) or len(rows) > 1000:
            issue('invalid_entries', '카드 목록이 올바르지 않습니다.')
            return result
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                issue('invalid_entry', '카드 항목이 올바르지 않습니다.')
                continue
            pk, n = row.get('card_id'), row.get('count')
            if isinstance(pk, bool) or not isinstance(pk, int) or str(pk) not in catalog:
                issue('unknown_card', '등록되지 않은 카드입니다.')
                continue
            if pk in seen:
                issue('duplicate_entry', '카드 항목이 중복되었습니다.', [pk])
            seen.add(pk)
            if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 1000:
                issue('invalid_count', '수량이 올바르지 않습니다.', [pk])
                continue
            if placement:
                h, s = row.get('hand', 0), row.get('side', 0)
                if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (h, s)) or h + s > n:
                    issue('invalid_placement', '시작 배치 수량이 올바르지 않습니다.', [pk])
            result[pk] += n
        return result
    base = counts(snapshot.get('cards', []))
    reserve = counts(snapshot.get('reserve_cards', []))
    used = counts(current.get('cards', []), placement=True)
    base_trait = snapshot.get('trait_card_id')
    trait_id = current.get('trait_card_id')
    if isinstance(trait_id, bool) or (trait_id is not None and not isinstance(trait_id, int)):
        issue('trait_required', '특성 선택이 올바르지 않습니다.')
        trait_id = None
    for target in (base_trait, trait_id):
        trait = catalog.get(str(target)) or {}
        if not target or not is_passive_card(trait) or trait.get('character_id') != snapshot['character_id']:
            issue('trait_required', '선택한 캐릭터의 특성 1장을 지정해주세요.', [target] if target else [])
    registered = base + reserve
    if base_trait:
        registered[base_trait] += 1
    active_counts = used.copy()
    if trait_id:
        active_counts[trait_id] += 1
    if not unrestricted and sum(reserve.values()) > policy['reserve_limit']:
        issue('reserve_limit', f'교체 덱 등록 한도를 초과했습니다. ({sum(reserve.values())}/{policy["reserve_limit"]})', reserve)
    for pk, n in active_counts.items():
        if ruleset and str((catalog.get(str(pk)) or {}).get('code') or '') not in ruleset.get('cards', {}):
            issue('unreleased_card', f'자동 모드를 지원하지 않는 카드입니다: {(catalog.get(str(pk)) or {}).get("name") or pk}', [pk])
        if n > registered[pk]:
            issue('unregistered_card', '등록한 카드 수량을 초과했습니다.', [pk])
    for pk in used:
        if is_passive_card(catalog[str(pk)]):
            issue('trait_in_techniques', '특성은 기술 카드 구성에 넣을 수 없습니다.', [pk])
    if not unrestricted:
        for pk in reserve:
            card = catalog[str(pk)]
            if is_passive_card(card) and card['character_id'] != snapshot['character_id']:
                issue('foreign_trait', '같은 캐릭터의 특성만 등록할 수 있습니다.', [pk])
            elif not is_passive_card(card) and not any(k in (card.get('type') or '') for k in ('공격', '수비', '특수')):
                issue('invalid_reserve_type', '교체 덱에 등록할 수 없는 카드입니다.', [pk])
    def techniques(counter):
        return Counter({pk: n for pk, n in counter.items() if not (catalog[str(pk)].get('ultimate') or is_passive_card(catalog[str(pk)]))})
    old_tech, new_tech = techniques(base), techniques(used)
    swap_counts = {'technique': max(sum((new_tech - old_tech).values()), sum((old_tech - new_tech).values())),
                   'trait': int(trait_id != base_trait),
                   'ultimate': int({pk: n for pk, n in base.items() if catalog[str(pk)].get('ultimate')} != {pk: n for pk, n in used.items() if catalog[str(pk)].get('ultimate')})}
    if not unrestricted and stage in ('replacement', 'setup'):
        for kind, count in swap_counts.items():
            if count > policy[f'{kind}_swap_limit']:
                issue(f'{kind}_swap_limit', f'{kind}: 교체 한도를 초과했습니다. ({count}/{policy[f"{kind}_swap_limit"]})')
    if not unrestricted:
        for key, code in (('bans', 'banned_card'), ('combinations', 'restricted_combination')):
            for rule in policy[key]:
                pool = registered if rule.get('scope', 'registered') == 'registered' else active_counts
                matched = [pk for pk in rule['card_ids'] if pool[pk] > 0]
                if matched and (key == 'bans' or len(matched) == len(rule['card_ids'])):
                    names = ' + '.join((catalog.get(str(pk)) or {}).get('name', str(pk)) for pk in matched)
                    issue(code, f'{"금지 카드" if key == "bans" else "제한 조합"}: {names}', matched)
    readable = not any(i['code'] in ('invalid_count', 'unknown_card', 'invalid_entry', 'invalid_entries', 'invalid_placement') for i in issues)
    sizes = (
        setup_sizes(snapshot, current, ruleset, sudden_death=sudden_death)
        if readable and (sudden_death or (unrestricted and stage == 'setup')) else None
    )
    if not unrestricted and not any(i['code'] in ('invalid_count', 'unknown_card', 'invalid_entry', 'invalid_entries', 'invalid_placement', 'unreleased_card') for i in issues):
        from .game_validation import validate_automatic_deck
        character = SimpleNamespace(**snapshot['character'])
        trait = SimpleNamespace(**catalog[str(trait_id)]) if str(trait_id) in catalog else None
        deck = SimpleNamespace(character_id=snapshot['character_id'], character=character, schema_version=2, trait_card=trait)
        rows = [SimpleNamespace(card=SimpleNamespace(**catalog[str(row['card_id'])]), count=row['count'], hand=row.get('hand', 0), side=row.get('side', 0)) for row in current.get('cards', [])]
        report = validate_automatic_deck(deck, entries=rows, ruleset=ruleset, check_setup=stage == 'setup', setup_sizes=sizes)
        for message in report.errors:
            issue('deck_composition', message, [int(pk) for pk, c in catalog.items() if c.get('name') and c['name'] in message])
    if unrestricted and stage == 'setup' and sizes:
        # 무금제는 덱 구성만 자유롭다. 시작 패·리스트 장수는 규정이 있는 덱과 같이 지킨다.
        hand = listed = 0
        for row in current['cards']:
            card = catalog[str(row['card_id'])]
            if card.get('ultimate') or is_passive_card(card) or '특수' in str(card.get('type') or ''):
                continue
            in_hand, in_side = int(row.get('hand') or 0), int(row.get('side') or 0)
            hand += in_hand
            listed += row['count'] - in_hand - in_side
        if hand != sizes[0]:
            issue('setup_hand', f'공개할 시작 패는 정확히 {sizes[0]}장이어야 합니다. (현재 {hand}장)')
        if listed != sizes[1]:
            issue('setup_list', f'시작 리스트는 정확히 {sizes[1]}장이어야 합니다. (현재 {listed}장)')
    if unrestricted and stage == 'setup':
        # 무금제여도 시작 배치 규칙(룰북 p20)은 적용한다.
        for row in current.get('cards', []) if isinstance(current.get('cards'), list) else []:
            card = catalog.get(str((row or {}).get('card_id'))) if isinstance(row, dict) else None
            if not card or is_passive_card(card):
                continue
            count, hand, side = (int(row.get(key) or 0) for key in ('count', 'hand', 'side'))
            if card.get('ultimate'):
                if hand or side:
                    issue('setup_placement', f'{card.get("name")}: 얼티밋은 패·사이드 대신 얼티밋 영역에 배치해주세요.', [row['card_id']])
            elif '특수' in str(card.get('type') or '') and (hand or side != count):
                issue('setup_placement', f'{card.get("name")}: 특수 기술은 전부 사이드 덱에 있어야 합니다.', [row['card_id']])
    if stage == 'draft':
        for item in issues:
            if item['code'] not in ('invalid_count', 'unknown_card', 'invalid_entry', 'invalid_entries', 'invalid_placement', 'duplicate_entry'):
                item['severity'] = 'warning'
    return {'stage': stage, 'regulation_version_id': snapshot.get('regulation_version_id'), 'issues': issues,
            'is_valid': not any(i['severity'] == 'error' for i in issues), 'swap_counts': swap_counts}
