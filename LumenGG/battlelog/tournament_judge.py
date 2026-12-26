"""온라인 대회 운영자(저지) 조치: 대회 매치 시뮬레이터 세션에 운영자가 개입한다.

- 되돌리기: 자동 모드 게임을 N턴 전(그 턴 시작 시점)으로 되돌린다. 대회 세션은 턴이 바뀔 때마다
  상태를 남겨 둔다(``record_turn_snapshot``, 최근 ``TURN_SNAPSHOT_LIMIT``턴).
- 결과 지정: 현재 게임을 승리·무승부·쌍방 패배로 끝낸다. 매치 결과(점수)는 대회 화면의 결과 입력을 쓴다.
- 수동 모드 전환: 자동 판정을 멈추고 두 플레이어가 보드를 직접 조작한다. 다음 게임은 다시 자동 모드로 시작한다.
- 보드 편집: 카드 이동, 체력·FP·상태 수정, 카드·토큰 생성. 자동 모드에서는 효과를 일으키지 않고 상태만 바꾼다.
- 서든 데스 시작, 양쪽 미레디 제한시간(대회 플로어룰 5.2) 시작.

모든 조치는 대전 기록에 ``judge_action`` 이벤트로 남고 ``document['judge_log']``에 운영자와 함께 남는다.
"""

import copy
import uuid
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from .models import LumenSimulatorSession

TURN_SNAPSHOT_LIMIT = 8
JUDGE_LOG_LIMIT = 200
ZONES = ('character', 'passive', 'battle', 'list', 'hand', 'side', 'break', 'lumen', 'ultimate')
ZONE_NAMES = {
    'character': '캐릭터 존', 'passive': '패시브 존', 'battle': '배틀 존', 'list': '리스트',
    'hand': '패', 'side': '사이드 덱', 'break': '브레이크 존', 'lumen': '루멘 존', 'ultimate': '얼티밋 존',
}
# 이 사유로 끝난 게임은 대회 결과를 자동으로 넣지 않는다(쌍방 패배는 운영자가 매치 결과를 정한다).
DOUBLE_LOSS_REASONS = {'ready_delay_double_loss', 'judge_double_loss'}
GAME_RESULTS = {
    'p1': ('p1', 'judge_win'),
    'p2': ('p2', 'judge_win'),
    'draw': (None, 'judge_draw'),
    'double_loss': (None, 'judge_double_loss'),
}


class JudgeError(ValueError):
    """운영자 조치를 할 수 없을 때. 메시지는 화면에 그대로 보인다."""


def tournament_match_for(session):
    from tournament.models import TournamentMatch

    return (
        TournamentMatch.objects.select_related('round', 'round__tournament', 'player1', 'player2')
        .filter(simulator_session_id=session.pk).first()
    )


def can_judge(user, session):
    from .services import is_tournament_operator

    match = tournament_match_for(session)
    return bool(match and is_tournament_operator(user, match.round.tournament))


# ---------------------------------------------------------------------------
# 턴 시작 상태 기록(자동 모드 명령마다 automatic_services에서 부른다)

def record_turn_snapshot(document, state, event_count):
    """대회 세션에서 새 턴(또는 서든 데스)이 시작됐으면 그 상태를 남긴다."""
    if not document.get('tournament') or not isinstance(state, dict):
        return
    engine = state.get('engine') or {}
    if engine.get('status') != 'running':
        return
    turn = int(state.get('turn') or 1)
    sudden = bool(engine.get('sudden_death'))
    game_number = int((document.get('preparation') or {}).get('game_number') or 1)
    snapshots = list(document.get('turn_snapshots') or [])
    if snapshots:
        last = snapshots[-1]
        if (last.get('game_number'), last.get('turn'), last.get('sudden_death')) == (game_number, turn, sudden):
            return
    snapshots.append({
        'game_number': game_number, 'turn': turn, 'sudden_death': sudden,
        'event_count': int(event_count), 'state': copy.deepcopy(state),
        'at': timezone.now().isoformat(),
    })
    document['turn_snapshots'] = snapshots[-TURN_SNAPSHOT_LIMIT:]


def _game_snapshots(document):
    game_number = int((document.get('preparation') or {}).get('game_number') or 1)
    return [
        (index, snapshot) for index, snapshot in enumerate(document.get('turn_snapshots') or [])
        if snapshot.get('game_number') == game_number
    ]


