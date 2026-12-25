"""만료된 대전 세션을 원격 저장소(구글 드라이브 등)에 백업하고 DB에서 지운다. 기본은 세기만 한다.

백업이 확인된 세션만 지운다(``battlelog/session_archive.py``). 중간에 멈춰도 다시 돌리면 남은 것부터 이어진다.
설정과 예약 실행은 docs/SESSION_ARCHIVE.md를 본다.
"""
import os
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from battlelog import session_archive
from battlelog.play_records import close_abandoned


class Command(BaseCommand):
    help = '만료된 대전 세션을 원격 저장소에 백업하고, 확인된 것만 지운다(--apply로 실행).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='실제로 백업하고 지운다.')
        parser.add_argument('--keep', action='store_true', help='백업만 하고 지우지 않는다.')
        parser.add_argument(
            '--remote', default=os.environ.get('LUMENGG_SESSION_ARCHIVE_REMOTE', ''),
            help='rclone 경로(예: gdrive:LumenGG/sessions). 기본값은 환경 변수 LUMENGG_SESSION_ARCHIVE_REMOTE.',
        )
        parser.add_argument('--older-than-hours', type=int, default=48, help='만료된 뒤 이만큼 지난 세션만(기본 48시간).')
        parser.add_argument('--batch', type=int, default=200, help='파일 하나에 담을 세션 수(기본 200).')
        parser.add_argument('--limit', type=int, default=0, help='이만큼만 처리한다.')

    def handle(self, *args, **options):
        now = timezone.now()
        if options['batch'] < 1 or options['older_than_hours'] < 0 or options['limit'] < 0:
            raise CommandError('--batch는 1 이상, --older-than-hours와 --limit은 0 이상이어야 합니다.')
        ids = session_archive.archivable_ids(now - timedelta(hours=options['older_than_hours']))
        self.stdout.write(f'백업할 세션: {len(ids)}')
        ids = ids[:options['limit'] or None]
        if not options['apply']:
            self.stdout.write('아무것도 하지 않음. --apply로 백업하고 지움')
            return
        remote = options['remote'].rstrip('/')
        if not remote:
            raise CommandError('--remote 또는 LUMENGG_SESSION_ARCHIVE_REMOTE가 필요합니다.')

        deleted = 0
        for start in range(0, len(ids), options['batch']):
            batch = ids[start:start + options['batch']]
            name = f'sessions-{now:%Y%m%dT%H%M%SZ}-{batch[0]:06d}-{batch[-1]:06d}.jsonl.xz'
            try:
                with tempfile.TemporaryDirectory(prefix='lumen-sessions-') as folder:
                    path = Path(folder) / name
                    written, sha256 = session_archive.write_archive(path, batch)
                    session_archive.verify_archive(path, written, sha256)
                    session_archive.upload(path, f'{remote}/{now:%Y-%m}/{name}')
                    size = path.stat().st_size
            except session_archive.ArchiveError as exc:
                raise CommandError(f'{name}: {exc} 이 파일의 세션은 지우지 않았습니다(앞서 지운 세션 {deleted}).') from exc
            removed = 0 if options['keep'] else session_archive.delete_archived(written)
            deleted += removed
            self.stdout.write(f'{name}: 백업 {len(written)}, {size / 1e6:.1f}MB, 삭제 {removed}')
        if not options['keep']:
            # 세션이 사라진 "진행 중" 전적을 "중단"으로 닫는다. 쌓인 장면도 이때 리플레이로 압축된다.
            self.stdout.write(f'닫은 전적: {close_abandoned(now)}')
        self.stdout.write(self.style.SUCCESS(f'완료: 지운 세션 {deleted}'))
