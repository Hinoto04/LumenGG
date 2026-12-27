"""AI 콤보 계획: 콤보·캐치를 엔진 사본으로 끝까지 이어 보고 가장 좋은 첫 수를 고른다.

사람이 정리한 콤보 루트(``docs/characters/combos/*.toml``)를 먼저 따라가 보고, 남은 계산량으로 다른 길도 본다.
루트는 "먼저 볼 길"일 뿐이다. 이어지는지와 데미지는 늘 엔진으로 확인하므로, 카드가 없거나 조건이 맞지 않으면
그 루트는 저절로 빠지고 더 나은 길이 있으면 그쪽을 고른다.

- 루트 파일: ``ai_combo_routes.json``. ``docs/``는 서버 이미지에 들어가지 않아 ``scripts/ai_research/combo_routes.py export``로
  만들어 둔다. TOML을 고치면 다시 만든다(``test_ai_combo``가 어긋남을 찾는다).
- 엔진 사본의 난수 시드는 바꾼다. 실제 판의 셔플·무작위 결과를 미리 아는 일이 없게 하기 위해서다.
"""

import json
import logging
import time
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .engine import AutomaticGameEngine

logger = logging.getLogger(__name__)

ROUTES_PATH = Path(__file__).with_name('ai_combo_routes.json')
STEP_TYPES = frozenset({
    'select_combo_first', 'select_combo_followup', 'play_combo_card', 'play_combo_pair', 'play_combo_sequence',
})
CATCH_TYPES = frozenset({'play_catch_card', 'decline_catch'})

# 끝 국면 점수의 단위는 체력이 2000~3000 남았을 때의 데미지 1이다. 아래 두 표는 평가 신경망이 라이브 대전의 배틀 직후 국면 2만 3천 곳에
# 매긴 승률에서 얻었다(2026-12-24). 남은 체력이 적을수록 데미지가 값지고, FP 우위는 1~3에서 거의 다 벌고 5부터는 더 늘지 않는다.
# 예전에는 FP 1을 늘 67로 쳐서, 상대 체력이 500 남았는데도 FP 6을 아끼려고 300 데미지 캐치를 포기했다.
HP_RATES = ((500.0, 4.3), (1000.0, 1.35), (2000.0, 1.25), (3000.0, 1.0), (4000.0, 0.95), (float('inf'), 0.8))   # (여기까지, 체력 1의 값)
FP_LEADS = (0.0, 110.0, 155.0, 195.0, 225.0, 250.0)      # FP 우위 0, 1, 2, …의 값
# 콤보에 쓴 패 1장의 값. 이보다 적은 데미지를 더하려고 카드를 쓰지 않는다.
CARD_VALUE = 60.0
WIN_VALUE = 10000.0
SKIP_GET_PENALTY = 200.0
# 특성 카운터(은연, 축복 등) 하나의 값. 데미지가 비슷한 길끼리 가르는 정도로만 둔다.
COUNTER_VALUE = 50.0
# 효과 선택은 덱 설정의 규칙이 더 멀리 본다. 데미지가 이만큼 더 나올 때만 계획기가 바꾼다.
DECISION_MARGIN = 100.0
# 손패 0장에 겟까지 건너뛰면 다음 턴부터 레디할 카드가 없어 무응답 세 번으로 실격한다. 상대를 끝내는 콤보가 아니면 진 것과 같다.
EMPTY_HAND_PENALTY = 9000.0
# 탐색 폭·상한. 노드 하나가 엔진 명령 하나다.
# (너비, 국면마다 볼 행동 수): 먼저 가장 그럴듯한 길을 끝까지 따라가 답을 하나 확보하고, 시간이 남으면 넓힌다.
PASSES = ((1, 3), (3, 6), (12, None))
PER_ROUTE = 3
MAX_NODES = 260
MAX_SECONDS = 2.5
MAX_DEPTH = 40
DECISION_OPTIONS = 5
ROUTE_BONUS = 600.0
# 콤보를 여는 캐치에 더하는 값. 이어질 콤보는 아직 보이지 않으므로, 데미지가 바로 찍히는 캐치에 밀려 버려지지 않게 한다.
OPENER_BONUS = 500.0
# 끝을 따로 판정할 때(``judge``) 견줄 길: 위 식으로 가장 좋은 길보다 이만큼 안쪽인 서로 다른 끝, 많아야 이만큼.
JUDGE_MARGIN = 600.0
JUDGE_ENDS = 8
# 좁게 훑는 수읽기가 상대 체력을 이만큼까지 깎았으면 끝내는 콤보가 있는지 이어서 넓게 찾는다(``near``). 라이브에서 사람이 AI를 끝낸 배틀 10번 중
# 2번을 좁은 탐색이 못 봤고, 둘 다 94% 이긴다고 본 채 진 마지막 턴이었다(2026-12-24, #2916, #2945). 넓은 탐색은 10번을 모두 찾았다.
NEAR_FINISH = 1500.0
# 상대 체력이 이보다 적으면 끝내는 콤보가 있을 수 있어, 다른 국면에서 찾은 길을 체력까지 같을 때만 다시 쓴다.
FINISH_HP = 2500.0


