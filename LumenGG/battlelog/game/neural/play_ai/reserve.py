# 자동 생성 파일: LumenConAI/play_ai/reserve.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""한 번 쓰면 사라지는 카드(세이프티 디스턴스, 구사일생, 특수 얼티밋 …)와 쌓이는 것(거미, 하울링)을 언제까지 아끼고, 얼티밋을 언제 가져오나.

평가 신경망은 이런 카드를 들고 있는 값을 0으로 본다. 자가대국의 AI가 물어볼 때마다 써서 "남겨 두어 좋았던 판"을 본 적이 없기 때문이다(세이프티
디스턴스 -0.2%p, 밤의 장막 -0.4%p). 그래서 조금만 나아도 첫 기회에 썼다. 사람은 물음의 1~10%에서만 쓴다.

여기서는 쓴 카드를 제자리에 되돌려 놓은 국면의 승률에서 **기다리는 값**(그 카드로 앞으로 벌 수 있는 승률)을 뺀다. 쓰려면 지금의 이득이 기다리는 값보다
커야 한다. 기다리는 값은 끝까지 아낀 자가대국의 기회들에서 거꾸로 셈했다(``training/reserve_lab.py worth``).

쌓일수록 힘을 내는 이제벨의 거미와 울프의 하울링에는, 평가 신경망이 본 값에 한 개마다 승률을 더한다(``STACKS``). 콤보 계획의 데미지 식에는 거미의 값이 아예 없어서
신경망이 남기자고 해도 늘 "제거하고 +200"으로 바꿨다. 그래서 계획에도 값을 준다(``stock``). 한 개의 값은 고르는 순간의 상대 체력으로 정한다(``rates``): 판이 많이 남았을
때는 쌓고, 끝이 보이면 데미지로 바꾼다.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np

