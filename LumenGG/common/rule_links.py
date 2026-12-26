import re
from urllib.parse import quote

from django.db.utils import OperationalError, ProgrammingError
from django.urls import NoReverseMatch, reverse

from .language import normalize_language
from .models import Rule, Rulebook
from .rulebooks import ordered_rule_tree


BOOK_BADGE_LABELS = {
    'guide': {'ko': '입문', 'en': 'Guide', 'ja': '入門'},
    'comprehensive': {'ko': '종합', 'en': 'Rules', 'ja': '総合'},
    'tournament': {'ko': '플로어', 'en': 'Floor', 'ja': 'フロア'},
}

# Each rule topic defines:
# - key: internal unique key
# - book: target rulebook slug
# - aliases: preferred rule reference_name/reference_aliases (tried in order)
# - ko_title: exact Korean title fallback
# - patterns: list of (regex, weight) matched against title/tags/question/answer (or card text)
# - lab_tab: optional Interactive Rule Lab tab key on /rules/
RULE_TOPICS = [
    # --- Defense Over & Sudden Death (specific before generic) ---
    {
        'key': 'defense-over',
        'book': 'comprehensive',
        'aliases': ('rule-12-1-1',),
        'ko_title': '디펜스 오버',
        'patterns': [(r'디펜스\s*오버|defense\s*over', 12)],
        'lab_tab': 'defense-over',
    },
    {
        'key': 'sudden-death',
        'book': 'comprehensive',
        'aliases': ('rule-12-2-1', 'rule-12-2-2'),
        'ko_title': '서든 데스',
        'patterns': [(r'서든\s*데스|sudden\s*death|동시에\s*0|동시\s*체력\s*0|최저\s*체력', 12)],
        'lab_tab': '',
    },
    # --- Tournament Floor Rules ---
    {
        'key': 'floor-no-response',
        'book': 'tournament',
        'aliases': ('floor-no-response', 'floor-winloss-decision-and-failure-to-respond'),
        'ko_title': '대응 없음(대응하지 않은 것)',
        'patterns': [(r'대응\s*없음|대응하지\s*않|미대응|레디\s*지연|10초\s*이내', 12)],
        'lab_tab': '',
    },
    {
        'key': 'floor-sleeves',
        'book': 'tournament',
        'aliases': ('floor-supplies', 'floor-protector'),
        'ko_title': '프로텍터',
        'patterns': [(r'슬리브|프로텍터|카드\s*사이즈|투명\s*슬리브', 12)],
        'lab_tab': '',
    },
    {
        'key': 'floor-marking',
        'book': 'tournament',
        'aliases': ('floor-marking',),
        'ko_title': '마킹',
        'patterns': [(r'마킹|사인\s*카드', 11)],
        'lab_tab': '',
    },
    {
        'key': 'floor-supplies',
        'book': 'tournament',
        'aliases': ('floor-aids',),
        'ko_title': '비공식 보조도구',
        'patterns': [(r'플레이\s*메트|플레이\s*매트|보조\s*도구|서플리먼트|자체\s*제작\s*토큰', 11)],
        'lab_tab': '',
    },
    {
        'key': 'floor-notes-device',
        'book': 'tournament',
        'aliases': ('floor-notes', 'floor-mobile-device'),
        'ko_title': '수기 작성',
        'patterns': [(r'메모지|수기\s*작성|필기|카드\s*DB\s*확인|휴대\s*기기|휴대\s*전화|스마트폰|태블릿', 12)],
        'lab_tab': '',
    },
    {
        'key': 'floor-errata',
        'book': 'tournament',
        'aliases': ('floor-game-loss',),
        'ko_title': '몰수패',
        'patterns': [(r'에라타|표기\s*오류|몰수패', 10)],
        'lab_tab': '',
    },
    {
        'key': 'floor-time',
        'book': 'tournament',
        'aliases': ('floor-default-match-time', 'floor-default-game-time', 'floor-time-expiration'),
        'ko_title': '기본 경기 시간',
        'patterns': [(r'제한\s*시간|시간\s*종료|타임아웃|로스타임|지각', 10)],
        'lab_tab': '',
    },
    {
        'key': 'floor-penalty',
        'book': 'tournament',
        'aliases': ('floor-penalty',),
        'ko_title': '패널티',
        'patterns': [(r'패널티|주의\s*누적|경고\s*누적|실격|자격\s*정지|어뷰징|승부\s*조작', 11)],
        'lab_tab': '',
    },
    # --- Grab / Clash / Evade / Guard / Trade ---
    {
        'key': 'grab-cancel',
        'book': 'comprehensive',
        'aliases': ('rule-7-9-2', 'rule-7-9-3'),
        'ko_title': '특수 판정과 그랩',
        'patterns': [(r'그랩\s*무효|그랩\s*파훼|그랩', 11)],
        'lab_tab': 'battle',
    },
    {
        'key': 'catch-grab',
        'book': 'comprehensive',
        'aliases': ('rule-9-3-2', 'rule-9-3-3'),
        'ko_title': '연속 캐치와 특수 상황',
        'patterns': [(r'캐치.{0,8}그랩|그랩.{0,8}캐치', 13)],
        'lab_tab': 'catch',
    },
    {
        'key': 'clash',
        'book': 'comprehensive',
        'aliases': ('rule-7-5-3', 'rule-7-5-7'),
        'ko_title': '무승부와 상쇄',
        'patterns': [(r'상쇄', 9)],
        'lab_tab': 'battle',
    },
    {
        'key': 'both-defense-evade',
        'book': 'comprehensive',
        'aliases': ('rule-7-5-9', 'rule-7-5-10', 'rule-7-5-11'),
        'ko_title': '무승부와 상쇄',
        'display_title': {'ko': '서로 수비·서로 회피', 'en': 'Both Defense / Both Evade', 'ja': '相互防御・相互回避'},
        'patterns': [(r'서로\s*수비|서로\s*회피', 11)],
        'lab_tab': 'battle',
    },
    {
        'key': 'trade-hit',
        'book': 'comprehensive',
        'aliases': ('rule-7-5-1', 'rule-7-5-2'),
        'ko_title': '무승부와 상쇄',
        'display_title': {'ko': '동시히트', 'en': 'Simultaneous Hit', 'ja': '相打ち'},
        'patterns': [(r'동시\s*히트|무승부', 9)],
        'lab_tab': 'battle',
    },
    {
        'key': 'evade-counter',
        'book': 'comprehensive',
        'aliases': ('rule-7-3-3', 'rule-7-3-6', 'rule-7-3-9'),
        'ko_title': '공격 대 공격',
        'patterns': [(r'회피\s*시\s*카운터|회피.{0,6}카운터|회피\s*당', 10)],
        'lab_tab': 'battle',
    },
    {
        'key': 'evade-guard',
        'book': 'comprehensive',
        'aliases': ('rule-7-4-2', 'rule-7-4-3'),
        'ko_title': '공격 대 수비',
        'display_title': {'ko': '방어·회피 판정', 'en': 'Guard & Evade', 'ja': '防御・回避判定'},
        'patterns': [(r'회피', 6), (r'방어|가드(?!\s*데미지)', 5)],
        'lab_tab': 'battle',
    },
    {
        'key': 'guard-damage',
        'book': 'comprehensive',
        'aliases': ('rule-7-7-2',),
        'ko_title': '데미지',
        'patterns': [(r'가드\s*데미지', 12)],
        'lab_tab': 'battle',
    },
    # --- Combo ---
    {
        'key': 'combo-zero-dmg',
        'book': 'comprehensive',
        'aliases': ('rule-8-2-4', 'rule-8-2-7'),
        'ko_title': '콤보 공통 처리',
        'patterns': [(r'(?:최종\s*)?데미지(?:가)?\s*0.{0,10}콤보|콤보.{0,14}(?:최종\s*)?데미지(?:가)?\s*0|0\s*데미지.{0,8}콤보', 13)],
        'lab_tab': 'combo',
    },
    {
        'key': 'combo-break',
        'book': 'comprehensive',
        'aliases': ('rule-8-4-6',),
        'ko_title': '콤보 특수 처리',
        'patterns': [(r'콤보.{0,10}브레이크|브레이크.{0,10}콤보', 12)],
        'lab_tab': 'combo',
    },
    {
        'key': 'combo-trade',
        'book': 'comprehensive',
        'aliases': ('rule-8-5-1', 'rule-8-5-2'),
        'ko_title': '동시히트·상쇄 콤보',
        'patterns': [(r'(?:동시\s*히트|상쇄|무승부).{0,10}콤보|콤보.{0,10}(?:동시\s*히트|상쇄|무승부)', 13)],
        'lab_tab': 'combo',
    },
    {
        'key': 'combo-entry',
        'book': 'comprehensive',
        'aliases': ('rule-8-3-1', 'rule-8-1-1'),
        'ko_title': '기본 콤보 연결',
        'patterns': [(r'콤보\s*타임|콤보\s*연결|콤보\s*보정|콤보', 8)],
        'lab_tab': 'combo',
    },
    # --- Catch ---
    {
        'key': 'catch-effect',
        'book': 'comprehensive',
        'aliases': ('rule-9-1-4', 'rule-9-3-4'),
        'ko_title': '연속 캐치와 특수 상황',
        'patterns': [(r'효과\s*캐치|효과로\s*인한\s*캐치|캐치.{0,8}우선', 12)],
        'lab_tab': 'catch',
    },
    {
        'key': 'catch-general',
        'book': 'comprehensive',
        'aliases': ('rule-9-1-2', 'rule-9-1-3', 'rule-9-2-2'),
        'ko_title': '캐치 조건',
        'patterns': [(r'캐치', 8)],
        'lab_tab': 'catch',
    },
    {
        'key': 'combo-vs-catch',
        'book': 'comprehensive',
        'aliases': ('rule-8-2-6',),
        'ko_title': '콤보 공통 처리',
        'patterns': [(r'콤보.{0,10}캐치|캐치.{0,10}콤보', 13)],
        'lab_tab': 'combo',
    },
    # --- Speed & FP ---
    {
        'key': 'speed-fixed',
        'book': 'comprehensive',
        'aliases': ('rule-7-2-4', 'rule-7-2-5', 'rule-7-2-9'),
        'ko_title': '속도와 FP',
        'patterns': [(r'속도\s*고정|속도가\s*고정|고정.{0,6}속도|X\s*속도', 12)],
        'lab_tab': 'fp',
    },
    {
        'key': 'speed-min',
        'book': 'comprehensive',
        'aliases': ('rule-7-2-8',),
        'ko_title': '속도와 FP',
        'display_title': {'ko': '속도 범위와 최솟값(1)', 'en': 'Speed range & minimum (1)', 'ja': '速度範囲と最小値(1)'},
        'patterns': [(r'속도.{0,6}최솟값|최소\s*속도|속도\s*1|13을\s*초과|5\s*미만', 13)],
        'lab_tab': 'fp',
    },
    {
        'key': 'speed-ref',
        'book': 'comprehensive',
        'aliases': ('rule-7-2-7',),
        'ko_title': '속도와 FP',
        'display_title': {'ko': '참조 속도 (FP 적용 전)', 'en': 'Reference speed (pre-FP)', 'ja': '参照速度（FP適用前）'},
        'patterns': [(r'참조\s*속도|회피\s*가능한\s*속도|속도\s*무시', 11)],
        'lab_tab': 'fp',
    },
    {
        'key': 'fp-rule',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-8', 'rule-7-2-3'),
        'ko_title': 'FP 영역',
        'patterns': [(r'\bFP\b|프레임\s*포인트', 6)],
        'lab_tab': 'fp',
    },
    # --- Priority / Timing / Conflict / Unit ---
    {
        'key': 'priority',
        'book': 'comprehensive',
        'aliases': ('rule-6-1-2', 'rule-6-2-1'),
        'ko_title': '우선권',
        'patterns': [(r'우선권|동일\s*타이밍|동시에\s*처리|같은\s*타이밍', 9)],
        'lab_tab': 'fp',
    },
    {
        'key': 'mandatory-optional',
        'book': 'comprehensive',
        'aliases': ('rule-6-3-1',),
        'ko_title': '강제 효과와 임의 효과',
        'display_title': {'ko': '강제·임의 효과', 'en': 'Mandatory vs Optional', 'ja': '強制・任意効果'},
        'patterns': [(r'강제\s*효과|임의\s*효과|강제\s*여부|강제로\s*발동|할\s*수\s*있다', 9)],
        'lab_tab': '',
    },
    {
        'key': 'text-conflict',
        'book': 'comprehensive',
        'aliases': ('rule-6-4-1', 'rule-6-4-2'),
        'ko_title': '텍스트 충돌',
        'display_title': {'ko': '텍스트 충돌', 'en': 'Text conflicts', 'ja': 'テキスト衝突'},
        'patterns': [(r'충돌|할\s*수\s*없다|부정형', 7)],
        'lab_tab': '',
    },
    {
        'key': 'interrupt-unit',
        'book': 'comprehensive',
        'aliases': ('rule-0-3-1', 'rule-6-5-1'),
        'ko_title': '끼어들기와 대기 효과',
        'patterns': [(r'끼어들기|처리\s*단위|대기\s*효과', 10)],
        'lab_tab': '',
    },
    {
        'key': 'function-vs-effect',
        'book': 'comprehensive',
        'aliases': ('rule-1-3-1', 'rule-1-3-2'),
        'ko_title': '기능·효과·생략 문법',
        'patterns': [(r'기능과\s*효과|효과\s*구분|사용\s*시.{0,8}사용\s*후|판정\s*전\s*효과|판정\s*후\s*효과', 8)],
        'lab_tab': '',
    },
    # --- Zones & Movement ---
    {
        'key': 'discard',
        'book': 'comprehensive',
        'aliases': ('rule-10-1-2',),
        'ko_title': '존 이동과 버리기',
        'patterns': [(r'버려진|버리면|버린다|버리기|카드를\s*버', 10)],
        'lab_tab': 'zones',
    },
    {
        'key': 'break-refill',
        'book': 'comprehensive',
        'aliases': ('rule-10-2-1',),
        'ko_title': '브레이크와 보충',
        'patterns': [(r'브레이크|보충', 8)],
        'lab_tab': 'zones',
    },
    {
        'key': 'list-limit',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-1',),
        'ko_title': '리스트',
        'patterns': [(r'리스트.{0,10}(?:14|제한|부족|초과|최대)|리스트로\s*이동', 11), (r'리스트', 4)],
        'lab_tab': 'zones',
    },
    {
        'key': 'side-deck',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-2',),
        'ko_title': '사이드 덱',
        'patterns': [(r'사이드\s*덱', 8)],
        'lab_tab': '',
    },
    {
        'key': 'lumen-zone',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-7',),
        'ko_title': '루멘 존',
        'patterns': [(r'루멘\s*존', 8)],
        'lab_tab': '',
    },
    {
        'key': 'break-zone-public',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-3', 'rule-2-2-1'),
        'ko_title': '브레이크 존',
        'patterns': [(r'브레이크\s*존|공개\s*정보|공개\s*여부|앞·뒷면', 9)],
        'lab_tab': '',
    },
    {
        'key': 'battle-zone-ready',
        'book': 'comprehensive',
        'aliases': ('rule-2-1-6', 'rule-5-3-1'),
        'ko_title': '배틀 존',
        'patterns': [(r'배틀\s*존|레디\s*페이즈|레디한\s*기술', 8)],
        'lab_tab': '',
    },
    {
        'key': 'hand-limit',
        'book': 'comprehensive',
        'aliases': ('rule-3-2-3', 'rule-1-2-1'),
        'ko_title': '패',
        'patterns': [(r'핸드\s*수|패\s*매수|패\s*상한|패\s*제한|손패\s*상한|체력에\s*따른\s*핸드', 10)],
        'lab_tab': '',
    },
    # --- Card types & Phases ---
    {
        'key': 'special-tech-zone',
        'book': 'comprehensive',
        'aliases': ('rule-10-3-1', 'rule-11-1-1', 'rule-11-1-2'),
        'ko_title': '특수 기술의 불법 이동',
        'patterns': [(r'특수\s*기술', 9)],
        'lab_tab': '',
    },
    {
        'key': 'ultimate',
        'book': 'comprehensive',
        'aliases': ('rule-11-2-1', 'rule-2-1-9'),
        'ko_title': '얼티밋 존',
        'patterns': [(r'얼티밋|ultimate', 8)],
        'lab_tab': '',
    },
    {
        'key': 'deck-construction',
        'book': 'comprehensive',
        'aliases': ('rule-3-5-1', 'rule-3-5-4'),
        'ko_title': '덱 구성 규칙',
        'patterns': [(r'덱\s*구성|캐릭터\s*마크|다른\s*캐릭터의\s*기술|동명\s*카드|중립\s*기술\s*마크', 10)],
        'lab_tab': '',
    },
    {
        'key': 'trait-card',
        'book': 'comprehensive',
        'aliases': ('rule-3-3-1', 'rule-3-3-2'),
        'ko_title': '특성 카드',
        'display_title': {'ko': '특성 카드', 'en': 'Trait Card', 'ja': '特性カード'},
        'patterns': [(r'특성\s*효과|특성\s*카운터|특성\s*상태|특성들의\s*상호작용|특성\s*카드', 10)],
        'lab_tab': '',
    },
    {
        'key': 'get-phase-empty',
        'book': 'comprehensive',
        'aliases': ('rule-5-5-5',),
        'ko_title': '겟 페이즈',
        'display_title': {'ko': '리스트가 비었을 때 겟 페이즈', 'en': 'Get Phase with empty List', 'ja': 'リストが空のゲットフェイズ'},
        'patterns': [(r'리스트가\s*비었을|리스트.{0,6}비어\s*있', 30)],
        'lab_tab': '',
    },
    {
        'key': 'get-phase',
        'book': 'comprehensive',
        'aliases': ('rule-5-5-1', 'rule-5-5-3'),
        'ko_title': '겟 페이즈',
        'display_title': {'ko': '겟 페이즈', 'en': 'Get Phase', 'ja': 'ゲットフェイズ'},
        'patterns': [(r'겟\s*페이즈', 9)],
        'lab_tab': '',
    },
    {
        'key': 'lumen-phase',
        'book': 'comprehensive',
        'aliases': ('rule-5-2-1',),
        'ko_title': '루멘 페이즈',
        'patterns': [(r'루멘\s*페이즈', 9)],
        'lab_tab': '',
    },
    {
        'key': 'recovery-phase',
        'book': 'comprehensive',
        'aliases': ('rule-5-6-1',),
        'ko_title': '리커버리 페이즈',
        'display_title': {'ko': '리커버리 페이즈', 'en': 'Recovery Phase', 'ja': 'リカバリーフェイズ'},
        'patterns': [(r'리커버리\s*페이즈|턴\s*종료', 8)],
        'lab_tab': '',
    },
    {
        'key': 'battle-order',
        'book': 'comprehensive',
        'aliases': ('rule-7-1-2',),
        'ko_title': '배틀의 전체 순서',
        'patterns': [(r'배틀\s*페이즈|판정\s*순서|처리\s*순서', 6)],
        'lab_tab': 'battle',
    },
]

