"""AI의 레디·겟·패 한도 버리기 판단을 사람 플레이어의 브라우저에 맡긴다.

"보통"과 "어려움" AI는 카드를 내거나 가져올 때마다 엔진으로 여러 배틀을 미리 둬 봐서 판단 하나에 CPU를 1~5초 쓴다. 서버는 이런 계산을
한 번에 몇 개밖에 못 하므로, 사람이 접속한 브라우저가 같은 파이썬 코드(``game.ai_job``)로 대신 계산한다.

- 브라우저는 고르기만 한다. 합법인지 확인하고 판정하는 것은 지금처럼 서버다.
- 브라우저가 준비되지 않았거나, 늦거나, 낼 수 없는 답을 보내면 서버가 계산한다(``ai_compute``).
- 기기가 느리면 서버가 비어 있을 때는 서버가 계산한다. 느린 휴대폰은 제한 시간 안에 상대 카드를 두세 장밖에 못 봐서 AI가 약해진다.
- 맡기는 것은 다음 턴까지 둬 보고 고르는 세 가지(레디, 겟, 패 한도 버리기)뿐이다. 나머지 판단은 짧아서 주고받는 시간이 더 든다.
- AI의 패와 덱 순서까지 브라우저로 간다. 그래서 대회 매치에는 쓰지 않는다.

기다리는 스레드(``ai_runner``)와 답을 받는 웹소켓은 같은 프로세스에 있으므로 프로세스 메모리로 주고받는다.
설명은 ``docs/CLIENT_AI.md``.
"""

import json
import logging
import secrets
import threading
from dataclasses import dataclass, field

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.urls import reverse

from . import ai_client_files
from .game.ai import AIDecision
from .game.ai_job import neural_options, pack
from .play_thoughts import clean as clean_thought

RUNTIME_URL = 'https://cdn.jsdelivr.net/pyodide/v0.29.5/full/'
# 브라우저의 답을 기다리는 시간(초). 레디 제한 시간이 흐르고 있으면 남은 시간의 절반까지만 기다린다(ai_ready_wait).
WAIT_SECONDS = 9.0
# 이만큼 연달아 답을 못 주면 다시 접속할 때까지 그 브라우저에 맡기지 않는다.
MAX_STRIKES = 2
# 배틀 하나를 둬 보는 데 평균 이만큼(ms) 넘게 걸린 답이 ``SLOW_ANSWERS``번이면 느린 기기로 본다. 라이브 서버는 약 85ms, M1 크롬은 약 45ms가 든다.
# 라이브 레디 285번에서 느린 브라우저(3.8초 이상)는 규칙대로일 때보다 한 번에 승률 1.2%p를 잃었고, 서버와 빠른 브라우저는 잃지 않았다(2026-12-24).
SLOW_MS_PER_BATTLE = 150
SLOW_ANSWERS = 2
# 둬 본 배틀이 이보다 적은 답은 준비 시간이 더 커서 빠르기를 재지 않는다.
MIN_BATTLES = 6
# 브라우저의 답에서 읽을 선택지 수와 상대 카드 수의 상한.
MAX_SELECTED = 8
MAX_ODDS = 16

logger = logging.getLogger(__name__)

_guard = threading.Lock()
_hosts = {}
_asks = {}


@dataclass
class _Host:
    channel: str
    strikes: int = 0
    slow: int = 0       # 느린 답의 수. SLOW_ANSWERS가 되면 서버가 바쁠 때만 맡긴다


@dataclass
class _Ask:
    channel: str
    answered: threading.Event = field(default_factory=threading.Event)
    answer: dict = field(default_factory=dict)


def offer(session):
    """이 대전의 AI를 계산하려면 브라우저가 받아야 할 파일 주소. 브라우저에 맡기지 않는 대전이면 ``None``."""
    try:
        return _offer(session)
    except Exception:  # noqa: BLE001 - 파일을 묶지 못해도 화면에 보낼 상태까지 막으면 안 된다
        logger.exception('브라우저에 줄 AI 파일을 준비하지 못했습니다(session=%s)', session.id)
        return None


def _offer(session):
    from .models import LumenSimulatorSession
    from .tutorial import is_tutorial

    document = session.document or {}
    controllers = {session.player1_controller, session.player2_controller}
    if (
        not getattr(settings, 'LUMEN_AI_CLIENT', True)
        or session.mode != LumenSimulatorSession.MODE_AUTOMATIC
        or controllers != {LumenSimulatorSession.CONTROLLER_AI, LumenSimulatorSession.CONTROLLER_HUMAN}
        or document.get('tournament') or is_tutorial(session)
    ):
        return None
    options = neural_options(document.get('ai_difficulty'), document.get('ai_deck'))
    if not options:
        return None
    model = options['model']
    engine, _data = ai_client_files.engine_file()
    weights, _data = ai_client_files.model_file(model)
    ruleset, _data = ai_client_files.ruleset_file(session.ruleset_release_id)

    def url(kind, name, digest):
        return reverse('battlelog:playAIFile', kwargs={'kind': kind, 'name': name, 'digest': digest})

    return {
        'version': f'{engine}-{weights}-{ruleset}',
        'runtime': RUNTIME_URL,
        'engine': url('engine', 'engine', engine),
        'model': url('model', model, weights),
        'ruleset': url('ruleset', str(session.ruleset_release_id), ruleset),
        'setup': json.dumps(options),
    }


