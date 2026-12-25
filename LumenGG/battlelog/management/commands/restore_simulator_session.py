"""백업 파일에서 대전 세션 하나를 되살린다. 기본은 파일에 든 세션을 보여 주기만 한다(docs/SESSION_ARCHIVE.md)."""
from django.core.management.base import BaseCommand, CommandError

from battlelog import session_archive


class Command(BaseCommand):
    help = '백업 파일(jsonl.xz)의 세션 목록을 보여 주거나 --id의 세션을 되살린다.'

    def add_arguments(self, parser):
        parser.add_argument('path', help='내려받은 백업 파일')
        parser.add_argument('--id', type=int, help='되살릴 세션 번호')

    def handle(self, *args, **options):
        for row in session_archive.read_archive(options['path']):
            if options['id'] is None:
                self.stdout.write(f"{row['id']} {row['created_at']} {row['mode']} {row['player1_name']} vs {row['player2_name']}")
            elif row['id'] == options['id']:
                try:
                    session = session_archive.restore(row)
                except session_archive.ArchiveError as exc:
                    raise CommandError(str(exc)) from exc
                self.stdout.write(self.style.SUCCESS(
                    f'세션 {session.id}을(를) 되살렸습니다. 만료된 세션이라 다음 백업 때 다시 지워집니다.'))
                return
        if options['id'] is not None:
            raise CommandError(f"파일에 세션 {options['id']}이(가) 없습니다.")
