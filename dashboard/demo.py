"""Simulated dashboard data.

Nothing here is real: no chips, prices, wallets or transactions exist yet.
Values are generated deterministically from the collector's account id so a
collector sees the same demo portfolio on every visit. Later phases replace
this module with the marketplace, vault and ledger models.
"""

import random
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

CURRENCY = "dUSDC"  # demo play-money unit carried over from the Phase 1 prototype (guess)
DENOMS = [1, 5, 10, 25, 50, 100, 500, 1000]
COLLECTORS = ["@marlowe", "@onyxroom", "@sable.j", "@atlas.vault", "@ivory.lane", "@quill.and.crown", "@harbor.nine"]
PLATFORM_FEE_PCT = 2.5  # guess, same placeholder as the prototype
ROYALTY_PCT = 10  # fixed by the spec for eligible secondary transfers


@dataclass(frozen=True)
class Collection:
    key: str
    code: str
    name: str
    creator: str
    base: tuple
    ins: tuple
    center: tuple
    ink: str
    emblem: str
    mult: float

    @property
    def short(self):
        return self.name.replace(" Collection", "")


COLLECTIONS = [
    Collection("royal", "RYL", "Royal Collection", "@aurelia.design", ("#4a1d6e", "#1b0a2a"), ("#f6dd92", "#a67a28"), ("#2a1238", "#12071b"), "#f3d98b", "crown", 1.25),
    Collection("diamond", "BDM", "Black Diamond Collection", "@noir.atelier", ("#2c2c31", "#0a0a0c"), ("#f1f4f8", "#8a92a0"), ("#17171b", "#060607"), "#e8ecf2", "diamond", 1.7),
    Collection("gold", "GLD", "Gold Reserve Collection", "@mint.bullion", ("#ecca70", "#86601c"), ("#2a200c", "#120d04"), ("#d1aa52", "#7a571a"), "#1c1406", "bars", 1.45),
    Collection("cyber", "CYB", "Cyberpunk Collection", "@neon.forge", ("#171c33", "#070910"), ("#c08bff", "#5a22b8"), ("#0e1124", "#05060c"), "#d3b8ff", "hex", 1.0),
    Collection("empire", "EMP", "Ancient Empire Collection", "@ostrakon", ("#70301f", "#2b0e08"), ("#e2cfa2", "#9a8152"), ("#41190f", "#1c0805"), "#ead9ad", "column", 1.1),
]
BY_KEY = {c.key: c for c in COLLECTIONS}


def rarity(denom):
    # Guess carried over from the prototype: rarity follows denomination.
    if denom <= 5:
        return "Common"
    if denom <= 25:
        return "Rare"
    if denom <= 100:
        return "Epic"
    if denom <= 500:
        return "Legendary"
    return "Mythic"


@dataclass
class Chip:
    collection: Collection
    denom: int
    edition: int
    edition_size: int
    last_price: float
    listed_price: float | None = None

    @property
    def chip_id(self):
        return f"{self.collection.code}-{self.denom}-{self.edition:04d}"

    @property
    def rarity(self):
        return rarity(self.denom)


@dataclass
class Tx:
    tx_id: str
    kind: str  # Purchase, Transfer in, Transfer out, Sale
    chip: Chip
    counterparty: str
    amount: float
    royalty: float
    platform_fee: float
    status: str
    at: object

    @property
    def direction(self):
        return "in" if self.kind in {"Purchase", "Transfer in"} else "out"


