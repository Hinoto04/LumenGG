import json
import re
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

import markdown
from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from django.urls import NoReverseMatch, reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

from .language import normalize_language, ui_text
from .models import Rule, Rulebook
from .rule_contracts import preferred_reference_key, rule_contract_graph
from .rule_references import link_rule_references

try:
    import bleach
except ImportError:  # pragma: no cover - trusted local content fallback
    bleach = None


CONTENT_DIR = Path(settings.BASE_DIR) / 'content' / 'rulebook'
CATALOG_PATH = CONTENT_DIR / 'catalog.json'
RULEBOOK_LANGUAGES = {'ko', 'en', 'ja'}
RULE_CONTRACT_LABELS = {
    'ko': {
        'key': '참조 키',
        'scope': '상위 규칙',
        'uses': '참조 규칙',
        'used_by': '인용하는 규칙',
        'related': '관련 규칙',
        'plain': '쉽게 말하면',
        'copy_link': '링크 복사',
        'edit': '편집',
        'loop': '반복',
    },
    'en': {
        'key': 'Reference key',
        'scope': 'Parent rule',
        'uses': 'Referenced rules',
        'used_by': 'Cited by',
        'related': 'Related rules',
        'plain': 'In plain words',
        'copy_link': 'Copy link',
        'edit': 'Edit',
        'loop': 'Repeat',
    },
    'ja': {
        'key': '参照キー',
        'scope': '上位規則',
        'uses': '参照規則',
        'used_by': '引用元の規則',
        'related': '関連規則',
        'plain': 'わかりやすく言うと',
        'copy_link': 'リンクをコピー',
        'edit': '編集',
        'loop': '繰り返し',
    },
}

CALLOUT_LABELS = {
    'ko': {
        'note': '참고',
        'important': '중요',
        'warning': '주의',
        'caution': '경고',
        'example': '예시',
        'tip': '팁',
    },
    'en': {
        'note': 'Note',
        'important': 'Important',
        'warning': 'Warning',
        'caution': 'Caution',
        'example': 'Example',
        'tip': 'Tip',
    },
    'ja': {
        'note': '補足',
        'important': '重要',
        'warning': '注意',
        'caution': '警告',
        'example': '例',
        'tip': 'ヒント',
    },
}

CALLOUT_ICON_SVGS = {
    'note': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M10 9v5M10 6.2h.01" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
    'important': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M10 2.5 18 16.5H2L10 2.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M10 8v4M10 14.3h.01" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
    'warning': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M10 2.5 18 16.5H2L10 2.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M10 8v4M10 14.3h.01" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
    'caution': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M7.2 7.2l5.6 5.6M12.8 7.2l-5.6 5.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    'example': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M10 2.5a5.5 5.5 0 0 0-3.2 10c.5.4.7.9.7 1.5h5c0-.6.2-1.1.7-1.5a5.5 5.5 0 0 0-3.2-10Z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M7.8 16.5h4.4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    'tip': '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M4.5 10.5 8.2 14l7.3-8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
}

MERMAID_BLOCK_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>',
    re.S | re.I,
)
MERMAID_NODE_RE = re.compile(r'([A-Za-z0-9_]+)\[(.*?)\]')
MERMAID_EDGE_RE = re.compile(r'([A-Za-z0-9_]+)(?:\[.*?\])?\s*-->\s*([A-Za-z0-9_]+)(?:\[.*?\])?')
CALLOUT_BLOCK_RE = re.compile(
    r'<blockquote>\s*<p>(?:\s*\[\!\s*(NOTE|IMPORTANT|WARNING|CAUTION|EXAMPLE|TIP)\]\s*|\s*<span class="v2-rulebook-badge">(NOTE|IMPORTANT|WARNING|CAUTION|EXAMPLE|TIP)</span>\s*)(?:<br\s*/?>|\r?\n)?\s*(.*?)</p>(.*?)</blockquote>',
    re.S | re.I,
)
CHECKLIST_LI_RE = re.compile(
    r'<li>\s*\[([ xX])\]\s+(.*?)</li>',
    re.S,
)
LIST_UL_RE = re.compile(r'<ul>(.*?)</ul>', re.S)

RULEBOOK_AUDIENCE = {
    'guide': {
        'ko': ('입문 추천', '약 15~25분'),
        'en': ('Best for beginners', '~15–25 min'),
        'ja': ('入門におすすめ', '約15〜25分'),
    },
    'comprehensive': {
        'ko': ('판정·심판 기준', '검색·인용용'),
        'en': ('Rulings & judges', 'Search & cite'),
        'ja': ('裁定・ジャッジ基準', '検索・引用向け'),
    },
    'tournament': {
        'ko': ('대회·매장 운영', '체크리스트 포함'),
        'en': ('Events & stores', 'Includes checklists'),
        'ja': ('大会・店舗運営', 'チェックリスト付き'),
    },
}

