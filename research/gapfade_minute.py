"""Gap fade on NIFTY 50 stocks with real minute paths (rebuilt by put-call
parity from each stock's options): does the edge survive entering after the
open (09:16 / 09:20 / 09:30) and minute-by-minute stops? Gap and signal use
the official daily open / previous close (bhavcopy)."""
from __future__ import annotations
import os
import numpy as np, pandas as pd
from research import equity as E, stocks as ST, stock_intraday as SI
from research.data import hm2m

def main(g=0.03, stop=0.02):
    p = E.panel()
    pos = {d: i for i, d in enumerate(p.dates)}
    rows = []
    for st in sorted(os.listdir(ST.ROOT)):
        if not os.path.isdir(os.path.join(ST.ROOT, st)) or st not in p.syms:
            continue
        j = p.syms.index(st)
        _, synth = ST.stock_days(st)
        for d, s in synth.items():
            t = pos.get(pd.Timestamp(d))
            if t is None or t == 0 or not np.isfinite(p.O[t, j]) or not np.isfinite(p.C[t - 1, j]):
                continue
            gap = p.O[t, j] / p.C[t - 1, j] - 1
            if abs(gap) < g or abs(gap) > 0.2:
                continue
            side = -np.sign(gap)
            r = {"d": d, "sym": st, "side": side, "gap": gap, "yr": d.year}
            # daily-bar version (official open / close / high / low)
            e, x = p.O[t, j], p.C[t, j]
            stp = e * (1 - side * stop)
            if (side > 0 and p.L[t, j] <= stp) or (side < 0 and p.H[t, j] >= stp):
                x = stp
            r["daily"] = side * (x / e - 1)
            for lab, em in (("m0916", 1), ("m0920", 5), ("m0930", 15)):
                e = s[em]; stp = e * (1 - side * stop); xx = s[hm2m(15, 25)]
                for mm in range(em + 1, hm2m(15, 25) + 1):
                    if (side > 0 and s[mm] <= stp) or (side < 0 and s[mm] >= stp):
                        xx = stp; break
                r[lab] = side * (xx / e - 1)
            rows.append(r)
    df = pd.DataFrame(rows)
    cost = 2 * SI.SLIP + 0.0011   # slippage both sides + ~11 bps charges
    def pf(x):
        x = x - cost
        return round(x[x > 0].sum() / -x[x < 0].sum(), 2)
    print(f"NIFTY 50 gap-fade days with minute paths: {len(df)} (gap >= {g:.0%}, stop {stop:.0%})")
    for lab in ("daily", "m0916", "m0920", "m0930"):
        print(f"  {lab:6}: PF {pf(df[lab].to_numpy())} | mean net {1e4*(df[lab].mean()-cost):.0f} bps | by year:",
              {int(y): pf(gg[lab].to_numpy()) for y, gg in df.groupby("yr")})

if __name__ == "__main__":
    main()
