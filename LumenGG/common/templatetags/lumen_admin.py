"""관리자 화면 템플릿 태그."""
from django import template

register = template.Library()


@register.filter
def label_headers(headers, changelist):
    """목록 머리글을 ``common.admin_labels``의 이름으로 바꾼다. 화면이 따로 이름을 정한 열은 그대로 둔다."""
    labels = getattr(changelist, 'column_labels', None) or {}
    for header, name in zip(headers, changelist.list_display):
        if name in labels and not hasattr(changelist.model_admin, name):
            header['text'] = labels[name]
    return headers


@register.filter
def percent(value, digits=1):
    """0~1의 비율을 ``52.3%``로. 값이 없으면 ``–``."""
    return '–' if value is None else f'{value * 100:.{int(digits)}f}%'


@register.filter
def points(value):
    """비율의 차이를 부호 붙은 %p로."""
    return '' if value is None else f'{value * 100:+.1f}%p'


@register.inclusion_tag('admin/stats/_rate.html')
def rate_bar(tally):
    """승률 숫자와 막대. 막대에는 95% 구간과 반반 눈금이 함께 보인다."""
    interval = tally.interval
    return {
        'tally': tally,
        'width': _css(tally.rate), 'low': _css(interval and interval[0]), 'span': _css(interval and interval[1] - interval[0]),
        'low_text': percent(interval and interval[0], 0), 'high_text': percent(interval and interval[1], 0),
    }


@register.inclusion_tag('admin/stats/_rate_small.html')
def rate_small(tally):
    """좁은 칸에 쓰는 승률과 판 수. 막대는 없다."""
    return {'tally': tally}


@register.filter
def css_percent(value):
    """막대 길이로 쓸 ``52.31%``. 언어 설정에 따라 소수점이 바뀌지 않게 글자로 만든다."""
    return _css(value)


def _css(value):
    return f'{max(0.0, min(1.0, value or 0.0)) * 100:.2f}%'


@register.filter
def signed_percent(value):
    """늘어난 비율을 부호 붙은 %로."""
    return f'{value * 100:+.0f}%'


@register.filter
def slash(first, second):
    return f'{first} / {second}'


@register.filter
def record(wins, losses):
    return f'{wins}승 {losses}패'


@register.filter
def suffix(value, text):
    """``리타`` + ``채용률``. 앞말이 없으면 뒷말만."""
    return f'{value} {text}' if value else text


@register.filter
def csv(value):
    return value.split(',')


@register.filter
def copies(cards, card_id):
    """덱에 든 그 카드의 장수."""
    return cards.get(card_id, 0)


@register.filter
def grouped(value):
    """정수는 ``1,432``로. 글자는 그대로."""
    return f'{value:,}' if isinstance(value, int) else value
