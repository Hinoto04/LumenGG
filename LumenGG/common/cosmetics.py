"""프로필 패널과 카드 슬리브(뒷면) 목록.

모양은 CSS 배경 값으로 여기 한 곳에만 적는다. 마이페이지와 대전 클라이언트(play/)는 받은 값을 그대로 칠하므로,
패널·슬리브를 더하거나 고칠 때 이 파일만 바꾸면 된다. 값은 모두 코드에 적힌 상수라 사용자가 넣은 문자열이
스타일로 나가지 않는다.

- 패널: ``achievement``가 있으면 그 업적(``common.achievements``)을 이룬 사람만 쓴다.
- 슬리브: 누구나 쓴다. ``color-<캐릭터 id>``는 캐릭터 테마색 단색 뒷면이다.
- 계정에는 key만 저장한다(``UserData.panel``·``UserData.sleeve``). 사라진 key는 기본값으로 본다.
"""

import colorsys
import re
from dataclasses import dataclass

from django.templatetags.static import static

DEFAULT_PANEL = 'default'
DEFAULT_SLEEVE = 'default'
LUMEN_SLEEVE = 'lumen'
COLOR_SLEEVE = re.compile(r'^color-(\d{1,9})$')


@dataclass(frozen=True)
class Panel:
    key: str
    name: str
    accent: str
    background: str
    achievement: str = ''

    def payload(self):
        """화면에 보낼 값. 기본 패널은 배경이 비어 있고, 화면이 원래 모양을 쓴다."""
        return {'key': self.key, 'name': self.name, 'accent': self.accent, 'background': self.background}


PANELS = {panel.key: panel for panel in (
    Panel(DEFAULT_PANEL, '기본', '#e0b45b', ''),
    Panel(
        'blueprint', '설계도', '#7fb8ff',
        'radial-gradient(90% 160% at 85% 10%, rgba(120, 184, 255, .38), transparent 60%), '
        'repeating-linear-gradient(0deg, rgba(160, 205, 255, .16) 0 1px, transparent 1px 16px), '
        'repeating-linear-gradient(90deg, rgba(160, 205, 255, .16) 0 1px, transparent 1px 16px), '
        'linear-gradient(120deg, #0c2147, #17407c 60%, #1c4f92)',
        achievement='first_deck',
    ),
    Panel(
        'prism', '프리즘', '#f3b7ff',
        'linear-gradient(115deg, transparent 38%, rgba(255, 255, 255, .28) 44%, transparent 50%), '
        'linear-gradient(115deg, transparent 58%, rgba(255, 255, 255, .16) 63%, transparent 68%), '
        'linear-gradient(100deg, #4b1d6b, #a03a8c 28%, #d9724a 50%, #2f9e8f 74%, #2b5fb8)',
        achievement='deck_characters',
    ),
    Panel(
        'blossom', '벚꽃', '#ffc2d9',
        'radial-gradient(circle at 12% 28%, rgba(255, 226, 238, .55) 0 5px, transparent 6px), '
        'radial-gradient(circle at 34% 74%, rgba(255, 210, 228, .45) 0 4px, transparent 5px), '
        'radial-gradient(circle at 58% 22%, rgba(255, 235, 243, .5) 0 6px, transparent 7px), '
        'radial-gradient(circle at 74% 66%, rgba(255, 214, 230, .5) 0 5px, transparent 6px), '
        'radial-gradient(circle at 90% 34%, rgba(255, 240, 246, .55) 0 7px, transparent 8px), '
        'radial-gradient(80% 170% at 90% 100%, rgba(255, 176, 206, .5), transparent 65%), '
        'linear-gradient(120deg, #4f1f3b, #96426b 60%, #c4688f)',
        achievement='deck_likes',
    ),
    Panel(
        'arena', '투기장', '#ff9a62',
        'radial-gradient(70% 150% at 82% 115%, rgba(255, 150, 66, .7), transparent 65%), '
        'radial-gradient(50% 120% at 45% 120%, rgba(214, 60, 30, .6), transparent 70%), '
        'repeating-linear-gradient(90deg, rgba(0, 0, 0, .2) 0 2px, transparent 2px 38px), '
        'linear-gradient(180deg, #221013, #571b17)',
        achievement='first_battle',
    ),
    Panel(
        'storm', '번개', '#a9c4ff',
        'linear-gradient(104deg, transparent 60%, rgba(225, 235, 255, .85) 60.4%, transparent 61.4%), '
        'linear-gradient(76deg, transparent 71%, rgba(190, 210, 255, .7) 71.3%, transparent 72.1%), '
        'linear-gradient(112deg, transparent 84%, rgba(225, 235, 255, .6) 84.3%, transparent 85%), '
        'radial-gradient(60% 160% at 72% 30%, rgba(120, 130, 255, .6), transparent 70%), '
        'linear-gradient(120deg, #101229, #2b2a72 60%, #3f3795)',
        achievement='battle_50',
    ),
    Panel(
        'circuit', '회로', '#7df0d2',
        'radial-gradient(circle at 50% 50%, rgba(125, 240, 210, .6) 0 1.5px, transparent 2px) 0 0 / 24px 24px, '
        'linear-gradient(90deg, rgba(125, 240, 210, .2) 1px, transparent 1px) 12px 12px / 48px 48px, '
        'linear-gradient(0deg, rgba(125, 240, 210, .2) 1px, transparent 1px) 12px 12px / 48px 24px, '
        'radial-gradient(70% 160% at 88% 50%, rgba(60, 214, 178, .42), transparent 65%), '
        'linear-gradient(120deg, #06221f, #0d4a43)',
        achievement='ai_wins',
    ),
    Panel(
        'duel', '결투', '#ffd2c2',
        'linear-gradient(112deg, transparent 49.2%, rgba(255, 255, 255, .85) 49.6% 50.2%, transparent 50.6%), '
        'repeating-linear-gradient(112deg, rgba(255, 255, 255, .06) 0 4px, transparent 4px 18px), '
        'linear-gradient(112deg, #7d1b23 0, #b8332f 50%, #1f55a8 50%, #123062 100%)',
        achievement='pvp_wins',
    ),
    Panel(
        'stadium', '경기장', '#bff0ff',
        'conic-gradient(from 160deg at 20% -10%, transparent 0 8deg, rgba(220, 248, 255, .42) 12deg 18deg, transparent 24deg), '
        'conic-gradient(from 176deg at 62% -10%, transparent 0 8deg, rgba(220, 248, 255, .42) 12deg 18deg, transparent 24deg), '
        'conic-gradient(from 188deg at 92% -10%, transparent 0 8deg, rgba(220, 248, 255, .34) 12deg 18deg, transparent 24deg), '
        'radial-gradient(90% 60% at 60% 112%, rgba(98, 224, 170, .6), transparent 70%), '
        'linear-gradient(180deg, #0b2b45, #11606c)',
        achievement='tournament_join',
    ),
    Panel(
        'stage', '무대', '#ffcfa0',
        'radial-gradient(45% 150% at 68% 0%, rgba(255, 226, 170, .55), transparent 70%), '
        'repeating-linear-gradient(90deg, rgba(0, 0, 0, .34) 0, rgba(255, 130, 130, .14) 13px, rgba(0, 0, 0, .34) 26px), '
        'linear-gradient(180deg, #8f1830, #5a0f22)',
        achievement='tournament_host',
    ),
    Panel(
        'champion', '챔피언', '#fff0b8',
        'repeating-conic-gradient(from -3deg at 82% 50%, rgba(255, 246, 205, .3) 0 6deg, transparent 6deg 18deg), '
        'radial-gradient(50% 150% at 82% 50%, rgba(255, 240, 178, .75), transparent 70%), '
        'linear-gradient(120deg, #4c3208, #9c6c15 50%, #d9a637)',
        achievement='tournament_win',
    ),
)}


