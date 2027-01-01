from common.text_search import normalize_search_text, search_contains, search_equals
from card.query import parse_card_query
from common.localization import (
    SUPPORTED_TRANSLATION_LANGUAGES,
    card_translation_key,
    translate_character_field,
    translate_key,
)


BASE_CARD_SEARCH_FIELDS = ('code', 'name', 'ruby')
CARD_KEYWORD_SEARCH_FIELDS = ('keyword', 'hiddenKeyword', 'search')
CARD_TRANSLATION_SEARCH_FIELDS = ('name', 'ruby', 'keyword', 'hiddenKeyword', 'search')


def _card_translations(card):
    try:
        return card.translations.all()
    except Exception:
        return []


def card_search_values(card, include_keywords=True):
    values = [getattr(card, field, '') for field in BASE_CARD_SEARCH_FIELDS]
    if include_keywords:
        values.extend(getattr(card, field, '') for field in CARD_KEYWORD_SEARCH_FIELDS)

    for language in SUPPORTED_TRANSLATION_LANGUAGES:
        for field in CARD_TRANSLATION_SEARCH_FIELDS:
            if include_keywords or field not in CARD_KEYWORD_SEARCH_FIELDS:
                key = card_translation_key(card, field)
                translated = translate_key(key, language, fallback='')
                if translated:
                    values.append(translated)

    # Legacy rows remain as a safety net while old write paths are phased out.
    for translation in _card_translations(card):
        for field in CARD_TRANSLATION_SEARCH_FIELDS:
            if include_keywords or field not in CARD_KEYWORD_SEARCH_FIELDS:
                values.append(getattr(translation, field, ''))
    return values


def split_character_query(query, characters):
    """검색어에서 띄어쓰기로 구분된 캐릭터 이름을 떼어 (캐릭터 ID 집합, 남은 검색어)로 돌려준다.

    이름 전체가 맞을 때만 캐릭터로 본다. 앱의 splitCharacterQuery(card-search.ts)와 같은 규칙이다.
    """
    names = {}
    for character in characters:
        for name in [character.name] + [
            translate_character_field(character, language, 'name')
            for language in SUPPORTED_TRANSLATION_LANGUAGES
        ]:
            normalized = normalize_search_text(name)
            if normalized:
                names.setdefault(normalized, character.pk)
    words = str(query or '').split()
    found, rest = set(), []
    index = 0
    while index < len(words):
        # 이름에 띄어쓰기가 있을 수 있어 긴 묶음부터 맞춰 본다.
        for end in range(len(words), index, -1):
            pk = names.get(normalize_search_text(''.join(words[index:end])))
            if pk is not None:
                found.add(pk)
                index = end
                break
        else:
            rest.append(words[index])
            index += 1
    return found, ' '.join(rest)


def card_matches_search(card, query, include_keywords=True):
    return search_contains(query, card_search_values(card, include_keywords=include_keywords))


def card_matches_search_exact(card, query, include_keywords=False):
    return search_equals(query, card_search_values(card, include_keywords=include_keywords))


def filter_cards(cards, query, *, characters=None, include_keywords=True):
    """카드 검색창의 검색어로 거른다. '5 상단 손'처럼 적은 조건(card/query.py)과 카드명을 함께 쓴다.

    ``characters``를 주면 그 캐릭터의 이름('니아 5 상단')도 조건으로 본다. '하단차기'의 '하단'처럼 조건 낱말이
    카드명에 들어 있을 수 있어, 검색어 전체가 이름에 들어 있는 카드는 조건에 맞지 않아도 보여 준다.
    """
    named, rest = split_character_query(query, characters) if characters is not None else (set(), query)
    parsed = parse_card_query(rest)
    if not named and not parsed.has_filters:
        return [card for card in cards if card_matches_search(card, query, include_keywords=include_keywords)]
    result = []
    for card in cards:
        matched = (not named or card.character_id in named) and parsed.matches_filters(card) and (
            not parsed.text or card_matches_search(card, parsed.text, include_keywords=include_keywords)
        )
        if not matched:
            # 캐릭터 이름만 적었을 때는 예전처럼 키워드도 본다.
            matched = search_contains(query, _card_names(card)) if parsed.has_filters else card_matches_search(
                card, query, include_keywords=include_keywords,
            )
        if matched:
            result.append(card)
    return result


def _card_names(card):
    names = [card.name, card.ruby]
    for language in SUPPORTED_TRANSLATION_LANGUAGES:
        for field in ('name', 'ruby'):
            names.append(translate_key(card_translation_key(card, field), language, fallback='') or '')
    for translation in _card_translations(card):
        names.extend((translation.name, translation.ruby))
    return names
