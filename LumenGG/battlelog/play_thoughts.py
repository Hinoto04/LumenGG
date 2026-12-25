"""리플레이의 "AI 판단": AI가 한 수를 고를 때 견준 선택지와 확률을 장면에 붙여 남긴다.

값은 AI가 고르면서 이미 계산한 것이다(``game.ai_thought``). 플레이어 브라우저가 계산한 판단은 답에 함께 실려 온다. 그래서 리플레이를
볼 때 아무것도 다시 계산하지 않는다. 브라우저가 보낸 값은 믿을 수 없으므로 정해진 칸과 크기만 남긴다(``clean``).

- 장면 데이터의 ``ai`` 칸에 ``[판단…]``으로 들어간다. 그 판단의 결과가 보이는 장면이다.
- AI의 패가 드러나므로 게임이 끝난 리플레이에서만 준다. 대회 매치는 남기지 않는다.
"""

FRAME_KEY = 'ai'
KINDS = ('ready', 'get', 'discard', 'catch', 'combo', 'decision', 'other')
HOWS = ('mix', 'best', 'plan')
MAX_OPTIONS = 14
MAX_CODES = 6
MAX_RIVALS = 12
MAX_ROUTE = 20


def _text(value, most):
    return value[:most] if isinstance(value, str) else ''


def _share(value):
    """0~1의 수. 아니면 ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return round(max(0.0, min(1.0, float(value))), 4)


def _count(value, most):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return 0
    return int(max(0, min(most, value)))


def _items(value, most):
    return value[:most] if isinstance(value, list) else []


def clean(value):
    """정해진 칸과 크기만 남긴 판단. 쓸 것이 없으면 ``None``."""
    if not isinstance(value, dict) or value.get('kind') not in KINDS or value.get('how') not in HOWS:
        return None
    options = []
    for item in _items(value.get('options'), MAX_OPTIONS):
        if not isinstance(item, dict):
            continue
        option = {
            'type': _text(item.get('type'), 40), 'codes': [_text(code, 40) for code in _items(item.get('codes'), MAX_CODES) if _text(code, 40)],
            'label': _text(item.get('label'), 120), 'p': _share(item.get('p')) or 0.0, 'win': _share(item.get('win')),
            'picked': item.get('picked') is True, 'out': item.get('out') is True,
        }
        options.append({key: found for key, found in option.items() if found or (key in ('p', 'win') and found is not None)})
    rival = [
        {'code': _text(item.get('code'), 40), 'p': _share(item.get('p')) or 0.0}
        for item in _items(value.get('rival'), MAX_RIVALS) if isinstance(item, dict) and _text(item.get('code'), 40)
    ]
    route = [_text(code, 40) for code in _items(value.get('route'), MAX_ROUTE) if _text(code, 40)]
    damage = _count(value.get('damage'), 99999)
    if not options and not route and not damage:
        return None
    found = {
        'options': options, 'rival': rival, 'route': route, 'damage': damage,
        'prompt': _text(value.get('prompt'), 300), 'more': _count(value.get('more'), 99),
    }
    return {'kind': value['kind'], 'how': value['how'], **{key: item for key, item in found.items() if item}}


def of_decision(decision, role, turn):
    """``AIDecision`` → 장면에 남길 판단. 어디서 얼마나 계산했는지(``by``·``ms``·``cols``·``cells``)를 더한다."""
    thought = clean(getattr(decision, 'thought', None))
    if thought is None:
        return None
    details = getattr(decision, 'details', None) or {}
    look = details.get('look') if isinstance(details.get('look'), dict) else {}
    client = details.get('client_ms')
    spent = {
        'ms': _count(client if client is not None else 1000 * float(look.get('sec') or 0), 99999),
        'cols': _count(details.get('cols') or look.get('cols'), 20), 'cells': _count(details.get('cells') or look.get('cells'), 999),
    }
    return {
        **thought, 'side': role, 'turn': _count(turn, 9999), 'by': 'server' if client is None else 'client',
        **{key: value for key, value in spent.items() if value},
    }


def named(thoughts, cards):
    """카드 코드마다 화면이 카드를 찾을 ``{card_id, name}``. ``cards``는 대전에 고정된 규칙의 카드(코드 → 정보)."""
    codes = {
        code for thought in thoughts for code in (
            *(code for option in thought.get('options') or [] for code in option.get('codes') or []),
            *(item['code'] for item in thought.get('rival') or []), *(thought.get('route') or []),
        )
    }
    return {code: {'card_id': cards[code].get('id'), 'name': cards[code].get('name') or code} for code in sorted(codes) if code in cards}


def frame_data(session, thoughts):
    """장면에 넣을 값. 카드 이름은 규칙 릴리스에서 찾는다."""
    from .automatic_services import _cached_ruleset

    cards = (_cached_ruleset(session.ruleset_release_id).get('cards') or {}) if session.ruleset_release_id else {}
    return {'thoughts': thoughts, 'cards': named(thoughts, cards)}


def payload(frames):
    """리플레이 응답의 ``ai``: ``{thoughts: {장면 번호(0부터): [판단…]}, cards: {코드: {card_id, name}}}``. 남은 판단이 없으면 ``None``."""
    thoughts, cards = {}, {}
    for index, frame in enumerate(frames):
        data = frame.get(FRAME_KEY)
        if isinstance(data, dict) and data.get('thoughts'):
            thoughts[str(index)] = data['thoughts']
            cards.update(data.get('cards') or {})
    return {'thoughts': thoughts, 'cards': cards} if thoughts else None
