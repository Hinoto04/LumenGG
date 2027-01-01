"""Translate existing passive panels into data, without shipping executable code."""
import copy
import re
from battlelog.services import _passive_ui, _passive_cards, initial_passive_state_for_character
from battlelog.shields import SHIELD_KEY


def native_passive(character, language='ko', with_tokens=True):
    ui = _passive_ui(character, language)
    if not ui:
        resolved = _with_only_trait(character)
        if resolved:
            return native_passive(resolved, language, with_tokens)
    options = copy.deepcopy(ui.get('options') or {})
    if not isinstance(options, dict):
        options = {}
    script = ui.get('js', '')
    if 'root_charge' in script and not options.get('controls'):
        options['controls'] = [{'type': 'toggle', 'key': 'root_charge', 'label': {'ko': '차지', 'en': 'Charge', 'ja': 'チャージ'}[language]}]
    elif 'yang_counter' in script and 'yin_counter' in script and not options.get('controls'):
        labels = {'ko': ['양', '음', '조화', '조화 효과'], 'en': ['Yang', 'Yin', 'Harmony', 'Harmony effect'], 'ja': ['陽', '陰', '調和', '調和効果']}[language]
        options['controls'] = [
            {'type': 'counter', 'key': 'yang_counter', 'label': labels[0], 'max': 4},
            {'type': 'counter', 'key': 'yin_counter', 'label': labels[1], 'max': 4},
            {'type': 'latchedStatus', 'key': 'harmony', 'label': labels[2],
             'activateWhen': {'type': 'allEquals', 'keys':['yang_counter','yin_counter'], 'value':4},
             'keepWhile': {'type': 'allAtLeast', 'keys':['yang_counter','yin_counter'], 'value':3}},
            {'type': 'choice', 'key': 'harmony_effect', 'label': labels[3],
             'enableWhen': {'type': 'active', 'key': 'harmony'},
             'choices': [{'value': 'damage_100', 'label': '+100DMG'}, {'value': 'fp_1', 'label': '+1FP'}]},
        ]
        options['adapter'] = 'tao'
    # All configurable controls are already declarative. Unsupported custom
    # panels retain named editable state instead of executing HTML/JS.
    if not options.get('controls'):
        options['controls'] = [
            {'type': 'toggle' if isinstance(v.get('value'), bool) else 'counter' if 'count' in v else 'text',
             'key': k, 'label': v.get('label', k)}
            for k, v in initial_passive_state_for_character(character).items() if isinstance(v, dict) and k != SHIELD_KEY
        ]
        if not options['controls']:
            cards = _passive_cards(character, language)
            toggles = _toggle_trait_ids(cards)
            options['controls'] = [{'type': 'toggle' if card['id'] in toggles else 'counter', 'key': str(card['id']), 'label': card['name']} for card in cards]
    for control in options.get('controls') or []:
        if isinstance(control, dict) and control.get('key') in COUNTER_MAX_OVERRIDES:
            control['max'] = COUNTER_MAX_OVERRIDES[control['key']]
        if isinstance(control, dict) and control.get('key') in LABEL_OVERRIDES:
            labels = LABEL_OVERRIDES[control['key']]
            control['label'], control['labels'] = labels[language], dict(labels)
    if with_tokens:
        _attach_token_cards(options, character, language)
    options['schema_version'] = 1
    return options


# 계산기에서 다루기 쉬운 최대 개수(불빛 수). 실제 값은 ± 버튼으로 이 안에서 조정한다.
COUNTER_MAX_OVERRIDES = {'foresight_counter': 5}
# 부쿠키의 서리는 상대에게 거는 상태인데 부쿠키 쪽 패시브 칸에서 켜고 끄므로, 누구의 상태인지 이름에 적는다.
LABEL_OVERRIDES = {'frost': {'ko': '상대 서리 상태', 'en': 'Opponent Frost', 'ja': '相手の霜状態'}}
_TOKEN_NAME_NOISE = re.compile(r'[「」『』【】\[\]()\s]|토큰')


# 패시브 구성이 따로 없는 특성은 이름을 단 카운터로 보이는데, 아래 특성은 켜짐/꺼짐 상태라 토글로 보인다.
TOGGLE_TRAIT_CODES = ('CB03-PS-001',)  # 미녕이 「하이텐션」


def _toggle_trait_ids(cards):
    from card.models import Card
    return set(Card.objects.filter(pk__in=[card['id'] for card in cards], code__in=TOGGLE_TRAIT_CODES).values_list('id', flat=True))


def _with_only_trait(character):
    """
    특성을 고르지 않은 계산기(예전 세션·대회 등)에서 캐릭터에 패시브 구성이 없으면 하나뿐인 특성의 구성을 쓴다.
    그러지 않으면 부쿠키처럼 특성 카드에만 구성이 있는 캐릭터가 특성 이름의 카운터로 보인다.
    """
    if not getattr(character, 'id', None) or hasattr(character, 'trait_card_id'):
        return None
    from deck.traits import selected_trait, setup_character
    trait = selected_trait(character.id)
    if not trait or not (trait.trait_config or {}).get('battle_passive_ui'):
        return None
    return setup_character(character, trait)


def _token_name(text):
    return _TOKEN_NAME_NOISE.sub('', str(text or ''))


def _attach_token_cards(options, character, language):
    """카운터 이름에 그 캐릭터의 토큰 카드 이름이 들어 있으면 카드 그림을 붙인다(예: 개러지 토큰 ↔ 「개러지」)."""
    controls = [control for control in options.get('controls') or [] if isinstance(control, dict) and control.get('type') == 'counter']
    character_id = getattr(character, 'id', None)
    if not controls or not character_id:
        return
    from card.models import Card
    tokens = [(_token_name(card.name), card) for card in Card.objects.filter(character_id=character_id, type__contains='토큰').order_by('id')]
    tokens = [(name, card) for name, card in tokens if name]
    if not tokens:
        return
    # 이름 비교는 한국어 원문으로 한다. 다른 언어 화면이면 한국어 정의의 이름을 키로 찾는다.
    korean = {control.get('key'): control.get('label') for control in (options if language == 'ko' else native_passive(character, 'ko', with_tokens=False)).get('controls') or [] if isinstance(control, dict)}
    for control in controls:
        label = _token_name(korean.get(control.get('key')) or control.get('label'))
        # 가장 긴 이름부터 맞춰 짧은 이름이 먼저 걸리지 않게 한다.
        match = next((card for name, card in sorted(tokens, key=lambda pair: -len(pair[0])) if name in label), None)
        if match and match.img:
            control['token'] = {'id': match.id, 'code': match.code, 'img': match.img}