def rewind_choices(document):
    """되돌릴 수 있는 턴 시작 목록(최근 것부터). ``turns_back`` 0은 이번 턴 시작, 1은 한 턴 전."""
    snapshots = _game_snapshots(document)
    return [
        {'turns_back': back, 'turn': snapshot['turn'], 'sudden_death': bool(snapshot.get('sudden_death')), 'at': snapshot.get('at')}
        for back, (_, snapshot) in enumerate(reversed(snapshots))
    ]


# ---------------------------------------------------------------------------
# 조치 실행

def perform_judge_action(session, user, action, data):
    """운영자 조치를 실행하고 바뀐 세션을 돌려준다. 호출한 쪽이 화면에 알린다."""
    if not can_judge(user, session):
        raise PermissionDenied()
    handler = ACTIONS.get(action)
    if handler is None:
        raise JudgeError('알 수 없는 운영자 조치입니다.')
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().select_related('ruleset_release').get(pk=session.pk)
        document = copy.deepcopy(locked.document or {})
        if (document.get('preparation') or {}).get('status') == 'editing' and action not in {'manual_mode'}:
            raise JudgeError('게임 준비 중에는 사용할 수 없습니다. 양쪽이 준비를 마친 뒤 사용해주세요.')
        mode = locked.mode
        from .play_match import match_view

        from .game.engine import EngineError

        was_over = bool((match_view(document) or {}).get('over'))
        try:
            summary = handler(locked, document, data or {})
        except EngineError as exc:
            raise JudgeError(str(exc)) from None
        document.setdefault('judge_log', []).append({
            'at': timezone.now().isoformat(), 'user_id': user.id, 'user': user.nickname,
            'action': action, 'summary': summary, 'mode': mode,
        })
        document['judge_log'] = document['judge_log'][-JUDGE_LOG_LIMIT:]
        locked.document = document
        locked.version += 1
        locked.expires_at = max(locked.expires_at or timezone.now(), timezone.now() + timedelta(hours=1))
        locked.save(update_fields=['document', 'mode', 'version', 'expires_at', 'updated_at'])
    if was_over:
        # 끝났던 매치를 되돌리기로 다시 열었으면 자동으로 넣었던 대회 결과를 비운다.
        from .tournament_online import reopen_tournament_match

        reopen_tournament_match(locked)
    return locked


def _is_automatic(session):
    return session.mode == LumenSimulatorSession.MODE_AUTOMATIC


def _engine(session, document):
    from .automatic_services import _ruleset
    from .game.engine import AutomaticGameEngine

    return AutomaticGameEngine(
        document.get('state') or {}, _ruleset(session), version=session.version,
        now=timezone.now(), events=document.get('events') or [], seed=f'session:{session.id}',
    )


def _store_engine(document, engine, text):
    from .automatic_services import _compact_automatic_events
    from .simulator_services import _archived_event_count

    engine.emit('judge_action', 'system', {'text': text})
    document['state'] = engine.state
    document['events'] = engine.events
    # 서든 데스 시작처럼 조치로 새 턴이 시작됐으면 그 시점도 되돌릴 수 있게 남긴다.
    record_turn_snapshot(document, engine.state, _archived_event_count(document) + len(engine.events))
    _compact_automatic_events(document)


def _manual_events(document, items, text):
    """수동 모드: 이벤트를 적용하고 덧붙인다. ``items``는 (event_type, actor, payload) 목록."""
    from .simulator_services import _apply_event, _compact_document_events, _make_event

    state = copy.deepcopy(document['state'])
    events = list(document.get('events') or [])
    for event_type, actor, payload in [*items, ('judge_action', 'system', {'text': text})]:
        event = _make_event(event_type, actor, payload)
        _apply_event(state, event)
        events.append(event)
    document['state'] = state
    document['events'] = events
    document.update(_compact_document_events(document))


def _side(data, key='side'):
    side = str(data.get(key) or '')
    if side not in ('p1', 'p2'):
        raise JudgeError('플레이어를 선택해주세요.')
    return side


def _int(data, key, *, label, minimum=-100000, maximum=100000):
    try:
        value = int(str(data.get(key)).strip())
    except (TypeError, ValueError):
        raise JudgeError(f'{label}을(를) 숫자로 입력해주세요.') from None
    if not minimum <= value <= maximum:
        raise JudgeError(f'{label}이(가) 허용 범위를 벗어났습니다.')
    return value


