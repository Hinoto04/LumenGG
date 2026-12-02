"""가치망 학습용 국면 기록: AI 대 AI 대전의 레디 결정마다 그 좌석이 보는 국면과 최종 승패.

국면은 관측(``engine.observe(..., include_memory=True)``)에서 그 좌석이 알 수 있는 것만 뽑아
원자료(카드 코드 목록, 수치)로 남긴다. 학습할 수치 특징은 학습 스크립트(``scripts/value_net``)가
만든다. 그래서 특징을 바꿔도 데이터를 다시 모을 필요가 없다.

한 줄(JSON) 예::

    {"v": 1, "turn": 4, "me": {"char": "루트", "hp": 4800, "fp": 3, "hand": [...], ...},
     "rival": {"char": "린", "hp": 3800, "hand_known": [...], "hand_size": 5, ...},
     "result": 1.0, "final_turn": 11, "pair": "9:13", "game": 0}

``result``는 이 국면의 좌석(me)이 이겼으면 1, 졌으면 0, 무승부·중단이면 0.5.
"""

POSITION_FORMAT = 1


def _codes(cards):
    return [
        str(card.get('code')) for card in cards or []
        if isinstance(card, dict) and card.get('code') and not card.get('hidden')
    ]


def _counters(passive_state):
    counters = {}
    for name, value in (passive_state or {}).items():
        if isinstance(value, dict):
            value = value.get('count', value.get('value', 1 if value else 0))
        if isinstance(value, bool):
            value = int(value)
        if isinstance(value, (int, float)):
            counters[str(name)] = value
    return counters


def _player(player, *, own):
    zones = player.get('zones') or {}
    character = player.get('character') or {}
    entry = {
        'char': str(character.get('name') or player.get('name') or ''),
        'hp': player.get('hp'), 'initial_hp': player.get('initial_hp'), 'fp': player.get('fp'),
        'list': _codes(zones.get('list')),
        'lumen': _codes(zones.get('lumen')),
        'lumen_size': len(zones.get('lumen') or []),
        'break': _codes(zones.get('break')),
        'side_size': len(zones.get('side') or []),
        'counters': _counters(player.get('passive_state')),
    }
    if own:
        entry['hand'] = _codes(zones.get('hand'))
        entry['ultimate'] = _codes(zones.get('ultimate'))
    return entry


def position_record(observation, side):
    """``side``가 보는 국면(승패 라벨 전)."""
    state = observation.get('state') or {}
    players = state.get('players') or {}
    rival_side = 'p2' if side == 'p1' else 'p1'
    memory = observation.get('memory') or {}
    rival = _player(players.get(rival_side) or {}, own=False)
    rival['hand_known'] = _codes(memory.get('rival_hand') or memory.get('rival_ready_pool'))
    rival['hand_size'] = memory.get('rival_hand_size', len((players.get(rival_side) or {}).get('zones', {}).get('hand') or []))
    rival['recent'] = list(memory.get('rival_recent_readies') or [])
    return {
        'v': POSITION_FORMAT,
        'turn': state.get('turn'),
        'side': side,
        'me': _player(players.get(side) or {}, own=True),
        'rival': rival,
    }


def label_positions(positions, winner, final_turn):
    for position in positions:
        if winner in ('p1', 'p2'):
            position['result'] = 1.0 if position['side'] == winner else 0.0
        else:
            position['result'] = 0.5
        position['final_turn'] = final_turn
    return positions
