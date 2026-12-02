"""AI 대전 묶음(bundle): DB 없이 다른 기계에서 AI 대 AI 대전을 돌리기 위한 JSON 한 파일.

규칙 릴리스, 활성 AI 정책 가중치, 좌석별 AI 덱 프로필, 덱 조합별 시작 상태를 담는다.
선택 항목 ``ready_eval``(좌석별 레디 평가, ``ai_audit.run_audit_game``)로 평가 방식을 비교할 수 있다.
이 PC에서 ``export_ai_bundle``로 만들고, 작업자 기계에서는 ``audit_simulator_ai --bundle``로 읽는다.
"""

import json
from pathlib import Path

BUNDLE_FORMAT = 1


def start_state(deck1, deck2, release):
    """두 덱을 AI 기본 배치로 등록해 바로 시작한 상태(DB에 쓰지 않음)."""
    from deck.validation import snapshot_deck, validate

    from .automatic_services import initialize_automatic_document
    from .preparation import create_preparation
    from .preparation_services import state_from_preparation

    regulation = deck1.regulation_version or deck2.regulation_version
    registrations = {'p1': snapshot_deck(deck1, regulation), 'p2': snapshot_deck(deck2, regulation)}
    for snapshot in registrations.values():
        report = validate(snapshot)
        if not report['is_valid']:
            raise ValueError('; '.join(i['message'] for i in report['issues'] if i['severity'] == 'error'))
    preparation = create_preparation(registrations, ai_sides=['p1', 'p2'])
    state = state_from_preparation(preparation, {'p1': deck1.character.name, 'p2': deck2.character.name})
    return initialize_automatic_document(state, release, seed=f'audit:{deck1.id}:{deck2.id}')['state']


def parse_pairs(raw_pairs, deck_ids):
    """``['9:10', '9:all']`` → ``[(9, 10), ...]``. ``all``은 첫 덱을 뺀 모든 덱."""
    pairs = []
    for raw in raw_pairs:
        first, _sep, second = str(raw).partition(':')
        first = int(first)
        seconds = [key for key in sorted(deck_ids) if key != first] if second == 'all' else [int(second)]
        pairs += [(first, key) for key in seconds]
    return list(dict.fromkeys(pairs))


def build_bundle(raw_pairs, *, ai_decks=None, log=None):
    """DB에서 묶음을 만든다. ``ai_decks``: ``{'p1': AI 덱 프로필 id, ...}``. 시작할 수 없는 조합은 건너뛴다."""
    from deck.models import Deck

    from .automatic_services import _cached_ruleset, active_ai_policy, automatic_mode_release
    from .models import SimulatorAIDeck

    release = automatic_mode_release()
    policy = active_ai_policy()
    if not release or not policy:
        raise ValueError('활성 규칙 릴리스와 AI 정책이 필요합니다.')
    profiles = {}
    for side, ai_deck_id in (ai_decks or {}).items():
        if ai_deck_id:
            profiles[side] = SimulatorAIDeck.objects.get(id=ai_deck_id).payload()
    decks = {deck.id: deck for deck in Deck.objects.select_related('character').filter(deleted=False)}
    pairs = {}
    for deck1, deck2 in parse_pairs(raw_pairs, decks):
        label = f'{deck1}:{deck2}'
        try:
            state = start_state(decks[deck1], decks[deck2], release)
        except (KeyError, ValueError) as exc:
            if log:
                log(f'{label} 건너뜀: {exc}')
            continue
        pairs[label] = {
            'names': [decks[deck1].character.name, decks[deck2].character.name],
            'state': state,
        }
    return {
        'format': BUNDLE_FORMAT,
        'release': {'id': release.id, 'version': release.version, 'content_hash': release.content_hash},
        'ruleset': dict(_cached_ruleset(release.id)),
        'weights': policy.weights,
        'profiles': profiles,
        'pairs': pairs,
    }


def write_bundle(bundle, path):
    Path(path).write_text(json.dumps(bundle, ensure_ascii=False), encoding='utf-8')


def read_bundle(path):
    bundle = json.loads(Path(path).read_text(encoding='utf-8'))
    if bundle.get('format') != BUNDLE_FORMAT:
        raise ValueError(f'묶음 형식이 다릅니다: {bundle.get("format")} (필요: {BUNDLE_FORMAT}). 다시 내보내세요.')
    return bundle


def bundle_ruleset(bundle):
    """엔진이 읽기 전용으로 쓰는 규칙(운영과 같은 ``ImmutableRulesetSnapshot``)."""
    from .automatic_services import ImmutableRulesetSnapshot

    return ImmutableRulesetSnapshot(bundle['ruleset'])
