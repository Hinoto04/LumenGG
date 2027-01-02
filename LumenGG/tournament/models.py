import secrets
import string
from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from deck.models import Deck


class Tournament(models.Model):
    regulation_version = models.ForeignKey('deck.RegulationVersion', null=True, blank=True, on_delete=models.PROTECT)
    FORMAT_SWISS = 'swiss'
    FORMAT_ELIMINATION = 'elimination'
    FORMAT_HYBRID = 'hybrid'
    FORMAT_CHOICES = [
        (FORMAT_SWISS, '스위스'),
        (FORMAT_ELIMINATION, '토너먼트'),
        (FORMAT_HYBRID, '스위스 + 토너먼트'),
    ]

    STATUS_REGISTRATION = 'registration'
    STATUS_RUNNING = 'running'
    STATUS_FINISHED = 'finished'
    STATUS_CHOICES = [
        (STATUS_REGISTRATION, '참가 접수'),
        (STATUS_RUNNING, '진행 중'),
        (STATUS_FINISHED, '종료'),
    ]

    VISIBILITY_PUBLIC = 'public'
    VISIBILITY_UNLISTED = 'unlisted'
    VISIBILITY_CHOICES = [
        (VISIBILITY_PUBLIC, '공개'),
        (VISIBILITY_UNLISTED, '일부 공개'),
    ]

    TIEBREAKER_BUCHHOLZ = 'buchholz'
    TIEBREAKER_OWM = 'owm'
    TIEBREAKER_CHOICES = [
        (TIEBREAKER_BUCHHOLZ, 'Buchholz'),
        (TIEBREAKER_OWM, 'OWM%'),
    ]

    ELIMINATION_SINGLE = 'single'
    ELIMINATION_DOUBLE = 'double'
    ELIMINATION_CHOICES = [
        (ELIMINATION_SINGLE, '싱글 엘리미네이션'),
        (ELIMINATION_DOUBLE, '더블 엘리미네이션'),
    ]

    PLAY_OFFLINE = 'offline'
    PLAY_ONLINE = 'online'
    PLAY_MODE_CHOICES = [
        (PLAY_OFFLINE, '오프라인(계산기)'),
        (PLAY_ONLINE, '온라인(시뮬레이터)'),
    ]

    name = models.CharField(max_length=80)
    play_mode = models.CharField(max_length=16, choices=PLAY_MODE_CHOICES, default=PLAY_OFFLINE)
    organizer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='organized_tournaments')
    description = models.TextField(blank=True, default='')
    venue = models.CharField(max_length=120, blank=True, default='')
    event_date = models.DateTimeField(default=timezone.now)
    format = models.CharField(max_length=16, choices=FORMAT_CHOICES, default=FORMAT_SWISS)
    elimination_mode = models.CharField(max_length=16, choices=ELIMINATION_CHOICES, default=ELIMINATION_SINGLE)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_REGISTRATION)
    visibility = models.CharField(max_length=16, choices=VISIBILITY_CHOICES, default=VISIBILITY_PUBLIC)
    join_code = models.CharField(max_length=24, blank=True, default='')
    tags = models.CharField(max_length=255, blank=True, default='')
    decklist_required_count = models.PositiveSmallIntegerField(default=1)
    round_duration_minutes = models.PositiveSmallIntegerField(default=30)
    round_set_count = models.PositiveSmallIntegerField(default=1)
    # 이 라운드부터 세트 수를 later_round_set_count로 바꾼다(예: 4라운드부터 Bo3). 0이면 쓰지 않는다.
    # 음수는 토너먼트(엘리미네이션) 끝에서 센다: -1 결승, -2 준결승부터(set_count_for_round).
    LATER_SET_COUNT_CHOICES = [
        (3, 'Bo3 (3판 2선승)'),
        (5, 'Bo5 (5판 3선승)'),
    ]
    # 온라인(시뮬레이터) 대회의 대전 제한 시간. 0은 제한 없음. 바꾸면 그 뒤에 만들어지는 대전부터 적용된다.
    # 고를 수 있는 값은 자동 판정 엔진이 지원하는 값(battlelog.automatic_services.AUTOMATIC_TIMER_CHOICES)이다.
    ONLINE_TIMEOUT_CHOICES = [
        (10, '10초'),
        (15, '15초'),
        (30, '30초'),
        (45, '45초'),
        (60, '60초'),
        (90, '90초'),
        (120, '120초'),
        (0, '제한 없음'),
    ]
    # 대회 플로어룰 5.1: 상대가 레디한 뒤 10초 안에 레디해야 한다.
    online_ready_timeout_seconds = models.PositiveSmallIntegerField(choices=ONLINE_TIMEOUT_CHOICES, default=10)
    online_effect_timeout_seconds = models.PositiveSmallIntegerField(choices=ONLINE_TIMEOUT_CHOICES, default=60)
    later_round_from = models.SmallIntegerField(default=0)
    later_round_set_count = models.PositiveSmallIntegerField(choices=LATER_SET_COUNT_CHOICES, default=3)
    swiss_round_count = models.PositiveSmallIntegerField(default=0)
    top_cut_count = models.PositiveSmallIntegerField(default=0)
    # 싱글 엘리미네이션: 결승 라운드를 시작할 때 준결승 패자끼리 3·4위전을 함께 만든다.
    third_place_match = models.BooleanField(default=False)
    tiebreaker = models.CharField(max_length=16, choices=TIEBREAKER_CHOICES, default=TIEBREAKER_BUCHHOLZ)
    win_points = models.PositiveSmallIntegerField(default=3)
    draw_points = models.PositiveSmallIntegerField(default=1)
    loss_points = models.PositiveSmallIntegerField(default=0)
    max_players = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '대회'
        verbose_name_plural = '대회'
        ordering = ['-event_date', '-created_at']

    def __str__(self):
        return self.name

    @property
    def tag_list(self):
        return [
            tag.strip().lstrip('#')
            for tag in self.tags.split('/')
            if tag.strip().lstrip('#')
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.filter(pk=self.pk).values('status', 'regulation_version_id').first()
            if old and old['status'] != self.STATUS_REGISTRATION and old['regulation_version_id'] != self.regulation_version_id:
                from django.core.exceptions import ValidationError
                raise ValidationError('시작한 대회의 규정은 변경할 수 없습니다.')
        join_code_changed = False
        if self.visibility == self.VISIBILITY_UNLISTED and not self.join_code:
            alphabet = string.ascii_uppercase + string.digits
            self.join_code = ''.join(secrets.choice(alphabet) for _ in range(8))
            join_code_changed = True
        elif self.visibility == self.VISIBILITY_PUBLIC:
            join_code_changed = bool(self.join_code)
            self.join_code = ''
        if join_code_changed and kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'join_code'}
        super().save(*args, **kwargs)

    @property
    def can_join(self):
        if self.status != self.STATUS_REGISTRATION:
            return False
        if self.max_players and self.participants.filter(dropped=False).count() >= self.max_players:
            return False
        return True

    @property
    def require_decklist(self):
        return self.decklist_required_count > 0

    @property
    def is_online(self):
        return self.play_mode == self.PLAY_ONLINE

    def set_count_for_round(self, number, *, stage=None, players=None):
        """``number`` 라운드의 기본 세트 수. 라운드를 시작할 때 운영자가 따로 정하면 그 값을 쓴다.

        ``later_round_from``이 음수면 토너먼트 라운드를 끝에서 센다. -k는 그 라운드에 남은 인원이 2**k명 이하일 때
        (-1 결승: 2명, -2 준결승: 4명 이하)부터다. 참가 인원이 적어 라운드 수가 줄어도 같은 단계부터 바뀐다.
        ``players``는 그 라운드에 배정된 인원(BYE 포함)이다.
        """
        start = self.later_round_from
        if start > 0 and number >= start:
            return self.later_round_set_count
        if start < 0 and stage == 'elimination' and players and players <= 2 ** (-start):
            return self.later_round_set_count
        return self.round_set_count

    @property
    def later_round_label(self):
        """화면에 보일 세트 수 변경 시점(예: 'R4~', '결승~', '준결승~', '8강~')."""
        start = self.later_round_from
        if start > 0:
            return f'R{start}~'
        if start == -1:
            return '결승~'
        if start == -2:
            return '준결승~'
        if start < 0:
            return f'{2 ** (-start)}강~'
        return ''


