"""Networks a wallet may be linked on.

TEST NETWORKS ONLY. Tokens on these networks have no monetary value. Adding a
main network is a deliberate code change that must wait for the backend,
audits and legal review; it is not configurable from the environment.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Chain:
    chain_id: int
    name: str
    explorer: str  # address page prefix

    @property
    def hex_id(self):
        return hex(self.chain_id)


TESTNETS = {
    c.chain_id: c
    for c in [
        Chain(11155111, "Ethereum Sepolia (testnet)", "https://sepolia.etherscan.io/address/"),
        Chain(84532, "Base Sepolia (testnet)", "https://sepolia.basescan.org/address/"),
    ]
}
DEFAULT_CHAIN_ID = 11155111

# Main networks that must never be accepted, as a second line of defence if
# someone edits TESTNETS by mistake.
KNOWN_MAINNETS = {1, 10, 56, 100, 137, 250, 324, 8453, 42161, 43114, 59144, 534352}
assert not (set(TESTNETS) & KNOWN_MAINNETS), "Only test networks may be listed in TESTNETS."


def get_testnet(chain_id):
    try:
        chain_id = int(chain_id)
    except (TypeError, ValueError):
        return None
    if chain_id in KNOWN_MAINNETS:
        return None
    return TESTNETS.get(chain_id)
