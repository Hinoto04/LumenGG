"""프로필 패널, 대전판, 초상 테두리, 카드 슬리브(뒷면) 목록.

모양은 CSS 배경 값으로 여기 한 곳에만 적는다. 마이페이지와 대전 클라이언트(play/)는 받은 값을 그대로 칠하므로,
패널·슬리브를 더하거나 고칠 때 이 파일만 바꾸면 된다. 값은 모두 코드에 적힌 상수라 사용자가 넣은 문자열이
스타일로 나가지 않는다.

- 패널·대전판·테두리: ``achievement``에 적은 업적 단계(``common.achievements``의 ``Tier.key``)를 이룬 사람만 쓴다.
- 대전판(``BOARDS``)과 테두리(``FRAMES``)는 그림 파일이 있는 것만 살아난다. 그림을 넣기 전에는 어느 화면에도 나오지 않고,
  넣으면 이미 조건을 이룬 사람도 바로 쓸 수 있다(scripts/build_profile_art.py, docs/gemini/PROFILE_*.md).
- 슬리브: 기본과 루멘콘덴서는 누구나 쓴다. ``color-<캐릭터 id>``(테마색 단색)는 그 캐릭터로 5승, ``art-<캐릭터 id>``(카드 일러스트)는
  플레이어 상대로 50승을 하면 열린다.
- 비전서(``tome-<캐릭터 id>``): 그 캐릭터의 튜토리얼을 만든 사람에게 운영진이 주는 패널과 슬리브. 대전판처럼 그림이 있는
  캐릭터 것만 살아난다(scripts/build_tome_art.py, docs/gemini/PROFILE_TOME.md).
- 수배서(``hunt-<캐릭터 id>``): 그 캐릭터를 상대로 50승을 하면 열리는 패널. 이것과 ``PICTURE_PANELS``도 그림이 있는 것만 살아난다
  (scripts/build_hunt_art.py, scripts/build_profile_art.py, docs/gemini/PROFILE_ACHIEVEMENTS.md).
- 열지 못한 것은 꾸미기 화면에 나오지 않고, 업적 화면에서 달성 보상으로만 보인다.
- 계정에는 key만 저장한다(``UserData.panel``·``UserData.sleeve``). 사라진 key는 기본값으로 본다.
"""

import colorsys
import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

DEFAULT_PANEL = 'default'
DEFAULT_SLEEVE = 'default'
LUMEN_SLEEVE = 'lumen'
FREE_SLEEVES = (DEFAULT_SLEEVE, LUMEN_SLEEVE)
COLOR_SLEEVE = re.compile(r'^color-(\d{1,9})$')
ART_SLEEVE = re.compile(r'^art-(\d{1,9})$')
TOME = re.compile(r'^tome-(\d{1,9})$')
HUNT_POSTER = re.compile(r'^hunt-(\d{1,9})$')


@dataclass(frozen=True)
class Panel:
    key: str
    name: str
    accent: str
    background: str
    achievement: str = ''
    # 캐릭터 것이면 그 id. 화면의 이름에 캐릭터 이름이 붙는다.
    character: int = 0

    kind = 'panel'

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


def _picture_panel(key, name, accent, color, achievement):
    return Panel(key, name, accent, _panel_bg(f'{key}.webp', color), achievement)


# 그림을 만들어 넣으면 살아나는 패널. 이름과 조건을 바꾸면 docs/gemini/PROFILE_ACHIEVEMENTS.md도 맞춘다.
PICTURE_PANELS = (
    _picture_panel('waiting_room', '텅 빈 대합실', '#bcd3ea', '#0a0f16', 'anyone_there_60'),
    _picture_panel('rush', '질주', '#ffd27a', '#140b06', 'blitz'),
    _picture_panel('freeze_frame', '멈춘 순간', '#a8ecff', '#061017', 'full_frame_catch'),
    _picture_panel('doomsday', '종말의 태양', '#ffb08a', '#140604', 'total_damage_10000000'),
    _picture_panel('phoenix', '불사조의 깃털', '#ffe0a3', '#120a0c', 'total_heal_500000'),
    _picture_panel('grand_library', '대도서관', '#f0cf8c', '#070b18', 'deck_characters_ext_15'),
    _picture_panel('lantern_courtyard', '등불의 안뜰', '#ffc890', '#120816', 'deck_likes_ext_100'),
    _picture_panel('hall_of_fame', '명예의 전당', '#ffdf9a', '#100c08', 'cs_record_1'),
    _picture_panel('archive_vault', '기록 보관소', '#9ee6ff', '#07111a', 'replay_archive_10'),
    _picture_panel('old_clocktower', '오래된 시계탑', '#e4b97c', '#0b0e18', 'account_age_730'),
    _picture_panel('babel_scroll', '바벨의 서가', '#a8f0cf', '#061410', 'translator'),
)


def panel_ready(key):
    return (Path(settings.BASE_DIR) / 'static' / 'common' / 'panels' / f'{key}.webp').is_file()