RULEBOOK_QUICK_FAQ = [
    {
        'q': {'ko': '속도는 숫자가 큰 쪽이 빠른가요?', 'en': 'Is a higher speed number faster?', 'ja': '速度は数字が大きい方が速いですか？'},
        'a': {'ko': '아니요. 숫자가 낮을수록 빠릅니다. 예를 들어 속도 6 공격이 속도 8 공격보다 빠르며, +FP를 얻으면 숫자가 줄어들어 더 빨라집니다.', 'en': 'No. Lower numbers are faster. A Speed 6 attack beats Speed 8, and positive FP lowers the number to make it faster.', 'ja': 'いいえ。数字が小さい方が速いです。速度6は速度8より速く、+FPを得ると数字が減ってさらに速くなります。'},
        'book': 'comprehensive',
        'aliases': ['rule-7-2-1', 'rule-7-2-2'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '수비 카드를 내거나 속도 고정 기술이면 FP가 남나요?', 'en': 'Do you keep FP when defending or using fixed-speed cards?', 'ja': '防御や速度固定の技ならFPは残りますか？'},
        'a': {'ko': '아니요. 배틀에서 양쪽이 보유한 FP는 카드 종류나 속도 고정 여부와 상관없이 전부 소모되어 0이 됩니다.', 'en': 'No. Both players spend all of their FP and reset to 0 in battle regardless of card type or fixed speed.', 'ja': 'いいえ。防御技や速度固定の技でも、バトルでは両者のFPはすべて消費されて0になります。'},
        'book': 'comprehensive',
        'aliases': ['rule-7-2-3'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '“버리기”와 “브레이크”는 같은가요?', 'en': 'Is discarding the same as breaking?', 'ja': '「捨てる」と「ブレイク」は同じですか？'},
        'a': {'ko': '다릅니다. “버린다”는 패에서 리스트로 앞면 이동하는 것이고, “브레이크”는 브레이크 존으로 보내 기본적으로 그 게임에서 다시 쓸 수 없게 하는 처리입니다.', 'en': 'No. Discarding moves a card face-up from Hand to List; breaking sends it to the Break Zone where it usually cannot be reused.', 'ja': '違います。「捨てる」は手札からリストへ表向きに置くこと、「ブレイク」はブレイクゾーンに送り原則再利用できなくすることです。'},
        'book': 'comprehensive',
        'aliases': ['rule-10-1-2', 'rule-10-1-1'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '리스트가 14장인데 카드가 더 들어가려 하면?', 'en': 'What if a card tries to enter a full 14-card List?', 'ja': 'リストが14枚の状態でさらにカードが入ろうとしたら？'},
        'a': {'ko': '리스트는 최대 14장입니다. 초과해서 이동하려던 카드는 리스트로 들어가는 대신 브레이크됩니다.', 'en': 'List holds at most 14 cards. Any card attempting to move into a full List is broken instead.', 'ja': 'リストの上限は14枚です。上限を超えて移動しようとしたカードは代わりにブレイクされます。'},
        'book': 'comprehensive',
        'aliases': ['rule-2-1-1'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '콤보가 시작된 배틀에서 캐치도 할 수 있나요?', 'en': 'Can a player Catch in a battle where a Combo started?', 'ja': 'コンボが始まったバトルでキャッチもできますか？'},
        'a': {'ko': '아니요. 콤보 타임이 시작되면 그 배틀 페이즈의 캐치 기회는 사라지고, 콤보가 끝나는 즉시 배틀 페이즈가 종료됩니다.', 'en': 'No. Once Combo Time begins, the Catch window for that battle disappears and the Battle Phase ends right after the combo.', 'ja': 'いいえ。コンボタイムが始まるとそのバトルのキャッチの機会はなくなり、コンボ終了と同時にバトルフェイズが終わります。'},
        'book': 'comprehensive',
        'aliases': ['rule-8-2-6'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '그랩을 무효화하면 배틀을 처음부터 되감나요?', 'en': 'Does canceling a Grab rewind the entire battle?', 'ja': 'グラップを無効にするとバトル全体を巻き戻しますか？'},
        'a': {'ko': '아니요. 이미 처리한 사용 시 효과와 FP 변동은 유지하고, 아직 처리하지 않은 판정 효과·데미지만 중단한 뒤 같은 턴의 레디 페이즈를 다시 진행합니다.', 'en': 'No. On-use effects and FP changes already resolved remain; only unresolved judgment effects and damage stop, then the Ready Phase repeats.', 'ja': 'いいえ。すでに処理した使用時効果やFP変動は維持し、未処理の判定効果とダメージだけ止めて同じターンのレディフェイズをやり直します。'},
        'book': 'comprehensive',
        'aliases': ['rule-7-9-3'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '디펜스 오버는 언제 발생하나요?', 'en': 'When does Defense Over happen?', 'ja': 'ディフェンスオーバーはいつ発生しますか？'},
        'a': {'ko': '연속 3회의 배틀 페이즈가 모두 ① 양쪽 수비 기술 레디 ② 레디한 수비 기술 효과 미발동 ③ FP 보정 외 FP·체력 변동 없음 조건을 만족하면 양쪽 배틀 존 카드를 브레이크합니다.', 'en': 'When 3 consecutive Battle Phases all have both players readying Defense cards, no readied Defense effect activating, and no FP/HP change outside FP adjustment, both Battle Zone cards break.', 'ja': '3回連続のバトルフェイズで①両者が防御技をレディ②レディした防御技の効果が不発③FP補正以外のFP・体力変動なしをすべて満たすと、両者のバトルゾーンのカードがブレイクされます。'},
        'book': 'comprehensive',
        'aliases': ['rule-12-1-1'],
        'fallback_book': 'guide',
    },
    {
        'q': {'ko': '효과 처리 중 체력이 0이 되면 즉시 멈추나요?', 'en': 'Does an effect stop immediately when HP hits 0 mid-effect?', 'ja': '効果処理の途中で体力が0になったら即座に止まりますか？'},
        'a': {'ko': '아니요. 현재 처리 단위(번호 하나짜리 효과 또는 동시 수치 처리 묶음)를 끝까지 처리한 뒤 체력 0과 패 상한을 확인합니다. 양쪽이 동시에 0 이하라면 서든 데스로 갑니다.', 'en': 'No. Finish the current processing unit first, then check HP 0 and hand limit. If both players are at 0 or less together, Sudden Death begins.', 'ja': 'いいえ。現在の処理単位を最後まで終わらせてから体力0や手札上限を確認します。両者が同時に0以下ならサドンデスになります。'},
        'book': 'comprehensive',
        'aliases': ['rule-0-3-2', 'rule-12-2-1'],
        'fallback_book': 'guide',
    },
]

ALLOWED_TAGS = {
    'a', 'abbr', 'b', 'blockquote', 'br', 'code', 'dd', 'del', 'div', 'dl',
    'dt', 'em', 'figcaption', 'figure', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'hr', 'i', 'img', 'li', 'ol', 'p', 'pre', 'span', 'strong', 'sub', 'sup',
    'table', 'tbody', 'td', 'th', 'thead', 'tr', 'u', 'ul',
}
ALLOWED_ATTRIBUTES = {
    '*': ['class', 'id', 'title'],
    'a': ['href', 'id', 'name', 'rel', 'target', 'title'],
    'img': ['alt', 'height', 'loading', 'src', 'title', 'width'],
    'td': ['align', 'colspan', 'rowspan'],
    'th': ['align', 'colspan', 'rowspan', 'scope'],
}


def public_rulebook_summaries(language='ko'):
    language = _rulebook_language(language)
    summaries = []
    known_slugs = set()

    for config in _rulebook_configs():
        known_slugs.add(config['slug'])
        summaries.append(rulebook_summary(config['slug'], language))

    try:
        extra_books = (
            Rulebook.objects
            .filter(is_public=True, rules__is_public=True)
            .exclude(slug__in=known_slugs)
            .prefetch_related('translations')
            .distinct()
            .order_by('sort_order', 'id')
        )
        summaries.extend(_database_rulebook_summary(book, language) for book in extra_books)
    except (OperationalError, ProgrammingError):
        pass

    return summaries


def rulebook_summary(slug, language='ko'):
    language = _rulebook_language(language)
    database_summary = _database_rulebook_summary_by_slug(slug, language)
    if database_summary is not None:
        return database_summary

    config = _rulebook_config(slug)
    metadata, _body = _load_markdown(config['filename'], language)
    audience = RULEBOOK_AUDIENCE.get(slug, {}).get(language, ('', ''))
    return {
        **config,
        'title': metadata.get('title') or config['filename'],
        'short_title': metadata.get('short_title') or metadata.get('title') or config['filename'],
        'summary': ui_text(config.get('summary', ''), language),
        'version': metadata.get('version', ''),
        'status': metadata.get('status', ''),
        'updated': metadata.get('updated') or metadata.get('web_edited') or metadata.get('source_updated') or '',
        'language': language,
        'translation_status': metadata.get('translation_status', ''),
        'href': _rulebook_href(config['slug'], config.get('url_name')),
        'source': 'markdown',
        'audience_label': audience[0],
        'reading_label': audience[1],
        'rule_count': 0,
        'chapter_count': 0,
    }