@dataclass
class ComboPlan:
    action: dict
    selections: dict
    value: float
    damage: float       # 이 계획이 상대에게 주는 데미지(남은 콤보)
    route: tuple        # 이어 갈 (카드 코드, 속도)
    route_name: str     # 따라간 루트 책의 콤보 이름(없으면 '')
    nodes: int
    end: object = None       # 계획대로 끝까지 둔 엔진 사본. 레디 수읽기가 다시 계획하지 않고 여기서 이어 간다
    leave: dict | None = None    # 더 이을 수 있는데 거기서 그만두는 계획이면 그 행동(end_combo)
    path: tuple = ()         # 끝까지 둔 수의 이름(move_name). 같은 콤보가 열리는 다른 국면에서 다시 쓴다(plan_combo의 memo)


@lru_cache(maxsize=1024)
def hp_worth(hp):
    """남은 체력의 값(``HP_RATES``). 체력 0이면 0."""
    total, low = 0.0, 0.0
    for high, rate in HP_RATES:
        if hp <= low:
            break
        total += (min(hp, high) - low) * rate
        low = high
    return total


def fp_worth(lead):
    """FP 우위의 값(``FP_LEADS``). 뒤지면 같은 크기의 음수."""
    worth = FP_LEADS[min(int(abs(lead)), len(FP_LEADS) - 1)]
    return worth if lead > 0 else -worth


@lru_cache(maxsize=2)
def load_routes(path=str(ROUTES_PATH)):
    """캐릭터 id → 콤보 목록. 파일이 없거나 깨졌으면 빈 책(탐색만 한다)."""
    try:
        books = json.loads(Path(path).read_text(encoding='utf-8'))['characters']
        return {int(key): value['combos'] for key, value in books.items()}
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning('AI 콤보 루트 파일을 읽지 못했습니다: %s', path)
        return {}


def option_matches(option, card, speed):
    """루트 한 칸의 후보 하나가 ``speed``로 쓰는 ``card``와 맞는가."""
    if option.get('codes') and card.get('code') not in option['codes']:
        return False
    if option.get('speed_min') is not None and (speed is None or speed < option['speed_min']):
        return False
    if option.get('speed_max') is not None and (speed is None or speed > option['speed_max']):
        return False
    if option.get('positions') and not any(value in str(card.get('pos') or '') for value in option['positions']):
        return False
    if option.get('types') and not any(value in str(card.get('type') or '') for value in option['types']):
        return False
    words = str(card.get('keyword') or '') + str(card.get('keywords') or '')
    return all(value in words for value in option.get('keywords') or [])


def route_progress(combo, played):
    """``played``(시동 카드부터의 ``(카드, 속도)``)가 루트 앞부분과 맞으면 그 깊이, 아니면 0."""
    steps = combo['route']
    if not played or len(played) > len(steps):
        return 0
    for index, ((card, speed), step) in enumerate(zip(played, steps)):
        # 시동 카드는 판정·캐치 속도와 상관없이 카드만 본다.
        if not any(option_matches(option, card, speed if index else option.get('speed_min')) for option in step):
            return 0
    return len(played)


def _rival(role):
    return 'p2' if role == 'p1' else 'p1'


def _player(engine, side):
    return (engine.state.get('players') or {}).get(side) or {}


def _hp(engine, side):
    return float(_player(engine, side).get('hp') or 0)


def _counters(player):
    return sum(
        float(entry.get('count') or 0) for entry in (player.get('passive_state') or {}).values() if isinstance(entry, dict)
    )


def _hand(engine, side):
    return (_player(engine, side).get('zones') or {}).get('hand') or []


