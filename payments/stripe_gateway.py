"""The only module that talks to Stripe.

Uses Stripe Checkout (Stripe's hosted payment page), so card numbers are typed
on Stripe's site and never touch King Flip's servers or pages.
"""

import stripe
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Order


class PaymentsDisabled(RuntimeError):
    pass


def client():
    key = settings.KF_STRIPE_SECRET_KEY
    if not key:
        raise PaymentsDisabled("Card payments are not configured.")
    if not key.startswith(("sk_test_", "rk_test_")):  # settings already refuses this; belt and braces
        raise PaymentsDisabled("Only Stripe test keys are allowed.")
    return stripe.StripeClient(key)


def create_checkout(order, *, success_url, cancel_url, customer_email=""):
    params = {
        "mode": "payment",
        "client_reference_id": str(order.ref),
        "line_items": [
            {
                "quantity": 1,
                "price_data": {
                    "currency": order.currency,
                    "unit_amount": order.amount_cents,
                    "product_data": {"name": order.item_name, "metadata": {"sku": order.sku, "item_kind": order.item_kind}},
                },
            }
        ],
        "metadata": {"order_ref": str(order.ref), "item_kind": order.item_kind, "purpose": "collectible_purchase"},
        "payment_intent_data": {"metadata": {"order_ref": str(order.ref), "item_kind": order.item_kind}},
        "success_url": success_url,
        "cancel_url": cancel_url,
    }
    if customer_email:
        params["customer_email"] = customer_email
    return client().v1.checkout.sessions.create(params=params, options={"idempotency_key": f"order-{order.ref}"})


def retrieve_session(session_id):
    return client().v1.checkout.sessions.retrieve(session_id)


def parse_webhook(payload, sig_header):
    secret = settings.KF_STRIPE_WEBHOOK_SECRET
    if not secret:
        raise PaymentsDisabled("Webhook secret is not configured.")
    # Signature check only; no API key is needed to verify an event.
    return stripe.Webhook.construct_event(payload, sig_header, secret)


def _get(obj, key, default=None):
    try:
        value = obj[key]
    except (KeyError, TypeError):
        return default
    return default if value is None else value


def apply_session(session, *, event_type="checkout.session.completed"):
    """Update the matching order from a Stripe Checkout Session. Idempotent.

    Returns the order, or None if the session doesn't belong to one of ours.
    """
    if _get(session, "livemode", False):
        return None  # never act on live-mode data
    ref = _get(session, "client_reference_id") or _get(_get(session, "metadata", {}), "order_ref")
    if not ref:
        return None
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(ref=ref).first()
        if order is None or (order.stripe_session_id and order.stripe_session_id != _get(session, "id")):
            return None
        if order.status == Order.Status.PAID:
            return order  # already done; replays change nothing
        if event_type == "checkout.session.expired":
            order.status = Order.Status.EXPIRED
        elif event_type == "checkout.session.async_payment_failed":
            order.status = Order.Status.FAILED
        elif _get(session, "payment_status") == "paid":
            amount_ok = _get(session, "amount_total") == order.amount_cents
            currency_ok = str(_get(session, "currency", "")).lower() == order.currency
            if amount_ok and currency_ok:
                order.status = Order.Status.PAID
                order.paid_at = timezone.now()
                order.stripe_payment_intent = str(_get(session, "payment_intent", ""))[:255]
            else:
                order.status = Order.Status.FAILED
        else:
            return order  # still processing (for example a delayed payment method)
        order.save(update_fields=["status", "paid_at", "stripe_payment_intent"])
    return order
