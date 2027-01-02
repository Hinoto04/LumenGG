"""앱 알림에 띄우는 대회 진행 상황(docs/TOURNAMENT_ALERTS.md).

한 사람에게 보일 알림 내용을 만든다. 푸시(mobile_api/push.py)와 앱이 직접 묻는 경로(mobile_api/alerts.py)가
같은 내용을 쓴다. FCM data 메시지로 그대로 보내므로 값은 모두 문자열이다.

- 남은 시간은 ``ends_at``만 보내고 휴대폰이 직접 센다.
- ``alert_key``가 처음 보는 값일 때만 앱이 소리를 낸다. 같은 내용을 여러 번 보내도 한 번만 울린다.
"""
import time
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from common.language import ui_text

from .models import Tournament, TournamentMatch, TournamentRound
from .services import get_elimination_winner

# 이보다 오래 움직임이 없는 대회는 알림에 띄우지 않는다(종료를 누르지 않은 대회).
STALE_AFTER = timedelta(hours=12)
# 일어난 지 이만큼 지난 일은 소리로 알리지 않는다(뒤늦게 알림을 켠 경우 등).
ALERT_WITHIN = timedelta(minutes=10)
MAX_REMAINING_LINES = 8
MAX_NAME = 20


def _ms(value):
    return str(int(value.timestamp() * 1000))


def _short(name):
    return name if len(name) <= MAX_NAME else name[:MAX_NAME - 1] + '…'


