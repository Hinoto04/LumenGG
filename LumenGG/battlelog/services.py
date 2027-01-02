import copy
import secrets
import posixpath
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.contrib.staticfiles import finders
from django.db import transaction
from django.db.models import F
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from card.models import Card, Character
from common.language import (
    DEFAULT_LANGUAGE,
    game_term,
    normalize_language,
    translated_card_field,
    translated_character_datas,
    translated_character_field,
    ui_text,
)
from common.localization import (
    term_translation_key,
    translate_key,
    translation_source_exists,
)

from .event_buffer import (
    clear_pending_battle_events,
    flush_pending_battle_events,
    flush_session_events,
    latest_pending_event,
    mark_pending_event_undone,
    normalize_event_datetime,
    pending_event_records,
    recent_battle_event_payloads,
    record_battle_event,
)
from .models import BattleEvent, BattleSession, BattleSet
from .calculator_preparation import resolved_character
from .presence import battle_presence_counts
from .shields import SHIELD_KEY, MAX_SHIELD_DELTA, shield_enabled, supports_shield, shield_amount, with_shield


STANDALONE_SESSION_LIFETIME = timedelta(hours=1)
TOURNAMENT_SESSION_LIFETIME_AFTER_FINISH = timedelta(days=7)
PASSIVE_UI_TEMPLATE_PREFIX = 'battlelog/passive_ui/'
PASSIVE_UI_STATIC_PREFIX = 'battlelog/passive_ui/'
PASSIVE_UI_MANAGED_KEYS_BY_SCRIPT = {
    'battlelog/passive_ui/root.js': ('charge',),
    'battlelog/passive_ui/tao_simulator.js': (
        'yin', 'yang', 'harmony', 'harmony_damage', 'harmony_fp',
    ),
    'battlelog/passive_ui/yohan_simulator.js': ('foresight', 'disaster_one'),
    'battlelog/passive_ui/cmyk_simulator.js': ('new_single_created',),
}
PASSIVE_UI_SEMANTIC_SLUG_ALIASES = {
    'root_charge': 'charge',
    'notice': 'advance_notice',
    'silver_counter': 'hidden_bond',
    'yang_counter': 'yang',
    'yin_counter': 'yin',
    'foresight_counter': 'foresight',
    'ember_token': 'ember',
    'howling_counter': 'howling',
}
YOHAN_INITIAL_FORESIGHT_COUNT = 2


def standalone_session_expires_at(now=None):
    return (now or timezone.now()) + STANDALONE_SESSION_LIFETIME


def battle_session_queryset():
    return BattleSession.objects.select_related(
        'player1_character',
        'player2_character',
        'tournament_match',
        'tournament_match__round',
        'tournament_match__round__tournament',
        'tournament_match__player1',
        'tournament_match__player1__user',
        'tournament_match__player1__deck',
        'tournament_match__player1__deck__character',
        'tournament_match__player2',
        'tournament_match__player2__user',
        'tournament_match__player2__deck',
        'tournament_match__player2__deck__character',
    ).prefetch_related(
        'tournament_match__player1__deck_submissions__deck__character',
        'tournament_match__player2__deck_submissions__deck__character',
        'sets',
    )


def generate_token():
    return secrets.token_urlsafe(32)


def character_hand_table(character):
    if not character:
        return {}
    raw_table = (character.datas or {}).get('hand', {})
    table = {}
    for hp, limit in raw_table.items():
        try:
            table[int(hp)] = int(limit)
        except (TypeError, ValueError):
            continue
    return table


def initial_hp_for_character(character):
    if character and hasattr(character, 'trait_card_id'):
        configured = character.trait_config.get('initial_hp')
        if isinstance(configured, int) and not isinstance(configured, bool) and configured > 0:
            return configured
    table = character_hand_table(character)
    return max(table.keys()) if table else 5000


def initial_passive_state_for_character(character):
    if not character:
        return {}

    state = {}
    datas = character.datas or {}
    configured = datas.get('initial_passive_state')
    if isinstance(configured, dict):
        state.update(copy.deepcopy(configured))

    for ui_key in ('battle_passive_ui', 'simulator_passive_ui'):
        ui_config = datas.get(ui_key) or {}
        if not isinstance(ui_config, dict):
            continue
        options = ui_config.get('options') or {}
        controls = options.get('controls') or []
        if not isinstance(controls, list):
            continue
        for control in controls:
            if not isinstance(control, dict):
                continue
            key = str(control.get('key') or '')[:80]
            if not key or ('default' not in control and 'initial' not in control):
                continue
            value = control.get('default') if 'default' in control else control.get('initial')
            entry = {}
            if control.get('type') == 'counter':
                try:
                    entry['count'] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
            else:
                entry['value'] = value
            label = str(control.get('label') or '')[:80]
            if label:
                entry['label'] = label
            state.setdefault(key, entry)

    if '요한' in (character.name or '') and 'foresight_counter' not in state and (not hasattr(character, 'trait_card_id') or character.trait_config.get('legacy_character_actions')):
        state['foresight_counter'] = {
            'count': YOHAN_INITIAL_FORESIGHT_COUNT,
            'label': '예지 카운터',
        }
    if supports_shield(character):
        state = with_shield(state, 0)
    return state


def hand_limit_for_hp(character, hp):
    table = character_hand_table(character)
    if not table:
        return None
    for threshold in sorted(table.keys()):
        if hp <= threshold:
            return table[threshold]
    return table[max(table.keys())]


def _actor_label(user):
    if user and user.is_authenticated:
        return user.nickname
    return '익명 조작자'


def _session_token_pair():
    return generate_token(), generate_token()


def _set_player_character(session, target, character):
    effective = character
    prefix = 'player1' if target == 'p1' else 'player2'
    if getattr(session, prefix + '_character_id', None) == (character.id if character else None) and (session.preparation or {}):
        effective = resolved_character(session, target)
    initial_hp = initial_hp_for_character(effective)
    passive_state = initial_passive_state_for_character(effective)
    if target == BattleEvent.TARGET_PLAYER1:
        session.player1_character = character
        session.player1_initial_hp = initial_hp
        session.player1_hp = initial_hp
        session.player1_fp = 0
        session.player1_passive_state = passive_state
        return
    session.player2_character = character
    session.player2_initial_hp = initial_hp
    session.player2_hp = initial_hp
    session.player2_fp = 0
    session.player2_passive_state = passive_state


def _round_ends_at(session):
    if not session.tournament_match_id:
        return None
    return session.tournament_match.round.ends_at + timedelta(seconds=session.round_extra_seconds or 0)


def _round_remaining_seconds(session, now=None):
    ends_at = _round_ends_at(session)
    if not ends_at:
        return None
    now = now or timezone.now()
    return max(0, int((ends_at - now).total_seconds()))


def _set_start_payload(session):
    return {
        'player1_start_hp': session.player1_hp,
        'player2_start_hp': session.player2_hp,
        'player1_start_fp': session.player1_fp,
        'player2_start_fp': session.player2_fp,
    }


def _current_set(session):
    return session.sets.filter(status=BattleSet.STATUS_RUNNING).order_by('-set_number').first()


def _set_score(session):
    finished_sets = session.sets.filter(status=BattleSet.STATUS_FINISHED)
    return {
        BattleEvent.TARGET_PLAYER1: finished_sets.filter(winner_side=BattleEvent.TARGET_PLAYER1).count(),
        BattleEvent.TARGET_PLAYER2: finished_sets.filter(winner_side=BattleEvent.TARGET_PLAYER2).count(),
    }


