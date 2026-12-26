import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from card.models import Character

from .game.ai_profile import ProfileError, default_ai_profile_text, parse_profile_text


class RulesetRelease(models.Model):
    """Immutable, published snapshot consumed by automatic simulator sessions."""

    RULEBOOK_SHA256 = '2A30590E2857C03FCE2FB5995029D4CEF3B5017493C8760FCFF8B92D39EC7D59'

    version = models.CharField(max_length=64, unique=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    source_manifest = models.JSONField(default=dict, blank=True)
    snapshot = models.JSONField(default=dict)
    content_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='simulator_ruleset_releases',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = '규칙 릴리스'
        verbose_name_plural = '규칙 릴리스'
        ordering = ['-published_at', '-id']
        permissions = [
            ('publish_ruleset', '자동 시뮬레이터 규칙 릴리스 게시'),
        ]

    def __str__(self):
        return f'{self.version} ({self.content_hash[:12]})'

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).values(
                'version', 'schema_version', 'source_manifest', 'snapshot',
                'content_hash', 'created_by_id', 'published_at',
            ).first()
            if original:
                current = {
                    'version': self.version,
                    'schema_version': self.schema_version,
                    'source_manifest': self.source_manifest,
                    'snapshot': self.snapshot,
                    'content_hash': self.content_hash,
                    'created_by_id': self.created_by_id,
                    'published_at': self.published_at,
                }
                if current != original:
                    raise ValidationError('게시된 규칙 릴리스 내용은 변경할 수 없습니다.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('감사와 기존 세션 재생을 위해 규칙 릴리스는 삭제할 수 없습니다.')


class SimulatorAIPolicy(models.Model):
    """Versioned policy artifact produced by deterministic self-play."""

    ALGORITHM_LINEAR_V1 = 'linear_v1'
    ALGORITHM_CHOICES = [(ALGORITHM_LINEAR_V1, 'Linear policy v1')]

    name = models.CharField(max_length=80, default='Lumen AI')
    version = models.CharField(max_length=64, unique=True)
    algorithm = models.CharField(
        max_length=32,
        choices=ALGORITHM_CHOICES,
        default=ALGORITHM_LINEAR_V1,
    )
    weights = models.JSONField(default=dict)
    metrics = models.JSONField(default=dict, blank=True)
    training_games = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    activated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'AI 정책'
        verbose_name_plural = 'AI 정책'
        ordering = ['-created_at', '-id']
        permissions = [('train_ai_policy', '시뮬레이터 AI 정책 훈련')]

    def __str__(self):
        return f'{self.name} {self.version}'

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).values(
                'name', 'version', 'algorithm', 'weights', 'metrics', 'training_games',
            ).first()
            if original:
                current = {
                    'name': self.name,
                    'version': self.version,
                    'algorithm': self.algorithm,
                    'weights': self.weights,
                    'metrics': self.metrics,
                    'training_games': self.training_games,
                }
                if current != original:
                    raise ValidationError('게시된 AI 정책 내용은 변경할 수 없습니다.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('세션 재현을 위해 게시된 AI 정책은 삭제할 수 없습니다.')


def deck_card_codes(deck):
    """Card codes a deck can use: main, reserve and trait cards."""
    codes = set(deck.cids.exclude(card__code=None).values_list('card__code', flat=True))
    codes.update(deck.reserve_entries.exclude(card__code=None).values_list('card__code', flat=True))
    if deck.trait_card_id and deck.trait_card.code:
        codes.add(deck.trait_card.code)
    return codes


class SimulatorAIDeck(models.Model):
    """A curated AI opponent: a deck plus its TOML profile (docs/AI_DECK_PROFILE.md).

    Sessions pin the parsed profile (``document['ai_deck']``), so editing a
    profile only affects new games.
    """

    name = models.CharField('AI 이름', max_length=60)
    description = models.CharField('설명', max_length=200, blank=True)
    deck = models.ForeignKey('deck.Deck', on_delete=models.PROTECT, related_name='ai_profiles', verbose_name='덱')
    profile_text = models.TextField(
        'AI 설정(TOML)', blank=True, default=default_ai_profile_text,
        help_text='성향·가중치·상황별 선호·콤보 루트·대처·안전장치. 양식 설명은 docs/AI_DECK_PROFILE.md',
    )
    is_active = models.BooleanField('로비에 표시', default=True)
    sort_order = models.PositiveSmallIntegerField('정렬 순서', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'AI 덱'
        verbose_name_plural = 'AI 덱'

    def __str__(self):
        return self.name

    def profile(self, *, check_codes=False):
        """Parsed profile; raises ``ProfileError`` with Korean messages."""
        allowed = deck_card_codes(self.deck) if check_codes and self.deck_id else None
        return parse_profile_text(self.profile_text, allowed_codes=allowed)

    def clean(self):
        try:
            self.profile(check_codes=True)
        except ProfileError as exc:
            raise ValidationError({'profile_text': str(exc)}) from None

    def payload(self):
        """Normalized profile pinned into a session document."""
        return {'id': self.id, 'name': self.name, 'deck_id': self.deck_id, **self.profile()}


class BattleSession(models.Model):
    preparation = models.JSONField(default=dict, blank=True)
    player1_trait_card = models.ForeignKey('card.Card', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    player2_trait_card = models.ForeignKey('card.Card', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    SESSION_STANDALONE = 'standalone'
    SESSION_TOURNAMENT = 'tournament'
    SESSION_PARTY = 'party'
    SESSION_TYPE_CHOICES = [
        (SESSION_STANDALONE, '일반 계산기'),
        (SESSION_TOURNAMENT, '대회 매치'),
        (SESSION_PARTY, '루멘 파티 교전'),
    ]

    session_type = models.CharField(max_length=16, choices=SESSION_TYPE_CHOICES, default=SESSION_STANDALONE)
    view_token = models.CharField(max_length=64, unique=True)
    control_token = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='battle_sessions',
        null=True,
        blank=True,
    )
    tournament_match = models.OneToOneField(
        'tournament.TournamentMatch',
        on_delete=models.CASCADE,
        related_name='battle_session',
        null=True,
        blank=True,
    )
    player1_name = models.CharField(max_length=60, default='플레이어1')
    player2_name = models.CharField(max_length=60, default='플레이어2')
    player1_character = models.ForeignKey(
        Character,
        on_delete=models.SET_NULL,
        related_name='battle_sessions_as_player1',
        null=True,
        blank=True,
    )
    player2_character = models.ForeignKey(
        Character,
        on_delete=models.SET_NULL,
        related_name='battle_sessions_as_player2',
        null=True,
        blank=True,
    )
    player1_initial_hp = models.IntegerField(default=0)
    player2_initial_hp = models.IntegerField(default=0)
    player1_hp = models.IntegerField(default=0)
    player2_hp = models.IntegerField(default=0)
    player1_fp = models.IntegerField(default=0)
    player2_fp = models.IntegerField(default=0)
    player1_passive_state = models.JSONField(default=dict, blank=True)
    player2_passive_state = models.JSONField(default=dict, blank=True)
    timer_started_at = models.DateTimeField(null=True, blank=True)
    timer_duration_seconds = models.PositiveSmallIntegerField(default=10)
    sudden_death = models.BooleanField(default=False)
    sudden_death_turns_remaining = models.PositiveSmallIntegerField(default=0)
    round_extra_seconds = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '계산기 세션'
        verbose_name_plural = '계산기 세션'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_session_type_display()} #{self.id}: {self.player1_name} vs {self.player2_name}'


class PartyCard(models.Model):
    kind = models.CharField('종류', max_length=8, choices=[('item', '아이템'), ('event', '이벤트')])
    key = models.SlugField('게임 키', max_length=32)
    code = models.CharField('카드 번호', max_length=12, unique=True)
    name = models.CharField('이름', max_length=60)
    effect_text = models.TextField('카드 효과 문구', max_length=2000)
    image_path = models.CharField('카드 이미지 경로', max_length=255)
    effect_box = models.JSONField('설명란 좌표', default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '루멘 파티 카드'
        verbose_name_plural = '루멘 파티 카드'
        ordering = ['code']
        constraints = [models.UniqueConstraint(fields=['kind', 'key'], name='unique_party_card_kind_key')]

    def __str__(self):
        return f'{self.code} · {self.name}'


class PartyRoom(models.Model):
    code = models.CharField(max_length=6, unique=True)
    name = models.CharField(max_length=60, default='루멘 파티')
    status = models.CharField(max_length=12, default='lobby')
    version = models.PositiveIntegerField(default=1)
    document = models.JSONField(default=dict)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class PartyPlayer(models.Model):
    room = models.ForeignKey(PartyRoom, on_delete=models.CASCADE, related_name='players')
    seat = models.PositiveSmallIntegerField()
    token = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=30)
    character = models.ForeignKey(Character, on_delete=models.PROTECT)
    is_host = models.BooleanField(default=False)
    ready = models.BooleanField(default=False)
    hp = models.IntegerField()
    max_hp = models.PositiveIntegerField()
    coins = models.PositiveIntegerField(default=0)
    crystals = models.PositiveSmallIntegerField(default=0)
    position = models.PositiveSmallIntegerField(default=0)
    prepared_fp = models.IntegerField(default=0)
    preparation_turn = models.PositiveIntegerField(default=0)
    battle_immune = models.BooleanField(default=False)
    items = models.JSONField(default=list)
    public_notes = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ['seat']
        constraints = [models.UniqueConstraint(fields=['room', 'seat'], name='party_room_seat_unique')]


class PartyEncounter(models.Model):
    room = models.ForeignKey(PartyRoom, on_delete=models.CASCADE, related_name='encounters')
    session = models.OneToOneField(BattleSession, on_delete=models.CASCADE, related_name='party_encounter')
    player1 = models.ForeignKey(PartyPlayer, on_delete=models.CASCADE, related_name='encounters_as_p1')
    player2 = models.ForeignKey(PartyPlayer, on_delete=models.CASCADE, related_name='encounters_as_p2')
    status = models.CharField(max_length=12, default='active')
    snapshot = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)


class BattleEvent(models.Model):
    EVENT_HP = 'hp'
    EVENT_FP = 'fp'
    EVENT_UNDO = 'undo'
    EVENT_TIMER = 'timer'
    EVENT_SUDDEN_DEATH = 'sudden_death'
    EVENT_PASSIVE = 'passive'
    EVENT_CHARACTER = 'character'
    EVENT_SET_REPORT = 'set_report'
    EVENT_SET_START = 'set_start'
    EVENT_EXTRA_TIME = 'extra_time'
    EVENT_TYPE_CHOICES = [
        (EVENT_HP, '체력 변경'),
        (EVENT_FP, 'FP 변경'),
        (EVENT_UNDO, '되돌리기'),
        (EVENT_TIMER, '타이머'),
        (EVENT_SUDDEN_DEATH, '서든 데스'),
        (EVENT_PASSIVE, '패시브 기록'),
        (EVENT_CHARACTER, '캐릭터 선택'),
        (EVENT_SET_REPORT, '세트 결과 보고'),
        (EVENT_SET_START, '세트 시작'),
        (EVENT_EXTRA_TIME, '추가 시간'),
    ]

    TARGET_PLAYER1 = 'p1'
    TARGET_PLAYER2 = 'p2'
    TARGET_GLOBAL = 'global'
    TARGET_CHOICES = [
        (TARGET_PLAYER1, '플레이어1'),
        (TARGET_PLAYER2, '플레이어2'),
        (TARGET_GLOBAL, '공통'),
    ]

    session = models.ForeignKey(BattleSession, on_delete=models.CASCADE, related_name='events')
    event_uid = models.CharField(max_length=36, unique=True, null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='battle_events',
        null=True,
        blank=True,
    )
    actor_label = models.CharField(max_length=80, blank=True, default='')
    event_type = models.CharField(max_length=24, choices=EVENT_TYPE_CHOICES)
    target = models.CharField(max_length=8, choices=TARGET_CHOICES, default=TARGET_GLOBAL)
    amount = models.IntegerField(null=True, blank=True)
    hp_before = models.IntegerField(null=True, blank=True)
    hp_after = models.IntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    undone = models.BooleanField(default=False)
    undone_event = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        related_name='undo_events',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = '계산기 기록'
        verbose_name_plural = '계산기 기록'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.session_id} {self.event_type} {self.target} {self.amount or ""}'


