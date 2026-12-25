"""튜토리얼 세션 생성과 각본 진행 (docs/TUTORIAL.md 4절).

튜토리얼은 자동 판정 시나리오 세션이다. ``document['tutorial']``이 있으면

- 양쪽의 합법 행동을 현재 단계가 허용한 것으로 좁히고(관찰·명령 검증 모두 ``filter_actions``),
- 각 명령 뒤에 단계를 진행하며 각본과 다른 판정이 나오면 실패로 끝내고(``after_command``),
- p2(AI 좌석)는 AI 정책 대신 각본 행동을 고른다(``opponent_decision``).

엔진은 그대로이므로 판정은 일반 대전과 같다.
"""

import copy
import logging
import re
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone

from card.models import Card, Character
from common.language import DEFAULT_LANGUAGE, game_term, normalize_language, translated_card_field

from ..models import LumenSimulatorSession
from .lessons import ANATOMY_PARTS, FAILED_MESSAGE, card_design, get_lesson, lesson_setup, next_lesson_id

logger = logging.getLogger(__name__)

SIDES = ('p1', 'p2')
# 단계와 상관없이 언제나 할 수 있는 행동(그만두기, 일시 정지).
SYSTEM_ACTIONS = frozenset({'concede', 'pause_clock', 'resume_clock'})
# 튜토리얼 세션 설정: 빈 페이즈는 넘기고, 되감기·시작 패 확인·타이머는 쓰지 않는다.
TUTORIAL_SETTINGS = {
    'auto_advance_empty_phases': True,
    'rewind_enabled': False,
    'opening_review': False,
    'ready_timeout_seconds': None,
    'effect_timeout_seconds': None,
}
CARD_STAT_KEYS = (
    'card_id', 'code', 'name', 'type', 'frame', 'damage', 'pos', 'body', 'special',
    'hit', 'guard', 'counter', 'g_top', 'g_mid', 'g_bot',
)
# 판정 결과 FP 자리 표시자 → 카드 필드(카드의 'guard'는 방어당했을 때의 FP다).
FP_FIELDS = {'fp_hit': 'hit', 'fp_guard': 'guard', 'fp_counter': 'counter'}
GUARD_POSITIONS = (('g_top', '상단'), ('g_mid', '중단'), ('g_bot', '하단'))
# 자리 표시자: {A}, {A.frame}, {p1.fp}, {B.frame-p1.fp}. 바로 뒤의 조사는 한국어에서 받침에 맞게
# 고른다({A}를 → 하이 잽을).
PLACEHOLDER = re.compile(
    r'\{([A-Z][A-Z0-9_]*|p[12])(?:\.([a-z_]+))?'
    r'(?:-([A-Z][A-Z0-9_]*|p[12])\.([a-z_]+))?\}'
    r'(으로|을|를|이|가|은|는|과|와|로)?'
)
JOSA_PAIRS = {'을': ('을', '를'), '를': ('을', '를'), '이': ('이', '가'), '가': ('이', '가'),
              '은': ('은', '는'), '는': ('은', '는'), '과': ('과', '와'), '와': ('과', '와'),
              '으로': ('으로', '로'), '로': ('으로', '로')}
# 숫자로 끝나면 읽는 소리의 받침: 0영 1일 3삼 6육 7칠 8팔은 받침이 있고 2이 4사 5오 9구는 없다.
DIGIT_BATCHIM = {'0': 21, '1': 8, '2': 0, '3': 16, '4': 0, '5': 0, '6': 1, '7': 8, '8': 8, '9': 0}


class TutorialUnavailable(ValueError):
    """단원이 없거나 아직 카드가 배정되지 않았거나, 공개된 규칙 릴리스가 없다."""


# --------------------------------------------------------------------------
# 세션 생성


def _instance_id(side, role):
    return f'{side}-tutorial-{role.lower()}'


def _role_sides(lesson):
    boards = [lesson['board'], *(scene['board'] for scene in _scenes(lesson).values())]
    return {
        role: side
        for board in boards
        for side, zones in board.items()
        for roles in zones.values()
        for role in roles
    }


def _scenes(lesson):
    """단계 id → 그 단계 앞에서 새로 차리는 장면(보드·체력·FP·우선권·카운터·시작 페이즈)."""
    return {step['id']: step['scene'] for step in lesson['steps'] if step.get('scene')}


def _release_card(snapshot, code):
    return (snapshot.get('cards') or {}).get(code) or {}


def lesson_available(lesson, release):
    """(사용 가능 여부, 사유). 카드 배정과 릴리스만 본다(각본 검증은 check_tutorials)."""
    setup = lesson_setup(lesson)
    if not setup:
        return False, 'not_configured'
    if release is None:
        return False, 'no_release'
    cards = setup.get('cards') or {}
    missing = [role for role in lesson['roles'] if not cards.get(role)]
    if missing or not all((setup.get('characters') or {}).get(side) for side in SIDES):
        return False, 'not_configured'
    snapshot = release.snapshot or {}
    if any(not _release_card(snapshot, cards[role]) for role in lesson['roles']):
        return False, 'not_released'
    return True, ''