def _required_set_wins(session):
    if not session.tournament_match_id:
        return 0
    return (session.tournament_match.round.set_count // 2) + 1


def _max_set_count(session):
    return session.tournament_match.round.set_count if session.tournament_match_id else 0


def ensure_current_set(session):
    current_set = _current_set(session)
    if current_set:
        return current_set
    latest_number = session.sets.order_by('-set_number').values_list('set_number', flat=True).first() or 0
    return BattleSet.objects.create(
        session=session,
        set_number=latest_number + 1,
        **_set_start_payload(session),
    )


def _winner_candidate(session):
    if session.sudden_death:
        if session.sudden_death_turns_remaining:
            return ''
        if session.player1_hp > session.player2_hp:
            return BattleEvent.TARGET_PLAYER1
        if session.player2_hp > session.player1_hp:
            return BattleEvent.TARGET_PLAYER2
        return ''
    p1_dead = session.player1_hp <= 0
    p2_dead = session.player2_hp <= 0
    if p1_dead and not p2_dead:
        return BattleEvent.TARGET_PLAYER2
    if p2_dead and not p1_dead:
        return BattleEvent.TARGET_PLAYER1
    return ''


def _reporting_player_side(user, session):
    if not user or not user.is_authenticated or not session.tournament_match_id:
        return ''
    match = session.tournament_match
    if match.player1.user_id == user.id:
        return BattleEvent.TARGET_PLAYER1
    if match.player2_id and match.player2.user_id == user.id:
        return BattleEvent.TARGET_PLAYER2
    return ''


def can_report_set(user, session):
    if not session.tournament_match_id or not tournament_match_is_open(session):
        return False
    return bool(_reporting_player_side(user, session))


def can_force_set_result(user, session):
    if not session.tournament_match_id or not tournament_match_is_open(session):
        return False
    return is_tournament_operator(user, session.tournament_match.round.tournament)


def can_add_extra_time(user, session):
    if not session.tournament_match_id or not tournament_match_is_open(session):
        return False
    return is_tournament_operator(user, session.tournament_match.round.tournament)


# 세츠메이(중립 카드 묶음)는 게임에서 고를 수 없는 캐릭터이므로 계산기 캐릭터 선택에서 뺀다.
NEUTRAL_CHARACTER_ID = 1


def playable_characters():
    return Character.objects.exclude(pk=NEUTRAL_CHARACTER_ID)


def create_standalone_session(player1_name, player2_name, player1_character, player2_character, user=None, *, trait_ids=None):
    view_token, control_token = _session_token_pair()
    session = BattleSession(
        session_type=BattleSession.SESSION_STANDALONE,
        view_token=view_token,
        control_token=control_token,
        created_by=user if user and user.is_authenticated else None,
        player1_name=(player1_name or '').strip() or '플레이어1',
        player2_name=(player2_name or '').strip() or '플레이어2',
        expires_at=standalone_session_expires_at(),
    )
    _set_player_character(session, BattleEvent.TARGET_PLAYER1, player1_character)
    _set_player_character(session, BattleEvent.TARGET_PLAYER2, player2_character)
    if trait_ids is not None:
        from .calculator_preparation import set_standalone_traits
        set_standalone_traits(session, trait_ids)
    session.save()
    ensure_current_set(session)
    record_battle_event(
        session,
        user,
        event_type=BattleEvent.EVENT_CHARACTER,
        target=BattleEvent.TARGET_PLAYER1,
        payload={'character': player1_character.name if player1_character else ''},
    )
    record_battle_event(
        session,
        user,
        event_type=BattleEvent.EVENT_CHARACTER,
        target=BattleEvent.TARGET_PLAYER2,
        payload={'character': player2_character.name if player2_character else ''},
    )
    return session


def _unique_character_candidates(participant):
    submissions = (
        participant.deck_submissions.select_related('deck__character').order_by('slot')
        if hasattr(participant, 'deck_submissions')
        else []
    )
    candidates = []
    seen_ids = set()
    for submission in submissions.all() if hasattr(submissions, 'all') else submissions:
        character = submission.deck.character if submission.deck_id else None
        if character and character.id not in seen_ids:
            candidates.append(character)
            seen_ids.add(character.id)

    if not candidates and participant.deck_id:
        character = participant.deck.character
        if character:
            candidates.append(character)
    return candidates


def _auto_character_for_participant(participant):
    candidates = _unique_character_candidates(participant)
    return candidates[0] if len(candidates) == 1 else None


def _player_participant_for_target(session, target):
    if not session.tournament_match_id:
        return None
    if target == BattleEvent.TARGET_PLAYER1:
        return session.tournament_match.player1
    if target == BattleEvent.TARGET_PLAYER2 and session.tournament_match.player2_id:
        return session.tournament_match.player2
    return None


def _reset_player_for_next_set(session, target):
    participant = _player_participant_for_target(session, target)
    character_candidates = _unique_character_candidates(participant) if participant else []
    character = character_candidates[0] if len(character_candidates) == 1 else None

    if character:
        _set_player_character(session, target, character)
        return

    if target == BattleEvent.TARGET_PLAYER1:
        session.player1_character = None
        session.player1_initial_hp = 0
        session.player1_hp = 0
        session.player1_fp = 0
        session.player1_passive_state = {}
        return

    session.player2_character = None
    session.player2_initial_hp = 0
    session.player2_hp = 0
    session.player2_fp = 0
    session.player2_passive_state = {}


def get_or_create_tournament_session(match, user=None):
    view_token, control_token = _session_token_pair()
    defaults = {
        'session_type': BattleSession.SESSION_TOURNAMENT,
        'view_token': view_token,
        'control_token': control_token,
        'created_by': user if user and user.is_authenticated else None,
        'player1_name': match.player1.name,
        'player2_name': match.player2.name if match.player2_id else 'BYE',
    }
    session, created = BattleSession.objects.get_or_create(
        tournament_match=match,
        defaults=defaults,
    )
    if created:
        player1_character = _auto_character_for_participant(match.player1)
        player2_character = _auto_character_for_participant(match.player2) if match.player2_id else None
        if player1_character:
            _set_player_character(session, BattleEvent.TARGET_PLAYER1, player1_character)
        if player2_character:
            _set_player_character(session, BattleEvent.TARGET_PLAYER2, player2_character)
        session.save(update_fields=[
            'player1_character',
            'player2_character',
            'player1_initial_hp',
            'player2_initial_hp',
            'player1_hp',
            'player2_hp',
            'player1_fp',
            'player2_fp',
            'updated_at',
        ])
        ensure_current_set(session)
        from .calculator_preparation import initialize_tournament_preparation
        initialize_tournament_preparation(session)
    return session


def ensure_tournament_sessions_for_round(round_obj):
    matches = (
        round_obj.matches.filter(player2__isnull=False)
        .select_related(
            'player1',
            'player1__deck',
            'player1__deck__character',
            'player2',
            'player2__deck',
            'player2__deck__character',
        )
        .prefetch_related('player1__deck_submissions__deck__character', 'player2__deck_submissions__deck__character')
    )
    for match in matches:
        get_or_create_tournament_session(match)


def is_tournament_operator(user, tournament):
    return bool(user and user.is_authenticated and (user == tournament.organizer or user.is_staff))


def is_match_player(user, match):
    return (
        bool(user and user.is_authenticated)
        and (
            match.player1.user_id == user.id
            or (match.player2_id and match.player2.user_id == user.id)
        )
    )


def session_is_expired(session):
    return bool(session.expires_at and session.expires_at <= timezone.now())


def tournament_match_is_open(session):
    match = session.tournament_match
    return (
        match
        and match.round.status == 'running'
        and match.status == 'pending'
        and not match.is_bye
    )


def party_battle_complete(encounter):
    return encounter.snapshot.get('exchanges', 0) >= 2 or bool(encounter.snapshot.get('completed'))


def can_control_session(user, session, control_token=''):
    if session_is_expired(session):
        return False
    if session.session_type == BattleSession.SESSION_PARTY:
        encounter = session.party_encounter
        return bool(
            control_token and secrets.compare_digest(control_token, session.control_token)
            and encounter.status == 'active' and not party_battle_complete(encounter)
        )
    if session.session_type == BattleSession.SESSION_STANDALONE:
        return bool(control_token and secrets.compare_digest(control_token, session.control_token))
    if not session.tournament_match_id or not tournament_match_is_open(session):
        return False
    match = session.tournament_match
    if is_tournament_operator(user, match.round.tournament):
        return True
    if not is_match_player(user, match):
        return False
    if session.sudden_death:
        return True
    return (_round_remaining_seconds(session) or 0) > 0


def can_toggle_sudden_death(user, session, control_token=''):
    if session.session_type == BattleSession.SESSION_STANDALONE:
        return can_control_session(user, session, control_token)
    if not session.tournament_match_id or not tournament_match_is_open(session):
        return False
    return is_tournament_operator(user, session.tournament_match.round.tournament)


def can_choose_character(user, session, target, control_token=''):
    if session.session_type == BattleSession.SESSION_PARTY or (session.preparation or {}).get('players') or (session.preparation or {}).get('traits'):
        return False
    if not can_control_session(user, session, control_token):
        return False
    if session.session_type == BattleSession.SESSION_STANDALONE:
        return True
    match = session.tournament_match
    if is_tournament_operator(user, match.round.tournament):
        return True
    if target == BattleEvent.TARGET_PLAYER1:
        return match.player1.user_id == user.id
    if target == BattleEvent.TARGET_PLAYER2 and match.player2_id:
        return match.player2.user_id == user.id
    return False


PASSIVE_UI_TRANSLATABLE_KEYS = {
    'title',
    'description',
    'label',
    'text',
    'activeText',
    'active_text',
    'inactiveText',
    'inactive_text',
    'actionText',
    'action_text',
    'resetLabel',
    'reset_label',
    'resetText',
    'reset_text',
    'unit',
    'placeholder',
}


def _localize_passive_ui_options(value, language):
    language = normalize_language(language)
    if language == DEFAULT_LANGUAGE:
        return value
    if isinstance(value, list):
        return [_localize_passive_ui_options(item, language) for item in value]
    if isinstance(value, dict):
        localized = {}
        semantic_label = ''
        passive_key = str(value.get('key') or '')
        if passive_key:
            semantic_kind = 'token' if value.get('type') == 'counter' else 'state'
            semantic_slug = PASSIVE_UI_SEMANTIC_SLUG_ALIASES.get(
                passive_key, passive_key,
            )
            source_key = term_translation_key(semantic_kind, semantic_slug)
            if translation_source_exists(source_key):
                semantic_label = translate_key(source_key, language)
        for key, item in value.items():
            if key in PASSIVE_UI_TRANSLATABLE_KEYS and isinstance(item, str):
                if key == 'label' and semantic_label:
                    suffix = ''
                    if '카운터' in item:
                        suffix = f' {game_term("카운터", language)}'
                    elif '토큰' in item:
                        suffix = f' {game_term("토큰", language)}'
                    localized[key] = f'{semantic_label}{suffix}'
                else:
                    localized[key] = ui_text(game_term(item, language), language)
            else:
                localized[key] = _localize_passive_ui_options(item, language)
        return localized
    return value


def character_options_for_session(session, user=None, control_token='', language=DEFAULT_LANGUAGE):
    if (session.preparation or {}).get('players'):
        return {side: {'can_choose': False, 'options': []} for side in ('p1', 'p2')}
    language = normalize_language(language)

    def option_payload(character):
        return {
            'id': character.id,
            'name': translated_character_field(character, language, 'name'),
            'color': character.color,
        }

    def all_characters():
        return list(playable_characters().prefetch_related('translations').order_by('id'))

    if session.session_type == BattleSession.SESSION_STANDALONE or not session.tournament_match_id:
        characters = all_characters()
        return {
            'p1': {
                'can_choose': can_choose_character(user, session, BattleEvent.TARGET_PLAYER1, control_token),
                'options': [option_payload(character) for character in characters],
            },
            'p2': {
                'can_choose': can_choose_character(user, session, BattleEvent.TARGET_PLAYER2, control_token),
                'options': [option_payload(character) for character in characters],
            },
        }

    match = session.tournament_match
    p1_candidates = _unique_character_candidates(match.player1) or all_characters()
    p2_candidates = _unique_character_candidates(match.player2) if match.player2_id else []
    if match.player2_id and not p2_candidates:
        p2_candidates = all_characters()
    return {
        'p1': {
            'can_choose': can_choose_character(user, session, BattleEvent.TARGET_PLAYER1, control_token),
            'options': [option_payload(character) for character in p1_candidates],
        },
        'p2': {
            'can_choose': can_choose_character(user, session, BattleEvent.TARGET_PLAYER2, control_token),
            'options': [option_payload(character) for character in p2_candidates],
        },
    }


def _passive_cards(character, language=DEFAULT_LANGUAGE):
    if not character:
        return []
    cards = (
        (Card.objects.filter(pk=character.trait_card_id) if hasattr(character, 'trait_card_id') else Card.objects.filter(character=character, type='특성'))
        .prefetch_related('translations')
        .order_by('id')
    )
    return [
        {
            'id': card.id,
            'name': translated_card_field(card, language, 'name'),
            'img': card.img,
            'img_sm': card.img_sm,
        }
        for card in cards
    ]


def _safe_passive_ui_path(value, prefix, suffix):
    raw_path = str(value or '').replace('\\', '/').lstrip('/')
    normalized_path = posixpath.normpath(raw_path)
    if normalized_path in ('', '.'):
        return ''
    if normalized_path.startswith('../') or '/../' in f'/{normalized_path}/':
        return ''
    if not normalized_path.startswith(prefix) or not normalized_path.endswith(suffix):
        return ''
    return normalized_path


def _render_passive_ui_template(path, character, language=DEFAULT_LANGUAGE):
    safe_path = _safe_passive_ui_path(path, PASSIVE_UI_TEMPLATE_PREFIX, '.html')
    if not safe_path:
        return ''
    try:
        return render_to_string(safe_path, {
            'character': character,
            'current_language': normalize_language(language),
        })
    except TemplateDoesNotExist:
        return ''


def _read_passive_ui_static(path, suffix):
    safe_path = _safe_passive_ui_path(path, PASSIVE_UI_STATIC_PREFIX, suffix)
    if not safe_path:
        return ''
    found_path = finders.find(safe_path)
    if isinstance(found_path, (list, tuple)):
        found_path = found_path[0] if found_path else ''
    candidate_paths = []
    if found_path:
        candidate_paths.append(found_path)
    static_root = getattr(settings, 'STATIC_ROOT', None)
    if static_root:
        candidate_paths.append(Path(static_root) / safe_path)
    candidate_paths.append(Path(settings.BASE_DIR) / 'static' / safe_path)

    for candidate_path in candidate_paths:
        if not candidate_path:
            continue
        try:
            with open(candidate_path, encoding='utf-8') as static_file:
                return static_file.read()
        except OSError:
            continue
    return ''


def _is_passive_ui_static_reference(value, suffix):
    return bool(_safe_passive_ui_path(value, PASSIVE_UI_STATIC_PREFIX, suffix))


def _passive_ui_text_or_static(raw_ui, key, suffix):
    explicit_path = raw_ui.get(f'{key}_path') or raw_ui.get(f'{key}Path') or raw_ui.get(f'{key}_file') or raw_ui.get(f'{key}File')
    if explicit_path:
        return _read_passive_ui_static(explicit_path, suffix)

    value = str(raw_ui.get(key) or '')
    loaded = _read_passive_ui_static(value, suffix)
    if loaded:
        return loaded
    if _is_passive_ui_static_reference(value, suffix):
        return ''
    return value


def _first_passive_ui(datas, candidates):
    for candidate in candidates:
        if isinstance(candidate, tuple):
            source, key = candidate
            if isinstance(source, dict) and isinstance(source.get(key), dict):
                return source.get(key)
            continue
        if isinstance(datas.get(candidate), dict):
            return datas.get(candidate)
    return None


def _passive_ui(character, language=DEFAULT_LANGUAGE, context='battle'):
    if not character:
        return {}
    language = normalize_language(language)
    datas = copy.deepcopy(character.datas or {}) if hasattr(character, 'trait_card_id') else translated_character_datas(character, language)
    battle_calculator = datas.get('battle_calculator') if isinstance(datas.get('battle_calculator'), dict) else {}
    battle_calculator_camel = datas.get('battleCalculator') if isinstance(datas.get('battleCalculator'), dict) else {}
    battle = datas.get('battle') if isinstance(datas.get('battle'), dict) else {}
    simulator = datas.get('simulator') if isinstance(datas.get('simulator'), dict) else {}
    if context == 'simulator':
        raw_ui = _first_passive_ui(datas, (
            'simulator_passive_ui',
            'simulatorPassiveUi',
            (simulator, 'passive_ui'),
            (simulator, 'passiveUi'),
            'passive_ui',
            'passiveUi',
            'battle_passive_ui',
            'battlePassiveUi',
            (battle_calculator, 'passive_ui'),
            (battle_calculator_camel, 'passiveUi'),
            (battle, 'passive_ui'),
        ))
    else:
        raw_ui = _first_passive_ui(datas, (
            'battle_passive_ui',
            'battlePassiveUi',
            (battle_calculator, 'passive_ui'),
            (battle_calculator_camel, 'passiveUi'),
            (battle, 'passive_ui'),
            'passive_ui',
            'passiveUi',
            'simulator_passive_ui',
            'simulatorPassiveUi',
            (simulator, 'passive_ui'),
            (simulator, 'passiveUi'),
        ))
    if not isinstance(raw_ui, dict):
        return {}
    if raw_ui.get('disabled') or raw_ui.get('enabled') is False:
        return {}
    options = raw_ui.get('options', {})
    if not isinstance(options, (dict, list)):
        options = {}
    if not options and any(key in raw_ui for key in ('controls', 'badges', 'latchedStatuses', 'latched_statuses')):
        options = {
            'title': raw_ui.get('title', ''),
            'description': raw_ui.get('description', ''),
            'controls': raw_ui.get('controls', []),
            'badges': raw_ui.get('badges', []),
            'latchedStatuses': raw_ui.get('latchedStatuses') or raw_ui.get('latched_statuses') or [],
        }
    template_path = raw_ui.get('template') or raw_ui.get('template_path') or raw_ui.get('templatePath') or raw_ui.get('html_path') or raw_ui.get('htmlPath')
    html = _render_passive_ui_template(template_path, character, language) if template_path else str(raw_ui.get('html') or '')
    script_reference = str(
        raw_ui.get('js_path') or raw_ui.get('jsPath')
        or raw_ui.get('js_file') or raw_ui.get('jsFile')
        or raw_ui.get('js') or ''
    ).replace('\\', '/').lstrip('/')
    managed_keys = raw_ui.get('managed_keys') or raw_ui.get('managedKeys') or ()
    if not isinstance(managed_keys, (list, tuple)):
        managed_keys = ()
    managed_keys = list(dict.fromkeys([
        *(str(key) for key in managed_keys if key),
        *PASSIVE_UI_MANAGED_KEYS_BY_SCRIPT.get(script_reference, ()),
    ]))
    return {
        'html': html,
        'css': _passive_ui_text_or_static(raw_ui, 'css', '.css'),
        'js': _passive_ui_text_or_static(raw_ui, 'js', '.js'),
        'options': _localize_passive_ui_options(options, language),
        'managed_keys': managed_keys,
    }


def _character_payload(character, hp, language=DEFAULT_LANGUAGE):
    if not character:
        return None
    from .calculator_ui import character_calculator_ui
    from mobile_api.passives import native_passive
    return {
        'id': character.id,
        'trait_card_id': getattr(character, 'trait_card_id', None),
        'trait_config': getattr(character, 'trait_config', {}),
        'name': translated_character_field(character, language, 'name'),
        'img': character.body_img or character.sd_img or character.img,
        'icon_img': character.icon_img,
        'color': character.color,
        'calculator_ui': character_calculator_ui(character),
        'hand_table': character_hand_table(character),
        'hand_limit': hand_limit_for_hp(character, hp),
        'passive_ui': _passive_ui(character, language),
        'passive_cards': _passive_cards(character, language),
        'passives': _passive_cards(character, language),
        # 웹·앱 계산기가 함께 쓰는 선언형 패시브 정의(실행 코드 없음).
        'passive': native_passive(character, language),
    }


def _event_payload(event):
    return {
        'id': event.id,
        'type': event.event_type,
        'target': event.target,
        'amount': event.amount,
        'hp_before': event.hp_before,
        'hp_after': event.hp_after,
        'actor': event.actor_label,
        'payload': event.payload,
        'undone': event.undone,
        'created_at': event.created_at.isoformat(),
    }


def serialize_session(session, user=None, control_token='', include_events=True, language=DEFAULT_LANGUAGE):
    language = normalize_language(language)
    now = timezone.now()
    can_control = can_control_session(user, session, control_token)
    can_sudden_death = can_toggle_sudden_death(user, session, control_token)
    timer_ends_at = None
    timer_remaining = session.timer_duration_seconds
    timer_running = False
    if session.timer_started_at:
        timer_ends_at = session.timer_started_at + timedelta(seconds=session.timer_duration_seconds)
        timer_remaining = max(0, int((timer_ends_at - now).total_seconds()))
        timer_running = timer_remaining > 0

    round_ends_at = None
    round_remaining = None
    tournament = None
    match = None
    if session.tournament_match_id:
        match = session.tournament_match
        tournament = match.round.tournament
        round_ends_at = _round_ends_at(session)
        round_remaining = max(0, int((round_ends_at - now).total_seconds()))

    suggested_winner = ''
    if session.player1_hp <= 0 < session.player2_hp:
        suggested_winner = 'p2'
    elif session.player2_hp <= 0 < session.player1_hp:
        suggested_winner = 'p1'

    current_set = _current_set(session)
    display_set = current_set or session.sets.order_by('-set_number').first()
    set_score = _set_score(session) if session.tournament_match_id else {
        BattleEvent.TARGET_PLAYER1: 0,
        BattleEvent.TARGET_PLAYER2: 0,
    }
    current_set_number = (
        display_set.set_number
        if display_set
        else 1
    )
    winner_candidate = _winner_candidate(session)
    ambiguous_result = session.player1_hp <= 0 and session.player2_hp <= 0
    if session.sudden_death:
        ambiguous_result = session.sudden_death_turns_remaining == 0 and session.player1_hp == session.player2_hp

    data = {
        'id': session.id,
        'version': session.version,
        'preparation': __import__('battlelog.calculator_preparation', fromlist=['payload']).payload(session, user, control_token),
        'presence': battle_presence_counts(session.view_token),
        'type': session.session_type,
        'party': ({
            'code': session.party_encounter.room.code,
            'return_url': reverse('battlelog:partyRoom', args=[session.party_encounter.room.code]),
            'exchanges': session.party_encounter.snapshot.get('exchanges', 0),
            'completed': party_battle_complete(session.party_encounter),
            'status': session.party_encounter.status,
        } if session.session_type == BattleSession.SESSION_PARTY else None),
        'is_expired': session_is_expired(session),
        'can_control': can_control,
        'can_sudden_death': can_sudden_death,
        'sudden_death': session.sudden_death,
        'sudden_death_turns_remaining': session.sudden_death_turns_remaining,
        'suggested_winner': suggested_winner,
        'view_url': reverse('battlelog:sessionDetail', kwargs={'view_token': session.view_token}),
        'control_url': reverse('battlelog:sessionControl', kwargs={
            'view_token': session.view_token,
            'control_token': session.control_token,
        }) if can_control else '',
        'players': {
            'p1': {
                'name': session.player1_name,
                'hp': session.player1_hp,
                'fp': session.player1_fp,
                'initial_hp': session.player1_initial_hp,
                'passive_state': session.player1_passive_state,
                'character': _character_payload(None if (session.preparation or {}).get('status') == 'editing' else resolved_character(session, 'p1'), session.player1_hp, language),
            },
            'p2': {
                'name': session.player2_name,
                'hp': session.player2_hp,
                'fp': session.player2_fp,
                'initial_hp': session.player2_initial_hp,
                'passive_state': session.player2_passive_state,
                'character': _character_payload(None if (session.preparation or {}).get('status') == 'editing' else resolved_character(session, 'p2'), session.player2_hp, language),
            },
        },
        'timer': {
            'started_at': session.timer_started_at.isoformat() if session.timer_started_at else None,
            'ends_at': timer_ends_at.isoformat() if timer_ends_at else None,
            'remaining_seconds': timer_remaining,
            'duration_seconds': session.timer_duration_seconds,
            'is_running': timer_running,
        },
        'round_timer': {
            'ends_at': round_ends_at.isoformat() if round_ends_at else None,
            'remaining_seconds': round_remaining,
            'extra_seconds': session.round_extra_seconds,
            'is_over': round_remaining == 0 if round_remaining is not None else False,
        },
        'set': {
            'current_number': current_set_number,
            'max_sets': _max_set_count(session),
            'required_wins': _required_set_wins(session),
            'score': {
                'p1': set_score[BattleEvent.TARGET_PLAYER1],
                'p2': set_score[BattleEvent.TARGET_PLAYER2],
            },
            'winner_candidate': winner_candidate,
            'ambiguous_result': ambiguous_result,
            'can_report': can_report_set(user, session),
            'report_side': _reporting_player_side(user, session),
            'can_force': can_force_set_result(user, session),
            'can_add_time': can_add_extra_time(user, session),
            'player1_confirmed': bool(current_set and current_set.player1_confirmed_at),
            'player2_confirmed': bool(current_set and current_set.player2_confirmed_at),
            'status': display_set.status if display_set else 'running',
        },
        'tournament': {
            'id': tournament.id if tournament else None,
            'name': tournament.name if tournament else '',
            'match_id': match.id if match else None,
            'table_no': match.table_no if match else None,
        },
    }
    if include_events:
        data['events'] = recent_battle_event_payloads(session.id)
    return data


def _pending_event_created_at(record):
    parsed = parse_datetime(str(record.get('created_at') or ''))
    if parsed is None:
        return timezone.now()
    return normalize_event_datetime(parsed)


def _has_hp_events_in_current_set(session, target):
    current_set = _current_set(session)
    if not current_set:
        return session.events.filter(event_type=BattleEvent.EVENT_HP, target=target).exists()

    started_at = current_set.started_at
    if session.events.filter(
        event_type=BattleEvent.EVENT_HP,
        target=target,
        created_at__gte=started_at,
    ).exists():
        return True

    for record in pending_event_records(session.id):
        if record.get('event_type') != BattleEvent.EVENT_HP:
            continue
        if record.get('target') != target:
            continue
        if _pending_event_created_at(record) >= started_at:
            return True
    return False


def select_character(session, target, character, user=None):
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        if _has_hp_events_in_current_set(locked, target):
            raise ValueError('현재 세트에서 체력 변경 이력이 있는 플레이어의 캐릭터는 변경할 수 없습니다.')
        _set_player_character(locked, target, character)
        locked.save(update_fields=[
            f'player{1 if target == BattleEvent.TARGET_PLAYER1 else 2}_character',
            f'player{1 if target == BattleEvent.TARGET_PLAYER1 else 2}_initial_hp',
            f'player{1 if target == BattleEvent.TARGET_PLAYER1 else 2}_hp',
            f'player{1 if target == BattleEvent.TARGET_PLAYER1 else 2}_fp',
            f'player{1 if target == BattleEvent.TARGET_PLAYER1 else 2}_passive_state',
            'updated_at',
        ])
        current_set = _current_set(locked)
        if current_set:
            if target == BattleEvent.TARGET_PLAYER1:
                current_set.player1_start_hp = locked.player1_hp
                current_set.player1_start_fp = locked.player1_fp
            else:
                current_set.player2_start_hp = locked.player2_hp
                current_set.player2_start_fp = locked.player2_fp
            current_set.save(update_fields=[
                'player1_start_hp',
                'player1_start_fp',
                'player2_start_hp',
                'player2_start_fp',
            ])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_CHARACTER,
            target=target,
            payload={'character_id': character.id, 'character': character.name},
        )
        return locked


