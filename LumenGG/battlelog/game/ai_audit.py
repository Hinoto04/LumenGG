"""AI 대 AI 대전에서 이상한 수를 찾아내는 탐지기.

``AuditRecorder``를 대전 루프에 끼워 넣으면(``before``: AI가 고른 직후·제출 전,
``after``: 제출 직후) 아래 경우를 ``Finding``으로 남긴다. 각 항목은 그 순간의
관측(``observation``)을 함께 담아 바로 회귀 테스트로 옮길 수 있다.

* ``get_ignores_threat`` — 겟 페이즈에 상대가 보여 준 공격을 손패의 어떤 카드로도
  막지 못하는데(AI 자신의 위협 판단 ``minimum_answer_cards`` 기준), 리스트에 막는
  카드가 있어도 그 카드를 가져오지 않았다(패스 포함).
* ``no_defense_in_hand`` — 겟 페이즈를 마친 손패에 수비 카드가 한 장도 없는데
  리스트에는 수비 카드가 있었다.
* ``hopeless_ready`` — 상대 손패를 모두 아는데 레디한 카드가 상대가 낼 수 있는
  모든 카드에 맞기만 하고(기본 수치), 그렇지 않은 다른 레디 후보가 있었다.
* ``repeat_loss`` — 같은 카드를 연속으로 레디해 연속으로 졌다(``REPEAT_LOSSES`` 번).
* ``misjudged_battle`` — AI가 판정을 읽는 기본 수치 예측(``ai_preview.preview_battle``)과
  엔진의 실제 판정이 다르다. 효과가 판정을 바꾸는 카드를 AI가 잘못 읽는 곳이다.

기준은 모두 ``ai_preview``의 기본 수치다. 효과가 판정을 바꾸는 카드에서는
``hopeless_ready``·``get_ignores_threat``가 틀린 경보일 수 있으므로, 같은 카드가
``misjudged_battle``에도 자주 나오는지 함께 본다.
"""

from collections import Counter
from dataclasses import dataclass, field

from .ai_hand import hand_cards
from .ai_preview import (
    DAMAGING, _is_defense, _players, _zone, is_ready_candidate, minimum_answer_cards, preview_battle,
    rival_hand_view,
)
from .engine import opponent

REPEAT_LOSSES = 3


@dataclass
class Finding:
    kind: str
    side: str
    turn: int
    summary: str
    detail: dict = field(default_factory=dict)
    observation: dict | None = None


def _name(card):
    return str((card or {}).get('name') or (card or {}).get('code') or '?')


def _code(card):
    return str((card or {}).get('code') or '')


def _turn(observation):
    return int(((observation or {}).get('state') or {}).get('turn') or 0)


def _hand_card(observation, role, instance_id):
    own, _rival = _players(observation, role)
    for zone in ('hand', 'list'):
        for card in _zone(own, zone):
            if isinstance(card, dict) and card.get('instance_id') == instance_id:
                return card
    return None


def _action_card(observation, role, action):
    instance_id = ((action or {}).get('card') or {}).get('instance_id')
    return _hand_card(observation, role, instance_id) if instance_id else None


def _list_cards(observation, role):
    own, _rival = _players(observation, role)
    return [card for card in _zone(own, 'list') if isinstance(card, dict)]


def _damaged(result):
    return result in DAMAGING


