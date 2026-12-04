import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .catalog import PURCHASABLE_KINDS, Kind, assert_purchasable


class Order(models.Model):
    """One card checkout for one collectible chip or display case.

    The amount always comes from the server-side catalog, never from the
    browser. An order is marked paid only from Stripe's own data (a signed
    webhook, or a server-side lookup of the Checkout Session).
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        PAID = "paid", "Paid (test mode)"
        FAILED = "failed", "Payment failed"
        EXPIRED = "expired", "Checkout expired"

    KIND_CHOICES = [(Kind.COLLECTIBLE_CHIP, "Collectible chip"), (Kind.DISPLAY_CASE, "Display case")]

    ref = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    sku = models.CharField(max_length=40)
    item_kind = models.CharField(max_length=24, choices=KIND_CHOICES)
    item_name = models.CharField(max_length=80)
    amount_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="usd")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    livemode = models.BooleanField(default=False)
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    stripe_payment_intent = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Card money can only ever buy collectibles. Game chips are never sold.
            models.CheckConstraint(condition=Q(item_kind__in=PURCHASABLE_KINDS), name="payments_order_collectibles_only"),
            # Test mode only until audits and legal review are done.
            models.CheckConstraint(condition=Q(livemode=False), name="payments_order_test_mode_only"),
            models.CheckConstraint(condition=Q(amount_cents__gt=0), name="payments_order_positive_amount"),
        ]

    def __str__(self):
        return f"{self.item_name} for {self.user} ({self.status})"

    def save(self, *args, **kwargs):
        assert_purchasable(self.item_kind)
        super().save(*args, **kwargs)

    @property
    def amount(self):
        return self.amount_cents / 100
