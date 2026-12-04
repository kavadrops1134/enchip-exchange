import logging

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import stripe_gateway as gateway
from .catalog import BY_SKU, ITEMS, assert_purchasable
from .models import Order

log = logging.getLogger(__name__)

HANDLED_EVENTS = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "checkout.session.expired",
}


@never_cache
@login_required
def shop(request):
    ctx = {
        "nav": "shop",
        "items": ITEMS,
        "enabled": settings.KF_CARD_PAYMENTS_ENABLED,
        "orders": request.user.orders.all()[:20],
    }
    return render(request, "payments/shop.html", ctx)


@login_required
@require_POST
def checkout(request, sku):
    item = BY_SKU.get(sku)
    if item is None:
        raise Http404
    assert_purchasable(item.kind)
    if not settings.KF_CARD_PAYMENTS_ENABLED:
        messages.error(request, "Card payments aren't switched on yet.")
        return redirect("payments:shop")
    order = Order.objects.create(
        user=request.user,
        sku=item.sku,
        item_kind=item.kind,
        item_name=item.name,
        amount_cents=item.amount_cents,
        currency="usd",
    )
    done = request.build_absolute_uri(reverse("payments:order", args=[order.ref]))
    try:
        session = gateway.create_checkout(
            order,
            success_url=done + "?from=checkout",
            cancel_url=request.build_absolute_uri(reverse("payments:shop")) + "?canceled=1",
            customer_email=request.user.recovery_email,
        )
    except (stripe.StripeError, gateway.PaymentsDisabled):
        log.exception("Could not start Stripe Checkout for order %s", order.ref)
        order.status = Order.Status.FAILED
        order.save(update_fields=["status"])
        messages.error(request, "Card checkout couldn't start. Nothing was charged. Please try again.")
        return redirect("payments:shop")
    order.stripe_session_id = session.id
    order.save(update_fields=["stripe_session_id"])
    # 303 so the browser follows with a GET to Stripe's hosted checkout page.
    return HttpResponse(status=303, headers={"Location": session.url})


@never_cache
@login_required
def order_detail(request, ref):
    order = get_object_or_404(Order, ref=ref, user=request.user)
    # The webhook is the main signal. Checking Stripe here as well means the
    # page is right even if the webhook hasn't arrived yet.
    if order.status == Order.Status.PENDING and order.stripe_session_id and settings.KF_CARD_PAYMENTS_ENABLED:
        try:
            gateway.apply_session(gateway.retrieve_session(order.stripe_session_id))
            order.refresh_from_db()
        except (stripe.StripeError, gateway.PaymentsDisabled):
            log.warning("Could not refresh order %s from Stripe", order.ref, exc_info=True)
    return render(request, "payments/order.html", {"nav": "shop", "order": order})


@csrf_exempt
@require_POST
def stripe_webhook(request):
    try:
        event = gateway.parse_webhook(request.body, request.META.get("HTTP_STRIPE_SIGNATURE"))
    except gateway.PaymentsDisabled:
        return HttpResponse(status=503)
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponse(status=400)
    event = event.to_dict()
    if event.get("livemode"):
        log.error("Ignored a live-mode Stripe event %s; this app is test mode only.", event.get("id"))
        return HttpResponse(status=200)
    if event["type"] in HANDLED_EVENTS:
        gateway.apply_session(event["data"]["object"], event_type=event["type"])
    return HttpResponse(status=200)
