"""업적. 이루면 꾸미기 하나가 열린다.

- 일반 업적(``ACHIEVEMENTS``) → 프로필 패널
- 캐릭터 숙련 ``win-<캐릭터 id>``(그 캐릭터로 5승) → 그 캐릭터 색의 단색 슬리브
- 캐릭터 미션 ``mission-<캐릭터 id>``(``CHARACTER_MISSIONS``) → 그 캐릭터의 카드 일러스트 슬리브

정의는 코드에, 달성 기록은 ``UserAchievement``에 둔다. 한 번 이룬 업적은 나중에 덱을 지우거나 해도 거두지 않는다.
``evaluate``가 아직 이루지 못한 것만 다시 센다. 예전에 만든 덱·대전 기록·대회도 모두 센다.
언제 부르고 어떻게 알리는지는 ``common.unlocks``에 있다.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from django.db.models import Count, Q

from .cosmetics import (
    FREE_SLEEVES, NEUTRAL_CHARACTER_ID, PANELS, art_sleeve_key, character_color, color_sleeve_key, sleeve_for,
)
from .language import translated_character_field, ui_text

# 혼자 만든 대회로 우승 업적을 얻지 못하게 하는 최소 참가 인원(사람만)
CHAMPION_MINIMUM_PLAYERS = 4
# 단색 슬리브를 여는 데 필요한, 그 캐릭터로 이긴 대전 수
CHARACTER_WINS = 5
# 기념 패널을 주는 대회. 누구나 같은 이름의 대회를 만들 수 있으므로 번호로 지정한다.
NEW_LCDCS_1_TOURNAMENT_ID = 31


@dataclass(frozen=True)
class Achievement:
    key: str
    name: str
    description: str
    stat: str
    goal: int = 1
    # 이미 끝난 행사처럼 새로 이룰 수 없는 업적. 이룬 사람에게만 보이고 전체 수에도 이룬 사람만 넣는다.
    limited: bool = False


ACHIEVEMENTS = {item.key: item for item in (
    Achievement('first_deck', '첫 설계', '덱을 1개 작성하기', 'decks'),
    Achievement('deck_characters', '다재다능', '서로 다른 캐릭터 5명의 덱을 작성하기', 'deck_characters', 5),
    Achievement('deck_likes', '인기 덱', '내 덱이 받은 추천 10개 모으기', 'deck_likes', 10),
    Achievement('first_battle', '첫 대전', '시뮬레이터 대전 1판을 끝까지 마치기', 'battles'),
    Achievement('battle_50', '백전노장', '시뮬레이터 대전 50판을 끝까지 마치기', 'battles', 50),
    Achievement('ai_wins', '기계 사냥꾼', 'AI를 상대로 10번 이기기', 'ai_wins', 10),
    Achievement('pvp_wins', '호적수', '로그인한 다른 플레이어를 상대로 10번 이기기', 'pvp_wins', 10),
    Achievement('tournament_join', '출사표', '대회에 1번 참가하기', 'tournaments_joined'),
    Achievement('tournament_host', '판을 여는 자', '대회를 1번 주최해 끝까지 마치기', 'tournaments_hosted'),
    Achievement('tournament_win', '챔피언', '4명 이상이 참가한 대회에서 우승하기', 'tournaments_won'),
    Achievement('new_lcdcs_1', '대문을 연 사람', 'NEW LCDCS 1회에 참가하기', 'new_lcdcs_1', limited=True),
)}
PANEL_REWARDS = {panel.achievement: panel for panel in PANELS.values() if panel.achievement}


@dataclass(frozen=True)
class CharacterMission:
    """캐릭터 미션 하나. ``count(stats, 캐릭터 id)``가 ``goal`` 이상이면 이룬 것이다.

    ``stats``는 ``PlayerStats``다. 새로 셀 것이 있으면 거기에 속성을 더해 쓴다.
    """

    name: str
    description: str
    count: Callable[['PlayerStats', int], int]
    goal: int = 1


# 캐릭터 id → 미션. 미션이 없는 캐릭터의 일러스트 슬리브는 업적 화면에도 나오지 않는다. 예:
#   2: CharacterMission('니아의 사냥', '니아로 AI를 10번 이기기', lambda stats, pk: ..., 10),
# 이름·설명의 번역은 common/language.py에 넣는다. 그림이 있는 캐릭터(cosmetics.ART_SLEEVE_CHARACTERS)만 넣을 수 있다.
CHARACTER_MISSIONS: dict[int, CharacterMission] = {}

WIN = 'win'
MISSION = 'mission'
CHARACTER_KEY = re.compile(rf'^({WIN}|{MISSION})-(\d{{1,9}})$')
SLEEVE_KEYS = {WIN: color_sleeve_key, MISSION: art_sleeve_key}
SLEEVE_NAMES = {WIN: '{name} 단색', MISSION: '{name} 일러스트'}

# 업적 화면의 묶음 (종류, 제목, 설명). 웹과 앱이 함께 쓴다.
GROUPS = (
    ('general', '업적', '이루면 프로필 패널이 열립니다.'),
    (WIN, '캐릭터 숙련', '캐릭터마다 시뮬레이터 대전에서 5번 이기면 그 캐릭터 색의 단색 슬리브가 열립니다.'),
    (MISSION, '캐릭터 미션', '캐릭터마다 정해진 미션을 이루면 그 캐릭터의 카드 일러스트 슬리브가 열립니다.'),
)


def character_key(kind, character_id):
    return f'{kind}-{character_id}'


def split_character_key(key):
    """캐릭터 업적 key → ``(종류, 캐릭터 id)``. 캐릭터 업적이 아니면 None."""
    match = CHARACTER_KEY.match(key)
    return (match.group(1), int(match.group(2))) if match else None


class PlayerStats:
    """업적에 쓰는 통계. 필요한 값만 그때 한 번 센다."""

    def __init__(self, user):
        self.user = user

    @cached_property
    def decks(self):
        return self._decks().count()

    @cached_property
    def deck_characters(self):
        return self._decks().values('character_id').distinct().count()

    @cached_property
    def deck_likes(self):
        from deck.models import DeckLike

        return DeckLike.objects.filter(
            deck__author=self.user, deck__deleted=False, like=True,
        ).exclude(author=self.user).count()

    def _decks(self):
        from deck.models import Deck

        return Deck.objects.filter(author=self.user, deleted=False)

    @cached_property
    def _battle_groups(self):
        """끝까지 마친 자동 판정 대전을 (캐릭터, 상대 종류, 이겼는지)로 묶은 판 수. 자리마다 쿼리 한 번이다.

        한 계정이 양쪽에 앉은 대전은 세지 않는다.
        """
        from battlelog.models import SimulatorGameRecord

        groups = []
        for side, mine, other in (('p1', 'player1', 'player2'), ('p2', 'player2', 'player1')):
            rows = (
                SimulatorGameRecord.objects
                .filter(status=SimulatorGameRecord.STATUS_FINISHED, **{f'{mine}_user': self.user})
                .exclude(**{f'{other}_user': self.user})
                .order_by()
                .values_list(f'{mine}_character__id', f'{other}_controller', 'winner')
                # 로그인한 상대 수: 상대 계정이 빈 줄은 Count가 세지 않는다.
                .annotate(games=Count('id'), known=Count(f'{other}_user'))
            )
            groups += [
                {'character': character, 'opponent': opponent, 'won': winner == side, 'games': games, 'known': known}
                for character, opponent, winner, games, known in rows
            ]
        return groups

    @cached_property
    def battles(self):
        return sum(group['games'] for group in self._battle_groups)

    @cached_property
    def ai_wins(self):
        return sum(group['games'] for group in self._battle_groups if group['won'] and group['opponent'] == 'ai')

    @cached_property
    def pvp_wins(self):
        return sum(group['known'] for group in self._battle_groups if group['won'] and group['opponent'] == 'human')

    @cached_property
    def character_wins(self):
        """캐릭터 id → 그 캐릭터로 이긴 판 수. 상대가 AI든 사람이든 센다."""
        wins = {}
        for group in self._battle_groups:
            # DB에 따라 JSON 값이 숫자나 문자열로 온다.
            if group['won'] and str(group['character'] or '').isdigit():
                character_id = int(group['character'])
                wins[character_id] = wins.get(character_id, 0) + group['games']
        wins.pop(NEUTRAL_CHARACTER_ID, None)
        return wins

    @cached_property
    def tournaments_joined(self):
        from statistic.models import CSDeck
        from tournament.models import Tournament, TournamentParticipant

        return CSDeck.objects.filter(user_model=self.user).count() + TournamentParticipant.objects.filter(
            user=self.user, dropped=False,
        ).exclude(tournament__status=Tournament.STATUS_REGISTRATION).count()

    @cached_property
    def tournaments_hosted(self):
        from tournament.models import Tournament

        return Tournament.objects.filter(organizer=self.user, status=Tournament.STATUS_FINISHED).count()

    @cached_property
    def tournaments_won(self):
        from tournament.history import won_tournament_count

        return won_tournament_count(self.user, CHAMPION_MINIMUM_PLAYERS)


    @cached_property
    def new_lcdcs_1(self):
        return self._played_in(NEW_LCDCS_1_TOURNAMENT_ID)

    def _played_in(self, tournament_id):
        """그 대회에 참가했으면 1. 한 경기도 치르지 않고 기권한 사람은 뺀다."""
        from tournament.models import TournamentParticipant

        return int(
            TournamentParticipant.objects.filter(user=self.user, tournament_id=tournament_id, ai_deck__isnull=True)
            .filter(Q(dropped=False) | Q(matches_as_player1__isnull=False) | Q(matches_as_player2__isnull=False))
            .exists(),
        )


def earned_keys(user):
    from .models import UserAchievement

    return set(UserAchievement.objects.filter(user=user).values_list('key', flat=True))


def evaluate(user):
    """새로 이룬 업적을 기록하고 그 key 목록을 돌려준다."""
    from .models import UserAchievement

    held = earned_keys(user)
    stats = PlayerStats(user)
    fresh = [item.key for item in ACHIEVEMENTS.values() if item.key not in held and getattr(stats, item.stat) >= item.goal]
    fresh += [
        character_key(WIN, pk) for pk, wins in sorted(stats.character_wins.items())
        if wins >= CHARACTER_WINS and character_key(WIN, pk) not in held
    ]
    fresh += [
        character_key(MISSION, pk) for pk, mission in CHARACTER_MISSIONS.items()
        if character_key(MISSION, pk) not in held and mission.count(stats, pk) >= mission.goal
    ]
    if fresh:
        # 두 창에서 동시에 열어도 한 번만 남는다(user·key 유일 제약).
        UserAchievement.objects.bulk_create(
            [UserAchievement(user=user, key=key) for key in fresh], ignore_conflicts=True,
        )
    return fresh


def characters_with_cosmetics(ids=None):
    """슬리브를 열 수 있는 캐릭터. ``ids``가 있으면 그 가운데서만 찾는다."""
    from card.models import Character

    queryset = Character.objects.exclude(pk=NEUTRAL_CHARACTER_ID).prefetch_related('translations').order_by('id')
    return list(queryset if ids is None else queryset.filter(pk__in=ids))


def character_sleeve(kind, character, language):
    """캐릭터 슬리브의 모양과 이름. ``kind``: 숙련이면 단색, 미션이면 카드 일러스트."""
    look = sleeve_for(SLEEVE_KEYS[kind](character.pk), character_color(character.pk, character.color))
    name = translated_character_field(character, language, 'name')
    return {**look, 'name': ui_text(SLEEVE_NAMES[kind], language).format(name=name)}


def _reward(kind, look, language):
    return {
        'kind': kind,
        'kind_label': ui_text('프로필 패널' if kind == 'panel' else '카드 슬리브', language),
        'key': look['key'],
        'name': look['name'],
        'background': look['background'],
        'border': look.get('border', ''),
        'ink': look.get('ink', ''),
        'accent': look.get('accent', ''),
    }


def _general_row(item, language):
    panel = PANEL_REWARDS[item.key]
    return {
        'key': item.key,
        'name': ui_text(item.name, language),
        'description': ui_text(item.description, language),
        'goal': item.goal,
        'reward': _reward('panel', panel.payload() | {'name': ui_text(panel.name, language)}, language),
    }


def _character_row(kind, character, language):
    if kind == MISSION:
        mission = CHARACTER_MISSIONS[character.pk]
        name, description, goal = ui_text(mission.name, language), ui_text(mission.description, language), mission.goal
    else:
        values = {'name': translated_character_field(character, language, 'name'), 'count': CHARACTER_WINS}
        name = ui_text('{name} 숙련', language).format(**values)
        description = ui_text('{name} 캐릭터로 시뮬레이터 대전에서 {count}번 이기기', language).format(**values)
        goal = CHARACTER_WINS
    return {
        'key': character_key(kind, character.pk),
        'name': name,
        'description': description,
        'goal': goal,
        'reward': _reward('sleeve', character_sleeve(kind, character, language), language),
    }


def describe(keys, language):
    """달성 기록의 key 목록 → 화면에 보일 줄(이름·설명·열린 꾸미기). 지금은 없는 업적은 뺀다."""
    parts = {key: split_character_key(key) for key in keys}
    characters = {item.pk: item for item in characters_with_cosmetics([part[1] for part in parts.values() if part])}
    rows = []
    for key, part in parts.items():
        if key in ACHIEVEMENTS:
            rows.append(_general_row(ACHIEVEMENTS[key], language))
        elif part and part[1] in characters and (part[0] == WIN or part[1] in CHARACTER_MISSIONS):
            rows.append(_character_row(part[0], characters[part[1]], language))
    return rows


def achievement_groups(user, language, *, progress):
    """업적 화면의 묶음 ``[{key, title, note, rows}]``. 보일 줄이 없는 묶음은 뺀다.

    ``progress``면 이루지 못한 업적의 진행도도 센다(본인 화면).
    """
    from .models import UserAchievement

    earned = dict(UserAchievement.objects.filter(user=user).values_list('key', 'earned_at'))
    stats = PlayerStats(user)
    characters = characters_with_cosmetics()

    def finish(row, count):
        done = row['key'] in earned
        value = row['goal'] if done else min(count(), row['goal']) if progress else 0
        return {
            **row, 'earned': done, 'earned_at': earned.get(row['key']),
            'value': value, 'percent': round(value * 100 / row['goal']),
        }

    rows = {
        'general': [
            finish(_general_row(item, language), lambda: getattr(stats, item.stat)) for item in ACHIEVEMENTS.values()
            if not item.limited or item.key in earned
        ],
        WIN: [
            finish(_character_row(WIN, item, language), lambda: stats.character_wins.get(item.pk, 0)) for item in characters
        ],
        MISSION: [
            finish(_character_row(MISSION, item, language), lambda: CHARACTER_MISSIONS[item.pk].count(stats, item.pk))
            for item in characters if item.pk in CHARACTER_MISSIONS
        ],
    }
    return [
        {'key': key, 'title': ui_text(title, language), 'note': ui_text(note, language), 'rows': rows[key]}
        for key, title, note in GROUPS if rows[key]
    ]


def unlocked_cosmetics(user):
    """이 계정이 쓸 수 있는 ``(패널 key 집합, 슬리브 key 집합)``."""
    held = earned_keys(user)
    panels = {panel.key for panel in PANELS.values() if not panel.achievement or panel.achievement in held}
    sleeves = {SLEEVE_KEYS[kind](pk) for kind, pk in filter(None, map(split_character_key, held))}
    return panels, {*FREE_SLEEVES, *sleeves}
