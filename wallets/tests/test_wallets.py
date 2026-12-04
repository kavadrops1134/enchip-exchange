import json
import threading
import time

from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from eth_account import Account
from eth_account.messages import encode_defunct

from accounts.middleware import AUTH_AT
from accounts.models import SecurityEvent
from accounts.tests.helpers import signed_in_user
from wallets import chains
from wallets.models import WalletLink
from wallets.views import CHALLENGE

SEPOLIA = 11155111


class WalletLinkTests(TestCase):
    def setUp(self):
        self.user = signed_in_user(self.client)
        self.acct = Account.create()  # throwaway test key, lives only in this test

    def post_json(self, name, body):
        return self.client.post(reverse(name), json.dumps(body), content_type="application/json")

    def challenge(self, address=None, chain_id=SEPOLIA):
        return self.post_json("wallets:challenge", {"address": self.acct.address if address is None else address, "chainId": chain_id})

    def sign(self, message, acct=None):
        signed = (acct or self.acct).sign_message(encode_defunct(text=message))
        return "0x" + signed.signature.hex().removeprefix("0x")

    def link(self, acct=None):
        acct = acct or self.acct
        msg = self.challenge(acct.address).json()["message"]
        return self.post_json("wallets:verify", {"signature": self.sign(msg, acct)})

    def test_page_requires_sign_in(self):
        self.client.logout()
        resp = self.client.get(reverse("wallets:index"))
        self.assertEqual(resp.status_code, 302)

    def test_page_explains_keys_are_never_stored_and_testnet_only(self):
        resp = self.client.get(reverse("wallets:index"))
        self.assertContains(resp, "Never</span><span class=\"grow muted\">Asks for or stores your private key or seed phrase", html=False)
        self.assertContains(resp, "Test networks only")
        self.assertContains(resp, "js/wallet.js")

    def test_challenge_is_eip4361_message_with_nonce(self):
        resp = self.challenge()
        self.assertEqual(resp.status_code, 200)
        msg = resp.json()["message"]
        self.assertTrue(msg.startswith("testserver wants you to sign in with your Ethereum account:\n" + self.acct.address))
        self.assertIn("Chain ID: 11155111", msg)
        self.assertIn("Nonce: ", msg)
        self.assertIn("Expiration Time: ", msg)
        self.assertIn("@ivory.lane", msg)
        self.assertIn("not a transaction", msg)

    def test_link_flow_stores_only_public_address(self):
        resp = self.link()
        self.assertEqual(resp.json(), {"ok": True, "redirect": reverse("wallets:index")})
        link = WalletLink.objects.get()
        self.assertEqual(link.user, self.user)
        self.assertEqual(link.address, self.acct.address.lower())
        self.assertEqual(link.chain_id, SEPOLIA)
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="wallet_linked").exists())
        page = self.client.get(reverse("wallets:index"))
        self.assertContains(page, self.acct.address)
        self.assertContains(self.client.get(reverse("dashboard:home")), "1 connected")
        # Nothing secret anywhere in the row.
        for field in WalletLink._meta.fields:
            self.assertNotIn(self.acct.key.hex().removeprefix("0x"), str(getattr(link, field.attname)))

    def test_rejects_main_networks_and_unknown_chains(self):
        for chain_id in [1, 8453, 137, 42161, 999999, "abc", None]:
            resp = self.challenge(chain_id=chain_id)
            self.assertEqual(resp.status_code, 400, chain_id)
            self.assertIn("test network", resp.json()["error"])
        self.assertFalse(set(chains.TESTNETS) & chains.KNOWN_MAINNETS)

    def test_base_sepolia_is_allowed(self):
        self.assertEqual(self.challenge(chain_id=84532).status_code, 200)

    def test_rejects_bad_address(self):
        for bad in ["", "0x123", "not-an-address", "0x" + "g" * 40]:
            self.assertEqual(self.challenge(address=bad).status_code, 400, bad)

    def test_signature_from_a_different_key_is_rejected(self):
        msg = self.challenge().json()["message"]
        other = Account.create()
        resp = self.post_json("wallets:verify", {"signature": self.sign(msg, other)})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(WalletLink.objects.exists())
        self.assertTrue(SecurityEvent.objects.filter(kind="wallet_sig_failed").exists())

    def test_signature_over_a_different_message_is_rejected(self):
        self.challenge()
        resp = self.post_json("wallets:verify", {"signature": self.sign("some other text")})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(WalletLink.objects.exists())

    def test_challenge_is_single_use(self):
        msg = self.challenge().json()["message"]
        sig = self.sign(msg)
        self.assertEqual(self.post_json("wallets:verify", {"signature": sig}).status_code, 200)
        again = self.post_json("wallets:verify", {"signature": sig})
        self.assertEqual(again.status_code, 400)
        self.assertIn("No signature request", again.json()["error"])

    def test_expired_challenge_is_rejected(self):
        msg = self.challenge().json()["message"]
        session = self.client.session
        pending = session[CHALLENGE]
        pending["expires"] = time.time() - 1
        session[CHALLENGE] = pending
        session.save()
        resp = self.post_json("wallets:verify", {"signature": self.sign(msg)})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("expired", resp.json()["error"])

    def test_malformed_signature_and_body(self):
        self.challenge()
        self.assertEqual(self.post_json("wallets:verify", {"signature": "0xdead"}).status_code, 400)
        resp = self.client.post(reverse("wallets:verify"), "not json", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_wallet_cannot_be_claimed_by_two_accounts(self):
        self.link()
        self.client.logout()
        signed_in_user(self.client, tag="onyx.room", password="onyx-room-velvet-9")
        resp = self.link()
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(WalletLink.objects.count(), 1)

    def test_disconnect_then_relink(self):
        self.link()
        link = WalletLink.objects.get()
        resp = self.client.post(reverse("wallets:disconnect", args=[link.pk]))
        self.assertRedirects(resp, reverse("wallets:index"))
        link.refresh_from_db()
        self.assertIsNotNone(link.disconnected_at)
        self.assertTrue(SecurityEvent.objects.filter(kind="wallet_unlinked").exists())
        self.assertContains(self.client.get(reverse("wallets:index")), "No wallet linked yet")
        self.assertEqual(self.link().status_code, 200)
        self.assertEqual(WalletLink.objects.filter(disconnected_at__isnull=True).count(), 1)

    def test_cannot_disconnect_someone_elses_wallet(self):
        self.link()
        link = WalletLink.objects.get()
        self.client.logout()
        signed_in_user(self.client, tag="onyx.room", password="onyx-room-velvet-9")
        self.assertEqual(self.client.post(reverse("wallets:disconnect", args=[link.pk])).status_code, 404)

    def test_wallet_limit(self):
        with self.settings(KF_WALLET_MAX_PER_USER=2):
            self.link(Account.create())
            self.link(Account.create())
            resp = self.challenge(Account.create().address)
            self.assertEqual(resp.status_code, 400)

    def test_endpoints_require_post_and_csrf(self):
        self.assertEqual(self.client.get(reverse("wallets:challenge")).status_code, 405)
        from django.test import Client

        strict = Client(enforce_csrf_checks=True)
        signed_in_user(strict, tag="csrf.check", password="csrf-check-velvet-9")
        resp = strict.post(reverse("wallets:challenge"), json.dumps({"address": self.acct.address, "chainId": SEPOLIA}), content_type="application/json")
        self.assertEqual(resp.status_code, 403)


class ConcurrentLimitTests(TransactionTestCase):
    """Two devices finishing a link at the same moment must not exceed the limit."""

    def test_parallel_verifies_respect_the_limit(self):
        from django.db import connection

        user = signed_in_user(self.client)
        second = Client()
        second.force_login(user)
        # Mark the second session as 2FA-verified, like a real second device.
        from django_otp.plugins.otp_totp.models import TOTPDevice

        session = second.session
        session["otp_device_id"] = TOTPDevice.objects.get(user=user).persistent_id
        session[AUTH_AT] = time.time()
        session.save()

        a, b = Account.create(), Account.create()
        sigs = []
        for client, acct in [(self.client, a), (second, b)]:
            msg = client.post(reverse("wallets:challenge"), json.dumps({"address": acct.address, "chainId": SEPOLIA}), content_type="application/json").json()["message"]
            sigs.append((client, "0x" + acct.sign_message(encode_defunct(text=msg)).signature.hex().removeprefix("0x")))

        barrier = threading.Barrier(2)
        results = []

        def run(client, sig):
            barrier.wait()
            try:
                results.append(client.post(reverse("wallets:verify"), json.dumps({"signature": sig}), content_type="application/json").status_code)
            finally:
                connection.close()

        with self.settings(KF_WALLET_MAX_PER_USER=1):
            threads = [threading.Thread(target=run, args=s) for s in sigs]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(sorted(results), [200, 400])
        self.assertEqual(WalletLink.objects.filter(user=user, disconnected_at__isnull=True).count(), 1)
