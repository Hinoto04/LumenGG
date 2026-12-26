"""AI 한 수 계산의 입구: 평범한 JSON 작업(job) → 결정.

서버의 작업 프로세스(``battlelog.ai_compute``)와 플레이어 브라우저(Pyodide, ``play/src/ai/worker.ts``)가 같은 함수를 써서
어디서 계산하든 같은 수가 나온다. 그래서 이 모듈과 여기서 import하는 모듈은 Django를 쓰지 않는다
(``battlelog.test_ai_client``가 Django 없이 도는지 확인한다). 설명은 ``docs/CLIENT_AI.md``.
"""

import base64
import json
import zlib
from datetime import datetime


class ClientRuleset(dict):
    """브라우저에서 읽은 규칙. 엔진이 사본을 만들 때마다 복제하지 않게 하는 표지(``ImmutableRulesetSnapshot``과 같다)."""

    _automatic_immutable_ruleset = True


def decide_job(job, ruleset):
    """작업(``ai_compute``의 job)에 담긴 국면에서 AI 좌석의 결정을 고른다. 낼 것이 없으면 ``None``."""
    from .ai_decisions import annotate_effect_codes
    from .ai_player import decide_action
    from .ai_value import DEFAULT_MODEL_PATH, load_get_bonus
    from .engine import AutomaticGameEngine

    engine = AutomaticGameEngine(
        job['state'], ruleset, version=job['version'],
        now=datetime.fromisoformat(job['now']), events=[], seed=job['engine_seed'],
    )
    role = job['role']
    observation = annotate_effect_codes(engine.observe(role, include_memory=True), engine.ruleset)
    # 레디 결과표: 기본은 카드별 수치표(table). 판정을 바꾸는 카드의 칸을 엔진으로 다시 볼지는
    # LUMEN_AI_TABLE_ENGINE_CELLS(기본 끔: 대전 측정에서 승률 차이가 없고 레디당 1초가 더 듦).
    # 부하가 높으면(engine_eval=False) 엔진 칸은 늘 생략한다.
    mode = job.get('ready_eval') or 'table'
    engine_cells = job['engine_eval'] and (mode != 'table' or job.get('table_engine_cells', False))
    value_get = job.get('value_get')
    if value_get and not value_get.get('path'):          # 함께 배포하는 기본 모델
        value_get = {**value_get, 'path': str(DEFAULT_MODEL_PATH)}
    return decide_action(
        engine, observation, role, weights=job['weights'], seed=job['seed'], profile=job['profile'],
        difficulty=job.get('difficulty'), ready_mode=mode, engine_cells=engine_cells,
        value_net=load_get_bonus(value_get), busy=not job['engine_eval'], habits=job.get('habits'),
    )


def decide_part(job, ruleset, part, parts):
    """수읽기 표를 ``parts``로 나눴을 때 ``part``번째 몫(0부터): ``('table', 표)``. 수읽기가 필요 없는 판단이면 끝난 결정 ``('decision', 결정)``."""
    from .neural.play_ai.ready_lookahead import PartDone, split_look

    try:
        with split_look(('part', part, parts)):
            return 'decision', decide_job(job, ruleset)
    except PartDone as done:
        return 'table', done.table


def decide_whole(job, ruleset, tables):
    """``decide_part``가 나눠 만든 표들을 합쳐 고른다. 표를 다시 만들지 않는다."""
    from .neural.play_ai.ready_lookahead import split_look

    with split_look(('whole', tables)):
        return decide_job(job, ruleset)


def neural_options(difficulty, profile=None):
    """이 대전의 AI가 쓰는 신경망 설정(``model``은 늘 채운다). 쓰지 않으면 ``None``."""
    from .ai_difficulty import neural_choice, power_options
    from .neural_ai import DEFAULT_MODEL

    neural = neural_choice(power_options(difficulty), profile)
    return {**neural, 'model': neural.get('model') or DEFAULT_MODEL} if neural else None


def pack(value):
    """작업을 웹소켓 글자로 줄인다(국면 하나 약 120KB → 20KB)."""
    return base64.b64encode(zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode(), 6)).decode()


def unpack(text):
    return json.loads(zlib.decompress(base64.b64decode(text)))


# ---- 브라우저(Pyodide)에서만 부르는 함수 ----

_rulesets = {}


def load_ruleset(key, path):
    """압축된 규칙 파일(``ai_client_files.ruleset_file``)을 읽어 둔다. 카드 수를 돌려준다."""
    _rulesets.clear()
    with open(path, 'rb') as handle:
        _rulesets[key] = ClientRuleset(json.loads(zlib.decompress(handle.read())))
    return len(_rulesets[key].get('cards') or {})


def warm_up(options):
    """첫 판단이 늦지 않게 신경망을 미리 읽는다. ``options``는 ``neural_options``의 JSON 글자."""
    from .neural_ai import load_agent

    load_agent(json.loads(options))


def run_packed(key, text, tables=None):
    """``pack``한 작업을 계산해 결정을 JSON 글자로 돌려준다. 낼 것이 없으면 ``null``.

    ``tables``는 ``run_part``가 나눠 만든 수읽기 표들의 JSON 글자(목록). 주면 표를 다시 만들지 않고 합쳐서 고른다.
    """
    job, ruleset = unpack(text), _rulesets[key]
    return _answer(decide_whole(job, ruleset, json.loads(tables)) if tables else decide_job(job, ruleset))


def run_part(key, text, part, parts):
    """수읽기 표를 워커 ``parts``개가 나눠 만들 때 그중 ``part``번째 몫(0부터). ``{"table": 표}``의 JSON 글자를 돌려준다.

    수읽기가 필요 없는 판단이면 이미 끝난 결정을 ``{"decision": 결정}``으로 돌려준다.
    """
    kind, found = decide_part(unpack(text), _rulesets[key], int(part), int(parts))
    return json.dumps({'table': found}) if kind == 'table' else f'{{"decision": {_answer(found)}}}'


def _answer(decision):
    if decision is None:
        return 'null'
    look = (decision.details or {}).get('look') or {}
    return json.dumps({
        'action_id': decision.action['action_id'], 'type': decision.action.get('type'),
        'selections': decision.selections, 'score': float(decision.score),
        **({'cols': look['cols'], 'cells': look.get('cells') or 0} if look.get('cols') else {}),     # 붙여 본 상대 카드 수와 둬 본 배틀 수(기기의 빠르기)
        **({'thought': decision.thought} if decision.thought else {}),       # 리플레이에 남길 선택지와 확률
        **({'usual': look['usual']} if look.get('usual') else {}),           # 사람들이 흔히 낼 확률(상대의 버릇을 셀 때 쓴다, battlelog.ai_habits)
    }, ensure_ascii=False)
