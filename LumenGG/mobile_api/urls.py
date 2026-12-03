from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from . import views
from . import decks, party, simulator, tournaments
from deck import api as deck_api

app_name = 'mobile_api'
urlpatterns = [
    path('submitted-decks/<int:submission_id>', decks.submitted_deck),
    path('regulations', deck_api.regulations),
    path('deck-options', deck_api.options),
    path('deck-validation', deck_api.validation),
    path('tournaments', tournaments.index),
    path('tournaments/<int:tournament_id>', tournaments.detail),
    path('tournaments/<int:tournament_id>/matches/<int:match_id>/calculator', tournaments.calculator),
    path('tournaments/<int:tournament_id>/matches/<int:match_id>/report', tournaments.report),
    path('simulator/sessions', simulator.sessions),
    path('simulator/ai-decks', simulator.ai_decks),
    path('simulator/records', simulator.records),
    path('simulator/rooms', simulator.room_create),
    path('simulator/rooms/<str:code>/state', simulator.room_state),
    path('simulator/rooms/<str:code>/join', simulator.room_join),
    path('simulator/rooms/<str:code>/deck', simulator.room_deck),
    path('simulator/rooms/<str:code>/ready', simulator.room_ready),
    path('simulator/rooms/<str:code>/leave', simulator.room_leave),
    path('simulator/quick', simulator.quick),
    path('simulator/quick/status', simulator.quick_status),
    path('party/', party.create),
    path('party/<str:code>/join', party.join),
    path('party/<str:code>/state', party.state),
    path('party/<str:code>/action', party.action),
    path('party/<str:code>/test-seat', party.test_seat),
    path('auth/login', TokenObtainPairView.as_view(), name='login'),
    path('auth/refresh', TokenRefreshView.as_view(), name='refresh'),
    path('auth/signup', views.signup),
    path('auth/logout', views.logout),
    path('auth/account', views.account),
    path('catalog/manifest', views.manifest, name='manifest'),
    path('catalog/files/<str:version>', views.catalog_file),
    path('catalog/images/<str:filename>', views.catalog_image),
    path('sync', views.sync, name='sync'),
    path('decks', decks.deck_list, name='decks'),
    path('decks/<int:deck_id>', decks.deck_detail, name='deck_detail'),
    path('decks/<int:deck_id>/bookmark', decks.deck_bookmark, name='deck_bookmark'),
    path('calculators/', views.calculators),
    path('calculators/<str:view_token>/state', views.calculator_state),
    path('calculators/<str:view_token>/events', views.calculator_events),
    path('calculators/<str:view_token>/action', views.calculator_action),
]
