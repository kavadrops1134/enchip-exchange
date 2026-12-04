import json
import time
from types import SimpleNamespace
from unittest import mock

import stripe
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.tests.helpers import signed_in_user
from payments import catalog
from payments.models import Order

TEST_KEY = "sk_test_" + "x" * 24
WHSEC = "whsec_testsecret"
enabled = override_settings(KF_STRIPE_SECRET_KEY=TEST_KEY, KF_STRIPE_WEBHOOK_SECRET=WHSEC, KF_CARD_PAYMENTS_ENABLED=True)


def signed_payload(event, secret=WHSEC):
    payload = json.dumps(event)
    ts = int(time.time())
    sig = stripe.WebhookSignature._compute_signature(f"{ts}.{payload}", secret)
    return payload, f"t={ts},v1={sig}"


class CatalogRuleTests(TestCase):
    """Card money buys collectibles only. Game chips are never for sale."""

    def test_catalog_only_sells_collectibles(self):
        for item in catalog.ITEMS:
            self.assertIn(item.kind, catalog.PURCHASABLE_KINDS)
            self.assertNotIn("game", item.kind)

    def test_game_chips_are_not_purchasable(self):
        for kind in catalog.FORBIDDEN_KINDS:
            with self.assertRaises(catalog.NotForSale):
                catalog.assert_purchasable(kind)

    def test_database_refuses_game_chip_orders(self):
        user = signed_in_user(self.client)
        # The model's save() guard...
        with self.assertRaises(catalog.NotForSale):
            Order.objects.create(user=user, sku="X", item_kind="game_chip", item_name="Game chips", amount_cents=100)
        # ...and the database constraint underneath it.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.bulk_create([Order(user=user, sku="X", item_kind="game_chip", item_name="Game chips", amount_cents=100)])

    def test_database_refuses_live_mode_orders(self):
        user = signed_in_user(self.client)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(user=user, sku="RYL-25-DROP", item_kind="collectible_chip", item_name="x", amount_cents=100, livemode=True)


class LiveKeyRefusedTests(TestCase):
    def load_settings(self, **env):
        import importlib
        import os

        import config.settings as s

        with mock.patch.dict(os.environ, env):
            importlib.reload(s)
        importlib.reload(s)  # restore

    def test_live_secret_key_refuses_to_start(self):
        with self.assertRaises(ImproperlyConfigured):
            self.load_settings(KF_STRIPE_SECRET_KEY="sk_live_abc")

    def test_test_key_is_accepted(self):
        self.load_settings(KF_STRIPE_SECRET_KEY="sk_test_abc")


