"""Database boundary for the deterministic automatic simulator engine."""

import copy
import hashlib
import json
import logging
import random
import re
import secrets
import time
import traceback
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from types import SimpleNamespace

from django.conf import settings as django_settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from card.models import Card
from deck.models import CardInDeck

from .game.catalog import _json_hash, active_ruleset_release
from .game.card_identity import is_passive_card
from .game.ai import DEFAULT_POLICY_VERSION, DEFAULT_POLICY_WEIGHTS
from .game.deck_rules import (
    allocate_supplement_counts,
    deck_rules_from_card_snapshots,
    main_size_range,
    merge_deck_rules,
)
from .game.effects import card_matches
from .game.spec import EFFECT_SCHEMA_VERSION, PHASES, RULEBOOK_SHA256
from .game.engine import AutomaticGameEngine, EngineError, IllegalAction, StaleState
from . import ai_habits, play_thoughts, sudden_death, tutorial
from .models import (
    AutomaticIssueComment,
    AutomaticIssueReport,
    LumenSimulatorSession,
    RulesetRelease,
    SimulatorAIPolicy,
)
from .services import (
    character_hand_table,
    hand_limit_for_hp,
    initial_hp_for_character,
    initial_passive_state_for_character,
)


AUTOMATIC_COMMAND_HISTORY_LIMIT = 3
AUTOMATIC_COMMAND_RESULT_LIMIT = 2000
AUTOMATIC_EVENT_LIMIT = 800
AUTOMATIC_EVENT_KEEP = 500
AUTOMATIC_COMMAND_LOG_LIMIT = 2000
AUTOMATIC_COMMAND_LOG_KEEP = 1000
AUTOMATIC_REWIND_ENABLED = False
DEFAULT_AUTOMATIC_READY_SECONDS = 30
DEFAULT_AUTOMATIC_EFFECT_SECONDS = 60
AUTOMATIC_TIMER_CHOICES = {None, 10, 15, 30, 45, 60, 90, 120}
NEUTRAL_CHARACTER_ID = 1
CHARACTER_MAIN_DECK_EXCEPTIONS = {5: 24, 15: 33, 16: 26, 17: 25}
MIN_AI_POLICY_TRAINING_GAMES = 40
MIN_AI_POLICY_EVALUATION_GAMES = 20
CLIENT_ERROR_DEDUP_SECONDS = 300
CLIENT_ERROR_MAX_DISTINCT_PER_WINDOW = 20
CLIENT_ERROR_MAX_STACK = 4000


class AutomaticModeUnavailable(ValueError):
    pass


class AutomaticRuntimeFailure(EngineError):
    """An engine/DSL fault caused an atomic fallback to manual mode."""


class CommandValidationError(ValueError):
    pass


class ImmutableRulesetSnapshot(dict):
    """Marker for a cached published ruleset that engine code only reads."""

    _automatic_immutable_ruleset = True


from deck.game_validation import (
    DeckValidationReport, validate_automatic_deck, _character_deck_rules,
    _is_special, _is_attack, _is_defense, _card_definition, _card_rule_payload,
    _card_same_name_limit,
)


def automatic_mode_release():
    """Only a fully validated, active release can expose automatic mode."""
    release = active_ruleset_release()
    validation = ((release.source_manifest or {}).get('validation') or {}) if release else {}
    if not release or not validation.get('is_valid'):
        return None
    snapshot = release.snapshot or {}
    # 릴리스는 발행 시점의 전체 카드를 검수해 담는다. 이후 추가된 카드는 다음 릴리스 전까지
    # 덱 검증(unreleased_cards)에서 막고, 릴리스에 있는 카드만 쓰는 덱은 그대로 시작할 수 있다.
    card_count = len(snapshot.get('cards') or {})
    if not card_count or validation.get('card_count') != card_count:
        return None
    if release.schema_version != EFFECT_SCHEMA_VERSION:
        return None
    if ((snapshot.get('rulebook') or {}).get('sha256') or '').upper() != RULEBOOK_SHA256:
        return None
    if release.content_hash != _json_hash(snapshot):
        return None
    return release


def _metric_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _metric_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def ai_policy_activation_issues(policy):
    if policy is None:
        return ['AI 정책이 없습니다.']
    issues = []
    if not isinstance(policy.weights, dict) or not policy.weights:
        issues.append('정책 가중치가 없습니다.')
    if _metric_int(policy.training_games) < MIN_AI_POLICY_TRAINING_GAMES:
        issues.append(f'훈련 경기는 최소 {MIN_AI_POLICY_TRAINING_GAMES}회여야 합니다.')
    metrics = policy.metrics if isinstance(policy.metrics, dict) else {}
    evaluation = metrics.get('evaluation') if isinstance(metrics.get('evaluation'), dict) else {}
    evaluated_games = _metric_int(metrics.get('evaluation_games'))
    if not evaluated_games:
        evaluated_games = sum(
            _metric_int(evaluation.get(key))
            for key in ('wins', 'losses', 'draws', 'incomplete')
        )
    if evaluated_games < MIN_AI_POLICY_EVALUATION_GAMES:
        issues.append(f'최종 평가는 최소 {MIN_AI_POLICY_EVALUATION_GAMES}경기여야 합니다.')
    if _metric_int(evaluation.get('incomplete')) != 0:
        issues.append('최종 평가에 미완료 경기가 있습니다.')

    evaluation_promoted = (
        metrics.get('selected') == 'evolved'
        and _metric_float(evaluation.get('score')) > 0.5
    )
    benchmark = metrics.get('baseline_benchmark') if isinstance(metrics.get('baseline_benchmark'), dict) else {}
    benchmark_promoted = (
        _metric_int(benchmark.get('games')) >= MIN_AI_POLICY_EVALUATION_GAMES
        and _metric_int(benchmark.get('incomplete')) == 0
        and _metric_float(benchmark.get('score')) > 0.5
    )
    if not evaluation_promoted and not benchmark_promoted:
        issues.append('기준 정책을 상회한 좌석 교대 평가 증거가 없습니다.')
    return issues


def active_ai_policy():
    policies = SimulatorAIPolicy.objects.filter(is_active=True).order_by('-created_at', '-id')
    return next((policy for policy in policies if not ai_policy_activation_issues(policy)), None)


def ai_policy_payload(policy=None):
    if policy:
        return {
            'id': policy.id,
            'name': policy.name,
            'version': policy.version,
            'weights': copy.deepcopy(policy.weights or DEFAULT_POLICY_WEIGHTS),
            'training_games': policy.training_games,
            'metrics': copy.deepcopy(policy.metrics or {}),
        }
    return {
        'id': None,
        'name': 'Lumen AI',
        'version': DEFAULT_POLICY_VERSION,
        'weights': copy.deepcopy(DEFAULT_POLICY_WEIGHTS),
        'training_games': 0,
        'metrics': {'stage': 'bootstrap'},
    }


def _remove_game_start_counter_grants(player, cards):
    """Avoid granting a trait's game-start counters twice.

    The manual calculator stores the post-game-start value (e.g. Yohan's
    Foresight 2) as the initial passive state.  The automatic engine resolves
    the trait's ``game_start`` ability itself, so it must start from the value
    before that ability.
    """
    from .game.engine import PASSIVE_STATE_KEY_ALIASES
    passive_state = player.get('passive_state') or {}
    for passive_card in (player.get('zones') or {}).get('passive') or []:
        definition = (cards.get(str(passive_card.get('code') or '')) or {}).get('effect_definition') or {}
        for ability in definition.get('abilities') or []:
            if (ability.get('trigger') or {}).get('event') != 'game_start':
                continue
            if 'passive' not in (ability.get('active_zones') or ['passive']):
                continue
            for effect in ability.get('effects') or []:
                if effect.get('op') != 'change_counter' or not (effect.get('player') or {}).get('controller'):
                    continue
                counter = str(effect.get('counter') or '')
                try:
                    amount = int(effect.get('amount') or 0)
                except (TypeError, ValueError):
                    continue
                if not counter or amount <= 0:
                    continue
                for key, entry in passive_state.items():
                    if key != counter and PASSIVE_STATE_KEY_ALIASES.get(key) != counter:
                        continue
                    if not isinstance(entry, dict):
                        continue
                    # 계산기 카운터 조작은 개수를 value에 둔다(엔진이 count로 옮긴다).
                    field = 'count' if 'count' in entry else 'value'
                    number = entry.get(field)
                    if isinstance(number, (int, float)) and not isinstance(number, bool):
                        entry[field] = max(0, number - amount)


