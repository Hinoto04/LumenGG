"""꾸미기 선택지와 저장. 마이페이지(``profile_views``)와 앱(``mobile_api.profile``)이 함께 쓴다.

화면은 ``form``이 주는 칸을 순서대로 그리고, 고른 것을 ``{field: value}``로 돌려보낸다. 새 꾸미기는 여기에 칸을 더하면
웹과 앱에 함께 나온다. 열지 못한 것은 보내지 않는다. 업적 화면에서 달성 보상으로만 보인다.
"""

from card.models import Character

from .achievements import (
    MISSION, SLEEVE_KEYS, TUTOR, WIN, character_look_name, character_sleeve, characters_with_cosmetics, featured_choices,
    split_character_key, title_choices, unlocked_cosmetics,
)
from .cosmetics import BOARDS, DEFAULT_BOARD, DEFAULT_FRAME, DEFAULT_PANEL, DEFAULT_SLEEVE, FRAMES, FREE_SLEEVES, PANELS, sleeve_for, user_data
from .language import translated_character_field, ui_text
from .models import UserData

PICTURE_FIELDS = (('panel', PANELS, DEFAULT_PANEL), ('frame', FRAMES, DEFAULT_FRAME), ('board', BOARDS, DEFAULT_BOARD))
LOCKED = {
    'panel': '아직 열리지 않은 패널입니다.',
    'frame': '아직 열리지 않은 테두리입니다.',
    'board': '아직 열리지 않은 대전판입니다.',
    'sleeve': '아직 열리지 않은 슬리브입니다.',
    'title': '아직 얻지 못한 칭호입니다.',
    'featured': '아직 이루지 못한 업적입니다.',
}


class CustomizationError(ValueError):
    """화면에 그대로 보일 메시지(한국어 원문)."""


def options(user, language):
    """고를 수 있는(열린) 꾸미기 ``{panels, frames, boards, sleeves}``."""
    unlocked = unlocked_cosmetics(user)
    characters = characters_with_cosmetics()
    known = {character.pk: character for character in characters}

    def name(item):
        character = known.get(getattr(item, 'character', 0))
        return character_look_name(split_character_key(item.achievement)[0], character, language) if character else ui_text(item.name, language)

    return {
        **{
            f'{kind}s': [{**item.payload(), 'name': name(item)} for item in items.values() if item.key in unlocked[kind]]
            for kind, items, _ in PICTURE_FIELDS
        },
        'sleeves': [{**look, 'name': ui_text(look['name'], language)} for look in map(sleeve_for, FREE_SLEEVES)] + [
            character_sleeve(kind, character, language)
            for character in characters for kind in (WIN, MISSION, TUTOR)
            if SLEEVE_KEYS[kind](character.pk) in unlocked['sleeve']
        ],
    }


def selection(user):
    """지금 쓰는 것. 사라졌거나 열려 있지 않은 것은 기본으로 본다."""
    data = user_data(user)
    unlocked = unlocked_cosmetics(user)

    def chosen(kind, fallback):
        return getattr(data, kind) if data and getattr(data, kind) in unlocked[kind] else fallback

    return {
        **{kind: chosen(kind, fallback) for kind, _, fallback in PICTURE_FIELDS},
        'sleeve': chosen('sleeve', DEFAULT_SLEEVE),
        'title': chosen('title', ''),
        'featured': data.featured if data else '',
        'character': data.character if data else None,
        'character_sleeves': {
            key: sleeve for key, sleeve in ((data.character_sleeves if data else None) or {}).items() if sleeve in unlocked['sleeve']
        },
    }