class BattleSet(models.Model):
    setup_snapshot = models.JSONField(default=dict, blank=True)
    STATUS_RUNNING = 'running'
    STATUS_FINISHED = 'finished'
    STATUS_CHOICES = [
        (STATUS_RUNNING, '진행 중'),
        (STATUS_FINISHED, '종료'),
    ]

    WINNER_PLAYER1 = BattleEvent.TARGET_PLAYER1
    WINNER_PLAYER2 = BattleEvent.TARGET_PLAYER2
    WINNER_CHOICES = [
        (WINNER_PLAYER1, '플레이어1'),
        (WINNER_PLAYER2, '플레이어2'),
    ]

    session = models.ForeignKey(BattleSession, on_delete=models.CASCADE, related_name='sets')
    set_number = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_RUNNING)
    winner_side = models.CharField(max_length=8, choices=WINNER_CHOICES, blank=True, default='')
    player1_confirmed_at = models.DateTimeField(null=True, blank=True)
    player2_confirmed_at = models.DateTimeField(null=True, blank=True)
    player1_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='battle_sets_confirmed_as_player1',
        null=True,
        blank=True,
    )
    player2_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='battle_sets_confirmed_as_player2',
        null=True,
        blank=True,
    )
    forced_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='battle_sets_forced',
        null=True,
        blank=True,
    )
    player1_start_hp = models.IntegerField(default=0)
    player2_start_hp = models.IntegerField(default=0)
    player1_start_fp = models.IntegerField(default=0)
    player2_start_fp = models.IntegerField(default=0)
    player1_end_hp = models.IntegerField(null=True, blank=True)
    player2_end_hp = models.IntegerField(null=True, blank=True)
    player1_end_fp = models.IntegerField(null=True, blank=True)
    player2_end_fp = models.IntegerField(null=True, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = '계산기 세트'
        verbose_name_plural = '계산기 세트'
        ordering = ['set_number']
        constraints = [
            models.UniqueConstraint(fields=['session', 'set_number'], name='unique_battle_set_number'),
        ]

    def __str__(self):
        return f'{self.session_id} set {self.set_number}'


class LumenSimulatorSession(models.Model):
    MODE_MANUAL = 'manual'
    MODE_AUTOMATIC = 'automatic'
    MODE_CHOICES = [
        (MODE_MANUAL, '수동'),
        (MODE_AUTOMATIC, '자동'),
    ]
    CONTROLLER_HUMAN = 'human'
    CONTROLLER_AI = 'ai'
    CONTROLLER_CHOICES = [
        (CONTROLLER_HUMAN, '사람'),
        (CONTROLLER_AI, 'AI'),
    ]

    view_token = models.CharField(max_length=64, unique=True)
    player1_token = models.CharField(max_length=64, unique=True)
    player2_token = models.CharField(max_length=64, unique=True)
    player1_name = models.CharField(max_length=60, default='플레이어1')
    player2_name = models.CharField(max_length=60, default='플레이어2')
    player1_controller = models.CharField(max_length=12, choices=CONTROLLER_CHOICES, default=CONTROLLER_HUMAN)
    player2_controller = models.CharField(max_length=12, choices=CONTROLLER_CHOICES, default=CONTROLLER_HUMAN)
    mode = models.CharField(max_length=16, choices=MODE_CHOICES, default=MODE_MANUAL)
    ruleset_release = models.ForeignKey(
        RulesetRelease,
        on_delete=models.PROTECT,
        related_name='simulator_sessions',
        null=True,
        blank=True,
    )
    automation_failure = models.JSONField(default=dict, blank=True)
    ai_policy = models.ForeignKey(
        SimulatorAIPolicy,
        on_delete=models.SET_NULL,
        related_name='sessions',
        null=True,
        blank=True,
    )
    document = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '시뮬레이터 세션'
        verbose_name_plural = '시뮬레이터 세션'
        ordering = ['-created_at']

    def __str__(self):
        return f'시뮬레이터 #{self.id}: {self.player1_name} vs {self.player2_name}'


class AutomaticIssueReport(models.Model):
    STATUS_OPEN = 'open'
    STATUS_RESOLVED = 'resolved'
    STATUS_CHOICES = [(STATUS_OPEN, '미해결'), (STATUS_RESOLVED, '해결')]
    ORIGIN_ENGINE = 'engine'
    ORIGIN_CLIENT = 'client'
    ORIGIN_USER = 'user'
    ORIGIN_CHOICES = [
        (ORIGIN_ENGINE, '엔진 자동 감지'),
        (ORIGIN_CLIENT, '브라우저 자동 감지'),
        (ORIGIN_USER, '사용자 제보'),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    session = models.ForeignKey(
        LumenSimulatorSession,
        on_delete=models.SET_NULL,
        related_name='issue_reports',
        null=True,
        blank=True,
    )
    ruleset_release = models.ForeignKey(
        RulesetRelease,
        on_delete=models.PROTECT,
        related_name='issue_reports',
        null=True,
        blank=True,
    )
    origin = models.CharField(max_length=12, choices=ORIGIN_CHOICES)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_OPEN)
    error_type = models.CharField(max_length=120, blank=True)
    summary = models.CharField(max_length=500)
    diagnostic = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '오류 제보'
        verbose_name_plural = '오류 제보'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.public_id}: {self.summary[:60]}'


