"""관리자 화면에 보일 칸 이름.

모델의 ``verbose_name``에 적으면 마이그레이션이 칸마다 생기고 사이트의 공개 양식 이름까지 바뀐다. 그래서 관리자 화면에서만 쓰는
이름을 여기에 모은다. 모델에 이미 이름을 적은 칸은 그 이름을 쓴다.
"""
from functools import lru_cache

# 여러 모델에 같은 뜻으로 나오는 칸
COMMON = {
    'name': '이름', 'description': '설명', 'title': '제목', 'content': '내용', 'text': '본문', 'note': '메모',
    'language': '언어', 'code': '코드', 'version': '버전', 'status': '상태', 'tags': '태그', 'summary': '요약',
    'author': '작성자', 'user': '회원', 'character': '캐릭터', 'card': '카드', 'deck': '덱', 'pack': '팩',
    'created': '만든 때', 'created_at': '만든 때', 'updated_at': '고친 때', 'created_by': '만든 사람',
    'published_at': '게시한 때', 'started_at': '시작한 때', 'ended_at': '끝난 때', 'finished_at': '끝난 때',
    'expires_at': '만료되는 때', 'is_active': '사용 중', 'is_public': '공개', 'priority': '우선순위', 'sort_order': '정렬 순서',
    'schema_version': '형식 버전', 'session': '세션', 'token': '토큰', 'view_token': '관전 토큰',
    'player1_name': 'P1 이름', 'player2_name': 'P2 이름', 'player1_character': 'P1 캐릭터', 'player2_character': 'P2 캐릭터',
    'player1_controller': 'P1 조작', 'player2_controller': 'P2 조작', 'player1_token': 'P1 토큰', 'player2_token': 'P2 토큰',
    'ruleset_release': '규칙 릴리스', 'ai_policy': 'AI 정책', 'regulation_version': '레귤레이션 버전',
    'tournament': '대회', 'participant': '참가자', 'count': '장수', 'comment': '코멘트', 'uploaded': '올린 때', 'file': '파일',
}

