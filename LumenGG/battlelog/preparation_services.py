"""Transactional adapters; the automatic engine starts only after confirmation."""
import copy
import secrets
from types import SimpleNamespace
from django.core.exceptions import PermissionDenied
from django.db import transaction
from .models import LumenSimulatorSession
from .preparation import apply_preparation


def state_from_preparation(preparation, names, *, card_label='card'):
    from .simulator_services import _player_skeleton, _character_payload, _card_payload, _initial_turn_changes, _initial_counter_revisions
    state = {'turn': 1, 'phase': 'lumen', 'priority_player': secrets.choice(('p1', 'p2')),
             'timer': {'started_at': None, 'duration_seconds': 10}, 'turn_changes': _initial_turn_changes(), 'counter_revisions': _initial_counter_revisions(), 'players': {}}
    state['status'] = {s: {'requested': s == state['priority_player'], 'done': False} for s in ('p1', 'p2')}
    for side, entry in preparation['players'].items():
        snapshot, active = entry['registered'], entry['active']
        catalog = snapshot['catalog']
        trait = SimpleNamespace(**catalog[str(active['trait_card_id'])])
        char_data = {**{k: '' for k in ('img', 'sd_img', 'body_img', 'icon_img', 'color')}, **snapshot['character']}
        character = SimpleNamespace(**char_data)
        deck = SimpleNamespace(id=snapshot.get('deck_id'), name=snapshot.get('name', ''), schema_version=2, character=character, trait_card=trait, trait_card_id=trait.id)
        player = _player_skeleton(side, names[side], deck)
        from deck.game_validation import _character_deck_rules
        deck.character_id = character.id
        player['deck_rules'] = _character_deck_rules(deck)
        player['zones']['character'].append(_character_payload(character, side))
        player['zones']['passive'].append(_card_payload(trait, side, f'{side}-passive-1'))
        index = 0
        for row in active['cards']:
            card = SimpleNamespace(**catalog[str(row['card_id'])])
            for n in range(row['count']):
                zone = 'ultimate' if card.ultimate else 'hand' if n < row.get('hand', 0) else 'side' if n < row.get('hand', 0) + row.get('side', 0) else 'list'
                index += 1
                player['zones'][zone].append(_card_payload(card, side, f'{side}-{card_label}-{index}', face_up=zone in ('list', 'ultimate')))
        state['players'][side] = player
    return state


def _next_game_registration(locked, preparation, side, body, user):
    """다음 게임 준비에서 덱을 바꿀 때 쓸 제출 덱 스냅숏. 덱 권한은 요청한 플레이어 계정으로 본다."""
    from django.contrib.auth.models import AnonymousUser
    from deck.models import Deck, RegulationVersion
    from deck.traits import trait_choices
    from deck.validation import snapshot_deck, validate
    from .simulator_services import can_view_deck_for_simulator, seat_user

    if (preparation.get('game_number') or 1) < 2 or preparation.get('sudden_death'):
        raise ValueError('덱은 게임이 끝난 뒤 다음 게임을 준비할 때 바꿀 수 있습니다.')
    try:
        deck = Deck.objects.select_related('character').get(id=int(body.get('deck_id')), deleted=False)
    except (Deck.DoesNotExist, TypeError, ValueError):
        raise ValueError('덱을 찾을 수 없습니다.') from None
    if not user or not user.is_authenticated:
        # 앱 WebView는 로그인 없이 좌석 토큰으로 들어온다. 그 자리에 앉은 계정으로 본다.
        user = seat_user(locked, side)
    if not can_view_deck_for_simulator(user or AnonymousUser(), deck):
        raise ValueError('이 덱을 쓸 권한이 없습니다.')
    if not deck.trait_card_id and trait_choices(deck.character_id).count() > 1:
        raise ValueError('덱 작성 화면에서 사용할 특성을 선택해주세요.')
    # 규정은 이 대전에서 쓰던 것을 그대로 쓴다(두 사람이 같은 규정으로 겨룬다).
    previous = preparation['players'][side].get('registered') or {}
    regulation = None
    if previous.get('regulation_version_id'):
        regulation = RegulationVersion.objects.filter(pk=previous['regulation_version_id']).first()
    registration = snapshot_deck(deck, regulation)
    report = validate(registration)
    if not report['is_valid']:
        raise ValueError('; '.join(i['message'] for i in report['issues'] if i['severity'] == 'error'))
    if locked.mode == 'automatic' and locked.ruleset_release_id:
        from deck.game_validation import unreleased_card_message, unreleased_cards

        missing = unreleased_cards(deck, locked.ruleset_release.snapshot)
        if missing:
            raise ValueError(unreleased_card_message(missing))
    return registration


