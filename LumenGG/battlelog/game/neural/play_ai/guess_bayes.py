# 자동 생성 파일: LumenConAI/play_ai/guess_bayes.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Zero-cheating Bayesian probability engine for hand_guess_card & hand_guess_parity."""

from __future__ import annotations

from typing import Any


def _visible_rival_hand(observation: dict[str, Any], side: str) -> list[dict[str, Any]]:
    rival = 'p2' if side == 'p1' else 'p1'
    zones = (((observation.get('state') or {}).get('players') or {}).get(rival) or {}).get('zones') or {}
    return [c for c in (zones.get('hand') or []) if isinstance(c, dict)]


def _remembered_hidden_pool(observation: dict[str, Any], side: str) -> list[dict[str, Any]]:
    """Cards in rival's hand that are remembered legally via memory.rival_hand minus revealed ones."""
    mem = (observation.get('memory') or {}).get('rival_hand') or []
    raw_hand = _visible_rival_hand(observation, side)
    revealed_ids = {
        str(c.get('instance_id'))
        for c in raw_hand
        if c.get('instance_id') and not c.get('hidden') and c.get('code')
    }
    return [
        c for c in mem
        if isinstance(c, dict) and str(c.get('instance_id') or '') not in revealed_ids
    ]


def _card_matches_category(card: dict[str, Any], category: str) -> bool:
    ctype = str(card.get('type') or '')
    frame = card.get('frame')
    if category == 'attack':
        return '공격' in ctype
    if category == 'defense':
        return '수비' in ctype
    if category in ('odd', 'even'):
        if '공격' not in ctype or frame is None or isinstance(frame, bool):
            return False
        try:
            fi = int(float(frame))
        except (TypeError, ValueError):
            return False
        return (fi % 2 == 1) if category == 'odd' else (fi % 2 == 0)
    return False


def solve_hand_guess(
    observation: dict[str, Any],
    side: str,
    action: dict[str, Any],
) -> dict[str, Any] | None:
    """Compute optimal legal Bayesian selection for ``hand_guess_card`` or ``hand_guess_parity``."""
    pend = observation.get('pending_decision') or (observation.get('state') or {}).get('pending_decision') or {}
    kind = str(pend.get('kind') or '')
    options = [o for o in (action.get('options') or []) if isinstance(o, dict) and o.get('id') is not None]
    if not options:
        return None

    raw_hand = _visible_rival_hand(observation, side)
    revealed_by_id = {
        str(c.get('instance_id')): c
        for c in raw_hand
        if c.get('instance_id') and not c.get('hidden') and c.get('code')
    }

    if kind == 'hand_guess_card':
        cats = [str(c) for c in (pend.get('guess_categories') or ['odd', 'even'])]
        # Prefer a revealed card that actually satisfies at least one guessable category (100% hit!)
        for opt in options:
            oid = str(opt['id'])
            card = revealed_by_id.get(oid) or revealed_by_id.get(str(opt.get('card_instance_id') or ''))
            if card and any(_card_matches_category(card, cat) for cat in cats):
                return {'selected': [oid]}
        # Otherwise avoid revealed cards that CANNOT match (e.g., revealed defense in odd/even guess)
        for opt in options:
            oid = str(opt['id'])
            card = revealed_by_id.get(oid) or revealed_by_id.get(str(opt.get('card_instance_id') or ''))
            if card is None:
                return {'selected': [oid]}
        return {'selected': [str(options[0]['id'])]}

    if kind == 'hand_guess_parity':
        opt_ids = [str(o['id']) for o in options]
        target_id = str(pend.get('guess_card_instance_id') or '')
        if target_id and target_id in revealed_by_id:
            card = revealed_by_id[target_id]
            for cat in opt_ids:
                if _card_matches_category(card, cat):
                    return {'selected': [cat]}

        # Hidden target: Bayesian posterior over remembered hidden rival hand
        pool = _remembered_hidden_pool(observation, side)
        if not pool:
            pool = list((observation.get('memory') or {}).get('rival_hand') or [])
        if pool:
            best_cat = max(
                opt_ids,
                key=lambda cat: sum(1 for c in pool if _card_matches_category(c, cat)),
            )
            return {'selected': [best_cat]}

        # Uninformed prior fallback: attack > odd > even > defense
        for pref in ('attack', 'odd', 'even', 'defense'):
            if pref in opt_ids:
                return {'selected': [pref]}
        return {'selected': [opt_ids[0]]}

    return None


def expected_parity_hit_prob(observation: dict[str, Any], side: str, categories: tuple[str, ...] = ('odd', 'even')) -> float:
    """Estimate hit probability of an upcoming hand guess using legal public+memory info."""
    raw_hand = _visible_rival_hand(observation, side)
    for c in raw_hand:
        if not c.get('hidden') and c.get('code'):
            if any(_card_matches_category(c, cat) for cat in categories):
                return 1.0
    pool = _remembered_hidden_pool(observation, side)
    if not pool:
        return 0.38 if 'odd' in categories else 0.65
    best = max(sum(1 for c in pool if _card_matches_category(c, cat)) for cat in categories)
    return best / max(1, len(pool))