def get_rulebook(slug, language='ko', *, include_edit_links=False):
    language = _rulebook_language(language)
    database_rulebook = _get_database_rulebook(
        slug,
        language,
        include_edit_links=include_edit_links,
    )
    if database_rulebook is not None:
        return database_rulebook

    config = _rulebook_config(slug)
    metadata, body = _load_markdown(config['filename'], language)
    body = _prepare_public_body(slug, body)
    body = _rewrite_local_links(body)
    body, toc = _add_heading_anchors(body)
    search_items = _build_search_items(
        body,
        slug=slug,
        anchor_prefix=config.get('anchor_prefix', 'rule-'),
    ) if config.get('searchable') else []
    body = _format_callouts(body)
    body = _badge_review_markers(body)

    rendered_html = _enhance_rendered_rule_html(
        _render_markdown(body),
        book_slug=slug,
        language=language,
    )
    return {
        **rulebook_summary(slug, language),
        'metadata': metadata,
        'toc': toc,
        'html': rendered_html,
        'search_items': search_items,
        'visuals': _translate_visuals(_load_visuals(config, toc=toc), language),
        'translation_notice': _translation_notices().get(language),
        'has_checklists': 'v2-rule-checklist' in str(rendered_html),
        'has_contracts': False,
        'has_summaries': False,
    }


def ordered_rule_tree(rules):
    """Return rules in priority tree order with automatic decimal numbers."""
    rules = list(rules)
    rule_ids = {rule.pk for rule in rules}
    children = defaultdict(list)
    for rule in rules:
        parent_id = rule.parent_id if rule.parent_id in rule_ids else None
        children[parent_id].append(rule)
    for child_rules in children.values():
        child_rules.sort(key=lambda item: (item.priority, item.pk))

    rows = []
    visited = set()

    def visit(rule, depth, number_parts):
        if rule.pk in visited:
            return
        visited.add(rule.pk)
        next_parts = number_parts if rule.show_number else []
        rows.append({
            'rule': rule,
            'depth': depth,
            'number': '.'.join(next_parts) if rule.show_number else '',
        })
        child_counter = 0
        for child in children.get(rule.pk, []):
            if not child.show_number:
                visit(child, depth + 1, [])
                continue
            label = (getattr(child, 'number_label', '') or '').strip()
            if label:
                visit(child, depth + 1, [*next_parts, label])
            else:
                child_counter += 1
                visit(child, depth + 1, [*next_parts, str(child_counter)])

    root_counter = 0
    for root in children.get(None, []):
        if not root.show_number:
            visit(root, 0, [])
            continue
        label = (getattr(root, 'number_label', '') or '').strip()
        if label:
            visit(root, 0, [label])
        else:
            root_counter += 1
            visit(root, 0, [str(root_counter)])
    for rule in rules:
        if rule.pk not in visited:
            if not rule.show_number:
                visit(rule, 0, [])
                continue
            label = (getattr(rule, 'number_label', '') or '').strip()
            if label:
                visit(rule, 0, [label])
            else:
                root_counter += 1
                visit(rule, 0, [str(root_counter)])
    return rows


def _get_database_rulebook(slug, language, *, include_edit_links=False):
    try:
        book = (
            Rulebook.objects
            .filter(slug=slug, is_public=True, rules__is_public=True)
            .prefetch_related('translations', 'visual_guides__translations')
            .distinct()
            .get()
        )
        rules = list(
            Rule.objects
            .filter(rulebook=book)
            .select_related('parent', 'rulebook')
            .prefetch_related('translations', 'visual_guides__translations')
        )
    except (Rulebook.DoesNotExist, OperationalError, ProgrammingError):
        return None

    rows = ordered_rule_tree(rules)
    row_by_rule_id = {row['rule'].pk: row for row in rows}
    contracts = rule_contract_graph(rules)
    references = _reference_targets(language, current_book=book)
    labels = RULE_CONTRACT_LABELS.get(language, RULE_CONTRACT_LABELS['ko'])
    toc = []
    html_parts = []
    search_items = []
    heading_targets = {}
    has_inline_visuals = False
    has_checklists = False
    has_summaries = False
    has_contracts = False

    for row in rows:
        rule = row['rule']
        if not rule.is_public:
            continue
        translation = _rule_translation(rule, language)
        title = translation['title'] or rule.reference_name
        number = row['number']
        display_title = f'{number} {title}'.strip()
        anchor = rule.reference_name
        level = min(row['depth'] + 1, 4)
        heading_level = min(row['depth'] + 2, 6)
        if rule.show_in_toc:
            toc.append({
                'level': level,
                'title': display_title,
                'title_only': title,
                'number': number,
                'anchor': anchor,
            })

        korean_translation = _rule_translation(rule, 'ko')
        korean_display_title = f'{number} {korean_translation["title"]}'.strip()
        for heading in {title, display_title, korean_translation['title'], korean_display_title}:
            if heading:
                heading_targets[heading] = f'#{quote(anchor, safe="")}'

    for row in rows:
        rule = row['rule']
        if not rule.is_public:
            continue
        translation = _rule_translation(rule, language)
        title = translation['title'] or rule.reference_name
        number = row['number']
        display_title = f'{number} {title}'.strip()
        anchor = rule.reference_name
        heading_level = min(row['depth'] + 2, 6)

        content = _sanitize_html(translation['content'])
        content = link_rule_references(content, references)
        content = str(_enhance_rendered_rule_html(
            content,
            anchor=anchor,
            book_slug=book.slug,
            language=language,
            heading_targets=heading_targets,
        ))
        if 'v2-rule-checklist' in content:
            has_checklists = True

        plain_summary_html = ''
        raw_summary = (translation.get('plain_summary') or '').strip()
        if raw_summary:
            has_summaries = True
            summary_body = link_rule_references(escape(raw_summary).replace('\n', '<br>'), references)
            plain_summary_html = (
                '<div class="v2-rule-plain-summary">'
                f'<strong>{escape(labels["plain"])}</strong>'
                f'<p>{summary_body}</p></div>'
            )

        visual_html = _render_rule_visual_guides(rule, language, references)
        has_inline_visuals = has_inline_visuals or bool(visual_html)
        number_html = f'<span class="v2-rule-number">{escape(number)}</span> ' if number else ''

        actions = [
            f'<button type="button" class="v2-rule-action-btn" '
            f'data-copy-rule-link="#{escape(anchor, quote=True)}" '
            f'data-copied-label="✓" '
            f'title="{escape(labels["copy_link"], quote=True)}" '
            f'aria-label="{escape(labels["copy_link"], quote=True)}">'
            '<span aria-hidden="true">#</span>'
            f'</button>'
        ]
        if include_edit_links:
            try:
                edit_href = reverse('rules:manageRule', args=[rule.pk])
            except NoReverseMatch:
                edit_href = f'/rules/manage/rule/{rule.pk}/'
            actions.append(
                f'<a class="v2-rule-action-btn is-edit" href="{escape(edit_href, quote=True)}" '
                f'title="{escape(labels["edit"], quote=True)}">{escape(labels["edit"])}</a>'
            )
        actions_html = f'<span class="v2-rule-section-actions">{"".join(actions)}</span>'

        if rule.show_in_toc:
            heading_html = (
                f'<div class="v2-rule-heading-row">'
                f'<h{heading_level}>{number_html}{escape(title)}</h{heading_level}>'
                f'{actions_html}</div>'
            )
        elif number:
            heading_html = (
                f'<div class="v2-rule-clause-row">'
                f'<div class="v2-rule-clause-number" aria-label="{escape(title, quote=True)}">'
                f'{number_html}</div>'
                f'{actions_html}</div>'
            )
        else:
            heading_html = ''

        alias_html = ''.join(
            f'<span class="v2-rule-anchor-alias" id="{escape(alias, quote=True)}"></span>'
            for alias in rule.reference_aliases
            if alias and alias != anchor
        )
        contract_html = _render_rule_contract(rule, language, contracts, row_by_rule_id)
        if contract_html:
            has_contracts = True
        related_html = _render_rule_related_chips(rule, language, contracts, row_by_rule_id)
        section_classes = ['v2-rule-section']
        if rule.show_in_toc:
            section_classes.append(f'is-heading is-depth-{min(row["depth"], 3)}')
        else:
            section_classes.append('is-clause')
        if not rule.show_number:
            section_classes.append('is-unnumbered')

        html_parts.append(
            alias_html +
            f'<section class="{" ".join(section_classes)}" id="{escape(anchor, quote=True)}" '
            f'data-rule-reference="{escape(anchor, quote=True)}">'
            f'{heading_html}'
            f'{contract_html}'
            f'{plain_summary_html}'
            f'{visual_html}{content}'
            f'{related_html}</section>'
        )

        if book.searchable:
            plain_body = _compact_text(strip_tags(f'{raw_summary} {content}'))[:520]
            if plain_body or title:
                search_items.append({
                    'book_slug': book.slug,
                    'anchor': anchor,
                    'number': display_title,
                    'title': title,
                    'rule_number': number,
                    'reference_name': anchor,
                    'text': plain_body,
                    'is_clause': not rule.show_in_toc,
                    'url': f'{_rulebook_href(book.slug, book.url_name)}#{quote(anchor, safe="")}',
                })

    summary = _database_rulebook_summary(book, language)
    page_visual_html = _render_rulebook_visual_guides(book, language, references)
    public_count = sum(1 for row in rows if row['rule'].is_public)
    chapter_count = sum(1 for row in rows if row['rule'].is_public and row['depth'] == 0 and row['rule'].show_in_toc)
    return {
        **summary,
        'book_id': book.pk,
        'metadata': {},
        'toc': toc,
        'html': mark_safe(''.join(html_parts)),
        'search_items': search_items,
        'has_inline_visuals': has_inline_visuals,
        'page_visual_html': page_visual_html,
        'has_page_visuals': bool(page_visual_html),
        'has_checklists': has_checklists,
        'has_contracts': has_contracts,
        'has_summaries': has_summaries,
        'rule_count': public_count,
        'chapter_count': chapter_count,
        'visuals': [],
        'translation_notice': _translation_notices().get(language),
    }


