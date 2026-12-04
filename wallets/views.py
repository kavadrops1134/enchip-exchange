import json
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts import audit
from accounts.models import SecurityEvent, User

from . import siwe
from .chains import DEFAULT_CHAIN_ID, TESTNETS, get_testnet
from .models import WalletLink

CHALLENGE = "kf_wallet_challenge"


def _json_body(request):
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


@never_cache
@login_required
def index(request):
    wallets = request.user.wallets.filter(disconnected_at__isnull=True)
    ctx = {
        "nav": "wallet",
        "wallets": wallets,
        "testnets": TESTNETS.values(),
        "default_chain": TESTNETS[DEFAULT_CHAIN_ID],
        "max_wallets": settings.KF_WALLET_MAX_PER_USER,
        "at_limit": wallets.count() >= settings.KF_WALLET_MAX_PER_USER,
        "allowed_chain_ids": ",".join(str(c) for c in TESTNETS),
    }
    return render(request, "wallets/index.html", ctx)


@never_cache
@login_required
@require_POST
def challenge(request):
    """Step 1: the browser says which address and network the wallet is on; we
    reply with the exact message to sign."""
    data = _json_body(request)
    if data is None:
        return _error("Bad request.")
    address = str(data.get("address", ""))
    if not siwe.is_address(address):
        return _error("That doesn't look like a wallet address.")
    chain = get_testnet(data.get("chainId"))
    if chain is None:
        names = " or ".join(c.name for c in TESTNETS.values())
        return _error(f"Switch your wallet to a test network ({names}). Main networks are not supported yet.")
    if request.user.wallets.filter(disconnected_at__isnull=True).count() >= settings.KF_WALLET_MAX_PER_USER:
        return _error(f"You can link up to {settings.KF_WALLET_MAX_PER_USER} wallets. Disconnect one first.")
    pending = siwe.new_challenge(
        domain=request.get_host(),
        uri=request.build_absolute_uri(reverse("wallets:index")),
        address=address,
        chain_id=chain.chain_id,
        collector_tag=request.user.collector_tag,
        lifetime_seconds=settings.KF_WALLET_CHALLENGE_SECONDS,
    )
    request.session[CHALLENGE] = pending
    return JsonResponse({"ok": True, "message": pending["message"]})


@never_cache
@login_required
@require_POST
def verify(request):
    """Step 2: the browser sends the wallet's signature over that message."""
    data = _json_body(request)
    if data is None:
        return _error("Bad request.")
    # Single use: the challenge is removed whatever happens next.
    pending = request.session.pop(CHALLENGE, None)
    if not pending:
        return _error("No signature request is open. Start again.")
    if time.time() > pending["expires"]:
        return _error("The signature request expired. Start again.")

    signer = siwe.recover_signer(pending["message"], str(data.get("signature", "")))
    if signer is None or signer != pending["address"]:
        audit.record(request, SecurityEvent.Kind.WALLET_SIGNATURE_FAILED, detail=pending["address"])
        return _error("The signature didn't match that wallet, so it wasn't linked.")

    address = pending["address"]
    existing = WalletLink.objects.filter(address=address, disconnected_at__isnull=True).first()
    if existing and existing.user_id != request.user.id:
        return _error("That wallet is already linked to another collector account.", status=409)
    if existing:
        existing.verified_at = timezone.now()
        existing.chain_id = pending["chain_id"]
        existing.save(update_fields=["verified_at", "chain_id"])
        link = existing
    else:
        try:
            with transaction.atomic():
                # Lock the collector's row so parallel requests (for example from
                # two signed-in devices) can't both pass the limit check.
                User.objects.select_for_update().get(pk=request.user.pk)
                if request.user.wallets.filter(disconnected_at__isnull=True).count() >= settings.KF_WALLET_MAX_PER_USER:
                    return _error(f"You can link up to {settings.KF_WALLET_MAX_PER_USER} wallets.")
                link = WalletLink.objects.create(user=request.user, address=address, chain_id=pending["chain_id"])
        except IntegrityError:
            return _error("That wallet is already linked to another collector account.", status=409)
        audit.record(request, SecurityEvent.Kind.WALLET_LINKED, detail=f"{link.checksum_address} on {link.chain.name}")
    messages.success(request, f"Wallet {link.short_address} is connected.")
    return JsonResponse({"ok": True, "redirect": reverse("wallets:index")})


@login_required
@require_POST
def disconnect(request, pk):
    link = get_object_or_404(WalletLink, pk=pk, user=request.user, disconnected_at__isnull=True)
    link.disconnected_at = timezone.now()
    link.save(update_fields=["disconnected_at"])
    audit.record(request, SecurityEvent.Kind.WALLET_UNLINKED, detail=link.checksum_address)
    messages.success(
        request,
        f"Wallet {link.short_address} is disconnected from King Flip. "
        "To fully revoke access, also remove this site from your wallet's connected sites.",
    )
    return redirect("wallets:index")
