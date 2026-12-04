from axes.signals import user_locked_out
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

from . import audit
from .models import SecurityEvent, User, normalize_tag


def _user_for(credentials):
    tag = normalize_tag((credentials or {}).get("collector_tag", ""))
    return User.objects.filter(collector_tag=tag).first() if tag else None


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    audit.record(request, SecurityEvent.Kind.LOGIN_FAILED, user=_user_for(credentials))


@receiver(user_locked_out)
def on_locked_out(sender, request=None, username=None, ip_address=None, **kwargs):
    audit.record(request, SecurityEvent.Kind.LOCKED_OUT, user=_user_for({"collector_tag": username}))
