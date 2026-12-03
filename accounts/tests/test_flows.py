import time
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.middleware import AUTH_AT, LAST_SEEN
from accounts.models import SecurityEvent, User

PASSWORD = "velvet-hour-crown-27"


def current_code(device, offset=0):
    return f"{totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits, drift=device.drift + offset):06d}"


# django-otp pauses verification after each wrong code (1 s, 2 s, 4 s...).
# Tests that send a wrong code then a right one turn the pause off.
no_throttle = override_settings(OTP_TOTP_THROTTLE_FACTOR=0)


@no_throttle
class RegistrationTests(TestCase):
    def register(self, **overrides):
        data = {
            "collector_tag": "@Royal.Flush",
            "display_name": "Josh  K",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "recovery_email": "",
        }
        data.update(overrides)
        return self.client.post(reverse("accounts:register"), data)

    def test_register_creates_user_and_requires_2fa_setup(self):
        resp = self.register()
        self.assertRedirects(resp, reverse("accounts:setup_2fa"))
        user = User.objects.get()
        self.assertEqual(user.collector_tag, "royal.flush")
        self.assertEqual(user.handle, "@royal.flush")
        self.assertEqual(user.display_name, "Josh K")
        self.assertTrue(user.password.startswith("argon2"))
        self.assertTrue(SecurityEvent.objects.filter(user=user, kind="registered").exists())
        # Dashboard is blocked until 2FA is set up.
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("accounts:setup_2fa"))

    def test_tag_is_unique_case_insensitively(self):
        User.objects.create_user("royal.flush", PASSWORD, display_name="A")
        resp = self.register(collector_tag="ROYAL.FLUSH")
        self.assertContains(resp, "That collector tag is taken.")
        self.assertEqual(User.objects.count(), 1)

    def test_rejects_bad_tags(self):
        for tag in ["ab", "admin", "-dash", "has space", "a..b", "x" * 30]:
            resp = self.register(collector_tag=tag)
            self.assertEqual(resp.status_code, 200, tag)
        self.assertEqual(User.objects.count(), 0)

    def test_password_rules(self):
        self.assertContains(self.register(password1="short", password2="short"), "too short")
        self.assertContains(self.register(password1="password1234", password2="password1234"), "too common")
        self.assertContains(self.register(password2=PASSWORD + "x"), "do not match")
        self.assertEqual(User.objects.count(), 0)

    def test_full_setup_flow_issues_recovery_codes(self):
        self.register()
        resp = self.client.get(reverse("accounts:setup_2fa"))
        self.assertContains(resp, "<svg")
        device = TOTPDevice.objects.get()
        self.assertFalse(device.confirmed)

        bad = self.client.post(reverse("accounts:setup_2fa"), {"token": "000000" if current_code(device) != "000000" else "111111"})
        self.assertContains(bad, "did not match")

        resp = self.client.post(reverse("accounts:setup_2fa"), {"token": current_code(device)})
        self.assertRedirects(resp, reverse("accounts:recovery_codes"), fetch_redirect_response=False)
        device.refresh_from_db()
        self.assertTrue(device.confirmed)

        page = self.client.get(reverse("accounts:recovery_codes"))
        self.assertEqual(len(page.context["codes"]), 10)
        self.assertEqual(StaticDevice.objects.get().token_set.count(), 10)
        # Shown once only.
        self.assertRedirects(self.client.get(reverse("accounts:recovery_codes")), reverse("accounts:security"))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("onyx.room", PASSWORD, display_name="Onyx")
        self.device = TOTPDevice.objects.create(user=self.user, name="app", confirmed=True)
        self.static = StaticDevice.objects.create(user=self.user, name="Recovery codes", confirmed=True)
        self.static.token_set.create(token="abcdefgh")

    def password_step(self, tag="@Onyx.Room", password=PASSWORD):
        return self.client.post(reverse("accounts:login"), {"collector_tag": tag, "password": password})

    def test_password_alone_does_not_sign_in(self):
        resp = self.password_step()
        self.assertRedirects(resp, reverse("accounts:verify"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("accounts:login") + "?next=/dashboard/")

    def test_totp_completes_sign_in(self):
        self.password_step()
        resp = self.client.post(reverse("accounts:verify"), {"token": current_code(self.device)})
        self.assertRedirects(resp, reverse("dashboard:home"))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="login").exists())

    def test_totp_code_cannot_be_replayed(self):
        code = current_code(self.device)
        self.password_step()
        self.client.post(reverse("accounts:verify"), {"token": code})
        self.client.post(reverse("accounts:logout"))
        self.password_step()
        resp = self.client.post(reverse("accounts:verify"), {"token": code})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_code_is_rejected_and_logged(self):
        self.password_step()
        code = current_code(self.device)
        wrong = "123456" if code != "123456" else "654321"
        resp = self.client.post(reverse("accounts:verify"), {"token": wrong})
        self.assertContains(resp, "did not work")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="otp_failed").exists())

    def test_recovery_code_works_once(self):
        self.password_step()
        resp = self.client.post(reverse("accounts:verify"), {"token": "ABCD-EFGH"})
        self.assertRedirects(resp, reverse("dashboard:home"))
        self.assertEqual(self.static.token_set.count(), 0)
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="recovery_used").exists())
        self.client.post(reverse("accounts:logout"))
        self.password_step()
        resp = self.client.post(reverse("accounts:verify"), {"token": "abcd-efgh"})
        self.assertEqual(resp.status_code, 200)

    def test_wrong_password_same_message_as_unknown_tag(self):
        a = self.password_step(password="wrong-password-1")
        b = self.password_step(tag="nobody.here")
        self.assertContains(a, "do not match an account")
        self.assertContains(b, "do not match an account")
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="login_failed").exists())

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.password_step(password="wrong-password-1")
        resp = self.password_step()  # right password, but locked
        self.assertEqual(resp.status_code, 429)
        self.assertNotIn("kf_pending_2fa", self.client.session)

    def test_throttle_blocks_right_code_straight_after_wrong_one(self):
        self.password_step()
        code = current_code(self.device)
        self.client.post(reverse("accounts:verify"), {"token": "123456" if code != "123456" else "654321"})
        resp = self.client.post(reverse("accounts:verify"), {"token": code})
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_suspended_account_cannot_sign_in(self):
        self.user.is_active = False
        self.user.save()
        self.assertContains(self.password_step(), "suspended")

    def test_pending_2fa_step_expires(self):
        self.password_step()
        session = self.client.session
        session["kf_pending_2fa"]["at"] = time.time() - settings.KF_PENDING_2FA_SECONDS - 1
        session.save()
        resp = self.client.post(reverse("accounts:verify"), {"token": current_code(self.device)})
        self.assertRedirects(resp, reverse("accounts:login"))

    def test_open_redirect_is_blocked(self):
        self.client.post(reverse("accounts:login") + "?next=https://evil.example/", {"collector_tag": "onyx.room", "password": PASSWORD})
        resp = self.client.post(reverse("accounts:verify"), {"token": current_code(self.device)})
        self.assertRedirects(resp, reverse("dashboard:home"))

    def test_logout_requires_post(self):
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)


class SessionExpiryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sable.j", PASSWORD, display_name="Sable")
        self.device = TOTPDevice.objects.create(user=self.user, name="app", confirmed=True)
        self.client.post(reverse("accounts:login"), {"collector_tag": "sable.j", "password": PASSWORD})
        self.client.post(reverse("accounts:verify"), {"token": current_code(self.device)})
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    def age_session(self, key, seconds):
        session = self.client.session
        session[key] = time.time() - seconds
        session.save()

    def test_idle_timeout(self):
        self.age_session(LAST_SEEN, settings.KF_SESSION_IDLE_MINUTES * 60 + 5)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(resp, reverse("accounts:login"))
        self.assertTrue(SecurityEvent.objects.filter(user=self.user, kind="session_expired", detail="inactivity").exists())

    def test_absolute_timeout(self):
        self.age_session(AUTH_AT, settings.KF_SESSION_MAX_HOURS * 3600 + 5)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(resp, reverse("accounts:login"))

    def test_session_cookie_settings(self):
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertEqual(settings.SESSION_COOKIE_AGE, settings.KF_SESSION_IDLE_MINUTES * 60)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)


@no_throttle
class SecurityPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("atlas.vault", PASSWORD, display_name="Atlas")
        self.device = TOTPDevice.objects.create(user=self.user, name="app", confirmed=True)
        self.client.post(reverse("accounts:login"), {"collector_tag": "atlas.vault", "password": PASSWORD})
        self.client.post(reverse("accounts:verify"), {"token": current_code(self.device)})

    def test_page_renders_with_csp(self):
        resp = self.client.get(reverse("accounts:security"))
        self.assertContains(resp, "Recent security activity")
        self.assertIn("script-src 'self'", resp["Content-Security-Policy"])
        self.assertEqual(resp["X-Frame-Options"], "DENY")

    def test_change_password_signs_out_other_sessions(self):
        other = self.client_class()
        other.post(reverse("accounts:login"), {"collector_tag": "atlas.vault", "password": PASSWORD})
        with mock.patch("django_otp.plugins.otp_totp.models.TOTPDevice.verify_token", return_value=True):
            other.post(reverse("accounts:verify"), {"token": "000000"})
        self.assertEqual(other.get(reverse("dashboard:home")).status_code, 200)

        new = "obsidian-facet-ledger-9"
        resp = self.client.post(reverse("accounts:change_password"), {"old_password": PASSWORD, "new_password1": new, "new_password2": new})
        self.assertRedirects(resp, reverse("accounts:security"))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)
        self.assertNotEqual(other.get(reverse("dashboard:home")).status_code, 200)

    def test_regenerate_codes_needs_totp(self):
        resp = self.client.post(reverse("accounts:regenerate_codes"), {"token": "000000" if current_code(self.device, 1) != "000000" else "111111"})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post(reverse("accounts:regenerate_codes"), {"token": current_code(self.device, 1)})
        self.assertRedirects(resp, reverse("accounts:recovery_codes"))
        self.assertEqual(StaticDevice.objects.get(user=self.user).token_set.count(), 10)

    def test_security_events_are_append_only(self):
        event = SecurityEvent.objects.filter(user=self.user).first()
        event.detail = "tampered"
        with self.assertRaises(Exception):
            event.save()
        with self.assertRaises(Exception):
            event.delete()