def _clear_current_set_confirmations(session):
    current_set = _current_set(session)
    if not current_set:
        return
    if not current_set.player1_confirmed_at and not current_set.player2_confirmed_at:
        return
    current_set.player1_confirmed_at = None
    current_set.player2_confirmed_at = None
    current_set.player1_confirmed_by = None
    current_set.player2_confirmed_by = None
    current_set.save(update_fields=[
        'player1_confirmed_at',
        'player2_confirmed_at',
        'player1_confirmed_by',
        'player2_confirmed_by',
    ])


def apply_hp_delta(session, target, amount, user=None):
    if target not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('대상 플레이어가 올바르지 않습니다.')
    if amount == 0 or abs(amount) > 50000:
        raise ValueError('체력 변경값이 올바르지 않습니다.')

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        field = 'player1_hp' if target == BattleEvent.TARGET_PLAYER1 else 'player2_hp'
        prefix = 'player1' if target == BattleEvent.TARGET_PLAYER1 else 'player2'
        state_field = prefix + '_passive_state'
        shield_before = shield_amount(getattr(locked, state_field)) if shield_enabled(resolved_character(locked, target)) else 0
        absorbed = min(shield_before, -amount) if amount < 0 else 0
        before = getattr(locked, field)
        after = before + amount + absorbed
        maximum = getattr(locked, prefix + '_initial_hp')
        if amount > 0 and maximum > 0:
            # 회복은 최대 체력까지만. 예전 기록처럼 이미 넘어 있으면 깎지는 않는다.
            after = max(before, min(after, maximum))
            if after == before:
                return locked
            amount = after - before
        setattr(locked, field, after)
        changed = [field, 'updated_at']
        if absorbed:
            setattr(locked, state_field, with_shield(getattr(locked, state_field), shield_before - absorbed))
            changed.append(state_field)
        locked.save(update_fields=changed)
        _clear_current_set_confirmations(locked)
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_HP,
            target=target,
            amount=amount,
            hp_before=before,
            hp_after=after,
            payload={'shield_before': shield_before, 'shield_after': shield_before - absorbed, 'shield_absorbed': absorbed} if absorbed else {},
        )
        return locked


