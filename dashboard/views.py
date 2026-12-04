from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django_otp.plugins.otp_static.models import StaticDevice

from accounts.middleware import session_times

from . import demo


@never_cache
@login_required
def home(request):
    user = request.user
    portfolio = demo.build_portfolio(user)
    static = StaticDevice.objects.filter(user=user, confirmed=True).first()
    last_login_event = user.security_events.filter(kind="login").order_by("-created_at")[1:2].first()
    ctx = {
        "p": portfolio,
        "collections": demo.COLLECTIONS,
        "price_tabs": [(c, portfolio.price_series[c.key]) for c in demo.COLLECTIONS],
        "currency": demo.CURRENCY,
        "royalty_pct": demo.ROYALTY_PCT,
        "codes_left": static.token_set.count() if static else 0,
        "previous_login": last_login_event,
        "signed_in_at": session_times(request)[0],
        "nav": "dashboard",
        "wallets": list(user.wallets.filter(disconnected_at__isnull=True)),
        "recent_warnings": user.security_events.filter(kind__in=["login_failed", "otp_failed", "locked_out", "wallet_sig_failed"]).count(),
    }
    return render(request, "dashboard/home.html", ctx)