PANELS |= {panel.key: panel for panel in PICTURE_PANELS if panel_ready(panel.key)}


@dataclass(frozen=True)
class Picture:
    """그림 한 장으로 된 꾸미기(대전판 board, 초상 테두리 frame). 그림은 ``static/common/<kind>s/<key>.webp``."""

    kind: str
    key: str
    name: str
    achievement: str = ''

    @property
    def path(self):
        return f'common/{self.kind}s/{self.key}.webp'

    @property
    def ready(self):
        return (Path(settings.BASE_DIR) / 'static' / self.path).is_file()

    def payload(self):
        """``image``는 그림 주소, ``background``는 견본 칸에 칠할 CSS. 기본은 둘 다 비어 있다."""
        if not self.achievement:
            return {'key': self.key, 'name': self.name, 'image': '', 'background': ''}
        image = static(self.path)
        fit = 'cover' if self.kind == 'board' else 'contain'
        return {'key': self.key, 'name': self.name, 'image': image, 'background': f'url("{image}") center / {fit} no-repeat #131313'}


# 그림을 만들 대전판과 테두리 전체. 이름과 조건을 바꾸면 docs/gemini의 프롬프트 문서도 맞춘다.
PICTURES = (
    Picture('board', 'colosseum', '불꽃 투기장', 'win_streak_10'),
    Picture('board', 'garden', '달빛 정원', 'attendance_14'),
    Picture('board', 'starmap', '별자리 지도', 'wide_circle_20'),
    Picture('board', 'grand_hall', '결승전 무대', 'tournament_regular_5'),
    Picture('board', 'kaleidoscope', '만화경', 'all_rounder'),
    Picture('board', 'dawn', '새벽 폐허', 'comeback'),
    Picture('board', 'crater', '갈라진 대지', 'one_shot'),
    Picture('board', 'server_ruins', '멈춘 서버실', 'human_era_50'),
    Picture('board', 'fortress', '철벽 요새', 'iron_wall_30000'),
    Picture('board', 'theater', '막이 오른 극장', 'scene_stealer_50'),
    Picture('board', 'meteor', '유성 낙하지', 'total_damage_2000000'),
    Picture('board', 'spring', '생명의 샘', 'total_heal_100000'),
    Picture('board', 'architect_desk', '설계사의 책상', 'deck_characters_ext_19'),
    Picture('board', 'royal_marble', '백은의 결승장', 'multi_champion_3'),
    Picture('board', 'combo_atelier', '연금술사의 도표', 'combo_lab_10'),
    Picture('board', 'autumn_path', '세월의 석길', 'account_age_730'),
    Picture('frame', 'flame', '불꽃', 'win_streak_5'),
    Picture('frame', 'crown', '왕관', 'win_streak_20'),
    Picture('frame', 'vine', '새싹 덩굴', 'attendance_7'),
    Picture('frame', 'constellation', '별자리', 'wide_circle_10'),
    Picture('frame', 'laurel', '월계관', 'tournament_regular_3'),
    Picture('frame', 'mirror', '은빛 거울', 'mirror_match'),
    Picture('frame', 'crystal', '흠 없는 수정', 'flawless'),
    Picture('frame', 'fireworks', '불꽃놀이', 'finale'),
    Picture('frame', 'gear', '멈춘 톱니바퀴', 'human_era_25'),
    Picture('frame', 'broken_crown', '부서진 왕관', 'champion_killer'),
    Picture('frame', 'hypnosis', '최면 나선', 'mind_control'),
    Picture('frame', 'shield', '강철 방패', 'iron_wall_10000'),
    Picture('frame', 'magma', '용암 균열', 'total_damage_500000'),
    Picture('frame', 'dewdrop', '생명의 이슬', 'total_heal_20000'),
    Picture('frame', 'quill', '황금 깃펜', 'deck_critic_20'),
    Picture('frame', 'silver_crown', '은빛 왕관', 'runner_up_1'),
    Picture('frame', 'monocle', '감별사의 렌즈', 'card_appraiser_100'),
    Picture('frame', 'hourglass', '황금 모래시계', 'account_age_365'),
    Picture('frame', 'compass', '황동 나침반', 'rule_scholar'),
    Picture('frame', 'scarab_lens', '황금 돋보기', 'bug_hunter'),
    Picture('frame', 'scales', '심판의 저울', 'staff_judge'),
)


def _pictures(kind):
    rows = [Picture(kind, 'default', '기본'), *(item for item in PICTURES if item.kind == kind and item.ready)]
    return {item.key: item for item in rows}


DEFAULT_BOARD = DEFAULT_FRAME = 'default'
BOARDS = _pictures('board')
FRAMES = _pictures('frame')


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


def _characters_with_picture(pattern, folder):
    """``static/common/<folder>``에 ``pattern``대로 이름 붙인 그림(비전서·수배서)이 있는 캐릭터."""
    found = (pattern.match(path.stem) for path in (Path(settings.BASE_DIR) / 'static' / 'common' / folder).glob('*-*.webp'))
    return frozenset(int(match.group(1)) for match in found if match) & CHARACTER_COLORS.keys()