def get_findings(observation, role, action):
    """겟 페이즈 탐지: ``get_ignores_threat``, ``no_defense_in_hand``."""
    legal = observation.get('legal_actions') or []
    gets = [item for item in legal if item.get('type') == 'select_get_card']
    if not gets:
        return []
    findings = []
    hand = hand_cards(observation, role)
    taken = _action_card(observation, role, action) if action.get('type') == 'select_get_card' else None
    gettable = [card for card in (_action_card(observation, role, item) for item in gets) if card]
    after = [*hand, taken] if taken else list(hand)
    turn = _turn(observation)
    choice = _name(taken) if taken else ('패스' if action.get('type') == 'pass_phase' else action.get('type'))

    # AI 자신의 위협 판단(minimum_answer_cards: 상쇄 비용·효과 가속 포함)으로 손패가 못 막는 위협을
    # 리스트 카드로 막을 수 있었는데, 고른 카드가 그중 어느 것도 막지 못했다.
    threats, covers = minimum_answer_cards(observation, role, gettable)
    answer_ids = set().union(*covers) if covers else set()
    if answer_ids and not (taken and taken.get('instance_id') in answer_ids):
        answers = [card for card in gettable if card.get('instance_id') in answer_ids]
        findings.append(Finding(
            'get_ignores_threat', role, turn,
            f'{", ".join(_name(threat) for threat in threats)}을(를) 막을 카드가 손에 없는데 '
            f'{", ".join(_name(card) for card in answers)} 대신 {choice}',
            {
                'threat': ','.join(sorted(_code(threat) for threat in threats)),
                'answers': [_code(card) for card in answers],
                'choice': _code(taken) if taken else action.get('type'),
                'hand': [_code(card) for card in hand],
            },
            observation,
        ))
    # 상대가 다음 레디에 낼 수 있는 카드(아는 손패, 상대 겟이 남았으면 리스트) 중 겟한 뒤 손패 전부가 지는
    # 카드가 남았는데, 다른 겟(또는 패스)이면 그런 카드가 더 적었다. 불리 프레임의 가드 공백.
    from .ai import get_hole_keys
    from .ai_preview import fp_values, hand_holes, next_ready_threats

    keys = get_hole_keys(observation, role, legal)
    chosen_key = keys.get(action.get('action_id'))
    if keys and chosen_key is not None and chosen_key > min(keys.values()):
        best = min(keys.values())
        better = [
            _name(_action_card(observation, role, item)) if item.get('type') == 'select_get_card' else item.get('type')
            for item in legal if keys.get(item.get('action_id')) == best
        ]
        holes = hand_holes(observation, role, after, next_ready_threats(observation, role))
        my_fp, their_fp = fp_values(observation, role)
        findings.append(Finding(
            'get_leaves_hole', role, turn,
            f'FP {my_fp:g}:{their_fp:g}, {choice} 뒤 손패 전부가 '
            f'{", ".join(f"{_name(threat)}({source})" for threat, source in holes)}에 짐. '
            f'구멍 {chosen_key} → {best}: {", ".join(better)}',
            {
                'threat': ','.join(sorted(_code(threat) for threat, _source in holes)),
                'choice': _code(taken) if taken else action.get('type'),
                'better': better, 'fp': [my_fp, their_fp],
                'hand': [_code(card) for card in after],
            },
            observation,
        ))
    if not any(_is_defense(card) for card in after) and any(_is_defense(card) for card in gettable):
        findings.append(Finding(
            'no_defense_in_hand', role, turn,
            f'겟 후 손패에 수비 카드가 없음({choice}), 리스트 수비: '
            + ', '.join(_name(card) for card in gettable if _is_defense(card)),
            {
                'choice': _code(taken) if taken else action.get('type'),
                'hand': [_code(card) for card in after],
                'list_defense': [_code(card) for card in gettable if _is_defense(card)],
            },
            observation,
        ))
    return findings


def ready_findings(observation, role, action):
    """레디 탐지: 상대 손패를 다 아는데 모든 경우에 지는 카드를 냈다."""
    if action.get('type') != 'ready_card':
        return []
    known, unknown = rival_hand_view(observation, role)
    options = [card for card in known if is_ready_candidate(card)]
    if unknown or not options:
        return []
    own, rival = _players(observation, role)
    my_fp, their_fp = float(own.get('fp') or 0), float(rival.get('fp') or 0)

    def hopeless(card):
        return all(
            _damaged(preview_battle(card, other, my_fp=my_fp, their_fp=their_fp)[1])
            and not _damaged(preview_battle(card, other, my_fp=my_fp, their_fp=their_fp)[0])
            for other in options
        )

    chosen = _action_card(observation, role, action)
    if not chosen or not hopeless(chosen):
        return []
    others = [
        card for card in (
            _action_card(observation, role, item)
            for item in observation.get('legal_actions') or [] if item.get('type') == 'ready_card'
        )
        if card and card is not chosen and not hopeless(card)
    ]
    if not others:
        return []
    return [Finding(
        'hopeless_ready', role, _turn(observation),
        f'{_name(chosen)}은(는) 상대 손패 {len(options)}장 모두에 맞기만 하는데 레디 '
        f'(대안: {", ".join(_name(card) for card in others)})',
        {
            'card': _code(chosen), 'alternatives': [_code(card) for card in others],
            'rival_hand': [_code(card) for card in options], 'fp': [my_fp, their_fp],
        },
        observation,
    )]


