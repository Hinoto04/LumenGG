from django.contrib import admin
from django.db.models import Prefetch
from card.models import Card
from common.admin_base import LumenModelAdmin
from .models import Deck, CardInDeck, ReserveCardInDeck, Regulation, RegulationVersion

class DeckAdmin(LumenModelAdmin):
    list_display = ('id', 'name', 'character', 'version', 'visibility', 'author')
    list_filter = ('character', 'version', 'visibility')
    search_fields = ('name', 'character__name', 'version', 'keyword', 'author__username')
    ordering = ('-created',)
    exclude = ('private',)

class CardInDeckAdmin(LumenModelAdmin):
    """덱에 든 카드와 교체 카드. 줄이 수만 개라 덱·카드와 한꺼번에 묶어 읽으면 DB가 전부 정렬한다(라이브에서 5초).

    보여 줄 줄을 먼저 고르고, 그 줄의 덱과 카드에서 이름에 쓰는 칸만 따로 읽는다.
    """

    list_display = ('deck', 'card', 'count')
    list_select_related = ()  # 비워 두면(False) Django가 연결된 표를 모두 묶는다.
    search_fields = ('deck__name', 'card__name')

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(
            Prefetch('deck', Deck.objects.select_related('author').only('name', 'author__username')),
            Prefetch('card', Card.objects.only('name', 'code')),
        )

class RegulationAdmin(LumenModelAdmin):
    list_display = ('name', 'owner', 'created_at')
    search_fields = ('name',)

# Register your models here.
admin.site.register(Deck, DeckAdmin)
admin.site.register(CardInDeck, CardInDeckAdmin)
admin.site.register(ReserveCardInDeck, CardInDeckAdmin)
admin.site.register(Regulation, RegulationAdmin)


@admin.register(RegulationVersion)
class RegulationVersionAdmin(LumenModelAdmin):
    list_display = ('regulation', 'version', 'published_at')
    search_fields = ('regulation__name', 'version')

    def get_readonly_fields(self, request, obj=None):
        return ('regulation', 'version', 'rules', 'effective_date', 'source', 'published_at') if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False