class TournamentParticipant(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name='participants')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tournament_entries')
    display_name = models.CharField(max_length=40, blank=True, default='')
    deck = models.ForeignKey(Deck, on_delete=models.SET_NULL, related_name='tournament_entries', null=True, blank=True)
    seed = models.PositiveSmallIntegerField(null=True, blank=True)
    # 운영자가 넣은 AI 참가자(온라인 대회 시험용). 로그인할 수 없는 전용 계정을 user로 쓴다(tournament/ai_entries.py).
    ai_deck = models.ForeignKey(
        'battlelog.SimulatorAIDeck',
        on_delete=models.PROTECT,
        related_name='tournament_entries',
        null=True,
        blank=True,
    )
    dropped = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '대회 참가자'
        verbose_name_plural = '대회 참가자'
        ordering = ['joined_at']
        constraints = [
            models.UniqueConstraint(fields=['tournament', 'user'], name='unique_tournament_user'),
        ]

    def __str__(self):
        return f'{self.tournament.name} - {self.name}'

    @property
    def name(self):
        return self.display_name or self.user.nickname

    @property
    def is_ai(self):
        return self.ai_deck_id is not None


class TournamentDeckSubmission(models.Model):
    snapshot = models.JSONField(default=dict, blank=True)
    validation = models.JSONField(default=dict, blank=True)
    participant = models.ForeignKey(TournamentParticipant, on_delete=models.CASCADE, related_name='deck_submissions')
    deck = models.ForeignKey(Deck, on_delete=models.CASCADE, related_name='tournament_submissions')
    # 제출할 때 고른 원본 덱. ``deck``은 그때 만든 대회용 복사본이다. 복사본을 만들기 전에 낸 기록은 비어 있다.
    source_deck = models.ForeignKey(Deck, on_delete=models.SET_NULL, related_name='+', null=True, blank=True)
    # 대회가 끝나면 비공개 덱도 공개될 수 있다는 안내를 보고 냈는지. 안내가 없던 때나 예전 앱에서 낸 비공개 덱은 공개하지 않는다.
    publish_notice = models.BooleanField(default=False)
    slot = models.PositiveSmallIntegerField(default=1)
    submitted_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '대회 제출 덱'
        verbose_name_plural = '대회 제출 덱'
        ordering = ['slot']
        constraints = [
            models.UniqueConstraint(fields=['participant', 'slot'], name='unique_tournament_deck_submission_slot'),
            models.UniqueConstraint(fields=['participant', 'deck'], name='unique_tournament_deck_submission_deck'),
        ]

    def __str__(self):
        return f'{self.participant.name} #{self.slot} - {self.deck.name}'

    @property
    def is_copy(self):
        """제출 덱이 대회용 복사본인지. 원본 기록이 없던 때의 복사본은 이름으로 알아본다."""
        return self.source_deck_id is not None or self.deck.name.startswith(f'[{self.participant.tournament.name}]')

    def save(self, *args, **kwargs):
        if not self.snapshot and self.deck_id:
            from deck.validation import snapshot_deck
            self.snapshot = snapshot_deck(self.deck, self.participant.tournament.regulation_version)
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'snapshot'}
        return super().save(*args, **kwargs)