COMPILED_TOPICS = [
    {
        **topic,
        'compiled': [(re.compile(pattern, re.I), weight) for pattern, weight in topic['patterns']],
    }
    for topic in RULE_TOPICS
]


def _book_href(slug, url_name=''):
    if url_name:
        try:
            return reverse(url_name)
        except NoReverseMatch:
            pass
    try:
        return reverse('rules:detail', kwargs={'slug': slug})
    except NoReverseMatch:
        return f'/rules/{slug}/'


def build_rule_lookup_index(language='ko'):
    """Load all public rulebooks/rules once into a fast dict for batch linking."""
    language = normalize_language(language)
    if language not in {'ko', 'en', 'ja'}:
        language = 'ko'

    index = {
        'language': language,
        'by_alias': {},
        'by_ko_title': {},
        'book_hrefs': {},
    }
    try:
        books = list(
            Rulebook.objects
            .filter(is_public=True, rules__is_public=True)
            .distinct()
            .order_by('sort_order', 'id')
        )
        rules = list(
            Rule.objects
            .filter(rulebook__in=books, is_public=True)
            .select_related('rulebook', 'parent')
            .prefetch_related('translations')
        )
    except (OperationalError, ProgrammingError):
        return index

    rules_by_book = {}
    for rule in rules:
        rules_by_book.setdefault(rule.rulebook_id, []).append(rule)

    for book in books:
        base_href = _book_href(book.slug, book.url_name)
        index['book_hrefs'][book.slug] = base_href
        for row in ordered_rule_tree(rules_by_book.get(book.pk, [])):
            rule = row['rule']
            translations = list(rule.translations.all())
            ko = next((t for t in translations if t.language == 'ko'), None)
            sel = next((t for t in translations if t.language == language), None) or ko
            title = (sel.title if sel else '') or rule.reference_name
            summary = (
                (getattr(sel, 'plain_summary', '') if sel else '')
                or (getattr(ko, 'plain_summary', '') if ko else '')
            ).strip()
            number = row['number']
            book_label = BOOK_BADGE_LABELS.get(book.slug, {}).get(language, book.slug)
            entry = {
                'id': rule.pk,
                'book_slug': book.slug,
                'book_label': book_label,
                'anchor': rule.reference_name,
                'number': number,
                'title': title,
                'label': f'{number} {title}'.strip(),
                'short_label': f'{book_label} {number}' if number else f'{book_label} · {title[:12]}',
                'summary': summary,
                'href': f'{base_href}#{quote(rule.reference_name, safe="")}',
            }
            for key in [rule.reference_name, *(rule.reference_aliases or [])]:
                if key:
                    index['by_alias'][(book.slug, key)] = entry
                    index['by_alias'].setdefault(('', key), entry)
            if ko and ko.title:
                index['by_ko_title'].setdefault((book.slug, ko.title.strip()), entry)
    return index