def perform_simulator_preparation(session, body, user=None):
    """``user``: 요청한 플레이어 계정. 다음 게임에서 덱을 바꿀 때(``select_deck``) 덱 권한을 본다."""
    from .simulator_services import role_for_token, simulator_session_is_expired
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().select_related('ruleset_release').get(pk=session.pk)
        side = role_for_token(locked, body.get('seat', ''), body.get('seat_token', ''))
        if side not in ('p1', 'p2') or simulator_session_is_expired(locked) or getattr(locked, 'player1_controller' if side == 'p1' else 'player2_controller') != 'human':
            raise PermissionDenied()
        document = copy.deepcopy(locked.document)
        preparation = document.get('preparation')
        if not preparation:
            raise ValueError('이전 형식의 대전은 새 대전을 만들어 준비해주세요.')
        ruleset = locked.ruleset_release.snapshot if locked.ruleset_release_id else None
        state = document['state']
        from .play_match import game_finished
        # 무승부·쌍방 패배로 끝난 게임(승자 없음)과 운영자가 결과를 정한 수동 게임도 끝난 게임이다.
        finished = game_finished(state) or any(p.get('hp', 1) <= 0 for p in state['players'].values())
        ai_sides = [s for s in ('p1', 'p2') if getattr(locked, 'player1_controller' if s == 'p1' else 'player2_controller') == 'ai']
        action = body.get('preparation_action')
        registration = None
        if action == 'next_game' and finished:
            # 단판은 한 판, 3판 2선승은 누가 2승하면 끝난다.
            from .play_match import ensure_next_game_allowed
            ensure_next_game_allowed(document)
        elif action == 'select_deck' and document.get('tournament'):
            raise ValueError('대회 대전은 제출한 덱으로만 진행합니다.')
        elif action == 'select_deck' and preparation.get('status') == 'editing':
            registration = _next_game_registration(locked, preparation, side, body, user)
        updated, start = apply_preparation(preparation, side, body, ruleset=ruleset, finished=finished, ai_sides=ai_sides, registration=registration)
        if updated is preparation:
            return locked
        if action == 'select_deck':
            from .preparation_timer import extend_for_deck_change
            extend_for_deck_change(updated, side)
        return _store_preparation(locked, document, preparation, updated, start)


def _store_preparation(locked, document, preparation, updated, start):
    """준비 결과를 세션에 저장한다. 다음 게임이면 지난 게임을 보관하고, 시작이면 게임 상태를 만든다."""
    from .simulator_services import simulator_session_expires_at
    if updated['game_number'] != preparation['game_number']:
        document.setdefault('games', []).append({k: copy.deepcopy(document.get(k)) for k in ('preparation', 'initial_state', 'state', 'events')})
        document['events'] = []
        if document.get('ai_difficulty'):
            # 자동 난이도는 판마다 다시 정한다. 한 세션에서 이어 두는 동안 같은 AI에게 계속 지지 않게 한다.
            from .play_start import next_ai_difficulty
            document['ai_difficulty'] = next_ai_difficulty(locked, document)
        for p in document['state']['players'].values():
            p.update(hp=0, initial_hp=0, passive_state={}, zones={z: [] for z in p['zones']})
        document['initial_state'] = copy.deepcopy(document['state'])
        from .preparation_timer import arm_preparation
        arm_preparation(document, updated)
    if start and updated.get('sudden_death'):
        from . import sudden_death
        sudden_death.begin(locked, document, updated)
        start = False
    if start and document.pop('judge_manual', False) and locked.ruleset_release_id:
        # 운영자가 수동 모드로 바꾼 것은 그 게임에만 적용한다. 다음 게임은 다시 자동 판정이다.
        locked.mode = 'automatic'
    if start:
        state = state_from_preparation(updated, {'p1': locked.player1_name, 'p2': locked.player2_name})
        if locked.mode == 'automatic':
            from .automatic_services import initialize_automatic_document
            initialized = initialize_automatic_document(state, locked.ruleset_release, seed=f'{locked.view_token}:game:{updated["game_number"]}', settings=document.get('pending_settings'))
            initialized.update({k: document[k] for k in ('games', 'match', 'seat_users', 'player_cards', 'ai_policy', 'ai_deck', 'ai_decks', 'ai_difficulty', 'pending_settings', 'preparation_seconds', 'tournament') if k in document})
            document = initialized
        else:
            document.update(initial_state=copy.deepcopy(state), state=state, events=[])
    document['preparation'] = updated
    locked.document = document
    locked.version += 1
    locked.expires_at = simulator_session_expires_at()
    locked.save(update_fields=['document', 'mode', 'version', 'expires_at', 'updated_at'])
    return locked


def advance_ai_only_preparation(session):
    """양쪽 좌석이 모두 AI인 대전(대회 AI 참가자끼리의 매치)의 준비를 서버가 진행한다.

    준비 중이고 양쪽이 준비 완료면 게임을 시작하고, 게임이 끝났고 매치가 남았으면 다음 게임을 준비한다.
    바뀐 세션을, 할 일이 없으면 None을 돌려준다.
    """
    from deck.validation import validate

    from .play_match import ensure_next_game_allowed, game_finished
    from .preparation import arrange_ai_setup, next_preparation

    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().select_related('ruleset_release').get(pk=session.pk)
        if not (locked.player1_controller == locked.player2_controller == LumenSimulatorSession.CONTROLLER_AI):
            return None
        document = copy.deepcopy(locked.document)
        preparation = document.get('preparation')
        if not preparation:
            return None
        ruleset = locked.ruleset_release.snapshot if locked.ruleset_release_id else None
        state = document['state']
        if preparation.get('status') == 'editing':
            if not all(player['ready'] for player in preparation['players'].values()):
                return None
            for player in preparation['players'].values():
                if not validate(player['registered'], stage='setup', active=player['active'], ruleset=ruleset, sudden_death=bool(preparation.get('sudden_death')))['is_valid']:
                    raise ValueError('확정할 수 없는 준비 상태입니다.')
            updated = copy.deepcopy(preparation)
            updated['status'] = 'playing'
            updated['version'] += 1
            return _store_preparation(locked, document, preparation, updated, True)
        if game_finished(state) or any(p.get('hp', 1) <= 0 for p in state['players'].values()):
            try:
                ensure_next_game_allowed(document)
            except ValueError:
                return None
            updated = arrange_ai_setup(next_preparation(preparation, ai_sides=('p1', 'p2')), ('p1', 'p2'), ruleset)
            return _store_preparation(locked, document, preparation, updated, False)
        return None
