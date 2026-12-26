from django.contrib import admin
from common.admin_base import LumenModelAdmin
from .models import Deck, CardInDeck, ReserveCardInDeck, Regulation, RegulationVersion

class DeckAdmin(LumenModelAdmin):
    list_display = ('id', 'name', 'character', 'version', 'visibility', 'author')
    list_filter = ('character', 'version', 'visibility')
    search_fields = ('name', 'character__name', 'version', 'keyword', 'author__username')
    ordering = ('-created',)
    exclude = ('private',)

class CardInDeckAdmin(LumenModelAdmin):
    list_display = ('deck', 'card', 'count')
    search_fields = ('deck__name', 'card__name')

class ReserveCardInDeckAdmin(LumenModelAdmin):
    list_display = ('deck', 'card', 'count')
    search_fields = ('deck__name', 'card__name')

class RegulationAdmin(LumenModelAdmin):
    list_display = ('name', 'owner', 'created_at')
    search_fields = ('name',)

# Register your models here.
admin.site.register(Deck, DeckAdmin)
admin.site.register(CardInDeck, CardInDeckAdmin)
admin.site.register(ReserveCardInDeck, ReserveCardInDeckAdmin)
admin.site.register(Regulation, RegulationAdmin)


@admin.register(RegulationVersion)
class RegulationVersionAdmin(LumenModelAdmin):
    list_display = ('regulation', 'version', 'published_at')
    search_fields = ('regulation__name', 'version')

    def get_readonly_fields(self, request, obj=None):
        return ('regulation', 'version', 'rules', 'effective_date', 'source', 'published_at') if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False