class TournamentRound(models.Model):
    STAGE_SWISS = 'swiss'
    STAGE_ELIMINATION = 'elimination'
    STAGE_CHOICES = [
        (STAGE_SWISS, '스위스'),
        (STAGE_ELIMINATION, '토너먼트'),
    ]

    STATUS_RUNNING = 'running'
    STATUS_FINISHED = 'finished'
    STATUS_CHOICES = [
        (STATUS_RUNNING, '진행 중'),
        (STATUS_FINISHED, '종료'),
    ]

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name='rounds')
    number = models.PositiveSmallIntegerField()
    stage = models.CharField(max_length=16, choices=STAGE_CHOICES, default=STAGE_SWISS)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_RUNNING)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    set_count = models.PositiveSmallIntegerField(default=1)
    win_points = models.PositiveSmallIntegerField(default=3)
    draw_points = models.PositiveSmallIntegerField(default=1)
    loss_points = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '대회 라운드'
        verbose_name_plural = '대회 라운드'
        ordering = ['number']
        constraints = [
            models.UniqueConstraint(fields=['tournament', 'number'], name='unique_tournament_round_number'),
        ]

    def __str__(self):
        return f'{self.tournament.name} R{self.number}'

    @property
    def ends_at(self):
        return self.started_at + timedelta(minutes=self.duration_minutes)


