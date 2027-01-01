"""캐릭터 상세 탭에 덧붙이는 시뮬레이터·카드 풀·덱·대회·Q&A 집계 도우미."""
from collections import Counter, defaultdict

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from common.language import translated_card_field, translated_character_field
from common.nicknames import name_expression
from common.rule_links import related_rules_for_card
from deck.models import CardInDeck, Deck
from qna.models import QNA
from statistic import play_stats
from statistic.card_usage import MIN_CARDS
from statistic.models import CSDeck
from tournament.models import Tournament, TournamentDeckSubmission

from .models import Card, Character

MASTERY_MIN_GAMES = 5
MASTERY_LIMIT = 8
TOP_CARDS_LIMIT = 5
TOP_DECKS_LIMIT = 5
TOP_RIVALS_LIMIT = 5
TOP_QNA_LIMIT = 6
TOP_RULES_LIMIT = 5
SIMULATOR_STATS_CACHE_KEY = 'card:character_simulator_stats:v1'
SIMULATOR_STATS_CACHE_SECONDS = 60

POSITION_KEYS = ('상단', '중단', '하단')
TYPE_KEYS = ('공격', '수비', '특수', '특성')


def _empty_tally():
    return [0, 0, 0]  # wins, losses, draws


def _tally_add(bucket, won):
    if won is None:
        bucket[2] += 1
    elif won:
        bucket[0] += 1
    else:
        bucket[1] += 1


def _to_tally(bucket):
    return play_stats.Tally(bucket[0], bucket[1], bucket[2])


def _load_simulator_snapshot(*, use_cache=True):
    """끝난 시뮬레이터 게임 전체를 캐릭터별 경량 집계(JSON 직렬화 가능 구조)로 묶어 캐싱한다."""
    if use_cache:
        cached = cache.get(SIMULATOR_STATS_CACHE_KEY)
        if cached is not None:
            return cached

    # char_id -> {pvp_total, mirrors, turns_sum, turns_cnt, rivals, pvp_users, all_users}
    by_char = {}

    def slot(cid):
        entry = by_char.get(cid)
        if entry is None:
            entry = by_char[cid] = {
                'games': 0,
                'mirrors': 0,
                'pvp_total': _empty_tally(),
                'turns_sum': 0,
                'turns_cnt': 0,
                'rivals': {},
                'pvp_users': {},
                'all_users': {},
            }
        return entry

    games = play_stats.load_games(play_stats.Period(None, None), kind='all')
    for game in games:
        first, second = game.seats
        # 같은 계정이 양쪽에 앉은 연습/테스트성 게임은 제외한다.
        if first.user_id and second.user_id and first.user_id == second.user_id:
            continue
        is_pvp = not game.is_ai_game
        is_mirror = bool(first.character_id and first.character_id == second.character_id)
        seen_turn_chars = set()

        for index in (0, 1):
            mine = game.seats[index]
            rival = game.seats[1 - index]
            if not mine.character_id:
                continue
            entry = slot(mine.character_id)
            if is_pvp:
                if mine.character_id not in seen_turn_chars:
                    seen_turn_chars.add(mine.character_id)
                    entry['games'] += 1
                    if game.turns:
                        entry['turns_sum'] += game.turns
                        entry['turns_cnt'] += 1
                if is_mirror:
                    entry['mirrors'] += 1
                else:
                    _tally_add(entry['pvp_total'], mine.won)
                    if rival.character_id:
                        rb = entry['rivals'].setdefault(rival.character_id, _empty_tally())
                        _tally_add(rb, mine.won)

            if mine.user_id and not mine.is_ai:
                uid = mine.user_id
                ab = entry['all_users'].setdefault(uid, _empty_tally())
                _tally_add(ab, mine.won)
                if is_pvp:
                    pb = entry['pvp_users'].setdefault(uid, _empty_tally())
                    _tally_add(pb, mine.won)

    if use_cache:
        cache.set(SIMULATOR_STATS_CACHE_KEY, by_char, SIMULATOR_STATS_CACHE_SECONDS)
    return by_char


