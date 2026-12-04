from django.test import TestCase
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import User
from dashboard import demo


class DashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ivory.lane", "ivory-lane-gallery-5", display_name="Ivory")
        device = TOTPDevice.objects.create(user=self.user, name="app", confirmed=True)
        self.client.post(reverse("accounts:login"), {"collector_tag": "ivory.lane", "password": "ivory-lane-gallery-5"})
        code = f"{totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits):06d}"
        self.client.post(reverse("accounts:verify"), {"token": code})

    def test_dashboard_shows_real_account_and_labeled_demo_data(self):
        resp = self.client.get(reverse("dashboard:home"))
        self.assertContains(resp, "@ivory.lane")
        self.assertContains(resp, "demo portfolio")
        self.assertContains(resp, "Not a guaranteed value")
        self.assertContains(resp, "never stores private keys")
        self.assertContains(resp, 'class="chart"', count=6)  # 5 price tabs + activity
        self.assertEqual(resp["Cache-Control"].count("no-store"), 1)

    def test_failed_attempt_count_includes_wallet_signature_failures(self):
        from accounts.models import SecurityEvent

        SecurityEvent.objects.create(user=self.user, kind=SecurityEvent.Kind.WALLET_SIGNATURE_FAILED)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.context["recent_warnings"], 1)

    def test_root_redirects(self):
        self.assertRedirects(self.client.get("/"), reverse("dashboard:home"))

    def test_demo_portfolio_is_stable_per_user(self):
        a = demo.build_portfolio(self.user)
        b = demo.build_portfolio(self.user)
        self.assertEqual([c.chip_id for c in a.chips], [c.chip_id for c in b.chips])
        self.assertTrue(9 <= len(a.chips) <= 13)
        self.assertEqual(sum(v["used"] for v in a.vault_compartments), len(a.chips))
        for t in a.transactions:
            if t.kind == "Sale":
                self.assertAlmostEqual(t.royalty, round(t.amount * 0.10, 2))


class AnonymousTests(TestCase):
    def test_dashboard_requires_login(self):
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("accounts:login") + "?next=/dashboard/")
