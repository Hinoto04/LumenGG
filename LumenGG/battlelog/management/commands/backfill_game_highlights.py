"""리플레이가 남아 있는 지난 게임의 특징(``SimulatorGameRecord.highlights``)을 채운다. 기본은 세기만 한다.

특징은 게임이 끝날 때 저절로 남는다(``play_highlights.py``). 그 전에 끝난 게임은 이 명령을 한 번 돌려야 역전승·무피해 같은
업적에 들어간다. 이미 채운 게임은 건너뛰므로 중간에 멈춰도 다시 돌리면 된다.

새 특징을 더했을 때는 ``--again``으로 이미 채운 게임도 다시 뽑는다. 리플레이가 지워진 게임은 예전 값을 그대로 둔다.
"""
import json
import lzma

from django.core.management.base import BaseCommand

from battlelog.models import SimulatorGameRecord
from battlelog.play_highlights import game_highlights


class Command(BaseCommand):
    help = '지난 게임의 특징을 리플레이에서 뽑는다(--apply로 저장).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='뽑은 특징을 저장한다.')
        parser.add_argument('--again', action='store_true', help='이미 채운 게임도 리플레이가 있으면 다시 뽑는다.')
        parser.add_argument('--limit', type=int, default=0, help='이만큼만 처리한다.')

    def handle(self, *args, **options):
        waiting = SimulatorGameRecord.objects.filter(
            status=SimulatorGameRecord.STATUS_FINISHED, replay__isnull=False,
        ).order_by('pk')
        if not options['again']:
            waiting = waiting.filter(highlights__isnull=True)
        self.stdout.write(f"{'다시 뽑을' if options['again'] else '특징이 없는'} 게임: {waiting.count()}")
        ids = list(waiting.values_list('pk', flat=True)[:options['limit'] or None])
        if not options['apply']:
            self.stdout.write('저장하지 않음. --apply로 저장')
            return
        done = failed = 0
        for pk in ids:
            replay, winner = SimulatorGameRecord.objects.filter(pk=pk).values_list('replay', 'winner').get()
            try:
                highlights = game_highlights(json.loads(lzma.decompress(bytes(replay)))['frames'], winner)
            except (lzma.LZMAError, ValueError, KeyError, TypeError) as exc:
                failed += 1
                self.stderr.write(f'{pk}: {exc}')
                continue
            SimulatorGameRecord.objects.filter(pk=pk).update(highlights=highlights)
            done += 1
        self.stdout.write(f'저장 {done}, 실패 {failed}')