class _PlanEngine(AutomaticGameEngine):
    """탐색용 사본. 방금 본 합법 행동을 다시 검사하지 않고, 제한 시간도 맞추지 않는다(명령 하나가 2배쯤 빠르다)."""

    chosen = ()
    first_cards = None      # (그 사이 아무 일도 없었는지 볼 표시, 처리해 본 첫 카드들)

    def player_actions(self, role):
        return list(self.chosen)

    def _sync_action_clock(self):
        return None

    def _convenience_choice(self, decision):
        return None      # 화면에만 쓰는 힌트다

    def _simulate_combo_first_card(self, role, card_id, speed, ignore, speed_ignore, combo=None):
        """콤보의 첫 카드를 처리해 본 사본. 고를 때, 고른 뒤, 이을 카드를 늘어놓을 때마다 같은 것을 다시 만들지 않는다."""
        state = self.engine_state
        now = (state.get('command_count'), state.get('id_counter'), state.get('random_counter'), state.get('step'), len(self.events))
        if self.first_cards is None or self.first_cards[0] != now:
            self.first_cards = (now, {})
        key = (role, card_id, speed, bool(ignore), bool(speed_ignore), json.dumps(combo, sort_keys=True, default=str))
        found = self.first_cards[1]
        if key not in found:
            found[key] = super()._simulate_combo_first_card(role, card_id, speed, ignore, speed_ignore, combo)
        return found[key]


def clone(engine):
    copied = _PlanEngine(
        engine.state, engine.ruleset, version=engine.version, now=engine.now, events=[], seed='combo-plan', share_history=True,
    )
    copied.state['random_seed'] = copied.seed = 'combo-plan'
    # 룰셋에서만 나오는 색인은 사본마다 다시 만들지 않는다.
    copied._state_check_code_cache = engine._state_check_codes()
    return copied


def is_combo_decision(observation, role, actions):
    """콤보·캐치 차례이거나, 내 콤보 도중의 효과 선택인가."""
    types = {action.get('type') for action in actions}
    if types & STEP_TYPES or 'play_catch_card' in types:
        return True
    combo = ((observation.get('state') or {}).get('engine') or {}).get('combo') or {}
    return 'submit_decision' in types and combo.get('owner') == role


def root_key(action, selection):
    return action.get('action_id'), tuple(sorted(str(item) for item in selection or []))


def move_name(move):
    """국면이 달라도 같은 수면 같은 이름. ``action_id``와 결정 번호는 국면마다 달라 뺀다."""
    side, action, selection = move
    payload = {key: value for key, value in (action.get('payload') or {}).items() if key != 'decision_id'}
    return side, action['type'], json.dumps(payload, sort_keys=True, default=str), None if selection is None else tuple(selection)


class _Node:
    __slots__ = ('engine', 'root', 'played', 'cards', 'moves', 'children', 'path', 'due', 'opener')

    def __init__(self, engine, root, played, cards=0, path=(), due=0.0, opener=False):
        self.engine, self.root, self.played, self.cards, self.path = engine, root, played, cards, path
        self.moves, self.children = None, {}
        self.due = due              # 이미 냈지만 효과 선택이 끼어들어 아직 들어가지 않은 데미지
        self.opener = opener        # 콤보를 여는 캐치를 막 냈다


