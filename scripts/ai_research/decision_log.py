"""기본 AI(또는 프로필)의 결정 기록: 한 덱(p1)이 모든 조합에서 무엇을 골랐는지 모아 요약한다.

    python scripts/ai_research/decision_log.py --deck 35 --games 4
    python scripts/ai_research/decision_log.py --deck 35 --profile docs/characters/profiles/viola_35.toml --games 4
    python scripts/ai_research/decision_log.py --summary .temp/ai-research/log/35_default_g0-4.jsonl

- 판마다 p1의 모든 결정(레디·겟·캐치·콤보·효과 선택)을 ``.temp/ai-research/log/``에 JSONL로 남긴다.
- 요약: 승률, 레디·캐치·겟 카드별 횟수(레디는 그 판 승률), 콤보 시작 횟수,
  효과 선택(결정 종류·능력 ID·최소/최대 장수·고른 것)별 횟수.
  "N장까지" 선택에서 0장만 고르거나 늘 거절하는 효과가 프로필 후보다(비올라 프렐류드 회수 15/15 등).
- 능력 ID는 프로필 ``[[effect]] ability``에, 결정 종류는 ``decision``에 그대로 쓴다.
"""
import argparse
import contextlib
import io
import json
import os
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUNDLE = os.environ.get('AI_RESEARCH_BUNDLE') or str(ROOT / '.temp' / 'value-net' / 'bundle_v3.json')
WORK = ROOT / '.temp' / 'ai-research' / 'log'
_BUNDLE = {}


def _setup():
    sys.path.insert(0, str(ROOT / 'LumenGG'))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'LumenGG.test_settings')
    with contextlib.redirect_stdout(io.StringIO()):
        import django
        django.setup()


def _init(bundle_path, profile_path):
    _setup()
    from battlelog.ai_bundle import bundle_ruleset
    from battlelog.game.ai_profile import parse_profile_text

    bundle = json.loads(Path(bundle_path).read_text(encoding='utf-8'))
    profiles = {}
    if profile_path:
        profiles['p1'] = {
            'id': None, 'name': Path(profile_path).name, 'deck_id': 0,
            **parse_profile_text(Path(profile_path).read_text(encoding='utf-8')),
        }
    _BUNDLE.update(pairs=bundle['pairs'], weights=bundle['weights'], ruleset=bundle_ruleset(bundle), profiles=profiles)


def _state_values(player):
    values = {}
    for name, entry in (player.get('passive_state') or {}).items():
        if isinstance(entry, dict):
            values[name] = entry.get('count') if 'count' in entry else entry.get('value')
        else:
            values[name] = entry
    return values


def _code_of(engine, instance_id):
    for player in engine.state['players'].values():
        for cards in (player.get('zones') or {}).values():
            for card in cards or []:
                if isinstance(card, dict) and card.get('instance_id') == instance_id:
                    return card.get('code')
    return None


def _play_details(engine, action, entry):
    """플레이 방식 보고서(play_report.py)용: 레디 프레임, 캐치 프레임, 콤보 루트, 상대 상태."""
    kind = action.get('type')
    payload = action.get('payload') or {}
    entry['rival_state'] = _state_values(engine.state['players']['p2'])
    if kind == 'ready_card':
        card = action.get('card') or {}
        wanted = payload.get('card_instance_id') or card.get('instance_id')
        real = next((item for item in engine.state['players']['p1']['zones'].get('hand') or []
                     if item.get('instance_id') == wanted), None)
        if real is not None:
            entry['frame'] = engine.card_stat(real, 'frame', 'p1', include_fp=True)
    elif kind == 'play_catch_card':
        catch = engine.engine_state.get('catch') or {}
        entry['catch'] = {
            'max_speed': catch.get('max_speed'), 'source': catch.get('source'),
            'speed': payload.get('choice_speed'), 'random': bool(payload.get('random_pick')),
        }
    elif kind and 'combo' in kind and kind not in ('end_combo', 'cancel_combo_first'):
        combo = engine.engine_state.get('combo') or {}
        ids = (payload.get('proposal') or {}).get('card_instance_ids') or payload.get('card_instance_ids') or []
        if not ids and payload.get('card_instance_id'):
            ids = [payload['card_instance_id']]
        entry['combo'] = {
            'source': _code_of(engine, combo.get('source')) if combo.get('source') else None,
            'cards': [_code_of(engine, item) for item in ids],
            'context': combo.get('use_context'),
        }


