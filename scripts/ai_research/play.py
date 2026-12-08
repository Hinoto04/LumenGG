"""Claude가 p1 좌석을 직접 두는 하네스. 상대(p2)는 기존 AI(choose_action, 기본 프로필).

    python scripts/ai_research/play.py --as delphi new 33:25 --game 0   # 새 판 (묶음의 조합 33:25, 판 번호 0)
    python scripts/ai_research/play.py --as delphi show                  # 현재 국면과 합법 수(기존 AI 추천 포함)
    python scripts/ai_research/play.py --as delphi move 3 [--sel a,b] [--why "이유"]
    python scripts/ai_research/play.py --as delphi move ai [--why ...]   # 기존 AI(p1 기본 프로필)의 수를 그대로
    python scripts/ai_research/play.py --as delphi autoplay              # 남은 수를 기존 AI로 끝까지
    python scripts/ai_research/play.py --as delphi battle                # 마지막 배틀의 이벤트
    python scripts/ai_research/play.py --as delphi log                   # 이 판의 기록

``--as``는 작업 폴더 이름이다. 세션(캐릭터)마다 다르게 주면 동시에 여러 판을 둘 수 있다.
상태는 ``.temp/ai-research/<이름>/current.pkl``, 기록은 ``.temp/ai-research/<이름>/games/<판>.jsonl``.
묶음은 ``--bundle`` 또는 환경 변수 ``AI_RESEARCH_BUNDLE``(기본 ``.temp/value-net/bundle_v3.json``).
묶음 만들기와 조합 번호(덱 id)는 ``docs/characters/README.md`` 참고.
"""
import argparse
import copy
import json
import os
import pickle
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'LumenGG'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'LumenGG.test_settings')
import io, contextlib  # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    import django  # noqa: E402
    django.setup()
from django.utils import timezone  # noqa: E402

from battlelog.ai_bundle import bundle_ruleset, read_bundle  # noqa: E402
from battlelog.game.ai import choose_action  # noqa: E402
from battlelog.game.ai_decisions import annotate_effect_codes  # noqa: E402
from battlelog.game.ai_outcomes import build_ready_evaluator  # noqa: E402
from battlelog.game.engine import AutomaticGameEngine  # noqa: E402

DEFAULT_BUNDLE = os.environ.get('AI_RESEARCH_BUNDLE') or str(ROOT / '.temp' / 'value-net' / 'bundle_v3.json')
ME, RIVAL = 'p1', 'p2'
STATE = GAMES = None  # main()에서 --as로 정한다


def set_workdir(name):
    global STATE, GAMES
    work = ROOT / '.temp' / 'ai-research' / name
    work.mkdir(parents=True, exist_ok=True)
    STATE, GAMES = work / 'current.pkl', work / 'games'
AUTO_PROMPTS = ('가드 판정이 <-7> 이상이라면',)


def ai_decision(engine, side, weights, profile=None, index=0, seed='claude'):
    observation = annotate_effect_codes(engine.observe(side, include_memory=True), engine.ruleset, judge=True)
    evaluator = build_ready_evaluator(engine, observation, side, mode='table', weights=weights, profile=profile,
                                      engine_cells=False)
    decision = choose_action(observation, side, weights=weights, seed=f'{seed}:{index}', profile=profile,
                             ready_evaluator=evaluator)
    return decision, observation


def meaningful(actions):
    return [a for a in actions if a.get('type') not in ('pause_clock', 'resume_clock', 'request_rewind', 'concede')]


def save(game):
    with open(STATE, 'wb') as fh:
        pickle.dump(game, fh)


def load():
    with open(STATE, 'rb') as fh:
        return pickle.load(fh)


def record(game, entry):
    GAMES.mkdir(exist_ok=True)
    with open(GAMES / f"{game['name']}.jsonl", 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + '\n')