def build_tutorial_state(lesson, setup, release):
    """단원 보드로 시작 상태를 만든다(게임 준비가 끝난 상태)."""
    from ..simulator_services import (
        _card_payload,
        _character_payload,
        _initial_counter_revisions,
        _initial_turn_changes,
        _player_display_name,
        ZONES,
    )
    from ..services import (
        character_hand_table,
        initial_hp_for_character,
        initial_passive_state_for_character,
    )

    codes = setup['cards']
    cards = {card.code: card for card in Card.objects.filter(code__in=[codes[r] for r in lesson['roles']])}
    missing = sorted({codes[role] for role in lesson['roles']} - set(cards))
    if missing:
        raise TutorialUnavailable(f'튜토리얼 카드를 찾을 수 없습니다: {", ".join(missing)}')
    snapshot = release.snapshot or {}
    players = {}
    for side in SIDES:
        character = Character.objects.filter(pk=setup['characters'][side]).first()
        if character is None:
            raise TutorialUnavailable('튜토리얼 캐릭터를 찾을 수 없습니다.')
        initial_hp = initial_hp_for_character(character)
        player = {
            'name': _player_display_name(side, '', character),
            'deck_id': None,
            'deck_name': '',
            'character': {
                'id': character.id,
                'trait_card_id': None,
                'trait_config': {},
                'name': character.name,
                'img': character.body_img or character.sd_img or character.img,
                'icon_img': character.icon_img,
                'color': character.color,
                'hand_table': character_hand_table(character),
                'passive_ui': None,
            },
            'initial_hp': initial_hp,
            'hp': initial_hp,
            'fp': 0,
            'passive_state': initial_passive_state_for_character(character),
            'zones': {zone: [] for zone in ZONES},
        }
        player['zones']['character'].append(_character_payload(character, side))
        for zone, roles in lesson['board'][side].items():
            for role in roles:
                player['zones'][zone].append(_card_payload(
                    cards[codes[role]], side, _instance_id(side, role), face_up=(zone == 'list'),
                ))
        _grant_starting_states(player, snapshot)
        players[side] = player
    p2_hp = sum(
        int(_release_card(snapshot, codes[role]).get('damage') or cards[codes[role]].damage or 0)
        for role in lesson.get('p2_hp_from_damage') or ()
    )
    if p2_hp > 0:
        players['p2']['hp'] = min(p2_hp, players['p2']['initial_hp'] or p2_hp)
    for side, hp in (lesson.get('hp') or {}).items():
        players[side]['hp'] = min(int(hp), players[side]['initial_hp'] or int(hp))
    for side, fp in (lesson.get('fp') or {}).items():
        players[side]['fp'] = int(fp)
    for side, counters in (lesson.get('counters') or {}).items():
        for key, count in counters.items():
            entry = players[side]['passive_state'].get(key)
            players[side]['passive_state'][key] = {**(entry if isinstance(entry, dict) else {}), 'count': int(count)}
    priority = _priority(lesson)
    return {
        'turn': 1,
        'phase': 'lumen',
        'status': {side: {'requested': side == priority, 'done': False} for side in SIDES},
        'priority_player': priority,
        'timer': {'started_at': None, 'duration_seconds': 10},
        'turn_changes': _initial_turn_changes(),
        'counter_revisions': _initial_counter_revisions(),
        'players': players,
    }


def _grant_starting_states(player, snapshot):
    """특성 카드가 "게임 시작 시" 자신에게 주는 상태(예: 리타의 성녀)를 보드에 넣는다.

    시나리오는 게임 시작 시점을 건너뛰므로 보드가 그 결과를 이미 담고 있어야 한다. 저장 모양은 엔진 set_passive와 같다.
    """
    for card in player['zones']['passive']:
        definition = _release_card(snapshot, card.get('code')).get('effect_definition') or {}
        for ability in definition.get('abilities') or []:
            if (ability.get('trigger') or {}).get('event') != 'game_start':
                continue
            for effect in ability.get('effects') or []:
                if effect.get('op') != 'gain_state' or effect.get('player') != {'controller': True}:
                    continue
                player['passive_state'][effect['state']] = {
                    'value': True, 'label': effect.get('label') or effect['state'],
                    'visibility': effect.get('visibility') or ability.get('visibility') or 'public',
                    'owner': card.get('owner'), 'trait_origin': True, 'state_source_code': card.get('code'),
                }


def _priority(lesson):
    return lesson.get('priority') if lesson.get('priority') in SIDES else 'p1'


def _pinned_cards(lesson, setup, release):
    snapshot = release.snapshot or {}
    pinned = {}
    for role in lesson['roles']:
        code = setup['cards'][role]
        data = _release_card(snapshot, code)
        pinned[role] = {key: data.get(key) for key in CARD_STAT_KEYS if key != 'card_id'}
        pinned[role]['card_id'] = data.get('id')
        pinned[role]['code'] = code
    return pinned


def _available_lesson(lesson_id, release):
    lesson = get_lesson(lesson_id)
    if lesson is None:
        raise TutorialUnavailable('튜토리얼 단원을 찾을 수 없습니다.')
    available, reason = lesson_available(lesson, release)
    if not available:
        raise TutorialUnavailable(
            '검증된 카드 규칙 릴리스가 없어 튜토리얼을 시작할 수 없습니다.'
            if reason == 'no_release' else '튜토리얼을 준비 중입니다.'
        )
    return lesson