class ComboPlanner:
    def __init__(self, engine, role, *, routes=None, max_nodes=MAX_NODES, seconds=MAX_SECONDS, passes=PASSES,
                 card_value=CARD_VALUE, near=0.0, stock=None):
        self.source, self.role, self.rival = engine, role, _rival(role)
        character = (_player(engine, role).get('character') or {}).get('id')
        books = load_routes() if routes is None else routes
        self.combos = books.get(int(character or 0)) or []
        self.max_nodes, self.passes, self.card_value = max_nodes, passes, card_value
        self.near, self.seconds = near, seconds
        self.deadline = time.monotonic() + seconds
        self.nodes = 0
        self.finishing = False  # 첫 훑기: 시간이 다 돼도 한 길은 끝까지 잇는다
        self.start = {side: _hp(engine, side) for side in ('p1', 'p2')}
        self.start_counters = _counters(_player(engine, role))
        # 쌓아 둔 것의 값(플레이어 → 데미지 단위). 이제벨의 거미처럼 콤보 중에 데미지로 바꿀 수 있는 것을 공짜로 여기지 않게 한다.
        self.stock, self.start_stock = stock, stock(_player(engine, role)) if stock else 0.0
        self.root_values = {}   # 첫 수마다 가장 좋은 끝 값
        self.ends = None        # 서로 다른 끝마다 (값, 국면). 끝을 따로 판정할 때만 모은다

    # --- 국면 읽기 ---------------------------------------------------------

    def _played(self, engine):
        """콤보를 연 카드부터 지금까지 낸 (카드, 속도). 이미 낸 카드의 속도는 기록이 없어 모름(None)."""
        combo = engine.engine_state.get('combo') or {}
        if combo.get('owner') != self.role:
            return ()
        ids = [combo.get('source'), *(combo.get('used') or [])]
        cards = [engine._find_card(item) for item in ids if item]
        return tuple((card, None) for card in cards if card)

    def _steps(self, engine, action):
        """콤보 행동이 새로 내는 ``(카드, 속도)`` 목록."""
        payload = action.get('payload') or {}
        if action['type'] == 'select_combo_first':
            return []  # 두 번째 카드를 고를 때 함께 센다
        if action['type'] == 'select_combo_followup':
            payload = payload.get('proposal') or payload
        ids = payload.get('card_instance_ids') or [payload.get('card_instance_id')]
        speeds = payload.get('combo_speeds') or [payload.get('combo_speed')]
        return [(engine._find_card(item) or {}, speed) for item, speed in zip(ids, speeds)]

    def _route(self, played):
        """맞는 루트 중 가장 깊이 따라간 것의 ``(깊이, 이름)``."""
        return max(((route_progress(combo, played), combo['name']) for combo in self.combos),
                   default=(0, ''), key=lambda item: item[0])

    def _value(self, engine, cards):
        dealt = hp_worth(self.start[self.rival]) - hp_worth(_hp(engine, self.rival))
        taken = hp_worth(self.start[self.role]) - hp_worth(_hp(engine, self.role))
        value = dealt - taken - self.card_value * cards
        value += fp_worth(float(_player(engine, self.role).get('fp') or 0) - float(_player(engine, self.rival).get('fp') or 0))
        value += COUNTER_VALUE * (_counters(_player(engine, self.role)) - self.start_counters)
        if self.stock:
            value += self.stock(_player(engine, self.role)) - self.start_stock
        winner = engine.engine_state.get('winner')
        if winner:
            return value + (WIN_VALUE if winner == self.role else -WIN_VALUE)
        for side, sign in ((self.role, -1), (self.rival, 1)):
            if self._get_skipped(engine, side):
                value += sign * (SKIP_GET_PENALTY + (0 if _hand(engine, side) else EMPTY_HAND_PENALTY))
        return value

    @staticmethod
    def _get_skipped(engine, side):
        """``side``가 이번 턴 겟을 건너뛰는지. 겟 단계에 들어서면 엔진은 표시를 ``skip_get``에서 ``get_skipped_players``로 옮긴다."""
        state = engine.engine_state
        if (state.get('skip_get') or {}).get(side):
            return True
        return engine.state.get('phase') == 'get' and side in (state.get('get_skipped_players') or [])

    # --- 탐색 -------------------------------------------------------------

    def _selections(self, engine, action):
        pending = engine.engine_state.get('pending_decision') or {}
        options = [str(item['id']) for item in action.get('options') or [] if item.get('id') is not None]
        low = max(0, int(action.get('minimum') or 0))
        high = max(low, int(action.get('maximum') or low))
        if pending.get('kind') == 'effect_order' or low > 1:
            return [options[:max(1, low)]]
        picks = [[item] for item in options[:DECISION_OPTIONS]] if high else []
        if low == 0:
            picks.append([])
        if 'decline' in options[DECISION_OPTIONS:]:
            picks.append(['decline'])
        if high > 1:
            picks.insert(0, [item for item in options if item != 'decline'][:high])
        return [pick for index, pick in enumerate(picks) if pick not in picks[:index]]

    @staticmethod
    def _passive_choice(action):
        """상대 몫의 선택: 발동하지 않거나 꼭 필요한 만큼만 고른다."""
        options = [str(item['id']) for item in action.get('options') or [] if item.get('id') is not None]
        return ['decline'] if 'decline' in options else options[:max(0, int(action.get('minimum') or 0))]

    def _moves(self, engine, actions=None):
        """``[(좌석, 행동, 선택)]``. 내 콤보·캐치·선택이 남아 있지 않으면 빈 목록."""
        mine = engine.legal_actions(self.role) if actions is None else actions
        decision = next((item for item in mine if item['type'] == 'submit_decision'), None)
        if decision:
            return [(self.role, decision, pick) for pick in self._selections(engine, decision)]
        moves = [(self.role, item, None) for item in mine if item['type'] in STEP_TYPES or item['type'] in CATCH_TYPES
                 or item['type'] == 'end_combo']
        if moves:
            return moves
        if engine.engine_state.get('pending_decision'):
            decision = next((item for item in engine.legal_actions(self.rival) if item['type'] == 'submit_decision'), None)
            if decision:
                return [(self.rival, decision, self._passive_choice(decision))]
        return []

    def _spent(self):
        return self.nodes >= self.max_nodes or time.monotonic() > self.deadline

    def _stop(self, following):
        """여기서 새 수를 더 둬 보지 않을지. 첫 훑기에서는 시간이 다 돼도 단계마다 하나씩은 이어, 콤보를 도중에 끊긴 값으로 재지 않는다.

        느린 휴대폰에서 수읽기가 상대의 2,100 데미지 캐치 콤보를 첫 타까지만 보고 "막혀도 괜찮다"고 여겨, 가장 위험한 카드를 냈다(라이브 #2937).
        """
        return self._spent() and not (self.finishing and not following and self.nodes < self.max_nodes)

    def _step(self, node, move):
        side, action, selection = move
        child = clone(node.engine)
        steps = self._steps(node.engine, action) if action['type'] in STEP_TYPES else []
        self.nodes += 1
        child.chosen = (action,)
        try:
            child.submit_action(
                side, action['action_id'], {} if selection is None else {'selected': selection}, command_id='combo-plan',
            )
        except Exception:  # 고를 수 없는 묶음 선택 등은 그 길만 버린다.
            return None
        played, cards, fresh, opener = node.played + tuple(steps), node.cards + len(steps), steps, node.opener and not steps
        if action['type'] == 'play_catch_card':
            card = child._find_card((action.get('payload') or {}).get('card_instance_id'))
            played = fresh = ((card, None),) if card else ()
            cards, opener = 1, bool(card) and str(card.get('hit') or '') == '콤보'
        due = 0.0
        if child.engine_state.get('pending_decision'):
            due = node.due + sum(float(card.get('damage') or 0) for card, _speed in fresh) - (_hp(node.engine, self.rival) - _hp(child, self.rival))
        return _Node(child, node.root if node.root is not None else move, played, cards, (*node.path, move), max(0.0, due), opener)

    def plan(self, actions, judge=None):
        """``actions``(지금 고를 수 있는 내 행동) 중 하나를 고른 ``ComboPlan``. 고를 것이 없으면 ``None``.

        데미지 식(``_value``)은 어디까지 이을지와 어떤 카드를 남길지를 대충만 안다. ``judge(계획들)``이 계획마다 승률(모르면 ``None``)을 돌려주면,
        식으로 비슷하게 좋은 끝들 가운데 승률이 가장 높은 것을 고른다.
        """
        roots = self._moves(self.source, actions)
        if not roots or roots[0][0] != self.role:
            return None
        if judge is not None and roots[0][1]['type'] != 'submit_decision':
            self.ends = {}
        start, best = _Node(self.source, None, self._played(self.source)), None
        start.moves = self._ordered(start, roots)
        for index, (beam, width) in enumerate(self.passes):
            self.finishing = index == 0
            best = self._sweep(start, beam, width, best)
            if self._spent():
                break
        self.finishing = False
        if best is None:
            return None
        if self.near and 0 < _hp(best[1].engine, self.rival) <= self.near:
            best = self._look_for_a_finish(start, best)
        return self._judged(judge) or self._result(*best)

    def _look_for_a_finish(self, start, best):
        """상대가 얼마 남지 않았다. 끝내는 콤보가 있는지 넓게 이어 찾고, 찾으면 바로 멈춘다. 이미 둬 본 수는 다시 두지 않는다."""
        self.max_nodes, self.deadline = MAX_NODES, time.monotonic() + self.seconds
        for beam, width in PASSES[1:]:
            best = self._sweep(start, beam, width, best)
            if best[1].engine.engine_state.get('winner') == self.role or self._spent():
                break
        return best

    def _judged(self, judge):
        ends = sorted((self.ends or {}).values(), key=lambda item: -item[0])
        ends = [item for item in ends if item[0] >= ends[0][0] - JUDGE_MARGIN][:JUDGE_ENDS]
        if len(ends) < 2:
            return None
        for _value, node in ends:
            if node.moves is None:
                node.moves = self._moves(node.engine)
        plans = [self._result(*item) for item in ends]
        odds = judge(plans)
        known = [index for index, value in enumerate(odds) if value is not None]
        return plans[max(known, key=lambda index: (odds[index], -index))] if known else None

    def situation(self, actions):
        """같은 콤보가 열렸는지 가리는 열쇠: 고를 수 있는 첫 수, 연 카드, 내 손패·카운터, 끝낼 수 있을 만큼 줄어든 상대 체력.

        FP와 많이 남은 체력은 넣지 않는다. 이을 수 있는 수가 달라지면 첫 수의 목록이 다르고, 끝까지 같은 데미지로 이어지는지는 둬 봐서 확인한다.
        """
        engine, rival_hp = self.source, _hp(self.source, self.rival)
        combo, pending = engine.engine_state.get('combo') or {}, engine.engine_state.get('pending_decision') or {}
        return (
            self.role, tuple(move_name(move) for move in self._moves(engine, actions)),
            combo.get('source'), tuple(combo.get('used') or ()), pending.get('prompt'),
            tuple(sorted(str(card.get('instance_id')) for card in _hand(engine, self.role))),
            _counters(_player(engine, self.role)), rival_hp if rival_hp <= FINISH_HP else None, engine.state.get('turn'),
        )

    def follow(self, actions, known):
        """다른 국면에서 찾은 계획 ``known``을 여기서 그대로 둬 본다. 끝까지 같은 데미지로 이어지지 않으면 ``None``(새로 찾는다)."""
        node, moves = _Node(self.source, None, self._played(self.source)), self._moves(self.source, actions)
        for name in known.path:
            move = next((item for item in moves if move_name(item) == name), None)
            node = None if move is None else self._step(node, move)
            if node is None:
                return None
            moves = self._moves(node.engine)
        node.moves = moves
        if node.root is None or (moves and not any(move[1]['type'] == 'end_combo' for move in moves)):
            return None
        plan = self._result(self._value(node.engine, node.cards), node)
        return plan if plan.damage == known.damage else None

    def _result(self, value, node):
        _side, action, selection = node.root
        depth, name = self._route(node.played)
        return ComboPlan(
            action=action, selections={} if selection is None else {'selected': selection}, value=value,
            damage=self.start[self.rival] - _hp(node.engine, self.rival),
            route=tuple((card.get('code'), speed) for card, speed in node.played),
            route_name=name if depth > 1 else '', nodes=self.nodes, end=node.engine,
            leave=next((move[1] for move in node.moves or () if move[1]['type'] == 'end_combo'), None),
            path=tuple(move_name(move) for move in node.path),
        )

    def _sweep(self, start, beam, width, best):
        """너비를 제한해 끝까지 한 번 훑는다. 이미 둬 본 수는 국면에 남아 있어 다시 계산하지 않는다."""
        level = [start]
        for _depth in range(MAX_DEPTH):
            following, seen = [], set()
            for node in level:
                if node.moves is None:
                    node.moves = self._ordered(node, self._moves(node.engine))
                if not node.moves:
                    best = self._better(best, node)
                    continue
                looked = 0
                for index, move in enumerate(node.moves):
                    if move[1]['type'] == 'end_combo' and node.root is not None:
                        # 여기서 끝낸 값: 콤보 종료 처리는 생략하고 지금 국면으로 어림한다.
                        best = self._better(best, node)
                        continue
                    leave = move[1]['type'] in ('decline_catch', 'end_combo')
                    if width is not None and looked >= width and not leave:
                        continue
                    looked += not leave
                    if index not in node.children:
                        if self._stop(following):
                            continue
                        node.children[index] = self._step(node, move)
                    child = node.children[index]
                    if child is None:
                        continue
                    if leave:
                        # 캐치나 콤보를 그만두면 거기서 끝이다. 다음 단계의 자리를 주면, 너비가 1일 때 피해가 아직 반영되지 않은 캐치나 콤보의 첫 카드를 밀어낸다.
                        best = self._better(best, child)
                        continue
                    key = self._key(child, move)
                    if key not in seen:
                        seen.add(key)
                        following.append((self._heuristic(child), len(following), child))
            if self._spent() and not (self.finishing and self.nodes < self.max_nodes):
                for _score, _index, child in following:
                    best = self._better(best, child)
            level = self._prune(following, beam)
            if not level:
                break
        return best

    def _ordered(self, node, moves):
        """루트를 따라가는 행동, 데미지가 큰 카드 순."""
        return sorted(moves, key=lambda move: -self._priority(node, move))

    def _priority(self, node, move):
        if move[1]['type'] == 'play_catch_card':
            card = node.engine._find_card((move[1].get('payload') or {}).get('card_instance_id')) or {}
            opens = str(card.get('hit') or '') == '콤보'
            return self._route(((card, None),))[0] * 1000 + (500 if opens else 0) + float(card.get('damage') or 0)
        if move[1]['type'] not in STEP_TYPES:
            return 0
        steps = self._steps(node.engine, move[1])
        if not steps:
            payload = move[1].get('payload') or {}
            steps = [(node.engine._find_card(payload.get('card_instance_id')) or {}, payload.get('combo_speed'))]
        damage = sum(float(card.get('damage') or 0) for card, _speed in steps)
        return self._route(node.played + tuple(steps))[0] * 1000 + damage

    def _heuristic(self, node):
        played, due = node.played, node.due
        first = (node.engine.engine_state.get('combo') or {}).get('initial_selection')
        if first:
            card = node.engine._find_card(first.get('card_instance_id')) or {}
            played, due = played + ((card, first.get('combo_speed')),), due + float(card.get('damage') or 0)
        depth, left = self._route(played)[0], _hp(node.engine, self.rival)
        promised = hp_worth(left) - hp_worth(left - due) + (OPENER_BONUS if node.opener else 0)
        return self._value(node.engine, node.cards) + promised + 60 * len(played) + (ROUTE_BONUS + 100 * depth if depth > 1 else 0)

    def _key(self, node, move):
        engine = node.engine
        first = (engine.engine_state.get('combo') or {}).get('initial_selection') or {}
        return (
            tuple((card.get('instance_id'), speed) for card, speed in node.played),
            first.get('card_instance_id'), first.get('combo_speed'), first.get('ignore_damage_penalty'),
            _hp(engine, 'p1'), _hp(engine, 'p2'),
            tuple(sorted(str(card.get('instance_id')) for card in _hand(engine, self.role))),
            str((engine.engine_state.get('pending_decision') or {}).get('prompt')),
            str(move[2]) if engine.engine_state.get('pending_decision') else '',
        )

    def _prune(self, following, beam):
        following.sort(key=lambda item: (-item[0], item[1]))
        kept, per_route = [], {}
        for _score, _index, child in following:
            key = tuple(card.get('instance_id') for card, _speed in child.played)
            per_route[key] = per_route.get(key, 0) + 1
            if per_route[key] <= PER_ROUTE:
                kept.append(child)
            if len(kept) >= beam:
                break
        return kept

    def _better(self, best, node):
        if node.root is None:
            return best
        value = self._value(node.engine, node.cards)
        key = root_key(node.root[1], node.root[2])
        self.root_values[key] = max(value, self.root_values.get(key, value))
        if self.ends is not None:
            engine = node.engine
            same = (
                tuple(sorted(str(card.get('instance_id')) for card in _hand(engine, self.role))), _hp(engine, 'p1'), _hp(engine, 'p2'),
                _player(engine, 'p1').get('fp'), _player(engine, 'p2').get('fp'),
            )
            if same not in self.ends or value > self.ends[same][0]:
                self.ends[same] = (value, node)
        return (value, node) if best is None or value > best[0] else best