def _name(document, side):
    return ((document.get('state') or {}).get('players') or {}).get(side, {}).get('name') or side.upper()


def _running_engine(session, document):
    engine = _engine(session, document)
    if engine.engine_state.get('status') != 'running':
        raise JudgeError('진행 중인 게임이 아닙니다.')
    return engine


def _rewind(session, document, data):
    from .simulator_services import _archived_event_count

    if not _is_automatic(session):
        raise JudgeError('턴 되돌리기는 자동 모드 게임에서만 사용할 수 있습니다. 수동 모드에서는 플레이어가 되돌리기를 사용합니다.')
    turns_back = _int(data, 'turns', label='되돌릴 턴 수', minimum=0, maximum=TURN_SNAPSHOT_LIMIT)
    state = document.get('state') or {}
    snapshots = list(document.get('turn_snapshots') or [])
    candidates = _game_snapshots(document)
    if turns_back >= len(candidates):
        raise JudgeError(f'{turns_back}턴 전 기록이 없습니다. 이번 게임의 최근 {TURN_SNAPSHOT_LIMIT}턴까지만 되돌릴 수 있습니다.')
    index = candidates[len(candidates) - 1 - turns_back][0]
    snapshot = snapshots[index]
    restored = copy.deepcopy(snapshot['state'])
    restored_engine = restored.setdefault('engine', {})
    restored_engine.update(clock=None, rewind_request=None)
    restored_engine['command_count'] = int((state.get('engine') or {}).get('command_count') or 0)
    events = list(document.get('events') or [])
    keep = int(snapshot.get('event_count') or 0) - _archived_event_count(document)
    if 0 <= keep <= len(events):
        events = events[:keep]
    document['state'] = restored
    document['events'] = events
    document['turn_snapshots'] = snapshots[:index + 1]
    document['command_history'] = []
    engine = _engine(session, document)
    label = f'서든 데스 {snapshot["turn"]}턴' if snapshot.get('sudden_death') else f'{snapshot["turn"]}턴'
    text = f'운영자가 게임을 {label} 시작 시점으로 되돌렸습니다.'
    _store_engine(document, engine, text)
    return text


def _game_result(session, document, data):
    result = str(data.get('result') or '')
    if result not in GAME_RESULTS:
        raise JudgeError('게임 결과를 선택해주세요.')
    winner, reason = GAME_RESULTS[result]
    label = {
        'p1': f'{_name(document, "p1")} 승리', 'p2': f'{_name(document, "p2")} 승리',
        'draw': '무승부', 'double_loss': '쌍방 패배',
    }[result]
    text = f'운영자가 이번 게임 결과를 {label}(으)로 정했습니다.'
    if _is_automatic(session):
        engine = _running_engine(session, document)
        engine.judge_finish(winner, reason)
        _store_engine(document, engine, text)
    else:
        from .play_match import game_finished

        if game_finished(document.get('state')):
            raise JudgeError('이미 끝난 게임입니다.')
        _manual_events(document, [('judge_result', 'system', {'winner': winner, 'reason': reason})], text)
    return text


def _manual_mode(session, document, data):
    from .simulator_services import _archived_event_count, _make_event

    if not _is_automatic(session):
        raise JudgeError('이미 수동 모드입니다.')
    from .sudden_death import is_setup

    if is_setup(document):
        raise JudgeError('서든 데스 준비 중에는 바꿀 수 없습니다. 양쪽이 준비를 마친 뒤 사용해주세요.')
    state = copy.deepcopy(document.get('state') or {})
    if (state.get('engine') or {}).get('status') == 'finished':
        raise JudgeError('끝난 게임은 수동 모드로 바꿀 수 없습니다.')
    state.pop('engine', None)
    state.pop('random_seed', None)
    state['timer'] = {'started_at': None, 'duration_seconds': 10}
    state['status'] = {side: {'requested': False, 'done': False} for side in ('p1', 'p2')}
    # 자동 모드 이벤트는 수동 모드에서 다시 적용할 수 없다. 보관한 것으로 세고(순번은 이어진다) 비운다.
    document['archived_event_count'] = _archived_event_count(document) + len(document.get('events') or [])
    text = '운영자가 이 게임을 수동 모드로 바꿨습니다. 두 플레이어가 보드를 직접 조작합니다.'
    document['initial_state'] = copy.deepcopy(state)
    document['state'] = state
    document['events'] = [_make_event('judge_action', 'system', {'text': text})]
    document['judge_manual'] = True
    document.pop('turn_snapshots', None)
    document.pop('command_history', None)
    session.mode = LumenSimulatorSession.MODE_MANUAL
    return text


