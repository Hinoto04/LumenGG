"""관리자 사이트: 하는 일별 메뉴, 첫 화면의 요약, 통계 화면 주소.

메뉴는 앱 이름이 아니라 하는 일로 묶는다(``NAV``). 여기에 적지 않은 모델은 "기타"에 나온다.
"""
from django.contrib import admin
from django.urls import path, reverse

# (묶음 이름, 모델들). 모델은 앱.모델(소문자)
NAV = [
    ('카드·캐릭터', ('card.card', 'card.character', 'card.cardcomment', 'card.charactercomment')),
    ('덱', ('deck.deck', 'deck.cardindeck', 'deck.reservecardindeck', 'deck.regulation', 'deck.regulationversion')),
    ('대전', (
        'battlelog.simulatorgamerecord', 'battlelog.savedreplay', 'battlelog.lumensimulatorsession',
        'battlelog.battlesession', 'battlelog.battleset', 'battlelog.battleevent', 'battlelog.partycard',
    )),
    ('AI·자동 판정', (
        'battlelog.simulatoraideck', 'battlelog.simulatoraipolicy', 'battlelog.rulesetrelease', 'battlelog.automaticissuereport',
    )),
    ('대회', (
        'tournament.tournament', 'tournament.tournamentround', 'tournament.tournamentmatch', 'tournament.tournamentparticipant',
        'tournament.tournamentdecksubmission', 'statistic.championship', 'statistic.csdeck',
    )),
    ('수집', ('collection.collectioncard', 'collection.pack', 'collection.collected')),
    ('Q&A·룰북', ('qna.qna', 'qna.qnarelation', 'common.rulebook', 'common.rule', 'common.rulevisualguide')),
    ('번역', (
        'common.translationsource', 'common.translationvalue', 'common.termtranslation', 'card.cardtranslation',
        'card.charactertranslation', 'collection.packtranslation',
    )),
    ('회원·사이트', ('auth.user', 'common.userachievement', 'auth.group', 'common.sitesettings')),
]
OTHER = '기타'
# 다른 패키지가 등록한 모델의 메뉴 이름
MENU_NAMES = {
    'auth.user': '회원', 'auth.group': '권한 그룹', 'django_summernote.attachment': '본문 첨부 파일',
    'token_blacklist.outstandingtoken': '앱 로그인 토큰', 'token_blacklist.blacklistedtoken': '막은 앱 토큰',
}

# (이름, 주소 이름, 함께 켜질 주소 이름들, 필요한 권한)
GAME_PERMISSION = 'battlelog.view_simulatorgamerecord'
DECK_PERMISSION = 'deck.view_deck'
ACHIEVEMENT_PERMISSION = 'common.view_userachievement'
STATS_NAV = [
    ('대전 현황', 'stats', (), GAME_PERMISSION),
    ('AI 승률', 'stats_ai', (), GAME_PERMISSION),
    ('플레이어', 'stats_players', ('stats_player',), GAME_PERMISSION),
    ('캐릭터 상성', 'stats_characters', ('stats_character',), GAME_PERMISSION),
    ('카드 채용률', 'stats_cards', (), DECK_PERMISSION),
    ('업적 목록', 'achievements', (), ACHIEVEMENT_PERMISSION),
]


class LumenAdminSite(admin.AdminSite):
    site_header = 'LumenDB 관리자'
    site_title = 'LumenDB 관리자'
    index_title = '한눈에 보기'

    def get_urls(self):
        from statistic import admin_views

        from .admin_achievements import achievements

        def view(function, permission):
            return self.admin_view(admin_views.stats_page(self, function, permission))

        return [
            path('stats/', view(admin_views.overview, GAME_PERMISSION), name='stats'),
            path('stats/ai/', view(admin_views.ai, GAME_PERMISSION), name='stats_ai'),
            path('stats/players/', view(admin_views.players, GAME_PERMISSION), name='stats_players'),
            path('stats/players/<int:user_id>/', view(admin_views.player, GAME_PERMISSION), name='stats_player'),
            path('stats/characters/', view(admin_views.characters, GAME_PERMISSION), name='stats_characters'),
            path('stats/characters/<int:character_id>/', view(admin_views.character, GAME_PERMISSION), name='stats_character'),
            path('stats/cards/', view(admin_views.cards, DECK_PERMISSION), name='stats_cards'),
            path('achievements/', view(achievements, ACHIEVEMENT_PERMISSION), name='achievements'),
        ] + super().get_urls()

    def each_context(self, request):
        context = super().each_context(request)
        match = getattr(request, 'resolver_match', None)
        current = match.url_name if match else ''
        context['stats_nav'] = [
            {'name': name, 'url': reverse(f'{self.name}:{url_name}'), 'current': current in (url_name, *children)}
            for name, url_name, children, permission in STATS_NAV
            if context['has_permission'] and request.user.has_perm(permission)
        ]
        return context

    def get_app_list(self, request, app_label=None):
        if app_label:
            return super().get_app_list(request, app_label)
        models = {
            model['model']._meta.label_lower: model
            for app in self._build_app_dict(request).values() for model in app['models']
        }
        for label, name in MENU_NAMES.items():
            if label in models:
                models[label]['name'] = name
        groups = [(name, [models.pop(label) for label in labels if label in models]) for name, labels in NAV]
        groups.append((OTHER, sorted(models.values(), key=lambda model: model['name'])))
        return [
            {'name': name, 'app_label': '', 'app_url': '', 'has_module_perms': True, 'models': rows}
            for name, rows in groups if rows
        ]

    def index(self, request, extra_context=None):
        from statistic.admin_views import dashboard

        return super().index(request, {'dashboard': dashboard(request), **(extra_context or {})})
