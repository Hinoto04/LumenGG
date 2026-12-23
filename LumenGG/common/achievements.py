"""업적. 이루면 프로필 패널(``common.cosmetics.PANELS``)이 열린다.

정의는 코드에, 달성 기록은 ``UserAchievement``에 둔다. 한 번 이룬 업적은 나중에 덱을 지우거나 해도 거두지 않는다.
본인이 마이페이지를 열 때 아직 이루지 못한 것만 다시 센다(``evaluate``). 예전에 만든 덱·대전 기록·대회도 모두 센다.
"""

from dataclasses import dataclass
from functools import cached_property

from django.db.models import Q

from .cosmetics import PANELS

# 혼자 만든 대회로 우승 업적을 얻지 못하게 하는 최소 참가 인원(사람만)
CHAMPION_MINIMUM_PLAYERS = 4


@dataclass(frozen=True)
class Achievement:
    key: str
    name: str
    description: str
    stat: str
    goal: int = 1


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
)}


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

    def _battles(self, *, opponent=None, won=False):
        """끝까지 마친 자동 판정 대전. 한 계정이 양쪽에 앉은 대전은 세지 않는다."""
        from battlelog.models import SimulatorGameRecord

        query = Q()
        for mine, other in (('player1', 'player2'), ('player2', 'player1')):
            side = Q(**{f'{mine}_user': self.user}) & ~Q(**{f'{other}_user': self.user})
            if opponent:
                side &= Q(**{f'{other}_controller': opponent})
            if opponent == 'human':
                side &= Q(**{f'{other}_user__isnull': False})
            if won:
                side &= Q(winner='p1' if mine == 'player1' else 'p2')
            query |= side
        return SimulatorGameRecord.objects.filter(query, status=SimulatorGameRecord.STATUS_FINISHED).count()

    @cached_property
    def battles(self):
        return self._battles()

    @cached_property
    def ai_wins(self):
        return self._battles(opponent='ai', won=True)

    @cached_property
    def pvp_wins(self):
        return self._battles(opponent='human', won=True)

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


def earned_keys(user):
    from .models import UserAchievement

    return set(UserAchievement.objects.filter(user=user).values_list('key', flat=True))


def evaluate(user):
    """새로 이룬 업적을 기록하고 그 목록을 돌려준다."""
    from .models import UserAchievement

    held = earned_keys(user)
    stats = PlayerStats(user)
    fresh = [item for item in ACHIEVEMENTS.values() if item.key not in held and getattr(stats, item.stat) >= item.goal]
    # 두 창에서 동시에 열어도 한 번만 남는다(user·key 유일 제약).
    UserAchievement.objects.bulk_create(
        [UserAchievement(user=user, key=item.key) for item in fresh], ignore_conflicts=True,
    )
    return fresh


def achievement_rows(user, *, progress):
    """업적 화면의 줄. ``progress``면 이루지 못한 업적의 진행도도 센다(본인 화면)."""
    from .models import UserAchievement

    earned = dict(UserAchievement.objects.filter(user=user).values_list('key', 'earned_at'))
    panels = {panel.achievement: panel for panel in PANELS.values() if panel.achievement}
    stats = PlayerStats(user)
    rows = []
    for item in ACHIEVEMENTS.values():
        done = item.key in earned
        value = item.goal if done else min(getattr(stats, item.stat), item.goal) if progress else 0
        rows.append({
            'item': item,
            'panel': panels.get(item.key),
            'earned': done,
            'earned_at': earned.get(item.key),
            'value': value,
            'percent': round(value * 100 / item.goal),
        })
    return rows


def unlocked_panels(user):
    """이 계정이 쓸 수 있는 패널 key."""
    held = earned_keys(user)
    return {panel.key for panel in PANELS.values() if not panel.achievement or panel.achievement in held}