def _pin_release_card_data(state, snapshot, *, preserve_runtime_state=False):
    cards = snapshot.get('cards') or {}
    characters = snapshot.get('characters') or {}
    runtime_fields = (
        'name', 'type', 'text', 'detail_text', 'frame', 'damage', 'pos', 'body', 'special', 'hit',
        'guard', 'counter', 'g_top', 'g_mid', 'g_bot', 'ultimate', 'character_id',
        'keyword', 'hiddenKeyword', 'search',
    )
    for player in (state.get('players') or {}).values():
        character_payload = player.get('character') or {}
        released_character = characters.get(str(character_payload.get('id') or ''))
        if released_character:
            character = SimpleNamespace(
                id=released_character.get('id'),
                name=released_character.get('name') or '',
                datas=copy.deepcopy(released_character.get('datas') or {}),
            )
            if character_payload.get('trait_card_id'):
                from deck.traits import setup_character
                selected = next((c for c in player.get('zones', {}).get('passive', []) if c.get('card_id') == character_payload['trait_card_id']), None)
                if selected:
                    released_trait = cards.get(str(selected.get('code') or '')) or {}
                    trait = SimpleNamespace(id=selected['card_id'], trait_config=released_trait.get('trait_config', character_payload.get('trait_config', {})))
                    character = setup_character(character, trait)
                    character_payload['trait_config'] = copy.deepcopy(trait.trait_config)
            if not preserve_runtime_state:
                initial_hp = initial_hp_for_character(character)
                player['initial_hp'] = initial_hp
                player['hp'] = initial_hp
                player['passive_state'] = initial_passive_state_for_character(character)
                _remove_game_start_counter_grants(player, cards)
            character_payload.update({
                'name': released_character.get('name'),
                'img': released_character.get('body_img') or released_character.get('sd_img') or released_character.get('img'),
                'icon_img': released_character.get('icon_img'),
                'color': released_character.get('color'),
                'hand_table': character_hand_table(character),
            })
            for character_card in (player.get('zones') or {}).get('character') or []:
                character_card.update({
                    'name': released_character.get('name'),
                    'img': character_payload.get('img'),
                    'icon_img': released_character.get('icon_img'),
                    'color': released_character.get('color'),
                })
        for zone_cards in (player.get('zones') or {}).values():
            for card in zone_cards:
                released = cards.get(str(card.get('code') or ''))
                if not released or card.get('kind') == 'character':
                    continue
                for field_name in runtime_fields:
                    card[field_name] = copy.deepcopy(released.get(field_name))
    return state


def automatic_session_settings(
    *, ready_timeout_seconds=DEFAULT_AUTOMATIC_READY_SECONDS,
    effect_timeout_seconds=DEFAULT_AUTOMATIC_EFFECT_SECONDS,
):
    def normalized(value, label):
        if value in (None, '', 'none', 'unlimited', '0', 0):
            return None
        try:
            seconds = int(value)
        except (TypeError, ValueError):
            raise ValueError(f'{label} 제한 시간이 올바르지 않습니다.') from None
        if seconds not in AUTOMATIC_TIMER_CHOICES:
            raise ValueError(f'{label} 제한 시간이 지원 범위를 벗어났습니다.')
        return seconds

    return {
        'ready_timeout_seconds': normalized(
            ready_timeout_seconds, '레디 선택',
        ),
        'effect_timeout_seconds': normalized(
            effect_timeout_seconds, '효과 선택',
        ),
        'auto_advance_empty_phases': True,
        'rewind_enabled': AUTOMATIC_REWIND_ENABLED,
        # 게임 시작 효과 전에 서로 상대의 시작 패를 확인하는 시간
        'opening_review': True,
    }


def initialize_automatic_document(base_state, release, *, seed='', settings=None):
    ruleset = copy.deepcopy(release.snapshot or {})
    ruleset['version'] = release.version
    state = _pin_release_card_data(copy.deepcopy(base_state), ruleset)
    engine = AutomaticGameEngine.initialize(
        state, ruleset, now=timezone.now(), seed=seed,
        settings=copy.deepcopy(settings or {}),
    )
    return {
        'initial_state': copy.deepcopy(engine.state),
        'state': copy.deepcopy(engine.state),
        'events': copy.deepcopy(engine.events),
        'archived_event_count': 0,
        'event_archive_hash': '',
        'command_history': [],
        'command_results': [],
        'command_log': [],
        'command_archive_hash': '',
        'audit_log': [],
    }


def initialize_automatic_scenario_document(
    base_state, release, *, seed='', phase='lumen', priority_player='p1',
    settings=None,
):
    """Start the automatic engine from an intentionally arranged board.

    Scenario sessions skip setup/game-start/turn-start because their source
    board already contains the desired results of those timings. The selected
    phase-start window is still executed so the remainder follows the same
    engine path as an ordinary automatic match.

    ``settings`` overrides the scenario defaults (the tutorial turns empty
    phases back to auto-advance and rewinding off).
    """
    if phase not in PHASES:
        raise ValueError('자동 테스트 시작 페이즈가 올바르지 않습니다.')
    if priority_player not in ('p1', 'p2'):
        raise ValueError('자동 테스트 우선권 플레이어가 올바르지 않습니다.')
    ruleset = copy.deepcopy(release.snapshot or {})
    ruleset['version'] = release.version
    state = copy.deepcopy(base_state or {})
    unknown_codes = sorted({
        str(card.get('code') or '')
        for player in (state.get('players') or {}).values()
        for cards in (player.get('zones') or {}).values()
        for card in cards
        if card.get('kind') != 'character'
        and str(card.get('code') or '')
        and str(card.get('code') or '') not in (ruleset.get('cards') or {})
    })
    if unknown_codes:
        preview = ', '.join(unknown_codes[:8])
        suffix = ' 외' if len(unknown_codes) > 8 else ''
        raise ValueError(
            f'현재 규칙 릴리스에 없는 카드가 있습니다: {preview}{suffix}'
        )
    for key in (
        'engine', 'random_seed', 'status', 'timer', 'turn_changes',
        'counter_revisions', 'cmyk_ready_staged_cards',
        'cmyk_ready_host_cards',
    ):
        state.pop(key, None)
    state['priority_player'] = priority_player
    state = _pin_release_card_data(
        state, ruleset, preserve_runtime_state=True,
    )
    scenario_settings = automatic_session_settings(
        ready_timeout_seconds=None, effect_timeout_seconds=None,
    )
    scenario_settings.update({
        'auto_advance_empty_phases': False,
        'rewind_enabled': True,
        'scenario_mode': True,
    })
    scenario_settings.update(settings or {})
    engine = AutomaticGameEngine.initialize(
        state, ruleset, now=timezone.now(), seed=seed, settings=scenario_settings,
        run_startup=False,
    )
    # 세트된 카드는 패에서 왔다. 패에서 기술로 취급되는 토큰(뉴 싱글)은 세트된 뒤에도 그 형태를 유지한다.
    for side in ('p1', 'p2'):
        for card in engine._zone(side, 'battle'):
            if card.get('attached_to'):
                engine._apply_card_form(card, 'hand')
    engine.state['priority_player'] = priority_player
    engine.state['phase'] = phase
    automatic = engine.engine_state
    automatic.update({
        'phase_passes': [], 'phase_skipped_players': [],
        'ready_cards': {}, 'pending_decision': None, 'clock': None,
        'pipeline': None, 'battle': {}, 'combo': None, 'catch': None,
        'granted_catches': [], 'current_actor': None,
    })
    automatic['step'] = {
        'ready': 'ready_actions', 'get': 'get_actions',
        'battle': 'battle_pipeline',
    }.get(phase, 'phase_actions')

    if phase == 'battle':
        ready_cards = {}
        for side in ('p1', 'p2'):
            candidates = [
                card
                for card in engine._zone(side, 'battle')
                if not card.get('attached_to')
                and any(
                    label in str(card.get('type') or '')
                    for label in ('공격', '수비', '특수')
                )
            ]
            if len(candidates) != 1:
                raise ValueError(
                    '배틀 판정 테스트는 각 플레이어의 배틀 존에 '
                    '세트 카드가 아닌 기술이 정확히 1장씩 있어야 합니다.'
                )
            card = candidates[0]
            card['face_up'] = False
            ready_cards[side] = card.get('instance_id')
            engine._mark_card_used(card, side, 'ready')
        automatic['ready_cards'] = ready_cards
        automatic['pipeline'] = {'kind': 'battle', 'stage': 'start'}
    elif phase == 'get':
        automatic['replaced_get'] = {}
        automatic['get_skipped_players'] = []
        automatic['get_order'] = [priority_player, 'p2' if priority_player == 'p1' else 'p1']
        automatic['get_done'] = []
        automatic['current_actor'] = priority_player
    elif phase == 'recovery':
        engine._recovery_core()

    engine.emit('automatic_scenario_started', 'system', {
        'phase': phase, 'turn': engine.state.get('turn'),
        'priority_player': priority_player,
        'ruleset_version': release.version,
    })
    engine.emit('phase_started', 'system', {
        'phase': phase, 'turn': engine.state.get('turn'), 'scenario': True,
    })
    engine._refresh_continuous_rules()
    phase_context = {
        'phase': phase, 'turn': engine.state.get('turn'), 'scenario': True,
    }
    if phase == 'lumen' and int(engine.state.get('turn') or 1) == 1:
        phase_context['first_turn'] = True
    engine._fire('phase_start', phase_context)
    if phase == 'get' and not engine.is_waiting:
        engine._open_forced_get_decision()
    engine._continue()
    return {
        'initial_state': copy.deepcopy(engine.state),
        'state': copy.deepcopy(engine.state),
        'events': copy.deepcopy(engine.events),
        'archived_event_count': 0,
        'event_archive_hash': '',
        'command_history': [],
        'command_results': [],
        'command_log': [],
        'command_archive_hash': '',
        'audit_log': [],
    }


