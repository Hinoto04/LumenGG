"""관리자 화면의 통계(주소는 ``common.admin_site``). 계산은 ``play_stats``와 ``card_usage``에 있다."""
import logging
from datetime import date, timedelta
from functools import wraps

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone

from card.models import Card, Character
from common.admin_site import DECK_PERMISSION, GAME_PERMISSION

from . import card_usage, play_stats
from .play_stats import LEVEL_NAMES, LEVELS, UNKNOWN_LEVEL, Period, Tally, recent

logger = logging.getLogger(__name__)

PERIODS = [('7', '7일'), ('30', '30일'), ('90', '90일'), ('all', '전체')]
KINDS = [('all', '모든 대전'), ('pvp', '사람끼리'), ('ai', 'AI 상대')]
# 주소에 쓰는 난이도 값. 기록이 없는 게임은 빈 문자열이라 따로 적는다.
LEVEL_CHOICES = [*((level, LEVEL_NAMES[level]) for level in LEVELS), ('none', LEVEL_NAMES[UNKNOWN_LEVEL])]
DASHBOARD_SECONDS = 60
RECENT_GAMES = 30
RECENT_DECKS = 12


def stats_page(site, function, permission):
    """권한을 확인하고 관리자 화면 틀에 끼워 보여 준다. ``function``은 ``(템플릿 이름, 값)``을 돌려준다."""

    @wraps(function)
    def view(request, *args, **kwargs):
        if not request.user.has_perm(permission):
            raise PermissionDenied
        template, context = function(request, *args, **kwargs)
        request.current_app = site.name
        return TemplateResponse(request, f'admin/stats/{template}.html', {**site.each_context(request), **context})

    return view


# ---------------------------------------------------------------------------
# 거르는 조건


def _day(value):
    try:
        return date.fromisoformat(str(value or ''))
    except ValueError:
        return None


def _number(value):
    """주소에서 온 번호. 숫자가 아니면 ``None``."""
    value = str(value or '')
    return int(value) if value.isascii() and value.isdigit() and len(value) < 19 else None


def _choice(value, choices, default):
    return value if value in {key for key, _label in choices} else default


class Filters:
    """모든 통계 화면이 함께 쓰는 조건. 화면 위 한 줄에 놓이고 아래의 모든 숫자에 똑같이 걸린다."""

    def __init__(self, request, *, kind='all', period='30', fields=('kind', 'staff')):
        query = request.GET
        self.fields = fields
        start, end = _day(query.get('from')), _day(query.get('to'))
        self.name = query.get('period') or ('custom' if start or end else period)
        if self.name == 'custom' and (start or end):
            if start and end and start > end:
                start, end = end, start
            self.period = Period(start, end)
        else:
            self.name = _choice(self.name, PERIODS, period)
            self.period = Period(None, None) if self.name == 'all' else recent(int(self.name))
        self.kind = _choice(query.get('kind'), KINDS, kind) if 'kind' in fields else kind
        self.level = _choice(query.get('level'), LEVEL_CHOICES, '') if 'level' in fields else ''
        self.exclude_staff = 'staff' in fields and query.get('staff') == 'no'
        self.old_ai = 'old' in fields and query.get('old') == 'yes'

    periods = PERIODS
    kinds = KINDS
    levels = LEVEL_CHOICES

    @property
    def label(self):
        if self.name != 'custom':
            return '전체 기간' if self.name == 'all' else f'최근 {self.name}일'
        return f"{self.period.start or '처음'} ~ {self.period.end or '오늘'}"

    @property
    def game_filters(self):
        level = None if not self.level else UNKNOWN_LEVEL if self.level == 'none' else self.level
        return {'kind': self.kind, 'level': level, 'exclude_staff': self.exclude_staff}

    def games(self):
        return play_stats.load_games(self.period, **self.game_filters)

    def previous_games(self):
        before = self.period.previous()
        return play_stats.load_games(before, **self.game_filters) if before else None

    @property
    def query(self):
        """다른 통계 화면으로 넘어갈 때 이어 갈 조건."""
        from urllib.parse import urlencode

        values = {'period': self.name}
        if self.name == 'custom':
            values.update({key: value.isoformat() for key, value in (('from', self.period.start), ('to', self.period.end)) if value})
        if 'kind' in self.fields:  # 화면마다 기본값이 달라 언제나 적는다.
            values['kind'] = self.kind
        if self.level:
            values['level'] = self.level
        if self.exclude_staff:
            values['staff'] = 'no'
        if self.old_ai:
            values['old'] = 'yes'
        return urlencode(values)