def resolve_rule_link(book_slug, aliases=(), ko_title='', *, language='ko', fallback_label='', index=None, lab_tab='', display_title=''):
    index = index or build_rule_lookup_index(language)
    for alias in aliases:
        hit = index['by_alias'].get((book_slug, alias)) or index['by_alias'].get(('', alias))
        if hit:
            title = display_title or hit['title']
            if not display_title and index['language'] == 'ko' and len(title) > 36 and ko_title:
                title = ko_title
            number = hit['number']
            return {
                **hit,
                'title': title,
                'label': f'{number} {title}'.strip(),
                'short_label': f'{hit["book_label"]} {number}' if number else f'{hit["book_label"]} · {title[:12]}',
                'lab_tab': lab_tab,
            }
    if ko_title:
        hit = index['by_ko_title'].get((book_slug, ko_title))
        if hit:
            title = display_title or hit['title']
            if not display_title and index['language'] == 'ko' and len(title) > 36:
                title = ko_title
            number = hit['number']
            return {
                **hit,
                'title': title,
                'label': f'{number} {title}'.strip(),
                'short_label': f'{hit["book_label"]} {number}' if number else f'{hit["book_label"]} · {title[:12]}',
                'lab_tab': lab_tab,
            }
    base_href = index['book_hrefs'].get(book_slug) or _book_href(book_slug)
    lang = index['language']
    book_label = BOOK_BADGE_LABELS.get(book_slug, {}).get(lang, book_slug)
    label = fallback_label or ko_title or book_label
    return {
        'id': None,
        'book_slug': book_slug,
        'book_label': book_label,
        'anchor': '',
        'number': '',
        'title': label,
        'label': label,
        'short_label': book_label,
        'summary': '',
        'href': base_href,
        'lab_tab': lab_tab,
    }