def apply_shield_delta(session, target, amount=0, reset=False, user=None):
    if target not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('대상 플레이어가 올바르지 않습니다.')
    if not reset and (amount == 0 or abs(amount) > MAX_SHIELD_DELTA):
        raise ValueError('보호막 변경값이 올바르지 않습니다.')
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        prefix = 'player1' if target == BattleEvent.TARGET_PLAYER1 else 'player2'
        if not shield_enabled(resolved_character(locked, target)):
            raise ValueError('캐릭터를 먼저 선택해주세요.')
        field = prefix + '_passive_state'
        before = shield_amount(getattr(locked, field))
        after = 0 if reset else max(0, before + amount)
        setattr(locked, field, with_shield(getattr(locked, field), after))
        locked.save(update_fields=[field, 'updated_at'])
        record_battle_event(locked, user, event_type=BattleEvent.EVENT_PASSIVE, target=target,
            amount=after-before, payload={'key': SHIELD_KEY, 'label': '보호막', 'value': after,
                'before_state': {'value': before}, 'after_state': {'value': after}, 'reset': reset})
        return locked


def apply_fp_delta(session, target, amount, user=None):
    if target not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('대상 플레이어가 올바르지 않습니다.')
    if amount == 0 or abs(amount) > 100:
        raise ValueError('FP 변경값이 올바르지 않습니다.')

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        field = 'player1_fp' if target == BattleEvent.TARGET_PLAYER1 else 'player2_fp'
        before = getattr(locked, field)
        after = before + amount
        setattr(locked, field, after)
        locked.save(update_fields=[field, 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_FP,
            target=target,
            amount=amount,
            payload={'before': before, 'after': after},
        )
        return locked


def reset_fp(session, target, user=None):
    if target not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('대상 플레이어가 올바르지 않습니다.')

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        field = 'player1_fp' if target == BattleEvent.TARGET_PLAYER1 else 'player2_fp'
        before = getattr(locked, field)
        setattr(locked, field, 0)
        locked.save(update_fields=[field, 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_FP,
            target=target,
            amount=-before,
            payload={'before': before, 'after': 0, 'reset': True},
        )
        return locked


def undo_last_hp_event(session, user=None):
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        db_event = (
            locked.events.select_for_update()
            .filter(event_type=BattleEvent.EVENT_HP, undone=False)
            .order_by('-created_at', '-id')
            .first()
        )
        pending_event = latest_pending_event(locked.id, BattleEvent.EVENT_HP)
        use_pending_event = bool(pending_event)
        if pending_event and db_event:
            use_pending_event = _pending_event_created_at(pending_event) >= db_event.created_at

        if not pending_event and not db_event:
            raise ValueError('되돌릴 체력 변경 이력이 없습니다.')

        if use_pending_event:
            target = pending_event.get('target')
            hp_before = pending_event.get('hp_before')
            amount = pending_event.get('amount') or 0
            shield_payload = pending_event.get('payload') or {}
            marked_event = mark_pending_event_undone(locked.id, pending_event.get('event_uid')) or pending_event
            undone_event_uid = marked_event.get('event_uid') or pending_event.get('event_uid')
        else:
            target = db_event.target
            shield_payload = db_event.payload or {}
            hp_before = db_event.hp_before
            amount = db_event.amount or 0
            db_event.undone = True
            db_event.save(update_fields=['undone'])
            undone_event_uid = ''

        field = 'player1_hp' if target == BattleEvent.TARGET_PLAYER1 else 'player2_hp'
        current_hp = getattr(locked, field)
        setattr(locked, field, hp_before)
        changed = [field, 'updated_at']
        prefix = 'player1' if target == BattleEvent.TARGET_PLAYER1 else 'player2'
        restored = shield_payload.get('shield_absorbed', 0)
        if restored and shield_enabled(resolved_character(locked, target)):
            state_field = prefix + '_passive_state'
            setattr(locked, state_field, with_shield(getattr(locked, state_field), shield_amount(getattr(locked, state_field)) + restored))
            changed.append(state_field)
        locked.save(update_fields=changed)
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_UNDO,
            target=target,
            amount=-amount,
            hp_before=current_hp,
            hp_after=hp_before,
            undone_event=None if use_pending_event else db_event,
            undone_event_uid=undone_event_uid,
            payload={'undone_event_id': None if use_pending_event else db_event.id, 'shield_restored': restored},
        )
        return locked


def start_ten_second_timer(session, user=None):
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        now = timezone.now()
        timer_running = False
        if locked.timer_started_at:
            timer_ends_at = locked.timer_started_at + timedelta(seconds=locked.timer_duration_seconds)
            timer_running = timer_ends_at > now
        locked.timer_started_at = None if timer_running else now
        locked.timer_duration_seconds = 10
        locked.save(update_fields=['timer_started_at', 'timer_duration_seconds', 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_TIMER,
            target=BattleEvent.TARGET_GLOBAL,
            payload={'duration_seconds': 10, 'running': not timer_running},
        )
        return locked


def set_sudden_death(session, enabled, user=None):
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        enabled = bool(enabled)
        if enabled:
            locked.sudden_death = True
            locked.sudden_death_turns_remaining = 3
            locked.player1_hp = 1000
            locked.player2_hp = 1000
            locked.player1_fp = 0
            locked.player2_fp = 0
            locked.player1_passive_state = initial_passive_state_for_character(resolved_character(locked, 'p1'))
            locked.player2_passive_state = initial_passive_state_for_character(resolved_character(locked, 'p2'))
            locked.timer_started_at = None
            locked.timer_duration_seconds = 10
            locked.save(update_fields=[
                'sudden_death',
                'sudden_death_turns_remaining',
                'player1_hp',
                'player2_hp',
                'player1_fp',
                'player2_fp',
                'player1_passive_state',
                'player2_passive_state',
                'timer_started_at',
                'timer_duration_seconds',
                'updated_at',
            ])
            _clear_current_set_confirmations(locked)
        else:
            locked.sudden_death = False
            locked.sudden_death_turns_remaining = 0
            locked.save(update_fields=['sudden_death', 'sudden_death_turns_remaining', 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_SUDDEN_DEATH,
            target=BattleEvent.TARGET_GLOBAL,
            payload={
                'enabled': locked.sudden_death,
                'started': enabled,
                'turns_remaining': locked.sudden_death_turns_remaining,
                'player1_hp': locked.player1_hp,
                'player2_hp': locked.player2_hp,
                'player1_fp': locked.player1_fp,
                'player2_fp': locked.player2_fp,
            },
        )
        return locked


def advance_sudden_death_turn(session, user=None, control_token=''):
    if not session.sudden_death:
        raise ValueError('서든 데스가 진행 중이 아닙니다.')
    if not can_control_session(user, session, control_token):
        raise PermissionDenied()

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        if not locked.sudden_death:
            raise ValueError('서든 데스가 진행 중이 아닙니다.')
        if locked.sudden_death_turns_remaining <= 0:
            raise ValueError('남은 추가 턴이 없습니다.')

        locked.sudden_death_turns_remaining -= 1
        locked.save(update_fields=['sudden_death_turns_remaining', 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_SUDDEN_DEATH,
            target=BattleEvent.TARGET_GLOBAL,
            payload={
                'enabled': True,
                'turn_advanced': True,
                'turns_remaining': locked.sudden_death_turns_remaining,
            },
        )

        if locked.sudden_death_turns_remaining == 0 and locked.tournament_match_id:
            current_set = ensure_current_set(locked)
            winner_side = ''
            if locked.player1_hp > locked.player2_hp:
                winner_side = BattleEvent.TARGET_PLAYER1
            elif locked.player2_hp > locked.player1_hp:
                winner_side = BattleEvent.TARGET_PLAYER2
            _finish_current_set(
                locked,
                current_set,
                winner_side,
                user,
                force_match_finish=True,
            )
        return locked


def add_extra_time(session, seconds, user=None):
    seconds = int(seconds or 0)
    if seconds <= 0 or seconds > 60 * 60:
        raise ValueError('추가 시간이 올바르지 않습니다.')
    if not can_add_extra_time(user, session):
        raise PermissionDenied()

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        locked.round_extra_seconds = (locked.round_extra_seconds or 0) + seconds
        locked.save(update_fields=['round_extra_seconds', 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_EXTRA_TIME,
            target=BattleEvent.TARGET_GLOBAL,
            amount=seconds,
            payload={'seconds': seconds, 'round_extra_seconds': locked.round_extra_seconds},
        )
        return locked


def _finalize_match_from_sets(session, *, force=False):
    from tournament.services import complete_round_if_ready

    match = session.tournament_match
    score = _set_score(session)
    p1_score = score[BattleEvent.TARGET_PLAYER1]
    p2_score = score[BattleEvent.TARGET_PLAYER2]
    required_wins = _required_set_wins(session)
    max_sets = _max_set_count(session)
    finished_count = session.sets.filter(status=BattleSet.STATUS_FINISHED).count()

    should_finish = (
        force
        or p1_score >= required_wins
        or p2_score >= required_wins
        or finished_count >= max_sets
    )
    if not should_finish:
        return False

    match.player1_score = p1_score
    match.player2_score = p2_score
    match.is_draw = p1_score == p2_score
    if p1_score > p2_score:
        match.winner = match.player1
    elif p2_score > p1_score:
        match.winner = match.player2
    else:
        match.winner = None
    match.status = match.STATUS_REPORTED
    match.reported_at = timezone.now()
    match.save(update_fields=[
        'player1_score',
        'player2_score',
        'is_draw',
        'winner',
        'status',
        'reported_at',
    ])
    complete_round_if_ready(match.round)
    return True


def _start_next_set(session, user=None):
    _reset_player_for_next_set(session, BattleEvent.TARGET_PLAYER1)
    _reset_player_for_next_set(session, BattleEvent.TARGET_PLAYER2)
    session.timer_started_at = None
    session.timer_duration_seconds = 10
    session.sudden_death = False
    session.sudden_death_turns_remaining = 0
    session.save(update_fields=[
        'player1_character',
        'player2_character',
        'player1_initial_hp',
        'player2_initial_hp',
        'player1_hp',
        'player2_hp',
        'player1_fp',
        'player2_fp',
        'player1_passive_state',
        'player2_passive_state',
        'timer_started_at',
        'timer_duration_seconds',
        'sudden_death',
        'sudden_death_turns_remaining',
        'updated_at',
    ])
    if (session.preparation or {}).get('players'):
        from .preparation import next_preparation
        session.preparation = next_preparation(session.preparation)
        session.player1_hp = session.player2_hp = 0
        session.player1_passive_state = session.player2_passive_state = {}
        session.save()
    next_set = ensure_current_set(session)
    record_battle_event(
        session,
        user,
        event_type=BattleEvent.EVENT_SET_START,
        target=BattleEvent.TARGET_GLOBAL,
        payload={'set_number': next_set.set_number},
    )
    return session


def _finish_current_set(
    session,
    current_set,
    winner_side,
    user=None,
    forced=False,
    force_match_finish=False,
):
    current_set.status = BattleSet.STATUS_FINISHED
    current_set.winner_side = winner_side
    current_set.player1_end_hp = session.player1_hp
    current_set.player2_end_hp = session.player2_hp
    current_set.player1_end_fp = session.player1_fp
    current_set.player2_end_fp = session.player2_fp
    current_set.ended_at = timezone.now()
    if forced and user and user.is_authenticated:
        current_set.forced_by = user
    current_set.save(update_fields=[
        'status',
        'winner_side',
        'player1_end_hp',
        'player2_end_hp',
        'player1_end_fp',
        'player2_end_fp',
        'ended_at',
        'forced_by',
    ])
    if session.sudden_death or session.sudden_death_turns_remaining:
        session.sudden_death = False
        session.sudden_death_turns_remaining = 0
        session.save(update_fields=['sudden_death', 'sudden_death_turns_remaining', 'updated_at'])
    record_battle_event(
        session,
        user,
        event_type=BattleEvent.EVENT_SET_REPORT,
        target=winner_side or BattleEvent.TARGET_GLOBAL,
        payload={
            'set_number': current_set.set_number,
            'winner_side': winner_side,
            'draw': not bool(winner_side),
            'forced': forced,
        },
    )
    match_finished = _finalize_match_from_sets(session, force=force_match_finish)
    if not match_finished:
        _start_next_set(session, user)
    transaction.on_commit(lambda session_id=session.id: flush_session_events(session_id))
    return session


def report_current_set(session, user=None):
    if not can_report_set(user, session):
        raise PermissionDenied()

    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        winner_side = _winner_candidate(locked)
        if not winner_side:
            raise ValueError('자동 판정이 어렵습니다. 운영자 판정 또는 서든 데스를 진행해주세요.')
        current_set = ensure_current_set(locked)
        side = _reporting_player_side(user, locked)
        now = timezone.now()
        if side == BattleEvent.TARGET_PLAYER1:
            current_set.player1_confirmed_at = now
            current_set.player1_confirmed_by = user if user and user.is_authenticated else None
        elif side == BattleEvent.TARGET_PLAYER2:
            current_set.player2_confirmed_at = now
            current_set.player2_confirmed_by = user if user and user.is_authenticated else None
        else:
            raise PermissionDenied()
        current_set.save(update_fields=[
            'player1_confirmed_at',
            'player2_confirmed_at',
            'player1_confirmed_by',
            'player2_confirmed_by',
        ])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_SET_REPORT,
            target=side,
            payload={
                'set_number': current_set.set_number,
                'confirmed': True,
                'winner_candidate': winner_side,
            },
        )
        if current_set.player1_confirmed_at and current_set.player2_confirmed_at:
            _finish_current_set(locked, current_set, winner_side, user)
        return locked


def force_current_set_result(session, winner_side, user=None):
    if not can_force_set_result(user, session):
        raise PermissionDenied()
    if winner_side not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('승자를 선택해주세요.')
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        current_set = ensure_current_set(locked)
        return _finish_current_set(locked, current_set, winner_side, user, forced=True)


def update_passive(session, target, card_id=None, delta=0, note='', key='', value=None, label='', user=None):
    if target not in (BattleEvent.TARGET_PLAYER1, BattleEvent.TARGET_PLAYER2):
        raise ValueError('대상 플레이어가 올바르지 않습니다.')
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(id=session.id)
        state_field = 'player1_passive_state' if target == BattleEvent.TARGET_PLAYER1 else 'player2_passive_state'
        state = getattr(locked, state_field) or {}
        key = str(key or card_id or 'memo')[:80]
        selected = resolved_character(locked, target)
        if selected and hasattr(selected, 'trait_card_id'):
            from deck.traits import allowed_passive_keys
            if key not in allowed_passive_keys(selected):
                raise ValueError('선택한 특성에서 사용할 수 없는 기능입니다.')
        if key == SHIELD_KEY:
            raise ValueError('보호막 버튼을 사용해주세요.')
        current = dict(state.get(key, {}))
        before_state = copy.deepcopy(current)
        if card_id or delta:
            current['count'] = max(0, int(current.get('count', 0)) + int(delta or 0))
        if value is not None:
            current['value'] = value
        if note:
            current['last_note'] = note[:200]
        if label:
            current['label'] = label[:80]
        state[key] = current
        setattr(locked, state_field, state)
        locked.save(update_fields=[state_field, 'updated_at'])
        record_battle_event(
            locked,
            user,
            event_type=BattleEvent.EVENT_PASSIVE,
            target=target,
            amount=int(delta or 0),
            payload={
                'key': key,
                'card_id': card_id,
                'label': label[:80],
                'value': value,
                'note': note[:200],
                'state': current,
                'before_state': before_state,
                'after_state': copy.deepcopy(current),
            },
        )
        return locked


def reset_standalone_session(session):
    if session.session_type != BattleSession.SESSION_STANDALONE:
        raise ValueError('일반 계산기 세션만 초기화할 수 있습니다.')

    clear_pending_battle_events(session.id)
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().select_related(
            'player1_character',
            'player2_character',
        ).get(id=session.id)
        if locked.session_type != BattleSession.SESSION_STANDALONE:
            raise ValueError('일반 계산기 세션만 초기화할 수 있습니다.')

        _set_player_character(locked, BattleEvent.TARGET_PLAYER1, locked.player1_character)
        _set_player_character(locked, BattleEvent.TARGET_PLAYER2, locked.player2_character)
        locked.timer_started_at = None
        locked.timer_duration_seconds = 10
        locked.sudden_death = False
        locked.sudden_death_turns_remaining = 0
        locked.round_extra_seconds = 0
        locked.save(update_fields=[
            'player1_initial_hp',
            'player2_initial_hp',
            'player1_hp',
            'player2_hp',
            'player1_fp',
            'player2_fp',
            'player1_passive_state',
            'player2_passive_state',
            'timer_started_at',
            'timer_duration_seconds',
            'sudden_death',
            'sudden_death_turns_remaining',
            'round_extra_seconds',
            'updated_at',
        ])
        locked.sets.all().delete()
        ensure_current_set(locked)
        BattleEvent.objects.filter(session=locked).delete()

    clear_pending_battle_events(session.id)
    return battle_session_queryset().get(id=session.id)


def _perform_single_session_action(session, body, user=None, control_token=''):
    action = body.get('action', '')

    if session.session_type == BattleSession.SESSION_PARTY:
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        if action not in {'hp', 'fp', 'fp_reset', 'shield', 'shield_reset', 'undo', 'timer', 'passive', 'party_exchange'}:
            raise ValueError('파티 교전에서는 HP, FP, 패시브와 공방 완료만 사용할 수 있습니다.')
        if action == 'party_exchange':
            from .party_services import complete_exchange
            return complete_exchange(session, body)

    if (session.preparation or {}).get('status') == 'editing' and action != 'preparation':
        raise ValueError('게임 준비를 완료해주세요.')
    if action == 'preparation':
        from .calculator_preparation import perform
        return perform(session, body, user)
    if action == 'hp':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = apply_hp_delta(session, body.get('target'), int(body.get('amount') or 0), user)
    elif action == 'fp':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = apply_fp_delta(session, body.get('target'), int(body.get('amount') or 0), user)
    elif action in ('shield', 'shield_reset'):
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        raw_amount = body.get('amount') or 0
        try:
            delta = int(raw_amount)
        except (TypeError, ValueError, OverflowError):
            raise ValueError('보호막 변경값이 올바르지 않습니다.')
        if isinstance(raw_amount, bool) or (not isinstance(raw_amount, str) and raw_amount != delta):
            raise ValueError('보호막 변경값이 올바르지 않습니다.')
        session = apply_shield_delta(session, body.get('target'), delta, action == 'shield_reset', user)
    elif action == 'fp_reset':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = reset_fp(session, body.get('target'), user)
    elif action == 'undo':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = undo_last_hp_event(session, user)
    elif action == 'timer':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = start_ten_second_timer(session, user)
    elif action == 'reset_session':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = reset_standalone_session(session)
    elif action == 'sudden_death':
        if not can_toggle_sudden_death(user, session, control_token):
            raise PermissionDenied()
        session = set_sudden_death(session, bool(body.get('enabled')), user)
    elif action == 'sudden_turn':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = advance_sudden_death_turn(session, user, control_token)
    elif action == 'extra_time':
        session = add_extra_time(session, int(body.get('seconds') or 0), user)
    elif action == 'report_set':
        session = report_current_set(session, user)
    elif action == 'force_set_result':
        session = force_current_set_result(session, body.get('winner'), user)
    elif action == 'passive':
        if not can_control_session(user, session, control_token):
            raise PermissionDenied()
        session = update_passive(
            session,
            body.get('target'),
            card_id=body.get('card_id'),
            delta=int(body.get('delta') or 0),
            note=str(body.get('note') or ''),
            key=str(body.get('key') or ''),
            value=body.get('value') if 'value' in body else None,
            label=str(body.get('label') or ''),
            user=user,
        )
    elif action == 'character':
        target = body.get('target')
        if not can_choose_character(user, session, target, control_token):
            raise PermissionDenied()
        try:
            character = playable_characters().get(id=body.get('character_id'))
        except (Character.DoesNotExist, ValueError, TypeError):
            raise ValueError('캐릭터를 찾을 수 없습니다.')
        session = select_character(session, target, character, user)
    else:
        raise ValueError('알 수 없는 요청입니다.')

    return session


def perform_session_action(session, body, user=None, control_token=''):
    with transaction.atomic():
        locked = BattleSession.objects.select_for_update().get(pk=session.pk)
        current = battle_session_queryset().get(pk=locked.pk)
        return _perform_session_action_locked(current, body, user, control_token)


def _perform_session_action_locked(session, body, user=None, control_token=''):
    action = body.get('action', '')
    if action == 'batch':
        actions = body.get('actions') or []
        if session.session_type == BattleSession.SESSION_PARTY and isinstance(actions, list) and any(
            isinstance(item, dict) and item.get('action') == 'party_exchange' for item in actions
        ):
            raise ValueError('공방 완료는 다른 입력과 별도로 진행해주세요.')
        if not isinstance(actions, list) or not actions:
            raise ValueError('처리할 행동이 없습니다.')
        if len(actions) > 100:
            raise ValueError('한 번에 처리할 행동이 너무 많습니다.')
        with transaction.atomic():
            for item in actions:
                if not isinstance(item, dict):
                    raise ValueError('행동 형식이 올바르지 않습니다.')
                if item.get('action') == 'batch':
                    raise ValueError('중첩된 일괄 처리는 지원하지 않습니다.')
                item = dict(item)
                item['control_token'] = control_token
                session = _perform_single_session_action(session, item, user, control_token)
    else:
        session = _perform_single_session_action(session, body, user, control_token)

    now = timezone.now()
    updates = {
        'version': F('version') + 1,
        'updated_at': now,
    }
    if session.session_type == BattleSession.SESSION_STANDALONE:
        updates['expires_at'] = standalone_session_expires_at(now)
    BattleSession.objects.filter(id=session.id).update(**updates)
    return battle_session_queryset().get(id=session.id)


def battle_summary_for_match(match):
    try:
        session = match.battle_session
    except BattleSession.DoesNotExist:
        return None
    set_score = _set_score(session)
    current_set = _current_set(session)
    return {
        'session_id': session.id,
        'view_token': session.view_token,
        'p1_ready': bool(session.player1_character_id),
        'p2_ready': bool(session.player2_character_id),
        'p1_hp': session.player1_hp if session.player1_character_id else None,
        'p2_hp': session.player2_hp if session.player2_character_id else None,
        'p1_initial_hp': session.player1_initial_hp if session.player1_character_id else None,
        'p2_initial_hp': session.player2_initial_hp if session.player2_character_id else None,
        'p1_fp': session.player1_fp if session.player1_character_id else None,
        'p2_fp': session.player2_fp if session.player2_character_id else None,
        'p1_character_img': (
            (session.player1_character.body_img or session.player1_character.sd_img or session.player1_character.img)
            if session.player1_character_id else ''
        ),
        'p2_character_img': (
            (session.player2_character.body_img or session.player2_character.sd_img or session.player2_character.img)
            if session.player2_character_id else ''
        ),
        'p1_hand_limit': hand_limit_for_hp(session.player1_character, session.player1_hp),
        'p2_hand_limit': hand_limit_for_hp(session.player2_character, session.player2_hp),
        'set_number': current_set.set_number if current_set else None,
        'p1_set_score': set_score[BattleEvent.TARGET_PLAYER1],
        'p2_set_score': set_score[BattleEvent.TARGET_PLAYER2],
        'p1_confirmed': bool(current_set and current_set.player1_confirmed_at),
        'p2_confirmed': bool(current_set and current_set.player2_confirmed_at),
        'sudden_death': session.sudden_death,
        'sudden_death_turns_remaining': session.sudden_death_turns_remaining,
    }


def serialize_tournament_battle_state(tournament):
    """테이블 보드·대회 화면의 실시간 대전 상황.

    진행 중인 라운드(없으면 가장 최근 라운드)의 매치별 HP·세트를 담는다. 온라인 대회는 시뮬레이터 대전의 HP를,
    끝난 매치는 결과(``result``)를 함께 담는다. ``_round``는 화면이 보고 있는 라운드가 바뀌었는지 알리는 키다.
    """
    from django.db.models import Prefetch

    from .tournament_online import sessions_without_document, simulator_battle_summary

    round_obj = (
        tournament.rounds.prefetch_related(
            'matches__battle_session',
            'matches__battle_session__player1_character',
            'matches__battle_session__player2_character',
            Prefetch('matches__simulator_session', queryset=sessions_without_document()),
        )
        .filter(status='running')
        .first()
    ) or tournament.rounds.prefetch_related(
        'matches__battle_session',
        'matches__battle_session__player1_character',
        'matches__battle_session__player2_character',
        Prefetch('matches__simulator_session', queryset=sessions_without_document()),
    ).order_by('-number').first()
    if not round_obj:
        return {}
    data = {'_round': {'id': round_obj.id, 'status': round_obj.status}}
    for match in round_obj.matches.all():
        if match.is_bye:
            continue
        if match.simulator_session_id:
            summary = simulator_battle_summary(match)
        else:
            summary = battle_summary_for_match(match)
        summary = dict(summary or {})
        summary['match_status'] = match.status
        if match.status == 'reported':
            summary['result'] = match_result_view(match)
        data[str(match.id)] = summary
    return data


def match_result_view(match):
    """끝난 매치의 결과: 이긴 쪽('p1'·'p2'), 무승부, 점수."""
    if match.is_draw:
        winner = None
    elif match.winner_id and match.winner_id == match.player1_id:
        winner = 'p1'
    elif match.winner_id and match.winner_id == match.player2_id:
        winner = 'p2'
    else:
        winner = None
    return {
        'winner': winner,
        'draw': bool(match.is_draw),
        'p1_score': match.player1_score,
        'p2_score': match.player2_score,
    }


def cleanup_expired_sessions(now=None):
    now = now or timezone.now()
    standalone_qs = BattleSession.objects.filter(
        session_type=BattleSession.SESSION_STANDALONE,
        expires_at__lte=now,
    )
    standalone_ids = list(standalone_qs.values_list('id', flat=True))
    for session_id in standalone_ids:
        flush_session_events(session_id)
    standalone_deleted, _ = standalone_qs.delete()

    tournament_cutoff = now - TOURNAMENT_SESSION_LIFETIME_AFTER_FINISH
    tournament_qs = BattleSession.objects.filter(
        session_type=BattleSession.SESSION_TOURNAMENT,
        tournament_match__round__tournament__status='finished',
        tournament_match__round__tournament__updated_at__lte=tournament_cutoff,
    )
    tournament_ids = list(tournament_qs.values_list('id', flat=True))
    for session_id in tournament_ids:
        flush_session_events(session_id)
    tournament_deleted, _ = tournament_qs.delete()
    flush_pending_battle_events()
    from .simulator_services import cleanup_expired_simulator_sessions
    simulator_deleted = cleanup_expired_simulator_sessions(now)
    # 세션이 사라진 진행 중 전적은 "중단"으로 닫고, 보관 기간이 지난 리플레이 본문을 비운다.
    from .play_records import cleanup as cleanup_game_records
    records_changed = cleanup_game_records(now)
    return standalone_deleted + tournament_deleted + simulator_deleted + records_changed
