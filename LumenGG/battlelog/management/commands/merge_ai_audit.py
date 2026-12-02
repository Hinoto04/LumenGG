"""여러 기계의 ``audit_simulator_ai --json`` 결과를 합쳐 보고서 하나로 만든다.

    manage.py merge_ai_audit pc.json imac.json --json all.json
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from battlelog.game.ai_audit import AuditSummary


class Command(BaseCommand):
    help = '여러 기계의 AI 감사 결과 JSON을 합친다.'

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+')
        parser.add_argument('--examples', type=int, default=3)
        parser.add_argument('--json', help='합친 결과를 저장할 경로')

    def handle(self, *args, **options):
        summary = AuditSummary()
        seen = set()
        for path in options['files']:
            payload = json.loads(Path(path).read_text(encoding='utf-8'))
            games = {tuple(item) for item in payload.get('played') or []}
            if games & seen:
                self.stdout.write(self.style.WARNING(f'{path}: 다른 파일과 같은 판 번호가 있습니다(--first-game 확인).'))
            seen |= games
            summary.merge(payload)
        self.stdout.write('\n'.join(summary.report(examples=options['examples'])))
        if options['json']:
            Path(options['json']).write_text(json.dumps(summary.payload(), ensure_ascii=False), encoding='utf-8')
            self.stdout.write(f'저장: {options["json"]}')
