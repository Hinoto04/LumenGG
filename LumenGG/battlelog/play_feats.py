"""캐릭터 도전(캐릭터마다 하나씩 있는 업적)과 플레이 도전의 기록을 끝난 게임 하나에서 뽑는다.

``play_highlights.game_highlights``가 자리마다 부른다. 캐릭터 도전은 ``highlights[자리]['feats']``에 ``{업적 key: 기록}``으로,
플레이 도전(``MARKS``)은 ``highlights[자리]``에 바로 남긴다.
목표와 이름은 ``common.achievements``의 ``FEATS``가 정한다. 여기서는 그 게임의 가장 좋은 기록만 센다.

- 기록은 수다. 여러 게임에 걸쳐 모으는 것(예고장)만 모은 것의 목록으로 남긴다. 0과 빈 목록은 남기지 않는다.
- 그 자리에서 본 장면만 읽는다. 자기 카드는 모두 보이므로 상대의 숨은 카드가 필요한 것은 없다.
- 한 명령에서 여러 일이 일어나므로(턴이 넘어가며 루멘 존이 비워지는 등) 장면의 끝 상태만 보지 않고
  이벤트를 하나씩 따라가며 센다. 장면이 끝나면 그 상태에 다시 맞춘다.
"""

from collections import Counter

# 키스의 예고장. 새 예고장이 나오면 더하고 업적의 목표도 함께 올린다.
CALLING_CARDS = frozenset({'AWL-SP-002', 'CB01-AT-015', 'LMI-AT-024', 'ST4-SS1', 'ST4-SS2', 'ST4-SS3'})
STORMBRINGER = 'LMI-AT-016'
NIGHT_OF_EXECUTION = 'DFR-AT-019'
ENDLESS_BALLARE = 'DFR-AT-020'
OVERWHELMING_RELEASE = 'UNC-AT-007'  # 패왕포효권-동-
LIGHT_LUMEN = 'LMI-AT-001'
NABI = 'DFR-AT-033'
SPIDER = 'PMP-AT-053'
SCENE_STEALERS = frozenset({'UNC-AT-036', 'ST6-010'})  # 씬 녹턴, 쉐프레파라시옹
NEW_SINGLE = 'DFR-TK-001'

# 처형의 밤은 상대 체력이 2500 이하여야 쓸 수 있다. 업적은 그 가장 높은 체력에서 쓴 것만 센다.
EXECUTION_HP = 2500
# 트러블 메이커가 놓는 뉴 싱글 토큰의 수
NEW_SINGLES = 10
# 풀 프레임 캐치: 이 FP로, 카드에 적힌 속도가 이 속도인 기술을 캐치에 쓴 것
FULL_FRAME = 13
NEUTRAL_CHARACTER_ID = 1
YOHAN = 12


