"""AI가 상대한 사람의 버릇을 기억한다: 남들보다 자주 내는 카드를 알아 두었다가 다음 레디를 예측할 때 쓴다.

- 무엇을: 카드와 종류(수비, 빠른 공격 …)마다 "낸 횟수"와 "사람들이 흔히 낼 확률의 합"을 FP 차이의 구간별로 센 숫자뿐이다
  (``game/neural/play_ai/rival_mind.remember``). 어떤 판에서 무엇을 했는지는 남기지 않는다.
- AI가 그 사람과 둔 지난 판들의 첫 카드도 캐릭터마다 네 판까지 적어 둔다. 사람은 그것을 기억하고 첫 턴에 받아친다. 같은 카드로 시작하는 일을 줄이고,
  그것을 받아치는 카드를 더 예상한다(이것은 "보통"도 쓴다).
- 언제: 신경망 AI가 레디를 고를 때마다 그때의 예상(``details['look']['usual']``)을 적어 두고(``note``), 배틀에서 공개된 카드와 견줘 센다.
  게임이 끝나면 계정의 기억에 더한다(``learn``). "보통"과 싸운 판도 세지만, 기억을 쓰는 것은 심리를 읽는 "어려움"뿐이다.
- 어디에: 이번 판의 예상은 프로세스 메모리에, 지난 판까지의 합은 ``SimulatorRivalHabits``에 둔다. 서버가 다시 켜지면 그때 두던 판의 몫만 잊는다.
- 로그인하지 않은 사람은 그 판에서만 기억한다. 대회 매치에는 쓰지 않는다.
"""

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# 진행 중인 판을 이만큼까지만 들고 있는다(오래된 것부터 버린다).
MAX_GAMES = 400
# 레디를 이만큼 넘게 세면 반으로 줄인다. 요즘 버릇을 더 믿고, 저장하는 숫자도 끝없이 커지지 않는다.
MAX_READIES = 600
MAX_OPENINGS = 4

_guard = threading.Lock()
_games = OrderedDict()


@dataclass
class _Game:
    old: dict                                        # 지난 판까지의 버릇
    notes: dict = field(default_factory=dict)        # 턴 → (그 사람의 FP 우위, 카드마다의 예상 확률)


def _rival(role):
    return 'p2' if role == 'p1' else 'p1'


def _key(session, role):
    number = int(((session.document or {}).get('preparation') or {}).get('game_number') or 1)
    return session.id, number, role


def _user_id(session, side):
    return ((session.document or {}).get('seat_users') or {}).get(side)


def _game(session, role):
    """이 판의 기억. 처음 부를 때 계정의 지난 기억을 읽는다."""
    key = _key(session, role)
    with _guard:
        game = _games.get(key)
        if game is not None:
            _games.move_to_end(key)
            return game
    from .models import SimulatorRivalHabits

    user_id = _user_id(session, _rival(role))
    old = SimulatorRivalHabits.objects.filter(user_id=user_id).values_list('habits', flat=True).first() if user_id else None
    with _guard:
        game = _games.setdefault(key, _Game(old if isinstance(old, dict) else {}))
        while len(_games) > MAX_GAMES:
            _games.popitem(last=False)
        return game


def _played(state, side):
    """턴 → ``side``가 레디한 카드. 한 턴에 배틀이 거듭되면 첫 배틀의 카드다."""
    out = {}
    for entry in ((state or {}).get('engine') or {}).get('battle_result_history') or []:
        if entry.get('player') == side:
            out.setdefault(entry.get('turn'), str((entry.get('card') or {}).get('code') or ''))
    return out


def _counted(habits, notes, state, side, cards):
    """``habits``에, 적어 둔 예상 가운데 배틀이 끝난 턴들을 더한 것."""
    from .game.neural.play_ai.rival_mind import kind_of, remember

    played = _played(state, side)
    for turn, (lead, usual) in sorted(notes.items()):
        if played.get(turn):
            habits = remember(habits, usual, played[turn], lead, {code: kind_of(cards.get(code) or {}) for code in usual})
    return habits


def _cards(session):
    from .automatic_services import _ruleset

    return _ruleset(session).get('cards') or {}


def _opening_key(state, role):
    """``role``의 AI가 쓰는 캐릭터의 첫 카드를 적어 두는 열쇠."""
    character = (((state or {}).get('players') or {}).get(role) or {}).get('character') or {}
    return f"@{character.get('id')}"


def known(session, role):
    """``role``의 AI가 지금 레디에 쓸 상대의 버릇. 아는 것이 없으면 ``None``. 상대가 지금 든 카드와 종류의 것만 준다."""
    try:
        if (session.document or {}).get('tournament'):
            return None
        from .game.neural.play_ai.rival_mind import OPENINGS

        side, state, game = _rival(role), (session.document or {}).get('state') or {}, _game(session, role)
        habits = _counted(game.old, game.notes, state, side, _cards(session))
        zones = (((state.get('players') or {}).get(side) or {}).get('zones') or {})
        held = {str(card.get('code')) for zone in ('hand', 'battle') for card in zones.get(zone) or []}
        opened = habits.get(_opening_key(state, role))
        return {
            **{key: value for key, value in habits.items() if key in held or key.startswith('#')}, **({OPENINGS: opened} if opened else {}),
        } or None
    except Exception:  # noqa: BLE001 - 기억을 못 꺼내도 AI는 기억 없이 둔다
        logger.exception('상대의 버릇을 읽지 못했습니다(session=%s)', session.id)
        return None


def note(session, role, state, usual):
    """``role``의 AI가 레디를 고르며 본 예상(카드 코드 → 확률)을 적어 둔다. ``state``는 고를 때의 상태."""
    if not usual or (session.document or {}).get('tournament'):
        return
    try:
        side, players = _rival(role), state.get('players') or {}
        lead = float((players.get(side) or {}).get('fp') or 0) - float((players.get(role) or {}).get('fp') or 0)
        _game(session, role).notes.setdefault(int(state.get('turn') or 0), (lead, dict(usual)))
    except Exception:  # noqa: BLE001 - 적어 두지 못해도 대전은 이어진다
        logger.exception('상대의 버릇을 적어 두지 못했습니다(session=%s)', session.id)


def learn(session, state):
    """끝난 판에서 본 버릇을 그 사람 계정의 기억에 더한다."""
    from django.db import transaction

    from .models import SimulatorRivalHabits

    for role in ('p1', 'p2'):
        with _guard:
            game = _games.pop(_key(session, role), None)
        user_id = _user_id(session, _rival(role))
        if game is None or not game.notes or not user_id:
            continue
        with transaction.atomic():
            row, _created = SimulatorRivalHabits.objects.select_for_update().get_or_create(user_id=user_id)
            habits = _aged(_counted(row.habits or {}, game.notes, state, _rival(role), _cards(session)))
            first = _played(state, role).get(1)
            if first:
                key = _opening_key(state, role)
                habits[key] = [*(habits.get(key) or []), first][-MAX_OPENINGS:]
            row.habits = habits
            row.games += 1
            row.save()


def _aged(habits):
    """오래 쌓인 기억을 반으로 줄인다."""
    openings = {key: codes for key, codes in habits.items() if key.startswith('@')}
    counts = {key: line for key, line in habits.items() if key not in openings}
    if sum(sum(line[1]) for key, line in counts.items() if key.startswith('#')) > MAX_READIES:
        counts = {key: [[round(value / 2, 4) for value in part] for part in line] for key, line in counts.items()}
        counts = {key: line for key, line in counts.items() if sum(line[1]) >= 0.05}
    return {**counts, **openings}
