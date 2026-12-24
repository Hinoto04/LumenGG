"""``copy.deepcopy``와 결과가 같은, JSON 모양 데이터용 빠른 깊은 복사.

엔진 상태·규칙·문맥은 거의 ``dict``/``list``/``str``/``int``/``float``/``bool``/``None``으로만 되어 있다.
표준 ``copy.deepcopy``는 값마다 디스패치·메모·keep-alive를 거쳐 대전 시간의 절반 이상을 썼다.

``deepcopy``는 표준과 같은 결과를 낸다.

- 정확히 ``dict``·``list``·``tuple``인 값만 직접 복사하고(하위 클래스는 아님), 같은 객체를 두 곳에서
  가리키면 복사본에서도 한 객체를 함께 가리킨다(메모로 공유·순환 보존).
- ``str``·``int``·``float``·``bool``·``None``은 표준처럼 그대로 돌려준다.
- 그 밖의 값(``set``, ``datetime``, 사용자 클래스 등)은 같은 메모로 ``copy.deepcopy``에 넘긴다.
"""

import copy as _copy

_ATOMIC = frozenset({str, int, float, bool, type(None)})

# 덧붙이기만 하고 지난 항목은 고치지 않는 엔진 기록. 판이 길어지면 상태의 절반을 넘는다.
APPEND_ONLY_HISTORIES = ('battle_result_history', 'card_use_history', 'ability_resolution_history')


def scratch_copy(state):
    """버릴 상태 사본. 지난 기록은 목록만 새로 만들고 항목은 원본과 함께 쓴다(그 밖은 ``deepcopy``와 같다)."""
    engine_state = (state or {}).get('engine') or {}
    histories = [engine_state.get(key) for key in APPEND_ONLY_HISTORIES]
    return deepcopy(state or {}, {id(rows): list(rows) for rows in histories if type(rows) is list})


def deepcopy(value, memo=None):
    cls = type(value)
    if cls in _ATOMIC:
        return value
    if memo is None:
        memo = {}
    return _deepcopy(value, memo)


def _deepcopy(value, memo):
    cls = type(value)
    if cls is dict:
        key = id(value)
        copied = memo.get(key)
        if copied is not None:
            return copied
        copied = {}
        memo[key] = copied
        atomic = _ATOMIC
        for item_key, item in value.items():
            if type(item_key) not in atomic:
                item_key = _deepcopy(item_key, memo)
            copied[item_key] = item if type(item) in atomic else _deepcopy(item, memo)
        return copied
    if cls is list:
        key = id(value)
        copied = memo.get(key)
        if copied is not None:
            return copied
        copied = []
        memo[key] = copied
        atomic = _ATOMIC
        append = copied.append
        for item in value:
            append(item if type(item) in atomic else _deepcopy(item, memo))
        return copied
    if cls in _ATOMIC:
        return value
    if cls is tuple:
        key = id(value)
        if key in memo:
            return memo[key]
        items = [item if type(item) in _ATOMIC else _deepcopy(item, memo) for item in value]
        # 표준과 같이: 원소 복사 중 자기 자신이 메모에 들어갔으면(순환) 그것을 쓴다.
        if key in memo:
            return memo[key]
        for original, item in zip(value, items):
            if original is not item:
                copied = tuple(items)
                memo[key] = copied
                return copied
        return value
    return _copy.deepcopy(value, memo)
