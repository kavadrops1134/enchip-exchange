import os

from django.contrib import admin
from django.urls import include, path
from django_otp.admin import OTPAdminSite

# The Django admin is an internal tool, not the Phase 9 master control center.
# It requires a verified second factor, like every other signed-in page.
admin.site.__class__ = OTPAdminSite
admin.site.site_header = "King Flip internal admin"

ADMIN_PATH = os.environ.get("KF_ADMIN_PATH", "internal-admin/").strip("/") + "/"

urlpatterns = [
    path(ADMIN_PATH, admin.site.urls),
    path("", include("dashboard.urls")),
    path("", include("accounts.urls")),
    path("", include("wallets.urls")),
    path("", include("payments.urls")),
]