def _match_topics(fields_with_weights, *, index, limit=4, min_score=8):
    scored = []
    seen_rule_ids = set()
    for topic in COMPILED_TOPICS:
        score = 0
        for text, field_weight in fields_with_weights:
            if not text:
                continue
            for regex, pat_weight in topic['compiled']:
                if regex.search(text):
                    score += pat_weight * field_weight
        if score >= min_score:
            dt_map = topic.get('display_title') or {}
            display_title = dt_map.get(index['language']) or dt_map.get('ko') or ''
            entry = resolve_rule_link(
                topic['book'],
                aliases=topic['aliases'],
                ko_title=topic['ko_title'],
                index=index,
                lab_tab=topic['lab_tab'],
                display_title=display_title,
            )
            scored.append((score, entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1]['book_slug'], pair[1]['number']))
    results = []
    for score, entry in scored:
        dedupe_key = entry['id'] or entry['href']
        if dedupe_key in seen_rule_ids:
            continue
        seen_rule_ids.add(dedupe_key)
        results.append({**entry, 'score': score})
        if len(results) >= limit:
            break
    return results


def related_rules_for_qna(qna, *, language='ko', limit=4, index=None):
    index = index or build_rule_lookup_index(language)
    return _match_topics(
        [
            (qna.title or '', 4),
            (qna.tags or '', 4),
            (qna.question or '', 2),
            (qna.answer or '', 1),
        ],
        index=index,
        limit=limit,
        min_score=10,
    )