# 캐릭터 일러스트에서 뽑은 대표색을 서로 구별되게 다듬은 값. 목록에 없는 새 캐릭터는 DB의 color를 다듬어 쓴다.
# 요한·이오몽·미녕이·CMYK·부쿠키는 DB 색이 무채색이거나 서로 같아 옷·머리색에서 다시 골랐다.
CHARACTER_COLORS = {
    1: '#4f9a2c',   # 세츠메이
    2: '#55c98a',   # 니아
    3: '#d3332b',   # 루트
    4: '#1ea5b8',   # 델피
    5: '#e38f1c',   # 키스
    6: '#8195bd',   # 울프
    7: '#9a62dd',   # 비올라
    8: '#ee8fbe',   # 타오
    9: '#e8cd72',   # 리타
    10: '#6b2f8a',  # 레브
    11: '#ea5f24',  # 린
    12: '#9b9385',  # 요한
    13: '#97202f',  # 이제벨
    14: '#8ecdf0',  # 이오몽
    15: '#6d2c22',  # 키메라
    16: '#2f6196',  # 무영
    17: '#748a2e',  # 핀프
    19: '#c93f86',  # CMYK
    20: '#5f83e6',  # 미녕이
    24: '#d3dff2',  # 부쿠키
}


def _rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def _hex(rgb):
    return '#' + ''.join(f'{max(0, min(255, round(value))):02x}' for value in rgb)


def _mix(color, other, amount):
    return _hex(a + (b - a) * amount for a, b in zip(_rgb(color), _rgb(other)))


def readable_color(color):
    """검은 배틀 필드 위에서도 카드로 보이도록 너무 어둡거나 쨍한 색을 다듬는다."""
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', str(color or '')):
        return '#7d8794'
    hue, light, saturation = colorsys.rgb_to_hls(*(value / 255 for value in _rgb(color)))
    light = min(max(light, .34), .86)
    return _hex(value * 255 for value in colorsys.hls_to_rgb(hue, light, min(saturation, .72)))


