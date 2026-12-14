"""훈련장: 한 사람이 양쪽 카드를 모두 조작해 자동 판정을 시험하는 대전(docs/PLAY_PROTOCOL.md "훈련장").

흐름
1. ``start_practice_session``: 내 덱·상대 덱으로 수동 모드 세션을 만든다. 양쪽 자리 모두 만든 계정이고
   덱 준비 단계는 건너뛴다(기본 배치로 시작). 훈련장 자리는 모든 카드를 공개로 본다.
2. 배치(stage ``arrange``): 수동 모드의 카드 이동(``move_card``)·HP/FP 조정으로 양쪽 카드의 영역을 정한다.
   수동 행동은 원래 어느 자리에서든 양쪽 카드를 옮길 수 있다.
3. ``start_practice_battle``: 양쪽 배틀 존에 기술이 1장씩 있으면 같은 세션을 자동 모드로 바꿔
   배틀 페이즈부터 판정한다(``initialize_automatic_scenario_document``).
4. 판정 중(stage ``battle``): 한 자리의 화면이 양쪽 행동을 모두 받는다(``merge_practice_observation``).
   상대 쪽 행동은 ``seat``가 상대이고, 명령에 ``act_as``로 그 자리를 적어 보낸다.
5. ``return_to_arrangement``: 지금 상태(또는 판정 직전 배치)로 수동 배치에 돌아간다.
"""

import copy

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import LumenSimulatorSession

PRACTICE_SIDES = ('p1', 'p2')
STAGE_ARRANGE = 'arrange'
STAGE_BATTLE = 'battle'
TECHNIQUE_LABELS = ('공격', '수비', '특수')
# 대전 전체에 대한 행동은 조작하는 자리의 것만 보낸다(상대 자리로 기권·일시 정지하지 않는다).
SEAT_ONLY_ACTIONS = frozenset({
    'concede', 'pause_clock', 'resume_clock', 'request_rewind', 'answer_rewind',
})


def practice_enabled(document):
    return bool(((document or {}).get('practice') or {}).get('enabled'))


def is_practice_session(session):
    return practice_enabled(getattr(session, 'document', None))


def _other(side):
    return 'p2' if side == 'p1' else 'p1'


def _user_id(user):
    return user.id if user is not None and getattr(user, 'is_authenticated', False) else None


# ---------------------------------------------------------------------------
# 만들기


def start_practice_session(user, *, player1_deck_id, player2_deck_id):
    """훈련장 세션을 만든다. 오류는 ValueError(PermissionError: 덱 권한)로 알린다."""
    from deck.game_validation import unreleased_card_message, unreleased_cards

    from .automatic_services import automatic_mode_release
    from .play_start import start_session

    release = automatic_mode_release()
    if not release:
        raise ValueError('검증된 카드 규칙 릴리스가 없어 훈련장을 열 수 없습니다.')
    session = start_session(
        user,
        player1_deck_id=player1_deck_id,
        player2_deck_id=player2_deck_id,
        mode=LumenSimulatorSession.MODE_MANUAL,
        opponent='human',
        player2_user=user,
    )
    from deck.models import Deck

    for deck_id in (player1_deck_id, player2_deck_id):
        deck = Deck.objects.get(pk=int(deck_id))
        missing = unreleased_cards(deck, release.snapshot)
        if missing:
            session.delete()
            raise ValueError(unreleased_card_message(missing))
    document = copy.deepcopy(session.document or {})
    _skip_preparation(session, document)
    document['practice'] = {
        'enabled': True,
        'stage': STAGE_ARRANGE,
        'created_by_id': _user_id(user),
        'created_at': timezone.now().isoformat(),
        'arrangement': None,
    }
    owner = _user_id(user)
    if owner:
        document['seat_users'] = {'p1': owner, 'p2': owner}
    session.document = document
    session.ruleset_release = release
    session.save(update_fields=['document', 'ruleset_release', 'updated_at'])
    return session


