"""Write programs/trishul_rb.py: Trishul with the breadth regime checked only at each tranche's rebalance, and
four tranches (trading days 1, 6, 11, 16) instead of three (research rounds 18b and 20).

    python -m research.make_trishul_rb

The variant is a separate algorithm on the dashboard (its own id, state and status files, from its file name),
meant to run on paper beside the live Trishul. Re-run this after any change to programs/trishul.py.
"""
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "programs" / "trishul.py"
DST = SRC.with_name("trishul_rb.py")
EDITS = [
    ('"""TRISHUL: Meridian program', '"""TRISHUL RB: Meridian program'),
    ("A slow, long-only NSE delivery portfolio.",
     "Generated from trishul.py by research/make_trishul_rb.py: the same program with two changes. A breadth\n"
     "reading below 50% sells a tranche's stocks only at that tranche's rebalance, not on any day\n"
     "(REGIME_DAILY = False), and the momentum sleeve has four tranches, rebalancing on trading days 1, 6, 11\n"
     "and 16 (TRANCHE_OFFSETS). Meant for paper beside the live Trishul.\n\nA slow, long-only NSE delivery portfolio."),
    ('NAME = "Trishul"', 'NAME = "Trishul RB"'),
    ('VERSION = "Trishul v1"', 'VERSION = "Trishul RB v1"'),
    ("REGIME_DAILY = True ", "REGIME_DAILY = False"),
    ("TRANCHE_OFFSETS = (0, 7, 13)   #", "TRANCHE_OFFSETS = (0, 5, 10, 15)   #"),
]


def main():
    s = SRC.read_text()
    for a, b in EDITS:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    DST.write_text(s)
    print(f"wrote {DST}")


if __name__ == "__main__":
    main()