def _number(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _is_technique(card):
    return any(kind in str(card.get('type') or '') for kind in ('공격', '수비', '특수'))


class Game:
    """한 자리에서 본 게임. 이벤트를 반영할 때마다 지금의 턴·체력·루멘 존·브레이크 존이 여기에 있다."""

    def __init__(self, views, side, winner):
        self.views, self.me, self.foe = views, side, 'p2' if side == 'p1' else 'p1'
        self.won = winner == side
        self.turn, self.hp = 0, {}
        self.cards = {}  # 앞면으로 본 적이 있는 카드 {instance_id: 카드}
        self.zones = {'lumen': {}, 'break': {}}  # 내 존 {instance_id: 카드}

    @property
    def character(self):
        player = ((self.views[0].get('state') or {}).get('players') or {}).get(self.me) or {}
        return _number((player.get('character') or {}).get('id'))

    def read(self, feat):
        self.settle(self.views[0])
        for view in self.views:
            self.look(view)
            for event in view.get('events') or ():
                kind, actor, payload = event.get('type'), event.get('actor'), event.get('payload') or {}
                self.apply(kind, actor, payload)
                feat.event(kind, actor, payload)
                feat.state()
            self.settle(view)
            feat.state()
        feat.finish()
        return feat.value

    def look(self, view):
        for player in ((view.get('state') or {}).get('players') or {}).values():
            for cards in (player.get('zones') or {}).values():
                for card in cards if isinstance(cards, list) else ():
                    if isinstance(card, dict) and card.get('instance_id') and not card.get('hidden'):
                        self.cards[card['instance_id']] = card

    def settle(self, view):
        state = view.get('state') or {}
        players = state.get('players') or {}
        self.turn = _number(state.get('turn')) or self.turn
        self.hp = {side: _number((players.get(side) or {}).get('hp')) for side in (self.me, self.foe)}
        zones = (players.get(self.me) or {}).get('zones') or {}
        self.zones = {name: {card.get('instance_id'): card for card in zones.get(name) or ()} for name in self.zones}

    def apply(self, kind, actor, payload):
        if kind in ('phase_started', 'phase_restarted'):
            self.turn = _number(payload.get('turn')) or self.turn
        elif kind == 'hp_changed' and actor in self.hp:
            self.hp[actor] = _number(payload.get('after'))
        elif kind in ('card_moved', 'token_vanished', 'token_deleted'):
            instance = payload.get('card_instance_id')
            for cards in self.zones.values():
                cards.pop(instance, None)
            if kind == 'card_moved' and payload.get('to_player') == self.me and payload.get('to_zone') in self.zones:
                known = self.cards.get(instance) or {'instance_id': instance, 'code': payload.get('card_code')}
                self.zones[payload['to_zone']][instance] = known


class Feat:
    """기록 하나. ``event``는 이벤트마다, ``state``는 이벤트를 반영한 뒤와 장면이 끝날 때마다 불린다."""

    value = 0

    def __init__(self, game):
        self.game = game

    def event(self, kind, actor, payload):
        pass

    def state(self):
        pass

    def finish(self):
        pass

    def reach(self, value):
        self.value = max(self.value, value)


class OverMax(Feat):
    """니아: 루멘 존에 함께 있던 니아 기술의 수"""

    def state(self):
        mine = self.game.character
        self.reach(sum(card.get('character_id') == mine and _is_technique(card) for card in self.game.zones['lumen'].values()))


class LandInBattle(Feat):
    """루트·타오: 그 기술이 배틀 판정에서 히트 또는 카운터가 되었는지. 콤보와 캐치는 세지 않는다."""

    code = ''

    def event(self, kind, actor, payload):
        if kind == 'battle_judged':
            card = (payload.get('cards') or {}).get(self.game.me) or {}
            if card.get('card_code') == self.code and (payload.get('result') or {}).get(self.game.me) in ('hit', 'counter'):
                self.reach(1)


class AllInCharge(LandInBattle):
    code = STORMBRINGER


class ChargeAndRelease(LandInBattle):
    code = OVERWHELMING_RELEASE


class Teabagging(Feat):
    """델피: 한 턴에 다운 스탠스가 생긴 횟수와 풀린 횟수 가운데 많은 쪽"""

    def __init__(self, game):
        super().__init__(game)
        self.times = Counter()

    def event(self, kind, actor, payload):
        if kind in ('state_gained', 'state_lost') and actor == self.game.me and payload.get('state') == 'down_stance':
            if not payload.get('reapplied'):
                self.times[self.game.turn, kind] += 1
                self.reach(self.times[self.game.turn, kind])


class CallingCards(Feat):
    """키스: 루멘 존에 올린 예고장의 코드"""

    def __init__(self, game):
        super().__init__(game)
        self.value = []

    def state(self):
        placed = {card.get('code') for card in self.game.zones['lumen'].values()} & CALLING_CARDS
        if not placed <= set(self.value):
            self.value = sorted({*self.value, *placed})


class NightOfExecution(Feat):
    """울프: 상대 체력이 ``EXECUTION_HP``일 때 처형의 밤을 발동하고 그 턴에 이겼는지"""

    used = None

    def event(self, kind, actor, payload):
        if (
            kind == 'card_moved' and actor == self.game.me and payload.get('card_code') == NIGHT_OF_EXECUTION
            and (payload.get('from_zone'), payload.get('to_zone')) == ('ultimate', 'break')
            and self.game.hp.get(self.game.foe) == EXECUTION_HP
        ):
            self.used = self.game.turn

    def finish(self):
        if self.game.won and self.used == self.game.turn:
            self.reach(1)


class EndlessShow(Feat):
    """비올라: 엔드리스 발라레로 레디 페이즈를 다시 진행하며 이어진 배틀의 수"""

    turn = battles = 0
    used = again = False

    def event(self, kind, actor, payload):
        if self.turn != self.game.turn:
            self.turn, self.battles, self.used, self.again = self.game.turn, 0, False, False
        if kind == 'card_moved' and actor == self.game.me and payload.get('to_zone') == 'battle':
            self.used = self.used or payload.get('card_code') == ENDLESS_BALLARE
        elif kind == 'phase_restarted':
            self.used, self.again = False, self.used
        elif kind == 'battle_revealed':
            self.battles = self.battles + 1 if self.again else 1
            self.again = False
            if self.battles > 1:
                self.reach(self.battles)


class Blackout(Feat):
    """레브: 자신이 상쇄한 상대 공격의 위치(상단·중단·하단) 종류"""

    def __init__(self, game):
        super().__init__(game)
        self.positions = set()

    def event(self, kind, actor, payload):
        if kind != 'battle_judged' or (payload.get('result') or {}).get(self.game.me) != 'clash':
            return
        cards, speed = payload.get('cards') or {}, payload.get('speed') or {}
        mine, theirs = cards.get(self.game.me) or {}, cards.get(self.game.foe) or {}
        # 결과는 양쪽 모두 상쇄로 남는다. 수비가 있으면 수비한 쪽, 공격끼리는 느린 쪽(속도 수가 큰 쪽)이 상쇄한 것이다.
        if '공격' in str(theirs.get('card_type') or '') and (
            '수비' in str(mine.get('card_type') or '') or _number(speed.get(self.game.me)) > _number(speed.get(self.game.foe))
        ):
            position = self.position(theirs)
            if position:
                self.positions.add(position)
                self.reach(len(self.positions))

    def position(self, played):
        known = self.game.cards.get(played.get('card_instance_id'))
        if known:
            return known.get('pos')
        # 판정과 함께 배틀이 끝나 상대 패로 돌아간 카드는 장면에 앞면으로 남지 않는다.
        from card.models import Card

        return Card.objects.filter(pk=played.get('card_id')).values_list('pos', flat=True).first()


class SaintRecovery(Feat):
    """리타: 빛의 루멘이 루멘 존에 있는 동안의 가장 높은 체력"""

    def state(self):
        if any(card.get('code') == LIGHT_LUMEN for card in self.game.zones['lumen'].values()):
            self.reach(self.game.hp.get(self.game.me, 0))


class Furnace(Feat):
    """린: 함께 가지고 있던 불씨의 수"""

    def event(self, kind, actor, payload):
        if kind == 'counter_changed' and actor == self.game.me and payload.get('counter') == 'ember':
            self.reach(_number(payload.get('count')))


class RussianRoulette(Feat):
    """요한: N.A.B.I를 한 번 쓰는 동안 맞힌 추측의 수"""

    def __init__(self, game):
        super().__init__(game)
        self.correct = Counter()

    def event(self, kind, actor, payload):
        if kind == 'card_guess_resolved' and payload.get('controller') == self.game.me and payload.get('correct'):
            if (payload.get('source_card') or {}).get('code') == NABI:
                use = self.game.turn, payload.get('source_card_instance_id')
                self.correct[use] += 1
                self.reach(self.correct[use])


class SpawningPool(Feat):
    """이제벨: 루멘 존에 함께 있던 거미 토큰의 수"""

    def state(self):
        self.reach(sum(card.get('code') == SPIDER for card in self.game.zones['lumen'].values()))


class TenLongtails(Feat):
    """이오몽: 한 게임에서 데미지 보정을 받지 않고 콤보에 쓴 기술의 수"""

    number = 1

    def event(self, kind, actor, payload):
        if kind == 'combo_started':
            self.number = 1
        elif kind == 'combo_card_used' and actor == self.game.me:
            self.number += 1
            # 예전 기록에는 보정을 무시했는지 적혀 있지 않다. 특성대로 3콤보까지 무시한 것으로 본다.
            self.value += bool(payload.get('penalty_ignored', self.number <= 3))


class DragonBalls(Feat):
    """키메라: 브레이크 존에 모인 캐릭터 마크의 종류. 야나르타쉬처럼 중립은 세지 않는다."""

    def state(self):
        marks = {
            card.get('original_character_id') or card.get('character_id')
            for card in self.game.zones['break'].values() if _is_technique(card)
        }
        self.reach(len(marks - {None, NEUTRAL_CHARACTER_ID}))


class OniFlashSpam(Feat):
    """무영: 한 턴에 상대에게 데미지를 준 횟수"""

    def __init__(self, game):
        super().__init__(game)
        self.hits = Counter()

    def event(self, kind, actor, payload):
        if _dealt(self.game, kind, actor, payload):
            self.hits[self.game.turn] += 1
            self.reach(self.hits[self.game.turn])


class MissileDrop(Feat):
    """핀프: 콤보 한 번에 데미지를 준 횟수(콤보를 연 공격과 도중의 효과 포함)"""

    hits, combo = 0, False

    def event(self, kind, actor, payload):
        if kind == 'battle_revealed' or kind == 'combo_ended':
            self.hits, self.combo = 0, False
        elif kind == 'combo_started':
            self.combo = actor == self.game.me
        elif _dealt(self.game, kind, actor, payload):
            self.hits += 1
        if self.combo:
            self.reach(self.hits)


class SoldOut(Feat):
    """CMYK: 뉴 싱글 토큰을 모두 브레이크하고 이겼는지"""

    def finish(self):
        broken = sum(card.get('code') == NEW_SINGLE for card in self.game.zones['break'].values())
        if self.game.won and broken >= NEW_SINGLES:
            self.reach(1)


class SoHigh(Feat):
    """미녕이: 하이텐션이었던 턴이 이어진 수. 하이텐션은 턴이 끝날 때 풀리므로 다음 턴에 다시 얻어야 이어진다."""

    last = streak = 0

    def event(self, kind, actor, payload):
        if kind == 'state_gained' and actor == self.game.me and payload.get('state') == 'high_tension':
            if self.game.turn != self.last:
                self.streak = self.streak + 1 if self.game.turn == self.last + 1 else 1
                self.last = self.game.turn
                self.reach(self.streak)


class Frozen(Feat):
    """부쿠키: 상대의 서리가 풀리지 않고 이어진 턴의 수(건 턴 포함)"""

    since = None

    def event(self, kind, actor, payload):
        if actor == self.game.foe and payload.get('state') == 'frost':
            if kind == 'state_gained' and self.since is None:
                self.since = self.game.turn
            elif kind == 'state_lost':
                self.since = None

    def state(self):
        if self.since is not None:
            self.reach(self.game.turn - self.since + 1)


def _dealt(game, kind, actor, payload):
    """내가 상대에게 준 데미지인지. 상대가 스스로 받은 데미지와 보호막이 모두 막은 데미지는 아니다."""
    return kind == 'damage_dealt' and actor == game.me and payload.get('target') == game.foe and _number(payload.get('amount')) > 0


class FullFrameCatch(Feat):
    """13FP를 가진 채 13속도 기술로 캐치한 횟수. 캐치를 선언하면 FP가 먼저 0이 되고, 이어서 그 기술이 배틀 존으로 간다."""

    fp = 0

    def event(self, kind, actor, payload):
        if actor != self.game.me:
            return
        if kind == 'fp_changed':
            self.fp = _number(payload.get('before')) if payload.get('source') == 'catch_declared' else 0
        elif kind == 'card_moved' and payload.get('reason') == 'catch':
            card = self.game.cards.get(payload.get('card_instance_id')) or {}
            self.value += self.fp == FULL_FRAME and _number(card.get('frame')) == FULL_FRAME
            self.fp = 0


class MindControl(Feat):
    """요한: 상대 패를 맞히는 추측을 한 번 이상 하고, 한 번도 틀리지 않고 이겼는지"""

    right = wrong = 0

    def event(self, kind, actor, payload):
        if kind == 'card_guess_resolved' and payload.get('controller') == self.game.me:
            self.right += bool(payload.get('correct'))
            self.wrong += not payload.get('correct')

    def finish(self):
        if self.game.character == YOHAN and self.game.won and self.right and not self.wrong:
            self.reach(1)


class SceneStealer(Feat):
    """씬 녹턴·쉐프레파라시옹의 효과로 연 콤보 타임에서 실제로 콤보를 낸 횟수"""

    opened = False

    def event(self, kind, actor, payload):
        if kind == 'combo_started':
            source = self.game.cards.get(payload.get('source_card_instance_id')) or {}
            self.opened = actor == self.game.me and bool(payload.get('special')) and source.get('code') in SCENE_STEALERS
        elif kind == 'combo_card_used' and actor == self.game.me and self.opened:
            self.value += 1
            self.opened = False
        elif kind == 'combo_ended':
            self.opened = False


# 캐릭터를 가리지 않고 남기는 기록 {highlights의 이름: 기록을 세는 것}
MARKS = {'full_frame': FullFrameCatch, 'mind_control': MindControl, 'scenes': SceneStealer}

# 캐릭터 id → (업적 key, 기록을 세는 것)
FEATS = {
    2: ('over_max', OverMax),
    3: ('all_in_charge', AllInCharge),
    4: ('teabagging', Teabagging),
    5: ('calling_cards', CallingCards),
    6: ('night_of_execution', NightOfExecution),
    7: ('endless_show', EndlessShow),
    8: ('charge_and_release', ChargeAndRelease),
    9: ('saint_recovery', SaintRecovery),
    10: ('blackout', Blackout),
    11: ('furnace', Furnace),
    12: ('russian_roulette', RussianRoulette),
    13: ('spawning_pool', SpawningPool),
    14: ('ten_longtails', TenLongtails),
    15: ('dragon_balls', DragonBalls),
    16: ('oni_flash_spam', OniFlashSpam),
    17: ('missile_drop', MissileDrop),
    19: ('sold_out', SoldOut),
    20: ('so_high', SoHigh),
    24: ('frozen', Frozen),
}


def _game(frames, side, winner):
    """그 자리에서 본 게임. 그 자리에서 본 장면이 없으면(AI) None."""
    views = [frame[side] for frame in frames if isinstance(frame.get(side), dict)]
    return Game(views, side, winner) if views else None


def play_marks(frames, side, winner=''):
    """플레이 도전의 기록 ``{이름: 수}``. 없던 일은 넣지 않는다."""
    values = {}
    for name, mark in MARKS.items():
        game = _game(frames, side, winner)
        value = game.read(mark(game)) if game else 0
        if value:
            values[name] = value
    return values


def character_feats(frames, side, winner=''):
    """그 자리의 캐릭터가 남긴 기록 ``{업적 key: 기록}``. 기록이 없거나 그 자리에서 본 장면이 없으면(AI) 빈 dict.

    ``winner``는 이긴 자리다. 마지막 장면이 게임이 끝나기 직전에 멈춘 기록이 있어 장면에서 읽지 않는다.
    """
    game = _game(frames, side, winner)
    if game is None:
        return {}
    if game.character not in FEATS:
        return {}
    key, feat = FEATS[game.character]
    value = game.read(feat(game))
    return {key: value} if value else {}
