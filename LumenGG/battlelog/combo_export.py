"""콤보 루트 연구 결과를 글(HTML·텍스트)로 내보낸다.

블로그·카페 글과 덱 설명에 그대로 붙이는 조각이다. 만드는 곳은 여기 하나고, 대전 화면(components/ComboExport.tsx)과
덱 편집기(static/deck/comboInsert.js)가 같은 결과를 쓴다.

- 붙이는 곳마다 CSS가 달라서 인라인 스타일만 쓴다. 배경·글자색은 정하지 않아 어두운 화면에서도 읽힌다.
- 이름·비고·선택지는 사용자가 쓴 글이다. 덱 설명은 HTML을 그대로 그리므로 여기서 모두 이스케이프한다.
- 조건은 사람이 좁힌 것만 적는다(막대 전체, 끈 조건, "무관"은 뺀다).
"""

from __future__ import annotations

import re
from html import escape

from .combo_research import route_damages

SITE_URL = 'https://lumen.hinoto.kr'
MAX_EXPORT_ROUTES = 20
OPTIONS = ('images', 'conditions', 'effects', 'note')
KIND_LABELS = {'starter': '시동기', 'catch': '캐치', 'combo': '콤보', 'effect': '효과'}
ZONE_LABELS = {
    'hand': '손패', 'list': '리스트', 'side': '사이드', 'lumen': '루멘', 'break': '브레이크',
    'battle': '배틀 존', 'ultimate': '얼티밋',
}

BOX_STYLE = 'margin:12px 0;padding:12px 16px;border:1px solid rgba(128,128,128,.45);border-radius:8px;'
IMAGE_STYLE = 'display:inline-block;vertical-align:top;width:84px;max-width:22%;height:auto;margin:0 6px 6px 0;border-radius:4px;'


