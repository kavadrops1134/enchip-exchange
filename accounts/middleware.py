import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse

from . import audit
from .models import SecurityEvent

AUTH_AT = "kf_auth_at"
LAST_SEEN = "kf_last_seen"


def session_times(request):
    """(signed in at, hard session end) as aware datetimes, or (None, None)."""
    auth_at = request.session.get(AUTH_AT)
    if not auth_at:
        return None, None
    start = datetime.fromtimestamp(auth_at, tz=dt_timezone.utc)
    return start, start + timedelta(hours=settings.KF_SESSION_MAX_HOURS)


class SessionExpiryMiddleware:
    """Ends signed-in sessions after an idle period or a maximum lifetime.

    The idle limit is also enforced by SESSION_COOKIE_AGE; checking it here as
    well means an expired session is closed server-side and logged, and the
    collector sees why they were signed out.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = time.time()
            session = request.session
            auth_at = session.get(AUTH_AT)
            last_seen = session.get(LAST_SEEN, now)
            idle_limit = settings.KF_SESSION_IDLE_MINUTES * 60
            max_age = settings.KF_SESSION_MAX_HOURS * 3600
            reason = None
            if auth_at is None or now - auth_at > max_age:
                reason = "maximum session length"
            elif now - last_seen > idle_limit:
                reason = "inactivity"
            if reason:
                user = request.user
                logout(request)
                audit.record(request, SecurityEvent.Kind.SESSION_EXPIRED, user=user, detail=reason)
                messages.info(request, f"Your session ended after {reason}. Please sign in again.")
                return redirect(settings.LOGIN_URL)
            session[LAST_SEEN] = now
        return self.get_response(request)


class RequireTwoFactorMiddleware:
    """Every signed-in session must be verified with a second factor.

    A collector who has not finished authenticator setup can only reach the
    setup page and sign-out until they do.
    """

    ALLOWED_URL_NAMES = {"accounts:setup_2fa", "accounts:logout"}

    def __init__(self, get_response):
        self.get_response = get_response
        self._allowed = None

    def allowed_paths(self):
        if self._allowed is None:
            self._allowed = {reverse(name) for name in self.ALLOWED_URL_NAMES}
        return self._allowed

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not user.is_verified():
            path = request.path
            static_prefix = "/" + settings.STATIC_URL.lstrip("/")
            if not (path in self.allowed_paths() or path.startswith(static_prefix)):
                from django_otp.plugins.otp_totp.models import TOTPDevice

                if TOTPDevice.objects.filter(user=user, confirmed=True).exists():
                    # Has 2FA but this session skipped it: not allowed.
                    logout(request)
                    return redirect(settings.LOGIN_URL)
                return redirect("accounts:setup_2fa")
        return self.get_response(request)


class ContentSecurityPolicyMiddleware:
    """Strict CSP: no inline or third-party scripts. Fonts come from Google Fonts."""

    POLICY = "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com",
            "img-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            # Card checkout posts to this site, which redirects to Stripe's
            # hosted page; browsers check that redirect against form-action.
            "form-action 'self' https://checkout.stripe.com",
            "frame-ancestors 'none'",
        ]
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", self.POLICY)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        return response