def advance(game):
    """p1이 고를 것이 생기거나 판이 끝날 때까지 상대 AI 수와 시계를 진행한다."""
    engine = game['engine']
    for _ in range(500):
        if engine.engine_state.get('status') != 'running':
            return
        mine = meaningful(engine.observe(ME)['legal_actions'])
        if len(mine) == 1 and mine[0]['type'] == 'pass_phase' and not engine.engine_state.get('pending_decision'):
            game['index'] += 1
            engine.submit_action(ME, mine[0]['action_id'], None, command_id=f"auto-{game['index']}")
            continue
        pend = engine.engine_state.get('pending_decision') or {}
        if mine and pend.get('owner') == ME and any(k in (pend.get('prompt') or '') for k in AUTO_PROMPTS):
            game['index'] += 1
            d = engine_copy_decision(game)
            engine.submit_action(ME, d.action['action_id'], d.selections, command_id=f"auto-{game['index']}")
            record(game, {'event': 'auto', 'prompt': pend.get('prompt', '')[:60], 'selections': d.selections})
            continue
        if mine and pend.get('owner') == ME and pend.get('kind') == 'effect_order':
            opts = pend.get('options') or []
            pick = next((o for o in opts if '스탠스' in (o.get('label') or '')), None)
            if pick:
                game['index'] += 1
                engine.submit_action(ME, mine[0]['action_id'], {'selected': [pick['id']]}, command_id=f"auto-{game['index']}")
                continue
        if mine:
            return
        game['index'] += 1
        decision, _ = ai_decision(engine, RIVAL, game['weights'], index=game['index'], seed=game['seed'])
        if decision:
            engine.submit_action(RIVAL, decision.action['action_id'], decision.selections,
                                 command_id=f"rival-{game['index']}")
            continue
        clock = engine.engine_state.get('clock') or {}
        if clock.get('deadline') and not clock.get('paused'):
            engine.now = datetime.fromisoformat(clock['deadline']) + timedelta(milliseconds=1)
            engine.reconcile_clock()
            continue
        raise SystemExit('deadlock')


# ---------------- 출력 ----------------

def card_line(c):
    if not c:
        return '?'
    if c.get('hidden') or (c.get('face_up') is False and not c.get('name')):
        return '(뒷면)'
    t = c.get('type')
    if t == '공격':
        sp = f" [{c['special']}]" if c.get('special') else ''
        return f"{c.get('name')}({c.get('code')}) 공격 {c.get('frame')}속 {c.get('damage')} {c.get('pos')}{sp} H{c.get('hit')}/G{c.get('guard')}/C{c.get('counter')}"
    if t == '수비':
        return f"{c.get('name')}({c.get('code')}) 수비 상{c.get('g_top') or '-'}/중{c.get('g_mid') or '-'}/하{c.get('g_bot') or '-'}"
    return f"{c.get('name')}({c.get('code')}) {t}"


def names(cards):
    return ', '.join(c.get('name') or '(뒷면)' for c in cards) or '-'


def counters(ps):
    if not ps:
        return ''
    keep = {k: v for k, v in ps.items() if not isinstance(v, (dict, list)) or v}
    return json.dumps(keep, ensure_ascii=False)[:300]


def event_text(ev):
    p = ev.get('payload') or {}
    t = ev.get('type')
    skip = {'command', 'clock_started', 'clock_paused', 'clock_resumed', 'clock_expired', 'decision_requested'}
    if t in skip:
        return None
    s = json.dumps(p, ensure_ascii=False)
    s = re.sub(r'"(instance_id|img|icon_img|id|card_id)": "[^"]*",? ?', '', s)
    return f"{ev.get('actor') or '-'} {t}: {s[:200]}"