def _rank_players(raw_users, user_meta, *, min_games=MASTERY_MIN_GAMES, limit=MASTERY_LIMIT):
    """윌슨 95% 신뢰하한(statistic.play_stats.Tally.interval[0]) 기준으로 장인 랭킹을 정렬한다."""
    ranked = []
    for uid, bucket in raw_users.items():
        if uid not in user_meta:
            continue
        tally = _to_tally(bucket)
        if tally.decided < min_games:
            continue
        interval = tally.interval
        score = interval[0] if interval else 0.0
        ranked.append((score, tally, uid))

    ranked.sort(key=lambda item: (-item[0], -item[1].decided, -item[1].wins, item[2]))
    rows = []
    for rank, (score, tally, uid) in enumerate(ranked[:limit], start=1):
        meta = user_meta[uid]
        rows.append({
            'rank': rank,
            'user_id': uid,
            'name': meta['name'],
            'icon_img': meta['icon_img'],
            'profile_url': reverse('common:userpage', args=[uid]),
            'games': tally.games,
            'decided': tally.decided,
            'wins': tally.wins,
            'losses': tally.losses,
            'draws': tally.draws,
            'win_rate': round(tally.rate * 100, 1) if tally.rate is not None else 0.0,
            'mastery_score': round(score * 100, 1),
        })
    return rows


def build_character_mastery(character_id, language, *, use_cache=True):
    """시뮬레이터 장인 랭킹(대인전·전체)과 캐릭터 대인전 종합 성적·상대별 상성."""
    snapshot = _load_simulator_snapshot(use_cache=use_cache)
    entry = snapshot.get(int(character_id))
    if not entry:
        return {
            'min_games': MASTERY_MIN_GAMES,
            'summary': {
                'games': 0,
                'mirrors': 0,
                'wins': 0,
                'losses': 0,
                'draws': 0,
                'win_rate': None,
                'avg_turns': None,
            },
            'pvp': [],
            'all': [],
            'rivals': [],
        }

    pvp_users = entry['pvp_users']
    all_users = entry['all_users']
    candidate_ids = set(pvp_users) | set(all_users)
    user_meta = {}
    if candidate_ids:
        for user in User.objects.filter(pk__in=candidate_ids).select_related('data__character'):
            icon_img = ''
            try:
                if user.data.character and user.data.character.icon_img:
                    icon_img = user.data.character.icon_img
            except AttributeError:
                pass
            user_meta[user.pk] = {
                'name': user.nickname,
                'icon_img': icon_img,
            }

    total = _to_tally(entry['pvp_total'])
    rival_ids = list(entry['rivals'])
    rival_chars = {
        char.pk: char
        for char in Character.objects.filter(pk__in=rival_ids).prefetch_related('translations')
    } if rival_ids else {}

    rivals = []
    for rival_id, bucket in entry['rivals'].items():
        rival_char = rival_chars.get(rival_id)
        if not rival_char:
            continue
        tally = _to_tally(bucket)
        if tally.decided <= 0:
            continue
        rivals.append({
            'character_id': rival_id,
            'name': translated_character_field(rival_char, language, 'name'),
            'icon_img': rival_char.icon_img or '',
            'wins': tally.wins,
            'losses': tally.losses,
            'draws': tally.draws,
            'decided': tally.decided,
            'win_rate': round(tally.rate * 100, 1) if tally.rate is not None else 0.0,
        })
    rivals.sort(key=lambda item: (-item['decided'], -item['win_rate'], item['character_id']))

    return {
        'min_games': MASTERY_MIN_GAMES,
        'summary': {
            'games': entry['games'],
            'mirrors': entry['mirrors'],
            'wins': total.wins,
            'losses': total.losses,
            'draws': total.draws,
            'win_rate': round(total.rate * 100, 1) if total.rate is not None else None,
            'avg_turns': round(entry['turns_sum'] / entry['turns_cnt'], 1) if entry['turns_cnt'] else None,
        },
        'pvp': _rank_players(pvp_users, user_meta),
        'all': _rank_players(all_users, user_meta),
        'rivals': rivals[:TOP_RIVALS_LIMIT],
    }