def _page(title, filters, **context):
    return {'title': title, 'filters': filters, 'few_games': play_stats.FEW_GAMES, **context}


def _change(now, before):
    """앞 기간보다 늘어난 비율. 앞 기간이 비었으면 ``None``."""
    return (now - before) / before if before else None


def _rows(tallies, names=None, *, minimum=1):
    """``{열쇠: Tally}``를 판이 많은 순서의 표로."""
    rows = [
        {'key': key, 'name': names.get(key, key) if names else key, 'tally': tally}
        for key, tally in tallies.items() if tally.games >= minimum
    ]
    return sorted(rows, key=lambda row: (-row['tally'].games, str(row['name'])))


# ---------------------------------------------------------------------------
# 화면


def _summary(games, before=None):
    """판 수·플레이어·AI 승률·평균 턴. ``before``가 있으면 앞 기간과의 차이도 낸다."""
    pvp = [game for game in games if not game.is_ai_game]
    players = play_stats.player_ids(games)
    ai = play_stats.ai_tally(games)
    summary = {
        'games': len(games), 'pvp': len(pvp), 'ai_games': len(games) - len(pvp), 'players': len(players),
        'ai': ai, 'turns': play_stats.average_turns(games),
    }
    if before is not None:
        old_ai = play_stats.ai_tally(before)
        summary['games_change'] = _change(len(games), len(before))
        summary['players_change'] = _change(len(players), len(play_stats.player_ids(before)))
        if ai.rate is not None and old_ai.rate is not None:
            summary['ai_change'] = ai.rate - old_ai.rate
    return summary


def _daily_chart(period, games):
    chart = play_stats.count_trend(period, [
        ('사람끼리', [game.day for game in games if not game.is_ai_game]),
        ('AI 상대', [game.day for game in games if game.is_ai_game]),
    ])
    return {**chart, 'type': 'columns', 'unit': '판'}


def _character_names():
    return dict(Character.objects.values_list('id', 'name'))


def _picked_characters(games, names):
    """사람이 고른 캐릭터를 사람 상대와 AI 상대로 나눠 센다. AI가 쓴 캐릭터는 세지 않는다."""
    people, _mirrors, people_picks = play_stats.character_totals([game for game in games if not game.is_ai_game])
    against_ai, _mirrors, ai_picks = play_stats.character_totals([game for game in games if game.is_ai_game], humans_only=True)
    picks = people_picks + ai_picks
    most, total = max(picks.values(), default=0), sum(picks.values())
    return [
        {
            'id': key, 'name': names.get(key, key), 'count': count, 'share': count / total,
            'pvp': people_picks[key], 'pvp_width': people_picks[key] / most, 'pvp_tally': people.get(key, Tally()),
            'ai': ai_picks[key], 'ai_width': ai_picks[key] / most, 'ai_tally': against_ai.get(key, Tally()),
        }
        for key, count in picks.most_common()
    ]


def overview(request):
    filters = Filters(request)
    games = filters.games()
    unfinished = filters.period.filter(
        play_stats.SimulatorGameRecord.objects.filter(status=play_stats.SimulatorGameRecord.STATUS_ABANDONED), 'started_at',
    ).count()
    reasons = play_stats.reasons(games)
    return 'overview', _page(
        '대전 현황', filters, summary=_summary(games, filters.previous_games()), daily=_daily_chart(filters.period, games),
        picks=_picked_characters(games, _character_names()),
        reasons=[{'name': name, 'count': count, 'share': count / len(games)} for name, count in reasons],
        unfinished=unfinished,
    )


