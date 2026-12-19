"""Write programs/trishul_rb.py: Trishul with the breadth regime checked only at each tranche's rebalance.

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
     "Generated from trishul.py by research/make_trishul_rb.py: the same program with REGIME_DAILY = False, so a\n"
     "breadth reading below 50% sells a tranche's stocks only at that tranche's rebalance, not on any day.\n"
     "Meant for paper beside the live Trishul.\n\nA slow, long-only NSE delivery portfolio."),
    ('NAME = "Trishul"', 'NAME = "Trishul RB"'),
    ('VERSION = "Trishul v1"', 'VERSION = "Trishul RB v1"'),
    ("REGIME_DAILY = True ", "REGIME_DAILY = False"),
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
