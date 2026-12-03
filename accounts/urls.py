from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("login/verify/", views.verify, name="verify"),
    path("logout/", views.logout_view, name="logout"),
    path("security/", views.security, name="security"),
    path("security/2fa/setup/", views.setup_2fa, name="setup_2fa"),
    path("security/recovery-codes/", views.recovery_codes, name="recovery_codes"),
    path("security/recovery-codes/regenerate/", views.regenerate_codes, name="regenerate_codes"),
    path("security/password/", views.change_password, name="change_password"),
    path("security/recovery-email/", views.change_recovery_email, name="change_recovery_email"),
]