def _current_ai():
    """지금 로비에서 고를 수 있는 AI의 ``{이름: 캐릭터 이름}``. 전적에는 이름만 남으므로 이름으로 잇는다."""
    from battlelog.models import SimulatorAIDeck

    return dict(SimulatorAIDeck.objects.filter(is_active=True).values_list('name', 'deck__character__name'))


def _level_rows(groups, columns, name_of, extra=()):
    """열쇠마다 전체와 난이도별 승률을 담은 표의 줄(판이 많은 순서). ``extra``는 판이 없어도 보일 열쇠들이다."""
    rows = [
        {'key': key, 'name': name_of(key), 'tally': groups[key][0], 'levels': [groups[key][1].get(level) for level, _name in columns]}
        for key in [*groups, *(key for key in extra if key not in groups)]
    ]
    return sorted(rows, key=lambda row: (-row['tally'].games, str(row['name'])))


def ai(request):
    filters = Filters(request, kind='ai', fields=('level', 'staff', 'old'))
    current = _current_ai()
    every_game = [game for game in filters.games() if game.ai and game.human]
    before = filters.previous_games()
    games = every_game
    # 등록된 AI가 하나도 없으면 가릴 기준이 없으므로 모두 보인다.
    only_current = bool(current) and not filters.old_ai
    if only_current:
        games = [game for game in every_game if game.ai.name in current]
        before = before and [game for game in before if game.ai and game.ai.name in current]
    by_level = play_stats.tally_by((game.ai_level, game.ai.won) for game in games)
    level_games = {level: [game for game in games if game.ai_level == level] for level in by_level}
    trend = play_stats.rate_trend(filters.period, [
        (LEVEL_NAMES[level], [(game.day, game.ai.won) for game in level_games[level]])
        for level in (*LEVELS, UNKNOWN_LEVEL) if level in level_games
    ])
    # 색은 난이도를 따라간다. 거르거나 판이 없는 난이도가 있어도 남은 난이도의 색은 바뀌지 않는다.
    slots = {LEVEL_NAMES[level]: slot for slot, level in enumerate((*LEVELS, UNKNOWN_LEVEL), start=1)}
    for series in trend['series']:
        series['slot'] = slots[series['name']] if series['name'] != LEVEL_NAMES[UNKNOWN_LEVEL] else 'muted'
    names = _character_names()
    # 난이도 하나로 거르면 나눌 것이 없다.
    columns = [] if filters.level else [
        (level, LEVEL_NAMES[level]) for level in (*LEVELS, UNKNOWN_LEVEL) if level != UNKNOWN_LEVEL or level in by_level
    ]
    characters_of = {**{game.ai.name: game.ai.character_name for game in games}, **current}
    return 'ai', _page(
        'AI 승률', filters, summary=_summary(games, before), only_current=only_current, ai_count=len(current),
        hidden=len(every_game) - len(games), columns=[name for _level, name in columns], current=current,
        levels=[
            {
                'level': level, 'name': LEVEL_NAMES[level], 'tally': by_level[level], 'target': play_stats.target_of(level, by_level[level]),
                'auto': sum(game.ai_requested == 'auto' for game in level_games[level]),
                'turns': play_stats.average_turns(level_games[level]),
            }
            for level in (*LEVELS, UNKNOWN_LEVEL) if level in by_level
        ],
        trend={**trend, 'type': 'lines', 'format': 'percent', 'reference': 0.5, 'reference_name': '반반 50%'},
        opponents=[
            {**row, 'character': characters_of.get(row['key'], ''), 'gone': row['key'] not in current}
            for row in _level_rows(
                play_stats.tally_by_level((game.ai.name, game.ai_level, game.ai.won) for game in games), columns, str,
                extra=current,
            )
        ],
        against=_level_rows(play_stats.tally_by_level(
            (game.human.character_id, game.ai_level, game.ai.won) for game in games if game.human.character_id
        ), columns, lambda key: names.get(key, key)),
        no_levels=UNKNOWN_LEVEL in by_level,
    )