def _skip_preparation(session, document):
    """덱 준비(사이드·시작 손패 고르기)를 기본 배치로 확정한다. 훈련장은 배치를 직접 정한다."""
    preparation = document.get('preparation')
    if not preparation or preparation.get('status') != 'editing':
        return
    from .preparation_services import state_from_preparation

    updated = copy.deepcopy(preparation)
    for player in updated['players'].values():
        player['ready'] = True
    updated['status'] = 'playing'
    updated['version'] = int(updated.get('version') or 1) + 1
    state = state_from_preparation(updated, {'p1': session.player1_name, 'p2': session.player2_name})
    document.update(initial_state=copy.deepcopy(state), state=state, events=[], preparation=updated)


# ---------------------------------------------------------------------------
# 화면에 보내는 훈련장 정보


def battle_candidates(state, side):
    """배틀 존에서 판정에 쓸 기술(세트 카드가 아닌 공격·수비·특수 기술)."""
    zones = (((state or {}).get('players') or {}).get(side) or {}).get('zones') or {}
    return [
        card for card in zones.get('battle') or []
        if not card.get('attached_to')
        and any(label in str(card.get('type') or '') for label in TECHNIQUE_LABELS)
    ]


def start_issues(state):
    """자동 판정을 시작할 수 없는 이유(비어 있으면 시작할 수 있다)."""
    issues = []
    for side in PRACTICE_SIDES:
        count = len(battle_candidates(state, side))
        if count != 1:
            issues.append(
                f'{side.upper()} 배틀 존에 기술이 1장 있어야 합니다(지금 {count}장).'
            )
    return issues


def practice_view(session, document, role):
    """envelope의 ``practice`` 필드(필드 추가). 훈련장 자리에만 보낸다."""
    practice = (document or {}).get('practice') or {}
    if not practice.get('enabled') or role not in PRACTICE_SIDES:
        return None
    stage = STAGE_BATTLE if session.mode == LumenSimulatorSession.MODE_AUTOMATIC else STAGE_ARRANGE
    issues = start_issues((document or {}).get('state')) if stage == STAGE_ARRANGE else []
    return {
        'enabled': True,
        'stage': stage,
        'can_start': stage == STAGE_ARRANGE and not issues,
        'start_issues': issues,
        'has_arrangement': bool(practice.get('arrangement')),
    }


def merge_practice_observation(session, observation, role):
    """훈련장: 상대 자리의 행동과 상대가 고르는 선택을 이 자리의 observation에 합친다.

    행동마다 ``seat``(그 행동을 낼 자리)를 붙인다. 같은 행동이 양쪽에 있어 action_id가 겹칠 수
    있으므로 클라이언트는 seat와 action_id를 함께 쓴다.
    """
    from .automatic_services import automatic_observation

    other = _other(role)
    other_observation = automatic_observation(session, other, include_state=False)
    actions = [{**action, 'seat': role} for action in observation.get('legal_actions') or []]
    actions += [
        {**action, 'seat': other}
        for action in (other_observation or {}).get('legal_actions') or []
        if action.get('type') not in SEAT_ONLY_ACTIONS
    ]
    observation['legal_actions'] = actions
    decision = observation.get('pending_decision') or {}
    if decision.get('owner') == other:
        observation['pending_decision'] = (other_observation or {}).get('pending_decision')
    return observation


def command_role(session, seat, body):
    """훈련장 명령은 ``act_as``로 다른 자리의 행동을 낼 수 있다."""
    act_as = str((body or {}).get('act_as') or '')
    if act_as in PRACTICE_SIDES and act_as != seat and is_practice_session(session):
        return act_as
    return seat


# ---------------------------------------------------------------------------
# 판정 시작 · 배치로 돌아가기


def _require_practice_player(session, seat, token):
    from .simulator_services import role_for_token, simulator_session_is_expired

    if not is_practice_session(session) or simulator_session_is_expired(session):
        raise PermissionDenied()
    if role_for_token(session, seat, token) not in PRACTICE_SIDES:
        raise PermissionDenied()


def _total_events(document):
    from .simulator_services import _archived_event_count

    return _archived_event_count(document) + len(document.get('events') or [])


