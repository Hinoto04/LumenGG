"""사람이 둔 대전(보관한 리플레이)에서 결정을 뽑아 AI와 비교한다. DB에 붙지 않고 보관 사본만 읽는다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\human_decisions.py               # 추출 + 리포트 전체
    .venv\\Scripts\\python.exe scripts\\ai_research\\human_decisions.py --character 델피

입력
- 리플레이 보관 사본 ``.data/replays``(``scripts/replay_archive.py``가 매일 받아 온다).
- AI 쪽 비교 기준: ``decision_log.py`` 결정 기록(``.temp/ai-research/log/``). 운영 AI 덱이 있는 덱은 운영 프로필로 둔 기록,
  나머지는 기본 프로필 기록을 쓴다(``PRODUCTION_PROFILES``). 기록이 없는 캐릭터는 사람 쪽만 보여 준다
  (``decision_log.py --deck <id>``로 만든다).

출력(``.temp/ai-research/human/``)
- ``decisions.jsonl``: 사람 자리의 결정 한 줄씩(효과 선택·레디·겟·캐치·콤보). 시간 초과로 자동 선택된 것은 ``timed_out``.
- ``report.md``: ① AI 덱별 사람 상대 전적 ② 플레이어 Elo(사람 대 사람) ③ 캐릭터별 레디·겟 카드 비율(사람 대 AI)
  ④ 효과 선택 비교(능력 ID별 사람 대 AI). ④가 전문가 세션의 프로필 ``[[effect]]`` 규칙 후보다.

해석 주의
- 사람 결정은 실력 편차가 크다. 「상위」는 Elo 상위 절반 플레이어, 「이긴 판」은 그 판을 이긴 쪽의 결정만 센 것이다.
- 국면이 다르므로 같은 능력이라도 비율 차이는 후보일 뿐이다. 프로필에 넣기 전에 ``profile_ab.py``로 잰다.
- 보관 사본에는 개인정보가 없다(가명). 리포트에도 가명은 집계로만 쓴다.
"""
import argparse
import glob
import json
import lzma
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / '.data' / 'replays'
AI_LOGS = ROOT / '.temp' / 'ai-research' / 'log'
OUT = ROOT / '.temp' / 'ai-research' / 'human'
MIN_SAMPLES = 5
# 카드 코드 → 이름(리플레이 장면의 카드에서 모은다)
NAMES = {}


def choice_label(kind, selected, options):
    """고른 것을 사람·AI가 같은 기준으로 비교할 수 있게 줄인다(수락/거절, 분기 이름, 고른 장수)."""
    selected = list(selected or [])
    if selected and all(str(item) in ('accept', 'decline') for item in selected):
        return ','.join(selected)
    if not selected:
        return '0장'
    if kind == 'effect_branch' and options:
        labels = {option.get('id'): option.get('label') for option in options if isinstance(option, dict)}
        if all(item in labels for item in selected):
            return '/'.join(str(labels[item])[:20] for item in selected)
    return f'{len(selected)}장'


def load_records():
    index = ARCHIVE / 'index.jsonl'
    if not index.exists():
        raise SystemExit(f'보관 사본이 없습니다: {ARCHIVE} (scripts/replay_archive.py로 받는다)')
    return [json.loads(line) for line in index.read_text(encoding='utf-8').splitlines() if line.strip()]


