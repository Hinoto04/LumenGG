"""끝난 자동 판정 대전 한 게임에서 자리마다 남길 만한 사실을 뽑는다(업적 ``common.achievements``이 쓴다).

리플레이 장면의 공개 이벤트만 읽으므로 어느 자리에서 본 장면이든 결과가 같다. 게임이 끝날 때 한 번 계산해
``SimulatorGameRecord.highlights``에 남긴다. 리플레이가 아직 있는 지난 게임은 ``backfill_game_highlights``로 채운다.

자리별 값(없던 일은 넣지 않는다)

- ``taken``: 받은 데미지의 합. 비용으로 낸 체력은 넣지 않는다.
- ``dealt``: 상대에게 준 데미지의 합. 상대가 스스로 받은 데미지는 넣지 않는다.
- ``healed``: 회복한 체력의 합. 최대 체력을 넘겨 버려진 몫은 넣지 않는다.
- ``blocked``: 보호막이 막은 데미지의 합
- ``low``: 상대보다 체력이 적었을 때의 가장 낮은 체력(0은 뺀다)
- ``combo``: 콤보가 이어진 배틀 한 번에 상대에게 준 데미지의 최댓값(콤보를 연 공격과 도중의 효과 포함)
- ``ultimate``: 마지막 데미지를 준 카드가 자신의 얼티밋이면 True
- ``feats``: 캐릭터 도전의 기록, ``full_frame``·``mind_control``·``scenes``: 플레이 도전의 기록 (``play_feats``).
  이것들만 그 자리에서 본 장면으로 센다.
"""

from .play_feats import character_feats, play_marks

SIDES = ('p1', 'p2')


def _number(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _other(side):
    return 'p2' if side == 'p1' else 'p1'


def _add(facts, key, amount):
    if amount > 0:
        facts[key] = facts.get(key, 0) + amount


def _views(frames):
    """장면마다 한 자리의 envelope. 두 자리가 모두 기록된 게임도 한 자리만 보면 된다."""
    for frame in frames:
        view = next((frame[side] for side in SIDES if isinstance(frame.get(side), dict)), None)
        if view:
            yield view


def _is_ultimate(views, instance_id):
    """장면에 앞면으로 나온 적이 있는 카드가 얼티밋인지. 마지막에 가까운 장면부터 찾는다."""
    for view in reversed(views):
        for player in ((view.get('state') or {}).get('players') or {}).values():
            for cards in (player.get('zones') or {}).values():
                for card in cards if isinstance(cards, list) else ():
                    if isinstance(card, dict) and card.get('instance_id') == instance_id and 'ultimate' in card:
                        return bool(card['ultimate'])
    return False


def game_highlights(frames, winner=''):
    """``winner``: 이긴 자리(없으면 빈 문자열). 이겨야 이루는 캐릭터 도전에 쓴다."""
    frames = list(frames)
    views = list(_views(frames))
    result = {side: {'taken': 0} for side in SIDES}
    if not views:
        return result
    players = ((views[0].get('state') or {}).get('players') or {})
    hp = {side: _number((players.get(side) or {}).get('hp')) for side in SIDES}
    dealt = dict.fromkeys(SIDES, 0)  # 이번 배틀에 준 데미지
    combo_side = None
    last_hit = None  # (공격한 쪽, 카드) 상대 체력을 마지막으로 깎은 카드
    played = {}  # 자리마다 마지막으로 배틀·콤보에 낸 카드
    for view in views:
        for event in view.get('events') or ():
            kind, payload = event.get('type'), event.get('payload') or {}
            if kind == 'hp_changed' and event.get('actor') in SIDES:
                side = event['actor']
                hp[side] = _number(payload.get('after'))
                if hp[side] and hp[side] < hp[_other(side)]:
                    result[side]['low'] = min(hp[side], result[side].get('low', hp[side]))
                _add(result[side], 'healed', _number(payload.get('amount')))
                if _number(payload.get('amount')) < 0:
                    card = payload.get('source_card_instance_id')
                    if not card and payload.get('source') in ('battle', 'clash', 'combo'):
                        # 예전 기록에는 데미지를 준 카드가 적혀 있지 않다. 그때 낸 카드로 본다.
                        card = played.get(_other(side))
                    last_hit = (_other(side), card)
            elif kind == 'damage_dealt' and payload.get('target') in SIDES:
                side, amount = payload['target'], _number(payload.get('amount'))
                result[side]['taken'] += amount
                dealt[_other(side)] += amount
                if event.get('actor') == _other(side):
                    _add(result[_other(side)], 'dealt', amount)
            elif kind == 'shield_absorbed' and event.get('actor') in SIDES:
                _add(result[event['actor']], 'blocked', _number(payload.get('amount')))
            elif kind == 'battle_revealed':
                dealt, combo_side = dict.fromkeys(SIDES, 0), None
                played = {side: (payload.get(side) or {}).get('card_instance_id') for side in SIDES}
            elif kind == 'combo_card_used':
                played[event.get('actor')] = payload.get('card_instance_id')
            elif kind == 'combo_started' and event.get('actor') in SIDES:
                combo_side = event['actor']
            if combo_side and dealt[combo_side] > result[combo_side].get('combo', 0):
                result[combo_side]['combo'] = dealt[combo_side]
            if kind == 'combo_ended':
                combo_side = None
    # 체력이 0이 된 게임에서만 마무리한 카드를 본다. 얼티밋은 카드 주인이 이긴 쪽이어야 한다.
    if last_hit and not hp[_other(last_hit[0])] and str(last_hit[1] or '').startswith(last_hit[0]):
        if _is_ultimate(views, last_hit[1]):
            result[last_hit[0]]['ultimate'] = True
    for side in SIDES:
        feats = character_feats(frames, side, winner)
        if feats:
            result[side]['feats'] = feats
        result[side].update(play_marks(frames, side, winner))
    return result
