"""사람이 정리한 캐릭터별 콤보 루트(``docs/characters/combos/<캐릭터>.toml``)를 읽고 검사한다.

형식은 ``docs/characters/combos/README.md``. 루트의 한 칸은 다음 중 하나다.

- 카드 이름: ``"퀵 악센트"``
- 카드 조건: ``"10속도"``, ``"중단 공격"``, ``"9~11속도 하단"``, ``"#콤보 시동기"``
- 카드 이름 + 조건: ``"퀵 악센트 (6속도)"`` — 그 카드를 그 조건으로 쓸 때만
- 여러 후보: ``"더스트 스윕 | 푸에테 앙 루멘"`` — 하나만 맞으면 된다

여기서는 글을 구조로 바꾸고 틀린 곳을 찾기만 한다. AI는 이것을 옮긴 ``ai_combo_routes.json``을 ``ai_combo.py``로 쓴다.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

POSITIONS = ('상단', '중단', '하단')
CARD_TYPES = ('공격', '수비', '특수')
ANY_CARD = '아무 카드'
# 공용 카드(스탠딩 가드, 에어 슬래시 킥 등)는 캐릭터 1(세츠메이) 소속으로 들어 있고 모든 캐릭터가 쓴다.
COMMON_CHARACTER_ID = 1
# 키메라는 다른 캐릭터의 공격 기술(얼티밋 제외)을 덱에 넣는다(특성 「하요트 하 코데쉬」).
CHIMERA_CHARACTER_ID = 15

_SPEED = re.compile(r'^(\d+)(?:~(\d+))?속도$')
_SPEED_BOUND = re.compile(r'^(\d+)속도(이하|이상)$')
_NAME_WITH_CONDITION = re.compile(r'^(.+?)\s*\((.+)\)$')


class ComboBookError(ValueError):
    pass


@dataclass
class CardCondition:
    speed_min: int | None = None
    speed_max: int | None = None
    positions: tuple[str, ...] = ()
    card_types: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()

    def is_empty(self) -> bool:
        return not (self.speed_min or self.speed_max or self.positions or self.card_types or self.keywords)

    def describe(self) -> str:
        parts = []
        if self.speed_min is not None and self.speed_min == self.speed_max:
            parts.append(f'{self.speed_min}속도')
        elif self.speed_min is not None or self.speed_max is not None:
            parts.append(f"{self.speed_min or ''}~{self.speed_max or ''}속도")
        parts += list(self.positions) + list(self.card_types) + [f'#{k}' for k in self.keywords]
        return ' '.join(parts) or ANY_CARD


@dataclass
class StepOption:
    """한 칸의 후보 하나. ``codes``가 비면 조건만 보는 칸이다."""

    codes: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    condition: CardCondition = field(default_factory=CardCondition)

    def describe(self) -> str:
        name = ' / '.join(self.names)
        if name and not self.condition.is_empty():
            return f'{name} ({self.condition.describe()})'
        return name or self.condition.describe()


@dataclass
class ComboRoute:
    name: str
    route: list[list[StepOption]]
    conditions: list[str] = field(default_factory=list)
    note: str = ''


@dataclass
class ComboBook:
    character: str
    character_id: int | None
    combos: list[ComboRoute]


def parse_condition(text: str) -> CardCondition:
    """``"9~11속도 하단 공격"`` 같은 카드 조건을 읽는다. 모르는 말이 있으면 오류."""
    condition = CardCondition()
    text = text.strip()
    if text == ANY_CARD:
        return condition
    tokens = text.replace('속도 이하', '속도이하').replace('속도 이상', '속도이상').split()
    positions, card_types, keywords = [], [], []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.startswith('#'):
            # 키워드는 띄어쓰기를 포함할 수 있다("#콤보 시동기"): 다음 조건 말까지 이어 붙인다.
            words = [token[1:]]
            while index + 1 < len(tokens) and not _is_condition_word(tokens[index + 1]):
                index += 1
                words.append(tokens[index])
            keyword = ' '.join(words).strip()
            if not keyword:
                raise ComboBookError(f'키워드가 비었습니다: "{text}"')
            keywords.append(keyword)
        elif match := _SPEED.match(token):
            low = int(match.group(1))
            high = int(match.group(2) or low)
            if high < low:
                raise ComboBookError(f'속도 범위가 거꾸로입니다: "{token}"')
            condition.speed_min, condition.speed_max = low, high
        elif match := _SPEED_BOUND.match(token):
            if match.group(2) == '이하':
                condition.speed_max = int(match.group(1))
            else:
                condition.speed_min = int(match.group(1))
        elif token in POSITIONS:
            positions.append(token)
        elif token in CARD_TYPES:
            card_types.append(token)
        else:
            raise ComboBookError(
                f'알 수 없는 조건 "{token}" ("{text}"). 카드 이름이라면 이름이 정확한지 확인하세요. '
                '조건으로 쓸 수 있는 말: N속도, N~M속도, N속도 이하/이상, 상단·중단·하단, 공격·수비·특수, #키워드, 아무 카드'
            )
        index += 1
    condition.positions = tuple(positions)
    condition.card_types = tuple(card_types)
    condition.keywords = tuple(keywords)
    return condition


def _is_condition_word(token: str) -> bool:
    return bool(
        token.startswith('#') or _SPEED.match(token) or _SPEED_BOUND.match(token)
        or token in POSITIONS or token in CARD_TYPES
    )


def parse_step(text: str, cards_by_name: dict[str, dict[str, Any]]) -> list[StepOption]:
    if not isinstance(text, str) or not text.strip():
        raise ComboBookError('루트 칸이 비었습니다.')
    options = []
    for part in text.split('|'):
        part = part.strip()
        if not part:
            raise ComboBookError(f'"|" 앞뒤가 비었습니다: "{text}"')
        options.append(_parse_option(part, cards_by_name))
    return options


def _parse_option(text: str, cards_by_name: dict[str, dict[str, Any]]) -> StepOption:
    if text in cards_by_name:
        return StepOption(codes=(cards_by_name[text]['code'],), names=(text,))
    match = _NAME_WITH_CONDITION.match(text)
    if match and match.group(1).strip() in cards_by_name:
        name = match.group(1).strip()
        return StepOption(
            codes=(cards_by_name[name]['code'],), names=(name,), condition=parse_condition(match.group(2)),
        )
    return StepOption(condition=parse_condition(text))


def parse_book(spec: dict[str, Any], cards: dict[str, dict[str, Any]], characters: dict[str, Any] | None = None,
               ) -> tuple[ComboBook, list[str]]:
    """TOML 내용을 읽는다. ``(책, 오류 목록)``을 돌려준다. 오류가 있는 콤보는 책에서 뺀다."""
    errors: list[str] = []
    character = str(spec.get('character') or '').strip()
    character_id = None
    for key, value in (characters or {}).items():
        if (value or {}).get('name') == character:
            character_id = int(key)
    if characters is not None and character_id is None:
        errors.append(f'캐릭터 "{character}"를 찾을 수 없습니다.')
    cards_by_name = {card['name']: card for card in cards.values() if card.get('name')}
    combos = []
    for index, raw in enumerate(spec.get('combo') or [], start=1):
        label = f"{index}번 콤보 \"{(raw or {}).get('name') or ''}\""
        try:
            combos.append(_parse_combo(raw, cards_by_name, character_id))
        except ComboBookError as error:
            errors.append(f'{label}: {error}')
    return ComboBook(character=character, character_id=character_id, combos=combos), errors


def _parse_combo(raw: dict[str, Any], cards_by_name: dict[str, dict[str, Any]], character_id: int | None,
                 ) -> ComboRoute:
    unknown = set(raw) - {'name', 'condition', 'route', 'note'}
    if unknown:
        raise ComboBookError(f"모르는 항목: {', '.join(sorted(unknown))} (name·condition·route·note만 씁니다)")
    name = str(raw.get('name') or '').strip()
    if not name:
        raise ComboBookError('name(콤보 이름)이 비었습니다.')
    route_text = raw.get('route')
    if not isinstance(route_text, list) or not route_text:
        raise ComboBookError('route(콤보 루트)는 한 칸 이상의 목록이어야 합니다.')
    route = []
    for position, step in enumerate(route_text, start=1):
        try:
            options = parse_step(step, cards_by_name)
        except ComboBookError as error:
            raise ComboBookError(f'{position}번째 칸: {error}') from None
        for option in options:
            for card_name in option.names:
                card = cards_by_name[card_name]
                owner = card.get('character_id')
                borrowed = (
                    character_id == CHIMERA_CHARACTER_ID and card.get('type') == '공격' and not card.get('ultimate')
                )
                if character_id is not None and owner not in (None, COMMON_CHARACTER_ID, character_id) and not borrowed:
                    raise ComboBookError(f'{position}번째 칸: "{card_name}"는 다른 캐릭터의 카드입니다.')
        route.append(options)
    condition = raw.get('condition') or []
    if isinstance(condition, str):
        condition = [condition]
    if not isinstance(condition, list) or not all(isinstance(item, str) for item in condition):
        raise ComboBookError('condition(조건)은 글 하나 또는 글 목록이어야 합니다.')
    note = raw.get('note') or ''
    if not isinstance(note, str):
        raise ComboBookError('note(비고)는 글이어야 합니다.')
    return ComboRoute(name=name, route=route, conditions=[c.strip() for c in condition if c.strip()], note=note.strip())


def load_book(path: Path, cards: dict[str, dict[str, Any]], characters: dict[str, Any] | None = None,
              ) -> tuple[ComboBook, list[str]]:
    try:
        spec = tomllib.loads(path.read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as error:
        return ComboBook(character=path.stem, character_id=None, combos=[]), [f'TOML 형식 오류: {error}']
    book, errors = parse_book(spec, cards, characters)
    if book.character and book.character != path.stem:
        errors.append(f'파일 이름({path.stem})과 character("{book.character}")가 다릅니다.')
    return book, errors


def option_data(option: StepOption) -> dict[str, Any]:
    """AI용 파일에 넣는 후보 하나. 비어 있는 조건은 뺀다."""
    condition = option.condition
    data = {
        'codes': list(option.codes), 'speed_min': condition.speed_min, 'speed_max': condition.speed_max,
        'positions': list(condition.positions), 'types': list(condition.card_types), 'keywords': list(condition.keywords),
    }
    return {key: value for key, value in data.items() if value not in (None, [])}


def source_digest(path: Path) -> str:
    """콤보 파일의 콤보 내용 지문. 주석·비고만 고치면 바뀌지 않는다."""
    combos = tomllib.loads(path.read_text(encoding='utf-8')).get('combo') or []
    text = '\n'.join(f"{combo.get('name')}:{combo.get('route')}" for combo in combos)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]