def extract(meta):
    """한 판의 결정 목록과 덱 정보.

    사람 자리의 모든 결정(효과 선택·레디·겟·캐치·콤보)과, 캐치·콤보는 AI 자리 것도 함께(``who``로 구분) 뽑는다.
    AI 자리 결정은 사람 자리 장면에 공개된 것만 보인다(캐치·콤보 명령은 공개 이벤트).
    """
    data = json.loads(lzma.decompress((ARCHIVE / meta['file']).read_bytes()))
    controllers = meta['controllers']
    humans = {side for side in ('p1', 'p2') if controllers[side] == 'human'}
    pending = {}
    cards = {}
    decks = {}
    seen = set()
    events = []
    for frame in data['frames']:
        for seat, envelope in frame.items():
            state = (envelope or {}).get('state') or {}
            players = state.get('players') or {}
            for side in ('p1', 'p2'):
                player = players.get(side) or {}
                if player.get('deck_id') and side not in decks:
                    decks[side] = {'id': player.get('deck_id'), 'name': player.get('deck_name')}
                for zone, zone_cards in (player.get('zones') or {}).items():
                    for card in zone_cards or []:
                        if isinstance(card, dict) and card.get('instance_id') and card.get('code'):
                            cards[card['instance_id']] = card['code']
                            NAMES.setdefault(card['code'], card.get('name'))
            decision = envelope.get('pending_decision')
            if decision and decision.get('id'):
                pending[decision['id']] = decision
            for event in envelope.get('events') or []:
                key = event.get('id') or (seat, event.get('seq'))
                if key in seen:
                    continue
                seen.add(key)
                payload = event.get('payload') or {}
                if payload.get('card_instance_id') and payload.get('card_code'):
                    cards[payload['card_instance_id']] = payload['card_code']
                hands = {side: len(((players.get(side) or {}).get('zones') or {}).get('hand') or []) for side in ('p1', 'p2')}
                events.append((event.get('seq') or 0, event, state.get('turn'),
                               {side: ((players.get(side) or {}).get('hp'), (players.get(side) or {}).get('fp')) for side in ('p1', 'p2')},
                               hands))
    events.sort(key=lambda item: item[0])
    rows = []
    for index, (_seq, event, turn, stats, hands) in enumerate(events):
        actor = event.get('actor')
        if actor not in ('p1', 'p2'):
            continue
        rival_side = 'p2' if actor == 'p1' else 'p1'
        payload = event.get('payload') or {}
        kind = event.get('type')
        base = {
            'record': meta['id'], 'side': actor, 'who': controllers[actor], 'player': meta['players'][actor],
            'character': (meta['characters'][actor] or {}).get('name'),
            'rival': (meta['characters'][rival_side] or {}).get('name'),
            'vs_ai': len(humans) == 1, 'won': meta['winner'] == actor,
            'release': meta['ruleset_version'], 'turn': turn,
            'hp': [stats[actor][0], stats[rival_side][0]], 'fp': [stats[actor][1], stats[rival_side][1]],
            'hand': [hands[actor], hands[rival_side]],
        }
        if kind == 'catch_started' and payload.get('owner') == actor:
            row = {**base, 'type': 'catch', 'source': payload.get('source'), 'max_speed': payload.get('max_speed'),
                   'choice': None, 'code': None, 'damage': 0, 'combo': False}
            for _s, later, *_rest in events[index + 1:index + 120]:
                later_payload = later.get('payload') or {}
                if later.get('type') == 'command' and later.get('actor') == actor and row['choice'] is None:
                    row['choice'] = {'play_catch_card': 'catch', 'decline_catch': 'decline'}.get(
                        later_payload.get('action_type'), later_payload.get('action_type'))
                elif later.get('type') == 'card_moved' and later_payload.get('reason') == 'catch' and not row['code']:
                    row['code'] = later_payload.get('card_code')
                elif later.get('type') == 'damage_dealt' and later.get('actor') == actor and later_payload.get('source') == 'catch':
                    row['damage'] += _number(later_payload.get('amount'))
                elif later.get('type') == 'combo_started' and later.get('actor') == actor:
                    row['combo'] = True
                elif later.get('type') == 'catch_ended':
                    break
            if actor in humans or row['choice']:
                rows.append(row)
            continue
        if kind == 'combo_started':
            row = {**base, 'type': 'combo', 'code': cards.get(payload.get('source_card_instance_id')),
                   'route': [], 'damage': 0, 'choice': None}
            for _s, later, *_rest in events[index + 1:index + 200]:
                later_payload = later.get('payload') or {}
                if later.get('type') == 'command' and later.get('actor') == actor and row['choice'] is None and \
                        later_payload.get('action_type') in ('select_combo_first', 'end_combo', 'play_combo_card', 'play_combo_pair'):
                    row['choice'] = 'end' if later_payload.get('action_type') == 'end_combo' else 'continue'
                elif later.get('type') == 'combo_card_used' and later.get('actor') == actor:
                    row['route'].append(cards.get(later_payload.get('card_instance_id')) or '?')
                elif later.get('type') == 'damage_dealt' and later.get('actor') == actor and later_payload.get('source') == 'combo':
                    row['damage'] += _number(later_payload.get('amount'))
                elif later.get('type') in ('combo_ended', 'combo_skipped'):
                    break
            rows.append(row)
            continue
        if actor not in humans:
            continue
        if kind == 'decision_resolved':
            source = pending.get(payload.get('decision_id')) or {}
            rows.append({**base, 'type': 'decision', 'kind': payload.get('kind'),
                         'ability': (source.get('source') or {}).get('ability_id'),
                         'prompt': (payload.get('prompt') or '')[:80],
                         'minimum': source.get('minimum'), 'maximum': source.get('maximum'),
                         'options': len(source.get('options') or []),
                         'choice': choice_label(payload.get('kind'), payload.get('selected'), source.get('options')),
                         'timed_out': bool(payload.get('timed_out'))})
        elif kind == 'card_readied':
            rows.append({**base, 'type': 'ready', 'code': payload.get('card_code')})
        elif kind == 'get_completed':
            rows.append({**base, 'type': 'get', 'code': cards.get(payload.get('card_instance_id'))})
    return rows, decks


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def elo(records):
    ratings = defaultdict(lambda: 1500.0)
    games = Counter()
    for meta in sorted(records, key=lambda row: row.get('finished_at') or ''):
        if meta['status'] != 'finished' or meta['winner'] not in ('p1', 'p2'):
            continue
        if any(meta['controllers'][side] != 'human' for side in ('p1', 'p2')):
            continue
        a, b = meta['players']['p1'], meta['players']['p2']
        if not a or not b or a == b:
            continue
        expected = 1 / (1 + 10 ** ((ratings[b] - ratings[a]) / 400))
        score = 1.0 if meta['winner'] == 'p1' else 0.0
        ratings[a] += 32 * (score - expected)
        ratings[b] -= 32 * (score - expected)
        games[a] += 1
        games[b] += 1
    return dict(ratings), games


