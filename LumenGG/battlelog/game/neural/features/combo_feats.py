# 자동 생성 파일: LumenConAI/features/combo_feats.py 에서 scripts/vendor_lumengg.py 로 복사했다. 직접 고치지 않는다.
"""지금 패로 이어지는 콤보 피해를 신경망 입력으로 만든다(기능 버전 3).

신경망은 카드마다의 평균만 알기 때문에 "이 카드로 열면 지금 패로 얼마나 이어지나"를 스스로 셈하지 못한다.
LumenGG의 손패 어림(``ai_combo_estimate``)을 그대로 쓰고, 내 패뿐 아니라 알려진 상대 패에도 적용해 맞았을 때의 위험도 알려 준다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

SCALE = 1000.0
NONE = (0.0, 0.0)
GAIN_TYPES = ('select_get_card', 'decision_pick_card')
OPEN_TYPES = ('ready_card', 'play_catch_card', *GAIN_TYPES)


class ComboView:
    """한 결정 동안 쓰는 값. ``definitions``는 룰셋의 카드 정의(코드 → 정의)."""

    def __init__(self, definitions: dict[str, Any], observation: dict[str, Any], side: str) -> None:
        from battlelog.game import ai_combo_estimate as estimate

        self.definitions = definitions
        state, foe = observation.get('state') or {}, 'p2' if side == 'p1' else 'p1'
        # 내 패와 상대 패마다: 어느 국면의 누구 패인가, 카드마다 읽어 둔 규칙
        self._where = {s: ({'state': state, 'side': s} if estimate.AWARE and s in (state.get('players') or {}) else {}) for s in (side, foe)}
        self._links: dict[str, dict] = {side: {}, foe: {}}
        self._side, self._foe = side, foe
        self._estimate, self._judge = estimate.estimate_followups, estimate.opens_combo
        players = (observation.get('state') or {}).get('players') or {}
        me, rival = (((players.get(s) or {}).get('zones') or {}) for s in (side, 'p2' if side == 'p1' else 'p1'))
        cards = lambda items: [c for c in items or [] if isinstance(c, dict) and c.get('code')]
        self.hand = cards(me.get('hand'))
        self.rival_hand = cards((observation.get('memory') or {}).get('rival_hand')) or cards(rival.get('hand'))
        self.lookup = {str(c.get('instance_id')): c for zone in me.values() if isinstance(zone, list) for c in cards(zone)}
        self._cache: dict[tuple, float] = {}
        self._best: float | None = None

    def _opens(self, card: dict[str, Any], result: str, seat: str | None = None) -> bool:
        return self._judge(card, result, definitions=self.definitions, **self._where[seat or self._side])

    def _followups(self, card: dict[str, Any], hand: list[dict[str, Any]], extra: dict[str, Any] | None = None) -> float:
        key = (id(card), id(extra), id(hand))
        if key not in self._cache:
            seat = self._foe if hand is self.rival_hand else self._side
            rest = [c for c in hand if c is not card and c.get('instance_id') != card.get('instance_id')]
            self._cache[key] = self._estimate(card, rest + [extra] if extra else rest, self.definitions, links=self._links[seat], **self._where[seat])
        return self._cache[key]

    def opening(self, card: dict[str, Any], *, rival: bool = False) -> tuple[float, float]:
        """이 카드가 (히트, 카운터)로 콤보를 열 때 남은 패로 잇는 피해. 열지 못하면 0."""
        seat = self._foe if rival else self._side
        hit, counter = self._opens(card, 'hit', seat), self._opens(card, 'counter', seat)
        if not hit and not counter:
            return NONE
        value = min(2.5, self._followups(card, self.rival_hand if rival else self.hand) / SCALE)
        return (value if hit else 0.0, value if counter else 0.0)

    def gain(self, card: dict[str, Any]) -> float:
        """이 카드를 패에 더하면 노릴 수 있는 가장 큰 콤보가 얼마나 커지나."""
        openers = [c for c in self.hand if self._opens(c, 'hit') or self._opens(c, 'counter')]
        if self._best is None:
            self._best = max((self._followups(c, self.hand) for c in openers), default=0.0)
        after = max((self._followups(c, self.hand, card) for c in openers), default=0.0)
        if self._opens(card, 'hit') or self._opens(card, 'counter'):
            after = max(after, self._followups(card, self.hand))
        return min(2.5, max(0.0, after - self._best) / SCALE)

    def annotate(self, cands: list) -> list:
        """후보의 meta 끝 세 칸을 채운다: 히트·카운터로 열 때의 이음 피해, 새로 얻을 때 커지는 피해."""
        out = []
        for cand in cands:
            if cand.semantic_type in OPEN_TYPES and len(cand.card_codes) == 1:
                ident = ((cand.selections.get('selected') or [None])[0] if cand.semantic_type.startswith('decision')
                         else (cand.action.get('payload') or {}).get('card_instance_id') or (cand.action.get('card') or {}).get('instance_id'))
                card = self.lookup.get(str(ident))
                if card is not None:
                    fresh = cand.semantic_type in GAIN_TYPES and all(c.get('instance_id') != card.get('instance_id') for c in self.hand)
                    cand = replace(cand, meta=(*cand.meta[:-3], *self.opening(card), self.gain(card) if fresh else 0.0))
            out.append(cand)
        return out
