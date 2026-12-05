"""MCX micro/mini contract specifications (the only contracts this system trades).

Every price inside the system is held in INR per *base unit* of the underlying:
gold per gram, silver per kg, crude per barrel, natural gas per mmBtu. A contract
is then just "how many base units one lot controls" and "how many base units the
exchange quote refers to".

MARGIN PERCENTAGES AND EXPIRY RULES ARE APPROXIMATIONS. MCX changes SPAN/ELM and
additional margins often (and raises them sharply in volatile markets). Before
going live, check every value against your broker's margin calculator and the
current MCX contract specification, and edit them here.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Underlying:
    """A commodity the strategies generate signals on (one signal per underlying)."""

    name: str              # GOLD, SILVER, CRUDE, NATGAS
    yahoo: str             # global benchmark future used for the synthetic series
    base_unit: str         # gram, kg, bbl, mmBtu
    usd_to_base: float     # multiply a USD quote by this to get USD per base unit
    import_duty: bool      # MCX bullion prices include Indian customs duty
    # Calendar window in which the Yahoo continuous series rolls, used to strip
    # roll gaps: (months, first_day, last_day). Days may wrap into the next month
    # when last_day < first_day (e.g. 26 -> 3).
    roll_months: tuple = tuple(range(1, 13))
    roll_window: tuple = (1, 31)


TROY_OZ_PER_GRAM = 1 / 31.1034768
TROY_OZ_PER_KG = 1000 / 31.1034768

UNDERLYINGS: dict[str, Underlying] = {
    # GC=F rolls at the start of Feb/Apr/Jun/Aug/Dec (observed in the data).
    "GOLD": Underlying("GOLD", "GC=F", "gram", TROY_OZ_PER_GRAM, True,
                       roll_months=(2, 4, 6, 8, 12), roll_window=(26, 4)),
    # SI=F rolls around the end of Feb/Apr/Jun/Aug/Nov.
    "SILVER": Underlying("SILVER", "SI=F", "kg", TROY_OZ_PER_KG, True,
                         roll_months=(3, 5, 7, 9, 12), roll_window=(24, 4)),
    # CL=F rolls after NYMEX last trade, around the 20th-22nd.
    "CRUDE": Underlying("CRUDE", "CL=F", "bbl", 1.0, False, roll_window=(17, 26)),
    # NG=F rolls after NYMEX last trade, around the 26th-29th.
    "NATGAS": Underlying("NATGAS", "NG=F", "mmBtu", 1.0, False, roll_window=(24, 2)),
}


@dataclass(frozen=True)
class Contract:
    symbol: str
    underlying: str
    lot_units: float        # base units controlled by one lot
    quote_units: float      # base units the exchange price refers to
    tick: float             # tick size in quoted price
    margin_pct: float       # initial margin as a fraction of notional (approx.)
    expiry_rule: str        # see backtest.expiry
    expiry_months: tuple = field(default=tuple(range(1, 13)))

    @property
    def tick_base(self) -> float:
        """Tick size in INR per base unit."""
        return self.tick / self.quote_units


CONTRACTS: dict[str, Contract] = {
    # 1 gram gold, quoted per gram, compulsory delivery -> must exit before expiry.
    "GOLDPETAL": Contract("GOLDPETAL", "GOLD", lot_units=1, quote_units=1, tick=1.0,
                          margin_pct=0.10, expiry_rule="last_bday"),
    # 8 gram gold, quoted per 8 grams.
    "GOLDGUINEA": Contract("GOLDGUINEA", "GOLD", lot_units=8, quote_units=8, tick=1.0,
                           margin_pct=0.10, expiry_rule="last_bday"),
    # 1 kg silver, quoted per kg; bi-monthly contracts.
    "SILVERMIC": Contract("SILVERMIC", "SILVER", lot_units=1, quote_units=1, tick=1.0,
                          margin_pct=0.12, expiry_rule="last_bday",
                          expiry_months=(2, 4, 6, 8, 11)),
    # 10 barrels, quoted per barrel.
    "CRUDEOILM": Contract("CRUDEOILM", "CRUDE", lot_units=10, quote_units=1, tick=1.0,
                          margin_pct=0.30, expiry_rule="crude"),
    # 250 mmBtu, quoted per mmBtu.
    "NATGASMINI": Contract("NATGASMINI", "NATGAS", lot_units=250, quote_units=1, tick=0.10,
                           margin_pct=0.40, expiry_rule="natgas"),
}


def contracts_for(underlying: str) -> list[Contract]:
    """Contracts on an underlying, largest lot first (the sizer prefers fewer orders)."""
    return sorted((c for c in CONTRACTS.values() if c.underlying == underlying),
                  key=lambda c: -c.lot_units)