# 기다리는 값의 계수 차례(``facts``)
FACTS = ('늘', '내 체력/5000', '상대 체력/5000', '턴/10', '체력이 1500에서 모자란 만큼', 'FP 차/5')
# 쓰면 사라지는 카드 → (놓인 존, 기다리는 값의 계수)
# - 요한의 프로페테스는 아끼지 않는다. 평가 신경망은 상대 패를 보고 먼저 레디하게 하는 이득을 +2.6%p로만 보는데, 끝까지 안 쓴 판은 첫 기회에 쓴 판보다 27.5%p ±15.0 덜 이겼다.
#   사람은 물음의 94%에서 바로 쓴다. 아끼게 했던 요한은 지금 사이트의 AI에게 38.7 대 81.3으로 졌다(2026-12-27, 14판씩)
# - 레이디 카산드라는 두 장이라 조금만 이득이어도 쓴다. 값을 4%p로 뒀을 때는 한 판에 0.43장만 쓰고 남겼다
WAIT: dict[str, tuple[str, tuple[float, ...]]] = {
    'CB03-AT-034': ('lumen', (0.036, 0.013, -0.005, 0.0, -0.039, -0.002)),          # 세이프티 디스턴스
    'PMP-AT-050': ('lumen', (0.003, 0.0, 0.0, 0.0, 0.0, 0.0)),                       # 구사일생
    'DFR-AT-032': ('lumen', (0.01, 0.0, 0.0, 0.0, 0.0, 0.0)),                        # 레이디 카산드라
    'DFR-AT-021': ('ultimate', (0.045, 0.0, 0.0, 0.0, 0.0, 0.0)),                    # 밤의 장막(FP가 3 뒤지면 +8%p, 같으면 +3%p, 앞서면 손해라 뒤질 때 쓰게 된다)
    'CB01-AT-006': ('ultimate', (0.01, 0.0, 0.0, 0.0, 0.0, 0.0)),                    # 슈퍼 퍼펙트 지니어스
}
# 그 카드를 쓸지 묻는 능력
SAFETY, CASSANDRA = 'cb03-at-034-n1', 'dfr-at-032-n1'
ASKS = {
    SAFETY: 'CB03-AT-034', 'pmp-at-050-n1': 'PMP-AT-050', CASSANDRA: 'DFR-AT-032', 'dfr-at-021-n1': 'DFR-AT-021', 'cb01-at-006-n1': 'CB01-AT-006', 'cb01-at-006-n2': 'CB01-AT-006',
}
# 미리 둬 볼 때 AI 자리에서 흔히 고르는 것(``effect_usual``): 아낀다. 세이프티 디스턴스는 상대 콤보가 보이면 쓰는 규칙 AI에, 두 장인 카산드라는 AI가 쓰던 대로에 맡긴다
KEPT = {f'optional_effect|{ability}': {'use': 0.0} for ability in ASKS if ability not in (SAFETY, CASSANDRA)}
# 쌓이는 것 → (이만큼까지만 더한다, 평가 신경망이 본 값에 더할 한 개의 승률, 그 값이 다 차는 상대 체력, 0이 되는 상대 체력)
# - 거미: 여덟 장이 되면 이제벨의 여러 카드가 강해진다(상대 속도 -3, 특수 판정 제거 …). 이제벨을 잡은 사람들(108판)은 93판에서 여덟 장을 넘겼고, 못 넘긴 15판은 모두 졌다.
#   「피의 잔향」으로 거미를 데미지로 바꾼 비율은 상대 체력이 3000을 넘으면 4%, 1500~3000이면 28%, 500~1500이면 65%였다. 자가대국의 AI는 늘 바꿨다(100%).
# - 하울링: 다섯 개를 바꿔 위압에 들어간 턴은 레디를 끝까지 풀면 +14.1%p ±3.1인데(26곳), 신경망은 다섯 개 쌓아 둔 것을 +1.4%p, 위압을 +7.6%p로 본다. 그래서 상대 FP를
#   깎는 「사냥 개시」에 하울링을 써 버렸다. 이 값을 주면 위압이 한 판에 0.40 → 0.85번, 울프의 승률이 +11.6%p ±8.8 오른다(지금 사이트의 AI와 60짝, 2026-12-27).
# - 불씨: 린을 잡은 사람(28판)은 5턴에 4.6개, 9턴에 8.4개를 모으고 AI는 0.4개, 1.2개다. 다섯 개면 열첨각이 200을 더 주고 초성각이 7속도가 되며, 5속도 잽인 극염옥이 한 개에
#   100씩을 얹어 끝낸다. 기술을 브레이크해야 쌓이므로, 값을 모르는 자가대국의 AI는 거의 모으지 않았다. 신경망이 본 것보다 한 개에 +2.7%p ±3.0(사람의 레디)
STACKS: dict[str, tuple[int, float, float, float]] = {'spider': (9, 0.045, 3000.0, 1000.0), 'howling': (5, 0.022, 0.0, 0.0), 'ember': (10, 0.02, 0.0, 0.0)}
# 평가 신경망이 스스로 매기는 한 개의 승률. 콤보 계획의 데미지 식은 카운터만 세고(``COUNTER_VALUE``) 토큰은 모른다
KNOWN = {'spider': 0.015, 'howling': 0.0, 'ember': 0.0}
DAMAGE = 6700.0                    # 승률 1을 콤보 계획의 데미지로(데미지 200이 승률 3%p쯤이다)
SPIDER_HIT = 200.0                 # 「피의 잔향」 ②: 거미 한 장을 제거하고 주는 데미지
EMPRESS_COMBO = 0.15               # 「여제의 영역」 ②(거미 8장 → 3콤보)로 버는 승률의 어림
BLOOD_ECHO, HUNT, INTIMIDATE = 'pmp-ps-001-n2', 'cb01-at-016-n1', 'st5-ps1-intimidation-enter'
ATELIER, EMPRESS = 'cb02-at-043-n1', 'pmp-at-010-n2'          # 체력 200으로 거미 한 장(사람은 96% 쓴다), 거미 여덟 장으로 콤보(사람은 29%)
FLAME, FLAME_HIT = 'crs-at-002-n1', 100.0          # 「극염옥」 ①: 불씨를 모두 제거하고 한 개마다 더 주는 데미지
# 이번 턴에 끝낼 수 있을 때만 쓰는 효과 → 상대 체력이 이만큼 이하일 때. 「처형의 밤」은 데미지를 준 뒤 상대 체력이 500 이하면 이기는 상태를 만드는데, 평가 신경망은
# 그 상태를 보지 못한다. 위압에 들어간 턴에 쓴다
FINISHERS = {'dfr-at-019-n1': 1500.0}
# 루트의 「차지」: 이번 턴 공격만 레디하고, 2속도 느려지는 대신 데미지가 200 는다. FP가 이만큼 넘게 앞서면 켜고, 이만큼까지면 켜지 않는다(그 사이는 둬 본 값으로 고른다).
# 루트를 잡은 사람(117판)은 FP가 5 넘게 앞서면 87%, 3~4면 28%, 0 이하면 1%에서 켰다. 그 턴의 레디를 끝까지 풀어도 5 넘게 앞서면 +2.8%p, 같으면 -11.1%p다(55번).
# 자가대국의 정책은 늘 끄고(97%), 평가 신경망은 FP와 상관없이 1%p쯤 손해로 본다. 이 규칙을 켜면 차지가 한 판에 0.6 → 1.4번, 루트의 승률이 14%p ±10 오른다(18짝)
CHARGE, CHARGE_LEAD = 'st2-ps1-charge-enter', (5.0, 2.0)
# 요한의 서드아이: 상대 패 한 장을 공개시키고 먼저 레디하게 한다. 예지 카운터가 둘이면(첫 턴) 쓰고, 하나 남으면 내 체력이나 상대 체력이 이만큼 아래일 때 쓴다(``None``이면 끔).
# 요한을 잡은 사람(61판)은 첫 턴에 98%를 쓰고, 두 개일 때 61%, 하나 남으면 12%다. 내 체력이 2000 아래면 54%, 상대가 1000 아래면 67%로 는다.
# 사람처럼 쓰게 해도 승률은 49.2 ±6.8(50짝)로 같아서 꺼 둔다. AI는 공개된 정보로 상대 패를 거의 다 기억하고 있어, 한 장을 더 보는 득이 사람보다 작다
EYE, EYE_SAVED = 'crs-ps-002-n1', None
# 타오의 팔괘엔진(무진을 적용한 뒤에는 음과 양 가운데 고른다): 양 4개가 있어야 쓰는 양극 유성연섬권이 패나 리스트에 있으면 양부터 채운다. 사람은 양이 4개가 되기 전에 91%가 양을 골랐다
ENGINE, FINISHER = 'unc-ps-001-counter-gain', 'PMP-AT-037'
# 요한의 프로페테스(체력 2000 이하에서 얼티밋을 브레이크하고 상대 패를 맞힌다): 물으면 늘 쓴다(사람 31번 모두, 까닭은 ``WAIT``의 설명)
PROPHET = 'cb01-at-034-n1'
# 사람들이 쓰는 때에만 쓰는 효과(``effect_usual.as_people``). 요한의 「오더: 기가스」 ①은 상대 패 한 장의 홀짝을 맞히면 콤보지만 틀리면 히트 판정이 5에서 1로 준다.
# 자가대국의 AI는 늘 썼고(88%) 사람은 42%만 쓴다
LIKE_PEOPLE = frozenset({'crs-at-018-n1'})
# 리타의 레기온에 들어갈지. 정책의 버릇 없이 둬 본 값으로만 고른다(사람 수준 봇과 그때의 AI를 상대로 +3.8%p ±3.1, 721짝)
LEGION = 'lmi-ps-001-bless'
# 자가대국 정책의 버릇을 섞지 않고 둬 본 값으로만 고를 선택(쓰고 쌓는 것)
MEASURED = frozenset({*ASKS, BLOOD_ECHO, HUNT, INTIMIDATE, ATELIER, EMPRESS, FLAME, CHARGE, LEGION})
# 다음 레디 직전에 손에 들고 있으면 평가 신경망이 본 것보다 나은 카드 → (그때인가, 나은 만큼의 승률). 겟과 버리기에서만 더한다.
# - 진•오몽!! 킥!!: 쓸 수 있는 체력이 되면 바로 가져온 쪽이 +10.1%p ±9.2(114판). 두고 보면 다른 카드보다 1~2%p 낮게 봐서 놓쳤다
# - 냉기 방출: 들고만 있어도 상대가 가드를 덜 낸다. 부쿠키를 상대하는 사람은 이 카드가 보이면 FP가 같거나 뒤질 때 공격을 10%p 더 냈고(레디 3,900번), 부쿠키를 잡은 사람은
#   FP가 1~4 앞선 턴에 이 카드를 들고 있으면 턴마다 2.5%p를 더 벌었다. FP가 앞서지 않거나 5 넘게 앞설 때는 득이 없고, 늘 쥐게 하면 AI끼리는 진다(-4.5%p ±5.9, 120짝)
# - 양극 유성연섬권: 양 4개로 콤보 끝에 1,200을 준다. 타오를 잡은 사람은 양이 3개 이상이고 FP가 뒤지지 않는 턴에 들고 있으면 2.1%p를 더 벌었고, 이 카드를 쓴 판의 72%를
#   이겼다(71판). 자가대국의 정책은 이 카드를 1% 말고는 가져오지 않았다. 양 2개부터 쥐게 하면 +3.9%p ±7.8(96짝)
# - 컴뱃센스: 레디로는 못 쓰지만, 루멘 존의 「앤서 캐논」이 태우면 200 데미지에 1FP다. 핀프를 잡은 사람은 이 카드로만 캐논을 쏘고(손에 없으면 물음의 9%), 들고 있던 턴에
#   4.8%p ±2.4를 더 벌었다(같은 판 안에서, 160턴). AI는 이 카드를 버리고 쓸 만한 공격을 태웠다
# - 오더: 아이기스, 호러블 킨드레드, 이제벨의 점프: 사람은 쥐고 있는데 AI는 버리던 수비(아이기스를 든 레디는 17 → 75%, 킨드레드 47 → 76%). 연휴 동안 가설 1,300개를
#   거르고 새 시드로 확인한 것이다(2026-12-28~2027-01-02, 6만 판). 함께 고친 덱까지 켜면 요한 +9.7%p ±3.5, 이제벨 +9.1%p ±3.6(720짝씩, 절반으로 나눠도 같다)
EZEBEL = '13'          # 캐릭터 번호
IN_HAND: dict[str, tuple[Callable[[dict[str, Any], dict[str, Any]], bool], float]] = {
    'CB01-AT-001': (lambda me, foe: float(me.get('hp') or 0) <= 2500.0, 0.04),
    'CB04-AT-013': (lambda me, foe: 1.0 <= float(me.get('fp') or 0) - float(foe.get('fp') or 0) <= 4.0, 0.025),
    'PMP-AT-037': (lambda me, foe: counted(me, 'yang') >= 3 and float(me.get('fp') or 0) >= float(foe.get('fp') or 0), 0.03),
    'CRS-AT-052': (lambda me, foe: any(isinstance(c, dict) and c.get('code') == 'RFS-AT-019' for c in (me.get('zones') or {}).get('lumen') or []), 0.03),
    'CB03-AT-022': (lambda me, foe: True, 0.03),
    'PMP-AT-012': (lambda me, foe: True, 0.03),
    'ST1-014': (lambda me, foe: str((me.get('character') or {}).get('id')) == EZEBEL, 0.03),
}
# 브레이크 보충에서 사이드 덱의 다른 카드보다 먼저 리스트로 올릴 카드 → 더할 승률
FETCH = {'PMP-AT-037': 0.03, 'CB03-AT-022': 0.03}


