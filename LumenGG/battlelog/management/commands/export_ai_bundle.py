"""DB 없이 다른 기계에서 AI 대전을 돌릴 묶음 파일을 만든다(``battlelog.ai_bundle``).

    manage.py export_ai_bundle 9:all --p1-ai-deck 3 --out bundle.json

DB는 읽기만 한다.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from battlelog.ai_bundle import build_bundle, write_bundle


class Command(BaseCommand):
    help = 'AI 대 AI 대전 묶음(규칙, AI 정책, 덱 프로필, 조합별 시작 상태)을 JSON 파일 하나로 내보낸다.'

    def add_arguments(self, parser):
        parser.add_argument('pairs', nargs='+', help='덱 조합 P1:P2 (P2에 all을 쓰면 다른 모든 덱)')
        parser.add_argument('--p1-ai-deck', type=int, help='p1에 쓸 AI 덱 프로필 id(없으면 기본 프로필)')
        parser.add_argument('--p2-ai-deck', type=int, help='p2에 쓸 AI 덱 프로필 id')
        parser.add_argument('--out', required=True, help='저장할 JSON 경로')

    def handle(self, *args, **options):
        try:
            bundle = build_bundle(
                options['pairs'], ai_decks={'p1': options['p1_ai_deck'], 'p2': options['p2_ai_deck']},
                log=lambda text: self.stdout.write(self.style.WARNING(text)),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        write_bundle(bundle, options['out'])
        size = Path(options['out']).stat().st_size / 1024 / 1024
        self.stdout.write(
            f'저장: {options["out"]} ({size:.1f}MB, 조합 {len(bundle["pairs"])}개, 규칙 {bundle["release"]["version"]})'
        )
