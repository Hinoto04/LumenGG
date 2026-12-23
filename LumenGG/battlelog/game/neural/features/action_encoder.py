# 자동 생성 파일: LumenConAI/features/action_encoder.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Unified candidate-action expansion and encoding across all 5 phases.

Expands every legal action — including ``submit_decision`` (optional effects,
branches, card picks, amounts, effect ordering, hand guesses) — into concrete,
directly executable ``CandidateAction`` objects with uniform feature vectors for
Action-Conditioned Policy / Pointer networks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Any
import numpy as np

from battlelog.game.neural.lumen_bridge.fast_engine import SYSTEM_ACTION_TYPES
from .card_dsl_encoder import CARD_FEAT_DIM, CardCatalogEncoder

ACTION_VOCAB = (
    'ready_card',
    'select_get_card',
    'select_ultimate',
    'play_catch_card',
    'decline_catch',
    'play_combo_card',
    'play_combo_pair',
    'play_combo_sequence',
    'select_combo_first',
    'select_combo_followup',
    'cancel_combo_first',
    'end_combo',
    'pass_phase',
    'declare_no_response',
    'confirm_opening_review',
    'decision_accept',
    'decision_decline',
    'decision_branch',
    'decision_pick_empty',
    'decision_pick_card',
    'decision_pick_multi',
    'decision_amount',
    'decision_order',
    'decision_guess',
    'other',
)
NUM_ACTION_TYPES = len(ACTION_VOCAB)
ACTION_TYPE_TO_ID = {name: i for i, name in enumerate(ACTION_VOCAB)}

BASE_ACTION_META_DIM = 14
ACTION_META_DIM = 17   # 끝 세 칸은 콤보 어림(features/combo_feats.py). 예전 모델은 앞 14칸만 읽는다


@dataclass(frozen=True)
class CandidateAction:
    action: dict[str, Any]
    selections: dict[str, Any] = field(default_factory=dict)
    semantic_type: str = 'other'
    card_codes: tuple[str, ...] = ()
    label: str = ''
    meta: tuple[float, ...] = field(default_factory=lambda: (0.0,) * ACTION_META_DIM)


@dataclass
class EncodedCandidates:
    candidates: list[CandidateAction]
    action_type_ids: np.ndarray     # (A,) int32
    primary_card_ids: np.ndarray    # (A,) int32
    card_feats: np.ndarray          # (A, CARD_FEAT_DIM) float32
    action_meta: np.ndarray         # (A, ACTION_META_DIM) float32


