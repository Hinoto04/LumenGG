"""운영 서버의 대전 리플레이를 이 PC로 옮겨 오는 보관 사본(AI 연구용). 운영 DB는 읽기만 한다.

    .venv\\Scripts\\python.exe scripts\\replay_archive.py            # 새 판만 받아 온다
    .venv\\Scripts\\python.exe scripts\\replay_archive.py --summary  # 받아 둔 사본 요약(DB에 붙지 않음)

- 서버는 리플레이 본문을 30일 뒤 지운다(``play_records.REPLAY_LIFETIME``). 그 전에 주기적으로 돌려 두면
  끝난 판이 모두 이 PC에 남는다. 이미 받은 판은 다시 받지 않는다.
- 운영 DB(``LumenGG.settings`` → ``SECRET_KEYS.py``)에 읽기 전용 세션으로 붙는다. 서버 데이터는 바꾸지 않는다.
- 개인정보를 빼고 저장한다.
  - 플레이어 이름(``아이디(캐릭터)``)과 아이디는 장면·이벤트 어디에 있든 ``P1``/``P2``로 바꾼다.
  - 계정 id는 이 PC에만 있는 비밀값(``<out>/salt.txt``)으로 만든 가명으로 바꾼다. 같은 계정은 같은 가명이라
    플레이어별 실력 차이는 볼 수 있지만 계정을 되찾을 수는 없다.
  - 리플레이 열람 토큰과 대회 정보는 남기지 않는다.
- 저장: ``<out>/<YYYY-MM>/<기록 id>.json.xz`` (``{"meta": {...}, "frames": [{"p1": envelope, "p2": ...}, ...]}``)
  와 판마다 한 줄인 ``<out>/index.jsonl``. 기본 ``<out>``은 저장소의 ``.data/replays``(커밋하지 않음).
"""
import argparse
import contextlib
import hashlib
import hmac
import io
import json
import lzma
import os
import secrets
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / '.data' / 'replays'
BATCH = 20


def connect():
    sys.path.insert(0, str(ROOT / 'LumenGG'))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'LumenGG.settings'
    # 설정 파일이 시작할 때 찍는 환경 변수 줄은 숨긴다.
    with contextlib.redirect_stdout(io.StringIO()):
        import django
        django.setup()
    from django.db import connection

    with connection.cursor() as cursor:
        if connection.vendor == 'mysql':
            cursor.execute('SET SESSION TRANSACTION READ ONLY')
    return connection


def pseudonym(salt, user_id):
    if not user_id:
        return None
    return hmac.new(salt, str(user_id).encode(), hashlib.sha256).hexdigest()[:12]


def load_salt(out):
    path = out / 'salt.txt'
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding='utf-8')
    return path.read_text(encoding='utf-8').strip().encode()


def player_names(frames, record):
    """기록과 장면에 나오는 플레이어 이름 → 자리 표시. 긴 이름부터 바꾸도록 정렬해 돌려준다."""
    names = {}
    for side, name in (('p1', record.player1_name), ('p2', record.player2_name)):
        if name:
            names[name] = side.upper()
    for frame in frames[:1] + frames[-1:]:
        for envelope in frame.values():
            players = ((envelope or {}).get('state') or {}).get('players') or {}
            for side in ('p1', 'p2'):
                name = (players.get(side) or {}).get('name')
                if name:
                    names[name] = side.upper()
    # "아이디(캐릭터)"의 아이디만 따로 나오는 곳(채팅·이벤트 문구)도 바꾼다. 너무 짧은 아이디는 일반 낱말과 겹칠 수 있어 뺀다.
    for name, label in list(names.items()):
        if name.endswith(')') and '(' in name:
            bare = name[:name.rindex('(')].strip()
            if len(bare) >= 3:
                names.setdefault(bare, label)
    return sorted(names.items(), key=lambda item: -len(item[0]))


def scrub(frames, record):
    text = json.dumps(frames, ensure_ascii=False)
    for name, label in player_names(frames, record):
        text = text.replace(json.dumps(name, ensure_ascii=False)[1:-1], label)
    frames = json.loads(text)
    for frame in frames:
        for envelope in frame.values():
            if isinstance(envelope, dict):
                envelope.pop('tournament', None)
    return frames


def meta(record, salt):
    return {
        'id': record.id,
        'game_number': record.game_number,
        'status': record.status,
        'winner': record.winner,
        'reason': record.reason,
        'turns': record.turns,
        'match_format': record.match_format,
        'ruleset_version': record.ruleset_version,
        'controllers': {'p1': record.player1_controller, 'p2': record.player2_controller},
        'characters': {'p1': record.player1_character, 'p2': record.player2_character},
        'players': {'p1': pseudonym(salt, record.player1_user_id), 'p2': pseudonym(salt, record.player2_user_id)},
        'seats': record.seats,
        'frame_count': record.frame_count,
        'started_at': record.started_at.isoformat() if record.started_at else None,
        'finished_at': record.finished_at.isoformat() if record.finished_at else None,
    }


