"""기록된 콤보를 지금 룰셋·엔진에서 다시 세워 보고, 같은 손패에서 더 나은 콤보를 찾는다.

``player_combos.py``가 만든 ``combos.jsonl``의 한 줄과 리플레이 보관 사본만 읽는다. DB에 붙지 않는다.
룰셋은 ``.temp/ai-research/human/ruleset_current.json``(운영 중인 ``RulesetRelease.snapshot`` 사본)에서 읽는다.

- ``follow(Lab(row))``  기록대로 두고 콤보와 데미지를 재현한다.
- ``search(engine, side)``  콤보를 여는 순간부터 데미지가 큰 콤보를 찾는다.
- ``verify(row, route)``  정한 루트가 그 국면에서 이어지는지 확인한다. 카드를 여러 장 고르는 효과는 일부 조합만
  보므로 ``None``이 「불가능」을 뜻하지는 않는다. ``tweak``으로 손패·카운터를 바꿔 조건을 잴 수 있다.

대전 도중의 지속 효과(이번 게임 동안 등)는 리플레이에 없어 옮기지 못한다. 재현한 데미지가 기록과 다르면 그 표본은 쓰지 않는다.
"""
import copy
import json
import lzma
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'LumenGG'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'LumenGG.test_settings')
import contextlib  # noqa: E402
import io  # noqa: E402
import django  # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    django.setup()
from battlelog.automatic_services import initialize_automatic_scenario_document  # noqa: E402
from battlelog.game.engine import AutomaticGameEngine  # noqa: E402
from player_combos import ARCHIVE, merged_events  # noqa: E402

RULESET = ROOT / '.temp' / 'ai-research' / 'human' / 'ruleset_current.json'
COMBO_ACTIONS = ('select_combo_first', 'select_combo_followup', 'play_combo_card', 'play_combo_pair', 'play_combo_sequence')


class Shared(dict):
    _automatic_immutable_ruleset = True


_cache = {}


def ruleset():
    if 'rules' not in _cache:
        _cache['rules'] = Shared(json.loads(RULESET.read_text(encoding='utf-8')))
    return _cache['rules']


def index():
    if 'index' not in _cache:
        lines = (ARCHIVE / 'index.jsonl').read_text(encoding='utf-8').splitlines()
        _cache['index'] = {meta['id']: meta for meta in map(json.loads, filter(None, lines))}
    return _cache['index']


def position(row):
    """콤보가 나온 배틀의 공개 직전 배치와, 그 배틀에서 사람이 한 선택들."""
    meta = index()[row['record']]
    frames = json.loads(lzma.decompress((ARCHIVE / meta['file']).read_bytes()))['frames']
    events, before = merged_events(frames)
    side, other = row['side'], 'p2' if row['side'] == 'p1' else 'p1'
    wanted = [(card['code'], card['damage']) for card in row['route']]
    reveal, found, used, codes = None, None, [], {}
    for number, event in enumerate(events):
        payload = event.get('payload') or {}
        if payload.get('card_instance_id') and payload.get('card_code'):
            codes[payload['card_instance_id']] = payload['card_code']
        if event['type'] == 'battle_revealed':
            reveal, used = number, []
        elif event['type'] == 'combo_started' and event['actor'] == side:
            used = []
        elif event['type'] == 'combo_card_used' and event['actor'] == side:
            used.append((codes.get(payload['card_instance_id']), payload.get('damage')))
            if used == wanted:
                found = (reveal, number)
                break
    if not found:
        raise LookupError('기록에서 콤보를 다시 찾지 못했다')
    reveal, end = found
    while end < len(events) and events[end]['type'] not in ('phase_started', 'battle_revealed'):
        end += 1
    battle = events[reveal:end]
    frame = frames[before[events[reveal]['id']]]
    own = frame[side]['state']
    state = copy.deepcopy({key: value for key, value in own.items() if key != 'engine'})
    if other in frame:
        state['players'][other] = copy.deepcopy(frame[other]['state']['players'][other])
    cards = ruleset()['cards']
    for owner in ('p1', 'p2'):
        shown = events[reveal]['payload'][owner]
        zones = state['players'][owner]['zones']
        ready = None
        for zone, content in zones.items():
            kept = []
            for card in content:
                if card.get('instance_id') == shown['card_instance_id']:
                    ready = card
                elif card.get('code') or card.get('kind') == 'character':
                    kept.append(card)
                elif zone == 'hand':  # 가려진 AI 손패: 콤보와 상관없는 자리 채움
                    filler = copy.deepcopy(cards['ST1-011'])
                    filler.update(instance_id=f'{owner}-filler-{len(kept)}', owner=owner, zone='hand', kind='card')
                    kept.append(filler)
            zones[zone] = kept
        if ready is None:
            ready = {**copy.deepcopy(cards[shown['card_code']]), 'instance_id': shown['card_instance_id'],
                     'kind': 'card', 'owner': owner, 'card_id': shown['card_id']}
        ready.pop('hidden', None)
        ready['zone'] = 'battle'
        zones['battle'] = [ready]
    return state, battle