def _arrange(lesson, setup, release, seed):
    """단원(또는 장면)의 보드로 엔진을 시작한 문서."""
    from ..automatic_services import initialize_automatic_scenario_document

    return initialize_automatic_scenario_document(
        build_tutorial_state(lesson, setup, release), release, seed=seed,
        phase=lesson.get('phase') or 'lumen', priority_player=_priority(lesson),
        settings=TUTORIAL_SETTINGS,
    )


def tutorial_document(lesson, release, seed):
    """세션 문서(저장 전). DB는 카드·캐릭터를 읽기만 한다."""
    setup = lesson_setup(lesson)
    document = _arrange(lesson, setup, release, seed)
    # 장면이 바뀔 때 쓸 상태도 만들 때 미리 차려 둔다(진행 중 릴리스·단원이 바뀌어도 그대로 간다).
    scenes = {
        step_id: _arrange({**scene, 'roles': lesson['roles']}, setup, release, seed)['state']
        for step_id, scene in _scenes(lesson).items()
    }
    steps = [{key: value for key, value in step.items() if key != 'scene'} for step in lesson['steps']]
    sides = _role_sides(lesson)
    document['tutorial'] = {
        'lesson': lesson['id'],
        'lesson_version': lesson['version'],
        'ruleset_version': release.version,
        'status': 'running',
        'step': 0,
        'done': {'p1': [], 'p2': []},
        'reason': '',
        'created_at': timezone.now().isoformat(),
        # 진행 중에 단원 파일이 바뀌어도 이 세션은 만든 때의 각본으로 끝까지 간다.
        'steps': copy.deepcopy(steps),
        'scenes': scenes,
        'completed': copy.deepcopy(lesson['completed']),
        'title': copy.deepcopy(lesson['title']),
        'finish': lesson.get('finish') or 'win',
        'next': next_lesson_id(lesson['id']),
        'instances': {role: _instance_id(side, role) for role, side in sides.items()},
        'cards': _pinned_cards(lesson, setup, release),
    }
    return document


def create_tutorial_session(lesson_id):
    from ..automatic_services import advance_ai_session, automatic_mode_release
    from ..simulator_services import _unique_token, simulator_session_expires_at

    release = automatic_mode_release()
    lesson = _available_lesson(lesson_id, release)
    view_token = _unique_token('view_token')
    document = tutorial_document(lesson, release, f'tutorial:{view_token}:{release.content_hash}')
    players = document['state']['players']
    session = LumenSimulatorSession.objects.create(
        view_token=view_token,
        player1_token=_unique_token('player1_token'),
        player2_token=_unique_token('player2_token'),
        player1_name=players['p1']['name'],
        player2_name=players['p2']['name'],
        player1_controller=LumenSimulatorSession.CONTROLLER_HUMAN,
        player2_controller=LumenSimulatorSession.CONTROLLER_AI,
        mode=LumenSimulatorSession.MODE_AUTOMATIC,
        ruleset_release=release,
        document=document,
        expires_at=simulator_session_expires_at(),
    )
    return advance_ai_session(session)


# --------------------------------------------------------------------------
# 행동 제한과 단계 진행


def tutorial_of(document):
    tutorial = (document or {}).get('tutorial')
    return tutorial if isinstance(tutorial, dict) else None


def is_tutorial(session):
    return tutorial_of(session.document) is not None


def _entries(tutorial, role):
    steps = tutorial.get('steps') or []
    index = int(tutorial.get('step') or 0)
    if index >= len(steps):
        return []
    return list(steps[index].get('allow' if role == 'p1' else 'opponent') or [])


def _entry_options(entry):
    """항목의 세 번째 값: ``'optional'`` 또는 ``{'optional', 'speed', 'ability', 'option'}``."""
    extra = entry[2] if len(entry) > 2 else None
    if extra == 'optional':
        return {'optional': True}
    return extra if isinstance(extra, dict) else {}


def _action_speed(action):
    payload = action.get('payload') or {}
    for key in ('choice_speed', 'combo_speed'):
        if payload.get(key) is not None:
            return payload[key]
    return None


def _effect_choice(options):
    """카드 대신 효과(먼저 해결할 효과)나 선택지(예: 브레이크한다)를 고르는 항목인가."""
    return bool(options.get('ability') or options.get('option'))


def _entry_cards(tutorial, card_role):
    """항목의 카드 역할(여러 장을 한 번에 고르는 창이면 역할 목록)을 instance_id 목록으로."""
    roles = card_role if isinstance(card_role, (list, tuple)) else [card_role]
    instances = tutorial.get('instances') or {}
    return [instances.get(role) for role in roles]


def _scripted_options(action, options):
    """효과 id(ability)나 선택지 id(option, 여러 개면 목록)로 정한 답의 선택지 id 목록. 하나라도 창에 없으면 None."""
    key, wanted = ('ability_id', options['ability']) if options.get('ability') else ('id', options.get('option'))
    found = [
        next((option.get('id') for option in action.get('options') or [] if option.get(key) == value), None)
        for value in (wanted if isinstance(wanted, (list, tuple)) else [wanted])
    ]
    if None in found or (len(found) > 1 and len(found) > int(action.get('maximum') or 1)):
        return None
    return found


