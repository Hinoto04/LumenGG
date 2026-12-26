"""카드 상세 화면의 검색 결과용 설명문."""

import re

from common.language import game_term, translated_card_field, translated_character_field, ui_text

DESCRIPTION_LENGTH = 155


def card_description(card, language):
    """"세츠메이 · 수비 · 상단 방어 …" 뒤에 효과를 이어 한 줄로 만든다.

    효과만 쓰면 짧고 서로 비슷한 카드가 많아, 캐릭터와 수치를 앞에 둔다.
    """
    def term(value):
        return game_term(value, language) if value not in (None, '') else ''

    def stat(label, value):
        return f'{ui_text(label, language)} {value}' if value not in (None, '') else ''

    facts = [translated_character_field(card.character, language, 'name'), term(card.type)]
    if card.type == '공격':
        facts += [
            ' '.join(filter(None, (term(card.pos), term(card.body)))),
            stat('속도', card.frame), stat('대미지', card.damage),
        ]
    elif card.type == '수비':
        facts += [
            stat('상단', term(card.g_top)), stat('중단', term(card.g_mid)), stat('하단', term(card.g_bot)),
        ]
    else:
        facts.append(stat('속도', card.frame))
    facts.append(card.code)

    effect = translated_card_field(card, language, 'text')
    line = ' · '.join(str(fact) for fact in facts if fact)
    line = re.sub(r'\s+', ' ', f'{line}. {effect}').strip()
    if len(line) > DESCRIPTION_LENGTH:
        line = f'{line[:DESCRIPTION_LENGTH - 1].rstrip()}…'
    return line