def ensure_automatic_decks(player1_deck, player2_deck, *, ruleset=None):
    reports = [
        validate_automatic_deck(player1_deck, side='p1', ruleset=ruleset),
        validate_automatic_deck(player2_deck, side='p2', ruleset=ruleset),
    ]
    errors = [error for report in reports for error in report.errors]
    if errors:
        raise ValueError('자동 모드 덱 검증 실패: ' + ' / '.join(errors))
    return reports


def _role_for_command(session, body):
    seat = str(body.get('seat') or '')
    token = str(body.get('seat_token') or '')
    expected = session.player1_token if seat == 'p1' else session.player2_token if seat == 'p2' else ''
    if not expected or not token or not secrets.compare_digest(token, expected):
        raise PermissionDenied()
    from .play_practice import command_role

    # 훈련장: 한 사람이 양쪽 자리를 조작한다(play_practice).
    return command_role(session, seat, body)


@lru_cache(maxsize=8)
def _cached_ruleset(release_id):
    release = RulesetRelease.objects.only(
        'id', 'version', 'content_hash', 'snapshot',
    ).get(pk=release_id)
    result = ImmutableRulesetSnapshot(copy.deepcopy(release.snapshot or {}))
    result['version'] = release.version
    return result


@receiver(
    [post_save, post_delete], sender=RulesetRelease,
    dispatch_uid='battlelog.clear_automatic_ruleset_cache',
)
def _clear_ruleset_cache_on_release_change(**_kwargs):
    from .ai_client_files import ruleset_file

    _cached_ruleset.cache_clear()
    ruleset_file.cache_clear()


def _ruleset(session):
    attached = getattr(session, '_automatic_ruleset_cache', None)
    if attached is not None:
        return attached
    if not session.ruleset_release_id:
        raise AutomaticModeUnavailable('자동 세션에 고정된 규칙 릴리스가 없습니다.')
    result = _cached_ruleset(session.ruleset_release_id)
    session._automatic_ruleset_cache = result
    return result