class AutomaticIssueComment(models.Model):
    report = models.ForeignKey(AutomaticIssueReport, on_delete=models.CASCADE, related_name='comments')
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='automatic_issue_comments',
        null=True,
        blank=True,
    )
    role = models.CharField(max_length=12, blank=True)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '오류 제보 댓글'
        verbose_name_plural = '오류 제보 댓글'
        ordering = ['created_at', 'id']


class RealtimePresence(models.Model):
    SCOPE_BATTLE = 'battle'
    SCOPE_SIMULATOR = 'simulator'
    SCOPE_CHOICES = [
        (SCOPE_BATTLE, '계산기'),
        (SCOPE_SIMULATOR, '시뮬레이터'),
    ]

    scope = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    view_token = models.CharField(max_length=64, db_index=True)
    role = models.CharField(max_length=16)
    channel_name = models.CharField(max_length=255, unique=True)
    connected_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['scope', 'view_token', 'role'], name='battlelog_r_scope_9af048_idx'),
            models.Index(fields=['last_seen_at'], name='battlelog_r_last_se_f30c9f_idx'),
        ]

    def __str__(self):
        return f'{self.scope}:{self.view_token}:{self.role}'


class SimulatorRoom(models.Model):
    """사람끼리 대전하기 전 대기실: 방(코드로 참가)과 퀵 매치(무작위 상대).

    각 플레이어는 자기 덱만 고른다. 두 자리가 모두 덱을 고르고 준비하면(퀵 매치는
    짝이 맞는 즉시) 시뮬레이터 대전을 만든다. 방장이 p1, 참가자가 p2 좌석이다.
    자리마다 토큰을 주고 브라우저가 보관한다(로그인하지 않아도 된다).
    """

    KIND_ROOM = 'room'
    KIND_QUICK = 'quick'
    KIND_CHOICES = ((KIND_ROOM, '방'), (KIND_QUICK, '퀵 매치'))

    STATUS_WAITING = 'waiting'
    STATUS_STARTED = 'started'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = (
        (STATUS_WAITING, '대기'),
        (STATUS_STARTED, '시작'),
        (STATUS_CLOSED, '닫힘'),
    )

    code = models.CharField(max_length=8, unique=True)
    kind = models.CharField(max_length=8, choices=KIND_CHOICES, default=KIND_ROOM)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_WAITING)
    # 대전 설정: mode(automatic/manual), ready_timeout_seconds, effect_timeout_seconds
    options = models.JSONField(default=dict, blank=True)

    host_token = models.CharField(max_length=64, unique=True)
    host_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )
    host_name = models.CharField(max_length=40, blank=True, default='')
    host_deck = models.ForeignKey(
        'deck.Deck', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    host_ready = models.BooleanField(default=False)
    host_seen_at = models.DateTimeField(default=timezone.now)
    # 퀵 매치를 기다린 시간은 여기부터 host_seen_at까지다(업적 common.achievements가 쓴다). 대기 화면의 소식이 오래 끊기면
    # 그만큼 뒤로 민다. NULL이면 줄에 선 때(created_at)부터다.
    waiting_since = models.DateTimeField('기다리기 시작한 때', null=True, blank=True)
    # 공개 방(kind=room만): 로비의 공개 방 목록에 보이고 퀵 매치가 빈자리로 배정한다.
    # 비공개 방은 초대 링크·코드로만 들어온다.
    is_public = models.BooleanField(default=False)

    guest_token = models.CharField(max_length=64, null=True, blank=True, unique=True)
    guest_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )
    guest_name = models.CharField(max_length=40, blank=True, default='')
    guest_deck = models.ForeignKey(
        'deck.Deck', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    guest_ready = models.BooleanField(default=False)
    guest_seen_at = models.DateTimeField(null=True, blank=True)

    session = models.ForeignKey(
        'LumenSimulatorSession', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )
    error = models.CharField(max_length=200, blank=True, default='')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['kind', 'status', 'created_at'], name='battlelog_room_queue_idx'),
            models.Index(fields=['is_public', 'status', 'created_at'], name='battlelog_room_public_idx'),
        ]

    def __str__(self):
        return f'{self.kind}:{self.code}:{self.status}'


