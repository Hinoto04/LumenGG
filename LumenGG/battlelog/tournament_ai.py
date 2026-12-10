"""대회 AI 참가자의 대전을 서버가 진행한다.

사람과 AI가 붙은 매치는 보통 AI 대전처럼 사람의 수가 AI를 깨운다(``ai_runner.kick_ai``).
AI끼리 붙은 매치는 아무도 들어오지 않으므로 여기서 끝까지 돌린다: 준비 확정 → 게임 진행 → 다음 게임 → 결과 저장.

- 세션마다 한 번에 하나만 돈다(프로세스 안 표시 + 캐시 잠금). 이미 돌고 있으면 한 번 더 돌라고만 표시한다.
- AI는 레디 전에 조금 "생각"한다(``LUMEN_AI_READY_DELAY``). 운영자가 관전하며 개입할 시간이 생긴다.
- 운영자가 수동 모드로 바꾸거나 매치가 끝나면 멈춘다. 서버를 다시 켜서 멈췄으면 운영자 화면이나
  운영자 관전을 열 때(``ensure_online_session``) 다시 돈다.
"""

import logging
import threading

from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections

logger = logging.getLogger(__name__)

LOCK_SECONDS = 600
# 한 게임에서 AI가 낼 수 있는 명령 수 상한. 넘으면 고장으로 보고 수동 모드로 넘긴다(advance_ai_session).
MAX_COMMANDS_PER_GAME = 3000
MAX_STEPS = 200

_guard = threading.Lock()
_running = set()
_rerun = set()


def _lock_key(session_id):
    return f'battlelog:tournament-ai:{session_id}'


def is_ai_only(session):
    from .models import LumenSimulatorSession

    return session.player1_controller == session.player2_controller == LumenSimulatorSession.CONTROLLER_AI


def kick_tournament_ai(session):
    """운영자 조치 뒤 AI가 다시 움직이게 한다. AI끼리면 매치 진행을, 한쪽만 AI면 그 AI를 깨운다."""
    if is_ai_only(session):
        kick_ai_only_match(session.pk)
        return
    from .ai_runner import kick_ai

    kick_ai(session)


def kick_ai_only_match(session_id):
    if not getattr(settings, 'LUMEN_AI_BACKGROUND', True):
        run_ai_only_match(session_id, think=False)
        return
    with _guard:
        if session_id in _running:
            _rerun.add(session_id)
            return
        _running.add(session_id)
    threading.Thread(target=_worker, args=(session_id,), daemon=True, name=f'tournament-ai-{session_id}').start()


def _worker(session_id):
    try:
        while True:
            if cache.add(_lock_key(session_id), 1, LOCK_SECONDS):
                try:
                    run_ai_only_match(session_id, think=True)
                except Exception:  # noqa: BLE001 - 대전 고장은 advance_ai_session이 이미 보고한다
                    logger.exception('Tournament AI match %s stopped', session_id)
                finally:
                    cache.delete(_lock_key(session_id))
            with _guard:
                if session_id in _rerun:
                    _rerun.discard(session_id)
                    continue
                _running.discard(session_id)
                return
    except Exception:  # noqa: BLE001
        with _guard:
            _running.discard(session_id)
            _rerun.discard(session_id)
    finally:
        close_old_connections()


def run_ai_only_match(session_id, *, think=False):
    """AI끼리의 매치를 더 할 일이 없을 때까지 진행한다. 마지막 세션을 돌려준다."""
    from .automatic_services import advance_ai_session, reconcile_automatic_session
    from .models import LumenSimulatorSession
    from .play_match import match_view
    from .preparation_services import advance_ai_only_preparation
    from .realtime import broadcast_simulator_session
    from .simulator_services import simulator_session_is_expired

    session = None
    for _step in range(MAX_STEPS):
        session = LumenSimulatorSession.objects.select_related('ai_policy', 'ruleset_release').get(pk=session_id)
        if not is_ai_only(session) or simulator_session_is_expired(session):
            return session
        if session.mode != LumenSimulatorSession.MODE_AUTOMATIC:
            return session  # 운영자가 수동 모드로 바꿨다.
        view = match_view(session.document or {})
        if view and view.get('over'):
            broadcast_simulator_session(session)  # 대회 결과 저장도 여기서 한다(sync_tournament_result).
            return session
        prepared = advance_ai_only_preparation(session)
        if prepared is not None:
            broadcast_simulator_session(prepared)
            continue
        if ((session.document or {}).get('preparation') or {}).get('status') != 'playing':
            return session
        version = session.version
        session = reconcile_automatic_session(session, both_players_disconnected=False)
        session = advance_ai_session(
            session, max_commands=MAX_COMMANDS_PER_GAME, on_command=broadcast_simulator_session, think=think,
        )
        if session.version == version:
            # AI가 둘 수가 없다(게임이 끝나지 않았는데 멈춤). 운영자가 보게 둔다.
            return session
    return session
