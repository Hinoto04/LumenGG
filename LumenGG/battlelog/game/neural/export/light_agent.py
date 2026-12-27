# 자동 생성 파일: LumenConAI/export/light_agent.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""Pure-NumPy standalone LumenNet and LightweightLumenAgent (ZERO PyTorch dependency).

Designed for ultra-compact deployment (~1.3 MB FP16 weights) into LumenGG server
processes or browser Pyodide/WebAssembly runtimes without requiring PyTorch.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import random
from typing import Any

import numpy as np

from battlelog.game.neural.features import (
    MAX_STATE_CARDS,
    NUM_ACTION_TYPES,
    CardCatalogEncoder,
    encode_candidates,
    encode_state,
    expand_legal_candidates,
)
from battlelog.game.neural.features.combo_feats import ComboView
from battlelog.game.neural.features.state_encoder import STATE_FEAT_SLICE
from battlelog.game.neural.lumen_bridge.fast_engine import AgentDecision
from battlelog.game.neural.play_ai import reserve
from battlelog.game.neural.play_ai.guess_bayes import solve_hand_guess
from battlelog.game.neural.play_ai.ready_lookahead import (
    GET_TYPES, HAND_LIMIT, SKIP_FLAGS, discard_values, effect_values, foreseen_mix, fp_lead, get_values, guard_scores, guarded_mix, habit_distribution, look_rows,
    look_scores, own_habit, plan_values, ready_table, rival_distribution, rival_pool, seat_distribution,
)
from battlelog.game.neural.play_ai.ready_solver import ReadySolver
from battlelog.game.neural.play_ai.rival_mind import opened_before, reread
from battlelog.game.neural.play_ai.tactical_search import (
    COMBO_ACTION_TYPES,
    choose_catch_via_value,
    choose_lookahead_via_value,
    search_combo_tree,
)

_INV_SQRT2 = 1.0 / math.sqrt(2.0)

# 정책만 쓰는 레디에서 확률로 뽑을 때, 이보다 낮은 선택지는 빼고 남은 것끼리 다시 나눈다.
READY_SAMPLE_MIN_PROB = 0.05
# 뽑기 온도. 1이면 정책 확률 그대로, 낮을수록 1순위에 몰린다(확률을 1/온도 제곱한 뒤 다시 나눔).
READY_SAMPLE_TEMPERATURE = 0.3  # 2026-12-16 gen21 정책 레디 132판: 1순위만 0.591, 온도 0.3 0.659, 0.5 0.614, 1.0 0.515


def sample_policy_index(
    probs: np.ndarray, key: str, min_prob: float | None = None, temperature: float | None = None,
) -> int:
    """``probs``에서 한 칸을 뽑는다. 온도를 적용한 뒤 ``min_prob`` 미만은 빼고(1순위는 늘 남김), ``key``로 시드를 정한다."""
    min_prob = READY_SAMPLE_MIN_PROB if min_prob is None else min_prob
    temperature = READY_SAMPLE_TEMPERATURE if temperature is None else temperature
    p = np.asarray(probs, dtype=np.float64)
    if temperature != 1.0:
        p = np.power(np.clip(p, 1e-12, None), 1.0 / max(temperature, 1e-3))
        p = p / p.sum()
    best = int(np.argmax(p))
    keep = [i for i in range(len(p)) if p[i] >= min_prob or i == best]
    if len(keep) == 1:
        return best
    digest = hashlib.sha256(key.encode('utf-8')).hexdigest()
    rng = random.Random(int(digest[:16], 16))
    return rng.choices(keep, weights=[float(p[i]) for i in keep], k=1)[0]


def _gelu(x: np.ndarray) -> np.ndarray:
    """Exact Gaussian Error Linear Unit matching torch.nn.GELU(approximate='none')."""
    # Vectorized erf via math.erf or Abramowitz-Stegun (max err < 1.5e-7, super fast in pure NumPy)
    a = x * _INV_SQRT2
    sign = np.sign(a)
    abs_a = np.abs(a)
    t = 1.0 / (1.0 + 0.3275911 * abs_a)
    poly = t * (
        0.254829592
        + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429)))
    )
    erf_a = sign * (1.0 - poly * np.exp(-abs_a * abs_a))
    return 0.5 * x * (1.0 + erf_a)


def _layernorm(x: np.ndarray, w: np.ndarray, b: np.ndarray, eps: float = 1e-5) -> np.ndarray:
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    return ((x - mean) / np.sqrt(var + eps)) * w + b