def _matches(tutorial, action, entry):
    action_type, card_role = entry[0], entry[1]
    if action.get('type') != action_type:
        return False
    options = _entry_options(entry)
    if options.get('speed') is not None and _action_speed(action) != options['speed']:
        return False
    if _effect_choice(options):
        return _scripted_options(action, options) is not None
    if card_role is None:
        return True
    cards = _entry_cards(tutorial, card_role)
    if action_type == 'submit_decision':
        # 선택 창(그랩 무효, 브레이크 보충 등)은 그 카드를 모두 고를 수 있어야 한다.
        offered = {option.get('id') for option in action.get('options') or []}
        return (len(cards) == 1 or len(cards) <= int(action.get('maximum') or 1)) and offered.issuperset(cards)
    return (action.get('payload') or {}).get('card_instance_id') == cards[0]


def _optional(entry):
    """``(행동, 역할, 'optional')``: 카드 효과에 따라 생길 수도 있는 행동. 없어도 단계는 끝난다."""
    return bool(_entry_options(entry).get('optional'))


def _scripted_choice(tutorial, role, action):
    """각본이 정한 선택 창의 답 목록(카드 instance_id나 효과 선택지 id). 정하지 않았으면 None."""
    if action.get('type') != 'submit_decision':
        return None
    index = _pending_entry(tutorial, role, action)
    if index is None:
        return None
    entry = _entries(tutorial, role)[index]
    options = _entry_options(entry)
    if _effect_choice(options):
        return _scripted_options(action, options)
    return _entry_cards(tutorial, entry[1]) if entry[1] else None


def _narrow(tutorial, role, action):
    """각본이 답을 정한 선택 창은 그 선택지만 남기고 건너뛸 수 없게 한다."""
    choice = _scripted_choice(tutorial, role, action)
    if choice is None:
        return action
    narrowed = dict(action)
    narrowed['options'] = [option for option in action.get('options') or [] if option.get('id') in choice]
    narrowed['minimum'] = narrowed['maximum'] = len(choice)
    return narrowed


def _pending_entry(tutorial, role, action):
    """현재 단계에서 아직 하지 않은 항목 중 이 행동이 맞는 것의 번호."""
    if tutorial.get('status') != 'running':
        return None
    done = set((tutorial.get('done') or {}).get(role) or [])
    for index, entry in enumerate(_entries(tutorial, role)):
        if index not in done and _matches(tutorial, action, entry):
            return index
    return None


def is_allowed(document, role, action, selections=None):
    """``selections``를 주면 각본이 답을 정한 선택 창에서 그 답만 받는다."""
    tutorial = tutorial_of(document)
    if tutorial is None:
        return True
    if action.get('type') == 'concede':
        return True
    if tutorial.get('status') != 'running':
        return False
    if action.get('type') in SYSTEM_ACTIONS:
        return True
    if _pending_entry(tutorial, role, action) is None:
        return False
    choice = _scripted_choice(tutorial, role, action)
    if choice is not None and selections is not None:
        return sorted((selections or {}).get('selected') or []) == sorted(choice)
    return True


def filter_actions(document, role, actions):
    tutorial = tutorial_of(document)
    if tutorial is None:
        return actions
    return [_narrow(tutorial, role, action) for action in actions if is_allowed(document, role, action)]


def offered_actions(document, role, actions):
    """화면에 보낼 행동: 허용한 행동과, 속도를 정한 카드의 다른 속도.

    실제 대전에서는 카드를 내면 쓸 수 있는 속도 중 하나를 골라야 한다. 튜토리얼에서도 그 선택을 직접 해 보도록
    다른 속도도 보여 주되 ``tutorial_speed``(골라야 할 속도)를 붙인다. 제출하면 ``is_allowed``가 거절한다.
    """
    allowed = filter_actions(document, role, actions)
    tutorial = tutorial_of(document)
    if tutorial is None or role != 'p1' or tutorial.get('status') != 'running':
        return allowed
    done = set((tutorial.get('done') or {}).get(role) or [])
    wanted = {}
    for index, entry in enumerate(_entries(tutorial, role)):
        speed = _entry_options(entry).get('speed')
        if index not in done and speed is not None:
            wanted[(entry[0], (tutorial.get('instances') or {}).get(entry[1]))] = speed
    allowed_ids = {action.get('action_id') for action in allowed}
    ready = {
        (action.get('type'), (action.get('payload') or {}).get('card_instance_id')) for action in allowed
    }
    offered = []
    narrowed = iter(allowed)
    for action in actions:
        key = (action.get('type'), (action.get('payload') or {}).get('card_instance_id'))
        if action.get('action_id') in allowed_ids:
            offered.append(next(narrowed))
        elif key in wanted and key in ready and _action_speed(action) is not None:
            offered.append({**action, 'tutorial_speed': wanted[key]})
    return offered


def _fail(tutorial, reason):
    tutorial['status'] = 'failed'
    tutorial['reason'] = reason
    logger.warning('튜토리얼 각본 실패 (%s, 단계 %s): %s', tutorial.get('lesson'), tutorial.get('step'), reason)


