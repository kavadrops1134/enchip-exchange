from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from eth_utils import to_checksum_address

from .chains import TESTNETS


class WalletLink(models.Model):
    """A wallet address a collector proved they control by signing a message.

    Only the public address is stored. Private keys and seed phrases never
    reach King Flip: the collector's wallet signs, and the server only checks
    which address produced the signature.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallets")
    address = models.CharField(max_length=42, help_text="Lowercase 0x address")
    chain_id = models.PositiveBigIntegerField()
    linked_at = models.DateTimeField(default=timezone.now)
    verified_at = models.DateTimeField(default=timezone.now)
    disconnected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-linked_at", "-id"]
        constraints = [
            # One account per wallet at a time, so a wallet can't be claimed twice.
            models.UniqueConstraint(
                fields=["address"], condition=Q(disconnected_at__isnull=True), name="wallets_active_address_unique"
            ),
            models.CheckConstraint(condition=Q(address__regex=r"^0x[0-9a-f]{40}$"), name="wallets_address_lowercase_hex"),
        ]

    def __str__(self):
        return f"{self.short_address} ({self.user})"

    @property
    def is_active(self):
        return self.disconnected_at is None

    @property
    def checksum_address(self):
        return to_checksum_address(self.address)

    @property
    def short_address(self):
        a = self.checksum_address
        return f"{a[:6]}…{a[-4:]}"

    @property
    def chain(self):
        return TESTNETS.get(self.chain_id)

    @property
    def explorer_url(self):
        chain = self.chain
        return f"{chain.explorer}{self.checksum_address}" if chain else ""
