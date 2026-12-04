"""Sign-In with Ethereum style ownership proof (EIP-4361 message format).

The server writes the whole message, including a single-use random nonce and a
five-minute expiry, and keeps it in the collector's session. The wallet signs
exactly that text with personal_sign (EIP-191). The server then recovers the
signing address from the signature and compares it with the address the
collector claimed. No key material is ever sent to or stored by the server.
"""

import re
import secrets
from datetime import timedelta

from django.utils import timezone
from eth_account import Account
from eth_account.messages import encode_defunct

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
SIGNATURE_RE = re.compile(r"^0x[0-9a-fA-F]{130}$")

STATEMENT = (
    "Link this wallet to my King Flip collector account. "
    "This proves I control the address. It is not a transaction, costs nothing, "
    "and does not give King Flip access to my funds or keys."
)


def is_address(value):
    return bool(value) and bool(ADDRESS_RE.match(value))


def build_message(*, domain, uri, address, chain_id, collector_tag, nonce, issued_at, expires_at):
    # EIP-4361 layout. `address` is shown in checksum form as the spec requires.
    from eth_utils import to_checksum_address

    return (
        f"{domain} wants you to sign in with your Ethereum account:\n"
        f"{to_checksum_address(address)}\n"
        f"\n"
        f"{STATEMENT} Collector: @{collector_tag}\n"
        f"\n"
        f"URI: {uri}\n"
        f"Version: 1\n"
        f"Chain ID: {chain_id}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {issued_at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"Expiration Time: {expires_at.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    )


def new_challenge(*, domain, uri, address, chain_id, collector_tag, lifetime_seconds):
    now = timezone.now()
    expires = now + timedelta(seconds=lifetime_seconds)
    nonce = secrets.token_hex(16)  # 32 alphanumeric characters, as EIP-4361 requires (>= 8)
    message = build_message(
        domain=domain,
        uri=uri,
        address=address,
        chain_id=chain_id,
        collector_tag=collector_tag,
        nonce=nonce,
        issued_at=now,
        expires_at=expires,
    )
    return {
        "message": message,
        "address": address.lower(),
        "chain_id": int(chain_id),
        "expires": expires.timestamp(),
    }


def recover_signer(message, signature):
    """Lowercase address that signed `message`, or None if the signature is malformed."""
    if not signature or not SIGNATURE_RE.match(signature):
        return None
    try:
        return Account.recover_message(encode_defunct(text=message), signature=signature).lower()
    except Exception:  # malformed or non-canonical signature
        return None