def _render_rule_contract(rule, language, contracts, row_by_rule_id):
    labels = RULE_CONTRACT_LABELS.get(language, RULE_CONTRACT_LABELS['ko'])
    key = preferred_reference_key(rule)
    self_href = f'#{quote(rule.reference_name, safe="")}'
    parts = [
        '<a class="v2-rule-contract-key" '
        f'href="{escape(self_href, quote=True)}" '
        f'title="{escape(labels["key"], quote=True)}">'
        f'<span>{escape(labels["key"])}</span><code>{escape(key)}</code></a>'
    ]

    if rule.parent_id and rule.parent_id in row_by_rule_id:
        parent = row_by_rule_id[rule.parent_id]['rule']
        parent_title = _rule_translation(parent, language)['title'] or parent.reference_name
        parent_number = row_by_rule_id[parent.pk]['number']
        parent_label = f'{parent_number} {parent_title}'.strip()
        parts.append(
            '<span class="v2-rule-contract-relation">'
            f'<b>{escape(labels["scope"])}</b>'
            f'<a href="#{quote(parent.reference_name, safe="")}">{escape(parent_label)}</a>'
            '</span>'
        )

    dependencies = contracts['outgoing'].get(rule.pk, [])
    if dependencies:
        links = []
        for target in dependencies:
            target_row = row_by_rule_id.get(target.pk)
            target_title = _rule_translation(target, language)['title'] or target.reference_name
            target_number = target_row['number'] if target_row else ''
            target_label = f'{target_number} {target_title}'.strip()
            links.append(
                f'<a href="#{quote(target.reference_name, safe="")}" '
                f'data-rule-contract-target="{escape(preferred_reference_key(target), quote=True)}">'
                f'<code>{escape(preferred_reference_key(target))}</code>'
                f'<span>{escape(target_label)}</span></a>'
            )
        parts.append(
            '<span class="v2-rule-contract-relation is-dependency">'
            f'<b>{escape(labels["uses"])}</b>{"".join(links)}</span>'
        )

    backlinks = [item for item in contracts['incoming'].get(rule.pk, []) if item.is_public]
    if backlinks:
        links = []
        for source in backlinks[:8]:
            source_row = row_by_rule_id.get(source.pk)
            source_title = _rule_translation(source, language)['title'] or source.reference_name
            source_number = source_row['number'] if source_row else ''
            source_label = f'{source_number} {source_title}'.strip()
            links.append(
                f'<a href="#{quote(source.reference_name, safe="")}">'
                f'<span>{escape(source_label[:48])}</span></a>'
            )
        more = f'<em class="v2-rule-contract-more">+{len(backlinks) - 8}</em>' if len(backlinks) > 8 else ''
        parts.append(
            '<span class="v2-rule-contract-relation is-backlink">'
            f'<b>{escape(labels["used_by"])}</b>{"".join(links)}{more}</span>'
        )

    return (
        '<nav class="v2-rule-contract" '
        f'aria-label="{escape(labels["key"], quote=True)}">'
        f'{"".join(parts)}</nav>'
    )


def _render_rule_related_chips(rule, language, contracts, row_by_rule_id):
    if rule.show_in_toc and rule.depth <= 1:
        return ''
    dependencies = [
        target for target in contracts['outgoing'].get(rule.pk, [])
        if target.is_public and target.pk in row_by_rule_id
    ]
    if not dependencies:
        return ''
    labels = RULE_CONTRACT_LABELS.get(language, RULE_CONTRACT_LABELS['ko'])
    chips = []
    for target in dependencies[:6]:
        target_row = row_by_rule_id[target.pk]
        target_title = _rule_translation(target, language)['title'] or target.reference_name
        short_title = target_title if len(target_title) <= 26 else f'{target_title[:25].rstrip()}…'
        target_label = f'{target_row["number"]} {short_title}'.strip()
        chips.append(
            f'<a class="v2-rule-related-chip" href="#{quote(target.reference_name, safe="")}">'
            f'{escape(target_label)}</a>'
        )
    if len(dependencies) > 6:
        chips.append(f'<span class="v2-rule-related-more">+{len(dependencies) - 6}</span>')
    return (
        '<div class="v2-rule-related-strip">'
        f'<span>{escape(labels["related"])}</span>{"".join(chips)}</div>'
    )


