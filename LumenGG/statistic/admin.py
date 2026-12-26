from django.contrib import admin
from common.admin_base import LumenModelAdmin
from .models import Championship, CSDeck

# Register your models here.
class CSAdmin(LumenModelAdmin):
    list_display = ('name', 'datetime')
    search_fields = ('name',)
    ordering = ('-datetime',)

class CSDeckAdmin(LumenModelAdmin):
    list_display = ('cs', 'place_num', 'deck__id', 'deck__name')
    search_fields = ('cs__name', 'deck__name')
    autocomplete_fields = ('deck', 'user_model')

admin.site.register(Championship, CSAdmin)
admin.site.register(CSDeck, CSDeckAdmin)