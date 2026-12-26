from django import template

from common.rule_links import (
    contextual_rules_for_page,
    related_rules_for_card,
    resolve_rule_link,
)

register = template.Library()


@register.simple_tag
def rule_link(book_slug, alias='', ko_title='', language='ko'):
    aliases = (alias,) if alias else ()
    return resolve_rule_link(book_slug, aliases=aliases, ko_title=ko_title, language=language)


@register.simple_tag
def card_related_rules(card, language='ko'):
    return related_rules_for_card(card, language=language, limit=5)


@register.simple_tag
def page_rule_links(page_key, language='ko'):
    return contextual_rules_for_page(page_key, language=language)