def related_rules_for_card(card, *, language='ko', limit=5, index=None):
    index = index or build_rule_lookup_index(language)
    results = []
    seen = set()

    def push(book, aliases, ko_title, lab_tab=''):
        entry = resolve_rule_link(book, aliases=aliases, ko_title=ko_title, index=index, lab_tab=lab_tab)
        key = entry['id'] or entry['href']
        if key not in seen and len(results) < limit:
            seen.add(key)
            results.append(entry)

    # Always add the card's own type anatomy rule first
    card_type = (card.type or '').strip()
    if card_type == '캐릭터':
        push('guide', (), '캐릭터 카드')
        push('comprehensive', ('rule-card-character-information',), '캐릭터 카드')
        push('comprehensive', ('rule-3-2-3',), '패 매수 상한')
    elif card_type == '특성':
        push('comprehensive', ('rule-3-3-1',), '특성 카드')
    elif card_type == '공격':
        push('comprehensive', ('rule-3-4-1',), '공격 기술 정보', lab_tab='battle')
    elif card_type == '수비':
        push('comprehensive', ('rule-3-4-2',), '수비 기술 정보', lab_tab='battle')
    elif '특수' in card_type:
        push('comprehensive', ('rule-10-3-1',), '특수 기술의 불법 이동')

    if getattr(card, 'ultimate', False):
        push('comprehensive', ('rule-11-2-1', 'rule-2-1-9'), '얼티밋 존')

    combined_text = ' '.join(filter(None, [
        getattr(card, 'special', '') or '',
        getattr(card, 'text', '') or '',
        getattr(card, 'detail_text', '') or '',
    ]))
    matched = _match_topics(
        [(card.special or '', 4), (combined_text, 2)],
        index=index,
        limit=limit,
        min_score=10,
    )
    for entry in matched:
        key = entry['id'] or entry['href']
        if key not in seen and len(results) < limit:
            seen.add(key)
            results.append(entry)
    return results


