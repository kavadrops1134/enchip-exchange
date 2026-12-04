"""What a debit or credit card can buy.

Card payments are for collectible chips and display cases ONLY. King Flip game
chips are free, sweepstakes-style play chips with no cash value: they are never
sold, and nothing bought here can be turned into game chips. That rule is
enforced three times: by PURCHASABLE_KINDS below, by a database constraint on
payments.Order, and by tests.

The items are fixed test-mode listings with set prices and set contents (no
random contents). The marketplace phase replaces this list with real listings.
Prices are placeholders (guess), charged in Stripe TEST MODE only.
"""

from dataclasses import dataclass


class Kind:
    COLLECTIBLE_CHIP = "collectible_chip"
    DISPLAY_CASE = "display_case"


PURCHASABLE_KINDS = (Kind.COLLECTIBLE_CHIP, Kind.DISPLAY_CASE)

# Names that must never be sold for money. Used by the guard below and tests.
FORBIDDEN_KINDS = ("game_chip", "play_chip", "sweepstakes_chip", "game_credit")


class NotForSale(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    sku: str
    kind: str
    name: str
    description: str
    amount_cents: int
    collection_key: str
    denom: int = 0

    @property
    def price(self):
        return self.amount_cents / 100

    @property
    def kind_label(self):
        return "Collectible chip" if self.kind == Kind.COLLECTIBLE_CHIP else "Display case"


ITEMS = [
    Item("RYL-25-DROP", Kind.COLLECTIBLE_CHIP, "Royal Collection · 25", "One numbered Royal Collection chip, denomination 25.", 2500, "royal", 25),
    Item("BDM-100-DROP", Kind.COLLECTIBLE_CHIP, "Black Diamond · 100", "One numbered Black Diamond chip, denomination 100.", 9900, "diamond", 100),
    Item("GLD-5-DROP", Kind.COLLECTIBLE_CHIP, "Gold Reserve · 5", "One numbered Gold Reserve chip, denomination 5.", 800, "gold", 5),
    Item("CASE-WALNUT-12", Kind.DISPLAY_CASE, "Walnut display case", "A 12-slot display case for your vault. Holds chips; contains none.", 1500, "empire"),
]
BY_SKU = {i.sku: i for i in ITEMS}


def assert_purchasable(kind):
    if kind not in PURCHASABLE_KINDS or kind in FORBIDDEN_KINDS:
        raise NotForSale(f"'{kind}' cannot be bought with a card. Game chips are free and never sold.")


for _item in ITEMS:
    assert_purchasable(_item.kind)