def play(job):
    from battlelog.game.ai_audit import AuditRecorder, run_audit_game

    label, game = job
    log = []

    class Recorder(AuditRecorder):
        def before(self, engine, side, observation, decision):
            if decision and side == 'p1':
                action = decision.action
                players = engine.state['players']
                me = players['p1']
                pending = engine.engine_state.get('pending_decision') or {}
                entry = {
                    'turn': engine.state.get('turn'), 'type': action.get('type'),
                    'code': (action.get('card') or {}).get('code'),
                    'hp': [me['hp'], players['p2']['hp']], 'fp': [me['fp'], players['p2']['fp']],
                    'state': _state_values(me),
                    'hand': [card.get('code') for card in me['zones'].get('hand') or []],
                    'lumen': [card.get('code') for card in me['zones'].get('lumen') or []],
                }
                if action.get('type') == 'submit_decision':
                    entry.update(
                        kind=pending.get('kind'), ability=(pending.get('source') or {}).get('ability_id'),
                        prompt=(pending.get('prompt') or pending.get('title') or '')[:80],
                        minimum=action.get('minimum'), maximum=action.get('maximum'),
                        options=[option.get('label') or option.get('id') for option in action.get('options') or []][:12],
                        selected=(decision.selections or {}).get('selected'),
                    )
                _play_details(engine, action, entry)
                if decision.details and decision.details.get('probabilities'):
                    entry['probabilities'] = decision.details['probabilities']
                log.append(entry)
            super().before(engine, side, observation, decision)

    winner, reason = run_audit_game(
        _BUNDLE['pairs'][label]['state'], _BUNDLE['ruleset'], weights=_BUNDLE['weights'],
        profiles=_BUNDLE['profiles'], seed=f'audit-{label}-{game}', recorder=Recorder(keep_observation=False),
    )
    return {'pair': label, 'game': game, 'winner': winner, 'reason': reason,
            'names': _BUNDLE['pairs'][label]['names'], 'log': log}


def _option_label(selected, options):
    """Readable choice: accept/decline as is, card picks as their count."""
    if not selected:
        return '0장'
    if all(str(item) in ('accept', 'decline') for item in selected):
        return ','.join(selected)
    return f'{len(selected)}장'


def summarize(path):
    games = [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]
    wins = sum(game['winner'] == 'p1' for game in games)
    turns = [max([entry['turn'] or 0 for entry in game['log']] or [0]) for game in games]
    print(f'{path}\n판 {len(games)}  p1 승 {wins} ({wins / max(1, len(games)):.3f})  평균 {sum(turns) / max(1, len(turns)):.1f}턴')
    print('끝난 이유:', Counter(game['reason'] for game in games).most_common(4))
    ready, ready_wins, catch, get, kinds = Counter(), Counter(), Counter(), Counter(), Counter()
    choices = defaultdict(Counter)
    for game in games:
        won = game['winner'] == 'p1'
        for entry in game['log']:
            kinds[entry['type']] += 1
            if entry['type'] == 'ready_card':
                ready[entry['code']] += 1
                ready_wins[entry['code']] += won
            elif entry['type'] == 'play_catch_card':
                catch[entry['code']] += 1
            elif entry['type'] == 'select_get_card':
                get[entry['code']] += 1
            elif entry['type'] == 'submit_decision' and entry.get('kind') != 'hand_limit_discard':
                key = (entry.get('kind'), entry.get('ability'), f"{entry.get('minimum')}~{entry.get('maximum')}", entry.get('prompt') or '')
                choices[key][_option_label(entry.get('selected'), entry.get('options'))] += 1
    print('결정 종류:', kinds.most_common())
    print('콤보 시작:', kinds.get('select_combo_first', 0), ' 콤보 이음:', kinds.get('select_combo_followup', 0))
    print('레디(횟수, 그 판 승률):', ', '.join(f'{code} {n} ({ready_wins[code] / n:.2f})' for code, n in ready.most_common()))
    print('캐치:', catch.most_common())
    print('겟:', get.most_common(15))
    print('효과 선택(종류 | 능력 | 최소~최대 | 문구 => 고른 것):')
    for (kind, ability, span, prompt), counter in sorted(choices.items(), key=lambda item: -sum(item[1].values())):
        print(f'  {sum(counter.values()):4d}  {kind} | {ability} | {span} | {prompt[:50]} => {dict(counter.most_common(4))}')


def main():
    # 도움말(-h)도 cp949 콘솔에서 깨지지 않게 먼저 UTF-8로 바꾼다.
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--deck', help='p1 덱 id(묶음 기준)')
    parser.add_argument('--profile', help='p1 프로필 TOML. 없으면 기본 프로필')
    parser.add_argument('--games', type=int, default=4, help='조합당 판 수(기본 4)')
    parser.add_argument('--first-game', type=int, default=0)
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--bundle', default=DEFAULT_BUNDLE)
    parser.add_argument('--summary', help='이미 모은 JSONL을 요약만 한다')
    args = parser.parse_args()
    if args.summary:
        summarize(args.summary)
        return
    if not args.deck:
        parser.error('--deck 또는 --summary가 필요합니다.')
    bundle = json.loads(Path(args.bundle).read_text(encoding='utf-8'))
    labels = [label for label in bundle['pairs'] if label.split(':')[0] == str(args.deck)]
    del bundle
    if not labels:
        raise SystemExit(f'묶음에 p1 덱 {args.deck}인 조합이 없습니다.')
    jobs = [(label, game) for label in labels for game in range(args.first_game, args.first_game + args.games)]
    WORK.mkdir(parents=True, exist_ok=True)
    name = Path(args.profile).stem if args.profile else 'default'
    out = WORK / f'{args.deck}_{name}_g{args.first_game}-{args.games}.jsonl'
    print(f'결정 기록: {len(labels)}개 조합 × {args.games}판 → {out}', flush=True)
    with Pool(args.workers, initializer=_init, initargs=(args.bundle, args.profile)) as pool:
        with out.open('w', encoding='utf-8') as fh:
            for result in pool.imap_unordered(play, jobs):
                fh.write(json.dumps(result, ensure_ascii=False) + '\n')
    summarize(out)


if __name__ == '__main__':
    main()
