# 자동 생성 파일: LumenConAI/features/__init__.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Card DSL, game state, and candidate action encoders for LumenConAI."""

from .card_dsl_encoder import CARD_FEAT_DIM, CardCatalogEncoder, extract_card_features
from .state_encoder import (
    CARD_FLAG_DIM,
    GLOBAL_FEAT_DIM,
    MAX_STATE_CARDS,
    NUM_CARD_ZONES,
    POOLED_STATE_DIM,
    EncodedState,
    encode_state,
)
from .action_encoder import (
    ACTION_META_DIM,
    ACTION_TYPE_TO_ID,
    ACTION_VOCAB,
    BASE_ACTION_META_DIM,
    NUM_ACTION_TYPES,
    CandidateAction,
    EncodedCandidates,
    encode_candidates,
    expand_legal_candidates,
)

__all__ = [
    'ACTION_META_DIM',
    'ACTION_TYPE_TO_ID',
    'ACTION_VOCAB',
    'BASE_ACTION_META_DIM',
    'CARD_FEAT_DIM',
    'CARD_FLAG_DIM',
    'GLOBAL_FEAT_DIM',
    'MAX_STATE_CARDS',
    'NUM_ACTION_TYPES',
    'NUM_CARD_ZONES',
    'POOLED_STATE_DIM',
    'CandidateAction',
    'CardCatalogEncoder',
    'EncodedCandidates',
    'EncodedState',
    'encode_candidates',
    'encode_state',
    'expand_legal_candidates',
    'extract_card_features',
]
