"""대전 통계: 관리자 화면(``statistic.admin_views``)의 승률 계산.

근거는 자동 판정 대전의 전적(``battlelog.SimulatorGameRecord``)이다. 로그인한 사람이 앉은 게임만 기록되고, 연습·튜토리얼·수동 대전은
없다. 한 게임을 자리 두 개(``Seat``)로 보고, 승률은 언제나 ``승 ÷ (승 + 패)``다(무승부와 중단은 빼고 센다).

표본이 작은 승률은 쉽게 흔들린다. 그래서 승률마다 윌슨 95% 구간을 함께 내고, ``FEW_GAMES``보다 적으면 화면이 흐리게 보인다.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from math import sqrt

from django.utils import timezone

from battlelog.game.ai_difficulty import EASY, FITTED, HARD, LABELS, NORMAL, TARGET_RATES
from battlelog.models import SimulatorGameRecord
from battlelog.play_records import _plain_name

FEW_GAMES = 10
LEVELS = (EASY, NORMAL, HARD, FITTED)
UNKNOWN_LEVEL = ''
LEVEL_NAMES = {**{level: LABELS[level] for level in LEVELS}, UNKNOWN_LEVEL: '기록 없음'}
REASON_NAMES = {
    'hp_zero': '체력 0', 'concede': '항복', 'no_response_disqualification': '응답 없음 실격', 'card_effect': '카드 효과로 승리', '': '기타',
}
# 이보다 긴 기간의 추이는 하루가 아니라 한 주씩 묶는다.
DAILY_LIMIT = 31


class Tally:
    """승·패·무. ``rate``는 판이 없으면 ``None``."""

    __slots__ = ('wins', 'losses', 'draws')

    def __init__(self, wins=0, losses=0, draws=0):
        self.wins, self.losses, self.draws = wins, losses, draws

    def add(self, result):
        if result is None:
            self.draws += 1
        elif result:
            self.wins += 1
        else:
            self.losses += 1

    @property
    def games(self):
        return self.wins + self.losses + self.draws

    @property
    def decided(self):
        return self.wins + self.losses

    @property
    def rate(self):
        return self.wins / self.decided if self.decided else None

    @property
    def few(self):
        return self.decided < FEW_GAMES

    @property
    def interval(self):
        """승률의 윌슨 95% 구간."""
        n = self.decided
        if not n:
            return None
        z = 1.96
        center = self.rate + z * z / (2 * n)
        spread = z * sqrt(self.rate * (1 - self.rate) / n + z * z / (4 * n * n))
        scale = 1 + z * z / n
        return max(0.0, (center - spread) / scale), min(1.0, (center + spread) / scale)


@dataclass(slots=True)
class Seat:
    user_id: int | None
    name: str
    character_id: int | None
    character_name: str
    is_ai: bool
    won: bool | None  # 무승부는 None


@dataclass(slots=True)
class Game:
    id: int
    day: date
    started_at: datetime
    seats: tuple
    reason: str
    turns: int
    ai_level: str
    ai_requested: str

    @property
    def ai(self):
        """AI가 앉은 자리. 사람끼리의 게임이면 ``None``."""
        return next((seat for seat in self.seats if seat.is_ai), None)

    @property
    def human(self):
        """AI와 겨룬 사람의 자리."""
        return next((seat for seat in self.seats if not seat.is_ai), None)

    @property
    def is_ai_game(self):
        return any(seat.is_ai for seat in self.seats)


@dataclass(slots=True)
class Period:
    """현지 날짜로 정한 기간(양 끝 포함). 비어 있는 끝은 한계가 없다."""

    start: date | None
    end: date | None

    def filter(self, queryset, field_name):
        if self.start:
            queryset = queryset.filter(**{f'{field_name}__gte': _midnight(self.start)})
        if self.end:
            queryset = queryset.filter(**{f'{field_name}__lt': _midnight(self.end + timedelta(days=1))})
        return queryset

    @property
    def days(self):
        return (self.end - self.start).days + 1 if self.start and self.end else None

    def previous(self):
        """바로 앞의 같은 길이. 시작이나 끝이 없으면 ``None``."""
        if not self.days:
            return None
        return Period(self.start - timedelta(days=self.days), self.start - timedelta(days=1))


def _midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def recent(days, today=None):
    today = today or timezone.localdate()
    return Period(today - timedelta(days=days - 1), today)


def _character(value):
    value = value if isinstance(value, dict) else {}
    key = str(value.get('id') or '')
    return (int(key) if key.isdigit() else None), str(value.get('name') or '알 수 없음')


def records(period, *, kind='all', level=None, exclude_staff=False):
    """조건에 맞는 끝난 게임의 쿼리. ``kind``는 all·pvp·ai, ``level``은 AI 난이도(``UNKNOWN_LEVEL`` 포함)."""
    from django.db.models import Q

    rows = period.filter(SimulatorGameRecord.objects.filter(status=SimulatorGameRecord.STATUS_FINISHED), 'started_at')
    ai_game = Q(player1_controller='ai') | Q(player2_controller='ai')
    if kind == 'ai':
        rows = rows.filter(ai_game)
    elif kind == 'pvp':
        rows = rows.exclude(ai_game)
    if level is not None:
        rows = rows.filter(ai_game, ai_level=level)
    if exclude_staff:
        # NULL이 섞인 exclude는 비로그인 상대의 게임까지 빼므로 번호로 거른다.
        from django.contrib.auth.models import User

        staff = list(User.objects.filter(is_staff=True).values_list('id', flat=True))
        rows = rows.exclude(Q(player1_user__isnull=False, player1_user__in=staff) | Q(player2_user__isnull=False, player2_user__in=staff))
    return rows


def load_games(period, **filters):
    """통계에 필요한 칸만 읽은 게임들(오래된 순). 리플레이 본문은 읽지 않는다."""
    games = []
    rows = records(period, **filters).order_by('started_at', 'id').values_list(
        'id', 'started_at', 'winner', 'reason', 'turns', 'ai_level', 'ai_requested',
        'player1_user_id', 'player1_name', 'player1_controller', 'player1_character',
        'player2_user_id', 'player2_name', 'player2_controller', 'player2_character',
    )
    for pk, started_at, winner, reason, turns, ai_level, ai_requested, *players in rows:
        seats = []
        for index, side in enumerate(('p1', 'p2')):
            user_id, name, controller, character = players[index * 4:index * 4 + 4]
            character_id, character_name = _character(character)
            seats.append(Seat(
                user_id, _plain_name(name or '', character or {}), character_id, character_name,
                controller == 'ai', None if winner not in ('p1', 'p2') else winner == side,
            ))
        games.append(Game(
            pk, timezone.localtime(started_at).date(), started_at, tuple(seats), str(reason or '').partition(':')[0], turns or 0,
            ai_level or UNKNOWN_LEVEL, ai_requested or '',
        ))
    return games


# ---------------------------------------------------------------------------
# 묶어 세기


def target_of(level, tally):
    """난이도의 목표 승률(``TARGET_RATES``)과 견준 결과. ``off``는 95% 구간이 목표를 통째로 벗어났을 때만 참이라, 판이 적으면 쉽게 뜨지 않는다."""
    if level not in LEVELS:
        return None
    low, high = TARGET_RATES.get(level, (0.0, 1.0))
    text = '제한 없음' if (low, high) == (0.0, 1.0) else f'{high:.0%} 미만' if low == 0.0 else f'{low * 100:.0f}~{high:.0%}'
    interval = tally.interval
    return {'text': text, 'off': bool(interval) and (interval[1] < low or interval[0] > high)}


def tally_by(pairs):
    """``(열쇠, 이겼는지)`` 쌍을 열쇠마다 센다."""
    result = defaultdict(Tally)
    for key, won in pairs:
        result[key].add(won)
    return result


def ai_tally(games):
    """AI가 이긴 비율."""
    tally = Tally()
    for game in games:
        if game.ai:
            tally.add(game.ai.won)
    return tally


def tally_by_level(rows):
    """``(열쇠, 난이도, 이겼는지)``를 열쇠마다 ``(전체, {난이도: Tally})``로 센다."""
    result = defaultdict(lambda: (Tally(), defaultdict(Tally)))
    for key, level, won in rows:
        total, levels = result[key]
        total.add(won)
        levels[level].add(won)
    return result


def reasons(games):
    counted = Counter(game.reason for game in games)
    return [(REASON_NAMES.get(reason, reason), count) for reason, count in counted.most_common()]


def average_turns(games):
    turns = [game.turns for game in games if game.turns]
    return sum(turns) / len(turns) if turns else None


def player_ids(games):
    return {seat.user_id for game in games for seat in game.seats if seat.user_id and not seat.is_ai}


def buckets(period, days):
    """추이의 가로축 ``(묶음의 첫날 목록, 날짜 → 묶음의 첫날)``. 짧은 기간은 하루, 길면 월요일부터 한 주씩이다."""
    if not days and not (period.start and period.end):
        return [], lambda day: day
    first = period.start or min(days)
    last = period.end or max(days)
    if (last - first).days < DAILY_LIMIT:
        return [first + timedelta(days=n) for n in range((last - first).days + 1)], lambda day: day

    def week(day):
        return day - timedelta(days=day.weekday())

    axis, current = [], week(first)
    while current <= last:
        axis.append(current)
        current += timedelta(days=7)
    return axis, week


def rate_trend(period, pairs_by_series):
    """승률 추이. ``pairs_by_series``: ``[(이름, [(날짜, 이겼는지)])]``. 판이 없는 구간은 값이 ``None``."""
    axis, bucket = buckets(period, [day for _name, pairs in pairs_by_series for day, _won in pairs])
    series = []
    for name, pairs in pairs_by_series:
        tallies = tally_by((bucket(day), won) for day, won in pairs)
        series.append({
            'name': name,
            'values': [tallies[day].rate if day in tallies else None for day in axis],
            'counts': [tallies[day].decided if day in tallies else 0 for day in axis],
        })
    return {'labels': [day.isoformat() for day in axis], 'weekly': len(axis) > 1 and (axis[1] - axis[0]).days == 7, 'series': series}


def count_trend(period, days_by_series):
    """건수 추이. ``days_by_series``: ``[(이름, [날짜])]``."""
    axis, bucket = buckets(period, [day for _name, days in days_by_series for day in days])
    series = []
    for name, days in days_by_series:
        counted = Counter(bucket(day) for day in days)
        series.append({'name': name, 'values': [counted.get(day, 0) for day in axis]})
    return {'labels': [day.isoformat() for day in axis], 'weekly': len(axis) > 1 and (axis[1] - axis[0]).days == 7, 'series': series}


# ---------------------------------------------------------------------------
# 캐릭터 상성


def versus(games):
    """``{(내 캐릭터, 상대 캐릭터): Tally}``와 캐릭터 이름. 같은 캐릭터끼리는 승률이 늘 반반이라 판 수만 뜻이 있다."""
    table = defaultdict(Tally)
    names = {}
    for game in games:
        first, second = game.seats
        for seat in game.seats:
            if seat.character_id:
                names[seat.character_id] = seat.character_name
        if not first.character_id or not second.character_id:
            continue
        table[first.character_id, second.character_id].add(first.won)
        table[second.character_id, first.character_id].add(second.won)
    return table, names


def versus_ai(games):
    """AI 대전의 상성. 세로는 플레이어 캐릭터, 가로는 AI 캐릭터다."""
    table = defaultdict(Tally)
    names = {}
    for game in games:
        human, ai = game.human, game.ai
        if not human or not ai:
            continue
        for seat in (human, ai):
            if seat.character_id:
                names[seat.character_id] = seat.character_name
        if human.character_id and ai.character_id:
            table[human.character_id, ai.character_id].add(human.won)
    return table, names


def character_totals(games, *, humans_only=False):
    """캐릭터마다의 성적. 같은 캐릭터끼리의 게임은 승패에서 빼고 ``mirrors``로 따로 센다."""
    totals, mirrors, picks = defaultdict(Tally), Counter(), Counter()
    for game in games:
        first, second = game.seats
        same = first.character_id == second.character_id
        for seat in game.seats:
            if not seat.character_id or (humans_only and seat.is_ai):
                continue
            picks[seat.character_id] += 1
            if same:
                mirrors[seat.character_id] += 1
            else:
                totals[seat.character_id].add(seat.won)
    return totals, mirrors, picks


# ---------------------------------------------------------------------------
# 플레이어


@dataclass(slots=True)
class PlayerRow:
    user_id: int
    name: str = ''
    total: Tally = field(default_factory=Tally)
    pvp: Tally = field(default_factory=Tally)
    ai: Tally = field(default_factory=Tally)
    characters: Counter = field(default_factory=Counter)
    last_played: datetime | None = None


def player_rows(games):
    """로그인한 플레이어마다의 성적. 이름은 마지막 게임에서 쓴 이름이고, 화면은 회원 정보의 닉네임으로 바꿔 보인다."""
    rows = {}
    for game in games:
        for seat in game.seats:
            if seat.is_ai or not seat.user_id:
                continue
            row = rows.get(seat.user_id)
            if row is None:
                row = rows[seat.user_id] = PlayerRow(seat.user_id)
            row.name = seat.name or row.name
            row.total.add(seat.won)
            (row.ai if game.is_ai_game else row.pvp).add(seat.won)
            row.characters[seat.character_name] += 1
            row.last_played = game.started_at
    return rows


def seats_of(games, user_id):
    """그 회원의 ``(게임, 내 자리, 상대 자리)``. 한 계정이 양쪽에 앉은 게임은 뺀다."""
    found = []
    for game in games:
        mine = [index for index, seat in enumerate(game.seats) if seat.user_id == user_id and not seat.is_ai]
        if len(mine) == 1:
            found.append((game, game.seats[mine[0]], game.seats[1 - mine[0]]))
    return found
