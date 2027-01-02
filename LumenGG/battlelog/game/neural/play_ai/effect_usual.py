# 자동 생성 파일: LumenConAI/play_ai/effect_usual.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""효과 선택에서 흔히 고르는 것. 수읽기 속에서 뒤따르는 선택을 정할 때 쓴다.

규칙 AI의 기본값은 쓸 수 있는 효과를 거의 다 쓰지만, 사람도 이 AI도 많은 효과를 대부분의 때에 쓰지 않는다. 미리 둔 배틀이 실제와 같아지도록
능력마다 무엇을 골랐는지 세어 둔 표(``effect_usual_data.py``, ``training/effect_lab.py``가 만든다)로 정한다. 표는 두 벌이다: 상대 자리는 사람들의
선택(``PEOPLE``), AI 자리는 AI가 선택마다 끝까지 둬 보고 고른 것(``OWN``). 표에 없으면 ``None``이고 규칙 AI가 정한다.

지금 AI 자신이 고를 차례의 선택은 이 표로 정하지 않는다. 그때는 선택마다 끝까지 둬 보고 고른다(``ready_lookahead.effect_values``).
"""

from __future__ import annotations

import json
import math
from typing import Any

from battlelog.game.neural.play_ai import reserve
from battlelog.game.neural.play_ai.reserve import KEPT, burns

# 같은 효과라도 상황에 따라 다르게 쓴다. 쓸지 말지를 정하는 상황들(``facts``의 차례)
FACTS = ('내 체력', '상대 체력', '내 FP', '상대 FP', '내 패', '상대 패', '루멘 단계', '배틀 단계', '회복 단계', '내가 때림', '내가 맞음', '턴')
PHASES = ('lumen', 'battle', 'recovery')
HIT = frozenset({'hit', 'counter'})


def _load() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    try:
        from battlelog.game.neural.play_ai import effect_usual_data as data
    except ImportError:          # 아직 만들지 않았다
        return {}, {}
    return json.loads(data.PEOPLE), json.loads(data.OWN)


PEOPLE, OWN = _load()
THRIFTY = {**OWN, **KEPT}          # 한 번 쓰면 사라지는 카드를 아끼는 AI(``reserve``)가 흔히 고르는 것
RIVAL: dict[str, dict[str, Any]] | None = PEOPLE          # 상대 자리에 쓸 표와 AI 자리에 쓸 표. 견줄 때만 바꾼다(``None``이면 규칙 AI)
MINE: dict[str, dict[str, Any]] | None = THRIFTY


def thrifty() -> bool:
    """지금 AI 자리가 아끼고 쌓는 규칙(``reserve``)대로 두는가."""
    return MINE is THRIFTY


def key(kind: str, ability: str, character: str) -> str:
    """표의 열쇠. 능력이 적히지 않는 선택(브레이크 보충)은 캐릭터마다 본다."""
    return f'{kind}|{ability or character}'


def places(state: dict[str, Any], seat: str) -> dict[str, tuple[str, str]]:
    """카드 번호 → (자리, 카드 코드). 상대 쪽 자리에는 ``~``를 붙인다."""
    out = {}
    for side, player in (state.get('players') or {}).items():
        for zone, cards in (player.get('zones') or {}).items():
            for card in cards if isinstance(cards, list) else ():
                if isinstance(card, dict) and card.get('instance_id'):
                    out[str(card['instance_id'])] = ((zone if side == seat else f'~{zone}'), str(card.get('code') or ''))
    return out


def results(state: dict[str, Any]) -> dict[str, str]:
    """이번 턴 배틀의 판정(자리 → 결과). 엔진의 기록에서 읽는다."""
    out, turn = {}, int(state.get('turn') or 0)
    for item in reversed((state.get('engine') or {}).get('battle_result_history') or []):
        if int(item.get('turn') or 0) != turn:
            break
        out.setdefault(item.get('player'), str(item.get('result') or ''))
    return out


def facts(state: dict[str, Any], seat: str, last: dict[str, str] | None = None) -> list[float]:
    """``FACTS``의 값들(대략 -1~1). ``last``는 이번 턴의 판정(``results``)이고, 엔진의 기록이 없는 리플레이에서만 따로 준다."""
    me, foe = state['players'][seat], state['players']['p2' if seat == 'p1' else 'p1']
    hand = lambda player: len((player.get('zones') or {}).get('hand') or [])
    phase, turn = str(state.get('phase') or ''), int(state.get('turn') or 0)
    last = results(state) if last is None else last
    return [
        float(me.get('hp') or 0) / 2500.0 - 1.0, float(foe.get('hp') or 0) / 2500.0 - 1.0, float(me.get('fp') or 0) / 8.0, float(foe.get('fp') or 0) / 8.0,
        (hand(me) - 5) / 3.0, (hand(foe) - 5) / 3.0, *(float(phase == p) for p in PHASES),
        float(last.get(seat) in HIT), float(last.get('p2' if seat == 'p1' else 'p1') in HIT), min(turn, 20) / 10.0 - 1.0,
    ]


def answer(line: dict[str, Any], kind: str, low: int, high: int, options: list[tuple[str, str, str]], now: list[float] | None = None) -> list[str] | None:
    """표 한 줄로 고른 것. ``options``는 (번호, 자리, 카드 코드)들, ``now``는 ``facts``. 고를 수 없으면 ``None``."""
    ids = [o[0] for o in options]
    if 'use' in line:
        if not {'accept', 'decline'} <= set(ids):
            return None
        weights = line.get('w')
        use = line['use'] >= 0.5 if not weights or now is None else weights[0] + math.fsum(w * x for w, x in zip(weights[1:], now)) >= 0.0
        return ['accept' if use else 'decline']
    if 'pick' in line:
        return next((list(p) for p in line['pick'] if low <= len(p) <= max(high, low) and all(x in ids for x in p)), None)
    if 'size' not in line:
        return None
    most = min(max(high, low), len(ids))
    size = most if line['size'] == 'all' else low if line['size'] == 'low' else min(max(int(line['size']), low), most)
    real = [o for o in options if o[0] != 'decline']
    if size > len(real):
        return None
    worth = lambda o: line['card'].get(f'{o[1]}/{o[2]}', line['zone'].get(o[1], 0.0))
    return [o[0] for o in sorted(real, key=worth, reverse=True)[:size]]


def as_people(ability: str, state: dict[str, Any], seat: str) -> bool | None:
    """쓸지 말지인 효과 ``ability``를 이 국면에서 사람들이 쓰는가. 모르면 ``None``."""
    line = PEOPLE.get(f'optional_effect|{ability}')
    return None if line is None else answer(line, 'optional_effect', 1, 1, [('accept', '', ''), ('decline', '', '')], facts(state, seat)) == ['accept']


def own_use(engine: Any, seat: str, ability: str) -> bool | None:
    """미리 둬 볼 때 AI 자리에서 이 효과를 쓰는가. ``reserve``의 규칙이 정하지 않는 것이면 ``None``."""
    return as_people(ability, engine.state, seat) if ability in reserve.LIKE_PEOPLE else burns(engine, seat, ability)


def usual_choice(engine: Any, seat: str, action: dict[str, Any], own: bool) -> list[str] | None:
    """엔진이 기다리는 ``seat``의 효과 선택(``action``: ``submit_decision``)에서 흔히 고르는 것. ``own``이면 AI 자리다. 모르면 ``None``."""
    table = MINE if own else RIVAL
    if not table:
        return None
    pending = engine.engine_state.get('pending_decision') or {}
    kind, ability = str(pending.get('kind') or ''), str((pending.get('source') or {}).get('ability_id') or pending.get('ability_id') or '')
    if own and table is THRIFTY and kind == 'optional_effect':
        use = own_use(engine, seat, ability)
        if use is not None:
            return ['accept' if use else 'decline']
    line = table.get(key(kind, ability, str(((engine.state['players'][seat].get('character')) or {}).get('id'))))
    if line is None:
        return None
    options = [str(o['id']) for o in action.get('options') or [] if isinstance(o, dict) and o.get('id') is not None]
    where = {} if 'use' in line or 'pick' in line else places(engine.state, seat)
    low = max(0, int(action.get('minimum') or 0))
    return answer(line, kind, low, max(low, int(action.get('maximum') or low)), [(o, *where.get(o, ('', ''))) for o in options],
                  facts(engine.state, seat) if line.get('w') else None)