class Lab:
    """한 배틀을 이끄는 재생기. ``script``는 사람이 한 선택(결정·캐치·콤보)의 순서."""

    def __init__(self, row, *, tweak=None):
        self.row, self.side = row, row['side']
        self.other = 'p2' if self.side == 'p1' else 'p1'
        state, battle = position(row)
        if tweak:
            tweak(state, self.side, self.other)
        self.decisions = {
            side: [event['payload'] for event in battle if event['type'] == 'decision_resolved' and event['actor'] == side]
            for side in ('p1', 'p2')}
        self.catches = {side: [event['payload']['card_instance_id'] for event in battle if event['type'] == 'card_moved'
                               and event['actor'] == side and event['payload'].get('reason') == 'catch'] for side in ('p1', 'p2')}
        speeds, self.route, firsts = {}, [], {}
        frames = {card.get('instance_id'): card.get('frame') for zone in state['players'][self.side]['zones'].values() for card in zone}
        for event in battle:
            payload = event['payload']
            if event['actor'] != self.side:
                continue
            if event['type'] == 'combo_first_selected':
                firsts[payload['card_instance_id']] = payload.get('combo_speed')
            elif event['type'] == 'speed_fixed':
                speeds[payload['card_instance_id']] = payload.get('speed')
            elif event['type'] == 'combo_card_used':
                key = payload['card_instance_id']
                self.route.append((key, firsts.pop(key, None) or speeds.pop(key, None) or frames.get(key)))
        rules = ruleset()
        document = initialize_automatic_scenario_document(
            state, SimpleNamespace(snapshot=rules, version='lab'), seed='combo-lab', phase='battle',
            priority_player=state.get('priority_player') or self.side,
            settings={'rewind_enabled': False, 'combo_research': True})
        self.engine = AutomaticGameEngine(document['state'], rules, events=document['events'], seed='combo-lab')


def clone(engine):
    copied = AutomaticGameEngine(engine.state, engine.ruleset, version=engine.version, now=engine.now, seed=engine.seed)
    copied.events = list(engine.events)
    return copied


def actions(engine, side):
    return [action for action in engine.legal_actions(side)
            if action['type'] not in ('concede', 'pause_clock', 'resume_clock', 'request_rewind')]


def submit(engine, side, action, selected=None):
    engine.submit_action(side, action['action_id'], {} if selected is None else {'selected': selected}, command_id='lab')


def default_selection(action):
    """기록에 없는 선택: 발동하지 않고, 꼭 골라야 하면 앞에서부터 고른다."""
    options = [str(option['id']) for option in action.get('options') or []]
    if 'decline' in options:
        return ['decline']
    return options[:int(action.get('minimum') or 0)]


def recorded_selection(engine, action, queue):
    """기록한 선택을 지금 선택지에서 찾는다. 효과 순서·토큰 id는 판마다 달라 카드와 이름으로 맞춘다."""
    pending = engine.engine_state.get('pending_decision') or {}
    options = action.get('options') or pending.get('options') or []
    ids = {str(option['id']) for option in options}
    labels = {}
    for option in options:
        if pending.get('kind') == 'effect_order':
            labels.setdefault(('order', option.get('card_instance_id')), str(option['id']))
        labels.setdefault((option.get('card_instance_id'), option.get('label')), str(option['id']))
        labels.setdefault(option.get('label'), str(option['id']))
    for number, payload in enumerate(queue[:4]):
        if payload.get('kind') != pending.get('kind'):
            continue
        chosen, details = [], payload.get('selected_options') or []
        for position, item in enumerate(payload.get('selected') or []):
            detail = details[position] if position < len(details) else {}
            chosen.append(str(item) if str(item) in ids else labels.get(
                (detail.get('card_instance_id'), detail.get('label'))) or labels.get(detail.get('label'))
                          or labels.get(('order', detail.get('card_instance_id'))))
        if None in chosen or len(set(chosen)) < int(action.get('minimum') or 0):
            continue
        del queue[:number + 1]
        return chosen
    return default_selection(action)


def damage(engine, side, start=0):
    return sum(int(event['payload'].get('amount') or 0) for event in engine.events[start:]
               if event['type'] == 'damage_dealt' and event['actor'] == side and event['payload'].get('target') != side)