# 운영 AI 덱에 등록한 프로필(덱 id → 프로필 이름). 이 덱은 기본 프로필 대신 이 프로필로 둔 기록과 비교한다.
PRODUCTION_PROFILES = {'25': 'delphi_25', '33': 'delphi_33', '35': 'viola_35', '38': 'viola_38', '45': 'jezebel_45'}
SKIPPED_CHARACTERS = {'니아'}  # 연구하지 않는 캐릭터
# 장수 비교가 의미 없는 결정(효과 해결 순서)
SKIPPED_KINDS = {'hand_limit_discard', 'effect_order'}


def baseline_logs():
    """덱마다 비교 기준 기록 하나: 운영 프로필 기록이 있으면 그것, 없으면 기본 프로필 기록(판이 가장 많은 것)."""
    chosen = {}
    for path in sorted(glob.glob(str(AI_LOGS / '*.jsonl'))):
        name = Path(path).stem
        deck, rest = name.split('_', 1)
        profile = rest.rsplit('_g', 1)[0]
        if profile != PRODUCTION_PROFILES.get(deck, 'default'):
            continue
        size = Path(path).stat().st_size
        if deck not in chosen or size > chosen[deck][1]:
            chosen[deck] = (path, size)
    return [path for path, _size in chosen.values()]


def ai_baseline():
    """AI 결정 기록(운영 프로필 또는 기본 프로필) → 캐릭터별 효과 선택·레디·겟 분포."""
    choices = defaultdict(Counter)
    ready = defaultdict(Counter)
    get = defaultdict(Counter)
    sources = defaultdict(set)
    for path in baseline_logs():
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            game = json.loads(line)
            character = game['names'][0]
            sources[character].add(Path(path).name)
            for entry in game['log']:
                if entry['type'] == 'submit_decision' and entry.get('kind') not in SKIPPED_KINDS:
                    choices[(character, entry.get('kind'), entry.get('ability'))][
                        choice_label(entry.get('kind'), entry.get('selected'), None)] += 1
                elif entry['type'] == 'ready_card':
                    ready[character][entry['code']] += 1
                elif entry['type'] == 'select_get_card':
                    get[character][entry['code']] += 1
    return choices, ready, get, sources


def share(counter, total=None):
    total = total or sum(counter.values())
    return {key: value / total for key, value in counter.items()} if total else {}


def fmt(counter, limit=4):
    total = sum(counter.values())
    if not total:
        return '-'
    return ', '.join(f'{key} {value / total:.0%}' for key, value in counter.most_common(limit))


