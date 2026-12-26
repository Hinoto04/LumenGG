from django.contrib import admin

from common.admin_base import LumenModelAdmin, LumenTabularInline
from .models import (
    Tournament,
    TournamentDeckSubmission,
    TournamentMatch,
    TournamentParticipant,
    TournamentRound,
)


class TournamentParticipantInline(LumenTabularInline):
    model = TournamentParticipant
    autocomplete_fields = ['user', 'deck']


class TournamentDeckSubmissionInline(LumenTabularInline):
    model = TournamentDeckSubmission
    autocomplete_fields = ['deck']


class TournamentRoundInline(LumenTabularInline):
    model = TournamentRound


class TournamentMatchInline(LumenTabularInline):
    model = TournamentMatch
    autocomplete_fields = ['player1', 'player2', 'winner']


@admin.register(Tournament)
class TournamentAdmin(LumenModelAdmin):
    list_display = [
        'name',
        'event_date',
        'format',
        'elimination_mode',
        'status',
        'visibility',
        'tags',
        'decklist_required_count',
        'swiss_round_count',
        'top_cut_count',
        'tiebreaker',
        'round_set_count',
        'organizer',
    ]
    list_filter = ['format', 'elimination_mode', 'status', 'visibility', 'tiebreaker']
    search_fields = ['name', 'organizer__username', 'tags']
    autocomplete_fields = ['organizer']
    inlines = [TournamentParticipantInline, TournamentRoundInline]

    def get_readonly_fields(self, request, obj=None):
        # 시작한 대회의 규정은 모델이 바꾸지 못하게 막는다(Tournament.save).
        return ('regulation_version',) if obj and obj.status != Tournament.STATUS_REGISTRATION else ()


@admin.register(TournamentRound)
class TournamentRoundAdmin(LumenModelAdmin):
    list_display = ['tournament', 'number', 'stage', 'status', 'started_at', 'duration_minutes', 'set_count']
    list_filter = ['stage', 'status']
    search_fields = ['tournament__name', 'number']
    autocomplete_fields = ['tournament']
    inlines = [TournamentMatchInline]


@admin.register(TournamentParticipant)
class TournamentParticipantAdmin(LumenModelAdmin):
    list_display = ['tournament', 'name', 'deck', 'dropped', 'joined_at']
    list_filter = ['dropped']
    search_fields = ['tournament__name', 'user__username', 'display_name', 'deck__name']
    autocomplete_fields = ['tournament', 'user', 'deck']
    inlines = [TournamentDeckSubmissionInline]


@admin.register(TournamentDeckSubmission)
class TournamentDeckSubmissionAdmin(LumenModelAdmin):
    list_display = ['participant', 'slot', 'deck', 'submitted_at']
    search_fields = ['participant__tournament__name', 'participant__user__username', 'participant__display_name', 'deck__name']
    autocomplete_fields = ['participant', 'deck']


@admin.register(TournamentMatch)
class TournamentMatchAdmin(LumenModelAdmin):
    list_display = ['round', 'table_label', 'bracket', 'table_no', 'player1', 'player2', 'winner', 'is_draw', 'status']
    list_filter = ['status', 'is_draw']
    autocomplete_fields = ['round', 'player1', 'player2', 'winner']
