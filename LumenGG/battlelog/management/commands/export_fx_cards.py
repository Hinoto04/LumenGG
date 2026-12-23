"""Export every playable card for the fixture effect browser (read-only).

Reads all characters and their attack/defense/special cards from the configured
database and writes play/fixtures/fx-cards.json.  Nothing is written to the
database.  The fixture page (``/?fixtures``) lists these cards so each card's
visual effects can be played, and scripts/play_fx_shots.py uses the same file.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from card.models import Card, Character


MOVE_OPS = {
    'break_card': 'break', 'break_cards': 'break', 'discard': 'list', 'invalidate_battle_card': 'hand',
}


def _destinations(node):
    """이 효과가 카드를 옮기는 도착 영역들(순서대로, 겹치면 한 번)."""
    found = []
    if isinstance(node, dict):
        zone = node.get('to_zone') if node.get('op') == 'move_card' else MOVE_OPS.get(node.get('op'))
        if isinstance(zone, str):
            found.append(zone)
        for value in node.values():
            found += _destinations(value)
    elif isinstance(node, list):
        for value in node:
            found += _destinations(value)
    return list(dict.fromkeys(found))


def _token_keys(node, found=None):
    """선택 이름(selection_key)마다 고르는 토큰의 종류."""
    found = {} if found is None else found
    if isinstance(node, dict):
        where = (node.get('selector') or {}).get('where') if isinstance(node.get('selector'), dict) else None
        if node.get('selection_key') and isinstance(where, dict) and where.get('token_key'):
            found[node['selection_key']] = where['token_key']
        for value in node.values():
            _token_keys(value, found)
    elif isinstance(node, list):
        for value in node:
            _token_keys(value, found)
    return found


def _spends(node, tokens):
    """이 효과가 없애는 카운터·토큰 {key: 개수}. 고른 만큼이나 모두면 None."""
    found = {}
    if isinstance(node, dict):
        op, amount = node.get('op'), node.get('amount')
        if op == 'change_counter' and isinstance(amount, dict):
            found[node.get('counter')] = None
        elif op == 'change_counter' and isinstance(amount, int) and amount < 0:
            found[node.get('counter')] = -amount
        elif op == 'set_counter' and node.get('value') == 0:
            found[node.get('counter')] = None
        elif op == 'delete_token' and node.get('selection_key') in tokens:
            found[tokens[node['selection_key']]] = None
        children = node.values()
    else:
        children = node if isinstance(node, list) else ()
    for value in children:
        for key, count in _spends(value, tokens).items():
            found[key] = None if count is None or found.get(key, 0) is None else max(found.get(key, 0), count)
    return found


def _count(value, fallback):
    """정해진 수면 그대로, 조건에 따라 바뀌면 기본값(else)이나 fallback."""
    if isinstance(value, dict):
        value = value.get('else')
    return value if isinstance(value, int) and value else fallback


def _damages(node):
    """이 효과가 주는 데미지 [{to: rival|self, amount, repeat, paid}]. 판에 따라 바뀌는 값은 어림한다."""
    found = []
    if isinstance(node, dict):
        op, amount = node.get('op'), node.get('amount')
        paid = op == 'change_hp' and (amount < 0 if isinstance(amount, int) else 'negate' in json.dumps(amount))
        if op == 'deal_damage' or paid:
            found.append({
                'to': 'self' if (node.get('player') or {}).get('controller') else 'rival',
                'amount': abs(_count(amount, 300)), 'repeat': _count(node.get('repeat', 1), 3), 'paid': paid,
            })
        for value in node.values():
            found += _damages(value)
    elif isinstance(node, list):
        for value in node:
            found += _damages(value)
    return found


def _hits(node):
    """픽스처가 보일 데미지: 체력 지불 하나와, 상대에게 주는 것 하나(없으면 자신이 받는 것 하나)."""
    damages = _damages(node)
    paid = [item for item in damages if item['paid']][:1]
    dealt = [item for item in damages if not item['paid']]
    dealt = ([item for item in dealt if item['to'] == 'rival'] or dealt)[:1]
    return [{key: item[key] for key in ('to', 'amount', 'repeat')} for item in paid + dealt]


def _triggered(card):
    """효과 번호마다 {key, label, moves, spends, hits}. key는 효과 id에서 카드 코드를 뺀 나머지(연출 묶음의 effects 키)."""
    prefix = f'{(card.code or "").lower()}-'
    return [
        {'key': str(ability.get('id') or '').removeprefix(prefix), 'label': ability.get('label') or '',
         'moves': _destinations([ability.get('cost'), ability.get('effects')]),
         'spends': [{'key': key, 'amount': amount} for key, amount in _spends([ability.get('cost'), ability.get('effects')], _token_keys(ability)).items()],
         'hits': _hits([ability.get('cost'), ability.get('effects')])}
        for ability in (card.effect_definition or {}).get('abilities', [])
        if ability.get('kind') == 'effect'
    ]


class Command(BaseCommand):
    help = '픽스처의 카드 연출 고르기용 카드 목록을 JSON으로 내보낸다(DB 읽기 전용).'

    def add_arguments(self, parser):
        parser.add_argument('--out', required=True)

    def handle(self, *args, **options):
        cards = [
            {
                'id': card.id, 'code': card.code, 'name': card.name,
                'ch': card.character.name, 'chid': card.character_id,
                'type': card.type, 'pos': card.pos, 'body': card.body,
                'f': card.frame, 'd': card.damage, 'text': card.text or '',
                'ult': card.ultimate, 'sp': card.special,
                'g': [card.g_top, card.g_mid, card.g_bot],
                'img': card.img_mid or card.img_sm or card.img,
                'img_sm': card.img_sm or card.img_mid or card.img,
                'effects': _triggered(card),
            }
            for card in Card.objects.select_related('character')
            .filter(type__in=['공격', '수비', '특수']).order_by('character_id', 'code', 'id')
        ]
        used = {card['chid'] for card in cards}
        chars = [
            {'id': character.id, 'name': character.name, 'color': character.color}
            for character in Character.objects.filter(id__in=used).order_by('id')
        ]
        out = Path(options['out'])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({'cards': cards, 'chars': chars}, ensure_ascii=False) + '\n', encoding='utf-8')
        self.stdout.write(f'캐릭터 {len(chars)}명, 카드 {len(cards)}장 → {out}')
