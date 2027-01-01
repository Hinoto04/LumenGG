"""Private, versioned pre-game selection shared by calculators and simulators."""
import copy
import hashlib
import json
import uuid
from deck.validation import baseline, validate

SIDES = ('p1', 'p2')


def create_preparation(registrations, *, number=1, ai_sides=()):
    players = {}
    for side in SIDES:
        registered = copy.deepcopy(registrations[side])
        players[side] = {'registered': registered, 'active': baseline(registered) if registered else None, 'ready': side in ai_sides}
    return {'version': 1, 'game_number': number, 'status': 'editing', 'players': players, 'receipts': {}}


def arrange_ai_setup(preparation, ai_sides, ruleset=None):
    """AI 자리의 시작 배치를 규칙에 맞춘다. AI는 준비 화면에서 직접 고칠 수 없다."""
    from .preparation_timer import final_active

    for side in ai_sides:
        player = preparation['players'][side]
        active = final_active(player, ruleset) if player['registered'] else None
        if active is not None:
            player['active'] = active
    return preparation


def apply_preparation(preparation, side, body, *, ruleset=None, finished=False, ai_sides=(), registration=None):
    if side not in SIDES:
        raise ValueError('자신의 좌석만 준비할 수 있습니다.')
    try:
        request_id = str(uuid.UUID(str(body['request_id'])))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError('준비 요청 번호가 올바르지 않습니다.') from exc
    fingerprint = hashlib.sha256(json.dumps({'side': side, 'body': body}, sort_keys=True).encode()).hexdigest()
    old = preparation.get('receipts', {}).get(request_id)
    if old:
        if old != fingerprint:
            raise ValueError('요청 번호를 다른 입력에 재사용할 수 없습니다.')
        return preparation, False
    if body.get('expected_version') != preparation['version']:
        raise ValueError('준비 정보가 변경되었습니다. 최신 상태를 확인해주세요.')
    if body.get('preparation_action') == 'next_game':
        if preparation['status'] != 'playing' or not finished:
            raise ValueError('게임 종료 후 다음 게임을 준비할 수 있습니다.')
        result = arrange_ai_setup(next_preparation(preparation, ai_sides=ai_sides), ai_sides, ruleset)
        result['receipts'][request_id] = fingerprint
        return result, False
    if preparation['status'] != 'editing':
        raise ValueError('게임 시작 후에는 교체할 수 없습니다.')
    action = body.get('preparation_action')
    result = copy.deepcopy(preparation)
    player = result['players'][side]
    sudden_death = bool(result.get('sudden_death'))
    if action == 'cancel':
        player['ready'] = False
    elif action == 'select_deck':
        if sudden_death:
            raise ValueError('서든 데스에서는 덱을 바꿀 수 없습니다.')
        if registration is None or player['ready']:
            raise ValueError('준비 중에 제출 덱을 선택해주세요.')
        player.update(registered=copy.deepcopy(registration), active=baseline(registration))
        # 상대 캐릭터가 바뀌었으니 상대도 사이드·손패를 다시 볼 수 있게 준비 완료를 푼다.
        for other, row in result['players'].items():
            if other != side and other not in ai_sides:
                row['ready'] = False
    elif action in ('save', 'ready'):
        if not player['registered']:
            raise ValueError('제출 덱을 선택해주세요.')
        if player['ready']:
            raise ValueError('준비 완료를 철회한 뒤 수정해주세요.')
        candidate = body.get('active', player['active'])
        report = validate(player['registered'], stage='setup' if action == 'ready' else 'draft', active=candidate, ruleset=ruleset, sudden_death=sudden_death)
        if not report['is_valid']:
            # This response is sent only to the authenticated player making it.
            raise ValueError('; '.join(i['message'] for i in report['issues'] if i['severity'] == 'error'))
        player['active'] = copy.deepcopy(candidate)
        player['ready'] = action == 'ready'
    else:
        raise ValueError('지원하지 않는 준비 요청입니다.')
    start = all(p['ready'] for p in result['players'].values())
    if start:
        # Revalidate both players using the same immutable policy and release.
        for p in result['players'].values():
            report = validate(p['registered'], stage='setup', active=p['active'], ruleset=ruleset, sudden_death=sudden_death)
            if not report['is_valid']:
                raise ValueError('확정할 수 없는 준비 상태입니다.')
        result['status'] = 'playing'
    result['version'] += 1
    result['receipts'][request_id] = fingerprint
    result['receipts'] = dict(list(result['receipts'].items())[-128:])
    return result, start


def next_preparation(previous, *, ai_sides=()):
    result = create_preparation({s: p['registered'] for s, p in previous['players'].items()}, number=previous['game_number'] + 1, ai_sides=ai_sides)
    result['version'] = previous['version'] + 1
    result['receipts'] = copy.deepcopy(previous.get('receipts', {}))
    return result


def preparation_view(preparation, side='viewer', *, operator=False):
    from .preparation_timer import preparation_clock

    if not preparation:
        return None
    result = {k: preparation[k] for k in ('version', 'game_number', 'status')}
    clock = preparation_clock(preparation)
    if clock:
        result['clock'] = clock
    if preparation.get('sudden_death') and preparation['status'] == 'editing':
        # 서든 데스 준비: 이 게임을 새로 시작한다. ``hand``·``list``는 자리마다 맞춰야 할 시작 패·리스트 장수(나머지가 사이드).
        result['sudden_death'] = {
            key: copy.deepcopy(preparation['sudden_death'].get(key) or {}) for key in ('hand', 'list')
        }
    result['players'] = {}
    for target, player in preparation['players'].items():
        row = {'ready': player['ready']}
        character = (player.get('registered') or {}).get('character') or {}
        if character.get('name'):
            # 캐릭터는 대전 시작 전에도 서로 안다(방·퀵 매치 대기실과 같다). 덱 구성은 감춘다.
            row['character'] = {
                key: character.get(key) for key in ('id', 'name', 'img', 'icon_img', 'color')
                if character.get(key)
            }
        if target == side or operator:
            row.update(registered=copy.deepcopy(player['registered']), active=copy.deepcopy(player['active']))
        elif preparation['status'] == 'playing':
            policy = (player.get('registered') or {}).get('regulation_rules') or {}
            if policy.get('reserve_public'):
                row['reserve_cards'] = copy.deepcopy(player['registered']['reserve_cards'])
            if policy.get('swaps_public'):
                # Disclosure of composition never discloses opening hand/side placement.
                row['active'] = {k: copy.deepcopy(player['active'][k]) for k in ('character_id', 'trait_card_id')}
                row['active']['cards'] = [{k: e[k] for k in ('card_id', 'count')} for e in player['active']['cards']]
            visible = {e['card_id'] for e in row.get('reserve_cards', [])}
            visible.update(e['card_id'] for e in row.get('active', {}).get('cards', []))
            if row.get('active', {}).get('trait_card_id'):
                visible.add(row['active']['trait_card_id'])
            if visible:
                row['public_catalog'] = {str(pk): {k: player['registered']['catalog'][str(pk)].get(k) for k in ('name', 'code', 'img_sm')} for pk in visible}
        result['players'][target] = row
    return result