@dataclass
class Portfolio:
    chips: list
    transactions: list
    price_series: dict  # collection key -> [(month label, avg price)]
    activity: list  # [(month label, count)]
    vault_compartments: list = field(default_factory=list)
    unread_messages: int = 0

    @property
    def listings(self):
        return [c for c in self.chips if c.listed_price]

    @property
    def total_units(self):
        return sum(c.denom for c in self.chips)

    @property
    def estimated_value(self):
        return round(sum(c.last_price for c in self.chips), 2)

    @property
    def breakdown(self):
        rows = []
        for col in COLLECTIONS:
            owned = [c for c in self.chips if c.collection.key == col.key]
            if owned:
                rows.append({"collection": col, "count": len(owned), "value": round(sum(c.last_price for c in owned), 2)})
        rows.sort(key=lambda r: r["value"], reverse=True)
        top = max((r["value"] for r in rows), default=1) or 1
        for r in rows:
            r["pct"] = round(r["value"] / top * 100, 1)
        return rows

    @property
    def incoming(self):
        return [t for t in self.transactions if t.direction == "in"][:4]

    @property
    def outgoing(self):
        return [t for t in self.transactions if t.direction == "out"][:4]


def _month_labels(now, n=12):
    labels = []
    y, m = now.year, now.month
    for _ in range(n):
        labels.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return [(yy, mm, names[mm - 1]) for yy, mm in reversed(labels)]


def build_portfolio(user, now=None):
    now = now or timezone.now()
    rnd = random.Random(f"kingflip-demo-{user.pk}")
    months = _month_labels(now)

    chips = []
    seen = set()
    target = rnd.randint(9, 13)
    while len(chips) < target:
        col = rnd.choice(COLLECTIONS)
        denom = rnd.choice(DENOMS[:7] if rnd.random() < 0.85 else DENOMS)
        size = [500, 400, 300, 250, 150, 100, 50, 25][DENOMS.index(denom)]
        edition = rnd.randint(1, size)
        if (col.key, denom, edition) in seen:
            continue
        seen.add((col.key, denom, edition))
        price = round((18 + denom * 0.92) * col.mult * (0.86 + rnd.random() * 0.3), 2)
        chips.append(Chip(col, denom, edition, size, price))
    for chip in rnd.sample(chips, 2):
        chip.listed_price = round(chip.last_price * (1.05 + rnd.random() * 0.2), 2)

    txs = []
    for i in range(14):
        chip = rnd.choice(chips)
        kind = rnd.choices(["Purchase", "Transfer in", "Transfer out", "Sale"], weights=[5, 2, 2, 2])[0]
        amount = 0.0 if kind.startswith("Transfer") else round(chip.last_price * (0.85 + rnd.random() * 0.3), 2)
        royalty = round(amount * ROYALTY_PCT / 100, 2) if kind == "Sale" else 0.0
        fee = round(amount * PLATFORM_FEE_PCT / 100, 2) if amount else 0.0
        at = now - timedelta(days=rnd.randint(0, 330), hours=rnd.randint(0, 23), minutes=rnd.randint(0, 59))
        status = "Pending" if i == 0 else "Settled"
        txs.append(Tx(f"tx_demo_{rnd.getrandbits(40):010x}", kind, chip, rnd.choice(COLLECTORS), amount, royalty, fee, status, at))
    txs.sort(key=lambda t: t.at, reverse=True)
    txs[0].status = "Pending"

    series = {}
    for col in COLLECTIONS:
        v = (60 + rnd.random() * 120) * col.mult
        pts = []
        for _, _, label in months:
            v = max(40, v * (0.93 + rnd.random() * 0.17))
            pts.append((label, round(v)))
        series[col.key] = pts

    activity = []
    for y, m, label in months:
        n = sum(1 for t in txs if t.at.year == y and t.at.month == m)
        activity.append((label, n + rnd.randint(0, 3)))

    listed = len([c for c in chips if c.listed_price])
    display = min(len(chips) - listed, 6)
    compartments = [
        {"name": "Display shelf", "used": display, "capacity": 12},
        {"name": "Long-term hold", "used": len(chips) - listed - display, "capacity": 24},
        {"name": "Trade-ready", "used": listed, "capacity": 12},
    ]
    return Portfolio(chips, txs, series, activity, compartments, unread_messages=rnd.randint(1, 4))