def done(engine):
    return engine.engine_state.get('status') != 'running' or engine.state.get('phase') != 'battle'


def used_route(engine, side):
    names, result, firsts, fixed = {}, [], {}, {}
    for player in engine.state['players'].values():
        for zone in player['zones'].values():
            for card in zone:
                names[card.get('instance_id')] = (card.get('name'), card.get('frame'))
    for event in engine.events:
        payload = event['payload']
        if event['actor'] != side:
            continue
        key = payload.get('card_instance_id')
        if event['type'] == 'combo_started':
            result = []
        elif event['type'] == 'combo_first_selected':
            firsts[key] = payload.get('combo_speed')
        elif event['type'] == 'speed_fixed':
            fixed[key] = payload.get('speed')
        elif event['type'] == 'combo_card_used':
            name, frame = names.get(key, ('?', None))
            speed = firsts.pop(key, None) or fixed.pop(key, None) or frame
            result.append(name if speed == frame else f'{name} ({speed}속도)')
    return result


def follow(lab, *, limit=250):
    """기록대로 둔다. ``(끝난 엔진, 콤보에서 카드를 고르기 직전 엔진들)``."""
    engine, side = lab.engine, lab.side
    queues = {key: list(value) for key, value in lab.decisions.items()}
    catches = {key: list(value) for key, value in lab.catches.items()}
    route, starts = list(lab.route), []
    for _ in range(limit):
        if done(engine):
            break
        moved = False
        for actor in (side, lab.other):
            choices = actions(engine, actor)
            if not choices:
                continue
            kinds = {action['type'] for action in choices}
            moved = True
            if 'submit_decision' in kinds:
                action = next(item for item in choices if item['type'] == 'submit_decision')
                submit(engine, actor, action, recorded_selection(engine, action, queues[actor]))
            elif kinds & {'play_catch_card', 'decline_catch'}:
                pick = next((item for item in choices if item['type'] == 'play_catch_card' and catches[actor]
                             and item['payload'].get('card_instance_id') == catches[actor][0]), None)
                if pick:
                    catches[actor].pop(0)
                submit(engine, actor, pick or next(item for item in choices if item['type'] == 'decline_catch'))
            elif actor == side and kinds & set(COMBO_ACTIONS):
                if not kinds & {'cancel_combo_first'}:
                    starts.append(clone(engine))
                pick = pick_combo(choices, route)
                if pick is None:
                    pick = next((item for item in choices if item['type'] == 'end_combo'), None)
                    if pick is None:
                        return engine, starts
                else:
                    if pick['type'] == 'select_combo_first':
                        pass
                    elif pick['type'] == 'select_combo_followup':
                        route = route[2:]
                    else:
                        route = route[len(pick['payload'].get('card_instance_ids') or [1]):]
                submit(engine, actor, pick)
            elif 'end_combo' in kinds:
                submit(engine, actor, next(item for item in choices if item['type'] == 'end_combo'))
            else:
                moved = False
                continue
            break
        if not moved:
            break
    return engine, starts


def pick_combo(choices, route):
    if not route:
        return None
    best = None
    for item in choices:
        if item['type'] not in COMBO_ACTIONS:
            continue
        payload = item['payload']
        ids = payload.get('card_instance_ids') or [payload.get('card_instance_id')]
        speeds = payload.get('combo_speeds') or [payload.get('combo_speed') or payload.get('choice_speed')]
        target = route
        if item['type'] == 'select_combo_followup' and len(ids) == 1:
            target = route[1:]
        if [key for key, _speed in target[:len(ids)]] != list(ids):
            continue
        wrong = sum(want is not None and want != got for (_key, want), got in zip(target, speeds))
        cost = (wrong, any(payload.get('ignore_damage_penalty') or [])if isinstance(payload.get('ignore_damage_penalty'), list) else 0)
        if best is None or cost < best[0]:
            best = (cost, item)
    return best and best[1]


def settle(engine, side):
    """콤보를 더 잇지 않고 배틀을 마저 끝낸다(콤보 타임 종료 시 효과까지)."""
    for _ in range(60):
        if done(engine):
            return
        for actor in PLAYERS:
            choices = actions(engine, actor)
            action = next((item for item in choices if item['type'] in ('submit_decision', 'end_combo', 'decline_catch')), None)
            if action is None:
                continue
            submit(engine, actor, action, default_selection(action) if action['type'] == 'submit_decision' else None)
            break
        else:
            return


PLAYERS = ('p1', 'p2')