class AuditRecorder:
    """대전 한 판의 이상한 수와 판정 예측 불일치를 모은다."""

    def __init__(self, *, ai_sides=('p1', 'p2'), keep_observation=True, positions=False):
        self.ai_sides = set(ai_sides)
        self.keep_observation = keep_observation
        # 가치망 학습용 국면(ai_positions): 레디 결정마다 그 좌석의 국면
        self.positions = [] if positions else None
        self.findings = []
        self.misjudged = Counter()
        self.judged = 0
        self._seen = 0
        self._fp = {}
        self._streak = {}
        self._ready = {}
        self._ready_obs = {}
        self._open = {}

    def _add(self, findings):
        # 같은 상황이 여러 턴 이어지면(같은 위협을 계속 못 막음 등) 첫 장면만 남기고 횟수를 센다.
        for finding in findings:
            key = (finding.kind, finding.side, finding.detail.get('threat') or finding.detail.get('card') or '')
            first = self._open.get(key)
            if first is not None and finding.turn - first.detail['last_turn'] <= 1:
                first.detail['repeats'] += 1
                first.detail['last_turn'] = finding.turn
                continue
            if not self.keep_observation:
                finding.observation = None
            finding.detail.update(repeats=1, last_turn=finding.turn)
            self._open[key] = finding
            self.findings.append(finding)

    def before(self, engine, side, observation, decision):
        players = engine.state.get('players') or {}
        self._fp = {key: float((players.get(key) or {}).get('fp') or 0) for key in ('p1', 'p2')}
        if not decision:
            return
        if decision.action.get('type') == 'ready_card' and self.positions is not None:
            from .ai_positions import position_record

            self.positions.append(position_record(observation, side))
        if decision.action.get('type') == 'ready_card':
            # 레디한 카드를 AI가 본 그대로(기본 수치) 기억해 판정 예측에 쓴다.
            self._ready[side] = _action_card(observation, side, decision.action)
            self._ready_obs[side] = observation
        if side not in self.ai_sides:
            return
        self._add(get_findings(observation, side, decision.action))
        self._add(ready_findings(observation, side, decision.action))

    def after(self, engine):
        events = engine.events[self._seen:]
        self._seen = len(engine.events)
        for event in events:
            if event.get('type') == 'battle_revealed':
                players = engine.state.get('players') or {}
                # 공개 직전 FP(이번 명령 전 값). 공개 비용 효과 등은 효과로 본다.
                self._reveal_fp = dict(self._fp) or {
                    key: float((players.get(key) or {}).get('fp') or 0) for key in ('p1', 'p2')
                }
            elif event.get('type') == 'battle_judged':
                self._judged(engine, event.get('payload') or {})

    def _judged(self, engine, payload):
        result = payload.get('result') or {}
        cards = payload.get('cards') or {}
        printed = {}
        for side in ('p1', 'p2'):
            card = self._ready.pop(side, None)
            if card and _code(card) == str((cards.get(side) or {}).get('card_code') or ''):
                printed[side] = card
        turn = int(engine.state.get('turn') or 0)
        for side in ('p1', 'p2'):
            rival = opponent(side)
            mine_result, theirs_result = result.get(side), result.get(rival)
            lost = _damaged(theirs_result) and not _damaged(mine_result)
            code = str((cards.get(side) or {}).get('card_code') or '')
            battle = {
                'rival': str((cards.get(rival) or {}).get('card_code') or ''),
                'rival_label': (cards.get(rival) or {}).get('card_label'),
                'result': f'{mine_result}/{theirs_result}', 'turn': turn,
            }
            streak = self._streak.get(side)
            if streak and streak['code'] == code and lost:
                streak['count'] += 1
                streak['battles'].append(battle)
            else:
                streak = {
                    'code': code, 'count': 1 if lost else 0, 'label': (cards.get(side) or {}).get('card_label'),
                    'battles': [battle] if lost else [],
                }
            self._streak[side] = streak
            if side in self.ai_sides and streak['count'] == REPEAT_LOSSES:
                self._add([Finding(
                    'repeat_loss', side, turn,
                    f'{streak["label"]}을(를) {REPEAT_LOSSES}번 연속 레디해 연속으로 짐 '
                    f'(상대: {", ".join(str(item["rival_label"]) for item in streak["battles"])})',
                    {'card': code, 'battles': list(streak['battles'])},
                    # 세 번째로 그 카드를 고른 순간의 관측(레디 판단을 다시 볼 수 있게).
                    self._ready_obs.get(side),
                )])
        mine, theirs = printed.get('p1'), printed.get('p2')
        if not (mine and theirs and is_ready_candidate(mine) and is_ready_candidate(theirs)):
            return
        fp = getattr(self, '_reveal_fp', None) or self._fp
        predicted = preview_battle(mine, theirs, my_fp=fp.get('p1', 0), their_fp=fp.get('p2', 0))
        actual = (result.get('p1'), result.get('p2'))
        self.judged += 1
        if predicted != actual:
            self.misjudged[(
                _code(mine), _name(mine), _code(theirs), _name(theirs),
                f'{predicted[0]}/{predicted[1]}', f'{actual[0]}/{actual[1]}',
            )] += 1