def _user_names(ids):
    users = User.objects.filter(id__in=list(ids)).select_related('data')
    return {user.id: {'name': user.nickname, 'username': user.username, 'staff': user.is_staff} for user in users}


def players(request):
    filters = Filters(request)
    minimum = min(_number(request.GET.get('min')) or 1, 1000)
    query = ' '.join(str(request.GET.get('q') or '').split())[:40]
    rows = play_stats.player_rows(filters.games())
    users = _user_names(rows)
    found = []
    for row in rows.values():
        user = users.get(row.user_id) or {'name': row.name, 'username': '', 'staff': False}
        if row.total.games < minimum or (query and query.casefold() not in f"{user['name']} {user['username']}".casefold()):
            continue
        character, played = row.characters.most_common(1)[0]
        found.append({**user, 'row': row, 'main': character, 'main_games': played})
    found.sort(key=lambda item: (-item['row'].total.games, item['name']))
    return 'players', _page('플레이어 승률', filters, players=found, minimum=minimum, query=query, player_count=len(rows))


def player(request, user_id):
    user = User.objects.select_related('data').filter(pk=user_id).first()
    if user is None:
        raise Http404
    filters = Filters(request, period='all', fields=('kind',))
    seats = play_stats.seats_of(filters.games(), user_id)
    ai_games = [(game, mine, rival) for game, mine, rival in seats if rival.is_ai]
    pvp_games = [(game, mine, rival) for game, mine, rival in seats if not rival.is_ai]

    def tally(rows):
        result = Tally()
        for _game, mine, _rival in rows:
            result.add(mine.won)
        return result

    names = _character_names()
    people = play_stats.tally_by((rival.user_id, mine.won) for _game, mine, rival in pvp_games if rival.user_id)
    people_names = {key: value['name'] for key, value in _user_names(people).items()}
    trend = play_stats.rate_trend(filters.period, [
        ('사람 상대', [(game.day, mine.won) for game, mine, _rival in pvp_games]),
        ('AI 상대', [(game.day, mine.won) for game, mine, _rival in ai_games]),
    ])
    for slot, series in enumerate(trend['series'], start=1):
        series['slot'] = slot
    return 'player', _page(
        f'{user.nickname}의 성적', filters, player=user, total=tally(seats), pvp=tally(pvp_games), ai=tally(ai_games),
        trend={**trend, 'type': 'lines', 'format': 'percent', 'reference': 0.5, 'reference_name': '반반 50%'},
        mine=_rows(play_stats.tally_by((mine.character_id, mine.won) for _game, mine, _rival in seats if mine.character_id), names),
        rivals=_rows(play_stats.tally_by((rival.character_id, mine.won) for _game, mine, rival in seats if rival.character_id), names),
        people=_rows(people, people_names),
        levels=[
            {'name': LEVEL_NAMES[level], 'tally': tally([row for row in ai_games if row[0].ai_level == level])}
            for level in (*LEVELS, UNKNOWN_LEVEL) if any(row[0].ai_level == level for row in ai_games)
        ],
        recent=[
            {'game': game, 'mine': mine, 'rival': rival, 'level': LEVEL_NAMES[game.ai_level] if rival.is_ai and game.ai_level else ''}
            for game, mine, rival in reversed(seats[-RECENT_GAMES:])
        ],
    )


def _shade(tally):
    """상성표 한 칸의 색 단계(-4~4). 반반은 0이다."""
    if tally.rate is None:
        return 0
    gap = tally.rate - 0.5
    step = sum(abs(gap) >= edge for edge in (0.03, 0.08, 0.15, 0.25))
    return step if gap >= 0 else -step


def _matrix(table, names, order):
    rows = []
    for row_id in order:
        cells = []
        for column_id in order:
            tally = table.get((row_id, column_id))
            cells.append({
                'row': names.get(row_id, row_id), 'column': names.get(column_id, column_id), 'tally': tally,
                'same': row_id == column_id, 'shade': _shade(tally) if tally else 0,
            })
        if any(cell['tally'] for cell in cells):
            rows.append({'id': row_id, 'name': names.get(row_id, row_id), 'cells': cells})
    return rows