def _manual_state(state):
    from .simulator_services import _initial_counter_revisions, _initial_turn_changes

    value = copy.deepcopy(state or {})
    value.setdefault('turn_changes', _initial_turn_changes())
    value.setdefault('counter_revisions', _initial_counter_revisions())
    value.pop('engine', None)
    value.pop('random_seed', None)
    value['timer'] = {'started_at': None, 'duration_seconds': 10}
    value['status'] = {side: {'requested': False, 'done': False} for side in PRACTICE_SIDES}
    return value


KEPT_DOCUMENT_KEYS = ('practice', 'seat_users', 'preparation', 'match')


def start_practice_battle(session, seat, token, *, priority_player='p1'):
    """지금 배치로 배틀 페이즈 자동 판정을 시작한다(같은 세션을 자동 모드로 바꾼다)."""
    from .automatic_services import initialize_automatic_scenario_document

    if priority_player not in PRACTICE_SIDES:
        raise ValueError('우선권 플레이어가 올바르지 않습니다.')
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().select_related('ruleset_release').get(pk=session.pk)
        _require_practice_player(locked, seat, token)
        if locked.mode != LumenSimulatorSession.MODE_MANUAL:
            raise ValueError('이미 자동 판정 중입니다. 배치로 돌아간 뒤 다시 시작해주세요.')
        if not locked.ruleset_release_id:
            raise ValueError('훈련장에 고정된 규칙 릴리스가 없습니다.')
        document = copy.deepcopy(locked.document or {})
        state = copy.deepcopy(document.get('state') or {})
        issues = start_issues(state)
        if issues:
            raise ValueError(' '.join(issues))
        arrangement = _manual_state(state)
        initialized = initialize_automatic_scenario_document(
            state, locked.ruleset_release,
            seed=f'practice:{locked.view_token}:{locked.version}',
            phase='battle', priority_player=priority_player,
            # 되감기 대신 "판정 전 배치로"를 쓴다. 되감기는 상대 자리의 동의가 필요해 한 사람이 쓰기 번거롭다.
            settings={'rewind_enabled': False},
        )
        initialized['archived_event_count'] = _total_events(document)
        for key in KEPT_DOCUMENT_KEYS:
            if key in document:
                initialized[key] = document[key]
        practice = initialized.setdefault('practice', {'enabled': True})
        practice.update(stage=STAGE_BATTLE, arrangement=arrangement, priority_player=priority_player)
        locked.document = initialized
        locked.mode = LumenSimulatorSession.MODE_AUTOMATIC
        locked.automation_failure = {}
        locked.version += 1
        from .simulator_services import simulator_session_expires_at

        locked.expires_at = simulator_session_expires_at()
        locked.save(update_fields=['document', 'mode', 'automation_failure', 'version', 'expires_at', 'updated_at'])
        return locked


def return_to_arrangement(session, seat, token, *, restore=False):
    """수동 배치로 돌아간다. ``restore``면 판정을 시작하기 직전 배치로, 아니면 지금 상태 그대로."""
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(pk=session.pk)
        _require_practice_player(locked, seat, token)
        document = copy.deepcopy(locked.document or {})
        practice = document.get('practice') or {}
        if restore:
            if not practice.get('arrangement'):
                raise ValueError('되돌아갈 판정 전 배치가 없습니다.')
            state = copy.deepcopy(practice['arrangement'])
        elif locked.mode == LumenSimulatorSession.MODE_MANUAL:
            raise ValueError('이미 배치 중입니다.')
        else:
            state = _manual_state(document.get('state'))
        result = {
            'initial_state': copy.deepcopy(state),
            'state': state,
            'events': [],
            'archived_event_count': _total_events(document),
        }
        for key in KEPT_DOCUMENT_KEYS:
            if key in document:
                result[key] = document[key]
        result['practice'] = {**practice, 'stage': STAGE_ARRANGE}
        locked.document = result
        locked.mode = LumenSimulatorSession.MODE_MANUAL
        locked.automation_failure = {}
        locked.version += 1
        from .simulator_services import simulator_session_expires_at

        locked.expires_at = simulator_session_expires_at()
        locked.save(update_fields=['document', 'mode', 'automation_failure', 'version', 'expires_at', 'updated_at'])
        return locked