TOME_SLEEVES = _characters_with_picture(TOME, 'sleeves')

# 카드 일러스트 슬리브 그림(static/common/sleeves/char-<id>.webp)이 있는 캐릭터. scripts/build_character_sleeves.py로 만든다.
ART_SLEEVE_CHARACTERS = frozenset(CHARACTER_COLORS)


def _rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def _hex(rgb):
    return '#' + ''.join(f'{max(0, min(255, round(value))):02x}' for value in rgb)


def _mix(color, other, amount):
    return _hex(a + (b - a) * amount for a, b in zip(_rgb(color), _rgb(other)))


def _tome_panel(character_id):
    color = CHARACTER_COLORS[character_id]
    return Panel(
        tome_key(character_id), '비전서', _mix(color, '#ffffff', .45),
        _panel_bg(f'{tome_key(character_id)}.webp', _mix(color, '#000000', .88)), tutor_key(character_id), character_id,
    )


def tome_key(character_id):
    return f'tome-{character_id}'


def hunt_key(character_id):
    return f'hunt-{character_id}'


def hunt_panel_key(character_id):
    """수배서를 여는 업적(``common.achievements``의 HUNT) 단계의 key"""
    return f'{hunt_key(character_id)}_50'


def _hunt_panel(character_id):
    color = CHARACTER_COLORS[character_id]
    return Panel(
        hunt_key(character_id), '수배서', _mix(color, '#ffffff', .5),
        _panel_bg(f'{hunt_key(character_id)}.webp', _mix(color, '#000000', .88)), hunt_panel_key(character_id), character_id,
    )


def tutor_key(character_id):
    """비전서를 여는 업적(``common.achievements``의 TUTOR)의 key"""
    return f'tutor-{character_id}'


PANELS |= {panel.key: panel for panel in map(_tome_panel, sorted(_characters_with_picture(TOME, 'panels')))}
PANELS |= {panel.key: panel for panel in map(_hunt_panel, sorted(_characters_with_picture(HUNT_POSTER, 'panels')))}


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


def _art_sleeve(key, character_id, filename):
    """그림 한 장으로 된 캐릭터 뒷면(카드 일러스트·비전서). 그림이 뜨기 전에는 어두운 테마색이 보인다."""
    color = CHARACTER_COLORS[character_id]
    image = static(f'common/sleeves/{filename}.webp')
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
            return _art_sleeve(key, int(match.group(1)), f'char-{match.group(1)}')
    elif match := TOME.match(key):
        if int(match.group(1)) in TOME_SLEEVES:
            return _art_sleeve(key, int(match.group(1)), key)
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
    card = {'name': user.nickname, 'panel': DEFAULT_PANEL, 'board': DEFAULT_BOARD, 'frame': DEFAULT_FRAME, 'sleeve': DEFAULT_SLEEVE}
    if data is None:
        return card
    unlocked = unlocked_cosmetics(user)
    # 슬리브가 모두 열려 있던 첫 버전에서 고른 것처럼, 지금 조건을 이루지 못한 것은 쓰지 않는다.
    card.update({kind: getattr(data, kind) for kind in ('panel', 'board', 'frame', 'sleeve') if getattr(data, kind) in unlocked[kind]})
    # 다음 게임에서 덱(캐릭터)을 바꿀 수 있어 캐릭터별 슬리브를 모두 남긴다. 고르는 것은 player_card_view가 한다.
    card['character_sleeves'] = {
        str(character): key for character, key in (data.character_sleeves or {}).items() if key in unlocked['sleeve']
    }
    unlisted = {
        int(match.group(1)): key for key in (card['sleeve'], *card['character_sleeves'].values())
        if (match := COLOR_SLEEVE.match(key)) and int(match.group(1)) not in CHARACTER_COLORS
    }
    if unlisted:
        from card.models import Character

        colors = dict(Character.objects.filter(pk__in=unlisted).values_list('pk', 'color'))
        card['sleeve_colors'] = {key: colors.get(pk) or '' for pk, key in unlisted.items()}
    if data.character:
        card['icon'] = data.character.icon_img or data.character.sd_img or ''
    return card


def player_card_view(card, character_id=None):
    """``player_card`` → 화면에 보낼 값. ``character_id``는 지금 그 자리의 캐릭터(캐릭터별 슬리브를 고른다)."""
    if not isinstance(card, dict):
        return None
    sleeve = (card.get('character_sleeves') or {}).get(str(character_id)) or card.get('sleeve')
    return {
        'name': str(card.get('name') or ''),
        'icon': str(card.get('icon') or ''),
        'panel': panel_for(card.get('panel')).payload(),
        'board': (BOARDS.get(card.get('board')) or BOARDS[DEFAULT_BOARD]).payload(),
        'frame': (FRAMES.get(card.get('frame')) or FRAMES[DEFAULT_FRAME]).payload(),
        'sleeve': sleeve_for(sleeve, (card.get('sleeve_colors') or {}).get(sleeve) or ''),
    }
