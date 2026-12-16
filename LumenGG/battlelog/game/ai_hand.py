"""Get phase: which List card to take, what to throw back, and when to pass.

The AI values its whole hand against the opponent's visible cards (known
hand, weight 1, and List, weight ``LIST_WEIGHT`` since they can fetch it):

* coverage — for each opponent card, the best predicted battle any hand card
  gets against it (``ai_preview.battle_value``, about -2..+2), so the hand
  keeps an answer to each threat;
* depth — the mean matchup of the ``keep`` best hand cards, so it holds a few
  cards that do well against the opponent overall, not one answer each.

A get is worth the gain in hand value. With a full hand the engine makes the
player discard after the get (back to the List), so the gain is that of the
best swap; when no swap gains ``swap_margin`` the AI passes instead of
taking a card only to throw it (or another card) back. The discard after a
get uses the same value, so it keeps the hand the get was planned for.

Base stats only (like the rest of ``ai_preview``): card effects are not
simulated. Cards that cannot be readied (no attack/defense) are never thrown
back by this value and add nothing to it.
"""

from .ai_preview import (
    _is_defense, _players, _zone, battle_value, defense_cost_blocked, fp_values, is_ready_candidate, rival_hand_view, threat_card,
    without_judgment,
)

LIST_WEIGHT = 0.5


def rival_cards(observation, role):
    """``[(card, weight)]`` of visible opponent cards to judge the hand against."""
    _own, rival = _players(observation, role)
    known, _unknown = rival_hand_view(observation, role)
    cards = [(card, 1.0) for card in known if is_ready_candidate(card)]
    cards += [(card, LIST_WEIGHT) for card in _zone(rival, 'list') if is_ready_candidate(card)]
    # 사용 조건이 안 되는 카드는 빼고, 효과로 빨라지는 카드는 빨라진 속도로 본다(ai_preview.threat_card).
    threats = [(threat_card(observation, rival, card), weight) for card, weight in cards]
    return [(card, weight) for card, weight in threats if card is not None]


class HandValue:
    """Hand value against fixed opponent cards and FP, with cached matchups."""

    def __init__(self, observation, role, *, keep=3, min_defense=0):
        self.threats = rival_cards(observation, role)
        self.total = sum(weight for _card, weight in self.threats)
        self.my_fp, self.their_fp = fp_values(observation, role)
        self.observation = observation
        own, _rival = _players(observation, role)
        # 수비 비용(차징 배리어 상쇄의 같은 위치 패 버리기)은 지금 손패로 치를 수 있는지 본다.
        self.cost_hand = [card for card in _zone(own, 'hand') if isinstance(card, dict)]
        self.keep = max(1, int(keep))
        self.min_defense = max(0, int(min_defense))
        self._rows = {}

    @property
    def known(self):
        return bool(self.total)

    def row(self, card):
        key = card.get('instance_id') or id(card)
        if key not in self._rows:
            self._rows[key] = [
                battle_value(
                    without_judgment(card, threat)
                    if defense_cost_blocked(self.observation, card, threat, self.cost_hand) else card,
                    threat, my_fp=self.my_fp, their_fp=self.their_fp,
                )
                for threat, _weight in self.threats
            ]
        return self._rows[key]

    def matchup(self, card):
        """Weighted mean battle value of one card against the opponent's cards."""
        if not self.known or not is_ready_candidate(card):
            return 0.0
        return sum(value * weight for value, (_t, weight) in zip(self.row(card), self.threats)) / self.total

    def value(self, cards):
        if not self.known:
            return 0.0
        ready = [card for card in cards if is_ready_candidate(card)]
        if not ready:
            return -2.0
        rows = [self.row(card) for card in ready]
        coverage = sum(
            weight * max(row[index] for row in rows)
            for index, (_threat, weight) in enumerate(self.threats)
        ) / self.total
        best = sorted((self.matchup(card) for card in ready), reverse=True)[:self.keep]
        depth = sum(best) / self.keep
        return coverage + depth

    def best_discard(self, cards, count=1, *, penalty=None):
        """Cards to throw back so the rest keeps the highest value.

        ``penalty(dropped)``(작을수록 좋음)이 있으면 그것을 먼저 본다: 겟 뒤 버리기에서 상대가 반드시 이기는
        카드가 생기지 않게 막는 카드를 남긴다(``ai.close_holes``).
        """
        cards = list(cards)
        dropped = []
        for _ in range(max(0, count)):
            options = [card for card in cards if is_ready_candidate(card)] or cards
            if sum(1 for card in cards if is_defense_card(card)) <= self.min_defense:
                # 남겨 둘 수비 카드(hand.min_defense)는 돌려놓지 않는다.
                options = [card for card in options if not is_defense_card(card)] or options
            if not options:
                break
            worst = max(options, key=lambda card: (
                tuple(-part for part in penalty([*dropped, card])) if penalty else (),
                self.value([other for other in cards if other is not card]),
                -self.matchup(card),
                str(card.get('instance_id')),
            ))
            dropped.append(worst)
            cards = [card for card in cards if card is not worst]
        return dropped

    def get_gain(self, hand, card, *, full):
        """Value gained by taking ``card`` (and, with a full hand, the best discard)."""
        before = self.value(hand)
        after = [*hand, card]
        if full:
            dropped = self.best_discard(after)
            after = [other for other in after if all(other is not item for item in dropped)]
        return self.value(after) - before


def is_defense_card(card):
    return is_ready_candidate(card) and _is_defense(card)


def hand_cards(observation, role):
    own, _rival = _players(observation, role)
    return [card for card in _zone(own, 'hand') if isinstance(card, dict)]