def build_character_card_summary(char, language):
    """캐릭터 카드 풀 요약(장수, 분류, 상/중/하단 분포, 평균 속도·데미지, 카드 목록 링크)."""
    cards = list(
        Card.objects.filter(character=char)
        .exclude(type='토큰')
        .values('type', 'ultimate', 'pos', 'frame', 'damage')
    )
    type_counts = Counter()
    pos_counts = Counter()
    ultimate_count = 0
    frames = []
    damages = []
    playable_total = 0

    for row in cards:
        ctype = row['type'] or ''
        if ctype in TYPE_KEYS:
            type_counts[ctype] += 1
        if ctype != '특성':
            playable_total += 1
        if row['ultimate']:
            ultimate_count += 1
        if ctype == '공격':
            if row['pos'] in POSITION_KEYS:
                pos_counts[row['pos']] += 1
            if isinstance(row['frame'], int):
                frames.append(row['frame'])
            if isinstance(row['damage'], int) and row['damage'] > 0:
                damages.append(row['damage'])

    pos_total = sum(pos_counts.values())
    positions = [
        {
            'key': key,
            'count': pos_counts[key],
            'pct': round(pos_counts[key] / pos_total * 100, 1) if pos_total else 0.0,
        }
        for key in POSITION_KEYS
    ]

    return {
        'total': playable_total,
        'ultimate_count': ultimate_count,
        'types': {
            'attack': type_counts['공격'],
            'defense': type_counts['수비'],
            'special': type_counts['특수'],
            'passive': type_counts['특성'],
        },
        'positions': positions,
        'avg_frame': round(sum(frames) / len(frames), 1) if frames else None,
        'avg_damage': round(sum(damages) / len(damages)) if damages else None,
        'list_url': f"{reverse('card:index')}?char={char.id}",
    }


def build_character_decks_and_tournaments(char, language):
    """공개 인기 덱, 주요 채용 카드 Top 5, 대회 입상·제출 기록."""
    public_qs = Deck.objects.filter(
        character=char,
        deleted=False,
        visibility=Deck.VISIBILITY_PUBLIC,
        tournament_copy=False,
    )
    total_public_decks = public_qs.count()
    top_decks_rows = (
        public_qs.annotate(
            author_name=name_expression('author'),
            like_count=Count('deck_like', filter=Q(deck_like__like=True)),
        )
        .order_by('-like_count', '-created', '-id')[:TOP_DECKS_LIMIT]
    )
    top_decks = [
        {
            'id': deck.id,
            'name': deck.name,
            'author_id': deck.author_id,
            'author_name': deck.author_name,
            'author_url': reverse('common:userpage', args=[deck.author_id]),
            'likes': deck.like_count,
            'created': timezone.localtime(deck.created).strftime('%Y-%m-%d'),
            'url': reverse('deck:detail', args=[deck.id]),
        }
        for deck in top_decks_rows
    ]

    # 주요 채용 카드 집계: 최소 장수를 채운 공개 덱 기준(statistic.card_usage.MIN_CARDS와 동일).
    valid_deck_ids = list(
        public_qs.annotate(total_cards=Count('cids')).filter(total_cards__gt=0).values_list('id', flat=True)
    )
    deck_card_totals = Counter()
    card_deck_counts = Counter()
    card_copy_sums = Counter()
    if valid_deck_ids:
        entries = list(
            CardInDeck.objects.filter(deck_id__in=valid_deck_ids)
            .exclude(card__type='특성')
            .values_list('deck_id', 'card_id', 'count')
        )
        for deck_id, _card_id, count in entries:
            deck_card_totals[deck_id] += max(int(count or 0), 0)
        qualified_decks = {deck_id for deck_id, total in deck_card_totals.items() if total >= MIN_CARDS}
        for deck_id, card_id, count in entries:
            if deck_id in qualified_decks:
                card_deck_counts[card_id] += 1
                card_copy_sums[card_id] += max(int(count or 0), 1)
        qualified_count = len(qualified_decks)
    else:
        qualified_count = 0

    top_card_ids = [card_id for card_id, _cnt in card_deck_counts.most_common(TOP_CARDS_LIMIT)]
    card_map = {
        card.pk: card
        for card in Card.objects.filter(pk__in=top_card_ids).prefetch_related('translations')
    } if top_card_ids else {}

    top_cards = []
    for card_id in top_card_ids:
        card = card_map.get(card_id)
        if not card or not qualified_count:
            continue
        deck_cnt = card_deck_counts[card_id]
        top_cards.append({
            'id': card.id,
            'name': translated_card_field(card, language, 'name'),
            'img_sm': card.img_sm or card.img_mid or card.img,
            'rate': round(deck_cnt / qualified_count * 100, 1),
            'avg_count': round(card_copy_sums[card_id] / deck_cnt, 1),
            'url': reverse('card:detail', args=[card.id]),
        })

    cs_qs = (
        CSDeck.objects.filter(deck__character=char, deck__deleted=False)
        .select_related('cs', 'deck', 'user_model__data')
        .order_by('-cs__datetime', 'place_num', '-id')
    )
    cs_total = cs_qs.count()
    tournaments = []
    for row in cs_qs[:TOP_DECKS_LIMIT]:
        is_public = row.deck.visibility == Deck.VISIBILITY_PUBLIC
        if row.user_model_id:
            player_name = row.user_model.nickname
        else:
            player_name = row.user or ''
        tournaments.append({
            'event_name': row.cs.name,
            'date': row.cs.datetime.isoformat() if row.cs.datetime else '',
            'place': row.place_num or 0,
            'deck_name': row.deck.name,
            'deck_url': reverse('deck:detail', args=[row.deck_id]) if is_public else '',
            'player_name': player_name,
        })

    submission_count = TournamentDeckSubmission.objects.filter(
        deck__character=char,
        participant__tournament__visibility=Tournament.VISIBILITY_PUBLIC,
        participant__ai_deck__isnull=True,
    ).count()

    return {
        'deck_count': total_public_decks,
        'qualified_deck_count': qualified_count,
        'deck_list_url': f"{reverse('deck:index')}?char={char.id}",
        'deck_create_url': f"{reverse('deck:create')}?char={char.id}",
        'tournament_stats_url': reverse('tournament:stats'),
        'decks': top_decks,
        'top_cards': top_cards,
        'cs_total': cs_total,
        'submission_count': submission_count,
        'tournaments': tournaments,
    }