def characters(request):
    filters = Filters(request, kind='pvp')
    games = filters.games()
    against_ai = filters.kind == 'ai'
    table, names = (play_stats.versus_ai if against_ai else play_stats.versus)(games)
    names = {**names, **{key: name for key, name in _character_names().items() if key in names}}
    totals, mirrors, picks = play_stats.character_totals(games, humans_only=against_ai)
    order = [key for key, _count in picks.most_common()]
    order += sorted({key for pair in table for key in pair} - set(order))
    seats = sum(picks.values())
    return 'characters', _page(
        '캐릭터 상성', filters, against_ai=against_ai, games=len(games),
        columns=[{'id': key, 'name': names.get(key, key)} for key in order], matrix=_matrix(table, names, order),
        rows=[
            {'id': key, 'name': names.get(key, key), 'tally': totals.get(key, Tally()), 'mirrors': mirrors[key],
             'picks': picks[key], 'share': picks[key] / seats}
            for key in order if picks[key]
        ],
    )


def character(request, character_id):
    target = Character.objects.filter(pk=character_id).first()
    if target is None:
        raise Http404
    filters = Filters(request, kind='pvp')
    games = [game for game in filters.games() if any(seat.character_id == character_id for seat in game.seats)]
    seats = [
        (game, game.seats[index], game.seats[1 - index])
        for game in games for index in (0, 1)
        if game.seats[index].character_id == character_id and not (filters.kind == 'ai' and game.seats[index].is_ai)
    ]
    others = [(game, mine, rival) for game, mine, rival in seats if rival.character_id != character_id]
    total = Tally()
    for _game, mine, _rival in others:
        total.add(mine.won)
    trend = play_stats.rate_trend(filters.period, [('승률', [(game.day, mine.won) for game, mine, _rival in others])])
    people = play_stats.tally_by((mine.user_id, mine.won) for _game, mine, _rival in seats if mine.user_id and not mine.is_ai)
    return 'character', _page(
        f'{target.name}의 상성', filters, character=target, total=total, mirrors=len(games) - len({game.id for game, _m, _r in others}),
        games=len(games), turns=play_stats.average_turns(games),
        trend={**trend, 'type': 'lines', 'format': 'percent', 'reference': 0.5, 'reference_name': '반반 50%'},
        rivals=_rows(play_stats.tally_by((rival.character_id, mine.won) for _g, mine, rival in others if rival.character_id), _character_names()),
        people=_rows(people, {key: value['name'] for key, value in _user_names(people).items()}),
    )


def cards(request):
    filters = Filters(request, period='90', fields=())
    source = _choice(request.GET.get('source'), list(card_usage.SOURCES.items()), card_usage.DECKS)
    choices = list(Character.objects.order_by('name').values('id', 'name'))
    character_id = _number(request.GET.get('character'))
    character_id = character_id if any(row['id'] == character_id for row in choices) else None
    options = {
        'public_only': source == card_usage.DECKS and request.GET.get('public') == 'yes', 'latest_only': request.GET.get('latest') == 'yes',
    }
    entries = card_usage.deck_entries(source, filters.period, character_id=character_id, **options)
    before = filters.period.previous()
    previous = card_usage.deck_entries(source, before, character_id=character_id, **options) if before else []
    rows = card_usage.card_rows(entries, previous)
    kinds = [kind for kind in ('특성', '얼티밋', '공격', '수비', '특수') if any(card_usage.card_kind(row.card) == kind for row in rows)]
    names = {row['id']: row['name'] for row in choices}
    focus = None
    card_id = _number(request.GET.get('card'))
    picked = card_usage.card_info([card_id]).get(card_id) if card_id else None
    if picked:
        everyone = entries if not character_id else card_usage.deck_entries(source, filters.period, **options)
        using = [entry for entry in entries if card_id in entry.cards]
        focus = {
            'card': picked, 'row': next((row for row in rows if row.card['id'] == card_id), None),
            'trend': {**card_usage.usage_trend(filters.period, entries, card_id), 'type': 'lines', 'format': 'percent', 'count_name': '덱'},
            'characters': [
                {'id': key, 'name': names.get(key, key), 'used': used, 'total': total, 'rate': rate}
                for key, used, total, rate in card_usage.usage_by_character(everyone, card_id)
            ],
            'decks': [entry for entry in reversed(using) if entry.deck_id][:RECENT_DECKS],
        }
    owners = len({entry.owner for entry in entries})
    return 'cards', _page(
        '카드 채용률', filters, source=source, sources=card_usage.SOURCES.items(), characters=choices, character_id=character_id,
        character_name=names.get(character_id), options=options, rows=[{'row': row, 'kind': card_usage.card_kind(row.card)} for row in rows],
        kinds=kinds, decks=len(entries), previous_decks=len(previous), owners=owners, focus=focus, card_id=card_id if picked else None,
        has_results=source == card_usage.GAMES, minimum_cards=card_usage.MIN_CARDS,
        card_names=list(Card.objects.exclude(type='토큰').order_by('name').values('id', 'name', 'code')),
    )