def report(records, rows, decks_by_record, character_filter):
    lines = ['# 사람 대전 결정 리포트', '']
    finished = [meta for meta in records if meta['status'] == 'finished']
    lines.append(f'- 보관 사본 {len(records)}판(끝난 판 {len(finished)}), 사람 결정 {len(rows)}건. '
                 f'시간 초과 자동 선택 {sum(1 for row in rows if row.get("timed_out"))}건은 비교에서 뺐다.')
    lines.append(f'- 릴리스: {dict(Counter(meta["ruleset_version"] for meta in records))}')
    lines.append('')

    # ① AI 덱별 사람 상대 전적
    lines += ['## 1. AI 덱별 사람 상대 전적', '', '| AI 캐릭터 | AI 덱(운영 id) | 판 | AI 승률 | 사람 쪽 캐릭터(판) |', '|---|---|---|---|---|']
    table = defaultdict(lambda: [0, 0, Counter()])
    for meta in finished:
        humans = [side for side in ('p1', 'p2') if meta['controllers'][side] == 'human']
        if len(humans) != 1:
            continue
        ai = 'p2' if humans[0] == 'p1' else 'p1'
        deck = (decks_by_record.get(meta['id']) or {}).get(ai) or {}
        key = ((meta['characters'][ai] or {}).get('name'), f'{deck.get("name") or "?"} ({deck.get("id") or "?"})')
        table[key][0] += 1
        table[key][1] += meta['winner'] == ai
        table[key][2][(meta['characters'][humans[0]] or {}).get('name')] += 1
    for (character, deck), (games, wins, rivals) in sorted(table.items(), key=lambda item: -item[1][0]):
        lines.append(f'| {character} | {deck} | {games} | {wins / games:.2f} | {", ".join(f"{k} {v}" for k, v in rivals.most_common(6))} |')
    lines.append('')

    # ② Elo
    ratings, games = elo(records)
    rated = sorted((value for player, value in ratings.items() if games[player] >= 3))
    lines += ['## 2. 플레이어 Elo(사람 대 사람)', '',
              f'- 3판 이상 둔 플레이어 {len(rated)}명. 중앙값 {rated[len(rated) // 2]:.0f}, 범위 {rated[0]:.0f}~{rated[-1]:.0f}.' if rated else '- 아직 없음.',
              '- 「상위」는 Elo가 중앙값 이상인 플레이어(3판 미만은 제외).', '']
    median = rated[len(rated) // 2] if rated else 1500
    top = {player for player, value in ratings.items() if games[player] >= 3 and value >= median}

    choices, ai_ready, ai_get, sources = ai_baseline()
    names = NAMES
    characters = sorted({row['character'] for row in rows if row['character'] and row['character'] not in SKIPPED_CHARACTERS})
    if character_filter:
        characters = [name for name in characters if name == character_filter]

    # ③ 레디·겟
    lines += ['## 3. 캐릭터별 레디·겟 카드 비율(사람 대 AI)', '',
              '사람은 모든 판, AI는 `decision_log.py` 기록(운영 AI 덱이 있는 덱은 운영 프로필, 나머지는 기본 프로필). 사람 덱과 연구 덱은 카드 구성이 다를 수 있다.', '']
    for character in characters:
        human_ready = Counter(row['code'] for row in rows if row['character'] == character and row['type'] == 'ready' and row.get('code'))
        human_get = Counter(row['code'] for row in rows if row['character'] == character and row['type'] == 'get' and row.get('code'))
        if not human_ready:
            continue
        lines.append(f'### {character} (사람 레디 {sum(human_ready.values())}회, AI 기록: {", ".join(sorted(sources.get(character, []))) or "없음"})')
        lines.append('')
        lines.append('| 카드 | 사람 레디 | AI 레디 | 사람 겟 | AI 겟 |')
        lines.append('|---|---|---|---|---|')
        hr, ar, hg, ag = share(human_ready), share(ai_ready.get(character, Counter())), share(human_get), share(ai_get.get(character, Counter()))
        codes = sorted(set(hr) | set(ar) | set(hg) | set(ag), key=lambda code: -(hr.get(code, 0) + hg.get(code, 0)))
        for code in codes[:15]:
            lines.append(f'| {names.get(code, code)} ({code}) | {hr.get(code, 0):.0%} | {ar.get(code, 0):.0%} | {hg.get(code, 0):.0%} | {ag.get(code, 0):.0%} |')
        lines.append('')

    # ④ 효과 선택
    lines += ['## 4. 효과 선택 비교(능력 ID별)', '',
              f'사람 표본 {MIN_SAMPLES}건 이상인 능력만. 「차이」는 사람(전체)과 AI가 가장 많이 고른 것이 다른 경우 ★. 해결 순서와 장수가 정해진 선택은 뺐다.', '']
    grouped = defaultdict(list)
    for row in rows:
        if row['type'] == 'decision' and not row['timed_out'] and row['kind'] not in SKIPPED_KINDS and row['character'] in characters:
            # 고를 장수가 정해진 선택(최소=최대)은 무엇을 골랐는지만 다르므로 장수 비교에서 뺀다.
            if row['kind'] == 'effect_choice' and row['minimum'] is not None and row['minimum'] == row['maximum']:
                continue
            grouped[(row['character'], row['kind'], row['ability'])].append(row)
    for character in characters:
        items = [(key, group) for key, group in grouped.items() if key[0] == character and len(group) >= MIN_SAMPLES]
        if not items:
            continue
        lines += [f'### {character}', '', '| 차이 | 종류 | 능력 | 문구 | 사람 전체(n) | 사람 상위 | 이긴 판 | AI(n) |', '|---|---|---|---|---|---|---|---|']
        def differs_first(item):
            (_, kind, ability), group = item
            ai = choices.get((character, kind, ability), Counter())
            top_human = Counter(row['choice'] for row in group).most_common(1)[0][0]
            return (not (kind != 'effect_branch' and ai and top_human != ai.most_common(1)[0][0]), -len(group))

        for (_, kind, ability), group in sorted(items, key=differs_first):
            everyone = Counter(row['choice'] for row in group)
            upper = Counter(row['choice'] for row in group if row['player'] in top)
            winners = Counter(row['choice'] for row in group if row['won'])
            ai = choices.get((character, kind, ability), Counter())
            # 분기 선택은 AI 기록에 분기 이름이 없어(고른 id만 있음) 비교하지 않는다.
            differs = kind != 'effect_branch' and ai and everyone.most_common(1)[0][0] != ai.most_common(1)[0][0]
            prompt = group[0]['prompt'].replace('|', '/')[:40]
            lines.append(f'| {"★" if differs else ""} | {kind} | {ability or "-"} | {prompt} | {fmt(everyone)} ({len(group)}) | '
                         f'{fmt(upper)} | {fmt(winners)} | {fmt(ai)} ({sum(ai.values())}) |')
        lines.append('')
    lines += combo_section(records, rows, characters, names)
    lines += catch_section(rows, characters, names, top)
    return '\n'.join(lines) + '\n'


def seat_games(records):
    """(캐릭터, 사람/AI) → 그 자리로 둔 끝난 판 수."""
    games = Counter()
    for meta in records:
        if meta['status'] != 'finished':
            continue
        for side in ('p1', 'p2'):
            games[((meta['characters'][side] or {}).get('name'), meta['controllers'][side])] += 1
    return games


def combo_section(records, rows, characters, names):
    games = seat_games(records)
    lines = ['## 5. 콤보 루트(사람 대 운영 AI)', '',
             '콤보 타임이 열린 횟수(판당)와, 실제로 이어 친 루트(시동기 → 콤보에 쓴 카드 순서)별 횟수·평균 콤보 데미지.',
             'AI 쪽은 사람 대 AI 판의 운영 AI다. 시동기는 콤보를 연 카드(히트·카운터 판정이 「콤보」인 카드).', '']
    for character in characters:
        combos = [row for row in rows if row['type'] == 'combo' and row['character'] == character]
        if not combos:
            continue
        summary = []
        for who in ('human', 'ai'):
            mine = [row for row in combos if row['who'] == who]
            played = games.get((character, who), 0)
            if not played:
                continue
            used = [row for row in mine if row['route']]
            length = sum(len(row['route']) for row in used) / len(used) if used else 0
            damage = sum(row['damage'] for row in used) / len(used) if used else 0
            summary.append(f'{"사람" if who == "human" else "AI"} {played}판: 콤보 타임 {len(mine)}회(판당 {len(mine) / played:.2f}), '
                           f'이어 친 콤보 평균 {length:.1f}장·{damage:.0f} 데미지')
        lines += [f'### {character}', '', *[f'- {text}' for text in summary], '',
                  '| 누가 | 시동기 | 콤보에 쓴 카드 | 횟수 | 평균 콤보 데미지 |', '|---|---|---|---|---|']
        routes = defaultdict(list)
        for row in combos:
            if row['route']:
                routes[(row['who'], row['code'], tuple(row['route']))].append(row['damage'])
        ordered = sorted(routes.items(), key=lambda item: (item[0][0] != 'human', -len(item[1])))
        for (who, starter, route), damages in ordered[:12]:
            lines.append(f'| {"사람" if who == "human" else "AI"} | {names.get(starter, starter)} | '
                         f'{" → ".join(names.get(code, code) for code in route)} | {len(damages)} | {sum(damages) / len(damages):.0f} |')
        lines.append('')
    return lines


def catch_section(rows, characters, names, top):
    lines = ['## 6. 캐치 판단(사람 대 운영 AI)', '',
             '캐치 기회(캐치할 수 있는 카드가 있어 캐치 타임이 열린 경우)에서 캐치한 비율. 「최대 속도」는 FP 우위로 캐치할 수 있는',
             '가장 빠른 속도(= fp_lead). 캐치하면 양쪽 FP가 0이 되므로, 거절은 「확정 데미지 대신 다음 배틀의 프레임 우위」를 고른 것이다.', '']
    catches = [row for row in rows if row['type'] == 'catch' and row['choice'] in ('catch', 'decline')]

    def rate(selection):
        return f'{sum(row["choice"] == "catch" for row in selection)}/{len(selection)}' if selection else '-'

    def bucket(row):
        speed = row.get('max_speed') or 0
        return '1~2' if speed <= 2 else '3~4' if speed <= 4 else '5~6' if speed <= 6 else '7+'

    lines += ['### 전체', '', '| 최대 속도 | 사람 | 사람 상위 | 운영 AI |', '|---|---|---|---|']
    for name in ('1~2', '3~4', '5~6', '7+'):
        selection = [row for row in catches if bucket(row) == name]
        lines.append(f'| {name} | {rate([r for r in selection if r["who"] == "human"])} | '
                     f'{rate([r for r in selection if r["who"] == "human" and r["player"] in top])} | '
                     f'{rate([r for r in selection if r["who"] == "ai"])} |')
    human = [row for row in catches if row['who'] == 'human']
    declined = [row for row in human if row['choice'] == 'decline']
    taken = [row for row in human if row['choice'] == 'catch']

    def average(selection, key):
        values = [value for value in (key(row) for row in selection) if value is not None]
        return sum(values) / len(values) if values else 0

    lines += ['', '사람이 거절한 국면과 캐치한 국면의 평균:', '',
              '| | 판 | 내 체력 | 상대 체력 | 최대 속도 | 내 패 | 상대 패 | 그 판 승률 |', '|---|---|---|---|---|---|---|---|']
    for label, selection in (('캐치', taken), ('거절', declined)):
        lines.append(f'| {label} | {len(selection)} | {average(selection, lambda r: r["hp"][0]):.0f} | '
                     f'{average(selection, lambda r: r["hp"][1]):.0f} | {average(selection, lambda r: r.get("max_speed")):.1f} | '
                     f'{average(selection, lambda r: r["hand"][0]):.1f} | {average(selection, lambda r: r["hand"][1]):.1f} | '
                     f'{average(selection, lambda r: 1.0 if r["won"] else 0.0):.2f} |')
    lines += ['', '### 캐릭터별(사람 캐치율 / 운영 AI 캐치율, 사람이 거절할 때 자주 남겨 둔 패는 결정 기록 참고)', '',
              '| 캐릭터 | 사람 | 사람 상위 | 운영 AI | 사람이 캐치에 쓴 카드(상위 3) |', '|---|---|---|---|---|']
    for character in characters:
        mine = [row for row in catches if row['character'] == character]
        if not mine:
            continue
        humans_only = [row for row in mine if row['who'] == 'human']
        used = Counter(row['code'] for row in humans_only if row['choice'] == 'catch' and row['code'])
        lines.append(f'| {character} | {rate(humans_only)} | {rate([r for r in humans_only if r["player"] in top])} | '
                     f'{rate([r for r in mine if r["who"] == "ai"])} | '
                     f'{", ".join(f"{names.get(code, code)} {count}" for code, count in used.most_common(3))} |')
    lines.append('')
    return lines


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--character', help='이 캐릭터만 리포트(추출은 전부)')
    args = parser.parse_args()
    records = load_records()
    OUT.mkdir(parents=True, exist_ok=True)
    rows, decks_by_record = [], {}
    for meta in records:
        record_rows, decks = extract(meta)
        rows += record_rows
        decks_by_record[meta['id']] = decks
    with open(OUT / 'decisions.jsonl', 'w', encoding='utf-8') as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')
    text = report(records, rows, decks_by_record, args.character)
    path = OUT / (f'report_{args.character}.md' if args.character else 'report.md')
    path.write_text(text, encoding='utf-8')
    print(f'결정 {len(rows)}건 → {OUT / "decisions.jsonl"}')
    print(f'리포트 → {path}')
    print(f'종류: {dict(Counter(row["type"] for row in rows))}')


if __name__ == '__main__':
    main()
