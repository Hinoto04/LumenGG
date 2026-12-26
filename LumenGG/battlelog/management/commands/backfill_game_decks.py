"""지난 게임에 쓴 덱과 AI 난이도(``SimulatorGameRecord.decks``·``ai_level``)를 채운다. 기본은 세기만 한다.

새 게임은 시작할 때 저절로 남는다(``play_records.used_decks``). 그 전의 게임은 여기서 되살린다.

- 덱: 리플레이 첫 장면. 자기 자리에서 본 첫 장면에는 자기 덱이 모두 보이므로 그때 구성 그대로다. 상대로만 보인 자리
  (AI, 로그인하지 않은 상대)는 구성을 알 수 없어 덱 번호와 이름만 남긴다. 리플레이는 30일이면 지워지므로 그 전에 돌린다.
- 난이도: 아직 남은 세션 문서, ``--sessions``로 준 세션 백업 파일(docs/SESSION_ARCHIVE.md), 리플레이에 적힌 값 순서로 본다.
  리플레이에는 자동 난이도가 고른 단계가 없어 "자동"이라는 것만 남는다.

이미 채운 게임은 건너뛰므로 여러 번 돌려도 된다.
"""
import json
import lzma

from django.core.management.base import BaseCommand
from django.db.models import Q

from battlelog.models import LumenSimulatorSession, SimulatorGameRecord
from battlelog.play_records import ai_difficulty_fields

# 첫 장면에서 덱 카드가 놓이지 않는 자리
_NOT_DECK_ZONES = ('character', 'passive', 'token')
# play_records._close가 적는 리플레이의 머리
_REPLAY_HEAD = '{"frames":['
_CHUNK = 1 << 20


def first_frame(replay):
    """리플레이의 첫 장면만 푼다. 통째로 풀면 한 게임에 0.1초가 넘고 수십 MB를 쓴다. 없거나 깨졌으면 빈 값."""
    if not replay:
        return {}
    decompressor = lzma.LZMADecompressor()
    text, rest = b'', bytes(replay)
    try:
        while not decompressor.eof:
            part = decompressor.decompress(rest, max_length=_CHUNK)
            text, rest = text + part, b''
            if not part and decompressor.needs_input:
                break
            # 글자 중간에서 끊긴 끝은 버린다. 장면이 덜 풀렸으면 아래에서 실패하고 더 푼다.
            opened = text.decode('utf-8', 'ignore')
            if not opened.startswith(_REPLAY_HEAD):
                break
            try:
                frame = json.JSONDecoder().raw_decode(opened, len(_REPLAY_HEAD))[0]
            except ValueError:
                continue
            return frame if isinstance(frame, dict) else {}
    except lzma.LZMAError:
        pass
    return {}


def decks_from_frame(frame):
    """리플레이 첫 장면에서 되살린 자리별 덱."""
    decks = {}
    for side in ('p1', 'p2'):
        own = frame.get(side)
        view = own or frame.get('p2' if side == 'p1' else 'p1') or {}
        player = (((view.get('state') or {}).get('players') or {}).get(side)) or {}
        if not player.get('deck_id'):
            continue
        deck = {'id': player['deck_id'], 'name': str(player.get('deck_name') or '')[:255]}
        if own:
            zones = player.get('zones') or {}
            cards = {}
            for zone, entries in zones.items():
                if zone in _NOT_DECK_ZONES:
                    continue
                for card in entries or []:
                    if card.get('card_id') is not None and not card.get('hidden'):
                        cards[str(card['card_id'])] = cards.get(str(card['card_id']), 0) + 1
            if cards:
                deck['cards'] = cards
                deck['trait'] = next((card.get('card_id') for card in zones.get('passive') or []), None)
        decks[side] = deck
    return decks


def difficulty_from_frame(frame):
    """리플레이에 적힌 난이도. 자동으로 고른 게임은 단계를 알 수 없다."""
    for side in ('p1', 'p2'):
        for player in ((frame.get(side) or {}).get('viewer_players') or {}).values():
            level = str((player or {}).get('level') or '')[:8]
            if level:
                return {'ai_level': '' if level == 'auto' else level, 'ai_requested': level}
    return {}


class Command(BaseCommand):
    help = '지난 게임에 쓴 덱과 AI 난이도를 리플레이·세션에서 되살린다(--apply로 저장).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='되살린 값을 저장한다.')
        parser.add_argument('--sessions', nargs='*', default=[], metavar='파일', help='난이도를 찾을 세션 백업 파일(.jsonl.xz)')
        parser.add_argument('--limit', type=int, default=0, help='이만큼만 처리한다.')

    def handle(self, *args, **options):
        ai_game = Q(player1_controller='ai') | Q(player2_controller='ai')
        waiting = SimulatorGameRecord.objects.filter(
            Q(decks__isnull=True) | (ai_game & Q(ai_level='')),
        ).order_by('pk')
        ids = list(waiting.values_list('pk', flat=True)[:options['limit'] or None])
        self.stdout.write(f'덱이나 난이도가 빈 게임: {len(ids)}')
        levels = self._archived_levels(options['sessions'])
        if levels:
            self.stdout.write(f'백업 파일에서 찾은 난이도: {len(levels)}게임')
        saved_decks = saved_levels = 0
        for pk in ids:
            record = SimulatorGameRecord.objects.get(pk=pk)
            changes = {}
            frame = first_frame(record.replay)
            if record.decks is None:
                decks = decks_from_frame(frame)
                if decks:
                    changes['decks'] = decks
            if 'ai' in (record.player1_controller, record.player2_controller) and not record.ai_level:
                found = levels.get(pk) or self._session_level(record.session_id) or difficulty_from_frame(frame)
                if found and found['ai_requested'] and found != {'ai_level': '', 'ai_requested': record.ai_requested}:
                    changes.update(found)
            saved_decks += 'decks' in changes
            saved_levels += 'ai_requested' in changes
            if changes and options['apply']:
                SimulatorGameRecord.objects.filter(pk=pk).update(**changes)
        done = '저장' if options['apply'] else '저장하지 않음(--apply로 저장). 찾은 것'
        self.stdout.write(f'{done}: 덱 {saved_decks}, 난이도 {saved_levels}')

    def _session_level(self, session_id):
        if not session_id:
            return None
        difficulty = (
            LumenSimulatorSession.objects.filter(pk=session_id)
            .values_list('document__ai_difficulty', flat=True).first()
        )
        found = ai_difficulty_fields({'ai_difficulty': difficulty})
        return found if found['ai_level'] else None

    def _archived_levels(self, paths):
        from battlelog.session_archive import read_archive

        levels = {}
        for path in paths:
            for row in read_archive(path):
                found = ai_difficulty_fields(row.get('document') or {})
                if found['ai_level']:
                    levels.update(dict.fromkeys((row.get('links') or {}).get('game_records') or [], found))
        return levels