def _find_card(state, instance_id):
    for side, player in (state.get('players') or {}).items():
        for zone, cards in (player.get('zones') or {}).items():
            for card in cards:
                if card.get('instance_id') == instance_id:
                    return side, zone, card
    return None, None, None


def _move_card(session, document, data):
    instance_id = str(data.get('card') or '').strip()
    to_zone = str(data.get('zone') or '')
    if to_zone not in ZONES or to_zone == 'character':
        raise JudgeError('옮길 존을 선택해주세요.')
    owner, from_zone, card = _find_card(document.get('state') or {}, instance_id)
    if card is None:
        raise JudgeError('카드를 찾을 수 없습니다.')
    to_player = str(data.get('to_side') or '') or owner
    if to_player not in ('p1', 'p2'):
        raise JudgeError('플레이어를 선택해주세요.')
    face = str(data.get('face') or '')
    label = card.get('name') or card.get('code') or '카드'
    text = f'운영자가 {label}을(를) {_name(document, to_player)}의 {ZONE_NAMES[to_zone]}(으)로 옮겼습니다.'
    if _is_automatic(session):
        engine = _running_engine(session, document)
        moved = engine.move_card(
            instance_id, to_zone, to_player=to_player, reason='judge',
            allow_special_destination=True, defer_triggers=True, trigger_queue=[],
            _skip_effect_checks=True, face_up={'up': True, 'down': False}.get(face),
        )
        if moved is None and _find_card(engine.state, instance_id)[1] == from_zone:
            raise JudgeError('이 카드는 그 존으로 옮길 수 없습니다(특성 카드 등).')
        _store_engine(document, engine, text)
    else:
        items = [('move_card', owner, {'card_instance_id': instance_id, 'to_zone': to_zone, 'to_player': to_player})]
        if face in ('up', 'down'):
            items.append(('set_visibility', owner, {'card_instance_id': instance_id, 'face_up': face == 'up'}))
        try:
            _manual_events(document, items, text)
        except ValueError as exc:
            raise JudgeError(str(exc)) from None
    return text


def _set_player(session, document, data):
    side = _side(data)
    player = document['state']['players'][side]
    changes = []
    values = {}
    for key, label, limit in (('hp', '체력', 50000), ('fp', 'FP', 100)):
        if str(data.get(key) or '').strip() == '':
            continue
        values[key] = _int(data, key, label=label, minimum=-limit, maximum=limit)
        changes.append(f'{label} {player.get(key)} → {values[key]}')
    if not values:
        raise JudgeError('바꿀 체력이나 FP를 입력해주세요.')
    text = f'운영자가 {_name(document, side)}의 ' + ', '.join(changes) + '(으)로 바꿨습니다.'
    if _is_automatic(session):
        engine = _running_engine(session, document)
        engine.state['players'][side].update(values)
        _store_engine(document, engine, text)
    else:
        items = [
            (key, side, {'target': side, 'amount': value - int(player.get(key) or 0)})
            for key, value in values.items() if value != int(player.get(key) or 0)
        ]
        _manual_events(document, items, text)
    return text


def _parse_value(raw):
    raw = str(raw).strip()
    if raw.lower() in ('true', 'on', '켜짐', '1'):
        return True
    if raw.lower() in ('false', 'off', '꺼짐', '0'):
        return False
    try:
        return int(raw)
    except ValueError:
        return raw[:80]