def run_audit_game(
    initial_state, ruleset, *, weights, profiles=None, seed='audit', recorder=None, max_commands=2500, ready_eval=None,
):
    """운영 AI와 같은 판단(수치표 레디 평가, 덱 프로필)으로 한 판을 두고 ``recorder``에 기록한다.

    ``ready_eval``: 좌석별 레디 평가 ``{'p1': {'mode': 'table', 'engine_cells': True}}``. 기본은 운영과 같은
    수치표, 엔진 칸 없음(``ai_outcomes.build_ready_evaluator``).

    반환값은 ``(winner, reason)``. 엔진 오류는 ``(None, 'engine_error: ...')``로 돌려준다.
    """
    import copy
    from datetime import datetime, timedelta

    from django.utils import timezone

    from .ai import choose_action
    from .ai_difficulty import apply_profile, decision_knobs
    from .ai_decisions import annotate_effect_codes
    from .ai_outcomes import build_ready_evaluator
    from .engine import AutomaticGameEngine
    from .neural_ai import choose_neural_action, neural_setting

    profiles = profiles or {}
    recorder = recorder or AuditRecorder()
    engine = AutomaticGameEngine(
        copy.deepcopy(initial_state), ruleset, version=1, now=timezone.now(), events=[], seed=seed,
    )
    recorder._seen = len(engine.events)
    for index in range(max_commands):
        if engine.engine_state.get('status') != 'running':
            return engine.engine_state.get('winner'), engine.engine_state.get('reason') or ''
        decisions = []
        for side in ('p1', 'p2'):
            setting = {'mode': 'table', 'engine_cells': False, 'judge': True, **((ready_eval or {}).get(side) or {})}
            observation = annotate_effect_codes(
                engine.observe(side, include_memory=True), engine.ruleset, judge=setting['judge'],
            )
            profile = profiles.get(side)
            neural = neural_setting(profile)
            if neural:
                decision = choose_neural_action(engine, observation, side, neural, seed=f'{seed}:{index}', profile=profile)
                if decision:
                    decisions.append((side, decision, observation))
                    continue
            evaluator = build_ready_evaluator(
                engine, observation, side, mode=setting['mode'], weights=weights, profile=profile,
                engine_cells=bool(setting['engine_cells']), value_net=setting.get('value_net'),
            )
            value_net = setting.get('value_net')
            if value_net and (value_net.get('get_scale') or value_net.get('catch_scale')):
                from .ai_value import DEFAULT_MODEL_PATH, load_value_net

                # 'default'(또는 경로 없음)는 함께 배포하는 모델. 원격 작업자(다른 OS)에서도 같은 파일을 찾게 한다.
                path = value_net.get('path') or 'default'
                value_net = {
                    'net': load_value_net(str(DEFAULT_MODEL_PATH if path == 'default' else path)), 'scale': value_net.get('get_scale') or 0.0,
                    'catch_scale': value_net.get('catch_scale') or 0.0,
                    'catch_margin': value_net.get('catch_margin') or 0.0,
                }
            else:
                value_net = None
            # 묶음 프로필에 난이도(``difficulty``, ai_difficulty)가 있으면 사이트 AI 대전처럼 적용한다(난이도 대전 비교).
            knobs, ready_overrides = decision_knobs((profile or {}).get('difficulty'))
            decision = choose_action(
                observation, side, weights=weights, seed=f'{seed}:{index}',
                profile=apply_profile(profile, ready_overrides),
                ready_evaluator=evaluator, value_net=value_net, **knobs,
            )
            if decision:
                decisions.append((side, decision, observation))
        if not decisions:
            clock = engine.engine_state.get('clock') or {}
            if clock.get('deadline') and not clock.get('paused'):
                engine.now = datetime.fromisoformat(clock['deadline']) + timedelta(milliseconds=1)
                engine.reconcile_clock()
                continue
            return None, 'deadlock'
        side, decision, observation = sorted(
            decisions, key=lambda item: (item[1].score, item[0] == engine.state.get('priority_player')),
            reverse=True,
        )[0]
        recorder.before(engine, side, observation, decision)
        try:
            engine.submit_action(side, decision.action['action_id'], decision.selections, command_id=f'audit-{index}')
        except Exception as exc:  # 한 판의 엔진 오류는 기록만 하고 다음 판으로 넘어간다.
            return None, f'engine_error: {type(exc).__name__}: {exc}'
        recorder.after(engine)
    return None, 'command_limit'


