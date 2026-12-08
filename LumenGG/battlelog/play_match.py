"""대전 진행 방식(단판·매치·무한)과 같은 상대와 이어 하는 게임의 전적.

덱 준비가 있는 대전은 한 판이 끝나면 같은 상대와 다음 게임을 이어 할 수 있다
(``preparation_action: next_game``). 퀵 매치는 시작할 때 받아들일 방식을 하나 이상 고르고,
고른 방식이 하나라도 겹치는 플레이어끼리 짝을 짓는다. 겹치는 방식이 여럿이면
``MATCH_FORMATS`` 순서(단판 → 매치 → 무한)로 앞선 것을 쓴다. 정해진 방식은 세션 문서
``match.format``에 남긴다.

- single: 단판. 한 판이 끝나면 대전도 끝난다.
- bo3: 3판 2선승. 먼저 2승한 쪽이 매치를 이긴다(무승부 판은 승수에 넣지 않는다).
- endless: 무한. 원할 때까지 다음 게임을 이어 한다.

- bestof: 대회 전용 N판 과반 선승(``games``: 라운드 세트 수). 과반을 먼저 이기거나 N판을 모두 치르면
  끝난다. 승수가 같으면 무승부다. 퀵 매치에서는 고를 수 없다.

``match``가 없는 세션(방·AI 대전·예전 세션)은 예전처럼 다음 게임을 제한하지 않는다.
"""

MATCH_SINGLE = 'single'
MATCH_BEST_OF_THREE = 'bo3'
MATCH_ENDLESS = 'endless'
MATCH_FORMATS = (MATCH_SINGLE, MATCH_BEST_OF_THREE, MATCH_ENDLESS)
# 방식을 보내지 않는 예전 앱의 퀵 매치는 예전처럼 다음 게임을 제한하지 않는다.
DEFAULT_QUICK_FORMAT = MATCH_ENDLESS
WINS_TO_TAKE = {MATCH_BEST_OF_THREE: 2}
MATCH_BEST_OF = 'bestof'


def tournament_match_settings(set_count):
    """대회 라운드 세트 수에 맞는 세션 문서 ``match`` 값."""
    set_count = max(1, int(set_count or 1))
    if set_count == 1:
        return {'format': MATCH_SINGLE}
    return {'format': MATCH_BEST_OF, 'games': set_count}


def normalize_match_format(value, default=DEFAULT_QUICK_FORMAT):
    value = str(value or '').strip() or default
    if value not in MATCH_FORMATS:
        raise ValueError('대전 진행 방식이 올바르지 않습니다.')
    return value


def normalize_match_formats(value=None, single=None):
    """퀵 매치에서 받아들일 방식 목록. ``value``는 목록이나 쉼표로 이은 문자열이다.

    목록이 없으면 예전 본문의 ``single``(``format`` 하나)을, 그것도 없으면 기본값을 쓴다.
    결과는 ``MATCH_FORMATS`` 순서이고 중복이 없다.
    """
    if isinstance(value, str):
        value = [part for part in value.split(',')]
    if value in (None, '') or (isinstance(value, (list, tuple)) and not any(str(v or '').strip() for v in value)):
        return [normalize_match_format(single)]
    if not isinstance(value, (list, tuple)):
        raise ValueError('대전 진행 방식이 올바르지 않습니다.')
    chosen = {normalize_match_format(item, default='') for item in value if str(item or '').strip()}
    return [fmt for fmt in MATCH_FORMATS if fmt in chosen]


def accepted_formats(options):
    """퀵 매치 대기실이 받아들이는 방식 목록(예전 대기실은 ``format`` 하나)."""
    options = options or {}
    formats = [fmt for fmt in options.get('formats') or [] if fmt in MATCH_FORMATS]
    if formats:
        return formats
    return [options['format']] if options.get('format') in MATCH_FORMATS else []


def common_format(mine, theirs):
    """둘 다 받아들이는 방식 중 ``MATCH_FORMATS`` 순서로 앞선 것. 없으면 None."""
    return next((fmt for fmt in MATCH_FORMATS if fmt in mine and fmt in theirs), None)