def _visible_cards_by_id(observation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    players = (observation.get('state') or {}).get('players') or {}
    out: dict[str, dict[str, Any]] = {}
    for pside, player in players.items():
        for zname, cards in (player.get('zones') or {}).items():
            for card in cards or []:
                if isinstance(card, dict) and card.get('instance_id'):
                    entry = dict(card)
                    entry['_zone'] = zname
                    entry['_owner'] = pside
                    out[str(card['instance_id'])] = entry
    return out


def _action_cards(action: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    if isinstance(action.get('card'), dict):
        iid = str(action['card'].get('instance_id') or '')
        cards.append(lookup.get(iid) or action['card'])
    for item in action.get('cards') or []:
        if isinstance(item, dict):
            iid = str(item.get('instance_id') or '')
            cards.append(lookup.get(iid) or item)
    return cards


def _option_card(option: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    oid = str(option.get('id') or '')
    ciid = str(option.get('card_instance_id') or '')
    card = lookup.get(oid) or lookup.get(ciid)
    if card and not card.get('hidden'):
        return card
    code = option.get('code') or option.get('card_code')
    if code:
        return {'code': str(code), '_zone': str(option.get('zone') or '')}
    return None


def _meta_vec(
    *,
    num_cards: float = 0.0,
    is_accept: float = 0.0,
    is_decline: float = 0.0,
    is_empty: float = 0.0,
    opt_idx_norm: float = 0.0,
    amount_norm: float = 0.0,
    est_dmg_norm: float = 0.0,
    catch_opens_combo: float = 0.0,
    in_hand: float = 0.0,
    in_list: float = 0.0,
    in_side: float = 0.0,
    in_lumen: float = 0.0,
    is_face_up: float = 0.0,
    is_hidden_guess: float = 0.0,
) -> tuple[float, ...]:
    return (
        min(1.5, num_cards / 4.0),
        is_accept,
        is_decline,
        is_empty,
        opt_idx_norm,
        amount_norm,
        est_dmg_norm,
        catch_opens_combo,
        in_hand,
        in_list,
        in_side,
        in_lumen,
        is_face_up,
        is_hidden_guess,
        0.0, 0.0, 0.0,
    )


def _expand_submit_decision(
    action: dict[str, Any],
    observation: dict[str, Any],
    side: str,
    lookup: dict[str, dict[str, Any]],
    *,
    max_multi_subsets: int = 24,
) -> list[CandidateAction]:
    pend = observation.get('pending_decision') or (observation.get('state') or {}).get('pending_decision') or {}
    kind = str(pend.get('kind') or 'effect_choice')
    options = [o for o in (action.get('options') or []) if isinstance(o, dict) and o.get('id') is not None]
    minimum = max(0, int(action.get('minimum') or 0))
    maximum = max(minimum, int(action.get('maximum') or minimum))
    n_opts = len(options)

    out: list[CandidateAction] = []

    # 1. Optional accept/decline
    opt_ids = [str(o['id']) for o in options]
    if kind == 'optional_effect' or set(opt_ids) == {'accept', 'decline'}:
        for idx, opt in enumerate(options):
            oid = str(opt['id'])
            is_acc = 1.0 if oid == 'accept' else 0.0
            is_dec = 1.0 if oid == 'decline' else 0.0
            src_code = str((pend.get('source') or {}).get('card_code') or '')
            out.append(CandidateAction(
                action=action,
                selections={'selected': [oid]},
                semantic_type='decision_accept' if is_acc else 'decision_decline',
                card_codes=(src_code,) if src_code else (),
                label=str(opt.get('label') or oid),
                meta=_meta_vec(is_accept=is_acc, is_decline=is_dec, opt_idx_norm=idx / max(1, n_opts - 1)),
            ))
        return out

    # 2. Numeric amount selection
    if kind == 'effect_amount' and options:
        nums = sorted(options, key=lambda o: float(o['id']))
        lo, hi = float(nums[0]['id']), float(nums[-1]['id'])
        span = max(1.0, hi - lo)
        # Keep all if <= 8, otherwise evenly spaced including endpoints
        picked = nums if len(nums) <= 8 else [nums[int(round(i * (len(nums) - 1) / 7))] for i in range(8)]
        seen = set()
        for idx, opt in enumerate(picked):
            oid = str(opt['id'])
            if oid in seen:
                continue
            seen.add(oid)
            v = float(oid)
            out.append(CandidateAction(
                action=action,
                selections={'selected': [oid]},
                semantic_type='decision_amount',
                card_codes=(str((pend.get('source') or {}).get('card_code') or ''),)
                if (pend.get('source') or {}).get('card_code') else (),
                label=f'amount={oid}',
                meta=_meta_vec(amount_norm=(v - lo) / span, opt_idx_norm=idx / max(1, len(picked) - 1)),
            ))
        return out

    # 3. Single-choice decisions (branch, order, guess, or max == 1)
    if minimum == 0:
        out.append(CandidateAction(
            action=action,
            selections={'selected': []},
            semantic_type='decision_pick_empty',
            card_codes=(),
            label='select_none',
            meta=_meta_vec(is_empty=1.0),
        ))

    if maximum <= 1 or kind in ('effect_branch', 'effect_order', 'hand_guess_card', 'hand_guess_parity'):
        sem = {
            'effect_branch': 'decision_branch',
            'effect_order': 'decision_order',
            'hand_guess_card': 'decision_guess',
            'hand_guess_parity': 'decision_guess',
        }.get(kind, 'decision_pick_card')
        for idx, opt in enumerate(options):
            oid = str(opt['id'])
            card = _option_card(opt, lookup)
            code = str((card or {}).get('code') or '')
            zone = str((card or {}).get('_zone') or '')
            is_hidden = 1.0 if ('hidden' in oid and not code) else 0.0
            out.append(CandidateAction(
                action=action,
                selections={'selected': [oid]},
                semantic_type=sem,
                card_codes=(code,) if code else (),
                label=str(opt.get('label') or code or oid),
                meta=_meta_vec(
                    num_cards=1.0 if code else 0.0,
                    opt_idx_norm=idx / max(1, n_opts - 1),
                    in_hand=1.0 if zone == 'hand' else 0.0,
                    in_list=1.0 if zone == 'list' else 0.0,
                    in_side=1.0 if zone == 'side' else 0.0,
                    in_lumen=1.0 if zone == 'lumen' else 0.0,
                    is_face_up=1.0 if (card or {}).get('face_up') else 0.0,
                    is_hidden_guess=is_hidden,
                ),
            ))
        return out

    # 4. Multi-card selection (minimum <= k <= maximum, maximum >= 2)
    # Generate compact, high-coverage subset candidates (max-count, min-count, and distinct k-subsets)
    subset_ids: list[tuple[str, ...]] = []
    seen_subsets: set[tuple[str, ...]] = set()

    def add_subset(s: tuple[str, ...]) -> None:
        if len(s) < minimum or len(s) > maximum:
            return
        if s not in seen_subsets and len(subset_ids) < max_multi_subsets:
            seen_subsets.add(s)
            subset_ids.append(s)

    # Always include picking maximum (e.g., Finf 4 parts, Muyoung max tokens) and minimum
    if maximum <= n_opts:
        add_subset(tuple(opt_ids[:maximum]))
        add_subset(tuple(opt_ids[-maximum:]))
    if minimum >= 1 and minimum <= n_opts:
        add_subset(tuple(opt_ids[:minimum]))
        add_subset(tuple(opt_ids[-minimum:]))

    # Add combinations for manageable sizes
    for k in range(max(1, minimum), min(maximum, n_opts) + 1):
        for comb in combinations(opt_ids, k):
            add_subset(comb)
            if len(subset_ids) >= max_multi_subsets:
                break
        if len(subset_ids) >= max_multi_subsets:
            break

    opt_by_id = {str(o['id']): o for o in options}
    for idx, comb in enumerate(subset_ids):
        codes = []
        zones = set()
        for oid in comb:
            c = _option_card(opt_by_id[oid], lookup)
            if c and c.get('code'):
                codes.append(str(c['code']))
                zones.add(str(c.get('_zone') or ''))
        out.append(CandidateAction(
            action=action,
            selections={'selected': list(comb)},
            semantic_type='decision_pick_multi' if len(comb) > 1 else 'decision_pick_card',
            card_codes=tuple(codes),
            label=f'pick({len(comb)})',
            meta=_meta_vec(
                num_cards=float(len(comb)),
                opt_idx_norm=idx / max(1, len(subset_ids) - 1),
                in_hand=1.0 if 'hand' in zones else 0.0,
                in_list=1.0 if 'list' in zones else 0.0,
                in_side=1.0 if 'side' in zones else 0.0,
                in_lumen=1.0 if 'lumen' in zones else 0.0,
            ),
        ))
    return out


def expand_legal_candidates(
    observation: dict[str, Any],
    side: str,
    *,
    max_multi_subsets: int = 24,
) -> list[CandidateAction]:
    """Expand all meaningful legal actions in ``observation`` into concrete executable candidates."""
    legal = [
        a for a in (observation.get('legal_actions') or [])
        if isinstance(a, dict) and a.get('type') not in SYSTEM_ACTION_TYPES
    ]
    lookup = _visible_cards_by_id(observation)
    me_hand = ((((observation.get('state') or {}).get('players') or {}).get(side) or {}).get('zones') or {}).get('hand') or []
    other_attacks = sum(1 for c in me_hand if isinstance(c, dict) and '공격' in str(c.get('type') or ''))

    candidates: list[CandidateAction] = []
    for action in legal:
        atype = str(action.get('type') or 'other')
        if atype == 'submit_decision':
            candidates.extend(
                _expand_submit_decision(action, observation, side, lookup, max_multi_subsets=max_multi_subsets)
            )
            continue

        cards = _action_cards(action, lookup)
        codes = tuple(str(c.get('code') or '') for c in cards if c.get('code'))
        zones = {str(c.get('_zone') or '') for c in cards}
        total_dmg = sum(float(c.get('damage') or 0) for c in cards if isinstance(c.get('damage'), (int, float)))
        is_face_up = 1.0 if any(c.get('face_up') for c in cards) else 0.0
        catch_combo = 0.0
        if atype == 'play_catch_card' and cards:
            if str(cards[0].get('hit') or '') == '콤보' and other_attacks >= 2:
                catch_combo = 1.0

        sem = atype if atype in ACTION_TYPE_TO_ID else 'other'
        candidates.append(CandidateAction(
            action=action,
            selections={},
            semantic_type=sem,
            card_codes=codes,
            label=f'{atype}:{"+".join(codes)}' if codes else atype,
            meta=_meta_vec(
                num_cards=float(len(cards)),
                est_dmg_norm=min(2.5, total_dmg / 1000.0),
                catch_opens_combo=catch_combo,
                in_hand=1.0 if 'hand' in zones else 0.0,
                in_list=1.0 if 'list' in zones else 0.0,
                in_side=1.0 if 'side' in zones else 0.0,
                in_lumen=1.0 if 'lumen' in zones else 0.0,
                is_face_up=is_face_up,
            ),
        ))
    return candidates


def encode_candidates(
    candidates: list[CandidateAction],
    catalog: CardCatalogEncoder,
) -> EncodedCandidates:
    """Encode expanded ``CandidateAction`` objects into dense numpy arrays."""
    n = len(candidates)
    type_ids = np.zeros((n,), dtype=np.int32)
    primary_ids = np.zeros((n,), dtype=np.int32)
    card_feats = np.zeros((n, CARD_FEAT_DIM), dtype=np.float32)
    meta = np.zeros((n, ACTION_META_DIM), dtype=np.float32)

    for i, cand in enumerate(candidates):
        type_ids[i] = ACTION_TYPE_TO_ID.get(cand.semantic_type, ACTION_TYPE_TO_ID['other'])
        meta[i, :len(cand.meta)] = np.asarray(cand.meta, dtype=np.float32)
        if cand.card_codes:
            cids, cvecs = [], []
            for code in cand.card_codes:
                cid, vec = catalog.encode_code(code)
                cids.append(cid)
                cvecs.append(vec)
            primary_ids[i] = cids[0]
            card_feats[i] = np.mean(cvecs, axis=0)

    return EncodedCandidates(
        candidates=candidates,
        action_type_ids=type_ids,
        primary_card_ids=primary_ids,
        card_feats=card_feats,
        action_meta=meta,
    )