def global_rulebook_search_items(language='ko'):
    """Return searchable entries across all public rulebooks for the hub page."""
    language = _rulebook_language(language)
    items = []
    try:
        books = list(
            Rulebook.objects
            .filter(is_public=True, rules__is_public=True)
            .prefetch_related('translations')
            .distinct()
            .order_by('sort_order', 'id')
        )
    except (OperationalError, ProgrammingError):
        return items

    for book in books:
        book_summary = _database_rulebook_summary(book, language)
        book_title = book_summary['short_title'] or book_summary['title']
        rules = list(
            Rule.objects
            .filter(rulebook=book)
            .select_related('parent', 'rulebook')
            .prefetch_related('translations')
        )
        rows = ordered_rule_tree(rules)
        for row in rows:
            rule = row['rule']
            if not rule.is_public:
                continue
            translation = _rule_translation(rule, language)
            title = translation['title'] or rule.reference_name
            raw_summary = (translation.get('plain_summary') or '').strip()
            snippet = _compact_text(strip_tags(f'{raw_summary} {translation["content"]}'))[:280]
            number = row['number']
            display_title = f'{number} {title}'.strip()
            items.append({
                'book_slug': book.slug,
                'book_title': book_title,
                'anchor': rule.reference_name,
                'number': display_title,
                'title': title,
                'reference_name': rule.reference_name,
                'text': snippet,
                'url': f'{book_summary["href"]}#{quote(rule.reference_name, safe="")}',
            })
    return items


def rulebook_quick_faq(language='ko'):
    """Return curated beginner-friendly FAQ items linked to live rule anchors."""
    language = _rulebook_language(language)
    alias_urls = {}
    book_hrefs = {}
    try:
        books = list(
            Rulebook.objects
            .filter(is_public=True, rules__is_public=True)
            .prefetch_related('translations')
            .distinct()
        )
        for book in books:
            book_hrefs[book.slug] = _rulebook_href(book.slug, book.url_name)
        rules = (
            Rule.objects
            .filter(rulebook__is_public=True, is_public=True)
            .select_related('rulebook')
            .only('reference_name', 'reference_aliases', 'rulebook__slug', 'rulebook__url_name')
        )
        for rule in rules:
            url = f'{book_hrefs.get(rule.rulebook.slug, _rulebook_href(rule.rulebook.slug, rule.rulebook.url_name))}#{quote(rule.reference_name, safe="")}'
            alias_urls[(rule.rulebook.slug, rule.reference_name)] = url
            for alias in (rule.reference_aliases or []):
                alias_urls[(rule.rulebook.slug, alias)] = url
    except (OperationalError, ProgrammingError):
        pass

    results = []
    for entry in RULEBOOK_QUICK_FAQ:
        href = ''
        for alias in entry['aliases']:
            href = alias_urls.get((entry['book'], alias), '')
            if href:
                break
        if not href:
            href = book_hrefs.get(entry['book']) or _rulebook_href(entry['book'])
        results.append({
            'question': entry['q'].get(language) or entry['q']['ko'],
            'answer': entry['a'].get(language) or entry['a']['ko'],
            'href': href,
        })
    return results


def rulebook_turn_links(language='ko'):
    """Resolve turn-phase links in the beginner guide by title so shifted slugs never mislead."""
    language = _rulebook_language(language)
    phases = [
        ('루멘 페이즈', {'ko': ('루멘', '루멘 효과'), 'en': ('Lumen', 'Start effects'), 'ja': ('ルーメン', '開始効果')}),
        ('레디 페이즈', {'ko': ('레디', '뒷면 1장 선택'), 'en': ('Ready', 'Pick 1 hidden'), 'ja': ('レディ', '裏向き1枚')}),
        ('배틀 페이즈', {'ko': ('배틀', '공개·판정·콤보'), 'en': ('Battle', 'Reveal & resolve'), 'ja': ('バトル', '公開と判定')}),
        ('겟 페이즈', {'ko': ('겟', '리스트 1장 회수'), 'en': ('Get', 'Take 1 to hand'), 'ja': ('ゲット', '1枚回収')}),
        ('리커버리 페이즈', {'ko': ('리커버리', '턴 종료 정리'), 'en': ('Recovery', 'End effects'), 'ja': ('リカバリー', '終了処理')}),
    ]
    base_href = _rulebook_href('guide', 'rules:guide')
    anchor_by_title = {}
    try:
        rules = (
            Rule.objects
            .filter(rulebook__slug='guide', rulebook__is_public=True, is_public=True)
            .prefetch_related('translations')
        )
        for rule in rules:
            ko = next((item for item in rule.translations.all() if item.language == 'ko'), None)
            if ko and ko.title:
                anchor_by_title.setdefault(ko.title.strip(), rule.reference_name)
    except (OperationalError, ProgrammingError):
        pass

    output = []
    for index, (ko_title, labels) in enumerate(phases, start=1):
        label, hint = labels.get(language, labels['ko'])
        anchor = anchor_by_title.get(ko_title, '')
        href = f'{base_href}#{quote(anchor, safe="")}' if anchor else base_href
        output.append({
            'index': index,
            'label': label,
            'hint': hint,
            'href': href,
        })
    return output


def _database_rulebook_summary_by_slug(slug, language):
    try:
        book = (
            Rulebook.objects
            .filter(slug=slug, is_public=True, rules__is_public=True)
            .prefetch_related('translations')
            .distinct()
            .get()
        )
    except (Rulebook.DoesNotExist, OperationalError, ProgrammingError):
        return None
    return _database_rulebook_summary(book, language)


def _database_rulebook_summary(book, language):
    translation = _book_translation(book, language)
    audience = RULEBOOK_AUDIENCE.get(book.slug, {}).get(language, ('', ''))
    try:
        rule_count = book.rules.filter(is_public=True).count()
        chapter_count = book.rules.filter(is_public=True, parent__isnull=True, show_in_toc=True).count()
    except (OperationalError, ProgrammingError):
        rule_count = 0
        chapter_count = 0
    return {
        'slug': book.slug,
        'url_name': book.url_name,
        'kicker': book.kicker,
        'summary': translation['summary'],
        'searchable': book.searchable,
        'anchor_prefix': book.anchor_prefix,
        'visual_file': book.visual_file,
        'title': translation['title'] or book.slug,
        'short_title': translation['short_title'] or translation['title'] or book.slug,
        'version': book.version,
        'status': '',
        'updated': book.updated_on.isoformat() if book.updated_on else '',
        'language': language,
        'translation_status': '',
        'href': _rulebook_href(book.slug, book.url_name),
        'source': 'database',
        'audience_label': audience[0],
        'reading_label': audience[1],
        'rule_count': rule_count,
        'chapter_count': chapter_count,
    }


def _book_translation(book, language):
    translations = list(book.translations.all())
    selected = _select_translation(translations, language)
    korean = next((item for item in translations if item.language == 'ko'), None)
    return {
        'title': (selected.title if selected else '') or (korean.title if korean else ''),
        'short_title': (selected.short_title if selected else '') or (korean.short_title if korean else ''),
        'summary': (selected.summary if selected else '') or (korean.summary if korean else ''),
    }