def _line(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def _between(low, high, *, floor, limit):
    """좁힌 범위의 글. 막대 전체면 빈 글이다. ``high``가 None이면 무한이다."""
    if high is None or (limit is not None and high >= limit):
        return '' if low <= floor else f'{low} 이상'
    if low <= floor:
        return f'{high} 이하'
    return str(low) if low == high else f'{low}~{high}'


def condition_lines(conditions):
    conditions = conditions or {}
    lines = []
    for key, label in (('hp', '내 체력'), ('fp', 'FP')):
        item = conditions.get(key)
        if item:
            text = _between(item['min'], item['max'], floor=item.get('floor') or 0, limit=item.get('limit'))
            if text:
                lines.append(f'{label} {text}')
    for card in conditions.get('cards') or []:
        if card.get('enabled') is False:
            continue
        name = card.get('rule_text') if card.get('match') == 'rule' else f"「{_line(card.get('name'))}」"
        zones = '·'.join(ZONE_LABELS[zone] for zone in card.get('zones') or [] if zone in ZONE_LABELS)
        lines.append(f'{zones}에 {_line(name)}')
    for counter in conditions.get('counters') or []:
        if counter.get('enabled') is False:
            continue
        text = _between(counter['min'], counter.get('max'), floor=0, limit=counter.get('limit'))
        if text:
            lines.append(f"{_line(counter.get('label'))} {text}")
    for state in conditions.get('states') or []:
        if state.get('require') in ('on', 'off'):
            lines.append(f"{_line(state.get('label'))} {'켜짐' if state['require'] == 'on' else '꺼짐'}")
    return lines


def _step_text(step, name=None):
    name = _line(step.get('name')) if name is None else name
    return f"{name}({step['speed']}속도)" if step.get('speed') is not None else name


def _details(step):
    """효과와 고른 것. AI가 고르게 둔 대상은 읽는 사람에게 "자유"다."""
    lines = [_line(effect.get('label')) for effect in step.get('effects') or []]
    for choice in step.get('choices') or []:
        selected = '자유' if choice.get('free') else ', '.join(_line(item) for item in choice.get('selected') or [])
        lines.append(f"{_line(choice.get('prompt'))} → {selected or '선택 안 함'}")
    return [line for line in lines if line]


def _cards(routes):
    """루트에 나온 카드: 코드 → 카드(링크와 이미지)."""
    from card.models import Card

    codes = {step.get('code') for route in routes for step in route.route or [] if step.get('code')}
    cards = Card.objects.filter(code__in=codes).only('id', 'code', 'img', 'img_mid', 'img_sm')
    return {card.code: card for card in cards}


def _summary(route, damages):
    damage, estimated = damages[route.id]
    parts = [route.character_name, f"데미지 {'약 ' if estimated else ''}{damage}", f'연구 {route.author.nickname}']
    return ' · '.join(_line(part) for part in parts if part)


def route_html(route, cards, damages, options):
    def linked(step):
        card = cards.get(step.get('code'))
        name = escape(_line(step.get('name')))
        if not card:
            return name
        return f'<a href="{SITE_URL}/detail/{card.id}/" target="_blank" rel="noopener">{name}</a>'

    flow = [step for step in route.route or [] if step.get('kind') != 'effect']
    parts = [
        f'<p style="margin:0 0 2px;font-size:1.15em;"><b>{escape(_line(route.name))}</b></p>',
        f'<p style="margin:0 0 10px;font-size:.9em;opacity:.75;">{escape(_summary(route, damages))}</p>',
    ]
    if options['images']:
        images = []
        for step in flow:
            card = cards.get(step.get('code'))
            source = (card.img_mid or card.img_sm or card.img) if card else ''
            if source.startswith(('https://', 'http://')):
                name = escape(_line(step.get('name')))
                images.append(f'<img src="{escape(source)}" alt="{name}" title="{name}" style="{IMAGE_STYLE}">')
        if images:
            parts.append(f'<p style="margin:0 0 6px;">{"".join(images)}</p>')
    parts.append('<p style="margin:0 0 10px;">' + ' → '.join(
        f"<b>[{KIND_LABELS[step['kind']]}]</b> {_step_text(step, linked(step))}" for step in flow
    ) + '</p>')
    lines = condition_lines(route.conditions) if options['conditions'] else []
    if lines:
        items = ''.join(f'<li>{escape(line)}</li>' for line in lines)
        parts.append(f'<p style="margin:0;"><b>콤보 시작 조건</b></p><ul style="margin:2px 0 10px;padding-left:1.4em;">{items}</ul>')
    if options['effects']:
        items = ''.join(
            f'<li><b>{linked(step)}</b>: {"<br>".join(escape(line) for line in _details(step))}</li>'
            for step in route.route or [] if _details(step)
        )
        if items:
            parts.append(f'<p style="margin:0;"><b>효과와 선택</b></p><ul style="margin:2px 0 10px;padding-left:1.4em;">{items}</ul>')
    if options['note'] and route.note.strip():
        note = '<br>'.join(escape(line) for line in route.note.strip().splitlines())
        parts.append(f'<p style="margin:0;"><b>비고</b><br>{note}</p>')
    return f'<div style="{BOX_STYLE}">{"".join(parts)}</div>'


def route_text(route, damages, options):
    flow = [step for step in route.route or [] if step.get('kind') != 'effect']
    lines = [
        f'■ {_line(route.name)}', _summary(route, damages), '',
        ' → '.join(f"[{KIND_LABELS[step['kind']]}] {_step_text(step)}" for step in flow),
    ]
    conditions = condition_lines(route.conditions) if options['conditions'] else []
    if conditions:
        lines += ['', '콤보 시작 조건', *(f'- {line}' for line in conditions)]
    if options['effects']:
        details = [
            f"- {_line(step.get('name'))}: {' / '.join(_details(step))}" for step in route.route or [] if _details(step)
        ]
        if details:
            lines += ['', '효과와 선택', *details]
    if options['note'] and route.note.strip():
        lines += ['', '비고', route.note.strip()]
    return '\n'.join(lines)


def export_routes(routes, options=None):
    options = {key: bool((options or {}).get(key, True)) for key in OPTIONS}
    cards, damages = _cards(routes), route_damages(routes)
    return {
        'html': '\n'.join(route_html(route, cards, damages, options) for route in routes),
        'text': '\n\n'.join(route_text(route, damages, options) for route in routes),
    }