def archived_ids(out):
    index = out / 'index.jsonl'
    if not index.exists():
        return set()
    return {json.loads(line)['id'] for line in index.read_text(encoding='utf-8').splitlines() if line.strip()}


def fetch(out):
    connection = connect()
    from battlelog.models import SimulatorGameRecord

    print(f'DB: {connection.vendor} {connection.settings_dict.get("NAME")} (읽기 전용)')
    out.mkdir(parents=True, exist_ok=True)
    salt = load_salt(out)
    have = archived_ids(out)
    # 끝난(또는 중단으로 닫힌) 판 중 본문이 남은 것. 진행 중인 판은 다음 실행에서 받는다.
    candidates = list(
        SimulatorGameRecord.objects.exclude(status=SimulatorGameRecord.STATUS_PLAYING)
        .exclude(replay=None).order_by('id').values_list('id', flat=True)
    )
    todo = [record_id for record_id in candidates if record_id not in have]
    print(f'서버에 본문이 남은 판 {len(candidates)}, 이미 받은 판 {len(have)}, 새로 받을 판 {len(todo)}')
    saved = 0
    with open(out / 'index.jsonl', 'a', encoding='utf-8') as index:
        for start in range(0, len(todo), BATCH):
            for record in SimulatorGameRecord.objects.filter(id__in=todo[start:start + BATCH]).order_by('id'):
                frames = json.loads(lzma.decompress(bytes(record.replay))).get('frames') or []
                row = meta(record, salt)
                folder = out / (record.started_at.strftime('%Y-%m') if record.started_at else 'unknown')
                folder.mkdir(exist_ok=True)
                path = folder / f'{record.id}.json.xz'
                payload = json.dumps({'meta': row, 'frames': scrub(frames, record)}, ensure_ascii=False)
                # 파일을 다 쓴 뒤에 목록에 올린다(중간에 끊기면 다음 실행에서 다시 받는다).
                tmp = path.with_suffix('.tmp')
                tmp.write_bytes(lzma.compress(payload.encode('utf-8'), preset=6))
                tmp.replace(path)
                index.write(json.dumps({**row, 'file': str(path.relative_to(out)).replace('\\', '/')}, ensure_ascii=False) + '\n')
                index.flush()
                saved += 1
            print(f'  {min(start + BATCH, len(todo))}/{len(todo)}', flush=True)
    print(f'받은 판 {saved}. 저장 위치 {out}')
    # 예약 작업으로 돌 때는 화면이 없으므로 실행마다 한 줄을 남긴다.
    with open(out / 'fetch.log', 'a', encoding='utf-8') as log:
        log.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} 서버 {len(candidates)}판, 새로 받음 {saved}판\n')


def summary(out):
    index = out / 'index.jsonl'
    if not index.exists():
        raise SystemExit(f'받아 둔 사본이 없습니다: {out}')
    rows = [json.loads(line) for line in index.read_text(encoding='utf-8').splitlines() if line.strip()]
    kinds = Counter()
    releases = Counter()
    characters = Counter()
    for row in rows:
        humans = sum(1 for side in ('p1', 'p2') if row['controllers'][side] == 'human')
        kind = '사람 대 사람' if humans == 2 else '사람 대 AI'
        kinds[kind] += 1
        releases[row['ruleset_version']] += 1
        for side in ('p1', 'p2'):
            name = (row['characters'][side] or {}).get('name') or '?'
            characters[f'{name}({"사람" if row["controllers"][side] == "human" else "AI"})'] += 1
    size = sum(path.stat().st_size for path in out.rglob('*.json.xz'))
    dates = sorted(row['started_at'] for row in rows if row['started_at'])
    print(f'{len(rows)}판, {size / 1024 / 1024:.1f}MB, {dates[0][:10] if dates else "-"} ~ {dates[-1][:10] if dates else "-"}')
    print('종류', dict(kinds))
    print('릴리스', dict(sorted(releases.items())))
    print('캐릭터', ', '.join(f'{name} {count}' for name, count in characters.most_common()))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', default=str(DEFAULT_OUT), help='보관 폴더')
    parser.add_argument('--summary', action='store_true', help='받아 둔 사본만 요약한다(DB에 붙지 않음)')
    args = parser.parse_args()
    out = Path(args.out)
    if args.summary:
        summary(out)
    else:
        fetch(out)


if __name__ == '__main__':
    main()