def _judged(events):
    return [((event.get('payload') or {}).get('result') or {}) for event in events if event.get('type') == 'battle_judged']


def _winner(events):
    for event in events:
        if event.get('type') == 'game_finished':
            return (event.get('payload') or {}).get('winner') or ''
    return None


def after_command(document, role, action, new_events):
    """명령 하나가 반영된 뒤 단계를 진행한다. ``document``를 직접 고친다."""
    tutorial = tutorial_of(document)
    if tutorial is None or tutorial.get('status') != 'running':
        return
    if action.get('type') == 'concede':
        tutorial['status'] = 'ended'
        tutorial['reason'] = f'{role} 기권'
        return
    if action.get('type') in SYSTEM_ACTIONS:
        return
    index = _pending_entry(tutorial, role, action)
    if index is None:
        _fail(tutorial, f'각본에 없는 행동: {role} {action.get("type")}')
        return
    done = tutorial.setdefault('done', {'p1': [], 'p2': []})
    done.setdefault(role, []).append(index)

    steps = tutorial.get('steps') or []
    step = steps[int(tutorial.get('step') or 0)]
    judged = _judged(new_events)
    winner = _winner(new_events)
    complete = all(
        index in (done.get(side) or [])
        for side in SIDES
        for index, entry in enumerate(_entries(tutorial, side))
        if not _optional(entry)
    )
    if not complete:
        if judged or winner is not None:
            _fail(tutorial, '단계가 끝나기 전에 배틀이 판정되었습니다.')
        return

    expect = step.get('expect') or {}
    if 'battle' in expect:
        results = [result.get('p1') for result in judged]
        if results != [expect['battle']]:
            _fail(tutorial, f'{step["id"]}: 판정 {results or "없음"}, 기대 {expect["battle"]}')
            return
    elif judged:
        _fail(tutorial, f'{step["id"]}: 기대하지 않은 판정 {[r.get("p1") for r in judged]}')
        return
    concede_finish = tutorial.get('finish') == 'concede'
    if expect.get('winner') and winner != expect['winner']:
        _fail(tutorial, f'{step["id"]}: 승자 {winner or "없음"}, 기대 {expect["winner"]}')
        return
    if winner is not None and not expect.get('winner'):
        _fail(tutorial, f'{step["id"]}: 각본보다 일찍 게임이 끝났습니다(승자 {winner}).')
        return

    tutorial['step'] = int(tutorial.get('step') or 0) + 1
    tutorial['done'] = {'p1': [], 'p2': []}
    if tutorial['step'] >= len(steps):
        if winner == 'p1' or (concede_finish and winner is None):
            # 'concede' 단원은 각본 상대가 곧 기권해 게임을 끝낸다(opponent_decision).
            tutorial['status'] = 'completed'
            tutorial['completed_at'] = timezone.now().isoformat()
        else:
            _fail(tutorial, '마지막 단계 뒤에도 게임이 끝나지 않았습니다.')


def apply_scene(document):
    """새로 시작한 단계에 장면이 있으면 보드를 그 장면으로 바꾼다. 명령 결과를 문서에 담은 뒤에 부른다.

    기록(events)은 이어서 쌓고 턴 번호도 이어 간다. 한 장면은 한 번만 쓴다.
    """
    tutorial = tutorial_of(document)
    if tutorial is None or tutorial.get('status') != 'running' or any((tutorial.get('done') or {}).values()):
        return
    steps = tutorial.get('steps') or []
    step = steps[int(tutorial.get('step') or 0)]
    scene = (tutorial.get('scenes') or {}).pop(step.get('id'), None)
    if scene is None:
        return
    previous = document.get('state') or {}
    before, engine = previous.get('engine') or {}, scene['engine']
    # 앞 장면이 겟까지 저절로 지나 새 턴을 막 시작했으면 그 턴을 장면이 대신한다.
    started = previous.get('phase') in ('lumen', 'ready')
    scene['turn'] = int(previous.get('turn') or 0) + (0 if started else 1)
    # 선택 창·명령 id가 앞 장면과 겹치지 않게 번호를 이어 간다.
    for key in ('command_count', 'random_counter', 'id_counter'):
        engine[key] = max(int(engine.get(key) or 0), int(before.get(key) or 0))
    document['state'] = scene


# --------------------------------------------------------------------------
# 각본 상대


def _engine_status(session):
    return (((session.document or {}).get('state') or {}).get('engine') or {}).get('status')


