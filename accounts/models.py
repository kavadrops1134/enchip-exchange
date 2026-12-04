import re

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

TAG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._]{1,22})[a-z0-9]$")
RESERVED_TAGS = {
    "admin", "administrator", "root", "support", "help", "kingflip", "king.flip", "king_flip",
    "staff", "moderator", "security", "system", "official", "master", "api", "null", "undefined",
}


def normalize_tag(raw):
    """Tags are case-insensitive and shown with a leading @. Store them bare and lowercase."""
    return (raw or "").strip().lstrip("@").lower()


def validate_tag(value):
    tag = normalize_tag(value)
    if not TAG_RE.match(tag) or ".." in tag or "__" in tag:
        raise ValidationError(
            "Use 3 to 24 characters: letters, numbers, dots or underscores, "
            "starting and ending with a letter or number."
        )
    if tag in RESERVED_TAGS:
        raise ValidationError("That tag is reserved.")


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, collector_tag):
        return self.get(collector_tag=normalize_tag(collector_tag))

    def _create(self, collector_tag, password, **extra):
        user = self.model(collector_tag=normalize_tag(collector_tag), **extra)
        if extra.get("recovery_email"):
            user.recovery_email = self.normalize_email(extra["recovery_email"])
        user.set_password(password)
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_user(self, collector_tag, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create(collector_tag, password, **extra)

    def create_superuser(self, collector_tag, password=None, **extra):
        extra["is_staff"] = True
        extra["is_superuser"] = True
        return self._create(collector_tag, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """A collector account.

    collector_tag is the unique public handle and the sign-in name.
    display_name is the "username" field from the spec: a name shown next to
    the tag, not used for sign-in and not required to be unique.
    """

    collector_tag = models.CharField(max_length=24, unique=True, validators=[validate_tag])
    display_name = models.CharField(max_length=40)
    recovery_email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "collector_tag"
    REQUIRED_FIELDS = ["display_name"]

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("collector_tag"), name="accounts_user_tag_ci_unique"),
        ]

    def __str__(self):
        return self.handle

    def clean(self):
        super().clean()
        self.collector_tag = normalize_tag(self.collector_tag)

    @property
    def handle(self):
        return f"@{self.collector_tag}"


class SecurityEvent(models.Model):
    """Append-only audit trail of account security activity."""

    class Kind(models.TextChoices):
        REGISTERED = "registered", "Account created"
        PASSWORD_OK = "password_ok", "Password accepted, awaiting 2FA"
        LOGIN = "login", "Signed in"
        LOGIN_FAILED = "login_failed", "Failed sign-in"
        LOCKED_OUT = "locked_out", "Sign-in locked after repeated failures"
        OTP_FAILED = "otp_failed", "Wrong two-factor code"
        TWOFA_ENABLED = "2fa_enabled", "Two-factor turned on"
        RECOVERY_USED = "recovery_used", "Recovery code used"
        RECOVERY_REGENERATED = "recovery_regenerated", "Recovery codes regenerated"
        PASSWORD_CHANGED = "password_changed", "Password changed"
        RECOVERY_EMAIL_CHANGED = "recovery_email_changed", "Recovery email changed"
        LOGOUT = "logout", "Signed out"
        SESSION_EXPIRED = "session_expired", "Session expired"
        WALLET_LINKED = "wallet_linked", "Wallet connected"
        WALLET_UNLINKED = "wallet_unlinked", "Wallet disconnected"
        WALLET_SIGNATURE_FAILED = "wallet_sig_failed", "Wallet signature rejected"

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="security_events")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=200, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.kind}"

    @property
    def is_warning(self):
        return self.kind in {
            self.Kind.LOGIN_FAILED,
            self.Kind.LOCKED_OUT,
            self.Kind.OTP_FAILED,
            self.Kind.RECOVERY_USED,
            self.Kind.WALLET_SIGNATURE_FAILED,
        }

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Security events are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Security events are append-only.")
