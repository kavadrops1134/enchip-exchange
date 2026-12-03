from django.contrib import admin

from .models import SecurityEvent, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("handle", "display_name", "is_active", "is_staff", "date_joined", "last_login")
    search_fields = ("collector_tag", "display_name")
    list_filter = ("is_active", "is_staff")
    readonly_fields = ("password", "date_joined", "last_login")
    exclude = ("user_permissions",)


@admin.register(SecurityEvent)
class SecurityEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "user", "ip_address")
    list_filter = ("kind",)
    search_fields = ("user__collector_tag", "ip_address")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
