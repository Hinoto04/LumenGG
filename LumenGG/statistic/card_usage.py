"""카드 채용률: 기간 안의 덱 가운데 그 카드를 넣은 덱의 비율.

덱을 모으는 곳은 셋이다(``SOURCES``).

- ``decks``: 덱 빌더에서 그 기간에 만든 덱. 지운 덱과 ``MIN_CARDS``장보다 적은 만들다 만 덱은 뺀다.
- ``games``: 그 기간의 자동 판정 대전에서 사람이 실제로 쓴 덱. 같은 사람이 같은 구성으로 여러 판 해도 한 덱으로 세고, 승률은 판마다
  센다. 전적에 덱이 남은 게임만 있다(``SimulatorGameRecord.decks``, 지난 게임은 ``backfill_game_decks``로 채운다).
- ``tournament``: 그 기간에 열린 대회의 입상 덱과 제출 덱.

특성은 덱의 카드 목록이 아니라 따로 고르는 칸이라 1장으로 함께 센다. 교체 카드는 세지 않는다.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.utils import timezone

from card.models import Card
from deck.models import CardInDeck, Deck

from .play_stats import Tally, buckets, records

DECKS = 'decks'
GAMES = 'games'
TOURNAMENT = 'tournament'
SOURCES = {DECKS: '만든 덱', GAMES: '대전에 쓴 덱', TOURNAMENT: '대회 덱'}
MIN_CARDS = 20


@dataclass(slots=True)
class DeckEntry:
    day: date  # 만든 날. 대전에 쓴 덱은 마지막으로 쓴 날
    owner: object
    character_id: int
    cards: dict  # {카드 id: 장수}
    hands: dict = field(default_factory=dict)  # {카드 id: 시작 패 장수}
    deck_id: int | None = None
    name: str = ''
    games: Tally = field(default_factory=Tally)
    played_on: set = field(default_factory=set)  # 대전에 쓴 날들


@dataclass(slots=True)
class CardRow:
    card: dict
    decks: int
    rate: float
    average: float  # 넣은 덱의 평균 장수
    copies: list  # [(장수, 덱 수)]
    hand_rate: float | None  # 넣은 덱 가운데 시작 패에 둔 덱
    games: Tally
    change: float | None = None  # 앞 기간과의 차이


def deck_entries(source, period, *, character_id=None, public_only=False, latest_only=False):
    """조건에 맞는 덱들. ``latest_only``는 한 사람이 같은 캐릭터로 만든 덱 가운데 마지막 것만 남긴다."""
    if source == GAMES:
        entries = _game_entries(period, character_id)
    else:
        decks = _tournament_decks(period) if source == TOURNAMENT else _made_decks(period, public_only)
        entries = _stored_entries(decks, character_id)
    entries.sort(key=lambda entry: entry.day)
    if latest_only:
        entries = list({(entry.owner, entry.character_id): entry for entry in entries}.values())
    return entries


def _made_decks(period, public_only):
    rows = period.filter(Deck.objects.filter(deleted=False, tournament_copy=False), 'created')
    if public_only:
        rows = rows.filter(visibility=Deck.VISIBILITY_PUBLIC)
    return {pk: timezone.localtime(created).date() for pk, created in rows.values_list('id', 'created')}


def _tournament_decks(period):
    from tournament.models import TournamentDeckSubmission

    from .models import CSDeck

    placed = CSDeck.objects.all()
    if period.start:
        placed = placed.filter(cs__datetime__gte=period.start)
    if period.end:
        placed = placed.filter(cs__datetime__lte=period.end)
    decks = dict(placed.values_list('deck_id', 'cs__datetime'))
    submitted = period.filter(
        TournamentDeckSubmission.objects.filter(deck__isnull=False, participant__ai_deck__isnull=True),
        'participant__tournament__event_date',
    )
    for deck_id, event_date in submitted.values_list('deck_id', 'participant__tournament__event_date'):
        decks.setdefault(deck_id, timezone.localtime(event_date).date())
    return decks


def _stored_entries(days, character_id):
    """덱 번호 → 날짜를 덱의 지금 구성으로."""
    rows = Deck.objects.filter(id__in=list(days))
    if character_id:
        rows = rows.filter(character_id=character_id)
    entries = {}
    for pk, author_id, deck_character, trait, name in rows.values_list('id', 'author_id', 'character_id', 'trait_card_id', 'name'):
        entries[pk] = DeckEntry(days[pk], author_id, deck_character, {}, deck_id=pk, name=name)
        if trait:
            entries[pk].cards[trait] = 1
    totals = Counter()
    for deck_id, card_id, count, hand in CardInDeck.objects.filter(deck_id__in=list(entries)).values_list(
        'deck_id', 'card_id', 'count', 'hand',
    ):
        entry = entries[deck_id]
        totals[deck_id] += count
        entry.cards[card_id] = max(count, 1) if card_id not in entry.cards else entry.cards[card_id]
        if hand:
            entry.hands[card_id] = hand
    return [entry for pk, entry in entries.items() if totals[pk] >= MIN_CARDS]


def _game_entries(period, character_id):
    entries = {}
    rows = records(period).filter(decks__isnull=False).order_by('started_at').values_list(
        'id', 'started_at', 'winner', 'decks', 'player1_user_id', 'player1_controller', 'player1_character',
        'player2_user_id', 'player2_controller', 'player2_character',
    )
    for pk, started_at, winner, decks, *players in rows:
        day = timezone.localtime(started_at).date()
        for index, side in enumerate(('p1', 'p2')):
            user_id, controller, character = players[index * 3:index * 3 + 3]
            deck = (decks or {}).get(side) or {}
            seat_character = str((character or {}).get('id') or '')
            if controller == 'ai' or not deck.get('cards') or not seat_character.isdigit():
                continue
            seat_character = int(seat_character)
            if character_id and seat_character != character_id:
                continue
            cards = {int(card): int(count) for card, count in deck['cards'].items() if str(card).isdigit()}
            if deck.get('trait'):
                cards.setdefault(int(deck['trait']), 1)
            # 로그인하지 않은 상대는 누구인지 모르므로 게임마다 다른 사람으로 본다.
            owner = user_id or f'game-{pk}'
            key = (owner, seat_character, frozenset(cards.items()))
            entry = entries.get(key)
            if entry is None:
                entry = entries[key] = DeckEntry(day, owner, seat_character, cards, deck_id=deck.get('id'), name=deck.get('name') or '')
            entry.day = day
            entry.played_on.add(day)
            entry.games.add(None if winner not in ('p1', 'p2') else winner == side)
    return list(entries.values())


def card_rows(entries, previous=None):
    """카드마다의 채용률(높은 순). ``previous``는 앞 기간의 덱들이다(비교할 덱이 없으면 차이를 내지 않는다)."""
    total = len(entries)
    copies, hands, games = defaultdict(Counter), Counter(), defaultdict(Tally)
    for entry in entries:
        for card_id, count in entry.cards.items():
            copies[card_id][count] += 1
            hands[card_id] += card_id in entry.hands
            tally = games[card_id]
            tally.wins += entry.games.wins
            tally.losses += entry.games.losses
            tally.draws += entry.games.draws
    has_hands = any(entry.hands for entry in entries)
    before = Counter(card_id for entry in previous or [] for card_id in entry.cards)
    cards = card_info(copies)
    rows = []
    for card_id, counted in copies.items():
        if card_id not in cards:
            continue  # 지워진 카드
        decks = sum(counted.values())
        rate = decks / total
        rows.append(CardRow(
            cards[card_id], decks, rate, sum(count * n for count, n in counted.items()) / decks, sorted(counted.items()),
            hands[card_id] / decks if has_hands else None, games[card_id],
            rate - before[card_id] / len(previous) if previous else None,
        ))
    rows.sort(key=lambda row: (-row.rate, row.card['code'] or '', row.card['name']))
    return rows


def card_info(ids):
    fields = ('id', 'name', 'code', 'type', 'ultimate', 'img_sm', 'img', 'character_id', 'character__name')
    return {row['id']: row for row in Card.objects.filter(id__in=list(ids)).values(*fields)}


def card_kind(card):
    """걸러 보기에 쓰는 분류. 얼티밋은 공격·특수와 따로 본다."""
    return '얼티밋' if card['ultimate'] else card['type'] or '기타'


def usage_trend(period, entries, card_id):
    """그 카드의 채용률 추이(덱이 없는 구간은 ``None``). 대전에 쓴 덱은 쓴 구간마다 한 번씩 센다."""
    axis, bucket = buckets(period, [day for entry in entries for day in entry.played_on or (entry.day,)])
    total, used = Counter(), Counter()
    for entry in entries:
        for day in {bucket(day) for day in entry.played_on or (entry.day,)}:
            total[day] += 1
            used[day] += card_id in entry.cards
    return {
        'labels': [day.isoformat() for day in axis], 'weekly': len(axis) > 1 and (axis[1] - axis[0]).days == 7,
        'series': [{
            'name': '채용률', 'values': [used[day] / total[day] if total[day] else None for day in axis],
            'counts': [total[day] for day in axis],
        }],
    }


def usage_by_character(entries, card_id):
    """``[(캐릭터 id, 넣은 덱, 전체 덱, 비율)]``. 한 덱도 넣지 않은 캐릭터는 뺀다."""
    total, used = Counter(), Counter()
    for entry in entries:
        total[entry.character_id] += 1
        used[entry.character_id] += card_id in entry.cards
    rows = [(key, used[key], total[key], used[key] / total[key]) for key in total if used[key]]
    return sorted(rows, key=lambda row: (-row[3], -row[1]))