def game_winner(state):
    """끝난 게임의 승자('p1'·'p2'), 무승부·진행 중이면 None."""
    state = state or {}
    winner = (state.get('engine') or {}).get('winner')
    if winner in ('p1', 'p2'):
        return winner
    players = state.get('players') or {}
    if (state.get('engine') or {}).get('status') == 'finished' or not state.get('engine'):
        down = [side for side in ('p1', 'p2') if side in players and (players[side].get('initial_hp') or 0) > 0 and players[side].get('hp', 1) <= 0]
        if len(down) == 1:
            return 'p2' if down[0] == 'p1' else 'p1'
    return None


def game_finished(state):
    state = state or {}
    engine = state.get('engine') or {}
    if engine.get('status') == 'finished' or engine.get('winner'):
        return True
    if engine.get('status'):
        # 자동 대전은 엔진이 끝냈을 때만 끝난 게임이다. 체력이 0이 된 직후에도 유발 효과의
        # 선택 등이 남아 있으면 엔진이 아직 승자를 정하지 않았다(이때 닫으면 무승부로 기록된다).
        return False
    players = (state.get('players') or {}).values()
    return any((p.get('initial_hp') or 0) > 0 and p.get('hp', 1) <= 0 for p in players)


def match_view(document):
    """화면에 보여 줄 진행 방식과 전적. 방식이 없는 세션은 None."""
    document = document or {}
    match = document.get('match') or {}
    fmt = match.get('format')
    if fmt == MATCH_BEST_OF:
        return _best_of_view(document, match)
    if fmt not in MATCH_FORMATS:
        return None
    preparation = document.get('preparation') or {}
    wins = {'p1': 0, 'p2': 0}
    played = 0
    for game in document.get('games') or []:
        played += 1
        winner = game_winner(game.get('state'))
        if winner:
            wins[winner] += 1
    current_finished = preparation.get('status') == 'playing' and game_finished(document.get('state'))
    if current_finished:
        played += 1
        winner = game_winner(document.get('state'))
        if winner:
            wins[winner] += 1
    target = WINS_TO_TAKE.get(fmt)
    if fmt == MATCH_SINGLE:
        over = played >= 1 and current_finished
        match_winner = game_winner(document.get('state')) if over else None
    elif target:
        leader = next((side for side, count in wins.items() if count >= target), None)
        over = bool(leader)
        match_winner = leader
    else:
        over = False
        match_winner = None
    return {
        'format': fmt,
        'game_number': preparation.get('game_number') or 1,
        'wins': wins,
        'wins_needed': target,
        'over': over,
        'winner': match_winner,
    }


def _played_games(document):
    """끝난 게임 수와 승수. 진행 중인 게임이 끝났으면 넣는다."""
    preparation = document.get('preparation') or {}
    wins = {'p1': 0, 'p2': 0}
    played = 0
    states = [game.get('state') for game in document.get('games') or []]
    if preparation.get('status') == 'playing' and game_finished(document.get('state')):
        states.append(document.get('state'))
    for state in states:
        played += 1
        winner = game_winner(state)
        if winner:
            wins[winner] += 1
    return played, wins


def _best_of_view(document, match):
    try:
        games = max(1, int(match.get('games') or 1))
    except (TypeError, ValueError):
        games = 1
    target = games // 2 + 1
    played, wins = _played_games(document)
    leader = next((side for side, count in wins.items() if count >= target), None)
    over = bool(leader) or played >= games
    if over and not leader and wins['p1'] != wins['p2']:
        leader = 'p1' if wins['p1'] > wins['p2'] else 'p2'
    return {
        'format': MATCH_BEST_OF,
        'game_number': (document.get('preparation') or {}).get('game_number') or 1,
        'wins': wins,
        'wins_needed': target,
        'games': games,
        'over': over,
        'winner': leader if over else None,
    }


def ensure_next_game_allowed(document):
    view = match_view(document)
    if not view or not view['over']:
        return
    if view['format'] == MATCH_SINGLE:
        raise ValueError('단판 대전은 다음 게임이 없습니다. 새 대전을 시작해 주세요.')
    raise ValueError('매치가 끝났습니다. 새 대전을 시작해 주세요.')