def _rule_translation(rule, language):
    translations = list(rule.translations.all())
    selected = _select_translation(translations, language)
    korean = next((item for item in translations if item.language == 'ko'), None)
    return {
        'title': (selected.title if selected else '') or (korean.title if korean else ''),
        'plain_summary': (
            (getattr(selected, 'plain_summary', '') if selected else '')
            or (getattr(korean, 'plain_summary', '') if korean else '')
        ),
        'content': (selected.content if selected else '') or (korean.content if korean else ''),
    }


def _rule_visual_translation(guide, language):
    translations = list(guide.translations.all())
    selected = _select_translation(translations, language)
    korean = next((item for item in translations if item.language == 'ko'), None)
    return {
        'title': (selected.title if selected else '') or (korean.title if korean else ''),
        'content': (selected.content if selected else '') or (korean.content if korean else ''),
    }


def _render_rule_visual_guides(rule, language, references):
    guides = [guide for guide in rule.visual_guides.all() if guide.is_public]
    if not guides:
        return ''

    guide_data = []
    for guide in guides:
        translation = _rule_visual_translation(guide, language)
        title = translation['title'] or f'Visual {guide.pk}'
        content = link_rule_references(translation['content'], references)
        guide_data.append({
            'guide': guide,
            'title': title,
            'content': content,
            'key': f'rule-visual-{guide.pk}',
        })

    if len(guide_data) > 1:
        tabs = ''.join(
            f'<button type="button" role="tab" '
            f'class="{"is-active" if index == 0 else ""}" '
            f'aria-selected="{"true" if index == 0 else "false"}" '
            f'data-rule-inline-visual-tab="{item["key"]}">'
            f'{escape(item["title"])}</button>'
            for index, item in enumerate(guide_data)
        )
        heading = f'<div class="v2-rule-inline-visual-tabs" role="tablist">{tabs}</div>'
    else:
        heading = f'<strong class="v2-rule-inline-visual-title">{escape(guide_data[0]["title"])}</strong>'

    panels = []
    for index, item in enumerate(guide_data):
        guide = item['guide']
        hidden = ' hidden' if index else ''
        style = f'<style data-rule-visual-style="{guide.pk}">{guide.css}</style>' if guide.css else ''
        script = (
            f'<script data-rule-visual-script="{guide.pk}">{guide.javascript}</script>'
            if guide.javascript else ''
        )
        panels.append(
            f'<div class="v2-rule-inline-visual-panel{_visual_style_class(guide)}" role="tabpanel" '
            f'data-rule-inline-visual-panel="{item["key"]}"{hidden}>'
            f'<div class="v2-rule-inline-visual-content">{item["content"]}</div>'
            f'{style}{script}</div>'
        )

    return (
        '<div class="v2-rule-inline-visual" data-rule-inline-visual>'
        '<div class="v2-rule-inline-visual-head">'
        '<span>VISUAL GUIDE</span>'
        f'{heading}</div>{"".join(panels)}</div>'
    )


def _render_rulebook_visual_guides(book, language, references):
    guides = [
        guide
        for guide in book.visual_guides.all()
        if guide.rule_id is None and guide.is_public
    ]
    if not guides:
        return ''

    guide_data = []
    for guide in guides:
        translation = _rule_visual_translation(guide, language)
        guide_data.append({
            'guide': guide,
            'title': translation['title'] or f'Visual {guide.pk}',
            'content': link_rule_references(translation['content'], references),
            'key': f'rulebook-visual-{guide.pk}',
        })

    tabs = ''.join(
        f'<button type="button" role="tab" '
        f'class="{"is-active" if index == 0 else ""}" '
        f'aria-selected="{"true" if index == 0 else "false"}" '
        f'data-rulebook-visual-tab="{item["key"]}">'
        f'{escape(item["title"])}</button>'
        for index, item in enumerate(guide_data)
    )
    panels = []
    for index, item in enumerate(guide_data):
        guide = item['guide']
        hidden = ' hidden' if index else ''
        style = f'<style data-rule-visual-style="{guide.pk}">{guide.css}</style>' if guide.css else ''
        script = (
            f'<script data-rule-visual-script="{guide.pk}">{guide.javascript}</script>'
            if guide.javascript else ''
        )
        panels.append(
            f'<article class="v2-rulebook-visual-panel{_visual_style_class(guide)}" '
            f'data-rulebook-visual-panel="{item["key"]}"{hidden}>'
            f'{item["content"]}{style}{script}</article>'
        )

    title = escape(ui_text('핵심 구조', language))
    description = escape(ui_text(
        '그림에서 궁금한 영역을 누르면 설명을 확인하고 관련 본문으로 이동할 수 있습니다.',
        language,
    ))
    common_style = (
        f'<style data-rulebook-visual-common-style="{book.pk}">{book.visual_css}</style>'
        if book.visual_css else ''
    )
    common_script = (
        f'<script data-rulebook-visual-common-script="{book.pk}">{book.visual_javascript}</script>'
        if book.visual_javascript else ''
    )
    return mark_safe(
        '<section class="v2-panel v2-rulebook-visual" data-rulebook-visual>'
        '<div class="v2-rulebook-visual-head"><div>'
        '<div class="v2-kicker">VISUAL GUIDE</div>'
        f'<h2>{title}</h2><p>{description}</p></div>'
        f'<div class="v2-rulebook-visual-tabs" role="tablist">{tabs}</div></div>'
        f'{"".join(panels)}{common_style}{common_script}</section>'
    )


def _visual_style_class(guide):
    style_key = re.sub(r'[^a-zA-Z0-9_-]', '', guide.style_key or '')
    return f' is-{style_key}' if style_key else ''


def _select_translation(translations, language):
    return (
        next((item for item in translations if item.language == language), None)
        or next((item for item in translations if item.language == 'ko'), None)
        or (translations[0] if translations else None)
    )


def _reference_targets(language, current_book):
    try:
        books = list(
            Rulebook.objects
            .filter(is_public=True, rules__is_public=True)
            .prefetch_related('translations')
            .distinct()
        )
        rules = list(
            Rule.objects
            .filter(rulebook__is_public=True)
            .select_related('rulebook', 'parent')
            .prefetch_related('translations')
        )
    except (OperationalError, ProgrammingError):
        return {}

    targets = {}
    rules_by_book = defaultdict(list)
    for rule in rules:
        rules_by_book[rule.rulebook_id].append(rule)

    books_by_id = {book.pk: book for book in books}
    for book_id, book_rules in rules_by_book.items():
        book = books_by_id.get(book_id)
        if book is None:
            continue
        base_href = '' if book.pk == current_book.pk else _rulebook_href(book.slug, book.url_name)
        for row in ordered_rule_tree(book_rules):
            rule = row['rule']
            if not rule.is_public:
                continue
            title = _rule_translation(rule, language)['title'] or rule.reference_name
            targets[rule.reference_name] = {
                'label': f'{row["number"]} {title}'.strip(),
                'number': row['number'],
                'href': f'{base_href}#{quote(rule.reference_name, safe="")}',
            }
            for alias in rule.reference_aliases:
                if alias:
                    targets[alias] = targets[rule.reference_name]
    return targets


