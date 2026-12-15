"""엔진이 규칙 전체를 복사하지 않게 하는 표지(LumenConAI lumen_bridge.loader와 같다)."""


class ImmutableRuleset(dict):
    _automatic_immutable_ruleset = True