def counted(player: dict[str, Any], name: str) -> int:
    """카운터 ``name``의 수."""
    found = (player.get('passive_state') or {}).get(name)
    return int(found.get('count') or 0) if isinstance(found, dict) else 0


def other(side: str) -> str:
    return 'p2' if side == 'p1' else 'p1'


def facts(state: dict[str, Any], side: str) -> list[float]:
    """``FACTS``의 값들."""
    me, foe = state['players'][side], state['players'][other(side)]
    hp = float(me.get('hp') or 0)
    return [1.0, hp / 5000.0, float(foe.get('hp') or 0) / 5000.0, min(int(state.get('turn') or 0), 20) / 10.0, max(0.0, 1.0 - hp / 1500.0),
            (float(me.get('fp') or 0) - float(foe.get('fp') or 0)) / 5.0]


def price(code: str, state: dict[str, Any], side: str) -> float:
    """``code``를 지금 쓰지 않고 들고 있으면 앞으로 벌 승률."""
    return max(0.0, float(np.dot(WAIT[code][1], facts(state, side))))


def held(state: dict[str, Any], side: str) -> dict[str, tuple[str, dict[str, Any]]]:
    """아껴 둔 카드들: 카드 번호 → (존, 카드)."""
    zones = state['players'][side].get('zones') or {}
    return {
        str(card['instance_id']): (zone, card) for zone in {z for z, _w in WAIT.values()} for card in zones.get(zone) or []
        if isinstance(card, dict) and WAIT.get(str(card.get('code') or ''), ('',))[0] == zone and card.get('instance_id')
    }