def _set_state(session, document, data):
    side = _side(data)
    key = str(data.get('key') or '').strip()[:80]
    if not key:
        raise JudgeError('상태 키를 입력해주세요.')
    count_raw = str(data.get('count') or '').strip()
    value_raw = str(data.get('value') or '').strip()
    remove = bool(data.get('remove'))
    if not remove and not count_raw and not value_raw:
        raise JudgeError('개수나 값을 입력해주세요.')
    player = document['state']['players'][side]
    current = dict((player.get('passive_state') or {}).get(key) or {})
    label = current.get('label') or key
    if remove:
        text = f'운영자가 {_name(document, side)}의 상태 「{label}」을(를) 지웠습니다.'
    else:
        if count_raw:
            current['count'] = _int(data, 'count', label='개수', minimum=0, maximum=999)
        if value_raw:
            current['value'] = _parse_value(value_raw)
        current.setdefault('label', label)
        shown = ', '.join(f'{k}={current[k]}' for k in ('count', 'value') if k in current)
        text = f'운영자가 {_name(document, side)}의 상태 「{label}」을(를) {shown}(으)로 바꿨습니다.'
    if _is_automatic(session):
        engine = _running_engine(session, document)
        passive_state = engine.state['players'][side].setdefault('passive_state', {})
        if remove:
            passive_state.pop(key, None)
        else:
            passive_state[key] = current
        _store_engine(document, engine, text)
    else:
        if remove:
            raise JudgeError('수동 모드에서는 상태를 지울 수 없습니다. 값을 꺼짐(false)이나 0으로 바꿔주세요.')
        # 수동 모드의 패시브 이벤트는 특성에 따라 쓸 수 있는 키만 받으므로, 운영자 조치 이벤트에 값을 실어 적용한다.
        _manual_passive(document, side, key, current, text)
    return text


def _manual_passive(document, side, key, entry, text):
    from .simulator_services import _apply_event, _make_event

    # 수동 모드 상태는 이벤트로만 바뀌어야 되돌리기·재생이 맞는다.
    event = _make_event('judge_action', 'system', {'text': text, 'passive': {'target': side, 'key': key, 'state': entry}})
    state = copy.deepcopy(document['state'])
    _apply_event(state, event)
    document['state'] = state
    document['events'] = [*(document.get('events') or []), event]


def _create_card(session, document, data):
    from card.models import Card

    side = _side(data)
    zone = str(data.get('zone') or 'lumen')
    if zone not in ZONES or zone in ('character', 'passive'):
        raise JudgeError('카드를 놓을 존을 선택해주세요.')
    code = str(data.get('code') or '').strip()
    if not code:
        raise JudgeError('카드 번호를 입력해주세요.')
    face_up = str(data.get('face') or 'up') != 'down'
    if _is_automatic(session):
        engine = _running_engine(session, document)
        released = (engine.ruleset.get('cards') or {}).get(code)
        if not released:
            raise JudgeError('자동 모드 규칙 릴리스에 없는 카드 번호입니다.')
        is_token = '토큰' in str(released.get('type') or '') or bool((released.get('effect_definition') or {}).get('token_key'))
        name = released.get('name') or code
        if is_token:
            created = engine.create_token(side, {
                'code': code, 'name': name, 'type': released.get('type'), 'zone': zone, 'face_up': face_up,
            })
        else:
            card = Card.objects.filter(code=code).first()
            if card is None:
                raise JudgeError('카드를 찾을 수 없습니다.')
            from .simulator_services import _card_payload

            created = _card_payload(card, side, f'judge-{engine._next_id("judge")}', face_up=face_up)
            for field_name, value in released.items():
                if field_name in created and field_name not in ('id', 'img', 'img_sm', 'img_lg'):
                    created[field_name] = copy.deepcopy(value)
            engine._apply_card_form(created, zone, definition=released.get('effect_definition') or {})
            engine.state['players'][side]['zones'][zone].append(created)
        text = f'운영자가 {_name(document, side)}의 {ZONE_NAMES[zone]}에 {name}{" 토큰" if is_token else ""}을(를) 만들었습니다.'
        _store_engine(document, engine, text)
        return text
    card = Card.objects.filter(code=code).first()
    if card is None:
        raise JudgeError('카드를 찾을 수 없습니다.')
    instance_id = f'{side}-judge-{uuid.uuid4().hex[:12]}'
    text = f'운영자가 {_name(document, side)}의 {ZONE_NAMES[zone]}에 {card.name}을(를) 만들었습니다.'
    items = [('import_card', side, {'card_id': card.id, 'instance_id': instance_id})]
    if zone != 'lumen':
        items.append(('move_card', side, {'card_instance_id': instance_id, 'to_zone': zone, 'to_player': side}))
    if not face_up:
        items.append(('set_visibility', side, {'card_instance_id': instance_id, 'face_up': False}))
    try:
        _manual_events(document, items, text)
    except ValueError as exc:
        raise JudgeError(str(exc)) from None
    return text


