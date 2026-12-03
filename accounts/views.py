import time
from base64 import b32encode

import segno
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import login as otp_login
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from . import audit
from .forms import LoginForm, PasswordChangeForm, RecoveryEmailForm, RegistrationForm, TokenForm, VerifyForm
from .middleware import AUTH_AT, LAST_SEEN, session_times
from .models import SecurityEvent, User

PENDING = "kf_pending_2fa"
NEW_CODES = "kf_new_recovery_codes"
NEXT = "kf_next"
RECOVERY_CODE_COUNT = 10
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


def _safe_next(request, value):
    if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return value
    return reverse(settings.LOGIN_REDIRECT_URL)


def _start_session(request, user, device):
    """Full sign-in: password and second factor both passed."""
    auth_login(request, user, backend=MODEL_BACKEND)  # rotates the session key
    otp_login(request, device)
    now = time.time()
    request.session[AUTH_AT] = now
    request.session[LAST_SEEN] = now


def _issue_recovery_codes(user):
    device, _ = StaticDevice.objects.get_or_create(user=user, name="Recovery codes", defaults={"confirmed": True})
    device.token_set.all().delete()
    codes = [StaticToken.random_token() for _ in range(RECOVERY_CODE_COUNT)]
    StaticToken.objects.bulk_create([StaticToken(device=device, token=c) for c in codes])
    return [f"{c[:4]}-{c[4:]}" for c in codes]


def _qr_svg(uri):
    return segno.make(uri, error="m").svg_inline(scale=4, border=2, dark="#111015", light="#f4efe2")


# ---------------------------------------------------------------- Registration


@never_cache
@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            audit.record(request, SecurityEvent.Kind.REGISTERED, user=user)
        # Signed in but not verified: the middleware holds the session on the
        # 2FA setup page until an authenticator is confirmed.
        auth_login(request, user, backend=MODEL_BACKEND)
        request.session[AUTH_AT] = request.session[LAST_SEEN] = time.time()
        return redirect("accounts:setup_2fa")
    return render(request, "accounts/register.html", {"form": form, "step": 1})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def setup_2fa(request):
    user = request.user
    if TOTPDevice.objects.filter(user=user, confirmed=True).exists():
        return redirect("accounts:security")

    device = TOTPDevice.objects.filter(user=user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=False)

    form = TokenForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if device.verify_token(form.cleaned_data["token"]):
            with transaction.atomic():
                device.confirmed = True
                device.save(update_fields=["confirmed"])
                codes = _issue_recovery_codes(user)
                audit.record(request, SecurityEvent.Kind.TWOFA_ENABLED, user=user)
            otp_login(request, device)
            request.session[NEW_CODES] = {"codes": codes, "setup": True}
            return redirect("accounts:recovery_codes")
        form.add_error("token", "That code did not match. Check your device clock and try the newest code.")

    secret = b32encode(device.bin_key).decode().rstrip("=")
    return render(
        request,
        "accounts/setup_2fa.html",
        {
            "form": form,
            "qr_svg": _qr_svg(device.config_url),
            "secret_groups": [secret[i : i + 4] for i in range(0, len(secret), 4)],
            "step": 2,
        },
    )


@never_cache
@login_required
def recovery_codes(request):
    new = request.session.pop(NEW_CODES, None)
    if not new:
        return redirect("accounts:security")
    return render(request, "accounts/recovery_codes.html", {"codes": new["codes"], "setup": new["setup"], "step": 3})


# ---------------------------------------------------------------- Sign in / out


@never_cache
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)
    form = LoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.user
        totp = TOTPDevice.objects.filter(user=user, confirmed=True).first()
        if totp is None:
            # Registered but never finished 2FA setup: sign in, then the
            # middleware sends them straight to setup.
            auth_login(request, user, backend=MODEL_BACKEND)
            request.session[AUTH_AT] = request.session[LAST_SEEN] = time.time()
            return redirect("accounts:setup_2fa")
        request.session.cycle_key()
        request.session[PENDING] = {"uid": user.pk, "at": time.time()}
        request.session[NEXT] = _safe_next(request, request.GET.get("next"))
        audit.record(request, SecurityEvent.Kind.PASSWORD_OK, user=user)
        return redirect("accounts:verify")
    return render(request, "accounts/login.html", {"form": form})