def character_color(character_id, database_color=''):
    return CHARACTER_COLORS.get(int(character_id)) or readable_color(database_color)


def _color_sleeve(key, name, color):
    """단색 뒷면: 천 짜임 무늬와 위쪽 빛으로 질감을 주고, 밝은 테두리로 어두운 배경과 떼어 놓는다.

    길이는 em이라 카드 크기(글자 크기가 카드 폭을 따른다)에 맞춰 무늬도 함께 커지고 작아진다.
    """
    bright = sum(weight * value for weight, value in zip((.299, .587, .114), _rgb(color))) > 165
    return {
        'key': key,
        'name': name,
        'background': (
            'radial-gradient(120% 80% at 28% 6%, rgba(255, 255, 255, .34), transparent 58%), '
            'repeating-linear-gradient(45deg, rgba(255, 255, 255, .1) 0 .16em, transparent .16em .52em), '
            'repeating-linear-gradient(-45deg, rgba(0, 0, 0, .13) 0 .16em, transparent .16em .52em), '
            f'linear-gradient(160deg, {_mix(color, "#ffffff", .16)}, {color} 48%, {_mix(color, "#000000", .3)})'
        ),
        'border': _mix(color, '#ffffff', .62),
        'ink': 'rgba(24, 26, 38, .55)' if bright else 'rgba(255, 255, 255, .72)',
    }


def _fixed_sleeve(key):
    if key == LUMEN_SLEEVE:
        return {
            'key': LUMEN_SLEEVE,
            'name': '루멘콘덴서',
            'background': f'#000 url("{static("common/sleeves/lumen.webp")}") center / cover no-repeat',
            'border': '#d8a24e',
            'ink': '',
        }
    # 기본 슬리브는 배경이 비어 있고, 화면이 원래 뒷면(빗금과 L)을 그린다.
    return {'key': DEFAULT_SLEEVE, 'name': '기본', 'background': '', 'border': '', 'ink': ''}


def panel_for(key):
    return PANELS.get(key) or PANELS[DEFAULT_PANEL]


def sleeve_for(key, color=''):
    """슬리브 key → 화면 값. ``color``는 목록에 없는 캐릭터의 색(대전 문서에 남겨 둔 값)."""
    match = COLOR_SLEEVE.match(str(key or ''))
    if match:
        character_id = int(match.group(1))
        if character_id in CHARACTER_COLORS or color:
            return _color_sleeve(key, '', character_color(character_id, color))
        return _fixed_sleeve(DEFAULT_SLEEVE)
    return _fixed_sleeve(key)


def sleeve_choices(name_of=lambda character: character.name):
    """고를 수 있는 슬리브 전부. ``name_of``: 캐릭터 이름을 화면 언어로 옮기는 함수."""
    from card.models import Character

    rows = [_fixed_sleeve(DEFAULT_SLEEVE), _fixed_sleeve(LUMEN_SLEEVE)]
    for character in Character.objects.prefetch_related('translations').order_by('id'):
        rows.append(_color_sleeve(
            f'color-{character.pk}', name_of(character), character_color(character.pk, character.color),
        ))
    return rows


def sleeve_exists(key):
    from card.models import Character

    if key in (DEFAULT_SLEEVE, LUMEN_SLEEVE):
        return True
    match = COLOR_SLEEVE.match(str(key or ''))
    return bool(match) and Character.objects.filter(pk=int(match.group(1))).exists()


def user_data(user):
    from .models import UserData

    try:
        return user.data
    except UserData.DoesNotExist:
        return None


def player_card(user):
    """대전 문서에 남기는 플레이어 꾸미기(key만). 계정이 없으면 None이다.

    대전을 만들 때 한 번만 읽는다. 상태를 보낼 때마다 계정을 조회하지 않고, 대전 도중에는 모양이 바뀌지 않는다.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    data = user_data(user)
    card = {
        'name': user.get_username(),
        'panel': panel_for(data.panel if data else '').key,
        'sleeve': (data.sleeve if data else '') or DEFAULT_SLEEVE,
    }
    match = COLOR_SLEEVE.match(card['sleeve'])
    if match and int(match.group(1)) not in CHARACTER_COLORS:
        from card.models import Character

        card['sleeve_color'] = (
            Character.objects.filter(pk=int(match.group(1))).values_list('color', flat=True).first() or ''
        )
    if data and data.character:
        card['icon'] = data.character.icon_img or data.character.sd_img or ''
    return card


def player_card_view(card):
    """``player_card`` → 화면에 보낼 값 ``{name, icon, panel, sleeve}``."""
    if not isinstance(card, dict):
        return None
    return {
        'name': str(card.get('name') or ''),
        'icon': str(card.get('icon') or ''),
        'panel': panel_for(card.get('panel')).payload(),
        'sleeve': sleeve_for(card.get('sleeve'), card.get('sleeve_color') or ''),
    }
