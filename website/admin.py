from django.contrib import admin

from .models import Lobby


@admin.register(Lobby)
class LobbyAdmin(admin.ModelAdmin):
    list_display = ('code', 'created_at')
    search_fields = ('code',)