def _pending_user(request):
    pending = request.session.get(PENDING)
    if not pending:
        return None
    if time.time() - pending.get("at", 0) > settings.KF_PENDING_2FA_SECONDS:
        request.session.pop(PENDING, None)
        return None
    return User.objects.filter(pk=pending.get("uid"), is_active=True).first()


@never_cache
@sensitive_post_parameters("token")
@require_http_methods(["GET", "POST"])
def verify(request):
    user = _pending_user(request)
    if user is None:
        messages.info(request, "Please sign in again.")
        return redirect("accounts:login")

    form = VerifyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        token = form.cleaned_data["token"]
        device = None
        totp = TOTPDevice.objects.filter(user=user, confirmed=True).first()
        if token.isdigit() and len(token) == 6:
            if totp and totp.verify_is_allowed()[0] and totp.verify_token(token):
                device = totp
        else:
            static = StaticDevice.objects.filter(user=user, confirmed=True).first()
            if static and static.verify_is_allowed()[0] and static.verify_token(token):
                device = static
                audit.record(request, SecurityEvent.Kind.RECOVERY_USED, user=user, detail=f"{static.token_set.count()} codes left")

        if device is not None:
            next_url = request.session.pop(NEXT, None)
            request.session.pop(PENDING, None)
            _start_session(request, user, device)
            audit.record(request, SecurityEvent.Kind.LOGIN, user=user)
            return redirect(next_url or settings.LOGIN_REDIRECT_URL)

        audit.record(request, SecurityEvent.Kind.OTP_FAILED, user=user)
        if totp and totp.throttling_failure_count >= 3:
            form.add_error("token", "Too many wrong codes. Wait a little before trying again; each miss adds a longer pause.")
        else:
            form.add_error("token", "That code did not work. Use the newest code, or a recovery code.")
    return render(request, "accounts/verify.html", {"form": form, "tag": user.handle})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit.record(request, SecurityEvent.Kind.LOGOUT)
    auth_logout(request)
    messages.info(request, "You are signed out.")
    return redirect("accounts:login")


# ---------------------------------------------------------------- Account security


def _security_context(request, **overrides):
    user = request.user
    static = StaticDevice.objects.filter(user=user, confirmed=True).first()
    signed_in_at, session_ends_at = session_times(request)
    ctx = {
        "totp": TOTPDevice.objects.filter(user=user, confirmed=True).first(),
        "codes_left": static.token_set.count() if static else 0,
        "events": user.security_events.all()[:15],
        "password_form": PasswordChangeForm(user),
        "email_form": RecoveryEmailForm(instance=user),
        "regen_form": TokenForm(),
        "signed_in_at": signed_in_at,
        "session_ends_at": session_ends_at,
        "nav": "security",
    }
    ctx.update(overrides)
    return ctx


@never_cache
@login_required
def security(request):
    return render(request, "accounts/security.html", _security_context(request))


@login_required
@sensitive_post_parameters()
@require_POST
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST)
    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # keeps this session; ends all others
        audit.record(request, SecurityEvent.Kind.PASSWORD_CHANGED, user=user)
        messages.success(request, "Password changed. Other signed-in sessions have been signed out.")
        return redirect("accounts:security")
    return _security_with(request, password_form=form)


@login_required
@require_POST
def change_recovery_email(request):
    form = RecoveryEmailForm(request.POST, instance=request.user)
    if form.is_valid():
        form.save()
        audit.record(request, SecurityEvent.Kind.RECOVERY_EMAIL_CHANGED)
        messages.success(request, "Recovery email updated.")
        return redirect("accounts:security")
    return _security_with(request, email_form=form)


@login_required
@sensitive_post_parameters("token")
@require_POST
def regenerate_codes(request):
    form = TokenForm(request.POST)
    totp = TOTPDevice.objects.filter(user=request.user, confirmed=True).first()
    if form.is_valid() and totp and totp.verify_is_allowed()[0] and totp.verify_token(form.cleaned_data["token"]):
        request.session[NEW_CODES] = {"codes": _issue_recovery_codes(request.user), "setup": False}
        audit.record(request, SecurityEvent.Kind.RECOVERY_REGENERATED)
        return redirect("accounts:recovery_codes")
    if form.is_valid():
        audit.record(request, SecurityEvent.Kind.OTP_FAILED, detail="recovery code regeneration")
        form.add_error("token", "That code did not match.")
    return _security_with(request, regen_form=form)


def _security_with(request, **overrides):
    """Re-render the security page with a bound form so errors show in place."""
    return render(request, "accounts/security.html", _security_context(request, **overrides), status=400)