def branches(engine, side):
    """지금 고를 수 있는 다음 수: ``(행동, 선택)``. 상대의 선택은 발동하지 않는 쪽 하나만 본다."""
    other = 'p2' if side == 'p1' else 'p1'
    for actor in (side, other):
        choices = actions(engine, actor)
        decision = next((item for item in choices if item['type'] == 'submit_decision'), None)
        if decision:
            if actor == other:
                return [(actor, decision, default_selection(decision))]
            pending = engine.engine_state.get('pending_decision') or {}
            options = [str(option['id']) for option in decision.get('options') or pending.get('options') or []]
            low, high = int(decision.get('minimum') or 0), int(decision.get('maximum') or 1)
            if pending.get('kind') == 'effect_order':
                return [(actor, decision, options[:max(low, 1)])]
            picks = [options[:low]] if low != 1 else []
            picks += [[option] for option in options[:6]] if low <= 1 else []
            if high > max(low, 1):
                picks.append(options[:high])
            unique = []
            for pick in picks:
                if pick not in unique:
                    unique.append(pick)
            return [(actor, decision, pick) for pick in unique]
        moves = [(actor, item, None) for item in choices if item['type'] in COMBO_ACTIONS]
        if actor == side and moves:
            return moves
    return []


def search(start, side, *, beam=30, seconds=40, moves=branches):
    """콤보를 여는 순간부터 데미지가 큰 콤보를 너비를 제한해 찾는다. ``{루트: (데미지, 이벤트)}``."""
    import time
    began, base = time.time(), damage(start, side)
    opponent = start.state['players']['p2' if side == 'p1' else 'p1']
    opponent['hp'] = max(opponent['hp'], 6000)  # 도중에 쓰러져 콤보가 끊기지 않게
    level, found, nodes = [start], {}, 0
    for _ in range(70):
        following, seen = [], set()
        for engine in level:
            if time.time() - began > seconds:
                return found, nodes, True
            for actor, action, selection in moves(engine, side):
                child = clone(engine)
                try:
                    submit(child, actor, action, selection)
                except Exception:  # 고를 수 없는 묶음 선택
                    continue
                nodes += 1
                route = tuple(used_route(child, side))
                dealt = damage(child, side)
                zones = child.state['players'][side]['zones']
                key = (route, dealt, action['type'], str(action['payload'].get('card_instance_id')), str(action['payload'].get('combo_speed')),
                       tuple(sorted(card.get('instance_id') or '' for card in zones['hand'])),
                       str({name: value.get('count', value.get('value')) for name, value in
                            child.state['players'][side]['passive_state'].items() if isinstance(value, dict)}),
                       str((child.engine_state.get('pending_decision') or {}).get('prompt')))
                if key in seen:
                    continue
                seen.add(key)
                if route and not child.is_waiting or (route and any(item['type'] == 'end_combo' for item in actions(child, side))):
                    final = clone(child)
                    settle(final, side)
                    total = damage(final, side)
                    if total > found.get(route, (0,))[0]:
                        found[route] = (total, total - base)
                if not done(child):
                    following.append((dealt + 40 * len(route), child))
        following.sort(key=lambda item: -item[0])
        kept, per_route = [], {}
        for _score, child in following:  # 한 루트가 자리를 다 차지하지 않게
            route = tuple(used_route(child, side))
            per_route[route] = per_route.get(route, 0) + 1
            if per_route[route] <= 4:
                kept.append(child)
            if len(kept) >= beam:
                break
        level = kept
        if not level:
            break
    return found, nodes, False


def verify(row, target, *, tweak=None, seconds=40):
    """``row``의 국면에서 ``target`` 루트를 그대로 이을 수 있으면 가장 큰 총 데미지, 못 이으면 ``None``."""
    lab = Lab(row, tweak=tweak)
    _engine, starts = follow(lab)
    if not starts:
        return None

    def only(engine, side):
        have = used_route(engine, side)
        options = branches(engine, side)
        if not options or options[0][1]['type'] == 'submit_decision':
            return options
        rest = target[len(have):]
        names = [item.split(' (')[0] for item in rest]
        first = (engine.engine_state.get('combo') or {}).get('initial_selection')
        want = 1 if first else 0
        kept = []
        for actor, action, selection in options:
            payload = action['payload']
            ids = payload.get('card_instance_ids') or [payload.get('card_instance_id')]
            labels = [engine._find_card(key).get('name') for key in ids if engine._find_card(key)]
            if labels and labels == names[want:want + len(labels)]:
                kept.append((actor, action, selection))
        return kept

    found, _nodes, _cut = search(starts[0], lab.side, seconds=seconds, moves=only)
    return (found.get(tuple(target)) or (None,))[0]
