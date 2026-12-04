from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import User


def signed_in_user(client, tag="ivory.lane", password="ivory-lane-gallery-5"):
    """Create a collector with 2FA and sign the test client in fully."""
    user = User.objects.create_user(tag, password, display_name=tag.title())
    device = TOTPDevice.objects.create(user=user, name="app", confirmed=True)
    client.post(reverse("accounts:login"), {"collector_tag": tag, "password": password})
    code = f"{totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits):06d}"
    client.post(reverse("accounts:verify"), {"token": code})
    return user