def opponent_decision(session, role):
    """각본 상대의 다음 행동. 할 것이 없으면 None(사람 차례).

    양쪽 모두 각본상 할 행동이 없는데 게임이 진행 중이면 엔진이 각본과 다른 곳에
    멈춘 것이므로 실패로 끝낸다.
    """
    from ..automatic_services import _session_engine

    document = session.document or {}
    tutorial = tutorial_of(document)
    if tutorial is None:
        return None
    if tutorial.get('status') == 'completed' and tutorial.get('finish') == 'concede':
        if _engine_status(session) != 'running':
            return None
        engine = _session_engine(session)
        concede = next((a for a in engine.legal_actions(role) if a.get('type') == 'concede'), None)
        return SimpleNamespace(action=concede, selections={}, score=0.0) if concede else None
    if tutorial.get('status') != 'running':
        return None
    engine = _session_engine(session)
    actions = [
        action for action in filter_actions(document, role, engine.legal_actions(role))
        if action.get('type') not in SYSTEM_ACTIONS
    ]
    if actions:
        return SimpleNamespace(action=actions[0], selections=default_selections(actions[0]), score=0.0)
    human = [
        action for action in filter_actions(document, 'p1', engine.legal_actions('p1'))
        if action.get('type') not in SYSTEM_ACTIONS
    ]
    if not human and _engine_status(session) == 'running':
        engine_step = (engine.engine_state or {}).get('step')
        fail_session(session, f'단계 {tutorial.get("step")}: 각본의 행동을 할 수 없는 상태입니다(엔진 {engine_step}).')
    return None


def default_selections(action):
    """선택 창 행동(submit_decision)은 필요한 만큼 앞에서부터 고른다. 다른 행동은 선택이 없다."""
    if action.get('type') != 'submit_decision':
        return {}
    options = action.get('options') or []
    count = max(1, int(action.get('minimum') or 1))
    return {'selected': [option.get('id') for option in options[:count]]}


def fail_session(session, reason):
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(pk=session.pk)
        document = copy.deepcopy(locked.document or {})
        tutorial = tutorial_of(document)
        if tutorial is None or tutorial.get('status') != 'running':
            return locked
        _fail(tutorial, reason)
        locked.document = document
        locked.version += 1
        locked.save(update_fields=['document', 'version', 'updated_at'])
        return locked


# --------------------------------------------------------------------------
# 점검 (check_tutorials)


# 'unbeatable' 단계에서 p1이 "막히지 않았다"고 볼 판정.
SAFE_RESULTS = frozenset({'hit', 'counter', 'guard', 'dodge'})


def _unbeatable_failures(document, engine, ruleset, seed):
    """상대가 손패의 어떤 카드를 레디해도 p1의 각본 카드가 지지 않는지 하나씩 돌려 본다.

    카드 카운팅 단원처럼 "상대는 이 기술을 막을 방법이 없다"고 가르치는 단계를 릴리스마다 지킨다.
    """
    from ..game.engine import AutomaticGameEngine

    failures = []
    for alternative in engine.legal_actions('p2'):
        if alternative.get('type') != 'ready_card':
            continue
        trial = AutomaticGameEngine(
            copy.deepcopy(engine.state), ruleset, events=copy.deepcopy(engine.events), seed=seed,
        )
        trial.submit_action('p2', alternative['action_id'], {}, command_id='tutorial-check-alt-p2')
        scripted = next((
            action for action in filter_actions(document, 'p1', trial.legal_actions('p1'))
            if action.get('type') == 'ready_card'
        ), None)
        name = (alternative.get('card') or {}).get('name') or alternative.get('label') or '?'
        if scripted is None:
            failures.append(f'{name}: 각본 카드를 낼 수 없음')
            continue
        before = len(trial.events)
        trial.submit_action('p1', scripted['action_id'], {}, command_id='tutorial-check-alt-p1')
        # 판정 전에 선택 창(예: 그랩 무효)이 열리면 고르지 않거나(선택 사항) 기본값으로 넘긴다.
        for attempt in range(6):
            if _judged(trial.events[before:]):
                break
            decision = next((
                (side, action) for side in SIDES for action in trial.legal_actions(side)
                if action.get('type') == 'submit_decision'
            ), None)
            if decision is None:
                break
            side, action = decision
            selections = {'selected': []} if not int(action.get('minimum') or 0) else default_selections(action)
            trial.submit_action(side, action['action_id'], selections, command_id=f'tutorial-check-alt-d{attempt}')
        results = [result.get('p1') for result in _judged(trial.events[before:])]
        if not results or results[0] not in SAFE_RESULTS:
            failures.append(f'{name}: {results[0] if results else "판정 없음"}')
    return failures


