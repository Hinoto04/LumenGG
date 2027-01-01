"""업적. 이루면 칭호나 꾸미기가 열린다(보상이 없는 단계도 있다).

- 업적 하나는 단계(``Tier``) 하나 이상으로 되어 있다. 한 단계를 이루면 다음 단계가 이어진다.
- 달성 기록(``UserAchievement.key``)과 보상은 **단계**의 key로 잇는다. 단계가 하나면 업적의 key와 같다.
- 일반 업적은 ``ACHIEVEMENTS``에 적는다. 캐릭터마다 저절로 생기는 업적도 둘 있다.
  숙련 ``win-<캐릭터 id>``(그 캐릭터로 5승 → 단색 슬리브), 달인 ``mission-<캐릭터 id>``(플레이어 상대 50승 → 일러스트 슬리브)
- 사냥꾼 ``hunt-<캐릭터 id>_<승 수>``도 캐릭터마다 저절로 생긴다. 그 캐릭터를 상대로 이긴 판을 센다.
- 비전서 ``tutor-<캐릭터 id>``는 그 캐릭터의 튜토리얼을 만든 사람에게 주는 기념 업적이다. 세지 않고 운영진이 관리자 화면에서 준다.
- 캐릭터 도전(``_feat``)은 캐릭터마다 하나씩 있는 히든 업적이다. 게임마다 남는 기록은 ``battlelog.play_feats``가 센다.
- 플레이 도전(사냥꾼, 인간 시대의 끝 등 2026-12-27에 더한 것)은 어려움 AI와 로그인한 다른 플레이어를 상대한 판(``RATED``)만 센다.
  그 가운데 일부는 ``COUNT_SINCE`` 뒤에 시작한 판만 센다.
- ``hidden`` 업적은 이룬 사람에게만 보인다. 다른 사람의 프로필에서는 이름만 보이고 조건은 가린다.

정의는 코드에, 달성 기록은 DB에 둔다. 한 번 이룬 것은 나중에 덱을 지우거나 해도 거두지 않는다.
``evaluate``가 아직 이루지 못한 것만 다시 센다. 예전에 만든 덱·대전 기록·대회도 모두 센다.
언제 부르고 어떻게 알리는지는 ``common.unlocks``, 접속하지 않은 사람까지 한꺼번에 세는 것은 ``evaluate_achievements`` 명령이다.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as fixed_timezone
from functools import cached_property

from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.utils import timezone

from .cosmetics import (
    ART_SLEEVE_CHARACTERS, BOARDS, FRAMES, FREE_SLEEVES, NEUTRAL_CHARACTER_ID, PANELS, TOME_SLEEVES, art_sleeve_key,
    character_color, color_sleeve_key, hunt_key, sleeve_for, tome_key,
)
from .language import translated_character_field, ui_text

# 혼자 만든 대회로 우승 업적을 얻지 못하게 하는 최소 참가 인원(사람만)
CHAMPION_MINIMUM_PLAYERS = 4
# 기념 패널을 주는 대회. 누구나 같은 이름의 대회를 만들 수 있으므로 번호로 지정한다.
NEW_LCDCS_1_TOURNAMENT_ID = 31
# 기사회생: 상대보다 체력이 적은 채로 이 아래까지 내려갔다가 이긴 게임
COMEBACK_HP = 1000
# "업데이트 이후로만" 세는 업적이 보는 가장 이른 시각(한국 시간). 한 번 배포한 뒤에는 바꾸지 않는다.
COUNT_SINCE = datetime(2026, 12, 27, tzinfo=fixed_timezone(timedelta(hours=9)))
# 속전속결: 이 턴 안에 이긴 판. 상대가 항복하거나 응답하지 않아 끝난 판은 세지 않는다.
BLITZ_TURNS = 5
QUIT_REASONS = {'concede', 'no_response_disqualification'}


@dataclass(frozen=True)
class Tier:
    """업적의 한 단계. ``title``은 이루면 쓸 수 있는 칭호(없으면 빈 문자열)."""

    key: str
    goal: int
    title: str = ''


@dataclass(frozen=True)
class Achievement:
    key: str
    name: str
    # ``{count}``가 있으면 단계의 목표가 들어간다.
    description: str
    # PlayerStats의 속성. 모든 단계가 같은 수를 센다.
    stat: str
    tiers: tuple[Tier, ...]
    # 이미 끝난 행사처럼 새로 이룰 수 없는 업적. 이룬 사람에게만 보인다.
    limited: bool = False
    # 이루기 전에는 보이지 않는 업적
    hidden: bool = False
    # 설명에 각주로 붙는 조건(``FOOTNOTES``). 업적 화면에서는 묶음 아래에 한 번만 적는다.
    notes: tuple[str, ...] = ()
    # 캐릭터 도전. ``stat`` 대신 이 업적의 key로 남은 게임 기록(battlelog.play_feats)을 센다.
    feat: bool = False
    # 자동으로 세지 않고 운영진이 관리자 화면에서 직접 수여하는 업적.
    manual: bool = False
    # 비워 두면 hidden에 따라 'hidden' 또는 'general'에 놓인다.
    group: str = ''


def _single(key, name, description, stat, goal=1, title='', **options):
    return Achievement(key, name, description, stat, (Tier(key, goal, title),), **options)


def _staged(key, name, description, stat, *stages, **options):
    """``stages``: ``(목표, 칭호)``를 낮은 것부터. 단계의 key는 ``<key>_<목표>``라 목표를 바꾸면 새 단계가 된다."""
    return Achievement(key, name, description, stat, tuple(Tier(f'{key}_{goal}', goal, title) for goal, title in stages), **options)


def _manual(key, name, description, title=''):
    """운영진이 직접 주는 기념·기여 업적. 이룬 사람에게만 보인다."""
    return _single(key, name, description, '', 1, title or name, manual=True, group='contrib')


def _feat(key, name, description, goal=1):
    """캐릭터 도전. 칭호는 업적의 이름과 같다. key와 캐릭터는 ``battlelog.play_feats.FEATS``와 맞춘다."""
    return _single(key, name, description, '', goal, name, hidden=True, feat=True)


# 여러 업적에 똑같이 붙는 조건. 설명에 적으면 길어지므로 각주로 뺀다.
RATED = '어려움 AI나 로그인한 다른 플레이어를 상대한 대전만 셉니다.'
# COUNT_SINCE를 알리는 말
SINCE = '2026년 12월 27일부터 셉니다.'
NO_QUIT = '상대의 항복이나 미응답으로 끝난 대전은 세지 않습니다.'
# 각주 번호는 묶음마다 이 순서로 붙인다.
FOOTNOTES = (RATED, SINCE, NO_QUIT)

ACHIEVEMENTS = {item.key: item for item in (
    _single('first_deck', '첫 설계', '덱을 1개 작성하기', 'decks', group='deck'),
    _single('deck_characters', '다재다능', '서로 다른 캐릭터 5명의 덱을 작성하기', 'deck_characters', 5, '다재다능', group='deck'),
    _single('deck_likes', '인기 덱', '내 덱이 받은 추천 10개 모으기', 'deck_likes', 10, '덱 장인', group='deck'),
    _single('first_battle', '첫 대전', '시뮬레이터 대전 1판을 끝까지 마치기', 'battles', group='battle'),
    _single('battle_50', '백전노장', '시뮬레이터 대전 50판을 끝까지 마치기', 'battles', 50, '백전노장', group='battle'),
    _single('ai_wins', '기계 사냥꾼', 'AI를 상대로 10번 이기기', 'ai_wins', 10, '기계 사냥꾼', group='battle'),
    _single('pvp_wins', '호적수', '로그인한 다른 플레이어를 상대로 10번 이기기', 'pvp_wins', 10, '호적수', group='battle'),
    _staged(
        'win_streak', '연승가도', '로그인한 다른 플레이어를 상대로 {count}번 연속으로 이기기', 'win_streak',
        (3, '기세 오른 자'), (5, '연승가도'), (10, '무패의 검'), (20, '꺾이지 않는 자'), group='battle',
    ),
    _staged(
        'attendance', '개근상', '{count}일 연속으로 시뮬레이터 대전을 마치기', 'attendance',
        (3, ''), (7, '개근상'), (14, ''), (30, '하루도 빠짐없이'), group='battle',
    ),
    _staged(
        'wide_circle', '발이 넓은 자', '서로 다른 로그인한 플레이어 {count}명과 대전을 마치기', 'opponents',
        (5, ''), (10, '발이 넓은 자'), (20, ''), (50, '모두의 친구'), group='battle',
    ),
    _single('tournament_join', '출사표', '대회에 1번 참가하기', 'tournaments_joined', group='tournament'),
    _staged(
        'tournament_regular', '대회 단골', '대회에 {count}번 참가하기', 'tournaments_joined',
        (3, '대회 단골'), (5, ''), (10, '대회의 산증인'), group='tournament',
    ),
    _single('tournament_host', '판을 여는 자', '대회를 1번 주최해 끝까지 마치기', 'tournaments_hosted', title='판을 여는 자', group='tournament'),
    _single('tournament_win', '챔피언', '4명 이상이 참가한 대회에서 우승하기', 'tournaments_won', title='챔피언', group='tournament'),
    _single('new_lcdcs_1', '대문을 연 사람', 'NEW LCDCS 1회에 참가하기', 'new_lcdcs_1', title='대문을 연 사람', limited=True, group='tournament'),
    _staged(
        'human_era', '인간 시대의 끝이 도래했다', 'AI(어려움)를 상대로 {count}번 이기기', 'hard_ai_wins',
        (10, '저항군'), (25, ''), (50, '인류의 마지막 희망'), notes=(SINCE,), group='battle',
    ),
    _single(
        'champion_killer', '챔피언 킬러', '대회에서 우승한 적이 있는 서로 다른 플레이어 {count}명을 이기기', 'champions_beaten', 5,
        '챔피언 킬러', notes=(SINCE,), group='battle',
    ),
    _single(
        'blitz', '속전속결', f'{BLITZ_TURNS}턴 이내에 이기기', 'blitz_wins', title='속전속결', notes=(RATED, SINCE, NO_QUIT), group='battle',
    ),
    _staged(
        'iron_wall', '텟-카이', '보호막으로 데미지를 모두 합쳐 {count:,} 이상 막기', 'blocked',
        (5000, '텟-카이'), (10000, ''), (30000, '금강불괴'), notes=(RATED,), group='battle',
    ),
    _staged(
        'total_damage', '누적 데미지량', '상대에게 데미지를 모두 합쳐 {count:,} 이상 주기', 'dealt',
        (100000, '파괴자'), (500000, ''), (2000000, ''), (10000000, '천만의 일격'), notes=(RATED,), group='battle',
    ),
    _staged(
        'total_heal', '누적 회복량', '체력을 모두 합쳐 {count:,} 이상 회복하기', 'healed',
        (5000, '응급 처치'), (20000, ''), (100000, ''), (500000, '불사조'), notes=(RATED,), group='battle',
    ),
    _single('all_rounder', '팔방미인', '서로 다른 캐릭터 10명으로 한 번씩 이기기', 'winning_characters', 10, '팔방미인', hidden=True),
    _single('mirror_match', '거울 속의 나', '같은 캐릭터끼리 겨루는 대전에서 5번 이기기', 'mirror_wins', 5, '거울 속의 나', hidden=True),
    _single('comeback', '기사회생', '상대보다 체력이 적은 채로 체력 1000 이하까지 몰렸다가 이기기', 'comebacks', title='기사회생', hidden=True),
    _single('flawless', '완벽한 승리', '데미지를 한 번도 받지 않고 상대의 체력을 0으로 만들어 이기기', 'flawless_wins', title='완벽주의자', hidden=True),
    _single('one_shot', '한 방', '콤보가 이어진 배틀 한 번에 4000 이상의 데미지 주기', 'best_combo', 4000, '한 방 승부사', hidden=True),
    _single('finale', '피날레', '얼티밋으로 상대의 체력을 0으로 만들어 이기기', 'ultimate_finishes', title='피날레', hidden=True),
    _staged(
        'anyone_there', '거기 누구 없나요?', '퀵 매치에서 상대를 만나지 못한 채 {count}분 동안 이어서 기다리기', 'quick_wait_minutes',
        (10, '거기 누구 없나요?'), (30, '메아리의 주인'), (60, '대합실의 망부석'), hidden=True, notes=(SINCE,),
    ),
    _single(
        'mind_control', '마인드 컨트롤', '요한으로 상대 패를 맞히는 효과를 한 번 이상 쓰고, 한 번도 틀리지 않고 이기기',
        'mind_controls', title='마인드 컨트롤', hidden=True, notes=(RATED,),
    ),
    _single(
        'full_frame_catch', '풀 프레임 캐치', '13FP를 가진 상태에서 13속도 기술로 캐치하기', 'full_frame_catches',
        title='풀 프레임 캐치', hidden=True, notes=(RATED,),
    ),
    _staged(
        'scene_stealer', '씬 스틸러', '「씬 녹턴」이나 「쉐프레파라시옹」의 효과로 콤보를 {count}번 진행하기', 'scenes',
        (1, '씬 스틸러'), (5, ''), (20, '주연 배우'), (50, ''), hidden=True, notes=(RATED,),
    ),
    _feat('over_max', '오버 맥스', '니아로 루멘 존에 니아 기술을 {count}장 이상 모으기', 10),
    _feat('all_in_charge', '올 인 차지', '루트로 배틀에서 「스톰브링거」를 히트 또는 카운터시키기'),
    _feat('teabagging', '티배깅', '델피로 한 턴에 「다운 스탠스」를 {count}번 발생시키거나 {count}번 해제하기', 3),
    _feat('calling_cards', '예고장 수집가', '키스로 예고장 {count}종류를 한 번씩 루멘 존에 올리기. 여러 게임에 걸쳐 모아도 됩니다.', 6),
    _feat('night_of_execution', '처형의 밤', '울프로 상대의 체력이 2500일 때 「처형의 밤」을 발동하고 그 턴에 이기기'),
    _feat('endless_show', '끝나지 않는 공연', '비올라로 「엔드리스 발라레」를 이어 한 턴에 배틀 페이즈를 {count}번 연속으로 진행하기', 5),
    _feat('charge_and_release', '-발- -동-', '타오로 배틀에서 「패왕포효권 -동-」을 히트 또는 카운터시키기'),
    _feat('saint_recovery', '성녀의 회복력', '리타로 「빛의 루멘」이 루멘 존에 있는 동안 체력 {count} 이상이 되기', 3000),
    _feat('blackout', '블랙아웃', '레브로 한 게임에서 상단·중단·하단 상쇄를 모두 일으키기', 3),
    _feat('furnace', '용광로', '린으로 불씨 토큰을 {count}개 이상 보유하기', 30),
    _feat('russian_roulette', '러시안 룰렛', '요한으로 「N.A.B.I」의 추측 {count}번을 모두 맞히기', 6),
    _feat('spawning_pool', '스포닝 풀', '이제벨로 루멘 존에 거미 토큰을 {count}개 이상 보유하기', 30),
    _feat('ten_longtails', '오목눈이 10마리', '이오몽으로 한 게임에서 데미지 보정을 {count}번 무시하기', 10),
    _feat('dragon_balls', '드래곤볼 수집', '키메라로 브레이크 존에 서로 다른 캐릭터 마크를 {count}종류 모으기', 15),
    _feat('oni_flash_spam', '귀섬 스팸', '무영으로 한 턴에 데미지를 {count}번 이상 주기', 6),
    _feat('missile_drop', '미사일 투하', '핀프로 콤보 한 번에 데미지를 {count}번 이상 주기', 15),
    _feat('sold_out', '앨범 매진!', 'CMYK로 「뉴 싱글」 토큰 10장을 모두 브레이크하고 이기기'),
    _feat('so_high', 'HIGH한 기분이다', '미녕이로 「하이텐션」 상태를 {count}턴 연속으로 유지하기', 10),
    _feat('frozen', '꽁꽁꽁꽁꽁', '부쿠키로 상대의 「서리」 상태를 {count}턴 동안 풀리지 않게 유지하기', 5),
    # 덱 빌딩 · 덱 생태계
    _staged(
        'deck_characters_ext', '그랜드 아키텍트', '서로 다른 캐릭터 {count}명의 공개 덱을 작성하기', 'public_deck_characters',
        (10, '덱 설계사'), (15, '만능 설계사'), (19, '그랜드 아키텍트'), group='deck',
    ),
    _staged(
        'deck_likes_ext', '국민 덱', '내 공개 덱이 받은 추천 {count}개 모으기', 'public_deck_likes',
        (25, '화제의 설계사'), (50, '메타 메이커'), (100, '국민 덱 제작자'), group='deck',
    ),
    _staged(
        'deck_bookmarks', '교과서', '내 공개 덱이 다른 사람에게 {count}번 북마크되기', 'deck_bookmarks_received',
        (5, ''), (20, '필독서'), (50, '교과서'), group='deck',
    ),
    _staged(
        'deck_curator', '안목 있는 큐레이터', '다른 사람의 공개 덱에 추천이나 북마크를 {count}번 남기기', 'deck_curations',
        (10, ''), (50, '트렌드 헌터'), group='deck',
    ),
    _staged(
        'deck_critic', '덱 평론가', '서로 다른 타인의 공개 덱에 10자 이상의 댓글을 {count}개 남기기', 'deck_comments_written',
        (5, ''), (20, '덱 코치'), (50, '수석 평론가'), group='deck',
    ),
    _single('deck_side_master', '사이드 장인', '교체 카드를 넣은 덱을 {count}개 이상 작성하기', 'reserve_decks', 3, '플랜 B', group='deck'),
    _staged(
        'deck_chronicle', '역사의 산증인', '서로 다른 레귤레이션이 지정된 덱을 {count}개 이상 작성하기', 'deck_regulations',
        (2, ''), (3, '시대 기록관'), group='deck',
    ),
    _single('deck_share', '설계도 전달자', '덱 이미지 캡처·내보내기·가져오기 중 하나를 1번 이상 이용하기', 'deck_share', title='설계도 전달자', group='deck'),
    _single('long_guide', '고봉밥 해설서', '설명이 500자 이상인 내 공개 덱이 다른 사람에게 추천 5개 이상 받기', 'long_popular_decks', title='장문 장인', hidden=True),
    _single('trendsetter', '시대를 앞서간 자', '내가 작성한 덱이 공식 대회 입상 기록에 등재되기', 'cs_authored_decks', title='선구자', hidden=True),
    # 대회 · 입상 기록
    _staged(
        'multi_champion', '연속 제패', '4명 이상이 참가한 대회에서 {count}번 우승하기', 'tournaments_won',
        (2, '쌍관왕'), (3, '왕조의 주인'), (5, '전설의 챔피언'), group='tournament',
    ),
    _staged(
        'organizer_pro', '명문 오거나이저', '4명 이상이 참가한 대회를 {count}번 주최해 끝까지 마치기', 'tournaments_hosted_qualified',
        (3, '대회 총괄'), (5, '리그 커미셔너'), (10, '전설의 주최자'), group='tournament',
    ),
    _single('big_tournament', '흥행 보증수표', '내가 주최해 끝까지 마친 대회 하나에 사람 참가자 {count}명 이상 모으기', 'max_hosted_players', 16, '흥행 보증수표', group='tournament'),
    _single('all_modes', '양면의 도전자', '오프라인 대회와 온라인 대회에 각각 1번 이상 참가하기', 'tournament_modes', 2, '양면의 도전자', group='tournament'),
    _single('all_formats', '만능 선수', '스위스·토너먼트·하이브리드 3가지 포맷 대회에 모두 참가하기', 'tournament_formats', 3, '만능 선수', group='tournament'),
    _staged(
        'cs_record', '역사의 한 페이지', '공식 오프라인 대회 입상 기록에 내 기록이 {count}번 오르기', 'cs_records',
        (1, '명예의 전당'), (3, '시대의 강자'), (5, '살아 있는 전설'), group='tournament',
    ),
    _staged(
        'runner_up', '영원한 2인자', '4명 이상이 참가한 대회에서 {count}번 준우승하기', 'tournaments_runner_up',
        (1, '은관의 주인'), (3, '무관의 제왕'), hidden=True,
    ),
    _single('third_place_win', '유종의 미', '4명 이상이 참가한 대회의 3·4위전에서 승리하기', 'third_place_wins', title='유종의 미', hidden=True),
    _single('losers_bracket', '패자조의 망령', '4명 이상이 참가한 더블 엘리미네이션 대회의 패자조에서 {count}번 이상 이기기', 'losers_bracket_wins', 2, '패자조의 망령', hidden=True),
    _single('undefeated_champ', '무패 우승', '4명 이상이 참가한 스위스·하이브리드 대회를 전승으로 우승하기', 'undefeated_wins', title='절대자', hidden=True),
    _single('full_set_winner', '심장 쫄깃', '4명 이상이 참가한 대회의 Bo3 이상 매치에서 풀세트로 승리하기', 'full_set_wins', title='심장 쫄깃', hidden=True),
    # 카드 백과 · 평가 · 리뷰
    _single('first_review', '첫 평론', '카드 평가나 캐릭터 평가를 1번 작성하기', 'total_reviews', group='study'),
    _staged(
        'card_appraiser', '카드 감정사', '서로 다른 카드 {count}장에 10자 이상의 평가 작성하기', 'card_reviews',
        (10, '카드 감별사'), (30, '카드 평론가'), (100, '대감정사'), group='study',
    ),
    _staged(
        'character_scout', '스카우터', '서로 다른 캐릭터 {count}명에 능력치 5항목과 10자 이상의 코멘트 작성하기', 'character_reviews',
        (5, '분석관'), (10, '전술 해설자'), (19, '올라운드 해설자'), group='study',
    ),
    _single('contrarian', '소신파', '다른 평가가 5개 이상인 카드에서 평균과 2점 이상 차이 나는 점수 주기', 'contrarian_reviews', title='소신파', hidden=True),
    _single('character_scholar', '한 우물 연구가', '한 캐릭터의 모든 카드에 10자 이상의 평가 작성하기', 'scholar_characters', title='한 우물 연구가', hidden=True),
    # 리플레이 큐레이션 · 콤보 연구실
    _staged(
        'replay_archive', '명경기 아카이브', '리플레이를 {count}개 저장하기', 'saved_replays',
        (1, ''), (10, '기록관'), (30, '영상 사관'), group='study',
    ),
    _single('replay_spectator', '관전의 미학', '다른 사람의 대전 리플레이를 보관함에 저장하기', 'spectator_replays', title='관전 해설자', group='study'),
    _staged(
        'replay_publisher', '하이라이트 제조기', '내 리플레이를 제목과 함께 {count}개 공개하기', 'published_replays',
        (1, ''), (5, '명승부 큐레이터'), (10, '하이라이트 제조기'), group='study',
    ),
    _staged(
        'combo_researcher', '콤보 연구가', '콤보 루트 연구를 {count}개 저장하기', 'combo_routes',
        (1, ''), (5, '루트 연구원'), (20, '콤보 박사'), group='study',
    ),
    _staged(
        'combo_lab', '연구소장', '서로 다른 캐릭터 {count}명의 공개 콤보 루트 작성하기', 'combo_route_characters',
        (5, '콤보 분석가'), (10, '연구소장'), group='study',
    ),
    _single('theoretical_max', '이론상 최강', '콤보 루트 연구에 데미지 {count:,} 이상의 루트 저장하기', 'best_route_damage', 5000, '탁상공론가', hidden=True),
    # 계산기 · 프로필 · 활동
    _single('profile_card_complete', '나만의 명함', '닉네임·선호 캐릭터·칭호·프로필 패널을 모두 설정하기', 'profile_complete', title='꾸미기 입문', group='activity'),
    _staged(
        'fashionista', '드레스룸 주인', '기본 꾸미기 외 패널·대전판·테두리·슬리브를 {count}개 이상 모으기', 'cosmetics_unlocked',
        (10, '멋쟁이'), (25, '패셔니스타'), (50, '드레스룸 주인'), group='activity',
    ),
    _staged(
        'account_age', 'LumenDB의 산증인', '가입한 지 {count}일 지나기', 'account_age_days',
        (100, '단골 주민'), (365, '1주년 개척자'), (730, 'LumenDB 고인물'), group='activity',
    ),
    _staged(
        'offline_duelist', '현장 파이터', '오프라인 계산기 세션을 {count}회 만들기', 'calculator_sessions',
        (5, ''), (20, '현장 파이터'), (50, '오프라인의 강자'), group='activity',
    ),
    _single('sudden_death_fan', '마지막 3턴', '오프라인 계산기에서 서든 데스를 {count}회 이상 진행하기', 'sudden_death_sessions', 3, '마지막 3턴', hidden=True),
    _single('rule_scholar', '규칙 통달자', '가이드·종합 규칙·대회 플로어룰과 Q&A를 모두 열람하기', 'rules_read_count', 4, '저지 지망생', group='activity'),
    _single('polyglot', '폴리글롯', '사이트 언어를 한국어·영어·일본어 3가지 모두 사용해 보기', 'languages_used', 3, '폴리글롯', hidden=True),
    _single('indecisive', '운명에 맡긴다', '앱의 캐릭터 추천을 {count}번 이상 뽑기', 'random_picks', 5, '운명에 맡긴다', hidden=True),
    # 기여 · 기념
    _single('early_bird', '얼리버드', '2026년 12월 27일 이전에 가입하기', 'joined_early', title='얼리버드', limited=True, group='contrib'),
    _manual('bug_hunter', '버그 헌터', '자동 시뮬레이터 오류 제보·재현으로 버그 수정에 기여하기'),
    _manual('translator', '바벨의 기록관', '카드·룰북·UI 번역에 기여하기'),
    _manual('rule_contributor', '룰 해석관', '공식 Q&A나 룰북 정리·검수에 기여하기'),
    _manual('staff_judge', '공식 심판관', '대회 저지·중계·운영에 기여하기'),
)}

# 캐릭터 업적의 종류. 달성 기록의 key와 화면의 스타일(앱 1.8.0부터)이 이 이름을 쓰므로 바꾸지 않는다.
WIN = 'win'  # 숙련
MISSION = 'mission'  # 달인
TUTOR = 'tutor'  # 비전서. 운영진이 준다.
HUNT = 'hunt'  # 사냥꾼. 단계가 있어 달성 기록의 key가 ``hunt-<캐릭터 id>_<승 수>``다.
# 그 캐릭터로 이겨야 하는 대전 수
CHARACTER_WINS = {WIN: 5, MISSION: 50}
# 사냥꾼의 단계 (이긴 판 수, 칭호)
HUNT_STAGES = ((5, '{name} 사냥꾼'), (10, ''), (25, '{name}의 천적'), (50, ''))
CHARACTER_NAMES = {WIN: '{name} 숙련', MISSION: '{name} 달인', TUTOR: '{name}의 비전서', HUNT: '{name} 사냥꾼'}
CHARACTER_DESCRIPTIONS = {
    WIN: '{name} 캐릭터로 시뮬레이터 대전에서 {count}번 이기기',
    MISSION: '{name} 캐릭터로 로그인한 다른 플레이어를 {count}번 이기기',
    TUTOR: '{name} 튜토리얼 만들기',
    HUNT: '{name} 캐릭터를 쓰는 상대를 {count}번 이기기',
}
CHARACTER_KEY = re.compile(rf'^({WIN}|{MISSION}|{TUTOR}|{HUNT})-(\d{{1,9}})(?:_\d{{1,6}})?$')
SLEEVE_KEYS = {WIN: color_sleeve_key, MISSION: art_sleeve_key, TUTOR: tome_key}
LOOK_NAMES = {WIN: '{name} 단색', MISSION: '{name} 일러스트', TUTOR: '{name} 비전서', HUNT: '{name} 수배서'}
# 비전서의 칭호. 목록에 없는 새 캐릭터는 "{name} 교관"이다.
TUTOR_TITLE = '{name} 교관'
TUTOR_TITLES = {
    2: '만학의 냥교수',  # 니아
    3: '빛길의 안내자',  # 루트
    4: '수석 정비사',  # 델피
    5: '괴도의 공범',  # 키스
    6: '제국 교관',  # 울프
    7: '은연의 안무가',  # 비올라
    8: '팔괘 사범',  # 타오
    9: '성녀의 인도자',  # 리타
    10: '장막의 스승',  # 레브
    11: '염화의 코치',  # 린
    12: '작전 통제관',  # 요한
    13: '여왕의 가정교사',  # 이제벨
    14: '오목눈이 조련사',  # 이오몽
    15: '금단의 연구자',  # 키메라
    16: '이름 없는 사범',  # 무영
    17: '비행 교관',  # 핀프
    19: '앨범 프로듀서',  # CMYK
    20: '달의 대변인',  # 미녕이
    24: '대공의 책사',  # 부쿠키
}

# 업적 화면의 묶음 (종류, 제목, 설명). 웹과 앱이 함께 쓴다.
GROUPS = (
    ('battle', '대전', '시뮬레이터 대전과 누적 기록을 통해 이루는 업적입니다. 단계가 있는 업적은 이뤄도 다음 단계가 이어집니다.'),
    ('deck', '덱 빌딩', '덱 작성과 추천·북마크·댓글·공유 등 덱 생태계 업적입니다.'),
    ('tournament', '대회', '대회 참가·주최·우승과 공식 오프라인 입상 기록 업적입니다.'),
    ('study', '도감 · 연구', '카드·캐릭터 평가, 리플레이 보관함, 콤보 연구실 업적입니다.'),
    ('activity', '프로필 · 활동', '프로필 꾸미기, 계정 연차, 오프라인 계산기와 규칙 열람 업적입니다.'),
    ('hidden', '히든 업적', '숨은 조건을 이뤄 찾아낸 업적입니다. 아직 찾지 못한 업적은 보이지 않습니다.'),
    ('contrib', '기여 · 기념', '운영진이 직접 수여하거나 특별한 기록을 남긴 업적입니다.'),
    (TUTOR, '비전서', '캐릭터 튜토리얼을 만들어 주신 분께 드리는 기념 보상입니다.'),
    (WIN, '캐릭터 숙련', '캐릭터마다 시뮬레이터 대전에서 5번 이기면 그 캐릭터 색의 단색 슬리브가 열립니다.'),
    (MISSION, '캐릭터 달인', '캐릭터마다 로그인한 다른 플레이어를 50번 이기면 그 캐릭터의 카드 일러스트 슬리브가 열립니다. AI 대전은 세지 않습니다.'),
    (HUNT, '캐릭터 사냥꾼', '캐릭터마다 그 캐릭터를 쓰는 상대를 이긴 판을 셉니다.'),
)

# 이룬 것만 보이는 묶음. 전체 수를 적으면 다 찾은 것처럼 읽히므로 이룬 수만 센다.
EARNED_ONLY_GROUPS = {'hidden', 'contrib', TUTOR}

KIND_LABELS = {'panel': '프로필 패널', 'board': '대전판', 'frame': '초상 테두리', 'sleeve': '카드 슬리브', 'title': '칭호'}


def character_key(kind, character_id):
    return f'{kind}-{character_id}'


def hunt_stage_key(character_id, goal):
    return f'{hunt_key(character_id)}_{goal}'


def achievement_key(key):
    """단계의 key → 그 단계가 있는 업적의 key"""
    if key.startswith(f'{HUNT}-'):
        return key.split('_')[0]
    return next((item.key for item in ACHIEVEMENTS.values() if any(tier.key == key for tier in item.tiers)), key)


def split_character_key(key):
    """캐릭터 업적(이나 그 단계)의 key → ``(종류, 캐릭터 id)``. 캐릭터 업적이 아니면 None."""
    match = CHARACTER_KEY.match(key)
    return (match.group(1), int(match.group(2))) if match else None


def has_sleeve(kind, character_id):
    """그 종류의 슬리브가 있는 캐릭터인지. 일러스트와 비전서는 그림이 준비된 캐릭터에게만 있다."""
    return kind == WIN or character_id in {MISSION: ART_SLEEVE_CHARACTERS, TUTOR: TOME_SLEEVES}.get(kind, ())


def _picture_rewards():
    """단계 key → 그 단계가 여는 그림 꾸미기 ``[(종류, 꾸미기)]``."""
    rewards = {}
    for items in (PANELS, BOARDS, FRAMES):
        for item in items.values():
            if item.achievement:
                rewards.setdefault(item.achievement, []).append((item.kind, item))
    return rewards


PICTURE_REWARDS = _picture_rewards()


class PlayerStats:
    """업적에 쓰는 통계. 필요한 값만 그때 한 번 센다."""

    def __init__(self, user, *, held=None):
        self.user = user
        self._held = held

    def _public_decks(self):
        from deck.models import Deck

        return self._decks().filter(visibility=Deck.VISIBILITY_PUBLIC)

    @cached_property
    def _user_data(self):
        from .models import UserData

        return UserData.objects.filter(user=self.user).first()

    @cached_property
    def _activity(self):
        return (self._user_data.activity or {}) if self._user_data else {}

    @cached_property
    def public_deck_characters(self):
        return self._public_decks().exclude(character_id=NEUTRAL_CHARACTER_ID).values('character_id').distinct().count()

    @cached_property
    def public_deck_likes(self):
        from deck.models import DeckLike

        return DeckLike.objects.filter(
            deck__author=self.user, deck__deleted=False, deck__visibility='public', like=True,
        ).exclude(author=self.user).count()

    @cached_property
    def deck_bookmarks_received(self):
        from deck.models import DeckLike

        return DeckLike.objects.filter(
            deck__author=self.user, deck__deleted=False, deck__visibility='public', bookmark=True,
        ).exclude(author=self.user).count()

    @cached_property
    def deck_curations(self):
        from deck.models import DeckLike

        return (
            DeckLike.objects.filter(author=self.user, deck__deleted=False, deck__visibility='public')
            .exclude(deck__author=self.user)
            .filter(Q(like=True) | Q(bookmark=True))
            .count()
        )

    @cached_property
    def deck_comments_written(self):
        from deck.models import DeckComment

        rows = (
            DeckComment.objects.filter(author=self.user, deleted=False, deck__deleted=False, deck__visibility='public')
            .exclude(deck__author=self.user)
            .values_list('deck_id', 'content')
        )
        return len({deck_id for deck_id, content in rows if len((content or '').strip()) >= 10})

    @cached_property
    def reserve_decks(self):
        return self._decks().filter(reserve_entries__isnull=False).distinct().count()

    @cached_property
    def deck_regulations(self):
        return self._decks().exclude(regulation_version_id=None).values('regulation_version_id').distinct().count()

    @cached_property
    def deck_share(self):
        return int(self._activity.get('deck_share') or 0)

    @cached_property
    def long_popular_decks(self):
        from deck.models import DeckLike

        candidates = [
            deck_id for deck_id, desc in self._public_decks().values_list('id', 'description')
            if len((desc or '').strip()) >= 500
        ]
        if not candidates:
            return 0
        counts = (
            DeckLike.objects.filter(deck_id__in=candidates, like=True)
            .exclude(author=self.user)
            .values_list('deck_id')
            .annotate(n=Count('id'))
        )
        return sum(n >= 5 for _, n in counts)

    @cached_property
    def cs_authored_decks(self):
        from statistic.models import CSDeck

        return CSDeck.objects.filter(deck__author=self.user).count()

    @cached_property
    def decks(self):
        return self._decks().count()

    @cached_property
    def deck_characters(self):
        return self._decks().values('character_id').distinct().count()

    @cached_property
    def deck_likes(self):
        from deck.models import DeckLike

        return DeckLike.objects.filter(
            deck__author=self.user, deck__deleted=False, like=True,
        ).exclude(author=self.user).count()

    def _decks(self):
        from deck.models import Deck

        return Deck.objects.filter(author=self.user, deleted=False, tournament_copy=False)

    @cached_property
    def _games(self):
        """끝까지 마친 자동 판정 대전을 오래된 순서로. 자리마다 쿼리 한 번이다.

        한 계정이 양쪽에 앉은 대전은 세지 않는다. ``rival``은 로그인한 상대의 계정 id(AI와 비로그인 상대는 None)다.
        """
        from battlelog.models import SimulatorGameRecord

        def character(value):
            value = (value or {}).get('id')
            return int(value) if str(value or '').isdigit() else None

        games = []
        for side, mine, other in (('p1', 'player1', 'player2'), ('p2', 'player2', 'player1')):
            rows = (
                SimulatorGameRecord.objects
                .filter(status=SimulatorGameRecord.STATUS_FINISHED, **{f'{mine}_user': self.user})
                .exclude(**{f'{other}_user': self.user})
                .order_by()
                .values_list(
                    'started_at', 'winner', 'reason', 'highlights', f'{mine}_character', f'{other}_character',
                    f'{other}_controller', f'{other}_user', 'ai_level', 'turns',
                )
            )
            games += [
                {
                    'at': at, 'won': winner == side, 'knockout': reason == 'hp_zero', 'facts': (highlights or {}).get(side) or {},
                    'character': character(me), 'against': character(them), 'ai': controller == 'ai',
                    'rival': rival if controller == 'human' else None, 'reason': reason, 'turns': turns,
                    'hard': controller == 'ai' and level == 'hard',
                }
                for at, winner, reason, highlights, me, them, controller, rival, level, turns in rows
            ]
        return sorted(games, key=lambda game: game['at'])

    @cached_property
    def _wins(self):
        return [game for game in self._games if game['won']]

    # 플레이 도전은 어려움 AI나 로그인한 다른 플레이어를 상대한 판만 센다. 난이도를 남기기 전(2026-12-23 전)의 AI 대전은 알 수 없어 뺀다.
    @cached_property
    def _rated(self):
        return [game for game in self._games if game['rival'] or game['hard']]

    @cached_property
    def _new_wins(self):
        """플레이 도전 가운데 업데이트 이후로만 세는 것이 보는 이긴 판"""
        return [game for game in self._rated if game['won'] and game['at'] >= COUNT_SINCE]

    @cached_property
    def hard_ai_wins(self):
        return sum(game['hard'] for game in self._new_wins)

    @cached_property
    def blitz_wins(self):
        return sum(0 < game['turns'] <= BLITZ_TURNS and game['reason'] not in QUIT_REASONS for game in self._new_wins)

    @cached_property
    def champions_beaten(self):
        """이긴 상대 가운데 우승 업적을 이룬 사람의 수"""
        from .models import UserAchievement

        rivals = {game['rival'] for game in self._new_wins} - {None}
        return UserAchievement.objects.filter(user__in=rivals, key='tournament_win').count() if rivals else 0

    @cached_property
    def hunts(self):
        """상대 캐릭터 id → 이긴 판 수"""
        return Counter(game['against'] for game in self._new_wins if game['against'] not in (None, NEUTRAL_CHARACTER_ID))

    @cached_property
    def quick_wait_minutes(self):
        from battlelog.play_rooms import longest_quick_wait

        return int(longest_quick_wait(self.user, COUNT_SINCE).total_seconds() // 60)

    def _sum(self, fact):
        return sum(game['facts'].get(fact, 0) for game in self._rated)

    @cached_property
    def dealt(self):
        return self._sum('dealt')

    @cached_property
    def healed(self):
        return self._sum('healed')

    @cached_property
    def blocked(self):
        return self._sum('blocked')

    @cached_property
    def scenes(self):
        return self._sum('scenes')

    @cached_property
    def full_frame_catches(self):
        return self._sum('full_frame')

    @cached_property
    def mind_controls(self):
        return self._sum('mind_control')

    @cached_property
    def battles(self):
        return len(self._games)

    @cached_property
    def ai_wins(self):
        return sum(game['ai'] for game in self._wins)

    @cached_property
    def pvp_wins(self):
        return sum(bool(game['rival']) for game in self._wins)

    @cached_property
    def win_streak(self):
        """로그인한 다른 플레이어를 상대로 이어 간 가장 긴 연승. 그사이의 AI 대전은 연승을 끊지 않는다."""
        best = current = 0
        for game in self._games:
            if game['rival']:
                current = current + 1 if game['won'] else 0
                best = max(best, current)
        return best

    @cached_property
    def attendance(self):
        """대전한 날이 이어진 가장 긴 일수(한국 날짜)."""
        best = current = 0
        previous = None
        for day in sorted({timezone.localtime(game['at']).date() for game in self._games}):
            current = current + 1 if previous and day - previous == timedelta(days=1) else 1
            best, previous = max(best, current), day
        return best

    @cached_property
    def opponents(self):
        return len({game['rival'] for game in self._games if game['rival']})

    @cached_property
    def winning_characters(self):
        return len({game['character'] for game in self._wins} - {None, NEUTRAL_CHARACTER_ID})

    @cached_property
    def mirror_wins(self):
        return sum(bool(game['character']) and game['character'] == game['against'] for game in self._wins)

    @cached_property
    def comebacks(self):
        return sum(0 < game['facts'].get('low', 0) <= COMEBACK_HP for game in self._wins)

    @cached_property
    def flawless_wins(self):
        return sum(game['knockout'] and game['facts'].get('taken') == 0 for game in self._wins)

    @cached_property
    def best_combo(self):
        return max((game['facts'].get('combo', 0) for game in self._games), default=0)

    @cached_property
    def ultimate_finishes(self):
        return sum(game['knockout'] and bool(game['facts'].get('ultimate')) for game in self._wins)

    @cached_property
    def feats(self):
        """캐릭터 도전의 기록 {업적 key: 수}. 한 게임의 최고 기록이고, 목록으로 남은 것(예고장)은 모든 게임의 것을 합쳐 센다."""
        best, collected = Counter(), {}
        for game in self._games:
            for key, value in (game['facts'].get('feats') or {}).items():
                if isinstance(value, list):
                    collected.setdefault(key, set()).update(value)
                else:
                    best[key] = max(best[key], value)
        return best | Counter({key: len(items) for key, items in collected.items()})

    def count(self, item):
        """업적 하나를 지금까지 센 수"""
        if item.manual:
            return 0
        return self.feats[item.key] if item.feat else getattr(self, item.stat)

    @cached_property
    def _tournament_stats(self):
        from tournament.history import tournament_achievement_stats

        return tournament_achievement_stats(self.user, CHAMPION_MINIMUM_PLAYERS)

    @cached_property
    def tournaments_hosted_qualified(self):
        return self._tournament_stats['hosted_qualified']

    @cached_property
    def max_hosted_players(self):
        return self._tournament_stats['max_hosted_players']

    @cached_property
    def tournament_modes(self):
        return self._tournament_stats['modes']

    @cached_property
    def tournament_formats(self):
        return self._tournament_stats['formats']

    @cached_property
    def cs_records(self):
        return self._tournament_stats['cs_records']

    @cached_property
    def tournaments_runner_up(self):
        return self._tournament_stats['runner_up']

    @cached_property
    def third_place_wins(self):
        return self._tournament_stats['third_place_wins']

    @cached_property
    def losers_bracket_wins(self):
        return self._tournament_stats['losers_bracket_wins']

    @cached_property
    def undefeated_wins(self):
        return self._tournament_stats['undefeated_wins']

    @cached_property
    def full_set_wins(self):
        return self._tournament_stats['full_set_wins']

    @cached_property
    def _card_comments(self):
        from card.models import CardComment

        return list(CardComment.objects.filter(author=self.user).values_list('card_id', 'score', 'comment', 'card__character_id'))

    @cached_property
    def _character_comments(self):
        from card.models import CharacterComment

        return list(
            CharacterComment.objects.filter(author=self.user)
            .values_list('character_id', 'comment', 'power', 'combo', 'reversal', 'safety', 'tempo')
        )

    @cached_property
    def total_reviews(self):
        return len(self._card_comments) + len(self._character_comments)

    @cached_property
    def card_reviews(self):
        return len({card_id for card_id, _score, comment, _char in self._card_comments if len((comment or '').strip()) >= 10})

    @cached_property
    def character_reviews(self):
        return len({
            char_id for char_id, comment, *scores in self._character_comments
            if char_id != NEUTRAL_CHARACTER_ID and len((comment or '').strip()) >= 10 and all(s is not None for s in scores)
        })

    @cached_property
    def contrarian_reviews(self):
        from django.db.models import Avg
        from card.models import CardComment

        my_scores = {card_id: score for card_id, score, _comment, _char in self._card_comments if score is not None}
        if not my_scores:
            return 0
        agg = (
            CardComment.objects.filter(card_id__in=my_scores.keys())
            .exclude(author=self.user)
            .values('card_id')
            .annotate(cnt=Count('id'), avg=Avg('score'))
        )
        return sum(row['cnt'] >= 5 and row['avg'] is not None and abs(my_scores[row['card_id']] - row['avg']) >= 2 for row in agg)

    @cached_property
    def scholar_characters(self):
        from card.models import Card

        reviewed = {
            card_id for card_id, _score, comment, char_id in self._card_comments
            if char_id != NEUTRAL_CHARACTER_ID and len((comment or '').strip()) >= 10
        }
        if not reviewed:
            return 0
        candidate_chars = {
            char_id for card_id, _score, comment, char_id in self._card_comments
            if card_id in reviewed
        }
        totals = dict(
            Card.objects.filter(character_id__in=candidate_chars)
            .values_list('character_id')
            .annotate(n=Count('id')),
        )
        mine = Counter(char_id for card_id, _score, comment, char_id in self._card_comments if card_id in reviewed)
        return sum(totals.get(char_id, 0) > 0 and mine[char_id] >= totals[char_id] for char_id in candidate_chars)

    @cached_property
    def saved_replays(self):
        from battlelog.models import SavedReplay

        return SavedReplay.objects.filter(user=self.user).count()

    @cached_property
    def spectator_replays(self):
        from battlelog.models import SavedReplay

        return (
            SavedReplay.objects.filter(user=self.user)
            .exclude(record__player1_user=self.user)
            .exclude(record__player2_user=self.user)
            .count()
        )

    @cached_property
    def published_replays(self):
        from battlelog.models import SavedReplay

        return SavedReplay.objects.filter(user=self.user, is_public=True).exclude(title='').count()

    @cached_property
    def combo_routes(self):
        from battlelog.models import ComboResearchRoute

        return ComboResearchRoute.objects.filter(author=self.user).count()

    @cached_property
    def combo_route_characters(self):
        from battlelog.models import ComboResearchRoute

        return (
            ComboResearchRoute.objects.filter(author=self.user, is_public=True)
            .exclude(character_id=NEUTRAL_CHARACTER_ID)
            .values('character_id')
            .distinct()
            .count()
        )

    @cached_property
    def best_route_damage(self):
        from django.db.models import Max
        from battlelog.models import ComboResearchRoute

        return ComboResearchRoute.objects.filter(author=self.user).aggregate(m=Max('damage'))['m'] or 0

    @cached_property
    def profile_complete(self):
        data = self._user_data
        if not data:
            return 0
        filled = (
            bool((data.nickname or '').strip())
            and bool(data.character_id)
            and bool(data.title)
            and bool(data.panel)
            and data.panel != 'default'
        )
        return int(filled)

    @cached_property
    def cosmetics_unlocked(self):
        held = self._held if self._held is not None else earned_keys(self.user)
        return count_unlocked_looks(held)

    @cached_property
    def account_age_days(self):
        if not self.user.date_joined:
            return 0
        return max(0, (timezone.now() - self.user.date_joined).days)

    @cached_property
    def joined_early(self):
        return int(bool(self.user.date_joined and self.user.date_joined < COUNT_SINCE))

    @cached_property
    def calculator_sessions(self):
        from battlelog.models import BattleSession

        return BattleSession.objects.filter(created_by=self.user, session_type=BattleSession.SESSION_STANDALONE).count()

    @cached_property
    def sudden_death_sessions(self):
        from battlelog.models import BattleSession

        return BattleSession.objects.filter(
            created_by=self.user, session_type=BattleSession.SESSION_STANDALONE, sudden_death=True,
        ).count()

    @cached_property
    def rules_read_count(self):
        return len(set(self._activity.get('rules_read') or ()) & {'guide', 'comprehensive', 'tournament', 'qna'})

    @cached_property
    def languages_used(self):
        used = set(self._activity.get('languages') or ())
        if self._user_data and self._user_data.language:
            used.add(self._user_data.language)
        return len(used & {'ko', 'en', 'ja'})

    @cached_property
    def random_picks(self):
        return int(self._activity.get('random_picks') or 0)

    @cached_property
    def character_wins(self):
        """캐릭터 업적의 종류 → {캐릭터 id: 이긴 판 수}.

        숙련은 상대를 가리지 않는다. 달인은 ``pvp_wins``처럼 로그인한 다른 플레이어를 이긴 판만 센다.
        """
        wins = {WIN: Counter(), MISSION: Counter()}
        for game in self._wins:
            if game['character'] and game['character'] != NEUTRAL_CHARACTER_ID:
                wins[WIN][game['character']] += 1
                wins[MISSION][game['character']] += bool(game['rival'])
        return wins

    @cached_property
    def tournaments_joined(self):
        from statistic.models import CSDeck
        from tournament.models import Tournament, TournamentParticipant

        return CSDeck.objects.filter(user_model=self.user).count() + TournamentParticipant.objects.filter(
            user=self.user, dropped=False,
        ).exclude(tournament__status=Tournament.STATUS_REGISTRATION).count()

    @cached_property
    def tournaments_hosted(self):
        from tournament.models import Tournament

        return Tournament.objects.filter(organizer=self.user, status=Tournament.STATUS_FINISHED).count()

    @cached_property
    def tournaments_won(self):
        return self._tournament_stats['won']

    @cached_property
    def new_lcdcs_1(self):
        return self._played_in(NEW_LCDCS_1_TOURNAMENT_ID)

    def _played_in(self, tournament_id):
        """그 대회에 참가했으면 1. 한 경기도 치르지 않고 기권한 사람은 뺀다."""
        from tournament.models import TournamentParticipant

        return int(
            TournamentParticipant.objects.filter(user=self.user, tournament_id=tournament_id, ai_deck__isnull=True)
            .filter(Q(dropped=False) | Q(matches_as_player1__isnull=False) | Q(matches_as_player2__isnull=False))
            .exists(),
        )


def earned_keys(user):
    from .models import UserAchievement

    return set(UserAchievement.objects.filter(user=user).values_list('key', flat=True))


def count_unlocked_looks(held):
    """기본을 제외한 해금된 패널·대전판·테두리·슬리브 수(칭호 제외)."""
    count = 0
    for items in (PANELS, BOARDS, FRAMES):
        count += sum(1 for item in items.values() if item.achievement and item.achievement in held)
    for key in held:
        part = split_character_key(key)
        if part and part[0] in SLEEVE_KEYS and has_sleeve(part[0], part[1]):
            count += 1
    return count


def newly_earned(user, held):
    """``held`` 말고 새로 이룬 단계의 key 목록. 기록하지는 않는다."""
    stats = PlayerStats(user, held=held)
    fresh = []
    deferred = []
    for item in ACHIEVEMENTS.values():
        if item.manual:
            continue
        waiting = [tier for tier in item.tiers if tier.key not in held]
        if not waiting:
            continue
        if item.stat == 'cosmetics_unlocked':
            deferred.append((item, waiting))
            continue
        fresh += [tier.key for tier in waiting if stats.count(item) >= tier.goal]
    fresh += [
        character_key(kind, pk) for kind, goal in CHARACTER_WINS.items() for pk, wins in sorted(stats.character_wins[kind].items())
        if wins >= goal and has_sleeve(kind, pk) and character_key(kind, pk) not in held
    ]
    fresh += [
        hunt_stage_key(pk, goal) for pk, wins in sorted(stats.hunts.items()) for goal, _ in HUNT_STAGES
        if wins >= goal and hunt_stage_key(pk, goal) not in held
    ]
    if deferred:
        looks = count_unlocked_looks(set(held) | set(fresh))
        for _item, waiting in deferred:
            fresh += [tier.key for tier in waiting if looks >= tier.goal]
    return fresh


def evaluate(user):
    """새로 이룬 단계를 기록하고 그 key 목록을 돌려준다."""
    from .models import UserAchievement

    fresh = newly_earned(user, earned_keys(user))
    if fresh:
        # 두 창에서 동시에 열어도 한 번만 남는다(user·key 유일 제약).
        UserAchievement.objects.bulk_create(
            [UserAchievement(user=user, key=key) for key in fresh], ignore_conflicts=True,
        )
    return fresh


def characters_with_cosmetics(ids=None):
    """슬리브를 열 수 있는 캐릭터. ``ids``가 있으면 그 가운데서만 찾는다."""
    from card.models import Character

    queryset = Character.objects.exclude(pk=NEUTRAL_CHARACTER_ID).prefetch_related('translations').order_by('id')
    return list(queryset if ids is None else queryset.filter(pk__in=ids))


def character_look_name(kind, character, language):
    """캐릭터 꾸미기의 이름. 비전서는 패널과 슬리브의 이름이 같다."""
    return ui_text(LOOK_NAMES[kind], language).format(name=translated_character_field(character, language, 'name'))


def character_sleeve(kind, character, language):
    """캐릭터 슬리브의 모양과 이름. ``kind``: 숙련이면 단색, 달인이면 카드 일러스트, 튜토리얼 제작자면 비전서."""
    look = sleeve_for(SLEEVE_KEYS[kind](character.pk), character_color(character.pk, character.color))
    return {**look, 'name': character_look_name(kind, character, language)}


# ---------------------------------------------------------------------------
# 화면에 보일 모양. 일반 업적과 캐릭터 업적을 같은 모양(spec)으로 옮긴 뒤 줄을 만든다.


def _reward(kind, look, language):
    return {
        'kind': kind,
        'kind_label': ui_text(KIND_LABELS[kind], language),
        'key': look['key'],
        'name': look['name'],
        **{field: look.get(field, '') for field in ('background', 'border', 'ink', 'accent', 'image')},
    }


def _title_reward(key, text, language):
    return _reward('title', {'key': key, 'name': text}, language)


def _spec(item, language):
    """일반 업적 → ``{key, group, name, stat, stages: [{key, goal, description, rewards}]}``"""
    stages = []
    for tier in item.tiers:
        rewards = [
            _reward(kind, look.payload() | {'name': ui_text(look.name, language)}, language)
            for kind, look in PICTURE_REWARDS.get(tier.key, ())
        ]
        if tier.title:
            rewards.append(_title_reward(tier.key, ui_text(tier.title, language), language))
        stages.append({
            'key': tier.key, 'goal': tier.goal, 'rewards': rewards,
            'description': ui_text(item.description, language).format(count=tier.goal),
        })
    group = item.group or ('hidden' if item.hidden else 'general')
    return {
        'key': item.key, 'group': group, 'name': ui_text(item.name, language), 'stages': stages,
        'notes': item.notes,
    }


def _character_spec(kind, character, language):
    if kind == HUNT:
        return _hunt_spec(character, language)
    # 비전서는 세지 않고 준다. 이룬 사람에게만 보이므로 목표는 언제나 1/1이다.
    goal = CHARACTER_WINS.get(kind, 1)
    values = {'name': translated_character_field(character, language, 'name'), 'count': goal}
    key, name = character_key(kind, character.pk), ui_text(CHARACTER_NAMES[kind], language).format(**values)
    rewards = _character_pictures(kind, key, character, language)
    if has_sleeve(kind, character.pk):
        rewards.append(_reward('sleeve', character_sleeve(kind, character, language), language))
    if kind == MISSION:
        rewards.append(_title_reward(key, name, language))
    elif kind == TUTOR:
        title = ui_text(TUTOR_TITLES.get(character.pk, TUTOR_TITLE), language).format(**values)
        rewards.append(_title_reward(key, title, language))
    return {
        'key': key, 'group': kind, 'name': name,
        'stages': [{
            'key': key, 'goal': goal, 'rewards': rewards,
            'description': ui_text(CHARACTER_DESCRIPTIONS[kind], language).format(**values),
        }],
    }


def _character_pictures(kind, key, character, language):
    return [
        _reward(item_kind, look.payload() | {'name': character_look_name(kind, character, language)}, language)
        for item_kind, look in PICTURE_REWARDS.get(key, ())
    ]


def _hunt_spec(character, language):
    name = translated_character_field(character, language, 'name')
    stages = []
    for goal, title in HUNT_STAGES:
        key = hunt_stage_key(character.pk, goal)
        rewards = _character_pictures(HUNT, key, character, language)
        if title:
            rewards.append(_title_reward(key, ui_text(title, language).format(name=name), language))
        stages.append({
            'key': key, 'goal': goal, 'rewards': rewards,
            'description': ui_text(CHARACTER_DESCRIPTIONS[HUNT], language).format(name=name, count=goal),
        })
    return {
        'key': hunt_key(character.pk), 'group': HUNT, 'name': ui_text(CHARACTER_NAMES[HUNT], language).format(name=name), 'stages': stages,
        'notes': (RATED, SINCE),
    }


def _specs(keys, language):
    """업적 key나 단계 key의 목록 → ``{그 key: spec}``. 지금은 없는 것은 뺀다."""
    owners = {tier.key: item for item in ACHIEVEMENTS.values() for tier in item.tiers} | ACHIEVEMENTS
    parts = {key: split_character_key(key) for key in keys}
    ids = [part[1] for part in parts.values() if part]
    characters = {item.pk: item for item in characters_with_cosmetics(ids)} if ids else {}
    found = {}
    for key, part in parts.items():
        if key in owners:
            found[key] = _spec(owners[key], language)
        elif part and part[1] in characters and (part[0] in (TUTOR, HUNT) or has_sleeve(*part)):
            found[key] = _character_spec(part[0], characters[part[1]], language)
    return found


def legacy_reward(rewards, language):
    """앱 1.9.0까지 읽는 보상 하나. 그 앱은 패널과 슬리브만 그릴 줄 안다."""
    if not rewards:
        return _reward('panel', {'key': '', 'name': ui_text('없음', language)}, language) | {'kind_label': ui_text('보상', language)}
    reward = next((item for item in rewards if item['background']), rewards[0])
    return reward if reward['kind'] == 'sleeve' else reward | {'kind': 'panel'}


def _stage_name(spec, index, language):
    if len(spec['stages']) == 1:
        return spec['name']
    return ui_text('{name} {stage}단계', language).format(name=spec['name'], stage=index + 1)


def describe(keys, language):
    """달성 기록의 key 목록 → 해금 알림에 보일 줄(이름·설명·열린 것)."""
    rows = []
    for key, spec in _specs(keys, language).items():
        index, stage = next(((n, item) for n, item in enumerate(spec['stages']) if item['key'] == key), (0, None))
        if stage:
            rows.append({
                'key': key, 'name': _stage_name(spec, index, language), 'description': stage['description'],
                'rewards': stage['rewards'], 'reward': legacy_reward(stage['rewards'], language),
            })
    return rows


def achievement_ratios():
    """단계 key → 이룬 사람의 비율(%). 분모는 쓸 수 있는 모든 계정이다(대회의 AI 참가자와 막힌 계정은 뺀다)."""
    from .models import UserAchievement

    total = User.objects.filter(is_active=True).count()
    counts = UserAchievement.objects.filter(user__is_active=True).order_by().values_list('key').annotate(n=Count('id'))
    return {key: count * 100 / total for key, count in counts} if total else {}


def ratio_text(percent, language):
    """``12.3%``. 아주 적으면 0으로 보이지 않게 ``0.1% 미만``으로 적는다."""
    if 0 < percent < .1:
        return ui_text('0.1% 미만', language)
    return f'{percent:.1f}'.removesuffix('.0') + '%'


def _row(spec, earned, ratios, language, *, value=None, concealed=False):
    """업적 한 줄. ``earned``는 {단계 key: 이룬 때}, ``value``는 지금까지 센 수를 돌려주는 함수(없으면 진행도를 세지 않는다)."""
    stages = spec['stages']
    done = [stage for stage in stages if stage['key'] in earned]
    current = next((stage for stage in stages if stage['key'] not in earned), stages[-1])
    complete = len(done) == len(stages)
    count = current['goal'] if complete else min(value(), current['goal']) if value else 0
    # 비율은 지금까지 이룬 단계의 것이다. 아직 하나도 이루지 못했으면 첫 단계의 것을 보여 준다.
    ratio = ratios.get((done[-1] if done else stages[0])['key'], 0)
    hint = ui_text('조건은 비밀입니다.', language)
    return {
        'key': spec['key'],
        'name': spec['name'],
        'description': hint if concealed else current['description'],
        # 각주(원문). 번호는 묶음을 만들 때 붙인다(``number_notes``).
        'notes': () if concealed else spec.get('notes', ()),
        'goal': current['goal'],
        'value': count,
        'percent': round(count * 100 / current['goal']),
        # 모든 단계를 이뤘는지. 단계가 남았으면 stage가 이룬 단계 수다.
        'earned': complete,
        'stage': len(done),
        'stage_count': len(stages),
        'stages': [
            {
                'number': number, 'goal': stage['goal'], 'earned': stage['key'] in earned,
                'description': hint if concealed else stage['description'], 'rewards': stage['rewards'],
            }
            for number, stage in enumerate(stages, start=1)
        ],
        'earned_at': earned[done[-1]['key']] if done else None,
        'rewards': current['rewards'],
        'reward': legacy_reward(current['rewards'], language),
        'ratio': ratio,
        'ratio_text': ratio_text(ratio, language),
    }


def number_notes(rows, language):
    """줄의 각주(``notes``)를 이 묶음에서의 번호로 바꾸고, 묶음 아래에 적을 각주 ``[{number, text}]``를 돌려준다."""
    used = [note for note in FOOTNOTES if any(note in row['notes'] for row in rows)]
    for row in rows:
        row['notes'] = [number for number, note in enumerate(used, start=1) if note in row['notes']]
    return [{'number': number, 'text': ui_text(note, language)} for number, note in enumerate(used, start=1)]


def achievement_groups(user, language, *, progress, viewer):
    """업적 화면의 묶음 ``[{key, title, note, footnotes, earned, total, rows}]``. 보일 줄이 없는 묶음은 뺀다.

    ``earned``와 ``total``은 단계마다 하나로 센 수다. 이룬 것만 보이는 묶음의 ``total``은 None이다.

    ``progress``면 이루지 못한 업적의 진행도도 센다(본인 화면). ``viewer``는 보고 있는 사람이다. 자기가 이루지 못한
    히든 업적의 조건은 가려서 보인다.
    """
    from .models import UserAchievement

    earned = dict(UserAchievement.objects.filter(user=user).values_list('key', 'earned_at'))
    known = earned.keys() if viewer == user else earned_keys(viewer) if viewer.is_authenticated else set()
    stats, ratios = PlayerStats(user), achievement_ratios()
    rows = {key: [] for key, _, _ in GROUPS}
    for item in ACHIEVEMENTS.values():
        if (item.limited or item.hidden or item.manual) and not any(tier.key in earned for tier in item.tiers):
            continue
        concealed = item.hidden and not any(tier.key in known for tier in item.tiers)
        spec = _spec(item, language)
        value = (lambda: stats.count(item)) if progress else None
        rows[spec['group']].append(_row(spec, earned, ratios, language, value=value, concealed=concealed))
    characters = characters_with_cosmetics()
    for kind in CHARACTER_WINS:
        for character in characters:
            if has_sleeve(kind, character.pk):
                value = (lambda: stats.character_wins[kind][character.pk]) if progress else None
                rows[kind].append(_row(_character_spec(kind, character, language), earned, ratios, language, value=value))
    for character in characters:
        value = (lambda: stats.hunts[character.pk]) if progress else None
        rows[HUNT].append(_row(_hunt_spec(character, language), earned, ratios, language, value=value))
    rows[TUTOR] = [
        _row(_character_spec(TUTOR, character, language), earned, ratios, language)
        for character in characters if character_key(TUTOR, character.pk) in earned
    ]
    return [
        {
            'key': key, 'title': ui_text(title, language), 'note': ui_text(note, language),
            'footnotes': number_notes(rows[key], language),
            'earned': sum(row['stage'] for row in rows[key]),
            'total': None if key in EARNED_ONLY_GROUPS else sum(row['stage_count'] for row in rows[key]),
            'rows': rows[key],
        }
        for key, title, note in GROUPS if rows[key]
    ]


def unlocked_cosmetics(user):
    """이 계정이 쓸 수 있는 꾸미기 ``{종류: key 집합}``. 칭호의 key는 그 칭호를 준 단계의 key다."""
    held = earned_keys(user)
    titled = {tier.key for item in ACHIEVEMENTS.values() for tier in item.tiers if tier.title}
    parts = [part for part in map(split_character_key, held) if part]
    return {
        **{
            kind: {item.key for item in items.values() if not item.achievement or item.achievement in held}
            for kind, items in (('panel', PANELS), ('board', BOARDS), ('frame', FRAMES))
        },
        'sleeve': {*FREE_SLEEVES, *(SLEEVE_KEYS[kind](pk) for kind, pk in parts if has_sleeve(kind, pk))},
        'title': (titled & held) | {
            character_key(kind, pk) for kind, pk in parts if kind == TUTOR or kind == MISSION and has_sleeve(kind, pk)
        } | {key for key in held if key.startswith(f'{HUNT}-') and key.endswith(tuple(f'_{goal}' for goal, title in HUNT_STAGES if title))},
    }


def title_choices(keys, language):
    """칭호 key 목록 → ``[{key, name}]``. 업적을 적은 순서대로."""
    order = {tier.key: n for n, tier in enumerate(tier for item in ACHIEVEMENTS.values() for tier in item.tiers)}
    rows = []
    for key, spec in _specs(sorted(keys, key=lambda key: (order.get(key, len(order)), key)), language).items():
        rewards = [item for stage in spec['stages'] if stage['key'] == key for item in stage['rewards'] if item['kind'] == 'title']
        rows += [{'key': key, 'name': item['name']} for item in rewards]
    return rows


def featured_choices(user, language):
    """대표 업적으로 고를 수 있는(한 단계라도 이룬) 업적 ``[{key, name}]``. 단계가 오르면 대표 업적도 함께 오른다."""
    order = {key: n for n, key in enumerate(ACHIEVEMENTS)}
    keys = sorted(set(map(achievement_key, earned_keys(user))), key=lambda key: (order.get(key, len(order)), key))
    return [{'key': key, 'name': spec['name']} for key, spec in _specs(keys, language).items()]


def featured_row(user, key, language, *, viewer):
    """프로필에 보일 대표 업적 한 줄. 이루지 못했거나 사라진 업적이면 None."""
    from .models import UserAchievement

    spec = _specs([key], language).get(key) if key else None
    if not spec:
        return None
    stage_keys = {stage['key'] for stage in spec['stages']}
    earned = dict(UserAchievement.objects.filter(user=user, key__in=stage_keys).values_list('key', 'earned_at'))
    if not earned:
        return None
    concealed = spec['group'] == 'hidden' and viewer != user and not (
        viewer.is_authenticated and stage_keys & earned_keys(viewer)
    )
    row = _row(spec, earned, achievement_ratios(), language, concealed=concealed)
    done = row['stages'][row['stage'] - 1]
    return {**row, 'name': _stage_name(spec, row['stage'] - 1, language), 'description': done['description']}
