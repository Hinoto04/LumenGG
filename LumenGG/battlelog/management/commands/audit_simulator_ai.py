"""AI 대 AI 대전을 돌려 이상한 수를 종류별로 모은다(``battlelog.game.ai_audit``).

DB에는 쓰지 않는다. 시작 상태는 등록 덱 그대로(AI 기본 배치) 만든다.

    # 이 PC(개발 DB): 덱 9(AI 덱 프로필 3) 대 다른 모든 덱, 조합마다 4판, 10개 프로세스
    manage.py audit_simulator_ai 9:all --games 4 --p1-ai-deck 3 --workers 10 --json route.json

    # 작업자 기계(DB 없음): 이 PC에서 export_ai_bundle로 만든 묶음으로, 판 번호 4~7을 맡는다
    manage.py audit_simulator_ai --bundle bundle.json --first-game 4 --games 4 --workers 4 --json imac.json

결과 파일은 ``merge_ai_audit``으로 합친다. 같은 묶음·같은 판 번호·같은 시드면 어느 기계에서나 같은 판이 나온다.
"""

import gzip
import json
import os
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from battlelog.ai_bundle import build_bundle, read_bundle
from battlelog.game.ai_audit import AuditSummary, run_jobs


class Command(BaseCommand):
    help = 'AI 대 AI 대전을 돌려 이상한 수(겟 실수, 지는 레디, 반복, 판정 오독)를 종류별로 모은다.'

    def add_arguments(self, parser):
        parser.add_argument('pairs', nargs='*', help='덱 조합 P1:P2 (P2에 all을 쓰면 다른 모든 덱). --bundle이면 생략')
        parser.add_argument('--bundle', help='export_ai_bundle로 만든 묶음 파일(DB 없이 실행)')
        parser.add_argument('--games', type=int, default=4, help='조합마다 둘 판 수')
        parser.add_argument('--first-game', type=int, default=0, help='첫 판 번호(기계마다 다른 범위를 맡을 때)')
        parser.add_argument('--workers', type=int, default=1, help=f'동시에 돌릴 프로세스 수(이 기계 코어 {os.cpu_count()})')
        parser.add_argument('--p1-ai-deck', type=int, help='p1에 쓸 AI 덱 프로필 id(없으면 기본 프로필)')
        parser.add_argument('--p2-ai-deck', type=int, help='p2에 쓸 AI 덱 프로필 id')
        parser.add_argument('--examples', type=int, default=3, help='종류별로 출력할 예시 수')
        parser.add_argument('--json', help='모든 항목(관측 포함)을 저장할 JSON 경로')
        parser.add_argument('--seed', default='audit')
        parser.add_argument(
            '--positions', help='가치망 학습용 국면을 이어 붙일 파일(.jsonl.gz, ai_positions). 엔진 오류 판은 뺀다',
        )

    def handle(self, *args, **options):
        try:
            if options['bundle']:
                bundle = read_bundle(options['bundle'])
            elif options['pairs']:
                bundle = build_bundle(
                    options['pairs'], ai_decks={'p1': options['p1_ai_deck'], 'p2': options['p2_ai_deck']},
                    log=lambda text: self.stdout.write(self.style.WARNING(text)),
                )
            else:
                raise CommandError('덱 조합이나 --bundle이 필요합니다.')
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from None
        games = range(options['first_game'], options['first_game'] + options['games'])
        jobs = [(label, game, options['seed']) for label in bundle['pairs'] for game in games]
        summary = AuditSummary()
        summary.names = {label: entry['names'] for label, entry in bundle['pairs'].items()}
        started = time.monotonic()

        position_file = gzip.open(options['positions'], 'at', encoding='utf-8') if options['positions'] else None
        written = 0

        def on_result(result):
            nonlocal written
            if position_file and result.get('positions'):
                for position in result['positions']:
                    position_file.write(json.dumps(position, ensure_ascii=False) + '\n')
                written += len(result['positions'])
            summary.add(result)
            elapsed = time.monotonic() - started
            self.stdout.write(
                f'[{summary.games}/{len(jobs)}] {result["pair"]} {result["game"]}판: '
                f'{result["winner"] or result["reason"]} ({elapsed:.0f}초)'
            )

        self.stdout.write(f'{len(jobs)}판을 프로세스 {options["workers"]}개로 둡니다.')
        # 작업 프로세스에는 파일 경로를 넘겨 각자 읽게 한다(큰 묶음을 프로세스마다 복사해 보내지 않음).
        try:
            run_jobs(
                jobs, options['bundle'] or bundle, workers=options['workers'], on_result=on_result,
                positions=bool(position_file),
            )
        finally:
            if position_file:
                position_file.close()
                self.stdout.write(f'국면 {written}개 추가: {options["positions"]}')
        elapsed = time.monotonic() - started
        self.stdout.write('\n'.join(summary.report(examples=options['examples'])))
        self.stdout.write(f'\n걸린 시간 {elapsed:.0f}초 (판당 {elapsed / max(1, summary.games):.1f}초)')
        if options['json']:
            Path(options['json']).write_text(json.dumps(summary.payload(), ensure_ascii=False), encoding='utf-8')
            self.stdout.write(f'저장: {options["json"]}')