def simulate_lesson(lesson_id, release, *, max_commands=60):
    """각본대로 끝까지 진행해 본 결과. 메모리에서만 돌고 아무것도 저장하지 않는다.

    반환: ``{'status', 'reason', 'steps': [완료한 단계 id], 'results': [p1 판정]}``
    """
    from ..game.engine import AutomaticGameEngine

    lesson = _available_lesson(lesson_id, release)
    seed = f'tutorial-check:{release.content_hash}'
    document = tutorial_document(lesson, release, seed)
    tutorial = document['tutorial']
    ruleset = copy.deepcopy(release.snapshot or {})
    ruleset['version'] = release.version
    finished_steps = []
    checked = set()
    for index in range(max_commands):
        if tutorial['status'] != 'running':
            break
        engine = AutomaticGameEngine(
            document['state'], ruleset, events=document['events'], seed=seed,
        )
        if engine.engine_state.get('status') != 'running':
            _fail(tutorial, '각본이 끝나기 전에 게임이 끝났습니다.')
            break
        step_index = int(tutorial['step'])
        step = tutorial['steps'][step_index]
        if step.get('unbeatable') and step_index not in checked and not (tutorial.get('done') or {}).get('p2'):
            checked.add(step_index)
            failures = _unbeatable_failures(document, engine, ruleset, seed)
            if failures:
                _fail(tutorial, f'{step["id"]}: 상대가 막을 수 있는 카드가 있습니다 — {", ".join(failures)}')
                break
        chosen = None
        for role in ('p2', 'p1'):
            actions = [
                action for action in filter_actions(document, role, engine.legal_actions(role))
                if action.get('type') not in SYSTEM_ACTIONS
            ]
            if actions:
                chosen = (role, actions[0])
                break
        if chosen is None:
            _fail(tutorial, f'단계 {tutorial.get("step")}: 각본의 행동을 할 수 없는 상태입니다'
                            f'(엔진 {engine.engine_state.get("step")}).')
            break
        role, action = chosen
        before = len(engine.events)
        step_before = tutorial['step']
        engine.submit_action(
            role, action['action_id'], default_selections(action), command_id=f'tutorial-check-{index}',
        )
        after_command(document, role, action, engine.events[before:])
        document['state'], document['events'] = engine.state, engine.events
        apply_scene(document)
        if tutorial['step'] != step_before:
            finished_steps.append(tutorial['steps'][step_before]['id'])
    return {
        'status': tutorial['status'],
        'reason': tutorial.get('reason') or '',
        'steps': finished_steps,
        'results': [
            ((event.get('payload') or {}).get('result') or {}).get('p1')
            for event in document['events'] if event.get('type') == 'battle_judged'
        ],
    }


# --------------------------------------------------------------------------
# 화면에 보낼 정보 (envelope['tutorial'])


def _pick(text, language):
    if isinstance(text, dict):
        return text.get(language) or text.get(DEFAULT_LANGUAGE) or ''
    return str(text or '')


def _fp_text(value, language):
    """판정 결과 FP 표기: 숫자는 부호를 붙이고(+1, -6), 콤보·X 같은 글자는 그대로 번역한다."""
    text = str(value if value is not None else '').strip()
    if not text:
        return '0'
    if text.lstrip('+-').isdigit():
        number = int(text)
        return f'+{number}' if number > 0 else str(number)
    return game_term(text, language)


def _hand_limit(player):
    """캐릭터 체력 구간표로 본 손패 상한(엔진 _current_hand_limit의 기본값과 같다)."""
    table = {}
    for threshold, limit in (((player.get('character') or {}).get('hand_table')) or {}).items():
        try:
            table[int(threshold)] = int(limit)
        except (TypeError, ValueError):
            continue
    if not table:
        return None
    hp = int(player.get('hp') or 0)
    return next((table[threshold] for threshold in sorted(table) if hp <= threshold), table[max(table)])


def _card_values(tutorial, language, state=None):
    """자리 표시자 값 찾기 ``lookup(role, field)``. role은 카드 역할(A, B …)이나 p1/p2."""
    pinned = tutorial.get('cards') or {}
    players = (state or {}).get('players') or {}
    models = {
        card.id: card
        for card in Card.objects.prefetch_related('translations').filter(
            id__in=[data.get('card_id') for data in pinned.values() if data.get('card_id')],
        )
    }

    def values(role):
        data = pinned.get(role) or {}
        model = models.get(data.get('card_id'))
        guard = [game_term(label, language) for key, label in GUARD_POSITIONS if data.get(key) == '방어']
        defense = [
            f'{game_term(label, language)} {game_term(data[key], language)}'
            for key, label in GUARD_POSITIONS if data.get(key)
        ]
        result = {
            'name': translated_card_field(model, language, 'name') if model else (data.get('name') or role),
            'frame': '' if data.get('frame') is None else str(data.get('frame')),
            'damage': '' if data.get('damage') is None else str(data.get('damage')),
            'pos': game_term(data.get('pos') or '', language) if data.get('pos') else '',
            'body': game_term(data.get('body') or '', language) if data.get('body') else '',
            'special': game_term(data.get('special') or '', language) if data.get('special') else '',
            'guard': ' · '.join(guard),
            'defense': ' · '.join(defense),
        }
        for field, key in FP_FIELDS.items():
            result[field] = _fp_text(data.get(key), language)
        return result

    def player_value(side, field):
        player = players.get(side)
        if player is None:
            return None
        if field == 'hand':
            return str(len(((player.get('zones') or {}).get('hand')) or []))
        if field == 'limit':
            limit = _hand_limit(player)
            return None if limit is None else str(limit)
        if field in ('hp', 'fp'):
            return str(int(player.get(field) or 0))
        if field == 'bond':
            counter = (player.get('passive_state') or {}).get('hidden_bond')
            return str(int((counter if isinstance(counter, dict) else {}).get('count') or 0))
        if field == 'fp_lost':
            return str(max(0, -int(player.get('fp') or 0)))
        if field in ('hand_cards', 'list_cards'):
            # 실전에서는 시작 패 확인·공개 겟·배틀로 상대 손패를 안다. 튜토리얼은 글로 짚어 준다.
            zones = player.get('zones') or {}
            cards = list(zones.get(field.split('_')[0]) or [])
            if field == 'hand_cards':
                # 각본 상대는 먼저 레디하므로, 뒷면으로 레디한 카드도 "레디 전 손패"로 함께 센다.
                cards += [card for card in zones.get('battle') or [] if not card.get('face_up')]
            names = [lookup(roles.get(card.get('instance_id')), 'name') or card.get('name') or '?' for card in cards]
            return ' · '.join(names) if names else '-'
        return None

    cache = {}
    roles = {instance: role for role, instance in (tutorial.get('instances') or {}).items()}

    def lookup(role, field):
        if role in SIDES:
            return player_value(role, field)
        if role not in pinned:
            return None
        if role not in cache:
            cache[role] = values(role)
        return cache[role].get(field or 'name')

    return lookup