# --- 여러 판·여러 기계 ---------------------------------------------------------------

_WORKER = {}


def init_worker(bundle, positions=False):
    """작업 프로세스 준비: Django 설정을 읽고 묶음(경로 또는 dict)을 한 번만 올린다."""
    import django

    django.setup()
    from battlelog.ai_bundle import bundle_ruleset, read_bundle

    if not isinstance(bundle, dict):
        bundle = read_bundle(bundle)
    _WORKER.update(
        ruleset=bundle_ruleset(bundle), weights=bundle['weights'],
        profiles={'p1': None, 'p2': None, **(bundle.get('profiles') or {})}, pairs=bundle['pairs'],
        ready_eval=bundle.get('ready_eval') or {}, positions=positions,
    )


def play_job(job):
    """한 판: ``job = (조합, 판 번호, 시드 접두)`` → JSON으로 옮길 수 있는 결과."""
    label, game, seed = job
    recorder = AuditRecorder(positions=_WORKER.get('positions', False))
    try:
        winner, reason = run_audit_game(
            _WORKER['pairs'][label]['state'], _WORKER['ruleset'], weights=_WORKER['weights'],
            profiles=_WORKER['profiles'], seed=f'{seed}-{label}-{game}', recorder=recorder,
            ready_eval=_WORKER['ready_eval'],
        )
    except Exception as exc:  # 한 판의 실패가 다른 판을 막지 않게 한다.
        winner, reason = None, f'engine_error: {type(exc).__name__}: {exc}'
    findings = []
    for finding in recorder.findings:
        finding.detail.update(pair=label, game=game)
        findings.append(finding.__dict__)
    positions = None
    # 승자가 없는 판(명령 한도·엔진 오류)은 뺀다: 수백 국면이 모두 0.5가 되어 학습을 흐린다.
    if recorder.positions is not None and winner is not None:
        from .ai_positions import label_positions

        final_turn = max((item.get('turn') or 0 for item in recorder.positions or []), default=0)
        positions = [
            {**item, 'pair': label, 'game': game}
            for item in label_positions(recorder.positions or [], winner, final_turn)
        ]
    return {
        'positions': positions,
        'pair': label, 'game': game, 'winner': winner, 'reason': reason, 'judged': recorder.judged,
        'findings': findings,
        'misjudged': [[*key, count] for key, count in recorder.misjudged.items()],
    }


