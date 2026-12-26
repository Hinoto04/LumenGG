"""서든 데스 준비: 플레이어가 패·리스트·사이드 덱을 다시 고르고 새 게임을 시작한다(룰 5.2, Q&A 46).

양쪽 체력이 동시에 0이 되면 엔진이 멈추고(``sudden_death_setup``) 같은 게임의 덱 준비를 다시 연다
(``preparation.status = editing``, ``preparation.sudden_death``). 양쪽이 준비를 마치면 같은 엔진·기록에
이어서 서든 데스를 시작하므로 게임 번호, 우선권, 대전 기록이 끊기지 않는다.

시작 패는 체력 1000에서의 패 상한만큼이고(대부분 9장), 사이드 덱은 보통 준비와 같은 장수다(20장 덱이면 6장).
그래서 리스트가 패가 늘어난 만큼 줄어든다(대부분 5장). 등록한 교체 덱과의 교체는 보통 준비와 같은
한도로 할 수 있고, 덱 자체는 바꿀 수 없다.

덱 준비가 없는 대전(훈련장·시나리오·예전 형식)과 AI 수읽기·학습은 엔진이 바로 패를 나눠 시작한다.
"""

import copy
import logging

logger = logging.getLogger(__name__)

SIDES = ('p1', 'p2')


def players_set_up(document):
    """이 대전의 서든 데스는 플레이어가 준비 화면에서 고르는가."""
    document = document or {}
    if any((document.get(key) or {}).get('enabled') for key in ('practice', 'scenario')) or document.get('tutorial'):
        return False
    preparation = document.get('preparation') or {}
    if preparation.get('status') != 'playing':
        return False
    players = preparation.get('players') or {}
    return all((players.get(side) or {}).get('registered') and players[side].get('active') for side in SIDES)


def is_setup(document):
    """서든 데스 준비 중인가."""
    preparation = (document or {}).get('preparation') or {}
    return preparation.get('status') == 'editing' and bool(preparation.get('sudden_death'))


def open_setup(session, document, ruleset):
    """엔진이 서든 데스 준비를 기다리면 덱 준비를 다시 연다. 열었으면 True."""
    from deck.validation import setup_sizes

    from .preparation_timer import arm_preparation, final_active

    engine = (document.get('state') or {}).get('engine') or {}
    if engine.get('status') != 'running' or not engine.get('sudden_death_setup') or not players_set_up(document):
        return False
    preparation = copy.deepcopy(document['preparation'])
    for key in ('deadline', 'duration_seconds', 'extended'):
        preparation.pop(key, None)
    hands, lists = {}, {}
    for side in SIDES:
        player = preparation['players'][side]
        player['ready'] = getattr(session, 'player1_controller' if side == 'p1' else 'player2_controller') == 'ai'
        if player['ready']:
            active = final_active(player, ruleset, sudden_death=True)
            if active is None:
                logger.warning('서든 데스: AI의 시작 배치를 만들지 못했습니다. session=%s side=%s', session.pk, side)
            else:
                player['active'] = active
        hands[side], lists[side] = setup_sizes(player['registered'], player['active'], ruleset, sudden_death=True)
    preparation['sudden_death'] = {'hand': hands, 'list': lists}
    preparation['status'] = 'editing'
    preparation['version'] += 1
    # 되감기로 서든 데스 전 상태에 돌아가면 준비 상태와 어긋난다.
    document['command_history'] = []
    engine.pop('last_rewindable_command_id', None)
    arm_preparation(document, preparation)
    document['preparation'] = preparation
    return True


def begin(session, document, preparation):
    """준비를 마친 두 구성으로 서든 데스를 시작한다. ``document``와 ``preparation``을 고친다."""
    from django.utils import timezone

    from .automatic_services import _compact_automatic_events, _pin_release_card_data, _ruleset
    from .game.engine import AutomaticGameEngine
    from .preparation_services import state_from_preparation
    from .simulator_services import _archived_event_count
    from .tournament_judge import record_turn_snapshot

    ruleset = _ruleset(session)
    # 앞 게임과 다른 카드가 같은 번호를 쓰지 않게 번호를 따로 붙인다(기록·AI 기억이 번호로 카드를 찾는다).
    fresh = _pin_release_card_data(
        state_from_preparation(
            preparation, {'p1': session.player1_name, 'p2': session.player2_name}, card_label='sudden',
        ),
        ruleset,
    )
    engine = AutomaticGameEngine(
        document.get('state') or {}, ruleset, version=session.version, now=timezone.now(),
        events=document.get('events') or [], seed=f'session:{session.id}',
    )
    settings = engine.engine_state.get('settings') or {}
    engine.begin_sudden_death(fresh['players'], opening_review=bool(settings.get('opening_review')))
    engine._continue()
    document['state'] = engine.state
    document['events'] = engine.events
    record_turn_snapshot(document, engine.state, _archived_event_count(document) + len(engine.events))
    _compact_automatic_events(document)
    preparation.pop('sudden_death', None)