class ShopTests(TestCase):
    def setUp(self):
        self.user = signed_in_user(self.client)

    def test_shop_shows_test_mode_and_game_chip_rule(self):
        resp = self.client.get(reverse("payments:shop"))
        self.assertContains(resp, "TEST MODE")
        self.assertContains(resp, "4242 4242 4242 4242")
        self.assertContains(resp, "game chips are always free")
        self.assertContains(resp, "Card payments aren't switched on yet")

    @override_settings(KF_STRIPE_SECRET_KEY="", KF_CARD_PAYMENTS_ENABLED=False)
    def test_checkout_disabled_without_key(self):
        resp = self.client.post(reverse("payments:checkout", args=["RYL-25-DROP"]))
        self.assertRedirects(resp, reverse("payments:shop"))
        self.assertFalse(Order.objects.exists())

    @enabled
    def test_unknown_sku_404(self):
        self.assertEqual(self.client.post(reverse("payments:checkout", args=["GAME-CHIPS-1000"])).status_code, 404)

    @enabled
    def test_checkout_creates_order_and_redirects_to_stripe(self):
        fake = SimpleNamespace(id="cs_test_123", url="https://checkout.stripe.com/c/pay/cs_test_123")
        with mock.patch("payments.stripe_gateway.create_checkout", return_value=fake) as create:
            resp = self.client.post(reverse("payments:checkout", args=["BDM-100-DROP"]))
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp["Location"], fake.url)
        order = Order.objects.get()
        self.assertEqual(order.amount_cents, 9900)  # from the server catalog, not the browser
        self.assertEqual(order.item_kind, "collectible_chip")
        self.assertEqual(order.stripe_session_id, "cs_test_123")
        self.assertEqual(order.status, "pending")
        kwargs = create.call_args.kwargs
        self.assertTrue(kwargs["success_url"].endswith(f"/orders/{order.ref}/?from=checkout"))

    @enabled
    def test_stripe_params_are_test_mode_collectible_purchase(self):
        order = Order.objects.create(user=self.user, sku="RYL-25-DROP", item_kind="collectible_chip", item_name="Royal", amount_cents=2500)
        from payments import stripe_gateway

        with mock.patch("stripe.StripeClient") as Client:
            stripe_gateway.create_checkout(order, success_url="https://x/s", cancel_url="https://x/c")
        Client.assert_called_once_with(TEST_KEY)
        params = Client.return_value.v1.checkout.sessions.create.call_args.kwargs["params"]
        self.assertEqual(params["mode"], "payment")
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 2500)
        self.assertEqual(params["metadata"]["purpose"], "collectible_purchase")
        self.assertEqual(params["client_reference_id"], str(order.ref))

    @enabled
    def test_stripe_error_marks_order_failed(self):
        with mock.patch("payments.stripe_gateway.create_checkout", side_effect=stripe.APIConnectionError("down")):
            resp = self.client.post(reverse("payments:checkout", args=["GLD-5-DROP"]))
        self.assertRedirects(resp, reverse("payments:shop"))
        self.assertEqual(Order.objects.get().status, "failed")

    @enabled
    def test_order_page_syncs_from_stripe_and_is_private(self):
        order = Order.objects.create(user=self.user, sku="GLD-5-DROP", item_kind="collectible_chip", item_name="Gold", amount_cents=800, stripe_session_id="cs_test_9")
        session = {"id": "cs_test_9", "client_reference_id": str(order.ref), "payment_status": "paid", "amount_total": 800, "currency": "usd", "payment_intent": "pi_1", "livemode": False}
        with mock.patch("payments.stripe_gateway.retrieve_session", return_value=session):
            resp = self.client.get(reverse("payments:order", args=[order.ref]))
        self.assertContains(resp, "Paid (test mode)")
        self.client.logout()
        signed_in_user(self.client, tag="onyx.room", password="onyx-room-velvet-9")
        self.assertEqual(self.client.get(reverse("payments:order", args=[order.ref])).status_code, 404)


@enabled
class WebhookTests(TestCase):
    def setUp(self):
        self.user = signed_in_user(self.client)
        self.client.logout()  # Stripe calls the webhook without a session
        self.order = Order.objects.create(
            user=self.user, sku="RYL-25-DROP", item_kind="collectible_chip", item_name="Royal", amount_cents=2500, stripe_session_id="cs_test_1"
        )

    def event(self, type_="checkout.session.completed", livemode=False, **session):
        obj = {"id": "cs_test_1", "object": "checkout.session", "client_reference_id": str(self.order.ref), "payment_status": "paid",
               "amount_total": 2500, "currency": "usd", "payment_intent": "pi_123", "livemode": livemode}
        obj.update(session)
        return {"id": "evt_1", "object": "event", "type": type_, "livemode": livemode, "data": {"object": obj}}

    def send(self, event, secret=WHSEC):
        payload, header = signed_payload(event, secret)
        return self.client.post(reverse("payments:stripe_webhook"), payload, content_type="application/json", HTTP_STRIPE_SIGNATURE=header)

    def test_paid_event_marks_order_paid_and_is_idempotent(self):
        self.assertEqual(self.send(self.event()).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "paid")
        self.assertEqual(self.order.stripe_payment_intent, "pi_123")
        paid_at = self.order.paid_at
        self.send(self.event())
        self.send(self.event("checkout.session.expired"))
        self.order.refresh_from_db()
        self.assertEqual((self.order.status, self.order.paid_at), ("paid", paid_at))

    def test_bad_signature_rejected(self):
        self.assertEqual(self.send(self.event(), secret="whsec_wrong").status_code, 400)
        resp = self.client.post(reverse("payments:stripe_webhook"), "{}", content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    def test_amount_mismatch_is_not_paid(self):
        self.send(self.event(amount_total=1))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "failed")

    def test_live_mode_event_ignored(self):
        self.send(self.event(livemode=True))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    def test_expired_and_failed(self):
        self.send(self.event("checkout.session.expired", payment_status="unpaid"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "expired")

    def test_unpaid_completion_stays_pending(self):
        self.send(self.event(payment_status="unpaid"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    def test_session_id_must_match(self):
        self.send(self.event(id="cs_test_other"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    @override_settings(KF_STRIPE_WEBHOOK_SECRET="")
    def test_webhook_off_without_secret(self):
        self.assertEqual(self.send(self.event()).status_code, 503)