class SimulatorPlayerSettings(models.Model):
    """계정별 시뮬레이터 설정(``play_settings.py``). 로그인한 플레이어만 쓴다.

    ``settings`` 예: ``{"auto_activate": ["나찰염희"]}`` — 혼자 뜬 임의 효과 발동 선택에서
    이 이름의 카드는 묻지 않고 발동한다.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='simulator_settings',
    )
    settings = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '시뮬레이터 플레이어 설정'
        verbose_name_plural = '시뮬레이터 플레이어 설정'

    def __str__(self):
        return f'{self.user} 시뮬레이터 설정'


class SimulatorRivalHabits(models.Model):
    """AI가 기억하는 플레이어의 버릇(``ai_habits.py``). 카드와 종류마다 낸 횟수와 예상 횟수를 센 숫자뿐이고, 어떤 판이었는지는 남기지 않는다."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='rival_habits')
    # {"ST1-001": [[FP 구간마다 낸 횟수], [구간마다 예상 횟수]], "#0": …}
    habits = models.JSONField(default=dict, blank=True)
    games = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'AI가 기억하는 버릇'
        verbose_name_plural = 'AI가 기억하는 버릇'

    def __str__(self):
        return f'{self.user}의 버릇({self.games}판)'


class SimulatorGameRecord(models.Model):
    """자동 판정 대전 한 게임의 전적과 리플레이(``play_records.py``).

    덱 준비를 거친 대전(AI·방·퀵 매치)에서 로그인한 플레이어가 앉은 게임만 남긴다. 진행 중에는
    장면을 ``SimulatorReplayFrame``에 쌓고, 끝나면 압축해 ``replay``에 합친다. 세션은 한 시간 뒤
    지워지지만 전적은 남는다. 리플레이 본문은 보관 기간이 지나면 지우고 전적 줄만 남긴다.
    """

    STATUS_PLAYING = 'playing'
    STATUS_FINISHED = 'finished'
    STATUS_ABANDONED = 'abandoned'
    STATUS_CHOICES = [
        (STATUS_PLAYING, '진행 중'),
        (STATUS_FINISHED, '끝남'),
        (STATUS_ABANDONED, '중단'),
    ]

    # fit: 자동이 세 단계 사이에 맞춘 AI(``game.ai_difficulty.FITTED``)
    AI_LEVEL_CHOICES = [('easy', '쉬움'), ('normal', '보통'), ('hard', '어려움'), ('fit', '자동 맞춤')]
    AI_REQUESTED_CHOICES = [('auto', '자동'), ('easy', '쉬움'), ('normal', '보통'), ('hard', '어려움')]

    token = models.CharField(max_length=64, unique=True)
    session = models.ForeignKey(
        LumenSimulatorSession, on_delete=models.SET_NULL, related_name='game_records', null=True, blank=True,
    )
    game_number = models.PositiveIntegerField(default=1)
    player1_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name='+', null=True, blank=True,
    )
    player2_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name='+', null=True, blank=True,
    )
    player1_name = models.CharField(max_length=60, default='')
    player2_name = models.CharField(max_length=60, default='')
    player1_controller = models.CharField(max_length=12, default='human')
    player2_controller = models.CharField(max_length=12, default='human')
    # {"id", "name", "icon_img"} — 캐릭터가 지워지거나 바뀌어도 그때 모습을 보여 준다.
    player1_character = models.JSONField(default=dict, blank=True)
    player2_character = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_PLAYING)
    winner = models.CharField(max_length=2, blank=True, default='')
    reason = models.CharField(max_length=60, blank=True, default='')
    turns = models.PositiveIntegerField(default=0)
    # 자리별 특징 {"p1": {"taken": 1200, "low": 300, "dealt": 5000, "feats": {"over_max": 7}}} (play_highlights.py).
    # 업적이 쓴다. 계산하기 전이거나 중단된 게임은 NULL이다.
    highlights = models.JSONField(null=True, blank=True, default=None)
    # 통계(statistic.play_stats)가 쓰는 AI 난이도: 실제로 둔 단계(easy·normal·hard·fit)와 플레이어가 고른 값(auto 포함).
    # AI 대전이 아니거나 난이도를 남기기 전의 게임은 빈 값이다. db_default는 배포 중에 옛 코드가 기록을 만들어도 되게 한다.
    ai_level = models.CharField('AI 난이도', max_length=8, choices=AI_LEVEL_CHOICES, blank=True, default='', db_default='')
    ai_requested = models.CharField('고른 난이도', max_length=8, choices=AI_REQUESTED_CHOICES, blank=True, default='', db_default='')
    # 그때 AI의 세기(``game.ai_difficulty``의 눈금, 0이 평균적인 플레이어). 자동 난이도가 이것으로 플레이어의 실력을 어림한다. 남기기 전의 게임은 NULL이다.
    ai_rating = models.FloatField('AI 세기', null=True, blank=True, default=None)
    # 자리별로 쓴 덱 {"p1": {"id": 12, "name": "…", "trait": 364, "cards": {"카드 id": 장수}}}. 덱을 나중에 고치거나 지워도
    # 그때 구성이 남는다. cards가 없으면 구성을 모르는 자리다. 남기기 전의 게임은 NULL이고 backfill_game_decks로 채운다.
    decks = models.JSONField(null=True, blank=True, default=None)
    match_format = models.CharField(max_length=12, blank=True, default='')
    ruleset_version = models.CharField(max_length=60, blank=True, default='')
    # 장면을 기록한 시점(사람 자리). 예: ["p1"]
    seats = models.JSONField(default=list, blank=True)
    frame_count = models.PositiveIntegerField(default=0)
    last_event_count = models.PositiveIntegerField(default=0)
    # xz(lzma)로 압축한 JSON {"frames": [{"p1": envelope, ...}, ...]}. 보관 기간이 지나면 비운다.
    replay = models.BinaryField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-started_at']
        verbose_name = '대전 전적'
        verbose_name_plural = '대전 전적'
        constraints = [
            models.UniqueConstraint(fields=['session', 'game_number'], name='unique_simulator_game_record'),
        ]
        indexes = [
            models.Index(fields=['player1_user', '-started_at']),
            models.Index(fields=['player2_user', '-started_at']),
            models.Index(fields=['status', 'updated_at']),
        ]

    def __str__(self):
        return f'{self.player1_name} vs {self.player2_name} ({self.get_status_display()})'