def _rulebook_href(slug, url_name=''):
    if url_name:
        try:
            return reverse(url_name)
        except NoReverseMatch:
            pass
    try:
        return reverse('rules:detail', kwargs={'slug': slug})
    except NoReverseMatch:
        return f'/rules/{slug}/'


def _catalog():
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


def _rulebook_configs():
    return sorted(
        _catalog().get('rulebooks', []),
        key=lambda item: (item.get('order', 0), item['slug']),
    )


def _rulebook_config(slug):
    for config in _rulebook_configs():
        if config['slug'] == slug:
            return config
    raise KeyError(slug)


def _translation_notices():
    return _catalog().get('translation_notices', {})


def _rulebook_language(language):
    language = normalize_language(language)
    return language if language in RULEBOOK_LANGUAGES else 'ko'


def _load_markdown(filename, language='ko'):
    language = _rulebook_language(language)
    path = CONTENT_DIR / filename if language == 'ko' else CONTENT_DIR / language / filename
    text = path.read_text(encoding='utf-8')
    return _split_frontmatter(text)


def _split_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}, text

    end_index = next(
        (index for index, line in enumerate(lines[1:], start=1) if line.strip() == '---'),
        None,
    )
    if end_index is None:
        return {}, text

    metadata = {}
    for line in lines[1:end_index]:
        if ':' not in line or line.startswith(' '):
            continue
        key, value = line.split(':', 1)
        metadata[key.strip()] = value.strip().strip('"')
    return metadata, '\n'.join(lines[end_index + 1:])


def _prepare_public_body(slug, body):
    body = re.sub(r'<!--.*?-->', '', body, flags=re.S)
    if slug == 'guide':
        body = re.sub(r'\n# 웹 시각화 설계표\n.*?(?=\n# 관련 문서|\Z)', '\n', body, flags=re.S)
    if slug == 'tournament':
        body = body.replace('[원본 PDF 보기](./source/루멘콘덴서%20플로어룰20260530개정.pdf) · ', '')
        body = re.sub(r'\n- \[12\. 웹 편집 및 교차 문서 확인 사항\]\(#floor-editorial-notes\)', '', body)
        body = re.sub(
            r'\n<a id="floor-editorial-notes"></a>\n# 12\. 웹 편집 및 교차 문서 확인 사항\n.*?(?=\n---\n\n# 개정 이력|\Z)',
            '\n',
            body,
            flags=re.S,
        )
    return body.strip()


def _rewrite_local_links(body):
    replacements = {
        './lumen-comprehensive-rules.md': '/rules/comprehensive/',
        'lumen-comprehensive-rules.md': '/rules/comprehensive/',
        './lumen-beginner-guide.md': '/rules/guide/',
        'lumen-beginner-guide.md': '/rules/guide/',
        './lumen-tournament-floor-rules.md': '/rules/tournament/',
        'lumen-tournament-floor-rules.md': '/rules/tournament/',
        './VISUAL_ASSET_INDEX.md': '/rules/',
        'VISUAL_ASSET_INDEX.md': '/rules/',
    }
    for source, target in replacements.items():
        body = body.replace(f']({source}#', f']({target}#')
        body = body.replace(f']({source})', f']({target})')
    return body


def _add_heading_anchors(body):
    toc = []
    output = []
    pending_anchor = ''
    section_index = 0
    anchor_pattern = re.compile(r'^\s*<a\s+id="([^"]+)"></a>\s*$')
    heading_pattern = re.compile(r'^(#{1,4})\s+(.+?)\s*$')

    for line in body.splitlines():
        anchor_match = anchor_pattern.match(line)
        if anchor_match:
            pending_anchor = anchor_match.group(1)
            output.append(line)
            continue
        heading_match = heading_pattern.match(line)
        if heading_match:
            section_index += 1
            level = len(heading_match.group(1))
            title = _strip_inline_markup(heading_match.group(2))
            anchor = pending_anchor or f'section-{section_index}'
            if not pending_anchor:
                output.append(f'<a id="{anchor}"></a>')
            toc.append({'level': level, 'title': title, 'anchor': anchor})
            pending_anchor = ''
        output.append(line)
        if pending_anchor and line.strip():
            pending_anchor = ''
    return '\n'.join(output), toc


def _anchor_for_title(toc, title, fallback='#'):
    for item in toc:
        if item['title'] == title:
            return f'#{item["anchor"]}'
    number_match = re.match(r'^(\d+(?:\.\d+)*)\.?\s+', title)
    if number_match:
        pattern = re.compile(rf'^{re.escape(number_match.group(1))}(?:\.|\s)')
        for item in toc:
            if pattern.match(item['title']):
                return f'#{item["anchor"]}'
    return fallback


def _load_visuals(config, *, toc, heading_targets=None):
    visual_file = config.get('visual_file', '')
    if not visual_file:
        return []
    path = CONTENT_DIR / visual_file
    if not path.exists():
        return []
    visuals = json.loads(path.read_text(encoding='utf-8')).get('visuals', [])
    heading_targets = heading_targets or {}

    def resolve(value):
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, dict):
            if 'heading' in value and set(value).intersection({'heading', 'fallback'}):
                heading = value['heading']
                return heading_targets.get(heading) or _anchor_for_title(toc, heading, value.get('fallback', '#'))
            return {key: resolve(item) for key, item in value.items()}
        return value

    return resolve(visuals)


def _translate_visuals(visuals, language):
    if language == 'ko':
        return visuals
    path = CONTENT_DIR / 'visuals' / f'translations.{language}.json'
    catalog = {}
    if path.exists():
        catalog = json.loads(path.read_text(encoding='utf-8')).get('translations', {})
    translatable_keys = {'title', 'summary', 'label', 'text', 'hint'}

    def translated_text(value):
        translated = catalog.get(value)
        if translated is not None or not re.search(r'[가-힣]', value):
            return translated if translated is not None else value
        return ui_text(value, language)

    def translate(value):
        if isinstance(value, list):
            return [translate(item) for item in value]
        if isinstance(value, dict):
            return {
                key: translated_text(item) if key in translatable_keys and isinstance(item, str) else translate(item)
                for key, item in value.items()
            }
        return value

    return translate(visuals)


def _badge_review_markers(body):
    return re.sub(
        r'`\[(확인 필요|세부 확인 필요|검토 초안|편집 정의|편집 명문화|표기 방식 확인 필요)\]`|\[(확인 필요|세부 확인 필요|검토 초안|편집 정의|편집 명문화|표기 방식 확인 필요)\]',
        lambda match: f'<span class="v2-rulebook-badge">{match.group(1) or match.group(2)}</span>',
        body,
    )


def _format_callouts(body):
    return re.sub(
        r'^> \[!(NOTE|IMPORTANT|WARNING|CAUTION|EXAMPLE|TIP)\]\s*$',
        lambda match: f'> <span class="v2-rulebook-badge">{match.group(1)}</span>',
        body,
        flags=re.M,
    )


