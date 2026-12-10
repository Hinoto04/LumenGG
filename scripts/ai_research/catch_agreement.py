"""사람의 캐치 기회에서 가치망 캐치 비교(``ai._value_catch_plan``)가 사람과 같은 선택을 하는지 본다. 대전 없이 돈다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\catch_agreement.py
    .venv\\Scripts\\python.exe scripts\\ai_research\\catch_agreement.py --margin 0.02

- 보관한 리플레이(``.data/replays``)에서 사람 자리의 캐치 기회마다, 그 자리 장면의 국면으로 가치망 비교를 돌린다.
- 후보 카드: 사람이 캐치한 판은 그 카드, 거절한 판은 패의 공격 카드 중 속도(frame)가 최대 속도 이하인 것.
  (실제 합법 수는 장면에 없어서 어림한다. 루멘·배틀 존에서 캐치하는 카드는 빠진다.)
- 관측 메모리(상대 패로 알려진 카드 등)는 장면에 없어 비운다. 그래서 운영 AI가 보는 국면과 조금 다르다.
- 결과: 사람 전체·Elo 상위·이긴 쪽 선택과의 일치율, 사람이 캐치/거절했을 때 가치망 승률 변화의 분포.
"""
import argparse
import json
import lzma
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from human_decisions import ARCHIVE, ROOT, elo, load_records  # noqa: E402

sys.path.insert(0, str(ROOT / 'LumenGG'))


def spots(meta):
    """(owner, 장면 envelope, 최대 속도, 사람 선택, 쓴 카드 코드)."""
    data = json.loads(lzma.decompress((ARCHIVE / meta['file']).read_bytes()))
    humans = {side for side in ('p1', 'p2') if meta['controllers'][side] == 'human'}
    seen = set()
    timeline = []
    for frame in data['frames']:
        for seat, envelope in frame.items():
            for event in envelope.get('events') or []:
                if event.get('id') in seen:
                    continue
                seen.add(event.get('id'))
                timeline.append((event.get('seq') or 0, event, seat, envelope))
    timeline.sort(key=lambda item: item[0])
    for index, (_seq, event, seat, envelope) in enumerate(timeline):
        payload = event.get('payload') or {}
        owner = payload.get('owner')
        if event.get('type') != 'catch_started' or owner not in humans or seat != owner:
            continue
        choice, code = None, None
        for _s, later, _seat, _env in timeline[index + 1:index + 60]:
            later_payload = later.get('payload') or {}
            if later.get('type') == 'command' and later.get('actor') == owner and choice is None:
                choice = {'play_catch_card': 'catch', 'decline_catch': 'decline'}.get(later_payload.get('action_type'))
            elif later.get('type') == 'card_moved' and later_payload.get('reason') == 'catch' and not code:
                code = later_payload.get('card_code')
            elif later.get('type') == 'catch_ended':
                break
        if choice:
            yield owner, envelope, payload.get('max_speed') or 0, choice, code


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--margin', type=float, default=0.0, help='거절 문턱(승률 변화가 −margin보다 작으면 거절)')
    args = parser.parse_args()

    import os

    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'LumenGG.test_settings')
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        import django
        django.setup()
    from battlelog.game.ai import _value_catch_plan
    from battlelog.game.ai_value import DEFAULT_MODEL_PATH, load_value_net

    net = load_value_net(str(DEFAULT_MODEL_PATH))
    records = load_records()
    ratings, games = elo(records)
    rated = sorted(value for player, value in ratings.items() if games[player] >= 3)
    median = rated[len(rated) // 2] if rated else 1500
    top = {player for player, value in ratings.items() if games[player] >= 3 and value >= median}
    value_net = {'net': net, 'scale': 0.0, 'catch_scale': 1.0, 'catch_margin': args.margin}

    results = []
    skipped = Counter()
    for meta in records:
        for owner, envelope, max_speed, choice, code in spots(meta):
            state = envelope.get('state') or {}
            hand = (((state.get('players') or {}).get(owner) or {}).get('zones') or {}).get('hand') or []
            if choice == 'catch':
                options = [card for card in hand if card.get('code') == code][:1]
            else:
                options = [card for card in hand if '공격' in str(card.get('type') or '')
                           and card.get('frame') is not None and float(card.get('frame')) <= max_speed]
            if not options:
                skipped['후보 카드를 패에서 찾지 못함'] += 1
                continue
            observation = {'state': state, 'memory': {}}
            candidates = [{'type': 'play_catch_card', 'action_id': f'c{i}', 'card': card} for i, card in enumerate(options)]
            candidates.append({'type': 'decline_catch', 'action_id': 'decline'})
            plan = _value_catch_plan(observation, owner, candidates, value_net)
            if not plan['deltas']:
                skipped['가치망이 모르는 캐릭터'] += 1
                continue
            results.append({
                'human': choice, 'model': 'decline' if plan['decline'] else 'catch',
                'delta': max(plan['deltas'].values()), 'top': meta['players'][owner] in top,
                'won': meta['winner'] == owner, 'max_speed': max_speed,
                'character': (meta['characters'][owner] or {}).get('name'),
            })

    def agreement(selection, label):
        if not selection:
            return
        same = sum(row['human'] == row['model'] for row in selection)
        confusion = Counter((row['human'], row['model']) for row in selection)
        print(f'{label}: {len(selection)}건, 일치 {same / len(selection):.1%}  '
              f'(사람 캐치·모델 캐치 {confusion[("catch", "catch")]}, 사람 캐치·모델 거절 {confusion[("catch", "decline")]}, '
              f'사람 거절·모델 거절 {confusion[("decline", "decline")]}, 사람 거절·모델 캐치 {confusion[("decline", "catch")]})')

    print(f'거절 문턱 margin={args.margin}. 건너뜀: {dict(skipped)}')
    agreement(results, '사람 전체')
    agreement([row for row in results if row['top']], 'Elo 상위')
    agreement([row for row in results if row['won']], '이긴 쪽')
    always = sum(row['human'] == 'catch' for row in results)
    print(f'참고: 늘 캐치(지금 운영 AI)의 일치율 {always / max(1, len(results)):.1%}')
    for choice in ('catch', 'decline'):
        deltas = sorted(row['delta'] for row in results if row['human'] == choice)
        if deltas:
            print(f'사람 {choice}: 가치망 승률 변화 중앙값 {deltas[len(deltas) // 2]:+.3f}, '
                  f'하위 25% {deltas[len(deltas) // 4]:+.3f}, 상위 25% {deltas[3 * len(deltas) // 4]:+.3f}')
    by_character = Counter()
    agree = Counter()
    for row in results:
        by_character[row['character']] += 1
        agree[row['character']] += row['human'] == row['model']
    print('캐릭터별 일치율:', ', '.join(f'{name} {agree[name]}/{count}' for name, count in by_character.most_common()))


if __name__ == '__main__':
    main()