def plan_combo(engine, observation, role, *, memo=None, **options):
    """콤보·캐치 차례면 ``ComboPlan``, 아니거나 계획하지 못하면 ``None``.

    ``memo``(빈 dict로 시작)를 주면 같은 콤보가 열린 국면끼리 찾은 길을 나눠 쓴다. 수읽기는 상대 카드만 바꿔 가며 같은 콤보를 여러 번 만난다.
    """
    actions = list(observation.get('legal_actions') or [])
    if not is_combo_decision(observation, role, actions):
        return None
    planner = ComboPlanner(engine, role, **options)
    if memo is None:
        return planner.plan(actions)
    key = planner.situation(actions)
    known = memo.get(key)
    plan = planner.follow(actions, known) if known is not None and known.path else None
    if plan is None:
        plan = planner.plan(actions)
        memo[key] = None if plan is None else replace(plan, end=None, leave=None)      # 엔진 사본까지 쥐고 있지 않게
    return plan


def choose_combo_action(engine, observation, role, fallback, *, judge=None, **options):
    """콤보·캐치 차례의 ``AIDecision``. 계획기가 맡지 않는 차례면 ``None``(부르는 쪽이 평소대로 고른다).

    ``fallback()``은 평소 AI의 결정이다. 콤보 도중의 효과 선택에서만 부르고, 그 선택보다 데미지가
    ``DECISION_MARGIN`` 넘게 나을 때만 바꾼다. ``judge``는 ``ComboPlanner.plan``에 넘긴다.
    """
    from .ai import AIDecision
    from .ai_thought import from_plan

    actions = list(observation.get('legal_actions') or [])
    if not is_combo_decision(observation, role, actions):
        return None
    try:
        planner = ComboPlanner(engine, role, **options)
        plan = planner.plan(actions, judge) if judge else planner.plan(actions)
    except Exception:  # 계획이 실패해도 대전은 평소 AI로 이어 간다.
        logger.exception('AI 콤보 계획 중 오류가 났습니다(role=%s)', role)
        return None
    if plan is None:
        return None
    if plan.action.get('type') == 'submit_decision':
        usual = fallback()
        if usual is None or usual.action.get('type') != 'submit_decision':
            return usual
        known = planner.root_values.get(root_key(usual.action, (usual.selections or {}).get('selected')))
        if known is None or plan.value < known + DECISION_MARGIN:
            return usual
    return AIDecision(
        action=plan.action, selections=dict(plan.selections), score=plan.value / 100.0,
        details={'combo_plan': {
            'damage': plan.damage, 'route': [list(step) for step in plan.route], 'book': plan.route_name, 'nodes': plan.nodes,
        }},
        thought=from_plan(plan),
    )