def _sudden_death(session, document, data):
    text = '운영자가 서든 데스를 시작했습니다. 양쪽 체력 1000, FP 0으로 3턴 동안 겨룹니다.'
    if _is_automatic(session):
        from . import sudden_death

        engine = _running_engine(session, document)
        engine.sudden_death_by_players = sudden_death.players_set_up(document)
        engine.judge_start_sudden_death()
        _store_engine(document, engine, text)
        sudden_death.open_setup(session, document, engine.ruleset)
        return text
    from .play_match import game_finished

    if game_finished(document.get('state')):
        raise JudgeError('이미 끝난 게임입니다.')
    players = document['state']['players']
    items = []
    for side in ('p1', 'p2'):
        hp = int(players[side].get('hp') or 0)
        if hp != 1000:
            items.append(('hp', side, {'target': side, 'amount': 1000 - hp}))
        if int(players[side].get('fp') or 0):
            items.append(('fp_reset', side, {'target': side}))
    text += ' 수동 모드이므로 패·리스트·사이드 덱 재구성과 남은 턴은 플레이어가 직접 진행합니다.'
    _manual_events(document, items, text)
    return text


def _ready_limit(session, document, data):
    if not _is_automatic(session):
        raise JudgeError('레디 제한시간은 자동 모드 게임에서만 시작할 수 있습니다.')
    seconds = _int(data, 'seconds', label='제한시간', minimum=5, maximum=600) if str(data.get('seconds') or '').strip() else 30
    engine = _running_engine(session, document)
    from .game.engine import EngineError

    try:
        engine.judge_ready_limit(seconds)
    except EngineError as exc:
        raise JudgeError(str(exc)) from None
    text = f'운영자가 레디 제한시간 {seconds}초를 부여했습니다. 아무도 레디하지 않으면 양쪽에 주의 1회 후 다시 {seconds}초, 두 번째도 넘기면 쌍방 패배입니다.'
    _store_engine(document, engine, text)
    return text


ACTIONS = {
    'rewind': _rewind,
    'game_result': _game_result,
    'manual_mode': _manual_mode,
    'move_card': _move_card,
    'set_player': _set_player,
    'set_state': _set_state,
    'create_card': _create_card,
    'sudden_death': _sudden_death,
    'ready_limit': _ready_limit,
}


# ---------------------------------------------------------------------------
# 운영자 화면에 보여 줄 상태(모든 카드를 공개한다)

def judge_view(session):
    from .play_match import game_finished, game_winner, match_view
    document = session.document or {}
    state = document.get('state') or {}
    engine = state.get('engine') or {}
    players = []
    for side in ('p1', 'p2'):
        player = (state.get('players') or {}).get(side) or {}
        zones = []
        for zone in ZONES:
            cards = [
                {
                    'id': card.get('instance_id'), 'name': card.get('name') or card.get('code') or '?',
                    'code': card.get('code') or '', 'face_up': bool(card.get('face_up')),
                    'token': card.get('kind') == 'token' or bool(card.get('token_key')),
                }
                for card in (player.get('zones') or {}).get(zone) or []
                if not card.get('token_supply')
            ]
            zones.append({'zone': zone, 'label': ZONE_NAMES.get(zone, zone), 'cards': cards})
        states = [
            {'key': key, 'label': (entry or {}).get('label') or key, 'count': (entry or {}).get('count'), 'value': (entry or {}).get('value')}
            for key, entry in sorted((player.get('passive_state') or {}).items())
            if isinstance(entry, dict)
        ]
        players.append({
            'side': side, 'name': player.get('name') or side.upper(),
            'hp': player.get('hp'), 'fp': player.get('fp'), 'states': states, 'zones': zones,
        })
    clock = engine.get('clock') or {}
    return {
        'mode': session.mode,
        'turn': state.get('turn'), 'phase': state.get('phase'), 'step': engine.get('step'),
        'sudden_death': bool(engine.get('sudden_death')),
        'sudden_death_turns_remaining': engine.get('sudden_death_turns_remaining'),
        'preparing': (document.get('preparation') or {}).get('status') == 'editing',
        'finished': game_finished(state), 'winner': game_winner(state), 'reason': engine.get('reason') or '',
        'clock': {'kind': clock.get('kind'), 'owner': clock.get('owner'), 'deadline': clock.get('deadline')} if clock else None,
        'match': match_view(document),
        'players': players,
        'rewind': rewind_choices(document) if session.mode == LumenSimulatorSession.MODE_AUTOMATIC else [],
        'log': list(reversed(document.get('judge_log') or []))[:30],
        'zone_options': [(zone, ZONE_NAMES.get(zone, zone)) for zone in ZONES if zone != 'character'],
    }