def _enhance_rendered_rule_html(html, *, anchor='', book_slug='', language='ko', heading_targets=None):
    """Turn raw callouts, mermaid flowcharts, and checklists into polished components."""
    text = str(html or '')
    if not text:
        return mark_safe('')

    callout_labels = CALLOUT_LABELS.get(language, CALLOUT_LABELS['ko'])
    contract_labels = RULE_CONTRACT_LABELS.get(language, RULE_CONTRACT_LABELS['ko'])
    heading_targets = heading_targets or {}

    def replace_callout(match):
        kind = (match.group(1) or match.group(2) or 'note').lower()
        first_body = (match.group(3) or '').strip()
        rest_body = (match.group(4) or '').strip()
        label = callout_labels.get(kind, kind.upper())
        icon = CALLOUT_ICON_SVGS.get(kind, CALLOUT_ICON_SVGS['note'])
        inner = []
        if first_body:
            if first_body.startswith('- '):
                items = [line[2:].strip() for line in first_body.splitlines() if line.strip().startswith('- ')]
                if items:
                    inner.append('<ul>' + ''.join(f'<li>{item}</li>' for item in items) + '</ul>')
                else:
                    inner.append(f'<p>{first_body}</p>')
            else:
                inner.append(f'<p>{first_body}</p>')
        if rest_body:
            inner.append(rest_body)
        return (
            f'<aside class="v2-rule-callout is-{kind}" role="note">'
            f'<div class="v2-rule-callout-title">{icon}<span>{escape(label)}</span></div>'
            f'<div class="v2-rule-callout-body">{"".join(inner)}</div>'
            '</aside>'
        )

    text = CALLOUT_BLOCK_RE.sub(replace_callout, text)

    def replace_mermaid(match):
        source = match.group(1).replace('&gt;', '>').replace('&lt;', '<').replace('&amp;', '&')
        nodes = []
        seen_ids = set()
        for node_id, raw_label in MERMAID_NODE_RE.findall(source):
            if node_id not in seen_ids:
                seen_ids.add(node_id)
                clean_label = raw_label.strip().strip('"')
                nodes.append((node_id, clean_label))
        if not nodes:
            return match.group(0)
        edges = MERMAID_EDGE_RE.findall(source)
        loops_back = bool(edges and len(nodes) > 1 and edges[-1][1] == nodes[0][0])

        steps_html = []
        for idx, (_node_id, label) in enumerate(nodes, start=1):
            clean_target_name = re.sub(r'^\d+\.\s*', '', label).strip()
            href = heading_targets.get(clean_target_name) or heading_targets.get(f'{clean_target_name} 페이즈')
            if not href:
                for heading_text, heading_href in heading_targets.items():
                    if clean_target_name and clean_target_name in heading_text and ('페이즈' in heading_text or 'Phase' in heading_text or 'フェイズ' in heading_text or 'フェーズ' in heading_text):
                        href = heading_href
                        break
            inner = f'<span class="v2-rule-flow-index">{idx}</span><strong>{escape(clean_target_name)}</strong>'
            if href:
                steps_html.append(f'<a class="v2-rule-flow-step" href="{escape(href, quote=True)}">{inner}</a>')
            else:
                steps_html.append(f'<div class="v2-rule-flow-step">{inner}</div>')
            if idx < len(nodes):
                steps_html.append('<span class="v2-rule-flow-arrow" aria-hidden="true">→</span>')
        loop_html = (
            f'<span class="v2-rule-flow-loop" aria-label="{escape(contract_labels["loop"], quote=True)}">↺ {escape(contract_labels["loop"])}</span>'
            if loops_back else ''
        )
        return (
            '<figure class="v2-rule-flowchart" role="group">'
            f'<div class="v2-rule-flow-track">{"".join(steps_html)}{loop_html}</div>'
            '</figure>'
        )

    text = MERMAID_BLOCK_RE.sub(replace_mermaid, text)

    check_counter = [0]

    def replace_checklist_ul(match):
        body = match.group(1)
        if not CHECKLIST_LI_RE.search(body):
            return match.group(0)

        def replace_item(item_match):
            checked = ' checked' if item_match.group(1).lower() == 'x' else ''
            item_html = item_match.group(2).strip()
            check_counter[0] += 1
            key = f'{book_slug}:{anchor}:{check_counter[0]}'
            return (
                '<li><label class="v2-rule-check">'
                f'<input type="checkbox" data-rule-check="{escape(key, quote=True)}"{checked}>'
                f'<span class="v2-rule-check-text">{item_html}</span>'
                '</label></li>'
            )

        return '<ul class="v2-rule-checklist">' + CHECKLIST_LI_RE.sub(replace_item, body) + '</ul>'

    text = LIST_UL_RE.sub(replace_checklist_ul, text)
    return mark_safe(text)


def _sanitize_html(html):
    if bleach is None:
        return str(html or '')
    return bleach.clean(
        str(html or ''),
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=['http', 'https', 'mailto'],
        strip=True,
    )


def _render_markdown(body):
    html = markdown.markdown(
        body,
        extensions=['extra', 'sane_lists', 'fenced_code', 'tables'],
        output_format='html5',
    )
    return mark_safe(_sanitize_html(html))


def _build_search_items(body, *, slug, anchor_prefix='rule-'):
    items = []
    url_path = f'/rules/{slug}/'
    if anchor_prefix == 'rule-':
        pattern = re.compile(
            r'<a id="(rule-[^"]+)"></a>\s*\n\*\*([^*]+)\*\*\s*(.*?)(?=\n<a id="rule-|\n<a id="chapter-|\n# |\n## |\Z)',
            re.S,
        )
        for match in pattern.finditer(body):
            anchor = match.group(1)
            items.append({
                'anchor': anchor,
                'number': _strip_inline_markup(match.group(2)),
                'text': _compact_text(match.group(3)),
                'url': f'{url_path}#{anchor}',
            })
        return items

    escaped_prefix = re.escape(anchor_prefix)
    pattern = re.compile(
        r'<a id="(' + escaped_prefix + r'[^"]+)"></a>\s*\n(#{1,4})\s+(.+?)\s*\n(.*?)(?=\n<a id="' + escaped_prefix + r'|\n<a id="section-|\n# |\n## |\n### |\n#### |\Z)',
        re.S,
    )
    for match in pattern.finditer(body):
        text = _compact_text(match.group(4))[:260]
        if text:
            items.append({
                'anchor': match.group(1),
                'number': _strip_inline_markup(match.group(3)),
                'text': text,
                'url': f'{url_path}#{match.group(1)}',
            })
    return items


def _strip_inline_markup(value):
    value = re.sub(r'<[^>]+>', '', value)
    value = re.sub(r'[`*_~\[\]]', '', value)
    return value.strip()


def _compact_text(value):
    value = re.sub(r'<[^>]+>', ' ', value)
    value = re.sub(r'[`*_>#|]', ' ', value)
    value = re.sub(r'\[[^\]]+\]\([^)]+\)', lambda match: match.group(0).split('](', 1)[0][1:], value)
    return re.sub(r'\s+', ' ', value).strip()