class ComboPotential:
    """레디할 카드가 맞아 콤보를 열면 지금 패로 실제로 줄 수 있는 데미지(시동 카드 데미지 포함).

    수치표의 콤보 데미지는 캐릭터 평균이라, 이을 카드를 쥐었는지에 따라 달라지는 값을 모른다. 상대의 알려진
    패에서 그 결과가 나오는 카드를 하나 골라 배틀을 엔진 사본으로 두고, 콤보가 열리면 계획기로 잰다.
    """

    def __init__(self, engine, role, *, weights=None, seconds=3.0, max_nodes=45):
        from .ai_engine_eval import EngineReadyEvaluator

        self.evaluator = EngineReadyEvaluator(engine, role, weights=weights)
        self.role, self.rival = role, _rival(role)
        self.deadline = time.monotonic() + seconds
        self.max_nodes = max_nodes
        self.cache = {}

    def __call__(self, card, rival_card, result):
        """``result``('hit'·'counter'·'clash')로 콤보가 열릴 때의 데미지. 재지 못했으면 ``None``."""
        key = (card.get('instance_id'), result)
        found, tried = self.cache.get(key, (None, 0))
        if found is None:
            # 고른 상대 카드의 효과 때문에 콤보가 열리지 않을 수 있어 두 장까지 시험한다.
            if tried < 2 and time.monotonic() < self.deadline:
                tried += 1
                try:
                    found = self._measure(card.get('instance_id'), rival_card.get('instance_id'))
                except Exception:
                    logger.debug('콤보 기대 데미지를 재지 못했습니다', exc_info=True)
            self.cache[key] = (found, tried)
        return found

    def _measure(self, my_id, rival_id):
        from .ai import choose_action

        engine = self.evaluator.ready_position(my_id, rival_id)
        if engine is None:
            return None
        # 두 번째 레디가 들어가는 순간 판정과 시동 카드 데미지까지 끝나므로, 레디 전 체력에서 뺀다.
        before = self.evaluator.state
        start, turn = float(before['players'][self.rival].get('hp') or 0), before.get('turn')
        for step in range(40):
            if (
                engine.engine_state.get('status') != 'running' or engine.state.get('turn') != turn
                or engine.state.get('phase') not in ('ready', 'battle')
            ):
                return None
            combo = engine.engine_state.get('combo') or {}
            if engine.engine_state.get('step') == 'combo' and combo.get('owner') == self.rival:
                return None
            decisions = []
            for side in (self.role, self.rival):
                observation = engine.observe(side, include_memory=True)
                if side == self.role and combo.get('owner') == side and any(
                    action.get('type') in STEP_TYPES for action in observation.get('legal_actions') or []
                ):
                    plan = plan_combo(
                        engine, observation, side, max_nodes=self.max_nodes, passes=PASSES[:2],
                        seconds=max(0.2, min(1.2, self.deadline - time.monotonic())),
                    )
                    return start - _hp(engine, self.rival) + (plan.damage if plan else 0)
                decision = choose_action(
                    observation, side, weights=self.evaluator.weights, seed=f'potential:{step}', temperature=0,
                    ready_strategy='policy',
                )
                if decision:
                    decisions.append((side, decision))
            if not decisions:
                return None
            side, decision = max(decisions, key=lambda item: (item[1].score, item[0] == engine.state.get('priority_player')))
            engine.submit_action(side, decision.action['action_id'], decision.selections, command_id=f'potential-{step}')
        return None