def looks_ahead(document):
    """이 대전의 AI가 수읽기를 하는지. 하지 않으면 겟·버리기 판단은 0.1초도 안 걸려 맡기지 않는다."""
    return bool((neural_options((document or {}).get('ai_difficulty'), (document or {}).get('ai_deck')) or {}).get('look'))


def register(session, channel, version, slow=False):
    """브라우저가 계산할 준비를 마쳤다. 서버와 다른 판(배포 직후의 예전 화면)이면 받지 않는다. ``slow``: 지난 대전에서 느렸던 기기."""
    current = offer(session)
    if not current or version != current['version']:
        return False
    with _guard:
        _hosts[session.id] = _Host(channel, slow=SLOW_ANSWERS if slow else 0)
    return True


def unregister(channel):
    """접속이 끊겼다. 기다리던 계산은 바로 서버로 넘긴다."""
    with _guard:
        for session_id in [key for key, host in _hosts.items() if host.channel == channel]:
            del _hosts[session_id]
        waiting = [ask for ask in _asks.values() if ask.channel == channel]
    for ask in waiting:
        ask.answered.set()


def answer(channel, content):
    """브라우저가 보낸 답을 기다리는 스레드에 넘긴다. 맡긴 적 없거나 늦은 답은 버린다."""
    with _guard:
        ask = _asks.get(str(content.get('id') or ''))
    if ask is None or ask.channel != channel:
        return
    decision, spent = content.get('decision'), content.get('ms')
    decision = decision if isinstance(decision, dict) else {}
    chosen = (decision.get('selections') if isinstance(decision.get('selections'), dict) else {}).get('selected')
    ask.answer = {
        'action_id': str(decision.get('action_id') or '')[:64],
        'selected': [str(item)[:64] for item in chosen[:MAX_SELECTED]] if isinstance(chosen, list) else [],
        'ms': _count(spent, 99999), 'cols': _count(decision.get('cols'), 20), 'cells': _count(decision.get('cells'), 999),
        'workers': _count(content.get('workers'), 9), 'thought': clean_thought(decision.get('thought')), 'usual': _odds(decision.get('usual')),
    }
    ask.answered.set()


def _count(value, most):
    """브라우저가 적어 보낸 수(기록용). 수가 아니면 0."""
    return max(0, min(most, int(value))) if isinstance(value, (int, float)) and value == value else 0


def _odds(value):
    """브라우저가 적어 보낸 카드마다의 확률(상대의 버릇을 셀 때 쓴다). 정해진 크기와 0~1의 수만 남긴다."""
    items = list(value.items())[:MAX_ODDS] if isinstance(value, dict) else []
    return {str(code)[:40]: round(float(p), 4) for code, p in items if isinstance(p, (int, float)) and not isinstance(p, bool) and 0 <= p <= 1}


def reject(session_id):
    """브라우저의 답을 엔진이 받아 주지 않았다. 이 접속에는 더 맡기지 않는다."""
    with _guard:
        _hosts.pop(session_id, None)


def ask(session, job, seconds, kind='ready_card'):
    """판단 하나(``kind``: 고를 행동의 종류)를 브라우저에 맡기고 기다린다. 맡길 곳이 없거나 답을 못 받으면 ``None``(서버가 계산한다)."""
    try:
        return _ask(session, job, seconds, kind)
    except Exception:  # noqa: BLE001 - 맡기기에 실패해도 대전은 서버 계산으로 이어 간다
        logger.exception('AI 판단을 브라우저에 맡기지 못했습니다(session=%s)', session.id)
        reject(session.id)
        return None


def _tell_slow(channel):
    """이 기기가 느리다고 화면에 알린다. 화면이 적어 두고 다음 대전부터는 처음부터 ``slow``로 등록한다(play/src/ai/host.ts)."""
    try:
        async_to_sync(get_channel_layer().send)(channel, {'type': 'ai.slow'})
    except Exception:  # noqa: BLE001 - 알리지 못해도 이미 받은 답은 쓴다
        logger.exception('느린 기기라고 화면에 알리지 못했습니다')


def _ask(session, job, seconds, kind):
    from .ai_compute import idle

    with _guard:
        host = _hosts.get(session.id)
        if host is None or seconds <= 0 or (host.slow >= SLOW_ANSWERS and idle()):
            return None
        key = secrets.token_urlsafe(12)
        ask = _asks[key] = _Ask(host.channel)
    try:
        async_to_sync(get_channel_layer().send)(host.channel, {'type': 'ai.job', 'id': key, 'data': pack(job)})
        ask.answered.wait(seconds)
    finally:
        with _guard:
            _asks.pop(key, None)
    answer = ask.answer
    if not answer.get('action_id'):
        with _guard:
            host.strikes += 1
            if host.strikes >= MAX_STRIKES and _hosts.get(session.id) is host:
                del _hosts[session.id]
        return None
    host.strikes = 0
    if answer['cells'] >= MIN_BATTLES and answer['ms'] >= SLOW_MS_PER_BATTLE * answer['cells']:
        host.slow += 1
        if host.slow == SLOW_ANSWERS:
            _tell_slow(host.channel)
    return AIDecision(
        action={'action_id': answer['action_id'], 'type': kind}, score=0.0,
        details={'client_ms': answer['ms'], **{key: answer[key] for key in ('cols', 'cells', 'workers', 'usual') if answer[key]}},
        selections={'selected': answer['selected']} if answer['selected'] else {}, thought=answer['thought'],
    )
