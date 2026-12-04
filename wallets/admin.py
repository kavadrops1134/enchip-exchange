from django.contrib import admin

from .models import WalletLink


@admin.register(WalletLink)
class WalletLinkAdmin(admin.ModelAdmin):
    list_display = ("address", "user", "chain_id", "linked_at", "disconnected_at")
    list_filter = ("chain_id",)
    search_fields = ("address", "user__collector_tag")
    readonly_fields = ("user", "address", "chain_id", "linked_at", "verified_at")