# ---------------------------------------------------------------------------
# 첫 화면


def dashboard(request):
    """관리자 첫 화면의 요약. 무엇이 잘못돼도 관리 메뉴는 열려야 하므로 실패하면 요약만 비운다."""
    try:
        return {
            'games': _dashboard_games() if request.user.has_perm(GAME_PERMISSION) else None,
            'tasks': _tasks(request.user),
        }
    except Exception:
        logger.exception('관리자 첫 화면의 요약을 만들지 못했습니다.')
        return {'games': None, 'tasks': [], 'failed': True}


def _dashboard_games():
    today = timezone.localdate()

    def build():
        month = play_stats.load_games(recent(14, today))
        week = [game for game in month if game.day > today - timedelta(days=7)]
        before = [game for game in month if game.day <= today - timedelta(days=7)]
        return {
            'summary': _summary(week, before), 'daily': _daily_chart(recent(14, today), month),
            'today': sum(game.day == today for game in week),
        }

    return cache.get_or_set(f'admin-dashboard-games:{today}', build, DASHBOARD_SECONDS)


def _tasks(user):
    """손볼 것과 새 소식. 볼 권한이 있는 것만 센다."""
    from battlelog.models import AutomaticIssueReport
    from deck.models import Deck
    from tournament.models import Tournament

    week = timezone.now() - timedelta(days=7)
    items = [
        ('battlelog.view_automaticissuereport', '미해결 오류 제보', '건', 'battlelog_automaticissuereport', 'status__exact=open', True,
         lambda: AutomaticIssueReport.objects.filter(status=AutomaticIssueReport.STATUS_OPEN).count()),
        ('card.view_card', '미검수 카드', '장', 'card_card', 'effect_review=unreviewed', True,
         lambda: Card.objects.exclude(effect_definition__reviewed=True).count()),
        ('tournament.view_tournament', '진행 중인 대회', '개', 'tournament_tournament', 'status__exact=running', False,
         lambda: Tournament.objects.filter(status=Tournament.STATUS_RUNNING).count()),
        (DECK_PERMISSION, '7일 동안 만든 덱', '개', 'deck_deck', '', False,
         lambda: Deck.objects.filter(deleted=False, tournament_copy=False, created__gte=week).count()),
        ('auth.view_user', '7일 동안 가입한 회원', '명', 'auth_user', '', False,
         lambda: User.objects.filter(date_joined__gte=week).count()),
    ]
    return [
        {
            'name': name, 'unit': unit, 'count': cache.get_or_set(f'admin-dashboard-task:{model}', count, DASHBOARD_SECONDS),
            'url': reverse(f'admin:{model}_changelist') + (f'?{query}' if query else ''), 'todo': todo,
        }
        for permission, name, unit, model, query, todo, count in items if user.has_perm(permission)
    ]