def _linear(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    return x @ w.T + b


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    m = np.max(x, axis=axis, keepdims=True)
    e = np.exp(x - m)
    return e / np.maximum(1e-12, np.sum(e, axis=axis, keepdims=True))


def _mha(
    q: np.ndarray,
    k: np.ndarray,
    v: np.ndarray,
    *,
    in_proj_w: np.ndarray,
    in_proj_b: np.ndarray,
    out_proj_w: np.ndarray,
    out_proj_b: np.ndarray,
    nhead: int,
    key_padding_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Exact pure-NumPy MultiheadAttention matching torch.nn.MultiheadAttention (batch_first=True)."""
    B, Tq, D = q.shape
    Tk = k.shape[1]
    hd = D // nhead

    wq, wk, wv = in_proj_w[:D], in_proj_w[D : 2 * D], in_proj_w[2 * D :]
    bq, bk, bv = in_proj_b[:D], in_proj_b[D : 2 * D], in_proj_b[2 * D :]

    Q = _linear(q, wq, bq).reshape(B, Tq, nhead, hd).transpose(0, 2, 1, 3)  # (B, H, Tq, hd)
    K = _linear(k, wk, bk).reshape(B, Tk, nhead, hd).transpose(0, 2, 1, 3)  # (B, H, Tk, hd)
    V = _linear(v, wv, bv).reshape(B, Tk, nhead, hd).transpose(0, 2, 1, 3)  # (B, H, Tk, hd)

    scores = np.matmul(Q, K.transpose(0, 1, 3, 2)) * (hd ** -0.5)  # (B, H, Tq, Tk)
    if key_padding_mask is not None:
        # key_padding_mask: (B, Tk) bool where True = masked/ignored
        scores = np.where(key_padding_mask[:, None, None, :], -1e9, scores)

    attn = _softmax(scores, axis=-1)
    out = np.matmul(attn, V)  # (B, H, Tq, hd)
    out = out.transpose(0, 2, 1, 3).reshape(B, Tq, D)
    return _linear(out, out_proj_w, out_proj_b)


class NumpyLumenNet:
    """Exact pure-NumPy runtime for exported LumenNet FP16/FP32 weights."""

    def __init__(self, cfg: dict[str, Any], weights: dict[str, np.ndarray]) -> None:
        self.cfg = cfg
        # Upcast FP16 weights once to FP32 in RAM for fast, exact CPU BLAS matmuls
        self.w: dict[str, np.ndarray] = {
            k: np.asarray(v, dtype=np.float32) for k, v in weights.items()
        }
        self.d_model = int(cfg['d_model'])
        self.nhead = int(cfg['nhead'])
        self.num_layers = int(cfg['num_layers'])
        self.num_cards = int(cfg['num_cards'])
        self.num_chars = int(cfg['num_chars'])
        # 버전 3 입력(이력·콤보 어림). 예전 모델의 설정에는 없어 그때의 크기로 읽고, 배우지 않은 칸은 버린다.
        self.num_zones = int(cfg.get('num_zones') or 14)
        self.card_flag_dim = int(cfg.get('card_flag_dim') or 4)
        self.global_feat_dim = int(cfg['global_feat_dim'])
        self.action_meta_dim = int(cfg['action_meta_dim'])
        self.static_card_feats = bool(cfg.get('static_card_feats'))
        self.full_hand = bool(cfg.get('full_hand'))
        self.sees_skips = bool(cfg.get('sees_skips'))       # 평가 신경망: 배틀 뒤에 누가 겟을 건너뛰는지도 배웠다

        # Precompute Opponent Ready key projections once
        all_card_in = np.concatenate(
            [self.w['card_feat_table'], self.w['card_id_emb.weight']], axis=-1
        )
        self._opp_all_keys = _linear(
            all_card_in, self.w['opp_key_proj.weight'], self.w['opp_key_proj.bias']
        )  # (num_cards, D)

    @classmethod
    def load(cls, export_dir: str | Path) -> tuple[NumpyLumenNet, CardCatalogEncoder, dict[str, Any]]:
        root = Path(export_dir)
        meta = json.loads((root / 'config.json').read_text(encoding='utf-8'))
        npz = np.load(root / 'weights_fp16.npz')
        weights = {k: npz[k] for k in npz.files}
        if int((meta.get('extra') or {}).get('feature_version') or 1) < 2:
            # 버전 1 모델은 상태 칸이 늘 0인 채로 배웠다. 배우지 않은 가중치가 섞이지 않게 0으로 둔다(play_ai.model과 같다).
            for key in ('cls_proj.0.weight', 'value_global_skip.weight'):
                weights[key] = weights[key].copy()
                weights[key][:, STATE_FEAT_SLICE] = 0.0
        model = cls(meta['model_config'], weights)
        catalog = CardCatalogEncoder.load(root / 'catalog.npz')
        return model, catalog, meta

    @classmethod
    def load_helper(cls, export_dir: str | Path, name: str) -> NumpyLumenNet | None:
        """레디 수읽기가 쓰는 보조 신경망(``critic`` 승률 평가, ``rival`` 사람 모방 정책). 모델 폴더에 없으면 ``None``."""
        root = Path(export_dir)
        path = root / f'{name}_fp16.npz'
        if not path.is_file():
            return None
        npz = np.load(path)
        return cls(json.loads((root / 'config.json').read_text(encoding='utf-8'))[f'{name}_config'], {k: npz[k] for k in npz.files})

    def encode_board(
        self,
        global_feats: np.ndarray,
        me_char_idx: np.ndarray,
        rival_char_idx: np.ndarray,
        card_ids: np.ndarray,
        card_zones: np.ndarray,
        card_flags: np.ndarray,
        card_mask: np.ndarray,
        *,
        dynamic_card_feats: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        w = self.w
        B, L = card_ids.shape
        global_feats = global_feats[..., :self.global_feat_dim]
        card_flags = card_flags[..., :self.card_flag_dim]
        card_mask = card_mask.astype(np.bool_) & (card_zones < self.num_zones)
        if self.static_card_feats:
            dynamic_card_feats = None

        me_c = w['char_emb.weight'][np.clip(me_char_idx, 0, self.num_chars - 1)]
        rv_c = w['char_emb.weight'][np.clip(rival_char_idx, 0, self.num_chars - 1)]
        cls_in = np.concatenate([global_feats, me_c, rv_c], axis=-1)
        x = _linear(cls_in, w['cls_proj.0.weight'], w['cls_proj.0.bias'])
        x = _layernorm(x, w['cls_proj.1.weight'], w['cls_proj.1.bias'])
        x = _gelu(x)
        x = _linear(x, w['cls_proj.4.weight'], w['cls_proj.4.bias'])
        cls_tok = _layernorm(x, w['cls_proj.5.weight'], w['cls_proj.5.bias'])[:, None, :]  # (B, 1, D)

        cids = np.clip(card_ids, 0, self.num_cards - 1)
        c_dsl = dynamic_card_feats if dynamic_card_feats is not None else w['card_feat_table'][cids]
        c_id = w['card_id_emb.weight'][cids]
        z_safe = np.where(card_zones >= 0, np.clip(card_zones, 0, self.num_zones - 1), self.num_zones)
        c_zone = w['zone_emb.weight'][z_safe]
        c_in = np.concatenate([c_dsl, c_id, c_zone, card_flags], axis=-1)

        cx = _linear(c_in, w['card_proj.0.weight'], w['card_proj.0.bias'])
        cx = _layernorm(cx, w['card_proj.1.weight'], w['card_proj.1.bias'])
        cx = _gelu(cx)
        cx = _linear(cx, w['card_proj.4.weight'], w['card_proj.4.bias'])
        card_toks = _layernorm(cx, w['card_proj.5.weight'], w['card_proj.5.bias'])  # (B, L, D)

        seq = np.concatenate([cls_tok, card_toks], axis=1)  # (B, 1+L, D)
        cls_valid = np.ones((B, 1), dtype=np.bool_)
        key_padding_mask = ~np.concatenate([cls_valid, card_mask.astype(np.bool_)], axis=1)

        # Pre-Norm Transformer Encoder layers
        h = seq
        for li in range(self.num_layers):
            p = f'encoder.layers.{li}'
            # Self-Attention sublayer (norm_first=True)
            hn = _layernorm(h, w[f'{p}.norm1.weight'], w[f'{p}.norm1.bias'])
            sa = _mha(
                hn, hn, hn,
                in_proj_w=w[f'{p}.self_attn.in_proj_weight'],
                in_proj_b=w[f'{p}.self_attn.in_proj_bias'],
                out_proj_w=w[f'{p}.self_attn.out_proj.weight'],
                out_proj_b=w[f'{p}.self_attn.out_proj.bias'],
                nhead=self.nhead,
                key_padding_mask=key_padding_mask,
            )
            h = h + sa
            # FFN sublayer
            hn2 = _layernorm(h, w[f'{p}.norm2.weight'], w[f'{p}.norm2.bias'])
            ff = _linear(hn2, w[f'{p}.linear1.weight'], w[f'{p}.linear1.bias'])
            ff = _gelu(ff)
            ff = _linear(ff, w[f'{p}.linear2.weight'], w[f'{p}.linear2.bias'])
            h = h + ff

        cls_out = h[:, 0, :]
        board_out = h[:, 1:, :]

        def _zone_pool(zid: int) -> np.ndarray:
            m = ((card_zones == zid) & card_mask.astype(np.bool_))[:, :, None].astype(np.float32)
            denom = np.maximum(1.0, m.sum(axis=1))
            return (board_out * m).sum(axis=1) / denom

        me_hand = _zone_pool(0)
        rv_hand = _zone_pool(7)
        ctx_in = np.concatenate([cls_out, me_hand, rv_hand], axis=-1)
        ctx = _linear(ctx_in, w['ctx_proj.0.weight'], w['ctx_proj.0.bias'])
        ctx = _layernorm(ctx, w['ctx_proj.1.weight'], w['ctx_proj.1.bias'])
        ctx = _gelu(ctx)
        return ctx, h, key_padding_mask

    def forward(
        self,
        global_feats: np.ndarray,
        me_char_idx: np.ndarray,
        rival_char_idx: np.ndarray,
        card_ids: np.ndarray,
        card_zones: np.ndarray,
        card_flags: np.ndarray,
        card_mask: np.ndarray,
        cand_type_ids: np.ndarray | None = None,
        cand_card_ids: np.ndarray | None = None,
        cand_meta: np.ndarray | None = None,
        cand_mask: np.ndarray | None = None,
        *,
        dynamic_card_feats: np.ndarray | None = None,
        dynamic_cand_card_feats: np.ndarray | None = None,
        compute_opp: bool = True,
    ) -> dict[str, np.ndarray]:
        w = self.w
        ctx, encoded, key_padding_mask = self.encode_board(
            global_feats, me_char_idx, rival_char_idx,
            card_ids, card_zones, card_flags, card_mask,
            dynamic_card_feats=dynamic_card_feats,
        )

        # Value Head
        v_skip = _linear(global_feats[..., :self.global_feat_dim], w['value_global_skip.weight'], w['value_global_skip.bias'])
        vh = _linear(ctx, w['value_ctx_head.1.weight'], w['value_ctx_head.1.bias'])
        vh = _gelu(vh)
        v_ctx = _linear(vh, w['value_ctx_head.4.weight'], w['value_ctx_head.4.bias'])
        out: dict[str, np.ndarray] = {
            'value_logit': (v_skip + 0.5 * v_ctx).squeeze(-1),
            'ctx': ctx,
        }

        # Action-Conditioned Pointer Policy Head
        if cand_type_ids is not None and cand_card_ids is not None and cand_meta is not None:
            B, A = cand_type_ids.shape
            at_emb = w['action_type_emb.weight'][np.clip(cand_type_ids, 0, NUM_ACTION_TYPES - 1)]
            ccids = np.clip(cand_card_ids, 0, self.num_cards - 1)
            cc_dsl = (
                dynamic_cand_card_feats
                if dynamic_cand_card_feats is not None and not self.static_card_feats
                else w['card_feat_table'][ccids]
            )
            cc_id = w['card_id_emb.weight'][ccids]
            cq = np.concatenate([at_emb, cc_dsl, cc_id, cand_meta[..., :self.action_meta_dim]], axis=-1)
            cq = _linear(cq, w['cand_proj.0.weight'], w['cand_proj.0.bias'])
            cq = _layernorm(cq, w['cand_proj.1.weight'], w['cand_proj.1.bias'])
            cq = _gelu(cq)
            cq = _linear(cq, w['cand_proj.4.weight'], w['cand_proj.4.bias'])
            cand_q = _layernorm(cq, w['cand_proj.5.weight'], w['cand_proj.5.bias'])

            attn_out = _mha(
                cand_q, encoded, encoded,
                in_proj_w=w['cand_cross_attn.in_proj_weight'],
                in_proj_b=w['cand_cross_attn.in_proj_bias'],
                out_proj_w=w['cand_cross_attn.out_proj.weight'],
                out_proj_b=w['cand_cross_attn.out_proj.bias'],
                nhead=self.nhead,
                key_padding_mask=key_padding_mask,
            )
            cand_h = _layernorm(cand_q + attn_out, w['cand_norm.weight'], w['cand_norm.bias'])
            ctx_exp = np.broadcast_to(ctx[:, None, :], (B, A, self.d_model))
            pol_in = np.concatenate([cand_h, ctx_exp, cand_h * ctx_exp], axis=-1)
            ph = _gelu(_linear(pol_in, w['policy_head.0.weight'], w['policy_head.0.bias']))
            logits = _linear(ph, w['policy_head.3.weight'], w['policy_head.3.bias']).squeeze(-1)
            if cand_mask is not None:
                logits = np.where(cand_mask, logits, -1e9)
            out['policy_logits'] = logits

        # Opponent Ready Head
        if compute_opp:
            oq = _gelu(_linear(ctx, w['opp_query_proj.0.weight'], w['opp_query_proj.0.bias']))
            oq = _linear(oq, w['opp_query_proj.2.weight'], w['opp_query_proj.2.bias'])
            opp_logits = (oq @ self._opp_all_keys.T) * (self.d_model ** -0.5)
            opp_logits[:, 0] = -1e9
            out['opp_ready_logits'] = opp_logits

        return out


class NumpyBatchValueEvaluator:
    """Drop-in pure-NumPy replacement for ``play_ai.tactical_search.BatchValueEvaluator``."""

    def __init__(self, model: NumpyLumenNet, catalog: CardCatalogEncoder) -> None:
        self.model = model
        self.catalog = catalog

    def evaluate_engines(self, engines: list[Any], side: str) -> list[float]:
        if not engines:
            return []
        values = [0.5] * len(engines)
        non_term_indices: list[int] = []
        encoded_states = []

        for idx, eng in enumerate(engines):
            if eng is None:
                values[idx] = -1.0
                continue
            status = eng.engine_state.get('status')
            if status != 'running':
                winner = eng.engine_state.get('winner')
                if winner == side:
                    values[idx] = 1.0
                elif winner is None:
                    values[idx] = 0.5
                else:
                    values[idx] = 0.0
                continue
            obs = eng.observe(side, include_memory=True)
            encoded_states.append(encode_state(obs, side, self.catalog, full_hand=self.model.full_hand))
            non_term_indices.append(idx)

        if not encoded_states:
            return values

        B = len(encoded_states)
        max_l = max(1, min(MAX_STATE_CARDS, max(len(s.card_ids) for s in encoded_states)))
        g_arr = np.stack([s.global_feats for s in encoded_states], axis=0).astype(np.float32)
        mc_arr = np.asarray([s.me_char_idx for s in encoded_states], dtype=np.int64)
        rc_arr = np.asarray([s.rival_char_idx for s in encoded_states], dtype=np.int64)
        c_ids = np.zeros((B, max_l), dtype=np.int64)
        c_zones = np.full((B, max_l), -1, dtype=np.int64)
        c_flags = np.zeros((B, max_l, encoded_states[0].card_flags.shape[-1]), dtype=np.float32)
        c_mask = np.zeros((B, max_l), dtype=np.bool_)

        for i, st in enumerate(encoded_states):
            L = min(len(st.card_ids), max_l)
            if L > 0:
                c_ids[i, :L] = st.card_ids[:L]
                c_zones[i, :L] = st.card_zones[:L]
                c_flags[i, :L] = st.card_flags[:L]
                c_mask[i, :L] = True

        out = self.model.forward(
            g_arr, mc_arr, rc_arr, c_ids, c_zones, c_flags, c_mask,
            compute_opp=False,
        )
        logits = out['value_logit']
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits, -30.0, 30.0)))
        for pos, orig_idx in enumerate(non_term_indices):
            values[orig_idx] = float(probs[pos])
        return values


class LightweightLumenAgent:
    """Zero-PyTorch, pure-NumPy standalone Gameplay AI Agent implementing ``lumen_bridge.Agent``."""

    def __init__(
        self,
        export_dir: str | Path,
        *,
        name: str = 'lumencon-light',
        ready_mode: str = 'value_nash',
        max_rollouts: int = 6,
        combo_focus: float = 0.5,
        use_combo_search: bool = True,
        use_catch_search: bool = True,
        use_lookahead_get: bool = True,
        use_lookahead_effect: bool = True,
        lookahead_k: int = 4,
        ready_sample: bool = False,
        ready_look: float = 0.0,
        look_rivals: int = 6,
        look_seconds: float = 3.0,
        look_prior: float = 0.0,
        look_habit: float = 0.0,
        look_get: float = 0.0,
        look_worst: float = 0.0,
        look_hand_seconds: float = 2.5,
        look_effect: float = 0.0,
        look_vary: float = 0.0,
        look_spread: float = 0.0,
        look_outside: bool = False,
        look_whole: float = 0.0,
        look_mind: bool = False,
        look_pull: float = 0.0,
        look_fear: float = 0.0,
        look_reserve: bool = False,
    ) -> None:
        self.name = name
        self.model, self.catalog, self.meta = NumpyLumenNet.load(export_dir)
        self.evaluator = NumpyBatchValueEvaluator(self.model, self.catalog)
        self.ready_solver = ReadySolver(
            self.catalog,
            self.evaluator,
            max_rollouts=max_rollouts,
            use_legacy_table=False,
            combo_focus=combo_focus,
        )
        self.ready_mode = ready_mode
        self.combo_focus = max(0.0, float(combo_focus))
        self.use_combo_search = use_combo_search
        self.use_catch_search = use_catch_search
        self.use_lookahead_get = use_lookahead_get
        self.use_lookahead_effect = use_lookahead_effect
        self.lookahead_k = lookahead_k
        # True면 정책만 쓰는 레디(ready_mode='policy')에서 1순위만 내지 않고 확률대로 뽑는다(사람이 수를 읽지 못하게).
        self.ready_sample = ready_sample
        # 0보다 크면 레디마다 맞붙여 본 기대 승률에 이 세기로 비례해 고른다(play_ai/ready_lookahead).
        # look_rivals = 레디의 표에 넣을 상대 카드 수(내 카드는 모두 넣는다)
        self.ready_look = float(ready_look)
        self.look_rivals = look_rivals
        self.look_seconds = look_seconds
        # 수읽기를 한 레디에서 정책 점수를 믿는 정도(0이면 맞붙여 본 값만)와, 이번 대전에서 본 상대의 버릇을 처음에 믿는 정도.
        self.look_prior, self.look_habit = look_prior, look_habit
        # 0보다 크면 겟과 패 한도 버리기를 다음 턴 수읽기로 고른다(정책 점수에 승률 차를 이만큼 곱해 더한다). ready_look과 사람 모방 정책이 있어야 한다.
        self.look_get = look_get
        # 겟에서 "가져온 카드를 바로 냈을 때"가 아니라 "그 카드가 든 손패 전체"의 값(평가 신경망)을 보는 비중. 버리기는 그대로다.
        self.look_whole = look_whole
        # 겟과 버리기 하나에 쓸 시간. 넘길 것 같으면 상대 카드를 두 장까지만 본다(라이브 기록으로 채점하면 세 장과 결과가 거의 같다).
        self.look_hand_seconds = look_hand_seconds
        # 0보다 크면 배틀 중의 효과 선택을 배틀 끝까지 둬 보고 고른다(정책 점수에 승률 차를 이만큼 곱해 더한다).
        # look_outside면 배틀 밖(루멘·겟·회복 단계)의 선택도 다음 레디까지 둬 보고 같은 방법으로 고른다.
        self.look_effect, self.look_outside = look_effect, look_outside
        # 읽히지 않게: 최근에 냈거나 비슷한 상황에서 냈던 카드의 확률을 낮추는 세기(own_habit)와, 승률이 이만큼 안에서 비슷한 카드끼리 더 섞는 정도(guarded_mix의 spread).
        self.look_vary, self.look_spread = look_vary, look_spread
        # 0보다 크면 레디를 세기와 정책 점수로 고르지 않고, 상대가 이만큼은 내 확률을 읽고 받아친다고 보고 고른다(guarded_mix).
        self.look_worst = look_worst
        # True면 상대가 내 카드를 예상하고 받아치는 심리를 예측에 넣는다(play_ai/rival_mind). look_pull이 0보다 크면 레디를 look_worst 대신, 상대가 내 확률을
        # 알아챈 만큼 이 세기로 매끄럽게 옮겨 온다고 보고 섞는다(foreseen_mix). look_fear는 그래도 가장 아픈 카드로 받아치는 상대의 몫이다.
        self.look_mind, self.look_pull, self.look_fear = look_mind, look_pull, look_fear
        # True면 한 번 쓰면 사라지는 카드(세이프티 디스턴스 …)를, 지금의 이득이 앞으로 벌 수 있는 값보다 클 때만 쓴다(play_ai/reserve).
        self.look_reserve = look_reserve
        # 상대의 버릇(``rival_mind.remember``). 대전마다 다르므로 판단할 때 넣어 준다. 모르면 ``None``.
        self.look_known: dict[str, Any] | None = None
        self.critic = NumpyLumenNet.load_helper(export_dir, 'critic') if self.ready_look > 0 else None
        self.rival_model = NumpyLumenNet.load_helper(export_dir, 'rival') if self.critic is not None else None

    def _score_candidates(
        self,
        obs: dict[str, Any],
        side: str,
        candidates: list[Any],
        *,
        compute_opp: bool = False,
        engine: Any = None,
        model: NumpyLumenNet | None = None,
    ) -> tuple[np.ndarray, float, np.ndarray | None]:
        view = None
        model = model or self.model
        if engine is not None and model.card_flag_dim > 9:
            view = ComboView(engine.ruleset.get('cards') or {}, obs, side)
            candidates = view.annotate(candidates)
        enc_st = encode_state(obs, side, self.catalog, combo_view=view, full_hand=model.full_hand)
        enc_ca = encode_candidates(candidates, self.catalog)

        L = max(1, min(len(enc_st.card_ids), MAX_STATE_CARDS))
        A = len(candidates)
        feat_dim = model.w['card_feat_table'].shape[-1]
        cids = np.zeros((1, L), dtype=np.int64)
        czones = np.full((1, L), -1, dtype=np.int64)
        cflags = np.zeros((1, L, enc_st.card_flags.shape[-1]), dtype=np.float32)
        cmask = np.zeros((1, L), dtype=np.bool_)
        cfeats = np.zeros((1, L, feat_dim), dtype=np.float32)
        if len(enc_st.card_ids) > 0:
            n_c = min(len(enc_st.card_ids), L)
            cids[0, :n_c] = enc_st.card_ids[:n_c]
            czones[0, :n_c] = enc_st.card_zones[:n_c]
            cflags[0, :n_c] = enc_st.card_flags[:n_c]
            cmask[0, :n_c] = True
            cfeats[0, :n_c] = enc_st.card_feats[:n_c]

        out = model.forward(
            enc_st.global_feats[None, :].astype(np.float32),
            np.array([enc_st.me_char_idx], dtype=np.int64),
            np.array([enc_st.rival_char_idx], dtype=np.int64),
            cids, czones, cflags, cmask,
            cand_type_ids=enc_ca.action_type_ids[None, :].astype(np.int64),
            cand_card_ids=enc_ca.primary_card_ids[None, :].astype(np.int64),
            cand_meta=enc_ca.action_meta[None, :, :].astype(np.float32),
            cand_mask=np.ones((1, A), dtype=np.bool_),
            dynamic_card_feats=cfeats,
            dynamic_cand_card_feats=enc_ca.card_feats[None, :, :].astype(np.float32),
            compute_opp=compute_opp,
        )
        pol_logits = out['policy_logits'][0]
        v_logit = float(out['value_logit'][0])
        val = float(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, v_logit)))))
        opp_logits = out['opp_ready_logits'][0] if compute_opp and 'opp_ready_logits' in out else None
        return pol_logits, val, opp_logits

    def _rule_weights(self) -> Any:
        return None

    def _look_seconds(self) -> float:
        return self.look_seconds

    def _state_values(self, engine: Any, side: str, observations: list[dict[str, Any]]) -> np.ndarray:
        """평가 신경망으로 본 ``side``의 승률. 상대 레디를 담는 칸은 비워 둔다(이미 끝난 배틀 뒤의 국면이다)."""
        cost: Any = 0.0
        if self.look_reserve:          # 그사이 쓴 아끼는 카드는 되돌려 놓고 재고, 앞으로 벌 수 있던 값을 뺀다
            observations, cost = reserve.settle(engine.state, side, observations)
        cards = engine.ruleset.get('cards') or {}
        states = [encode_state(o, side, self.catalog, combo_view=ComboView(cards, o, side), full_hand=self.critic.full_hand) for o in observations]
        size = max(len(s.card_ids) for s in states) + 1
        n, flags_dim = len(states), states[0].card_flags.shape[-1]
        ids, zones = np.zeros((n, size), np.int64), np.full((n, size), -1, np.int64)
        flags, mask = np.zeros((n, size, flags_dim), np.float32), np.zeros((n, size), np.bool_)
        for i, s in enumerate(states):
            k = len(s.card_ids)
            ids[i, :k], zones[i, :k], flags[i, :k], mask[i, :k + 1] = s.card_ids, s.card_zones, s.card_flags, True
            zones[i, k], flags[i, k, 2] = self.critic.num_zones - 1, 1.0       # 상대 종류: 사람(training.ppo3.KINDS)
            if self.critic.sees_skips:
                skipped = observations[i].get('get_skipped') or ()
                flags[i, k, SKIP_FLAGS] = [s in skipped for s in (side, 'p2' if side == 'p1' else 'p1')]
        out = self.critic.forward(
            np.stack([s.global_feats for s in states]).astype(np.float32), np.array([s.me_char_idx for s in states]),
            np.array([s.rival_char_idx for s in states]), ids, zones, flags, mask, compute_opp=False,
        )['value_logit']
        wins = 1.0 / (1.0 + np.exp(-np.clip(out, -30.0, 30.0)))
        return reserve.revalued(wins, cost, observations, side, engine.state) if self.look_reserve else wins

    def judge_plans(self, engine: Any, side: str, plans: list[Any]) -> list[float | None]:
        """콤보·캐치 계획마다 끝낸 뒤의 승률(``ai_combo.ComboPlanner.plan``의 ``judge``). 평가 신경망이 없으면 모두 ``None``."""
        if self.critic is None:
            return [None] * len(plans)
        return plan_values(plans, side, lambda items: self._state_values(engine, side, items), weights=self._rule_weights())

    def _human_scores(self, observation: dict[str, Any], seat: str, candidates: list[Any], engine: Any) -> np.ndarray:
        """사람 모방 정책의 점수."""
        return LightweightLumenAgent._score_candidates(self, observation, seat, candidates, engine=engine, model=self.rival_model)[0]

    def _usual_odds(
        self, engine: Any, side: str, rivals: list[dict[str, Any]], opp_logits: np.ndarray | None = None,
    ) -> np.ndarray:
        """사람들이 이 국면에서 ``rivals``의 각 카드를 흔히 낼 확률: 사람 모방 정책을 상대 자리에 앉혀 예측한다."""
        q = None
        if self.rival_model is not None and len(rivals) > 1:
            q = seat_distribution(engine, side, rivals, self._human_scores)
        if q is None:        # 자가대국으로 배운 예측은 실제 사람에게 "아무거나"보다 나빴다. 모방 정책이 없을 때만 쓴다
            q = np.full(len(rivals), 1.0 / len(rivals)) if opp_logits is None else rival_distribution(
                rivals, opp_logits, lambda code: self.catalog.encode_code(code)[0])
        return q

    def _rival_odds(
        self, engine: Any, observation: dict[str, Any], side: str, rivals: list[dict[str, Any]], opp_logits: np.ndarray | None = None, usual: np.ndarray | None = None,
    ) -> np.ndarray:
        """상대가 ``rivals``의 각 카드를 낼 확률: 흔히 낼 확률(``usual``)을 이번 대전에서 본 버릇 쪽으로 옮긴 것."""
        q = self._usual_odds(engine, side, rivals, opp_logits) if usual is None else usual
        history = (observation.get('memory') or {}).get('battle_history') or []
        return habit_distribution(q, [str(c['code']) for c in rivals], history, fp_lead(observation, side), self.look_habit)

    def _look_hand(self, engine: Any, side: str, candidates: list[Any], logits: np.ndarray, *, discard: bool) -> tuple[np.ndarray, dict[str, Any]] | None:
        """겟(또는 패 한도 버리기) 후보마다 다음 턴의 값이 가장 나은 후보보다 얼마나 낮은지. 재지 못하면 ``None``."""
        value = lambda items: self._state_values(engine, side, items) + (reserve.in_hand(items, side) if self.look_reserve else 0.0)
        found = (discard_values if discard else get_values)(
            engine, side, candidates, logits, lambda ahead, obs, rivals: self._rival_odds(ahead, obs, side, rivals), self._human_scores, value, weights=self._rule_weights(), seconds=min(self._look_seconds(), self.look_hand_seconds),
            **({'worst': self.look_worst or 0.5} if discard else {'whole': self.look_whole}),
        )
        if found is None:
            return None
        values, info = found
        name = (lambda c: str(((c.selections or {}).get('selected') or [''])[0])) if discard else (lambda c: (c.card_codes or ('',))[0])
        return values - values.max(), {
            ('keep' if discard else 'win'): {name(c): round(float(v), 3) for c, v in zip(candidates, values) if discard or c.action.get('type') in GET_TYPES},
            'rival': {c: round(float(p), 3) for c, p in zip(info['rivals'], info['q'])}, 'sec': round(info['sec'], 2), 'cols': int(info['done'].sum()), 'cells': int(info['cells']),
        }

    def _look_ready(
        self, engine: Any, observation: dict[str, Any], side: str, candidates: list[Any], logits: np.ndarray, opp_logits: np.ndarray,
    ) -> tuple[np.ndarray, dict[str, Any]] | None:
        rivals = rival_pool(observation, side)
        if not rivals:
            return None
        rows = look_rows(logits, [c.action.get('type') == 'ready_card' for c in candidates])
        if len(rows) < 2:
            return None
        usual = self._usual_odds(engine, side, rivals, opp_logits)
        q = self._rival_odds(engine, observation, side, rivals, usual=usual)
        codes = [(candidates[i].card_codes or ('',))[0] for i in rows]
        history = (observation.get('memory') or {}).get('battle_history') or []
        # 첫 턴에는 이번 판의 기록이 없다. 이 사람과 둔 지난 판들의 첫 카드를 버릇으로 친다
        habit = own_habit(codes, history, -fp_lead(observation, side)) if history else opened_before(codes, self.look_known)
        worst, spread, pull = self.look_fear if self.look_pull > 0 else self.look_worst, self.look_spread, self.look_pull
        mix = lambda table, odds: foreseen_mix(table, odds, pull, worst, spread, rounds=10) if pull > 0 else guarded_mix(table, odds, worst, rounds=30, spread=spread)
        read = None
        if self.look_mind and self.rival_model is not None:
            players, foe = observation['state']['players'], 'p2' if side == 'p1' else 'p1'
            now = lambda key: tuple(float(players[s].get(key) or 0) for s in (foe, side))
            beliefs = {'정책': _softmax(logits[rows]), '흔한 사람': _softmax(self._human_scores(observation, side, [candidates[i] for i in rows], engine)), '버릇': habit}
            read = lambda info: reread(np.zeros(len(rows)), info, hp=now('hp'), fp=now('fp'), cards=engine.ruleset.get('cards') or {}, beliefs=beliefs, history=history,
                                       habits=self.look_known)[1]['q']
        values, info = ready_table(
            engine, observation, side, [candidates[i].action for i in rows], rivals, q, lambda items: self._state_values(engine, side, items), mix,
            weights=self._rule_weights(), max_rivals=self.look_rivals, seconds=self._look_seconds(), cover=0.97 if self.look_worst > 0 else 0.9, read=read,
        )
        fade = self.look_vary * habit if self.look_vary else None
        scores = guard_scores(len(logits), rows, values, info, worst, spread=spread, fade=fade, pull=pull) if self.look_worst > 0 else look_scores(
            logits, rows, values, self.ready_look, self.look_prior)
        if scores is None:
            return None
        detail = {'win': {c: round(float(v), 3) for c, v in zip(codes, values) if v == v},
                  'rival': {c: round(float(p), 3) for c, p in zip(info['rivals'], info['q'])}, 'sec': round(info['sec'], 2), 'cols': int(info['done'].sum()), 'cells': int(info['cells']),
                  **({'usual': {str(c['code']): round(float(p), 4) for c, p in zip(rivals, usual)}} if self.rival_model is not None and len(rivals) > 1 else {})}
        return scores, detail

    def select_action(
        self,
        engine: Any,
        observation: dict[str, Any],
        side: str,
        step_index: int,
        seed: str,
    ) -> AgentDecision | None:
        candidates = expand_legal_candidates(observation, side, max_multi_subsets=24)
        if not candidates:
            return None
        if len(candidates) == 1:
            return AgentDecision(action=candidates[0].action, selections=candidates[0].selections, score=1.0)

        # 1. Exact zero-cheating Bayesian hand-guess
        pend = observation.get('pending_decision') or (observation.get('state') or {}).get('pending_decision') or {}
        pend_kind = str(pend.get('kind') or '')
        if pend_kind in ('hand_guess_card', 'hand_guess_parity'):
            act = candidates[0].action
            sels = solve_hand_guess(observation, side, act)
            if sels is not None:
                return AgentDecision(action=act, selections=sels, score=1.0)
        if self.look_reserve:          # 규칙으로 정한 효과: 이번 턴에 끝낼 수 있을 때만 쓰는 처형의 밤, FP가 크게 앞설 때 켜는 차지
            ended, candidates = reserve.ruled(pend, engine.state, side, candidates)
            if ended is not None or len(candidates) == 1:
                ended = ended or candidates[0]
                return AgentDecision(action=ended.action, selections=ended.selections, score=1.0)

        types = {str(c.action.get('type') or '') for c in candidates}
        is_ready = ('ready_card' in types and pend_kind == '')
        pol_logits, state_val, opp_logits = self._score_candidates(
            observation, side, candidates, compute_opp=is_ready and (self.ready_mode == 'value_nash' or self.critic is not None), engine=engine,
        )
        pol_probs = _softmax(pol_logits, axis=-1)

        # 2. Ready simultaneous mind-game
        if is_ready:
            if self.ready_mode == 'value_nash':
                ready_indices = [i for i, c in enumerate(candidates) if c.action.get('type') == 'ready_card']
                if ready_indices:
                    ready_actions = [candidates[i].action for i in ready_indices]
                    ready_logits = np.asarray([pol_logits[i] for i in ready_indices], dtype=np.float64)
                    sol = self.ready_solver.solve(
                        engine, observation, side, ready_actions, ready_logits,
                        state_val, opp_logits, step_index=step_index, seed=seed,
                    )
                    if sol is not None:
                        details = dict(sol.details)
                        details['state_value'] = state_val
                        return AgentDecision(action=sol.action, selections={}, score=float(sol.score), details=details)
            look = None
            if self.critic is not None and opp_logits is not None and self._look_seconds() > 0:
                look = self._look_ready(engine, observation, side, candidates, np.asarray(pol_logits, np.float64), opp_logits)
            if look is not None:
                pol_probs = _softmax(look[0], axis=-1)
            if self.ready_sample:
                best_i = sample_policy_index(pol_probs, f'{seed}:{side}:ready:{step_index}', temperature=1.0 if look is not None else None)
            else:
                best_i = int(np.argmax(pol_probs))
            return AgentDecision(
                action=candidates[best_i].action,
                selections=candidates[best_i].selections,
                score=float(pol_probs[best_i]),
                details={'mode': 'light_neural_ready', 'state_value': state_val,
                         'ready_prob': round(float(pol_probs[best_i]), 3), **({'look': look[1]} if look else {})},
            )

        look = None
        discard = pend_kind == HAND_LIMIT
        spends = reserve.spending(pend, candidates[0].action, candidates) if self.look_reserve and 'submit_decision' in types else None
        measured = self.look_reserve and 'submit_decision' in types and reserve.measured(pend, candidates[0].action)
        if self.look_get and (discard or types & GET_TYPES) and self.critic is not None and self.rival_model is not None and self._look_seconds() > 0:
            look = self._look_hand(engine, side, candidates, np.asarray(pol_logits, np.float64), discard=discard)
            if look is not None:
                pol_logits = reserve.without_habit(pol_logits, candidates, engine.state, side) if self.look_reserve else pol_logits
                pol_logits = pol_logits + self.look_get * look[0]
                pol_probs = _softmax(pol_logits, axis=-1)
        elif self.look_effect and 'submit_decision' in types and self.critic is not None and self._look_seconds() > 0:
            found = effect_values(engine, side, candidates, pend_kind, lambda items: self._state_values(engine, side, items), weights=self._rule_weights(),
                                  score=self._human_scores if self.look_outside and self.rival_model is not None else None, order=measured)
            if found is not None:          # 아끼고 쌓는 것을 물어볼 때마다 쓰던 정책의 버릇은 섞지 않는다
                pol_logits = reserve.weighed(pend, candidates, pol_logits, found[0], self.look_effect) if measured else pol_logits + self.look_effect * (found[0] - found[0].max())
                pol_probs = _softmax(pol_logits, axis=-1)
                look = None, {'win': [round(float(v), 3) for v in found[0]], 'sec': round(found[1]['sec'], 2)}
        if self.look_reserve and pend_kind == 'break_replenish':
            pol_logits = pol_logits + self.look_effect * reserve.fetching(pend, engine.state, side, candidates)
            pol_probs = _softmax(pol_logits, axis=-1)
        if look is None and spends is not None and not spends.all():          # 재 보지 못했으면 아낀다
            pol_logits = np.where(spends, -1e9, pol_logits)
            pol_probs = _softmax(pol_logits, axis=-1)

        step_seed = f'{seed}:{step_index}'

        # 3. Combo Tree Search
        if self.use_combo_search and (types & COMBO_ACTION_TYPES):
            cand, score, _ = search_combo_tree(
                engine, side, candidates, self.evaluator,
                max_depth=4, beam_width=5, combo_focus=self.combo_focus, seed=step_seed,
            )
            return AgentDecision(
                action=cand.action, selections=cand.selections, score=float(score),
                details={'mode': 'light_combo_search', 'state_value': state_val},
            )

        # 4. Catch decision
        if self.use_catch_search and 'play_catch_card' in types:
            cand, score, _ = choose_catch_via_value(
                engine, side, candidates, pol_probs, self.evaluator,
                combo_focus=self.combo_focus, seed=step_seed,
            )
            return AgentDecision(
                action=cand.action, selections=cand.selections, score=float(score),
                details={'mode': 'light_catch_search', 'state_value': state_val},
            )

        # 5. Get phase 1-step lookahead
        if self.use_lookahead_get and ('select_get_card' in types or 'select_ultimate' in types):
            cand, score, _ = choose_lookahead_via_value(
                engine, side, candidates, pol_probs, self.evaluator,
                top_k=max(5, self.lookahead_k),
                prior_weight=0.32,
                combo_focus=self.combo_focus,
                seed=step_seed,
            )
            return AgentDecision(
                action=cand.action, selections=cand.selections, score=float(score),
                details={'mode': 'light_lookahead_get', 'state_value': state_val},
            )

        # 6. Effect decisions 1-step lookahead (with in-combo rollout!)
        if self.use_lookahead_effect and 'submit_decision' in types:
            cand, score, _ = choose_lookahead_via_value(
                engine, side, candidates, pol_probs, self.evaluator,
                top_k=self.lookahead_k,
                prior_weight=0.35,
                combo_focus=self.combo_focus,
                seed=step_seed,
            )
            return AgentDecision(
                action=cand.action, selections=cand.selections, score=float(score),
                details={'mode': 'light_lookahead_effect', 'state_value': state_val},
            )

        best_i = int(np.argmax(pol_logits))
        return AgentDecision(
            action=candidates[best_i].action,
            selections=candidates[best_i].selections,
            score=float(pol_probs[best_i]),
            details={'mode': 'light_policy', 'state_value': state_val, **({'look': look[1]} if look else {})},
        )
