"""프로필 패널과 카드 슬리브(뒷면) 목록.

모양은 CSS 배경 값으로 여기 한 곳에만 적는다. 마이페이지와 대전 클라이언트(play/)는 받은 값을 그대로 칠하므로,
패널·슬리브를 더하거나 고칠 때 이 파일만 바꾸면 된다. 값은 모두 코드에 적힌 상수라 사용자가 넣은 문자열이
스타일로 나가지 않는다.

- 패널: ``achievement``가 있으면 그 업적(``common.achievements``)을 이룬 사람만 쓴다.
- 슬리브: 기본과 루멘콘덴서는 누구나 쓴다. ``color-<캐릭터 id>``(테마색 단색)는 그 캐릭터 숙련(5승), ``art-<캐릭터 id>``
  (카드 일러스트)는 그 캐릭터 미션을 이루면 열린다.
- 열지 못한 것은 꾸미기 화면에 나오지 않고, 업적 화면에서 달성 보상으로만 보인다.
- 계정에는 key만 저장한다(``UserData.panel``·``UserData.sleeve``). 사라진 key는 기본값으로 본다.
"""

import colorsys
import re
from dataclasses import dataclass

from django.templatetags.static import static

DEFAULT_PANEL = 'default'
DEFAULT_SLEEVE = 'default'
LUMEN_SLEEVE = 'lumen'
FREE_SLEEVES = (DEFAULT_SLEEVE, LUMEN_SLEEVE)
COLOR_SLEEVE = re.compile(r'^color-(\d{1,9})$')
ART_SLEEVE = re.compile(r'^art-(\d{1,9})$')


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


def _panel_bg(filename, base_color):
    return f'url("{static(f"common/panels/{filename}")}") right center / cover no-repeat {base_color}'


def _lcdcs_panel_bg(edition, base_color):
    # 로고는 폭을 기준으로 줄인다. 높이로 맞추면 휴대폰의 좁은 프로필에서 닉네임과 겹친다.
    return (
        f'url("{static(f"common/panels/new_lcdcs_{edition}_mark.webp")}") right 4% center / min(40%, 214px) auto no-repeat, '
        f'{_panel_bg(f"new_lcdcs_{edition}_bg.webp", base_color)}'
    )


PANELS = {panel.key: panel for panel in (
    Panel(DEFAULT_PANEL, '기본', '#e0b45b', ''),
    Panel('blueprint', '설계도', '#7fb8ff', _panel_bg('blueprint.webp', '#07132c'), achievement='first_deck'),
    Panel('prism', '프리즘', '#f3b7ff', _panel_bg('prism.webp', '#11081c'), achievement='deck_characters'),
    Panel('blossom', '벚꽃', '#ffc2d9', _panel_bg('blossom.webp', '#210c1b'), achievement='deck_likes'),
    Panel('arena', '투기장', '#ff9a62', _panel_bg('arena.webp', '#120909'), achievement='first_battle'),
    Panel('storm', '번개', '#a9c4ff', _panel_bg('storm.webp', '#080b19'), achievement='battle_50'),
    Panel('circuit', '회로', '#7df0d2', _panel_bg('circuit.webp', '#041413'), achievement='ai_wins'),
    Panel('duel', '결투', '#ffd2c2', _panel_bg('duel.webp', '#0c0c12'), achievement='pvp_wins'),
    Panel('stadium', '경기장', '#bff0ff', _panel_bg('stadium.webp', '#061926'), achievement='tournament_join'),
    Panel('stage', '무대', '#ffcfa0', _panel_bg('stage.webp', '#21070f'), achievement='tournament_host'),
    Panel('champion', '챔피언', '#fff0b8', _panel_bg('champion.webp', '#120c04'), achievement='tournament_win'),
    Panel('new_lcdcs_1', 'NEW LCDCS 1회', '#ffe3a3', _lcdcs_panel_bg(1, '#0b1012'), achievement='new_lcdcs_1'),
)}


# 대전에서 고를 수 없는 중립 카드용 캐릭터(세츠메이). 숙련 업적과 슬리브가 없다.
NEUTRAL_CHARACTER_ID = 1

# 캐릭터 일러스트에서 뽑은 대표색을 서로 구별되게 다듬은 값. 목록에 없는 새 캐릭터는 DB의 color를 다듬어 쓴다.
# 요한·이오몽·미녕이·CMYK·부쿠키는 DB 색이 무채색이거나 서로 같아 옷·머리색에서 다시 골랐다.
CHARACTER_COLORS = {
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

# 카드 일러스트 슬리브 그림(static/common/sleeves/char-<id>.webp)이 있는 캐릭터. scripts/build_character_sleeves.py로 만든다.
ART_SLEEVE_CHARACTERS = frozenset(CHARACTER_COLORS)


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


def _color_sleeve(key, color):
    """단색 뒷면: 천 짜임 무늬와 위쪽 빛으로 질감을 주고, 밝은 테두리로 어두운 배경과 떼어 놓는다.

    길이는 em이라 카드 크기(글자 크기가 카드 폭을 따른다)에 맞춰 무늬도 함께 커지고 작아진다.
    """
    bright = sum(weight * value for weight, value in zip((.299, .587, .114), _rgb(color))) > 165
    return {
        'key': key,
        'name': '',
        'background': (
            'radial-gradient(120% 80% at 28% 6%, rgba(255, 255, 255, .34), transparent 58%), '
            'repeating-linear-gradient(45deg, rgba(255, 255, 255, .1) 0 .16em, transparent .16em .52em), '
            'repeating-linear-gradient(-45deg, rgba(0, 0, 0, .13) 0 .16em, transparent .16em .52em), '
            f'linear-gradient(160deg, {_mix(color, "#ffffff", .16)}, {color} 48%, {_mix(color, "#000000", .3)})'
        ),
        'border': _mix(color, '#ffffff', .62),
        'ink': 'rgba(24, 26, 38, .55)' if bright else 'rgba(255, 255, 255, .72)',
    }


def _art_sleeve(key, character_id):
    """그 캐릭터의 카드 일러스트로 만든 뒷면. 그림이 뜨기 전에는 어두운 테마색이 보인다."""
    color = CHARACTER_COLORS[character_id]
    image = static(f'common/sleeves/char-{character_id}.webp')
    return {
        'key': key,
        'name': '',
        'background': f'url("{image}") center / cover no-repeat {_mix(color, "#000000", .72)}',
        'border': _mix(color, '#e8c680', .38),
        'ink': '',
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
    key = str(key or '')
    if match := COLOR_SLEEVE.match(key):
        character_id = int(match.group(1))
        if character_id in CHARACTER_COLORS or color:
            return _color_sleeve(key, character_color(character_id, color))
    elif match := ART_SLEEVE.match(key):
        if int(match.group(1)) in ART_SLEEVE_CHARACTERS:
            return _art_sleeve(key, int(match.group(1)))
    return _fixed_sleeve(key)


def color_sleeve_key(character_id):
    return f'color-{character_id}'


def art_sleeve_key(character_id):
    return f'art-{character_id}'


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
    from .achievements import unlocked_cosmetics

    data = user_data(user)
    sleeve = (data.sleeve if data else '') or DEFAULT_SLEEVE
    # 슬리브가 모두 열려 있던 첫 버전에서 고른 것은, 지금 조건을 이룰 때까지 쓰지 않는다.
    if sleeve not in FREE_SLEEVES and sleeve not in unlocked_cosmetics(user)[1]:
        sleeve = DEFAULT_SLEEVE
    card = {
        'name': user.get_username(),
        'panel': panel_for(data.panel if data else '').key,
        'sleeve': sleeve,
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