def put_back(observation: dict[str, Any], side: str, cards: dict[str, tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """``cards``를 쓰기 전의 자리로 되돌린 관측."""
    state = observation['state']
    me = state['players'][side]
    zones = {name: [c for c in found if not (isinstance(c, dict) and str(c.get('instance_id')) in cards)] if isinstance(found, list) else found
             for name, found in (me.get('zones') or {}).items()}
    for zone, card in cards.values():
        zones[zone] = [*(zones.get(zone) or []), card]
    return {**observation, 'state': {**state, 'players': {**state['players'], side: {**me, 'zones': zones}}}}


def settle(state: dict[str, Any], side: str, observations: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], np.ndarray]:
    """``state``(지금)에서 갈라진 ``observations``마다, 그사이 쓴 아끼는 카드를 되돌린 관측과 빼야 할 기다리는 값."""
    kept, cost, out = held(state, side), np.zeros(len(observations)), []
    prices = {ident: price(str(card.get('code')), state, side) for ident, (_zone, card) in kept.items()}
    for i, observation in enumerate(observations):
        zones = observation['state']['players'][side].get('zones') or {}
        still = {str(c.get('instance_id')) for zone in {z for z, _c in kept.values()} for c in zones.get(zone) or [] if isinstance(c, dict)}
        spent = {ident: at for ident, at in kept.items() if ident not in still}
        out.append(put_back(observation, side, spent) if spent else observation)
        cost[i] = sum(prices[ident] for ident in spent)
    return out, cost


def stacked(player: dict[str, Any]) -> dict[str, float]:
    """쌓아 둔 수. 위압 상태는 하울링 다섯 개를 바꾼 것이라 그만큼 들고 있는 것으로 친다."""
    passive, lumen = player.get('passive_state') or {}, (player.get('zones') or {}).get('lumen') or []

    def amount(name: str) -> float:
        found = passive[name] if isinstance(passive.get(name), dict) else {}
        tokens = sum(1 for c in lumen if isinstance(c, dict) and c.get('token_key') == name)
        return float(max(tokens, found.get('count') or 0, 1 if found.get('value') is True else 0))

    return {name: float(STACKS[name][0]) if name == 'howling' and amount('intimidation') else amount(name) for name in STACKS}


def rates(state: dict[str, Any], side: str) -> dict[str, float]:
    """지금 쌓아 둔 것 한 개의 승률(``STACKS``). 고르는 순간의 상대 체력으로 정하므로, 그 선택으로 상대 체력이 줄어도 값이 깎이지 않는다."""
    foe = float(state['players'][other(side)].get('hp') or 0)
    return {name: more * (min(1.0, max(0.0, (foe - low) / (high - low))) if high > low else 1.0) for name, (_cap, more, high, low) in STACKS.items()}


def stack_worth(observations: list[dict[str, Any]], side: str, state: dict[str, Any]) -> np.ndarray:
    """``state``(지금)에서 갈라진 국면마다, 지금보다 더 쌓거나 쓴 것의 승률.

    들고 있는 것을 통째로 더하면 안 된다. 거미 아홉 장이면 모든 국면에 40%p가 얹혀서 이긴 판(1.0)보다 안 끝낸 판이 나아 보이고, 표를 보고 상대의 마음을 읽는 계산
    (``rival_mind``)도 어긋난다.
    """
    each = rates(state, side)
    if not any(each.values()):
        return np.zeros(len(observations))
    held = lambda player: sum(each[name] * min(n, STACKS[name][0]) for name, n in stacked(player).items())
    now = held(state['players'][side])
    return np.array([held(o['state']['players'][side]) - now for o in observations])


def revalued(values: np.ndarray, cost: np.ndarray | float, observations: list[dict[str, Any]], side: str, state: dict[str, Any]) -> np.ndarray:
    """평가 신경망이 본 승률에 쓴 카드의 값(``settle``)을 빼고 쌓은 것의 값을 더한 것. 아무리 많이 쌓아도 이긴 판보다 낫지는 않다."""
    change = stack_worth(observations, side, state) - cost
    return np.where(change == 0.0, values, np.clip(values + change, 0.002, 0.998))


def stock(state: dict[str, Any], side: str) -> Any:
    """쌓아 둔 것의 값을 콤보 계획의 데미지 단위로 재는 함수(플레이어 → 값). ``ai_combo.ComboPlanner``의 ``stock``."""
    each = rates(state, side)
    return lambda player: DAMAGE * sum(KNOWN.get(name, 0.0) * n + each[name] * min(n, STACKS[name][0]) for name, n in stacked(player).items())


def burns(engine: Any, seat: str, ability: str) -> bool | None:
    """미리 둬 볼 때 AI 자리에서 쌓아 둔 것을 쓰는가. 이 규칙이 정하지 않는 능력이면 ``None``."""
    if ability not in (BLOOD_ECHO, ATELIER, EMPRESS, HUNT, FLAME):
        return None
    from battlelog.game.ai_combo import hp_worth

    each, held = rates(engine.state, seat), stacked(engine.state['players'][seat])
    more = each['spider'] if held['spider'] <= STACKS['spider'][0] else 0.0
    if ability == BLOOD_ECHO:          # 콤보 계획과 같은 식: 데미지 200의 값이 거미 한 장의 값보다 클 때
        hp = float(engine.state['players'][other(seat)].get('hp') or 0)
        return hp_worth(hp) - hp_worth(hp - SPIDER_HIT) > DAMAGE * (KNOWN['spider'] + more)
    if ability == FLAME:
        n, hp = held['ember'], float(engine.state['players'][other(seat)].get('hp') or 0)
        return n > 0 and (hp <= FLAME_HIT * n or hp_worth(hp) - hp_worth(hp - FLAME_HIT * n) > DAMAGE * each['ember'] * min(n, STACKS['ember'][0]))
    if ability == ATELIER:
        return True if held['spider'] < STACKS['spider'][0] and each['spider'] > 0 else None
    if ability == EMPRESS:
        return 8 * each['spider'] < EMPRESS_COMBO
    return False if each['howling'] > 0 else None


def in_hand(observations: list[dict[str, Any]], side: str) -> np.ndarray:
    """다음 레디 직전의 국면마다, 손에 든 카드로 더할 값(``IN_HAND``)."""
    out = np.zeros(len(observations))
    for i, observation in enumerate(observations):
        players = observation['state']['players']
        me, foe = players[side], players[other(side)]
        codes = {str(c.get('code') or '') for c in (me.get('zones') or {}).get('hand') or [] if isinstance(c, dict)}
        out[i] = sum(more for code, (now, more) in IN_HAND.items() if code in codes and now(me, foe))
    return out


def fetching(pending: dict[str, Any], state: dict[str, Any], side: str, candidates: list[Any]) -> np.ndarray:
    """브레이크 보충이면, 후보마다 먼저 올릴 카드(``FETCH``)를 고르는 값. 다른 선택이면 모두 0."""
    out = np.zeros(len(candidates))
    if pending.get('kind') == 'break_replenish':
        code = {str(c.get('instance_id')): str(c.get('code') or '') for c in (state['players'][side].get('zones') or {}).get('side') or [] if isinstance(c, dict)}
        for i, c in enumerate(candidates):
            out[i] = sum(FETCH.get(code.get(str(x), ''), 0.0) for x in (c.selections or {}).get('selected') or [])
    return out


# 겟의 버릇(정책 점수)까지 지울 카드. 정책은 거의 쓰지 않은 카드를 승률 4~5%p어치 막아서, 값만 더하면 양극을 3%에서만 쥐었다(지우면 31%, 사람은 33%).
# 냉기 방출은 지우면 앞설 때 81%를 쥐고 한 판에 두 번씩 내서 손해였고(46.4 ±4.6 40짝, 35.4 ±7.9 17짝), 컴뱃센스는 0 → 26%로 쥐지만 득이 없었다(47.4 ±6.1, 46.9 ±7.4)
UNBLOCKED = frozenset({'CB01-AT-001', 'PMP-AT-037', 'CB03-AT-022'})


def wanted(state: dict[str, Any], side: str) -> set[str]:
    """지금 손에 쥐면 좋은 카드(``IN_HAND``에서 조건이 맞는 것) 가운데 겟의 버릇을 지울 것."""
    me, foe = state['players'][side], state['players'][other(side)]
    return {code for code in UNBLOCKED if IN_HAND[code][1] > 0 and IN_HAND[code][0](me, foe)}


def without_habit(logits: np.ndarray, candidates: list[Any], state: dict[str, Any], side: str) -> np.ndarray:
    """겟과 패 한도 버리기에서, 얼티밋과 쥐면 좋은 카드(``wanted``)에 대한 정책의 버릇을 지운 점수.

    - 얼티밋: 자가대국 정책은 쓸 수 있는 체력의 얼티밋을 승률 1.5~2%p어치 막고, 아직 쓸 수 없는 스톰슬레이어는 3%p어치까지 밀었다(라이브 50판). 다른 겟의 평균으로 바꾼다.
    - 쥐면 좋은 카드(``UNBLOCKED``): 다른 겟의 최고점으로, 버릴 때는 가장 낮은 점수로 바꾼다. 그 뒤에는 둬 본 값으로만 고른다.
    """
    out, kinds, codes = np.array(logits, np.float64), [c.action.get('type') for c in candidates], wanted(state, side)
    plain = [float(x) for x, kind in zip(logits, kinds) if kind == 'select_get_card']
    if plain:
        for i, (c, kind) in enumerate(zip(candidates, kinds)):
            if (c.card_codes or ('',))[0] in codes:
                out[i] = max(plain)
            elif kind == 'select_ultimate':
                out[i] = float(np.mean(plain))
    elif codes:
        held = {str(c.get('instance_id')) for c in (state['players'][side].get('zones') or {}).get('hand') or [] if isinstance(c, dict) and c.get('code') in codes}
        for i, c in enumerate(candidates):
            if held & {str(x) for x in (c.selections or {}).get('selected') or []}:
                out[i] = min(float(np.min(logits)), out[i])
    return out


def ruling(ability: str | None, state: dict[str, Any], side: str) -> str | None:
    """규칙으로 정한 효과의 답(accept·decline이나 갈래): 끝낼 때만 쓰는 효과(``FINISHERS``), FP로 정하는 차지(``CHARGE``), 마지막 하나를 남기는 서드아이(``EYE``),
    양부터 채우는 팔괘엔진(``ENGINE``), 늘 쓰는 프로페테스(``PROPHET``), 사람처럼 쓰는 효과(``LIKE_PEOPLE``). 규칙이 없으면 ``None``."""
    me, foe = state['players'][side], state['players'][other(side)]
    if ability in LIKE_PEOPLE:
        from battlelog.game.neural.play_ai.effect_usual import as_people

        use = as_people(ability, state, side)
        return None if use is None else 'accept' if use else 'decline'
    if ability == CHARGE and CHARGE_LEAD:
        lead = float(me.get('fp') or 0) - float(foe.get('fp') or 0)
        return 'accept' if lead >= CHARGE_LEAD[0] else 'decline' if lead <= CHARGE_LEAD[1] else None
    if ability == EYE and EYE_SAVED:
        urgent = float(me.get('hp') or 0) <= EYE_SAVED[0] or float(foe.get('hp') or 0) <= EYE_SAVED[1]
        return 'accept' if counted(me, 'foresight') >= 2 or urgent else 'decline'
    if ability == PROPHET:
        return 'accept'
    if ability == ENGINE:
        near = any(isinstance(c, dict) and c.get('code') == FINISHER for zone in ('hand', 'battle', 'list') for c in (me.get('zones') or {}).get(zone) or [])
        return 'yang' if near and counted(me, 'yang') < 4 else None
    limit = FINISHERS.get(str(ability))
    if limit is None:
        return None
    return 'accept' if float(foe.get('hp') or 0) <= limit else 'decline'


def ruled(pending: dict[str, Any], state: dict[str, Any], side: str, candidates: list[Any]) -> tuple[Any, list[Any]]:
    """(규칙이 정한 후보나 ``None``, 규칙이 막지 않은 후보들). "무엇을 먼저"에서는 쓸지 말지인 효과를 고르는 것이 곧 쓰는 것이다."""
    kind, chosen = str(pending.get('kind') or ''), [[str(x) for x in (c.selections or {}).get('selected') or []] for c in candidates]
    if kind in ('optional_effect', 'effect_branch'):
        answer = ruling((pending.get('source') or {}).get('ability_id'), state, side)
        return next((c for c, picks in zip(candidates, chosen) if answer and picks == [answer]), None), candidates
    if kind != 'effect_order':
        return None, candidates
    names = {str(o.get('id')): o.get('ability_id') for o in candidates[0].action.get('options') or [] if isinstance(o, dict) and o.get('effect_mode') == 'optional'}
    said = {i: ruling(ability, state, side) for i, ability in names.items()}
    if any(said[i] == 'accept' and ability in FINISHERS for i, ability in names.items()):          # 끝내는 효과는 위압에 들어간 다음에 쓴다. 남은 효과는 엔진이 다시 묻는다
        said = {i: 'accept' if ability == INTIMIDATE else said[i] if INTIMIDATE not in names.values() else None for i, ability in names.items()}
    wanted = next((c for c, picks in zip(candidates, chosen) if any(said.get(x) == 'accept' for x in picks)), None)
    return wanted, [c for c, picks in zip(candidates, chosen) if not any(said.get(x) == 'decline' for x in picks)] or candidates


def _watched(action: dict[str, Any]) -> set[str]:
    """"무엇을 먼저"에서, 쓸지 말지를 둬 본 값으로 정할 효과들(고르는 것이 곧 쓰는 것이다)."""
    return {str(o.get('id')) for o in action.get('options') or [] if isinstance(o, dict) and o.get('effect_mode') == 'optional' and o.get('ability_id') in MEASURED}


def measured(pending: dict[str, Any], action: dict[str, Any]) -> bool:
    """정책의 버릇 없이 둬 본 값으로 고를 선택인가: 아끼고 쌓는 것을 쓰는 선택, 그런 효과가 섞인 "무엇을 먼저".

    "무엇을 먼저"는 정책만으로 골라서, 울프가 하울링 다섯 개를 채우고도 세 턴 내리 위압을 쓰지 않았다(2026-12-26 라이브, 그 뒤 따로 물었을 때 잰 값은 +4.2%p).
    """
    if str(pending.get('kind') or '') == 'effect_order':
        return bool(_watched(action))
    return (pending.get('source') or {}).get('ability_id') in MEASURED


def weighed(pending: dict[str, Any], candidates: list[Any], logits: np.ndarray, values: np.ndarray, strength: float) -> np.ndarray:
    """``measured``인 선택의 점수. "무엇을 먼저"에서는 아끼고 쌓는 효과만 값으로 끼어들고, 나머지끼리는 정책이 고른 그대로다.

    모든 효과를 값으로 고르게 했더니 요한이 거의 매번 "없음"을 골라 서드아이·프로페테스·판도라 박스를 쓰지 않았고, 지금 사이트의 AI에게 38.7 대 81.3으로 졌다. 평가 신경망은
    상대 패를 보고 먼저 레디하게 하는 것 같은 이득을 모른다(늘 0.1~3%p 손해로 본다).
    """
    gain = strength * (values - values.max())
    if str(pending.get('kind') or '') != 'effect_order':
        return gain
    watched = _watched(candidates[0].action)
    ours = np.array([bool(watched & {str(x) for x in (c.selections or {}).get('selected') or []}) for c in candidates])
    if ours.all():
        return gain
    rest = np.flatnonzero(~ours)
    best = int(rest[np.argmax(np.asarray(logits)[rest])])
    out = np.array(logits, np.float64)
    out[ours] = out[best] + strength * (values[ours] - values[best])
    return out


def spending(pending: dict[str, Any], action: dict[str, Any], candidates: list[Any]) -> np.ndarray | None:
    """아끼는 카드를 쓸지 묻는 선택이면, 후보마다 그 카드를 쓰는가. 아니면 ``None``.

    여러 효과가 함께 일어나면 "무엇을 먼저"로 묻는데, 쓸지 말지인 효과는 고르는 것이 곧 쓰는 것이다.
    """
    kind, options = str(pending.get('kind') or ''), [o for o in action.get('options') or [] if isinstance(o, dict)]
    if kind == 'optional_effect' and (pending.get('source') or {}).get('ability_id') in ASKS:
        spends = {'accept'}
    elif kind == 'effect_order':
        spends = {str(o.get('id')) for o in options if o.get('ability_id') in ASKS and o.get('effect_mode') == 'optional'}
    else:
        return None
    chosen = [{str(x) for x in (c.selections or {}).get('selected') or []} for c in candidates]
    return np.array([bool(c & spends) for c in chosen]) if spends else None
