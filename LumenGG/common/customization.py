"""꾸미기 선택지와 저장. 마이페이지(``profile_views``)와 앱(``mobile_api.profile``)이 함께 쓴다."""

from card.models import Character

from .achievements import MISSION, SLEEVE_KEYS, WIN, character_sleeve, characters_with_cosmetics, unlocked_cosmetics
from .cosmetics import DEFAULT_PANEL, DEFAULT_SLEEVE, FREE_SLEEVES, PANELS, sleeve_for, user_data
from .language import ui_text
from .models import UserData


class CustomizationError(ValueError):
    """화면에 그대로 보일 메시지(한국어 원문)."""


def options(user, language):
    """고를 수 있는(열린) 패널과 슬리브. 열지 못한 것은 보내지 않는다. 업적 화면에서 달성 보상으로만 보인다."""
    panels, sleeves = unlocked_cosmetics(user)
    return {
        'panels': [
            {**panel.payload(), 'name': ui_text(panel.name, language)} for panel in PANELS.values() if panel.key in panels
        ],
        'sleeves': [{**look, 'name': ui_text(look['name'], language)} for look in map(sleeve_for, FREE_SLEEVES)] + [
            character_sleeve(kind, character, language)
            for character in characters_with_cosmetics() for kind in (WIN, MISSION)
            if SLEEVE_KEYS[kind](character.pk) in sleeves
        ],
    }


def selection(user):
    """지금 쓰는 ``{panel, sleeve, character}``. 사라졌거나 열려 있지 않은 패널·슬리브는 기본으로 본다."""
    data = user_data(user)
    panels, sleeves = unlocked_cosmetics(user)
    return {
        'panel': data.panel if data and data.panel in panels else DEFAULT_PANEL,
        'sleeve': data.sleeve if data and data.sleeve in sleeves else DEFAULT_SLEEVE,
        'character': data.character if data else None,
    }


def save(user, *, panel, sleeve, character_id):
    """세 가지를 함께 저장한다. 열지 못한 것이나 없는 값이 있으면 아무것도 바꾸지 않는다."""
    character = None
    if character_id not in (None, ''):
        text = str(character_id)
        character = Character.objects.filter(pk=int(text)).first() if text.isdigit() and len(text) < 10 else None
        if character is None:
            raise CustomizationError('고를 수 없는 캐릭터입니다.')
    panels, sleeves = unlocked_cosmetics(user)
    if not isinstance(panel, str) or panel not in panels:
        raise CustomizationError('아직 열리지 않은 패널입니다.')
    if not isinstance(sleeve, str) or sleeve not in sleeves:
        raise CustomizationError('아직 열리지 않은 슬리브입니다.')
    UserData.objects.update_or_create(
        user=user, defaults={'panel': panel, 'sleeve': sleeve, 'character': character},
    )