def run_jobs(jobs, bundle, *, workers=1, on_result=None, positions=False):
    """``jobs``를 ``workers``개 프로세스로 나눠 두고 결과를 끝나는 순서대로 ``on_result``에 넘긴다."""
    if workers <= 1:
        init_worker(bundle, positions)
        for job in jobs:
            on_result(play_job(job))
        return
    from concurrent.futures import ProcessPoolExecutor, as_completed

    with ProcessPoolExecutor(max_workers=workers, initializer=init_worker, initargs=(bundle, positions)) as pool:
        for future in as_completed([pool.submit(play_job, job) for job in jobs]):
            on_result(future.result())


class AuditSummary:
    """여러 판(또는 여러 기계의 결과 파일)을 합친 감사 결과."""

    def __init__(self):
        self.games = 0
        self.judged = 0
        self.results = {}
        self.names = {}
        self.findings = []
        self.misjudged = Counter()
        self.errors = []
        self.played = []

    def add(self, result):
        self.games += 1
        self.played.append([result['pair'], result['game']])
        self.judged += result['judged']
        outcome = result['winner'] or str(result['reason']).split(':')[0]
        counts = self.results.setdefault(result['pair'], Counter())
        counts[outcome] += 1
        if not result['winner']:
            self.errors.append(f'{result["pair"]} {result["game"]}판: {result["reason"]}')
        self.findings.extend(result['findings'])
        for *key, count in result['misjudged']:
            self.misjudged[tuple(key)] += count

    def payload(self):
        return {
            'totals': {'games': self.games, 'judged': self.judged},
            'names': self.names,
            'results': {key: dict(value) for key, value in self.results.items()},
            'errors': self.errors,
            'played': self.played,
            'findings': self.findings,
            'misjudged': [[*key, count] for key, count in self.misjudged.most_common()],
        }

    def merge(self, payload):
        """다른 기계의 ``payload()``를 더한다."""
        self.games += payload['totals']['games']
        self.judged += payload['totals']['judged']
        self.names.update(payload.get('names') or {})
        for key, value in payload['results'].items():
            self.results.setdefault(key, Counter()).update(value)
        self.errors += payload.get('errors') or []
        self.played += payload.get('played') or []
        self.findings += payload['findings']
        for *key, count in payload['misjudged']:
            self.misjudged[tuple(key)] += count

    def report(self, *, examples=3):
        lines = []
        for label in sorted(self.results, key=lambda key: [int(part) for part in key.split(':')]):
            names = self.names.get(label)
            lines.append(f'{label} {" 대 ".join(names) if names else ""}: {dict(self.results[label])}')
        lines += [f'  ! {error}' for error in self.errors]
        games = self.games or 1
        lines.append(f'\n== {self.games}판, 판정 {self.judged}회')
        by_kind = {}
        for finding in self.findings:
            by_kind.setdefault(finding['kind'], []).append(finding)
        for kind, items in sorted(by_kind.items(), key=lambda item: -len(item[1])):
            affected = len({(item['detail']['pair'], item['detail']['game']) for item in items})
            lines.append(f'\n[{kind}] {len(items)}건, {affected}판 (판당 {len(items) / games:.2f})')
            cards = Counter(
                item['detail'].get('card') or item['detail'].get('threat') or item['detail'].get('choice')
                for item in items
            )
            lines.append('  자주 나온 카드: ' + ', '.join(f'{code} {count}' for code, count in cards.most_common(6)))
            for item in items[:examples]:
                lines.append(
                    f'  - {item["detail"]["pair"]} {item["detail"]["game"]}판 {item["turn"]}턴 {item["side"]}: {item["summary"]}'
                )
        damaging = {
            key: count for key, count in self.misjudged.items()
            if [part in DAMAGING for part in key[4].split('/')] != [part in DAMAGING for part in key[5].split('/')]
        }
        lines.append(
            f'\n[misjudged_battle] {sum(self.misjudged.values())}건 / 판정 {self.judged}회 '
            f'(데미지가 바뀐 것 {sum(damaging.values())}건)'
        )
        for key, count in Counter(damaging).most_common(15):
            lines.append(f'  {count:3d}  {key[1]}({key[0]}) vs {key[3]}({key[2]}): 예측 {key[4]} → 실제 {key[5]}')
        return lines