def show(game, *, events=True):
    engine = game['engine']
    obs = engine.observe(ME, include_memory=True)
    st = obs['state']
    out = []
    es = obs['engine_status']
    if events:
        new = engine.events[game['seen']:]
        game['seen'] = len(engine.events)
        lines = [x for x in (event_text(e) for e in new) if x]
        if lines:
            out.append('── 지난 진행 ──')
            out += lines[-40:]
    out.append(f"══ 턴 {st['turn']} / {st['phase']} / 우선권 {st.get('priority_player')} / step {es['step']} ══")
    if es['status'] != 'running':
        out.append(f"판 종료: 승자 {es['winner']} ({es['reason']})")
        return '\n'.join(out)
    for side, label in ((ME, '나'), (RIVAL, '상대')):
        p = st['players'][side]
        z = p['zones']
        out.append(f"[{label}] {p['name']} HP {p['hp']} FP {p['fp']} 상태/카운터 {counters(p.get('passive_state'))}")
        if side == ME:
            out.append('  패:')
            out += [f"   - {card_line(c)}" for c in z.get('hand', [])]
            out.append(f"  리스트({len(z.get('list', []))}): {names(z.get('list', []))}")
        else:
            mem = obs.get('memory') or {}
            hand = mem.get('rival_hand') or []
            out.append(f"  패({mem.get('rival_hand_size')}장, 기억):")
            out += [f"   - {card_line(c)}" for c in hand]
            if mem.get('rival_ready_pool'):
                out.append(f"  (레디 전 패 후보: {names(mem['rival_ready_pool'])})")
            out.append(f"  리스트({len(z.get('list', []))}): {names(z.get('list', []))}")
        for zone in ('battle', 'lumen', 'ultimate', 'break', 'side'):
            cards = z.get(zone) or []
            if cards and not (zone == 'side' and side == RIVAL):
                out.append(f"  {zone}: {names(cards)}")
        states = p.get('states') or st.get('states', {}).get(side)
        if states:
            out.append(f"  states: {states}")
    combo = st.get('combo')
    if combo:
        out.append(f"콤보: {json.dumps(combo, ensure_ascii=False)[:300]}")
    pd = obs.get('pending_decision')
    if pd:
        out.append(f"결정 요청: {pd.get('prompt')} (kind={pd.get('kind')}, min={pd.get('min')}, max={pd.get('max')})")
        for o in pd.get('options') or []:
            label = o.get('label') or card_line(o.get('card') or o)
            out.append(f"   옵션 {o.get('id')}: {label}")
    out.append('── 합법 수 ──')
    acts = meaningful(obs['legal_actions'])
    game['actions'] = acts
    for i, a in enumerate(acts, 1):
        cards = (a.get('ui') or {}).get('cards') or []
        extra = ''
        out.append(f" {i}. [{a['type']}] {a.get('label')}{extra}")
    # 기존 AI의 추천
    try:
        ai = engine_copy_decision(game)
        if ai:
            idx = next((i for i, a in enumerate(acts, 1) if a['action_id'] == ai.action['action_id']), '?')
            out.append(f"(기존 AI 추천: {idx}번 {ai.action.get('label')} sel={ai.selections})")
    except Exception as exc:  # noqa: BLE001
        out.append(f'(AI 추천 실패: {exc})')
    return '\n'.join(out)


def engine_copy_decision(game):
    decision, _ = ai_decision(game['engine'], ME, game['weights'], index=game['index'], seed=game['seed'] + 'me')
    return decision


