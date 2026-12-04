from django.contrib import admin

from .models import Order


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("ref", "user", "item_name", "amount_cents", "status", "created_at", "paid_at")
    list_filter = ("status", "item_kind")
    search_fields = ("ref", "user__collector_tag", "stripe_session_id")
    readonly_fields = [f.name for f in Order._meta.fields]