class LiveStatus:
    """대회 하나의 진행 상황. 여러 사람의 알림을 만들 때 대진은 한 번만 읽는다."""

    def __init__(self, tournament):
        # 읽기 전에 정한다. 나중에 읽은 내용일수록 번호가 크므로 앱이 늦게 도착한 옛 내용을 버릴 수 있다.
        self.version = str(int(time.time() * 1000))
        self.now = timezone.now()
        self.tournament = tournament
        self.round = tournament.rounds.order_by('-number').first()
        self.matches = []
        self.winner = None
        if self.round is None:
            return
        # 세션 문서는 크다. 내 온라인 경기의 진행 상황을 볼 때만 읽는다(_online).
        self.matches = list(
            TournamentMatch.objects.filter(round=self.round)
            .select_related('round', 'player1__user__data', 'player2__user__data').order_by('table_no', 'id')
        )
        if self.round.status == TournamentRound.STATUS_FINISHED:
            self.winner = get_elimination_winner(tournament)

    @property
    def active(self):
        """알림에 띄울 대회인지: 시작했고 최근에 움직인 대회."""
        if self.round is None or self.tournament.status == Tournament.STATUS_REGISTRATION:
            return False
        last = max(filter(None, (self.round.ends_at, self.round.ended_at)))
        return last > self.now - STALE_AFTER

    def match_for(self, user_id):
        return next((
            m for m in self.matches
            if m.player1.user_id == user_id or (m.player2 and m.player2.user_id == user_id)
        ), None)

    def payload(self, user_id, language='ko'):
        """``user_id``에게 보일 알림. 띄울 것이 없으면 None."""
        if not self.active:
            return None

        def t(text, **values):
            return ui_text(text, language).format(**values)

        tournament, round_obj = self.tournament, self.round
        operator = tournament.organizer_id == user_id
        mine = self.match_for(user_id)
        label = f'R{round_obj.number}'
        path = f'/tournament/{tournament.id}'
        result = {
            'type': 'tournament', 'tournament_id': str(tournament.id), 'user_id': str(user_id), 'v': self.version,
            'name': tournament.name, 'url': path,
        }
        if tournament.status == Tournament.STATUS_FINISHED:
            winner = f"{t('우승')}: {self.winner.name}" if self.winner else t('최종 순위를 확인해보세요.')
            return {**result, 'state': 'finished', 'url': f'{path}?section=standings', 'title': t('대회가 끝났습니다'), 'text': winner,
                    **self._alert(f'finish:{tournament.id}', 'round', tournament.updated_at, t('대회가 끝났습니다'), winner)}
        if round_obj.status == TournamentRound.STATUS_FINISHED:
            title = t('{round} 종료', round=label)
            if self.winner:
                text = f"{t('우승')}: {self.winner.name}"
            elif operator:
                text = t('모든 결과가 들어왔습니다. 다음 라운드를 시작할 수 있습니다.')
            else:
                text = t('다음 라운드를 기다려주세요.')
            result.update(state='waiting', title=title, text=text)
            if operator:
                result.update(
                    url=f'{path}?section=operator', action_url=f'{path}?section=operator',
                    action_label=t('대회 운영') if self.winner else t('다음 라운드 시작'),
                )
            if operator or mine:
                result.update(self._alert(f'end:{round_obj.id}', 'round', round_obj.ended_at, title, text))
            return result
        result.update(state='round', ends_at=_ms(round_obj.ends_at), end_label=t('라운드 종료 시각'))
        self._running(result, t, label, path, mine, user_id, operator)
        return result

    def _running(self, result, t, label, path, mine, user_id, operator):
        """진행 중인 라운드: 내 경기, 남은 매치, 바로 가기."""
        tournament, round_obj = self.tournament, self.round
        playable = [m for m in self.matches if not m.is_bye]
        pending = [m for m in playable if m.status == TournamentMatch.STATUS_PENDING]
        remaining = t('남은 매치 {left}/{total}', left=len(pending), total=len(playable))
        title, text = t('{round} 진행 중', round=label), remaining
        lines = []
        if mine and mine.is_bye:
            title = f"{label} · {t('부전승')}"
            result.update(self._alert(f'start:{mine.id}', 'round', round_obj.started_at,
                                      t('{round} 시작', round=label), t('이번 라운드는 부전승입니다.')))
        elif mine:
            first = mine.player1.user_id == user_id
            opponent = (mine.player2 if first else mine.player1).name
            table = t('3·4위전') if mine.is_third_place else mine.table_label
            title = f'{label} · {table} · vs {opponent}'
            if mine in pending:
                wins, game = (0, 0), ''
                online = self._online(mine) if tournament.is_online else None
                if online:
                    wins = (online['wins']['p1'], online['wins']['p2'])
                    number = online['game_number']
                    state = t('{n}게임 준비 중', n=number) if online['preparing'] else t('{n}게임 진행 중', n=number)
                    game = state if not online['over'] else ''
                    if round_obj.set_count > 1:
                        score = wins if first else wins[::-1]
                        game = ' · '.join(filter(None, (game, f'{score[0]}:{score[1]}')))
                if game:
                    lines.append(f"{t('내 경기')}: {game}")
                    text = f'{game} · {remaining}'
                result.update(
                    action_url=f'{path}?enter={mine.id}',
                    action_label=t('대전 입장') if tournament.is_online else t('경기 계산기'),
                )
                if online and online['preparing'] and not online['over'] and online['game_number'] > 1:
                    result.update(self._alert(
                        f"game:{mine.id}:{online['game_number']}", 'game', None,
                        t('{n}게임 시작', n=online['game_number']), f'{title} · {game}',
                    ))
                else:
                    result.update(self._alert(
                        f'start:{mine.id}', 'round', round_obj.started_at, t('{round} 시작', round=label),
                        f"{table} · vs {opponent} · {t('{n}분', n=round_obj.duration_minutes)} · Bo{round_obj.set_count}",
                    ))
            else:
                outcome = '무승부' if mine.is_draw else '승리' if mine.winner_id == (mine.player1_id if first else mine.player2_id) else '패배'
                score = (mine.player1_score, mine.player2_score) if first else (mine.player2_score, mine.player1_score)
                lines.append(f"{t('내 경기')}: {t(outcome)} {score[0]}:{score[1]}")
                text = f'{t(outcome)} · {remaining}'
        lines.append(remaining)
        others = [m for m in pending if m is not mine]
        for match in others[:MAX_REMAINING_LINES]:
            table = t('3·4위전') if match.is_third_place else match.table_label
            lines.append(f'{table} {_short(match.player1.name)} vs {_short(match.player2.name)}')
        if len(others) > MAX_REMAINING_LINES:
            lines.append(t('외 {n}경기', n=len(others) - MAX_REMAINING_LINES))
        result.update(title=title, text=text, lines='\n'.join(lines))
        if operator:
            # 경기 중인 운영자는 내 경기 입장이 먼저이고, 라운드 화면은 두 번째 버튼이다.
            key = 'action2' if 'action_url' in result else 'action'
            result.update({f'{key}_url': f'{path}?section=rounds', f'{key}_label': t('라운드 보기')})
            if key == 'action':
                result['url'] = f'{path}?section=rounds'

    def _online(self, match):
        from battlelog.tournament_online import online_summary

        return online_summary(match)

    def _alert(self, key, kind, happened_at, title, text):
        if happened_at is not None and self.now - happened_at > ALERT_WITHIN:
            return {}
        return {'alert_key': key, 'alert_kind': kind, 'alert_title': title, 'alert_text': text}


def live_tournaments(user):
    """``user``가 참가하거나 주최한 진행 중인 대회."""
    return (
        Tournament.objects.filter(status=Tournament.STATUS_RUNNING)
        .filter(Q(organizer=user) | Q(participants__user=user, participants__dropped=False)).distinct()
    )
