"""모든 계정의 업적을 한꺼번에 센다. 기본은 세기만 하고, ``--apply``를 붙여야 기록한다.

평소에는 본인이 접속할 때 센다(``common.unlocks``). 업적을 새로 넣은 뒤 이 명령을 한 번 돌리면 접속하지 않은 사람의 몫까지
달성 비율에 들어간다. 기록한 것은 그 사람이 다음에 접속할 때 알림으로 나온다.
"""
from collections import Counter

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from common.achievements import earned_keys, evaluate, newly_earned


class Command(BaseCommand):
    help = '모든 계정의 업적을 센다(--apply로 기록).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='새로 이룬 업적을 기록한다.')

    def handle(self, *args, **options):
        counts = Counter()
        people = 0
        for user in User.objects.filter(is_active=True).order_by('pk').iterator():
            fresh = evaluate(user) if options['apply'] else newly_earned(user, earned_keys(user))
            people += bool(fresh)
            counts.update(key.split('-')[0] for key in fresh)
        for key, count in sorted(counts.items()):
            self.stdout.write(f'{key}: {count}')
        self.stdout.write(f'새로 이룬 사람 {people}명, 업적 {sum(counts.values())}개' + ('' if options['apply'] else ' (기록하지 않음. --apply로 기록)'))
