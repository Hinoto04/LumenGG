from common.text_search import normalize_search_text, search_contains, search_equals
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