MODEL_LABELS = {
    'card.character': {
        'name': '캐릭터명', 'localization_key': '번역 키', 'group': '소속', 'datas': '상세 페이지 데이터(JSON)',
        'img': '대표 이미지 주소', 'sd_img': 'SD 이미지 주소', 'icon_img': '아이콘 주소', 'body_img': '전신 이미지 주소',
        'color': '대표 색', 'pack': '출시 팩',
    },
    'card.charactertranslation': {'name': '캐릭터명', 'group': '소속', 'datas': '상세 페이지 데이터(JSON)'},
    'card.card': {
        'name': '카드명', 'ruby': '루비(읽는 법)', 'frame': '속도', 'damage': '데미지', 'pos': '판정(상·중·하단)', 'body': '부위',
        'text': '효과', 'detail_text': '보충 설명', 'hit': '히트', 'guard': '가드', 'counter': '카운터', 'special': '특수 판정',
        'g_top': '상단 방어', 'g_mid': '중단 방어', 'g_bot': '하단 방어', 'type': '분류', 'ultimate': '얼티밋', 'code': '일련번호',
        'img': '이미지 주소', 'img_mid': '이미지 주소(중간)', 'img_sm': '이미지 주소(작음)', 'hiddenKeyword': '숨은 검색어',
        'keyword': '이 카드의 태그', 'search': '이 카드가 찾는 태그', 'effect_definition': '자동 효과 정의',
        'trait_config': '특성 설정(JSON)', 'effect_revision': '효과 개정 번호', 'effect_updated_at': '효과를 고친 때',
    },
    'card.cardtranslation': {
        'name': '카드명', 'ruby': '루비(읽는 법)', 'text': '효과', 'detail_text': '보충 설명', 'keyword': '이 카드의 태그',
        'hiddenKeyword': '숨은 검색어', 'search': '이 카드가 찾는 태그',
    },
    'card.cardcomment': {'score': '점수', 'created_at': '남긴 때'},
    'card.charactercomment': {
        'power': '파워', 'combo': '콤보', 'reversal': '리버설', 'safety': '안정성', 'tempo': '템포', 'created': '남긴 때',
    },
    'common.userdata': {
        'character': '대표 캐릭터', 'card1': '대표 카드 1', 'card2': '대표 카드 2', 'card3': '대표 카드 3', 'panel': '프로필 패널',
        'sleeve': '카드 슬리브', 'board': '대전판', 'frame': '테두리', 'character_sleeves': '캐릭터별 슬리브(JSON)', 'title': '칭호',
        'featured': '대표 업적',
    },
    'common.sitesettings': {'name': '설정 이름', 'setting': '값(JSON)'},
    'common.userachievement': {'key': '업적 키', 'earned_at': '이룬 때', 'seen_at': '알림을 본 때'},
    'common.termtranslation': {'source': '원문', 'text': '번역', 'category': '종류'},
    'common.translationsource': {
        'key': '키', 'category': '종류', 'source_text': '원문', 'source_data': '원문 데이터(JSON)', 'content_type': '가리키는 모델',
        'object_id': '가리키는 번호', 'field_name': '칸 이름',
    },
    'common.translationvalue': {'source': '원문', 'text': '번역', 'data': '번역 데이터(JSON)'},
    'common.rulebook': {
        'slug': '주소 이름', 'url_name': 'URL 이름', 'kicker': '머리말', 'updated_on': '개정일', 'visual_file': '비주얼 파일',
        'visual_css': '비주얼 CSS', 'visual_javascript': '비주얼 JavaScript', 'searchable': '검색 가능', 'anchor_prefix': '앵커 머리',
    },
    'common.rulebooktranslation': {'rulebook': '룰북', 'short_title': '짧은 제목'},
    'common.rule': {
        'rulebook': '룰북', 'parent': '상위 규칙', 'reference_name': '참조명', 'reference_aliases': '예전 참조명',
        'reference_targets': '참조 규칙', 'show_in_toc': '목차에 표시',
    },
    'common.ruletranslation': {'rule': '규칙'},
    'common.rulevisualguide': {'rulebook': '룰북', 'rule': '규칙', 'style_key': '스타일 키', 'css': 'CSS', 'javascript': 'JavaScript'},
    'common.rulevisualguidetranslation': {'guide': '비주얼 가이드'},
    'deck.deck': {
        'name': '덱 이름', 'trait_card': '특성', 'version': '카드 풀', 'keyword': '검색어', 'visibility': '공개 범위', 'locked': '잠금',
        'deleted': '삭제됨',
    },
    'deck.cardindeck': {'hand': '시작 패', 'side': '사이드'},
    'deck.regulation': {'owner': '만든 사람'},
    'deck.regulationversion': {'regulation': '레귤레이션', 'effective_date': '시행일', 'source': '출처 주소', 'rules': '규정(JSON)'},
    'qna.qna': {'question': '질문', 'answer': '답변', 'faq': 'FAQ', 'created_at': '올린 때'},
    'qna.qnarelation': {'qna': 'Q&A', 'card': '관련 카드'},
    'collection.collectioncard': {
        'name': '카드명', 'card': '원본 카드', 'item_type': '종류', 'rare': '레어도', 'code': '수록 번호', 'image': '이미지 주소',
        'img_sm': '이미지 주소(작음)', 'pack': '수록 팩',
    },
    'collection.collected': {'amount': '수량', 'category': '분류'},
    'collection.pack': {'name': '팩 이름', 'code': '팩 코드', 'released': '발매일'},
    'collection.packtranslation': {'name': '팩 이름'},
    'statistic.championship': {'name': '대회 이름', 'datetime': '열린 날'},
    'statistic.csdeck': {'cs': '대회', 'place_num': '순위', 'user': '입상자 이름', 'user_model': '입상자 계정'},
    'battlelog.battlesession': {
        'preparation': '준비 정보(JSON)', 'player1_trait_card': 'P1 특성', 'player2_trait_card': 'P2 특성', 'session_type': '종류',
        'control_token': '조작 토큰', 'tournament_match': '대회 매치', 'player1_initial_hp': 'P1 시작 HP', 'player2_initial_hp': 'P2 시작 HP',
        'player1_hp': 'P1 HP', 'player2_hp': 'P2 HP', 'player1_fp': 'P1 FP', 'player2_fp': 'P2 FP',
        'player1_passive_state': 'P1 패시브 상태(JSON)', 'player2_passive_state': 'P2 패시브 상태(JSON)',
        'timer_started_at': '타이머 시작', 'timer_duration_seconds': '타이머(초)', 'sudden_death': '서든 데스',
        'sudden_death_turns_remaining': '서든 데스 남은 턴', 'round_extra_seconds': '추가 시간(초)',
    },
    'battlelog.battleevent': {
        'event_uid': '기록 번호', 'actor': '조작한 회원', 'actor_label': '조작한 사람', 'event_type': '종류', 'target': '대상', 'amount': '변화량',
        'hp_before': '전 HP', 'hp_after': '후 HP', 'payload': '내용(JSON)', 'undone': '되돌림', 'undone_event': '되돌린 기록',
    },
    'battlelog.battleset': {
        'setup_snapshot': '시작 정보(JSON)', 'set_number': '세트', 'winner_side': '승자', 'player1_confirmed_at': 'P1 확인한 때',
        'player2_confirmed_at': 'P2 확인한 때', 'player1_confirmed_by': 'P1 확인한 사람', 'player2_confirmed_by': 'P2 확인한 사람',
        'forced_by': '강제로 정한 사람', 'player1_start_hp': 'P1 시작 HP', 'player2_start_hp': 'P2 시작 HP', 'player1_start_fp': 'P1 시작 FP',
        'player2_start_fp': 'P2 시작 FP', 'player1_end_hp': 'P1 끝 HP', 'player2_end_hp': 'P2 끝 HP', 'player1_end_fp': 'P1 끝 FP',
        'player2_end_fp': 'P2 끝 FP',
    },
    'battlelog.lumensimulatorsession': {'mode': '판정 방식', 'automation_failure': '자동 판정 오류(JSON)', 'document': '대전 문서(JSON)'},
    'battlelog.simulatorgamerecord': {
        'game_number': '게임', 'player1_user': 'P1 회원', 'player2_user': 'P2 회원', 'winner': '승자', 'reason': '끝난 까닭', 'turns': '턴',
        'highlights': '특징(JSON)', 'decks': '쓴 덱(JSON)', 'match_format': '매치 방식', 'ruleset_version': '규칙 버전',
        'seats': '기록한 자리', 'frame_count': '장면 수', 'last_event_count': '이벤트 수',
    },
    'battlelog.savedreplay': {'record': '전적', 'seat': '보는 자리', 'created_at': '저장한 때'},
    'battlelog.simulatoraipolicy': {
        'algorithm': '방식', 'weights': '가중치(JSON)', 'metrics': '성적(JSON)', 'training_games': '학습 판 수', 'activated_at': '사용한 때',
    },
    'battlelog.automaticissuereport': {
        'public_id': '제보 번호', 'origin': '출처', 'error_type': '오류 종류', 'diagnostic': '진단 정보(JSON)',
    },
    'battlelog.automaticissuecomment': {'report': '제보', 'reporter': '작성자', 'role': '역할', 'body': '내용'},
    'battlelog.rulesetrelease': {'source_manifest': '출처(JSON)', 'snapshot': '스냅숏(JSON)', 'content_hash': '내용 해시'},
    'tournament.tournament': {
        'name': '대회 이름', 'play_mode': '진행 방식', 'organizer': '주최자', 'venue': '장소', 'event_date': '대회 일시', 'format': '대진 방식',
        'elimination_mode': '토너먼트 방식', 'visibility': '공개 범위', 'join_code': '참가 코드', 'decklist_required_count': '제출할 덱 수',
        'round_duration_minutes': '라운드 시간(분)', 'round_set_count': '라운드 세트 수',
        'online_ready_timeout_seconds': '레디 제한 시간(초)', 'online_effect_timeout_seconds': '효과 제한 시간(초)',
        'later_round_from': '세트 수를 바꿀 라운드', 'later_round_set_count': '바꾼 세트 수', 'swiss_round_count': '스위스 라운드 수',
        'top_cut_count': '토너먼트 진출자 수', 'third_place_match': '3·4위전', 'tiebreaker': '동점 처리', 'win_points': '승점',
        'draw_points': '무승부 점수', 'loss_points': '패배 점수', 'max_players': '최대 인원',
    },
    'tournament.tournamentparticipant': {
        'display_name': '표시 이름', 'seed': '시드', 'ai_deck': 'AI 덱', 'dropped': '기권', 'joined_at': '참가한 때',
    },
    'tournament.tournamentround': {
        'number': '라운드', 'stage': '단계', 'duration_minutes': '시간(분)', 'set_count': '세트 수', 'win_points': '승점',
        'draw_points': '무승부 점수', 'loss_points': '패배 점수',
    },
    'tournament.tournamentmatch': {
        'round': '라운드', 'table_no': '테이블', 'bracket': '대진', 'winner': '승자', 'is_draw': '무승부', 'player1_score': 'P1 점수',
        'player2_score': 'P2 점수', 'reported_at': '보고한 때', 'simulator_session': '시뮬레이터 세션', 'player1': 'P1', 'player2': 'P2',
    },
    'tournament.tournamentdecksubmission': {
        'snapshot': '덱 스냅숏(JSON)', 'validation': '검사 결과(JSON)', 'slot': '순번', 'submitted_at': '제출한 때',
    },
}


@lru_cache(maxsize=None)
def field_labels(model):
    """``{칸: 이름}``. 모델에 이름을 적어 둔 칸은 넣지 않는다."""
    own = MODEL_LABELS.get(model._meta.label_lower, {})
    labels = {}
    for field in model._meta.concrete_fields:
        if str(field.verbose_name) != field.name.replace('_', ' '):
            continue
        label = own.get(field.name) or COMMON.get(field.name)
        if label:
            labels[field.name] = label
    return labels