def form(user, language):
    """꾸미기 화면의 칸 목록(선호 캐릭터는 화면마다 고르는 방법이 달라 뺀다).

    ``type``: select(목록에서 하나), swatches(견본에서 하나, ``shape``은 wide·face·card), characters(캐릭터마다 하나)
    """
    chosen, looks = selection(user), options(user, language)

    def text(value):
        return ui_text(value, language)

    def field(name, kind, title, note, choices, **extra):
        return {'field': name, 'type': kind, 'title': text(title), 'note': text(note), 'value': chosen[name], 'options': choices, **extra}

    def select(name, title, note, empty, choices):
        rows = [{'key': '', 'name': text(empty)}, *choices]
        known = chosen[name] if any(row['key'] == chosen[name] for row in rows) else ''
        return field(name, 'select', title, note, rows) | {'value': known}

    fields = [
        select(
            'title', '칭호', '프로필의 이름 위에 보입니다. 업적을 이루면 얻습니다.', '칭호 없음',
            title_choices(unlocked_cosmetics(user)['title'], language),
        ),
        select(
            'featured', '대표 업적', '프로필에 자랑할 업적 하나를 고릅니다. 단계가 오르면 함께 바뀝니다.', '대표 업적 없음',
            featured_choices(user, language),
        ),
        field('panel', 'swatches', '프로필 패널', '마이페이지와 시뮬레이터의 내 체력 패널에 보입니다.', looks['panels'], shape='wide'),
        field('frame', 'swatches', '초상 테두리', '프로필과 시뮬레이터에서 얼굴 둘레에 보입니다.', looks['frames'], shape='face'),
        field('board', 'swatches', '대전판', '시뮬레이터에서 내 쪽 필드의 바닥으로 보입니다. 상대에게도 보입니다.', looks['boards'], shape='wide'),
        field('sleeve', 'swatches', '카드 슬리브', '시뮬레이터에서 내 카드의 뒷면으로 보입니다. 상대에게도 보입니다.', looks['sleeves'], shape='card'),
        field(
            'character_sleeves', 'characters', '캐릭터별 슬리브', '캐릭터마다 다른 슬리브를 쓸 수 있습니다. 고르지 않은 캐릭터는 위에서 고른 슬리브를 씁니다.',
            [{'key': '', 'name': text('위에서 고른 슬리브')}, *looks['sleeves']],
            characters=[
                {'id': item.pk, 'name': translated_character_field(item, language, 'name'), 'icon': item.icon_img or item.sd_img or '', 'tilted': bool(item.icon_img)}
                for item in characters_with_cosmetics()
            ],
        ),
    ]
    # 고를 것이 기본뿐인 칸(아직 그림이 없거나 하나도 열지 못한 대전판·테두리)은 보이지 않는다.
    return [item for item in fields if item['field'] not in ('frame', 'board') or len(item['options']) > 1]


def _character(value):
    text = str(value)
    character = Character.objects.filter(pk=int(text)).first() if text.isdigit() and len(text) < 10 else None
    if character is None:
        raise CustomizationError('고를 수 없는 캐릭터입니다.')
    return character


def _character_sleeves(value, unlocked):
    """``{캐릭터 id: 슬리브 key}``. 빈 key는 그 캐릭터의 선택을 지운다."""
    if not isinstance(value, dict):
        raise CustomizationError(LOCKED['sleeve'])
    chosen = {str(character): sleeve for character, sleeve in value.items() if sleeve}
    if any(not isinstance(sleeve, str) or sleeve not in unlocked for sleeve in chosen.values()):
        raise CustomizationError(LOCKED['sleeve'])
    if chosen.keys() - {str(item.pk) for item in characters_with_cosmetics()}:
        raise CustomizationError('고를 수 없는 캐릭터입니다.')
    return chosen


def save(user, **values):
    """준 것만 함께 저장한다. 열지 못한 것이나 없는 값이 하나라도 있으면 아무것도 바꾸지 않는다.

    ``panel, frame, board, sleeve, title, featured``는 key, ``character_id``는 선호 캐릭터(비우면 없음),
    ``character_sleeves``는 ``{캐릭터 id: 슬리브 key}`` 전체다.
    """
    unlocked = unlocked_cosmetics(user)
    unlocked['title'] = {'', *unlocked['title']}
    changes = {}
    for name in ('panel', 'frame', 'board', 'sleeve', 'title'):
        if name in values:
            if not isinstance(values[name], str) or values[name] not in unlocked[name]:
                raise CustomizationError(LOCKED[name])
            changes[name] = values[name]
    if 'featured' in values:
        if values['featured'] not in {'', *(item['key'] for item in featured_choices(user, 'ko'))}:
            raise CustomizationError(LOCKED['featured'])
        changes['featured'] = values['featured']
    if 'character_id' in values:
        changes['character'] = None if values['character_id'] in (None, '') else _character(values['character_id'])
    if 'character_sleeves' in values:
        changes['character_sleeves'] = _character_sleeves(values['character_sleeves'], unlocked['sleeve'])
    if changes:
        UserData.objects.update_or_create(user=user, defaults=changes)