def contextual_rules_for_page(page_key, language='ko', index=None):
    index = index or build_rule_lookup_index(language)
    specs = {
        'deck': [
            ('comprehensive', ('rule-3-5-1',), '덱 구성 규칙', '', ''),
            ('guide', (), '덱 만드는 법', '', ''),
            ('comprehensive', ('rule-2-1-1',), '리스트', 'zones', ''),
        ],
        'regulations': [
            ('comprehensive', ('rule-3-5-1',), '덱 구성 규칙', '', ''),
            ('tournament', ('floor-cards-and-auxiliary-tools',), '사용할 수 있는 카드', '', ''),
            ('tournament', (), '대회 플로어룰', '', ''),
        ],
        'tournament_list': [
            ('tournament', (), '대회 플로어룰', '', ''),
            ('tournament', ('floor-default-match-time', 'floor-default-game-time'), '기본 경기 시간', '', ''),
            ('tournament', ('floor-penalty',), '패널티', '', ''),
        ],
        'tournament_detail': [
            ('tournament', (), '대회 플로어룰', '', ''),
            ('tournament', ('floor-before-you-start',), '시작 전 체크리스트', '', ''),
            ('tournament', ('floor-no-response', 'floor-winloss-decision-and-failure-to-respond'), '대응 없음(대응하지 않은 것)', '', ''),
            ('tournament', ('floor-penalty',), '패널티', '', ''),
        ],
        'calculator': [
            ('comprehensive', ('rule-7-2-1',), '속도와 FP', 'fp', {'ko': '속도와 FP', 'en': 'Speed & FP', 'ja': '速度とFP'}.get(language, '속도와 FP')),
            ('comprehensive', ('rule-6-1-2',), '우선권', 'fp', {'ko': '우선권', 'en': 'Priority', 'ja': '優先権'}.get(language, '우선권')),
            ('comprehensive', ('rule-12-2-1',), '서든 데스', '', {'ko': '서든 데스', 'en': 'Sudden Death', 'ja': 'サドンデス'}.get(language, '서든 데스')),
        ],
        'simulator': [
            ('guide', (), '게임 진행', '', ''),
            ('comprehensive', ('rule-7-1-2',), '배틀의 전체 순서', 'battle', ''),
            ('comprehensive', ('rule-8-3-1',), '기본 콤보 연결', 'combo', {'ko': '콤보 연결', 'en': 'Combo rules', 'ja': 'コンボ'}.get(language, '콤보 연결')),
            ('comprehensive', ('rule-12-1-1',), '디펜스 오버', 'defense-over', {'ko': '디펜스 오버', 'en': 'Defense Over', 'ja': 'ディフェンスオーバー'}.get(language, '디펜스 오버')),
        ],
    }
    output = []
    for book, aliases, ko_title, lab_tab, display_title in specs.get(page_key, []):
        output.append(resolve_rule_link(
            book,
            aliases=aliases,
            ko_title=ko_title,
            index=index,
            lab_tab=lab_tab,
            display_title=display_title,
        ))
    return output