def _command_fingerprint(body):
    allowed = {
        'command_id': body.get('command_id'),
        'seat': body.get('seat'),
        'action_id': body.get('action_id'),
        'selections': body.get('selections') or {},
        'act_as': body.get('act_as') or '',
    }
    raw = json.dumps(allowed, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def _compact_automatic_events(document):
    events = list(document.get('events') or [])
    if len(events) <= AUTOMATIC_EVENT_LIMIT:
        return
    remove = len(events) - AUTOMATIC_EVENT_KEEP
    rewind_boundaries = [
        int(entry.get('event_count_before') or 0)
        for entry in document.get('command_history') or []
    ]
    if rewind_boundaries:
        # Events needed to restore the retained rewind snapshots stay live.
        remove = min(remove, min(rewind_boundaries))
    if remove <= 0:
        return
    archived = events[:remove]
    previous_hash = str(document.get('event_archive_hash') or '')
    raw = json.dumps({'previous': previous_hash, 'events': archived}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    document['event_archive_hash'] = hashlib.sha256(raw.encode()).hexdigest()
    document['events'] = events[remove:]
    document['archived_event_count'] = int(document.get('archived_event_count') or 0) + remove
    adjusted_history = []
    for entry in document.get('command_history') or []:
        event_count = int(entry.get('event_count_before') or 0)
        if event_count < remove:
            continue
        adjusted_history.append({**entry, 'event_count_before': event_count - remove})
    document['command_history'] = adjusted_history


def _compact_command_log(document):
    commands = list(document.get('command_log') or [])
    if len(commands) <= AUTOMATIC_COMMAND_LOG_LIMIT:
        return
    remove = len(commands) - AUTOMATIC_COMMAND_LOG_KEEP
    archived = commands[:remove]
    previous_hash = str(document.get('command_archive_hash') or '')
    raw = json.dumps({'previous': previous_hash, 'commands': archived}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    document['command_archive_hash'] = hashlib.sha256(raw.encode()).hexdigest()
    document['archived_command_count'] = int(document.get('archived_command_count') or 0) + remove
    document['command_log'] = commands[remove:]


def _stable_hash(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def _upgrade_automatic_document(document):
    """Apply runtime defaults and remove retired normal-session rewind data."""
    changed = False
    state = document.setdefault('state', {})
    engine = state.setdefault('engine', {})
    settings = engine.setdefault('settings', {})
    scenario_mode = bool(settings.get('scenario_mode'))
    defaults = automatic_session_settings()
    for key, value in defaults.items():
        if key not in settings:
            settings[key] = copy.deepcopy(value)
            changed = True
    if settings.get('rewind_enabled') and not scenario_mode:
        settings['rewind_enabled'] = False
        changed = True
    if document.get('command_history') and not scenario_mode:
        document['command_history'] = []
        changed = True
    if not scenario_mode:
        if engine.pop('last_rewindable_command_id', None) is not None:
            changed = True
        if engine.get('rewind_request') is not None:
            engine['rewind_request'] = None
            changed = True
    return changed


def _automatic_document_needs_upgrade(document):
    state = (document or {}).get('state') or {}
    engine = state.get('engine') or {}
    settings = engine.get('settings') or {}
    scenario_mode = bool(settings.get('scenario_mode'))
    return bool(
        any(
            key not in settings
            for key in automatic_session_settings()
        )
        or (settings.get('rewind_enabled') and not scenario_mode)
        or ((document or {}).get('command_history') and not scenario_mode)
        or (engine.get('last_rewindable_command_id') and not scenario_mode)
        or (engine.get('rewind_request') and not scenario_mode)
    )


def _automatic_document_needs_reconcile(
    document, *, now=None, both_players_disconnected=False,
):
    if _automatic_document_needs_upgrade(document):
        return True
    state = (document or {}).get('state') or {}
    engine = state.get('engine') or {}
    settings = engine.get('settings') or {}
    if (
        settings.get('auto_advance_empty_phases', False)
        and state.get('phase') in {'lumen', 'recovery'}
        and engine.get('step') == 'phase_actions'
    ):
        return True
    clock = engine.get('clock') or {}
    if not clock or clock.get('paused') or both_players_disconnected:
        return False
    deadline = parse_datetime(str(clock.get('deadline') or ''))
    if deadline is None:
        return False
    if timezone.is_naive(deadline):
        deadline = timezone.make_aware(deadline)
    return (now or timezone.now()) >= deadline


def _disclosed_information(events, *, include_private=False):
    disclosure_types = {
        'battle_revealed', 'card_visibility_changed', 'random_resolved',
        'decision_resolved', 'card_moved',
    }
    disclosures = []
    for event in events:
        if event.get('type') not in disclosure_types:
            continue
        private = event.get('visibility') == 'private'
        disclosures.append({
            'type': event.get('type'),
            'actor': event.get('actor'),
            'visibility': event.get('visibility', 'public'),
            'payload': (
                copy.deepcopy(event.get('payload') or {})
                if include_private or not private else {'redacted': True}
            ),
            'created_at': event.get('created_at'),
        })
    return disclosures


def _apply_accepted_rewind(document, current_state, current_events, *, now=None):
    request = ((current_state.get('engine') or {}).get('rewind_request') or {})
    if not request.get('accepted'):
        return current_state, current_events, False
    target_id = request.get('target_command_id')
    history = list(document.get('command_history') or [])
    target_index = next((index for index, item in enumerate(history) if item.get('command_id') == target_id), None)
    if target_index is None:
        raise IllegalAction('되감을 명령 기록이 만료되었습니다.')
    entry = history[target_index]
    event_count = int(entry.get('event_count_before') or 0)
    removed_events = current_events[event_count:]
    restored = copy.deepcopy(entry.get('state_before') or {})
    restored_engine = restored.setdefault('engine', {})
    restored_engine['rewind_request'] = None
    restored_engine['clock'] = None
    restored_engine['command_count'] = int((current_state.get('engine') or {}).get('command_count') or 0)
    applied_at = now or timezone.now()
    audit = {
        'id': str(hashlib.sha256(f'{target_id}:{applied_at.isoformat()}'.encode()).hexdigest()[:32]),
        'type': 'rewind_applied',
        'actor': request.get('answered_by'),
        'payload': {
            'target_command_id': target_id,
            'requested_by': request.get('requested_by'),
            'disclosed_information': _disclosed_information(removed_events, include_private=True),
        },
        'visibility': 'public',
        'created_at': applied_at.isoformat(),
    }
    document.setdefault('audit_log', []).append(copy.deepcopy(audit))
    public_audit = copy.deepcopy(audit)
    public_audit['payload']['disclosed_information'] = _disclosed_information(removed_events)
    document['command_history'] = history[:target_index]
    return restored, [*current_events[:event_count], public_audit], True


def _fallback_to_manual(session_id, failure, command_id):
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(id=session_id)
        if locked.mode != LumenSimulatorSession.MODE_AUTOMATIC:
            return locked
        document = copy.deepcopy(locked.document or {})
        state = copy.deepcopy(document.get('state') or {})
        engine = state.get('engine') or {}

        def manual_state(value):
            value = copy.deepcopy(value or {})
            value.pop('engine', None)
            value.pop('random_seed', None)
            value['timer'] = {'started_at': None, 'duration_seconds': 10}
            value['status'] = {
                side: {'requested': False, 'done': False}
                for side in ('p1', 'p2')
            }
            return value

        state = manual_state(state)
        failure_payload = {
            'command_id': command_id,
            'error_type': type(failure).__name__,
            'message': str(failure)[:500],
            'at': timezone.now().isoformat(),
            'engine_step': engine.get('step'),
            'traceback': traceback.format_exc(limit=8)[-4000:],
        }
        report = AutomaticIssueReport.objects.create(
            session=locked,
            ruleset_release_id=locked.ruleset_release_id,
            origin=AutomaticIssueReport.ORIGIN_ENGINE,
            error_type=failure_payload['error_type'],
            summary=failure_payload['message'] or '자동 실행 오류',
            diagnostic={
                **copy.deepcopy(failure_payload),
                'session_version': locked.version,
                'state_hash': _stable_hash(document.get('state') or {}),
                'event_archive_hash': document.get('event_archive_hash') or '',
                'command_archive_hash': document.get('command_archive_hash') or '',
            },
        )
        failure_payload['report_id'] = str(report.public_id)
        document['initial_state'] = manual_state(document.get('initial_state') or state)
        document['state'] = state
        document.setdefault('events', []).append({
            'id': hashlib.sha256(f'fallback:{locked.id}:{locked.version}'.encode()).hexdigest()[:32],
            'type': 'automatic_fallback', 'actor': 'system', 'payload': {
                'command_id': command_id,
                'error_type': type(failure).__name__,
                'message': '자동 실행 오류로 수동 모드로 전환했습니다.',
            },
            'created_at': timezone.now().isoformat(),
        })
        locked.document = document
        locked.mode = LumenSimulatorSession.MODE_MANUAL
        locked.automation_failure = failure_payload
        locked.version += 1
        locked.save(update_fields=['document', 'mode', 'automation_failure', 'version', 'updated_at'])
        return locked


command_timing_logger = logging.getLogger('battlelog.automatic.timing')
COMMAND_TIMING_INFO_SECONDS = 0.5
COMMAND_TIMING_WARNING_SECONDS = 3.0


def _log_command_timing(session_id, role, action_type, started, locked_at, legal_at, submitted_at, *, ai):
    finished = time.perf_counter()
    total = finished - started
    if total < COMMAND_TIMING_INFO_SECONDS:
        return
    level = logging.WARNING if total >= COMMAND_TIMING_WARNING_SECONDS else logging.INFO
    command_timing_logger.log(
        level,
        'session=%s role=%s ai=%s action=%s total=%.2fs lock_wait=%.2fs legal_actions=%.2fs submit=%.2fs save=%.2fs',
        session_id, role, ai, action_type, total,
        locked_at - started, legal_at - locked_at, submitted_at - legal_at, finished - submitted_at,
    )


def perform_automatic_command(session, body, *, allow_ai=False):
    """Atomically validate, run and persist one idempotent automatic command."""
    command_id = str(body.get('command_id') or '').strip()
    action_id = str(body.get('action_id') or '').strip()
    if not command_id or len(command_id) > 100:
        raise ValueError('command_id가 필요합니다.')
    if not action_id:
        raise ValueError('action_id가 필요합니다.')
    try:
        expected_version = int(body.get('expected_version'))
    except (TypeError, ValueError):
        raise ValueError('expected_version이 필요합니다.') from None
    selections = body.get('selections') or {}
    if not isinstance(selections, dict):
        raise ValueError('selections는 객체여야 합니다.')
    fingerprint = _command_fingerprint(body)

    started = time.perf_counter()
    try:
        with transaction.atomic():
            locked = LumenSimulatorSession.objects.select_for_update().get(
                id=session.id,
            )
            locked_at = time.perf_counter()
            if locked.mode != LumenSimulatorSession.MODE_AUTOMATIC:
                raise AutomaticModeUnavailable('이 세션은 자동 모드가 아닙니다.')
            role = _role_for_command(locked, body)
            controller = (
                locked.player1_controller if role == 'p1' else locked.player2_controller
            )
            if allow_ai and controller != LumenSimulatorSession.CONTROLLER_AI:
                raise PermissionDenied()
            if not allow_ai and controller == LumenSimulatorSession.CONTROLLER_AI:
                raise PermissionDenied()
            document = copy.deepcopy(locked.document or {})
            if document.get('preparation', {}).get('status') == 'editing':
                raise IllegalAction('양쪽 플레이어의 게임 준비가 필요합니다.')
            results = list(document.get('command_results') or [])
            previous = next((item for item in results if item.get('command_id') == command_id), None)
            if previous:
                if previous.get('fingerprint') != fingerprint:
                    raise CommandValidationError('같은 command_id를 다른 내용으로 재사용할 수 없습니다.')
                return locked
            command_now = timezone.now()
            state_before = copy.deepcopy(document.get('state') or {})
            events_before = list(document.get('events') or [])
            history = list(document.get('command_history') or [])
            rewind_enabled = bool(
                (state_before.get('engine') or {}).get('settings', {}).get(
                    'rewind_enabled', False,
                )
            )
            if rewind_enabled:
                state_before.setdefault('engine', {})['last_rewindable_command_id'] = (
                    history[-1].get('command_id') if history else None
                )
            else:
                history = []
                document['command_history'] = []
                state_before.setdefault('engine', {}).pop(
                    'last_rewindable_command_id', None,
                )
                state_before['engine']['rewind_request'] = None
            engine = AutomaticGameEngine(
                state_before, _ruleset(locked), version=locked.version,
                now=command_now, events=events_before, seed=f'session:{locked.id}',
            )
            engine.sudden_death_by_players = sudden_death.players_set_up(document)
            action = next((item for item in engine.player_actions(role) if item.get('action_id') == action_id), None)
            legal_at = time.perf_counter()
            if expected_version != locked.version and not action:
                if (
                    state_before.get('phase') == 'ready'
                    and _ready_timed_out_since_ready_phase(events_before, role)
                ):
                    # 동시에 낸 레디는 받아 준다. 거절되는 것은 레디 제한 시간이 지나
                    # 무응답(상대가 대신 레디할 카드를 고름)이 먼저 처리된 경우뿐이다.
                    raise StaleState(
                        '레디 제한 시간이 지나 무응답으로 처리되었습니다. '
                        '상대가 강제 레디할 카드를 고릅니다.',
                    )
                raise StaleState(
                    f'상태 버전이 오래되었습니다. 현재 버전: {locked.version}',
                )
            if not action or not tutorial.is_allowed(document, role, action, selections):
                raise IllegalAction('현재 합법 행동이 아니거나 만료된 action_id입니다.')
            action_type = action.get('type')
            if action_type == 'request_rewind' and (
                not rewind_enabled or not history
            ):
                raise IllegalAction('되감을 사용자 명령이 없습니다.')
            if tutorial.tutorial_of(document) is not None:
                # 튜토리얼은 각본대로 한 장씩 진행한다.
                if selections.get('mute_turn'):
                    raise IllegalAction('튜토리얼에서는 이번 턴 발동하지 않기를 쓸 수 없습니다.')
                selections = {key: value for key, value in selections.items() if key != 'catch_chain'}
            engine.submit_action(role, action_id, selections, command_id=command_id)
            submitted_at = time.perf_counter()

            if rewind_enabled:
                state_after, events_after, rewound = _apply_accepted_rewind(
                    document, engine.state, engine.events, now=command_now,
                )
            else:
                state_after, events_after, rewound = (
                    engine.state, engine.events, False,
                )
                state_after.setdefault('engine', {}).pop(
                    'last_rewindable_command_id', None,
                )
                state_after['engine']['rewind_request'] = None
            command_log = list(document.get('command_log') or [])
            if rewound:
                target_id = next(
                    (
                        item.get('command_id') for item in reversed(command_log)
                        if not item.get('rewound_by')
                        and item.get('action_type') not in {'request_rewind', 'answer_rewind', 'pause_clock', 'resume_clock'}
                    ),
                    None,
                )
                if target_id:
                    command_log = [
                        {**item, 'rewound_by': command_id} if item.get('command_id') == target_id else item
                        for item in command_log
                    ]
            if (
                rewind_enabled
                and action_type not in {
                    'request_rewind', 'answer_rewind',
                    'pause_clock', 'resume_clock',
                }
                and not rewound
            ):
                history.append({
                    'command_id': command_id, 'actor': role, 'action_type': action_type,
                    'state_before': copy.deepcopy(document.get('state') or {}),
                    'event_count_before': len(events_before), 'created_at': command_now.isoformat(),
                })
                document['command_history'] = history[-AUTOMATIC_COMMAND_HISTORY_LIMIT:]
                state_after.setdefault('engine', {})['last_rewindable_command_id'] = command_id
            request = (state_after.get('engine') or {}).get('rewind_request') or {}
            if rewind_enabled and action_type == 'request_rewind':
                request['target_command_id'] = history[-1].get('command_id')

            if not rewound:
                tutorial.after_command(document, role, action, events_after[len(events_before):])
            results.append({'command_id': command_id, 'fingerprint': fingerprint, 'version': locked.version + 1})
            document['command_results'] = results[-AUTOMATIC_COMMAND_RESULT_LIMIT:]
            if document.get('tournament'):
                # 대회 운영자가 턴 단위로 되돌릴 수 있게 턴 시작 상태를 남긴다(tournament_judge).
                from .simulator_services import _archived_event_count
                from .tournament_judge import record_turn_snapshot

                archived = _archived_event_count(document)
                record_turn_snapshot(document, document.get('state'), archived + len(events_before))
                record_turn_snapshot(document, state_after, archived + len(events_after))
            document['state'] = state_after
            document['events'] = events_after
            tutorial.apply_scene(document)
            command_log.append({
                'command_id': command_id, 'actor': role, 'action_id': action_id,
                'action_type': action_type, 'selections': copy.deepcopy(selections),
                'expected_version': expected_version, 'result_version': locked.version + 1,
                'state_hash': _stable_hash(state_after), 'created_at': command_now.isoformat(),
            })
            document['command_log'] = command_log
            _compact_automatic_events(document)
            _compact_command_log(document)
            sudden_death.open_setup(locked, document, engine.ruleset)
            locked.document = document
            locked.version += 1
            locked.expires_at = command_now + timedelta(hours=1)
            locked.save(update_fields=['document', 'version', 'expires_at', 'updated_at'])
        _log_command_timing(
            locked.id, role, action_type, started, locked_at, legal_at, submitted_at, ai=allow_ai,
        )
        return locked
    except (PermissionDenied, CommandValidationError, IllegalAction, StaleState, AutomaticModeUnavailable):
        raise
    except Exception as exc:
        _fallback_to_manual(session.id, exc, command_id)
        raise AutomaticRuntimeFailure('자동 실행 오류로 명령을 롤백하고 세션을 수동 모드로 전환했습니다.') from exc


def acknowledge_automatic_clock(session, role, clock_id):
    """차례인 좌석의 화면이 제한 시간을 표시했다. 그때부터 시간을 세도록 마감을 다시 잡는다.

    바뀌었으면 새 세션을, 아니면 None을 돌려준다.
    """
    from .game.engine import acknowledge_clock

    if role not in ('p1', 'p2') or session.mode != LumenSimulatorSession.MODE_AUTOMATIC:
        return None
    clock = (((session.document or {}).get('state') or {}).get('engine') or {}).get('clock') or {}
    if not clock or clock.get('seen', True):
        return None
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(id=session.id)
        if locked.mode != LumenSimulatorSession.MODE_AUTOMATIC:
            return None
        document = copy.deepcopy(locked.document or {})
        engine_state = (document.get('state') or {}).get('engine') or {}
        if not acknowledge_clock(engine_state, role, str(clock_id or ''), timezone.now()):
            return None
        locked.document = document
        locked.version += 1
        locked.save(update_fields=['document', 'version', 'updated_at'])
        return locked


def _ready_timed_out_since_ready_phase(events, role):
    """이번 레디 페이즈에서 ``role``이 레디 제한 시간 초과(무응답)로 처리되었는가."""
    for event in reversed(events or []):
        event_type = event.get('type')
        if event_type == 'no_response' and event.get('actor') == role:
            return not (event.get('payload') or {}).get('declared')
        if (
            event_type == 'phase_started'
            and (event.get('payload') or {}).get('phase') == 'ready'
        ):
            return False
    return False


def reconcile_automatic_session(session, *, both_players_disconnected=False, received_at=None):
    """Lazily settle an elapsed deadline on reconnect/read/command boundaries.

    ``received_at``은 명령이 서버에 도착한 시각이다. 주면 잠금을 기다린 시간과 상관없이
    그 시각을 기준으로 마감을 판정한다(마감 직전에 낸 레디가 무응답으로 처리되지 않도록).
    """
    if session.mode != LumenSimulatorSession.MODE_AUTOMATIC or (session.document or {}).get('preparation', {}).get('status') == 'editing':
        return session
    if not _automatic_document_needs_reconcile(
        session.document or {}, now=received_at or timezone.now(),
        both_players_disconnected=both_players_disconnected,
    ):
        return session
    try:
        with transaction.atomic():
            locked = LumenSimulatorSession.objects.select_for_update().get(
                id=session.id,
            )
            stored_document = locked.document or {}
            if _automatic_document_needs_upgrade(stored_document):
                document = copy.deepcopy(stored_document)
                upgraded = _upgrade_automatic_document(document)
            else:
                document = stored_document
                upgraded = False
            state = document.get('state') or {}
            clock = (state.get('engine') or {}).get('clock') or {}
            phase = state.get('phase')
            step = (state.get('engine') or {}).get('step')
            needs_auto_advance = (
                ((state.get('engine') or {}).get('settings') or {}).get(
                    'auto_advance_empty_phases', False,
                )
                and phase in {'lumen', 'recovery'}
                and step == 'phase_actions'
            )
            deadline = parse_datetime(str(clock.get('deadline') or ''))
            if deadline is not None:
                if timezone.is_naive(deadline):
                    deadline = timezone.make_aware(deadline)
            clock_due = bool(
                clock and not clock.get('paused')
                and not both_players_disconnected
                and deadline is not None
                and (received_at or timezone.now()) >= deadline
            )
            if not clock_due and not needs_auto_advance:
                if upgraded:
                    locked.document = document
                    locked.version += 1
                    locked.save(update_fields=[
                        'document', 'version', 'updated_at',
                    ])
                return locked
            engine = AutomaticGameEngine(
                state, _ruleset(locked),
                version=locked.version, now=timezone.now(),
                events=document.get('events') or [], seed=f'session:{locked.id}',
            )
            engine.sudden_death_by_players = sudden_death.players_set_up(document)
            reconciled = engine.reconcile_clock(
                both_disconnected=both_players_disconnected, at=received_at,
            ) if clock_due else False
            if needs_auto_advance and not engine.is_waiting:
                engine._continue()
            if not reconciled and not needs_auto_advance and not upgraded:
                return locked
            document['state'] = engine.state
            document['events'] = engine.events
            if document.get('tournament'):
                # 시간 초과로 턴이 넘어가도 운영자가 되돌릴 수 있게 턴 시작 상태를 남긴다.
                from .simulator_services import _archived_event_count
                from .tournament_judge import record_turn_snapshot

                record_turn_snapshot(document, engine.state, _archived_event_count(document) + len(engine.events))
            _compact_automatic_events(document)
            sudden_death.open_setup(locked, document, engine.ruleset)
            locked.document = document
            locked.version += 1
            locked.save(update_fields=['document', 'version', 'updated_at'])
            return locked
    except Exception as exc:
        return _fallback_to_manual(session.id, exc, '')


def _session_engine(session):
    return AutomaticGameEngine(
        (session.document or {}).get('state') or {}, _ruleset(session), version=session.version,
        now=timezone.now(), events=[], seed=f'session:{session.id}',
    )


def settle_automatic_session(session, *, advance=None):
    """읽기 경계에서 지난 마감을 정산하고, 그 결과 생긴 AI 차례·선택을 바로 진행한다.

    (세션, 바뀌었는지)를 돌려준다. 바뀌었으면 다른 좌석·관전자에게도 알려야 한다.
    ``advance``는 AI 진행 함수다. 웹소켓 경로는 백그라운드로 도는 ``ai_runner.kick_ai``를 넘긴다.
    """
    advance = advance or advance_ai_session
    was_automatic = session.mode == LumenSimulatorSession.MODE_AUTOMATIC
    version_before = session.version
    if ((session.document or {}).get('preparation') or {}).get('deadline'):
        from .preparation_timer import expire_preparation

        session = expire_preparation(session)
    session = reconcile_automatic_session(session, both_players_disconnected=False)
    if session.mode == LumenSimulatorSession.MODE_AUTOMATIC:
        session = advance(session)
    changed = (
        (was_automatic and session.mode != LumenSimulatorSession.MODE_AUTOMATIC)
        or session.version != version_before
    )
    return session, changed


def perform_settled_automatic_command(
    session, body, *, settled, advance=None, advance_on_success=True,
):
    """정산을 마친 세션에 사람 좌석의 명령을 실행하고 AI를 진행한다.

    ``settled``는 직전 ``reconcile_automatic_session``이 세션을 바꿨는지다. 시간 초과
    정산은 AI 차례나 선택(예: 상대 무응답 시 ``no_response_card``)을 만들 수 있는데,
    마감 직후 도착한 명령은 그 정산 때문에 거절되곤 한다. 거절되더라도 AI를 진행하고
    모두에게 알린다. 그러지 않으면 AI가 "선택 중"으로 멈춘 상태가 새로고침 전까지 남는다.

    ``advance``는 AI 진행 함수(기본 ``advance_ai_session``)다. ``advance_on_success=False``면
    명령이 성공했을 때 AI를 진행하지 않는다. 웹소켓 경로는 사람의 수를 먼저 보낸 뒤 AI를 깨운다.
    """
    advance = advance or advance_ai_session
    try:
        session = perform_automatic_command(session, body)
    except Exception:
        if settled:
            from .realtime import broadcast_simulator_session

            latest = LumenSimulatorSession.objects.get(pk=session.pk)
            broadcast_simulator_session(advance(latest))
        raise
    return advance(session) if advance_on_success else session


def automatic_observation(session, role, *, include_state=True, include_memory=False, include_card_changes=False):
    if session.mode != LumenSimulatorSession.MODE_AUTOMATIC:
        return None
    if (session.document or {}).get('preparation', {}).get('status') == 'editing' and not sudden_death.is_setup(session.document):
        return {'legal_actions': [], 'engine_status': 'preparing', 'version': session.version}
    engine = _session_engine(session)
    observation = engine.observe(role, include_state=include_state, include_memory=include_memory)
    observation['legal_actions'] = tutorial.offered_actions(
        session.document, role, observation['legal_actions'],
    )
    if include_card_changes:
        # 효과로 바뀐 속도·대미지·판정(대전 클라이언트가 카드 위에 표시). 상태에 붙이는 것은 호출한 쪽.
        from .play_card_changes import collect_card_changes

        observation['card_changes'] = collect_card_changes(engine)
    return observation


def _ai_decision_job(session, role, weights, profile):
    """Plain data for ``ai_compute.compute_decision`` (picklable for workers)."""
    return {
        'state': (session.document or {}).get('state') or {},
        'release_id': session.ruleset_release_id,
        'version': session.version,
        'now': timezone.now().isoformat(),
        'engine_seed': f'session:{session.id}',
        'role': role,
        'weights': weights,
        'profile': profile,
        'seed': f'session:{session.id}:version:{session.version}',
        'engine_eval': True,
        'difficulty': (session.document or {}).get('ai_difficulty'),
        # 상대의 버릇(ai_habits). 레디를 고를 때만 쓴다.
        'habits': ai_habits.known(session, role) if _awaiting_ready((session.document or {}).get('state') or {}, role) else None,
    }


def _ai_roles(session):
    return [
        side for side, controller in (
            ('p1', session.player1_controller),
            ('p2', session.player2_controller),
        )
        if controller == LumenSimulatorSession.CONTROLLER_AI
    ]


def ai_ready_wait(state, role, seconds, *, now=None):
    """Seconds the AI should still wait before its Ready, capped by the clock.

    ``seconds`` is the wanted thinking time. The AI never waits past half of
    the time left on the Ready clock, so a short timer still leaves the human
    most of it.
    """
    if seconds <= 0:
        return 0.0
    clock = ((state or {}).get('engine') or {}).get('clock') or {}
    deadline = clock.get('deadline')
    if deadline and not clock.get('paused'):
        parsed = parse_datetime(str(deadline))
        left = (parsed - (now or timezone.now())).total_seconds() if parsed else None
        if left is not None:
            seconds = min(seconds, max(0.0, left / 2))
    return max(0.0, seconds)


def _ready_think_seconds(session, state, role):
    """Wanted thinking time before an AI Ready (``LUMEN_AI_READY_DELAY``).

    A ``(low, high)`` range in seconds, drawn once per session, turn and seat.
    Without it the AI readied the instant the Ready phase opened, right after
    the opening hands were shown, which felt like it never looked.
    """
    configured = getattr(django_settings, 'LUMEN_AI_READY_DELAY', (2.0, 4.5))
    try:
        low, high = (float(value) for value in configured)
    except (TypeError, ValueError):
        low = high = float(configured or 0)
    if high <= 0:
        return 0.0
    rng = random.Random(f'ai-ready:{session.id}:{state.get("turn")}:{role}')
    return rng.uniform(max(0.0, low), max(low, high))


def _awaiting_ready(state, role):
    """이 좌석이 지금 레디할 카드를 골라야 하는지(``engine.legal_actions``가 레디를 내주는 조건)."""
    engine = state.get('engine') or {}
    readied = engine.get('ready_cards') or {}
    first = engine.get('forced_ready_first')
    return (
        state.get('phase') == 'ready' and engine.get('step') == 'ready_actions' and role not in readied
        and not engine.get('pending_decision') and not engine.get('rewind_request')
        and not (engine.get('clock') or {}).get('paused')
        and not (first in ('p1', 'p2') and first != role and first not in readied)
    )


def _awaiting_get(state, role):
    """이 좌석이 지금 겟할 카드를 골라야 하는지."""
    engine = state.get('engine') or {}
    return (
        state.get('phase') == 'get' and engine.get('step') == 'get_actions' and engine.get('current_actor') == role
        and not engine.get('pending_decision') and not engine.get('rewind_request')
        and not (engine.get('clock') or {}).get('paused')
    )


def _awaiting_discard(state, role):
    """이 좌석이 지금 패 한도를 넘겨 버릴 카드를 골라야 하는지."""
    engine = state.get('engine') or {}
    pending = engine.get('pending_decision') or {}
    return (
        pending.get('kind') == 'hand_limit_discard' and pending.get('owner') == role
        and not engine.get('rewind_request') and not (engine.get('clock') or {}).get('paused')
    )


def _computed_note(decision):
    """수읽기를 어디서 얼마나 했는지. 명령 id 끝에 붙여 두면 리플레이에서 볼 수 있다.

    브라우저 ``:client3224c4n21w2``, 서버 ``:server1830c3n18`` = 걸린 시간(ms), 붙여 본 상대 카드 수(c), 둬 본 배틀 수(n), 나눠 계산한 워커 수(w).
    """
    details = getattr(decision, 'details', None) or {}
    look = details.get('look') or {}
    if details.get('client_ms') is not None:
        note = f":client{details['client_ms']}"
    elif look.get('cols'):
        note = f":server{round(1000 * float(look.get('sec') or 0))}"
    else:
        return ''
    cols, cells, workers = (details.get(key) or look.get(key) or 0 for key in ('cols', 'cells', 'workers'))
    return note + (f'c{cols}' if cols else '') + (f'n{cells}' if cells else '') + (f'w{workers}' if workers > 1 else '')


def advance_ai_session(session, *, max_commands=100, on_command=None, think=False):
    """Advance every AI seat until the engine needs human input or finishes.

    ``on_command(session)`` runs after each AI command (the background runner
    broadcasts it so each AI move reaches the screens as it happens). When a
    human command lands while the AI is thinking, the AI's choice may be
    stale; it then re-reads the session and chooses again.

    ``think=True`` (the background runner) holds an AI Ready until it has
    "thought" for ``LUMEN_AI_READY_DELAY`` since it first saw that Ready, and
    may let the human player's browser compute a Ready, a Get or a hand-limit
    discard (``ai_client``).
    """
    stale_retries = 0
    ready_seen = {}
    # 이번 레디에 고른 카드. 생각하는 동안 사람이 먼저 레디해도 같은 카드를 낸다(동시에 고르는 레디라 달라질 까닭이 없다).
    ready_picks = {}
    # 아직 장면에 남기지 않은 AI 판단(play_thoughts). 한 수마다 알리지 않는 HTTP 경로에서는 돌려줄 세션에 모두 실어 보낸다.
    thoughts = []
    if session.mode != LumenSimulatorSession.MODE_AUTOMATIC or not _ai_roles(session) or (session.document or {}).get('preparation', {}).get('status') == 'editing':
        return session
    try:
        for _index in range(max_commands):
            session = LumenSimulatorSession.objects.select_related(
                'ai_policy',
            ).get(pk=session.pk)
            session.ai_thoughts = thoughts
            if session.mode != LumenSimulatorSession.MODE_AUTOMATIC:
                return session
            if sudden_death.is_setup(session.document):
                return session  # 플레이어가 서든 데스의 패·사이드 덱을 고르는 중이다.
            state = (session.document or {}).get('state') or {}
            if (state.get('engine') or {}).get('status') != 'running':
                return session
            decisions = []
            if tutorial.is_tutorial(session):
                # 튜토리얼 상대는 AI 정책 대신 각본 행동을 한다.
                for role in _ai_roles(session):
                    decision = tutorial.opponent_decision(session, role)
                    if decision:
                        decisions.append((role, decision))
            else:
                if not session.ai_policy_id:
                    raise RuntimeError('AI 좌석에 검증된 정책이 고정되어 있지 않습니다.')
                policy_payload = copy.deepcopy((session.document or {}).get('ai_policy') or {})
                weights = policy_payload.get('weights') or session.ai_policy.weights
                profile = (session.document or {}).get('ai_deck') or None
                # 대회처럼 좌석마다 다른 AI 덱이면 `ai_decks`에 좌석별 설정이 있다.
                seat_profiles = (session.document or {}).get('ai_decks') or {}
                from . import ai_client
                from .ai_compute import AIComputeStopping, choose_ai_decision

                for role in _ai_roles(session):
                    job = _ai_decision_job(session, role, weights, seat_profiles.get(role) or profile)
                    decision, ready_key, long = None, (state.get('turn'), role), False          # long: 여러 배틀을 미리 둬 보는 판단
                    if _awaiting_ready(state, role):
                        long = ai_client.looks_ahead(session.document)
                        ready_seen.setdefault(ready_key, time.monotonic())      # 계산하는 시간도 생각하는 시간에 든다.
                        decision = ready_picks.get(ready_key)
                        if decision is None and think:
                            decision = ai_client.ask(session, job, ai_ready_wait(state, role, ai_client.WAIT_SECONDS))
                    elif ai_client.looks_ahead(session.document):
                        kind = 'select_get_card' if _awaiting_get(state, role) else 'submit_decision' if _awaiting_discard(state, role) else ''
                        long = bool(kind)
                        if kind and think:
                            decision = ai_client.ask(session, job, ai_ready_wait(state, role, ai_client.WAIT_SECONDS), kind)
                    if decision is None:
                        # 무거운 계산(엔진 평가)은 작업 프로세스에서 한다(ai_compute).
                        try:
                            decision = choose_ai_decision(job, split=long)
                        except AIComputeStopping:
                            # 서버가 꺼지는 중이다. 자동 모드를 그대로 두면 다시 접속할 때 AI가 이어서 둔다.
                            return session
                    if decision:
                        if decision.action.get('type') == 'ready_card':
                            ready_picks[ready_key] = decision
                        decisions.append((role, decision))
            if not decisions:
                return session
            priority = state.get('priority_player')
            role, decision = sorted(
                decisions,
                key=lambda item: (item[1].score, item[0] == priority),
                reverse=True,
            )[0]
            if think and decision.action.get('type') == 'ready_card':
                started = ready_seen.setdefault((state.get('turn'), role), time.monotonic())
                wanted = _ready_think_seconds(session, state, role) - (time.monotonic() - started)
                wait = ai_ready_wait(state, role, wanted)
                if wait > 0:
                    time.sleep(wait)
                    continue  # 기다리는 동안 상태가 바뀌었을 수 있으니 다시 읽고 고른다.
            token = session.player1_token if role == 'p1' else session.player2_token
            client_ms = (getattr(decision, 'details', None) or {}).get('client_ms')
            try:
                session = perform_automatic_command(
                    session,
                    {
                        'command_id': f'ai:{session.id}:{session.version}:{role}{_computed_note(decision)}',
                        'expected_version': session.version,
                        'action_id': decision.action['action_id'],
                        'selections': decision.selections,
                        'seat': role,
                        'seat_token': token,
                    },
                    allow_ai=True,
                )
            except (StaleState, IllegalAction) as exc:
                # 생각하는 동안 사람 명령으로 상태가 바뀌었다: 다시 읽고 다시 고른다.
                if isinstance(exc, IllegalAction):
                    ready_picks.clear()
                    if client_ms is not None:
                        ai_client.reject(session.id)
                stale_retries += 1
                if stale_retries > 5:
                    return LumenSimulatorSession.objects.select_related('ai_policy').get(pk=session.pk)
                continue
            ready_picks.clear()
            if decision.action.get('type') == 'ready_card':
                details = getattr(decision, 'details', None) or {}
                ai_habits.note(session, role, state, details.get('usual') or (details.get('look') or {}).get('usual'))
            # 리플레이에 남길 선택지와 확률(play_thoughts). DB의 문서에는 넣지 않고 장면을 남기는 곳(play_records.capture)에만 건넨다.
            thought = play_thoughts.of_decision(decision, role, state.get('turn'))
            session.ai_thoughts = thoughts = [*thoughts, *([thought] if thought else [])]
            if on_command is not None:
                on_command(session)
                thoughts = []
    except AutomaticRuntimeFailure:
        # perform_automatic_command already rolled back, reported the fault,
        # and persisted the permanent manual fallback.
        return LumenSimulatorSession.objects.select_related(
            'ai_policy',
        ).get(pk=session.pk)
    except Exception as exc:
        return _fallback_to_manual(
            session.id, exc, f'ai-driver:{session.version}',
        )
    failure = RuntimeError(f'AI가 한 요청에서 {max_commands}개보다 많은 명령을 생성했습니다.')
    return _fallback_to_manual(session.id, failure, f'ai-limit:{session.version}')


def _redact_client_diagnostic_text(value, session, limit):
    text = str(value or '')[:limit]
    secrets_to_redact = {
        str(session.view_token or ''),
        str(session.player1_token or ''),
        str(session.player2_token or ''),
    }
    for secret in sorted(secrets_to_redact, key=len, reverse=True):
        if secret:
            text = text.replace(secret, '[REDACTED]')
    text = re.sub(
        r'(?i)(seat_token=)[^&\s#]+', r'\1[REDACTED]', text,
    )
    return text


def add_client_issue_report(
    session, role, diagnostic, *, user_agent='', user=None,
):
    """Persist a privacy-bounded browser failure, deduplicated per session."""
    if not isinstance(diagnostic, dict):
        raise ValueError('브라우저 오류 정보는 객체여야 합니다.')
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(
            pk=session.pk,
        )
        if (
            locked.mode != LumenSimulatorSession.MODE_AUTOMATIC
            and not locked.automation_failure
        ):
            raise ValueError('자동 모드에서 발생한 브라우저 오류만 자동 보고할 수 있습니다.')
        error_type = _redact_client_diagnostic_text(
            diagnostic.get('error_type') or 'ClientError', locked, 120,
        ) or 'ClientError'
        message = _redact_client_diagnostic_text(
            diagnostic.get('message') or '브라우저 자동 모드 오류',
            locked, 500,
        ) or '브라우저 자동 모드 오류'
        source = _redact_client_diagnostic_text(
            diagnostic.get('source'), locked, 1000,
        )
        stack = _redact_client_diagnostic_text(
            diagnostic.get('stack'), locked, CLIENT_ERROR_MAX_STACK,
        )
        context = _redact_client_diagnostic_text(
            diagnostic.get('context'), locked, 120,
        )
        safe_user_agent = _redact_client_diagnostic_text(
            user_agent, locked, 500,
        )
        try:
            line = max(0, min(10_000_000, int(diagnostic.get('line') or 0)))
            column = max(0, min(10_000_000, int(diagnostic.get('column') or 0)))
        except (TypeError, ValueError):
            raise ValueError('브라우저 오류 위치가 올바르지 않습니다.') from None
        fingerprint = _stable_hash({
            'error_type': error_type,
            'message': message,
            'source': source,
            'line': line,
            'column': column,
            'context': context,
        })
        now = timezone.now()
        recent = list(
            AutomaticIssueReport.objects.select_for_update().filter(
                session=locked,
                origin=AutomaticIssueReport.ORIGIN_CLIENT,
                created_at__gte=now - timedelta(
                    seconds=CLIENT_ERROR_DEDUP_SECONDS,
                ),
            ).order_by('-created_at', '-id')[:CLIENT_ERROR_MAX_DISTINCT_PER_WINDOW]
        )
        report = next((
            item for item in recent
            if (item.diagnostic or {}).get('fingerprint') == fingerprint
        ), None)
        if report is not None:
            stored = copy.deepcopy(report.diagnostic or {})
            stored['occurrences'] = int(stored.get('occurrences') or 1) + 1
            stored['last_seen_at'] = now.isoformat()
            stored['roles'] = sorted(set(stored.get('roles') or []) | {role})
            report.diagnostic = stored
            report.save(update_fields=['diagnostic', 'updated_at'])
            return report, False
        if len(recent) >= CLIENT_ERROR_MAX_DISTINCT_PER_WINDOW:
            report = recent[0]
            stored = copy.deepcopy(report.diagnostic or {})
            stored['occurrences'] = int(stored.get('occurrences') or 1) + 1
            stored['suppressed_distinct_errors'] = int(
                stored.get('suppressed_distinct_errors') or 0
            ) + 1
            stored['last_seen_at'] = now.isoformat()
            stored['roles'] = sorted(set(stored.get('roles') or []) | {role})
            report.diagnostic = stored
            report.save(update_fields=['diagnostic', 'updated_at'])
            return report, False
        document = locked.document or {}
        report = AutomaticIssueReport.objects.create(
            session=locked,
            ruleset_release_id=locked.ruleset_release_id,
            origin=AutomaticIssueReport.ORIGIN_CLIENT,
            error_type=error_type,
            summary=message,
            diagnostic={
                'kind': 'client_error',
                'fingerprint': fingerprint,
                'occurrences': 1,
                'first_seen_at': now.isoformat(),
                'last_seen_at': now.isoformat(),
                'roles': [role],
                'context': context,
                'source': source,
                'line': line,
                'column': column,
                'stack': stack,
                'user_agent': safe_user_agent,
                'session_version': locked.version,
                'mode': locked.mode,
                'state_hash': _stable_hash(document.get('state') or {}),
                'event_archive_hash': document.get('event_archive_hash') or '',
                'command_archive_hash': document.get('command_archive_hash') or '',
            },
        )
        return report, True


def add_issue_report(session, role, details, *, user=None, report_id=None):
    details = str(details or '').strip()
    if not details:
        raise ValueError('제보 내용을 입력해주세요.')
    if len(details) > 4000:
        raise ValueError('제보 내용은 4000자 이하여야 합니다.')
    with transaction.atomic():
        locked = LumenSimulatorSession.objects.select_for_update().get(
            pk=session.pk,
        )
        failure = locked.automation_failure or {}
        report = None
        requested_report_id = str(
            report_id or failure.get('report_id') or ''
        ).strip()
        if requested_report_id:
            try:
                report = AutomaticIssueReport.objects.filter(
                    public_id=requested_report_id, session=locked,
                ).first()
            except (ValidationError, ValueError):
                report = None
            if report is None:
                raise ValueError('이 세션에 연결된 제보 번호가 아닙니다.')
        if report is None:
            document = locked.document or {}
            report = AutomaticIssueReport.objects.create(
                session=locked,
                ruleset_release_id=locked.ruleset_release_id,
                origin=AutomaticIssueReport.ORIGIN_USER,
                error_type='',
                summary=details[:500],
                diagnostic={
                    'session_version': locked.version,
                    'mode': locked.mode,
                    'state_hash': _stable_hash(document.get('state') or {}),
                    'event_archive_hash': document.get('event_archive_hash') or '',
                    'command_archive_hash': document.get('command_archive_hash') or '',
                },
            )
        AutomaticIssueComment.objects.create(
            report=report,
            reporter=user if user and user.is_authenticated else None,
            role=role,
            body=details,
        )
        return report


def sanitize_automatic_state(
    serialized_state, observation, role=None, ruleset=None, *, copy_state=True,
):
    """Strip resolver internals and attach the role-specific public contract."""
    state = (
        copy.deepcopy(serialized_state or {})
        if copy_state else (serialized_state or {})
    )
    state.pop('random_seed', None)
    released_by_id = {
        str(card.get('id')): card
        for card in ((ruleset or {}).get('cards') or {}).values()
        if isinstance(card, dict) and card.get('id') is not None
    }
    released_by_code = {
        str(card.get('code') or code): card
        for code, card in ((ruleset or {}).get('cards') or {}).items()
        if isinstance(card, dict)
    }
    for player in (state.get('players') or {}).values():
        character_payload = player.get('character') or {}
        released_character = ((ruleset or {}).get('characters') or {}).get(
            str(character_payload.get('id') or '')
        )
        if released_character:
            character = SimpleNamespace(
                name=released_character.get('name') or '',
                datas=copy.deepcopy(released_character.get('datas') or {}),
            )
            character_payload['name'] = released_character.get('name')
            character_payload['hand_table'] = character_hand_table(character)
            hand_limit = hand_limit_for_hp(character, player.get('hp'))
            hand_limit_bonus = 0
            for card in ((player.get('zones') or {}).get('lumen') or []):
                if card.get('effects_negated'):
                    continue
                released_card = released_by_code.get(str(card.get('code') or '')) or {}
                definition = released_card.get('effect_definition') or {}
                hand_limit_bonus += int(definition.get('hand_limit_bonus') or 0)
            character_payload['hand_limit'] = (
                hand_limit + hand_limit_bonus if hand_limit is not None else None
            )
        passive_state = player.get('passive_state') or {}
        for key in list(passive_state):
            entry = passive_state.get(key) or {}
            if isinstance(entry, dict) and entry.get('visibility') == 'private' and entry.get('owner') != role:
                passive_state.pop(key, None)
        for cards in (player.get('zones') or {}).values():
            for card in cards:
                if card.get('hidden'):
                    for field_name in (
                        'instance_id', 'card_id', 'code', 'original_name', 'type', 'frame', 'damage',
                        'pos', 'special', 'text', 'detail_text', 'img', 'img_sm',
                    ):
                        card.pop(field_name, None)
                    continue
                released = released_by_id.get(str(card.get('card_id')))
                if released:
                    for field_name in (
                        'code', 'name', 'type', 'text', 'detail_text', 'frame', 'damage',
                        'pos', 'body', 'special', 'hit', 'guard', 'counter',
                        'g_top', 'g_mid', 'g_bot', 'ultimate', 'character_id',
                    ):
                        card[field_name] = copy.deepcopy(released.get(field_name))
    state['engine'] = copy.deepcopy(observation.get('engine_status') or {})
    return state