class TournamentMatch(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_REPORTED = 'reported'
    STATUS_CHOICES = [
        (STATUS_PENDING, '결과 대기'),
        (STATUS_REPORTED, '결과 입력'),
    ]
    BRACKET_NONE = ''
    BRACKET_WINNERS = 'W'
    BRACKET_LOSERS = 'L'
    # 싱글 엘리미네이션 3·4위전. 결승과 같은 라운드에 두고, 우승자 판정·다음 대진에서는 뺀다.
    BRACKET_THIRD_PLACE = '3'
    BRACKET_CHOICES = [
        (BRACKET_NONE, '일반'),
        (BRACKET_WINNERS, '승자조'),
        (BRACKET_LOSERS, '패자조'),
        (BRACKET_THIRD_PLACE, '3·4위전'),
    ]

    round = models.ForeignKey(TournamentRound, on_delete=models.CASCADE, related_name='matches')
    table_no = models.PositiveSmallIntegerField()
    bracket = models.CharField(max_length=1, choices=BRACKET_CHOICES, blank=True, default=BRACKET_NONE)
    player1 = models.ForeignKey(TournamentParticipant, on_delete=models.CASCADE, related_name='matches_as_player1')
    player2 = models.ForeignKey(
        TournamentParticipant,
        on_delete=models.CASCADE,
        related_name='matches_as_player2',
        null=True,
        blank=True,
    )
    winner = models.ForeignKey(
        TournamentParticipant,
        on_delete=models.SET_NULL,
        related_name='won_matches',
        null=True,
        blank=True,
    )
    is_draw = models.BooleanField(default=False)
    player1_score = models.PositiveSmallIntegerField(default=0)
    player2_score = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    reported_at = models.DateTimeField(null=True, blank=True)
    # 온라인 대회: 두 플레이어가 자동 판정 시뮬레이터로 겨루는 세션(battlelog/tournament_online.py)
    simulator_session = models.OneToOneField(
        'battlelog.LumenSimulatorSession',
        on_delete=models.SET_NULL,
        related_name='tournament_match',
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = '대회 매치'
        verbose_name_plural = '대회 매치'
        ordering = ['round__number', 'table_no']

    def __str__(self):
        player2_name = self.player2.name if self.player2 else 'BYE'
        return f'{self.round} {self.table_label}: {self.player1.name} vs {player2_name}'

    @property
    def is_bye(self):
        return self.player2_id is None

    @property
    def is_third_place(self):
        return self.bracket == self.BRACKET_THIRD_PLACE

    @property
    def table_label(self):
        if self.bracket and not self.is_third_place:
            if self.pk:
                bracket_table_no = (
                    TournamentMatch.objects.filter(
                        round_id=self.round_id,
                        bracket=self.bracket,
                        table_no__lte=self.table_no,
                    )
                    .exclude(table_no=self.table_no, id__gt=self.id)
                    .count()
                )
            else:
                bracket_table_no = self.table_no
            return f'{self.bracket}{bracket_table_no}'
        return f'T{self.table_no}'