def snapshot(game):
    st = game['engine'].observe(ME)['state']
    return {k: (st['players'][k]['hp'], st['players'][k]['fp']) for k in (ME, RIVAL)} | {'turn': st['turn'],
                                                                                         'phase': st['phase']}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--as', dest='workdir', default='default', help='작업 폴더 이름(세션·캐릭터마다 다르게)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('new')
    n.add_argument('pair')
    n.add_argument('--bundle', default=DEFAULT_BUNDLE)
    n.add_argument('--game', type=int, default=0)
    n.add_argument('--name')
    sub.add_parser('show')
    m = sub.add_parser('move')
    m.add_argument('choice')
    m.add_argument('--sel', default=None, help='선택 옵션 id(쉼표)')
    m.add_argument('--why', default='')
    sub.add_parser('log')
    sub.add_parser('battle')
    sub.add_parser('autoplay')
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    set_workdir(args.workdir)

    if args.cmd == 'new':
        bundle = read_bundle(args.bundle)
        seed = f'claude-{args.pair}-{args.game}'
        engine = AutomaticGameEngine(copy.deepcopy(bundle['pairs'][args.pair]['state']), bundle_ruleset(bundle),
                                     version=1, now=timezone.now(), events=[], seed=seed)
        name = args.name or f"{args.pair.replace(':', '-')}_g{args.game}_{datetime.now():%H%M%S}"
        game = {'engine': engine, 'weights': bundle['weights'], 'seed': seed, 'index': 0, 'seen': 0,
                'name': name, 'pair': args.pair, 'actions': []}
        record(game, {'event': 'new', 'pair': args.pair, 'game': args.game, 'names': bundle['pairs'][args.pair]['names']})
        advance(game)
        print(show(game))
        save(game)
        return
    game = load()
    if args.cmd == 'show':
        print(show(game, events=False))
        save(game)
        return
    if args.cmd == 'autoplay':
        engine = game['engine']
        n = 0
        while engine.engine_state.get('status') == 'running':
            d = engine_copy_decision(game)
            game['index'] += 1
            engine.submit_action(ME, d.action['action_id'], d.selections, command_id=f"autoplay-{game['index']}")
            advance(game)
            n += 1
        st = engine.engine_state
        record(game, {'event': 'autoplay', 'moves': n})
        record(game, {'event': 'end', 'winner': st.get('winner'), 'reason': st.get('reason')})
        print(show(game, events=False))
        save(game)
        return
    if args.cmd == 'battle':
        ev = game['engine'].events
        idx = [i for i, e in enumerate(ev) if e['type'] == 'battle_revealed'][-1]
        for e in ev[idx:]:
            if e['type'] in ('battle_revealed', 'battle_judged', 'effect_resolved', 'catch_declared', 'combo_card_used', 'damage_dealt', 'fp_changed'):
                pl = json.dumps(e['payload'], ensure_ascii=False)
                pl = re.sub(r'"(card_instance_id|card_id|img|icon_img|body|text)": ("[^"]*"|\d+),? ?', '', pl)
                print(e['actor'], e['type'], pl[:600])
        return
    if args.cmd == 'log':
        print((GAMES / f"{game['name']}.jsonl").read_text(encoding='utf-8'))
        return
    engine = game['engine']
    acts = meaningful(engine.observe(ME)['legal_actions'])
    if args.choice == 'ai':
        decision = engine_copy_decision(game)
        action, selections, source = decision.action, decision.selections, 'ai'
    else:
        if args.choice.isdigit():
            action = acts[int(args.choice) - 1]
        else:
            hits = [a for a in acts if args.choice in (a.get('label') or '')]
            if len(hits) != 1:
                raise SystemExit(f'수 이름이 {len(hits)}개와 맞음: ' + ' / '.join(a.get('label') or '' for a in hits))
            action = hits[0]
        selections = None
        if args.sel is not None:
            selections = {'selected': [s for s in args.sel.split(',') if s]}
        source = 'claude'
        if selections is None:
            # 선택이 필요한 수는 기존 AI의 선택 규칙으로 채운다(필요하면 --sel로 덮어씀).
            from battlelog.game.ai import _decision_selections
            obs = annotate_effect_codes(engine.observe(ME, include_memory=True), engine.ruleset, judge=True)
            selections = _decision_selections(obs, action, role=ME)
    ai = engine_copy_decision(game)
    before = snapshot(game)
    game['index'] += 1
    engine.submit_action(ME, action['action_id'], selections, command_id=f"me-{game['index']}")
    advance(game)
    record(game, {'event': 'move', 'source': source, 'type': action['type'], 'label': action.get('label'),
                  'cards': [c.get('name') for c in (action.get('ui') or {}).get('cards') or []],
                  'selections': selections, 'ai_label': ai.action.get('label') if ai else None,
                  'agree': bool(ai and ai.action['action_id'] == action['action_id']), 'why': args.why,
                  'before': before, 'after': snapshot(game)})
    print(show(game))
    st = engine.engine_state
    if st.get('status') != 'running':
        record(game, {'event': 'end', 'winner': st.get('winner'), 'reason': st.get('reason')})
    save(game)


if __name__ == '__main__':
    main()