def build_character_qna_and_rules(char, language, identity_card_ids=()):
    """캐릭터 카드에 연결된 공식 Q&A와 관련 룰북 항목."""
    qna_rows = (
        QNA.objects.filter(cards__character=char)
        .distinct()
        .order_by('-faq', '-created_at', '-id')[:TOP_QNA_LIMIT]
    )
    qnas = [
        {
            'id': qna.id,
            'title': qna.title,
            'faq': bool(qna.faq),
            'url': reverse('qna:detail', args=[qna.id]),
        }
        for qna in qna_rows
    ]

    seed_cards = list(
        Card.objects.filter(Q(character=char, type='특성') | Q(pk__in=list(identity_card_ids)))
        .prefetch_related('translations')
    )
    seen_hrefs = set()
    rules = []
    for card in seed_cards:
        for entry in related_rules_for_card(card, language=language, limit=3):
            href = entry.get('href') or ''
            if not href or href in seen_hrefs:
                continue
            seen_hrefs.add(href)
            rules.append({
                'book_label': entry.get('book_label', ''),
                'number': entry.get('number', ''),
                'title': entry.get('title', ''),
                'summary': entry.get('summary', ''),
                'href': href,
            })
            if len(rules) >= TOP_RULES_LIMIT:
                break
        if len(rules) >= TOP_RULES_LIMIT:
            break

    return {
        'qnas': qnas,
        'rules': rules,
    }


def build_character_insights(char, language, *, identity_card_ids=(), use_cache=True):
    """캐릭터 상세 화면의 확장 탭 자료를 한 번에 모아 반환한다."""
    return {
        'mastery': build_character_mastery(char.id, language, use_cache=use_cache),
        'card_summary': build_character_card_summary(char, language),
        'meta': build_character_decks_and_tournaments(char, language),
        'references': build_character_qna_and_rules(char, language, identity_card_ids=identity_card_ids),
    }
