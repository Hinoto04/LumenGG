"""카드 검색창에 글자로 적은 조건("5 상단 손")을 읽는다.

띄어쓰기로 나눈 낱말이 조건이면 조건으로, 아니면 카드명 검색어로 쓴다. 앱의 ``mobile/src/card-query.ts``,
대전 클라이언트의 ``play/src/cardQuery.ts``와 같은 규칙이고, 셋 모두 ``docs/card-query-cases.json``으로 확인한다.

- 속도: ``5``, ``5속``, ``속도 5``, ``5이상``, ``8 이하``, ``5~7``
- 대미지: ``대미지400``, ``400대미지``, ``400이상``(세 자리부터는 대미지. 숫자만 적은 세 자리는 카드 번호로 본다)
- 판정 상단·중단·하단, 부위 손·발·잔향, 종류 공격·수비·특수·특성·토큰, 얼티밋
- 특수 판정 회피·상쇄·그랩. ``상단 회피``처럼 판정 바로 뒤의 회피·상쇄는 그 판정의 특수 판정으로 본다.
- 같은 갈래의 낱말이 여럿이면 그중 하나만 맞아도 되고(``상단 중단``), 다른 갈래끼리는 모두 맞아야 한다.
"""
import re
import unicodedata
from dataclasses import dataclass, field


WORDS = {
    'pos': {
        '상단': ('상단', 'high', '上段'),
        '중단': ('중단', 'mid', '中段'),
        '하단': ('하단', 'low', '下段'),
    },
    'body': {
        '손': ('손', 'hand', '手'),
        '발': ('발', 'foot', '足'),
        '잔향': ('잔향', 'echo', '残響'),
    },
    'type': {
        '공격': ('공격', 'attack', '攻撃'),
        '수비': ('수비', '방어', 'defense', '防御'),
        '특수': ('특수', 'special', '特殊'),
        '특성': ('특성', 'passive', '特性'),
        '토큰': ('토큰', 'token', 'トークン'),
    },
    'ultimate': {'얼티밋': ('얼티밋', 'ultimate', 'アルティメット')},
    'special': {
        '회피': ('회피', 'dodge', '回避'),
        '상쇄': ('상쇄', 'clash', '相殺'),
        '그랩': ('그랩', '잡기', 'grab', '投げ'),
    },
}
_LOOKUP = {
    unicodedata.normalize('NFKC', word).casefold(): (kind, value)
    for kind, values in WORDS.items()
    for value, words in values.items()
    for word in words
}
_FRAME = '속도|속|speed|速度'
_DAMAGE = '대미지|데미지|damage|ダメージ'
_UNIT = f'{_FRAME}|{_DAMAGE}'
_COMPARE = r'이상|이하|以上|以下|\+'
_IS_UNIT = re.compile(rf'^(?:{_UNIT})$')
_IS_SUFFIX = re.compile(rf'^(?:{_UNIT})?(?:{_COMPARE})?$')
_NUMBER = re.compile(rf'^({_UNIT})?(\d{{1,4}})(?:[~\-–](\d{{1,4}}))?({_UNIT})?({_COMPARE})?$')


@dataclass
class NumberFilter:
    exact: set = field(default_factory=set)
    minimum: int | None = None
    maximum: int | None = None

    def __bool__(self):
        return bool(self.exact) or self.minimum is not None or self.maximum is not None

    def matches(self, value):
        if not self:
            return True
        return (
            value is not None
            and (not self.exact or value in self.exact)
            and (self.minimum is None or value >= self.minimum)
            and (self.maximum is None or value <= self.maximum)
        )


@dataclass
class CardQuery:
    text: str = ''
    frame: NumberFilter = field(default_factory=NumberFilter)
    damage: NumberFilter = field(default_factory=NumberFilter)
    pos: set = field(default_factory=set)
    body: set = field(default_factory=set)
    type: set = field(default_factory=set)
    special: set = field(default_factory=set)
    ultimate: bool = False

    @property
    def has_filters(self):
        return bool(self.frame or self.damage or self.pos or self.body or self.type or self.special or self.ultimate)

    def matches_filters(self, card):
        special = card.special or ''
        return (
            self.frame.matches(card.frame)
            and self.damage.matches(card.damage)
            and (not self.pos or card.pos in self.pos)
            and (not self.body or card.body in self.body)
            and (not self.type or any(value in (card.type or '') for value in self.type))
            and (not self.ultimate or bool(card.ultimate))
            # '상•중•하단 회피'처럼 줄여 적은 카드가 있어 판정은 첫 글자로 찾는다.
            and (not self.special or any(pos[:1] in special and kind in special for pos, kind in self.special))
        )


def _read_number(token, query):
    if not _valid_number(token):
        return False
    label, low, high, unit, compare = _NUMBER.match(token).groups()
    label = label or unit
    if label:
        target = query.damage if re.fullmatch(_DAMAGE, label) else query.frame
    elif max(len(low), len(high or '')) <= 2:
        target = query.frame
    elif high or compare:
        target = query.damage
    else:
        return False
    if high:
        target.minimum, target.maximum = sorted((int(low), int(high)))
    elif compare in ('이상', '以上', '+'):
        target.minimum = int(low)
    elif compare:
        target.maximum = int(low)
    else:
        target.exact.add(int(low))
    return True


def _valid_number(token):
    found = _NUMBER.match(token)
    return bool(found) and not (found[1] and found[4]) and not (found[3] and found[5])


def _join_numbers(tokens):
    """띄어 쓴 '속도 5', '5 이상', '400 대미지 이하'를 한 낱말로 붙인다."""
    joined = []
    for index, token in enumerate(tokens):
        following = tokens[index + 1] if index + 1 < len(tokens) else ''
        last = joined[-1] if joined else ''
        label = bool(_IS_UNIT.match(last)) and token[0].isdigit()
        # '5 대미지 400'의 대미지는 뒤 숫자의 이름이다.
        suffix = bool(_IS_SUFFIX.match(token)) and not (_IS_UNIT.match(token) and following[:1].isdigit())
        if last and (label or (suffix and _valid_number(last))) and _valid_number(last + token):
            joined[-1] += token
        else:
            joined.append(token)
    return joined


def parse_card_query(text):
    query = CardQuery()
    rest, previous_pos = [], None
    for token in _join_numbers(unicodedata.normalize('NFKC', str(text or '')).casefold().split()):
        kind, value = _LOOKUP.get(token, (None, None))
        pos, previous_pos = previous_pos, None
        if kind == 'special':
            if pos and value in ('회피', '상쇄'):
                query.special.add((pos, value))
                query.pos.discard(pos)
            else:
                query.special.add(('', value))
        elif kind == 'ultimate':
            query.ultimate = True
        elif kind:
            getattr(query, kind).add(value)
            if kind == 'pos':
                previous_pos = value
        elif not _read_number(token, query):
            rest.append(token)
    query.text = ' '.join(rest)
    return query