def _final_batchim(word):
    """마지막 글자의 받침 번호(0 = 없음). 판단할 수 없으면 None."""
    word = str(word or '').rstrip()
    if not word:
        return None
    last = word[-1]
    if '가' <= last <= '힣':
        return (ord(last) - 0xAC00) % 28
    return DIGIT_BATCHIM.get(last)


def _josa(word, written):
    batchim = _final_batchim(word)
    if batchim is None:
        return written
    with_batchim, without = JOSA_PAIRS[written]
    if with_batchim == '으로':  # ㄹ 받침 뒤에는 '로'
        return without if batchim in (0, 8) else with_batchim
    return with_batchim if batchim else without


def _number(value):
    text = str(value or '').strip()
    return int(text) if text.lstrip('+-').isdigit() else None


def _render(text, lookup, language=DEFAULT_LANGUAGE):
    def replace(match):
        value = lookup(match.group(1), match.group(2))
        if value is not None and match.group(3):
            left = _number(value)
            right = _number(lookup(match.group(3), match.group(4)))
            value = None if left is None or right is None else str(left - right)
        if value is None:
            return match.group(0)
        josa = match.group(5) or ''
        if josa and language == 'ko':
            josa = _josa(value, josa)
        return value + josa
    return PLACEHOLDER.sub(replace, text)


def _card_ref(state, instance_id, viewer):
    for side, player in ((state or {}).get('players') or {}).items():
        for zone, cards in (player.get('zones') or {}).items():
            for index, card in enumerate(cards):
                if card.get('instance_id') == instance_id:
                    ref = {'owner': side, 'zone': zone, 'index': index}
                    # 보이는 카드에만 instance_id를 붙인다(CardRef 규칙과 같다).
                    if side == viewer or card.get('face_up'):
                        ref['instance_id'] = instance_id
                    return ref
    return None


def _focus(tutorial, focus, state, viewer):
    if not focus:
        return None
    focus = dict(focus)
    if focus.get('kind') in ('card', 'anatomy'):
        role = focus.pop('card', None)
        instance = (tutorial.get('instances') or {}).get(role)
        ref = _card_ref(state, instance, viewer) if instance else None
        if ref is None or (focus['kind'] == 'anatomy' and 'instance_id' not in ref):
            # 보이지 않는 카드는 비출 수 없다. 그때는 글만 보여 준다.
            return None
        focus['card'] = ref
        if focus['kind'] == 'anatomy':
            if focus.get('part') not in ANATOMY_PARTS:
                focus['part'] = 'name'
            # 예전·신규 카드 디자인은 속도·위치·손발 자리가 다르다(lessons.CLASSIC_DESIGN_SETS).
            focus['design'] = card_design(((tutorial.get('cards') or {}).get(role) or {}).get('code'))
    return focus


def _next_lesson(tutorial, language):
    lesson = get_lesson(tutorial.get('next'))
    if lesson is None:
        return None
    return {'lesson': lesson['id'], 'title': _pick(lesson.get('title'), language)}


def tutorial_view(document, role, language=DEFAULT_LANGUAGE):
    """p1 화면의 튜토리얼 안내. 튜토리얼이 아니거나 p1이 아니면 None."""
    tutorial = tutorial_of(document)
    if tutorial is None or role != 'p1':
        return None
    language = normalize_language(language)
    steps = tutorial.get('steps') or []
    status = tutorial.get('status') or 'running'
    index = min(int(tutorial.get('step') or 0), len(steps))
    if status == 'running' and index < len(steps):
        step_id = steps[index].get('id')
        messages = steps[index].get('messages') or []
    elif status == 'completed':
        step_id = 'completed'
        messages = tutorial.get('completed') or []
    elif status == 'failed':
        step_id = 'failed'
        messages = [FAILED_MESSAGE]
    else:
        step_id = status
        messages = []
    state = (document or {}).get('state') or {}
    lookup = _card_values(tutorial, language, state)
    view = {
        'lesson': tutorial.get('lesson'),
        'title': _pick(tutorial.get('title'), language),
        'status': status,
        'step': index,
        'steps': len(steps),
        'step_id': step_id,
        'messages': [
            {
                'text': _render(_pick(message.get('text'), language), lookup, language),
                'focus': _focus(tutorial, message.get('focus'), state, role),
            }
            for message in messages
        ],
    }
    next_lesson = _next_lesson(tutorial, language)
    if next_lesson:
        view['next'] = next_lesson
    return view
