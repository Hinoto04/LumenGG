"""AI가 한 수를 고를 때 견준 선택지와 확률(리플레이의 "AI 판단").

고르면서 이미 계산한 값을 정리하기만 한다. 다시 계산하지 않으므로 판단이 느려지지 않고, 리플레이에는 그때 실제로 쓴 확률이 남는다.
브라우저(``ai_job``)에서도 돌기 때문에 Django를 쓰지 않는다. 저장은 ``battlelog.play_thoughts``가 한다.

``AIDecision.thought``
- ``kind``: ``ready`` · ``get`` · ``discard`` · ``catch`` · ``combo`` · ``decision`` · ``other``
- ``how``: ``mix``(적힌 확률대로 뽑는다) · ``best``(가장 높게 본 것을 고른다. 확률은 얼마나 뚜렷이 나았는지다) · ``plan``(콤보 계획)
- ``options``: ``[{type, codes, label, p, win, picked}]`` 확률이 높은 순. ``win``은 그 수를 둬 봤을 때의 예상 승률(재지 않았으면 없음),
  ``out``은 상대가 반드시 이기는 카드를 남기는 수라 미리 뺐다는 뜻이다.
- ``rival``: ``[{code, p}]`` 상대가 낼 카드의 예측
- ``damage``·``route``: 콤보 계획의 남은 데미지와 이을 카드
"""

import math

MAX_OPTIONS = 12
KINDS = {
    'ready_card': 'ready', 'select_get_card': 'get', 'select_ultimate': 'get', 'play_catch_card': 'catch',
    'submit_decision': 'decision', 'play_combo_card': 'combo', 'select_combo_first': 'combo', 'select_combo_followup': 'combo',
}


def softmax(scores):
    top = max(scores)
    if top == -math.inf:
        return [0.0] * len(scores)
    weights = [math.exp(score - top) for score in scores]
    total = sum(weights)
    return [weight / total for weight in weights]


def drawn_odds(probabilities, temperature, min_prob):
    """``light_agent.sample_policy_index``가 실제로 뽑는 확률: 온도를 적용하고 ``min_prob`` 미만을 뺀다."""
    if temperature != 1.0:
        raised = [max(p, 1e-12) ** (1.0 / max(temperature, 1e-3)) for p in probabilities]
        probabilities = [p / sum(raised) for p in raised]
    best = max(probabilities)
    kept = [p if p >= min_prob or p == best else 0.0 for p in probabilities]
    return [p / sum(kept) for p in kept]


def _cards(observation):
    players = (observation.get('state') or {}).get('players') or {}
    return {
        str(card['instance_id']): str(card.get('code') or '')
        for player in players.values() for cards in (player.get('zones') or {}).values()
        for card in cards or [] if isinstance(card, dict) and card.get('instance_id')
    }


def _describe(action, selections, cards):
    """행동 하나를 화면에 보일 꼴로. 카드를 고르는 선택이면 그 카드들, 아니면 선택지의 문구를 적는다."""
    if action.get('type') != 'submit_decision':
        code = str((action.get('card') or {}).get('code') or '') or cards.get(str((action.get('payload') or {}).get('card_instance_id')), '')
        return {'type': action.get('type'), 'codes': [code] if code else [], 'label': '' if code else str(action.get('label') or '')}
    chosen = [str(item) for item in (selections or {}).get('selected') or []]
    known = {str(option.get('id')): option for option in action.get('options') or [] if isinstance(option, dict)}
    codes, labels = [], []
    for item in chosen:
        option = known.get(item) or {}
        card = option.get('card') if isinstance(option.get('card'), dict) else {}
        code = str(card.get('code') or '') or cards.get(item, '')
        if code:
            codes.append(code)
        else:
            labels.append(str(option.get('label') or item))
    return {'type': 'submit_decision' if chosen else 'none', 'codes': codes, 'label': ', '.join(labels)}


def _merged(options):
    """같은 카드가 여러 장이면 한 줄로 합친다."""
    out = {}
    for option in options:
        key = (option['type'], tuple(sorted(option['codes'])), option['label'])
        if key not in out:
            out[key] = option
            continue
        same = out[key]
        same['p'] += option['p']
        same['win'] = max((v for v in (same.get('win'), option.get('win')) if v is not None), default=None)
        same['picked'] = same['picked'] or option['picked']
    return list(out.values())


def build(observation, decision, candidates, odds, *, how, wins=None, removed=(), rival=None):
    """``candidates``: ``[(행동, 선택)]``, ``odds``·``wins``는 같은 순서. 견줄 것이 둘보다 적으면 ``None``."""
    cards = _cards(observation)
    chosen = sorted(str(item) for item in (decision.selections or {}).get('selected') or [])
    options = [
        {
            **_describe(action, selections, cards), 'p': float(p), 'win': None if win is None or win != win else float(win),
            'picked': action.get('action_id') == decision.action.get('action_id')
            and sorted(str(item) for item in (selections or {}).get('selected') or []) == chosen,
        }
        for (action, selections), p, win in zip(candidates, odds, wins or [None] * len(candidates))
    ]
    options += [{**_describe(action, None, cards), 'p': 0.0, 'win': None, 'picked': False, 'out': True} for action in removed]
    options = _merged(options)
    if len(options) < 2:
        return None
    if not any(option['picked'] for option in options):      # 후보에 없던 묶음을 규칙이 골랐다
        options.append({**_describe(decision.action, decision.selections, cards), 'p': 0.0, 'win': None, 'picked': True})
    options.sort(key=lambda option: (-option['p'], -(option['win'] or 0.0)))
    shown = options[:MAX_OPTIONS]
    shown += [option for option in options[MAX_OPTIONS:] if option['picked']]
    pending = observation.get('pending_decision') or {}
    kind = 'discard' if pending.get('kind') == 'hand_limit_discard' else KINDS.get(decision.action.get('type')) or next(
        (KINDS[action['type']] for action, _selections in candidates if action.get('type') in KINDS), 'other')
    return {
        'kind': kind, 'how': how,
        'options': [
            {key: round(value, 4) if isinstance(value, float) else value for key, value in option.items() if value or (key in ('p', 'win') and value is not None)}
            for option in shown
        ],
        **({'prompt': str(pending['prompt'])} if pending.get('prompt') else {}),
        **({'rival': [{'code': code, 'p': p} for code, p in sorted(rival.items(), key=lambda item: -item[1])]} if rival else {}),
        **({'more': len(options) - len(shown)} if len(options) > len(shown) else {}),
    }


def from_odds(observation, decision, odds):
    """규칙 AI가 카드를 뽑은 확률(``{action_id: 확률}``)."""
    legal = [action for action in observation.get('legal_actions') or [] if action.get('type') == decision.action.get('type') or action.get('action_id') in odds]
    return build(observation, decision, [(action, None) for action in legal], [odds.get(action.get('action_id'), 0.0) for action in legal], how='mix')


def from_plan(plan):
    """콤보 계획(``ai_combo.ComboPlan``)."""
    route = [str(step[0]) for step in plan.route]
    return {'kind': 'combo', 'how': 'plan', 'damage': int(round(plan.damage)), 'route': route} if route or plan.damage else None