class SimulatorReplayFrame(models.Model):
    """진행 중인 게임의 리플레이 장면 하나. 게임이 끝나면 ``SimulatorGameRecord.replay``로 합치고 지운다."""

    record = models.ForeignKey(SimulatorGameRecord, on_delete=models.CASCADE, related_name='frames')
    index = models.PositiveIntegerField()
    # 자리별 envelope {"p1": {...}}. 행동 목록·주소처럼 다시 볼 때 필요 없는 것은 뺀다.
    data = models.JSONField(default=dict)

    class Meta:
        ordering = ['record', 'index']
        constraints = [
            models.UniqueConstraint(fields=['record', 'index'], name='unique_simulator_replay_frame'),
        ]


class SavedReplay(models.Model):
    """계정이 저장한 리플레이(``play_records.py``). 저장한 리플레이는 보관 기간이 지나도 지우지 않는다.

    리플레이 주소를 받은 사람도 저장할 수 있다. 공개(``is_public``)는 그 게임의 플레이어만 고를 수 있고,
    공개한 리플레이는 로비의 "공개 리플레이" 목록에 올라 누구나 볼 수 있다.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_replays')
    record = models.ForeignKey(SimulatorGameRecord, on_delete=models.CASCADE, related_name='saves')
    # 저장한 사람이 고른 시점(p1·p2)
    seat = models.CharField(max_length=2, default='p1')
    title = models.CharField(max_length=80, blank=True, default='')
    is_public = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '저장한 리플레이'
        verbose_name_plural = '저장한 리플레이'
        constraints = [
            models.UniqueConstraint(fields=['user', 'record'], name='unique_saved_replay'),
        ]
        indexes = [
            models.Index(fields=['is_public', '-created_at']),
        ]

    def __str__(self):
        return self.title or str(self.record)


class ComboResearchRoute(models.Model):
    """훈련장의 콤보 루트 연구에서 저장한 루트(``combo_research.py``).

    ``route``는 단계 목록(시동기·캐치·콤보·효과, 쓴 속도와 발동한 효과), ``conditions``는 사람이 범위를
    고친 조건(HP·FP·시동기·카드 영역·카운터/토큰·상태)이다. 공개한 루트는 누구나 본다.
    """

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='combo_research_routes',
    )
    character_id = models.IntegerField()
    character_name = models.CharField(max_length=40, blank=True, default='')
    name = models.CharField(max_length=80)
    note = models.TextField(blank=True, default='')
    route = models.JSONField(default=list)
    conditions = models.JSONField(default=dict)
    damage = models.IntegerField(default=0)
    is_public = models.BooleanField(default=True)
    # 연구한 대전의 카드 규칙 릴리스 버전(카드 효과가 바뀌면 다시 확인할 수 있게)
    release_version = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = '콤보 루트 연구'
        verbose_name_plural = '콤보 루트 연구'
        indexes = [
            models.Index(fields=['character_id', 'is_public']),
        ]

    def __str__(self):
        return f'{self.character_name} · {self.name}'
