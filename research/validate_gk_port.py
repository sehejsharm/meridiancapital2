"""Check the GK port against the owner's own backtest markers (v10-era rules),
replayed on the owner's data (NIFTY index + the contracts in the market-data CSV)."""
from __future__ import annotations
import os
from datetime import date
import numpy as np, pandas as pd
from research import data as D, gk_port as G
from research.sim import Costs

def owner_bars():
    m = pd.read_csv(os.path.join(D.DATA, "meridian_md.csv"))
    o = m[m.instrument != "NIFTY 50 index"].copy()
    o["ts"] = pd.to_datetime(o.timestamp_ist); o["m"] = D.minute_index(o.ts); o["d"] = o.ts.dt.date
    o["e"] = pd.to_datetime(o.expiry).dt.date; o["k"] = o.strike.astype(float).round().astype(int)
    o = o[(o.m >= 0) & (o.m < D.N_MIN)]
    bars = {}
    for (d, e, k, r), g in o.groupby(["d", "e", "k", "option_type"]):
        rec = {}
        for col, s in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c")):
            a = np.full(D.N_MIN, np.nan); a[g.m.to_numpy()] = g[col].to_numpy(float); rec[s] = a
        bars[(d, e, k, r)] = rec
    roles = m[m.backtest_role.notna()].copy()
    roles["ts"] = pd.to_datetime(roles.timestamp_ist); roles["d"] = roles.ts.dt.date
    return bars, roles

def main():
    bars, roles = owner_bars()
    fn = lambda d: (lambda e, k, r: bars.get((d, e, k, r)))
    tr = G.run("NIFTY", G.with_(G.V10, risk_rs=1e12, max_premium=None), fill="close", start=date(2024, 4, 1), end=date(2026, 6, 30),
               balance=1e9, costs=Costs(exchange="NSE", slip_pct=0, slip_min=0), bars_fn=fn)
    mine = {t.d: t for t in tr}
    ent = roles[roles.backtest_role == "ENTRY"].sort_values("ts")
    ext = roles[roles.backtest_role.str.startswith("EXIT")].sort_values("ts")
    print("days with >1 marker entry:", int(ent.d.duplicated().sum()))
    ent = ent.drop_duplicates("d").set_index("d")
    ext = ext.drop_duplicates("d").set_index("d")
    rows = []
    for d in sorted(set(ent.index) | set(mine)):
        t = mine.get(d)
        e = ent.loc[d] if d in ent.index else None
        x = ext.loc[d] if d in ext.index else None
        rows.append({
            "d": d, "gk": e is not None, "mine": t is not None,
            "entry_same": bool(t and e is not None and D.m2hm(t.entry_m) == e.ts.strftime("%H:%M")
                               and t.strike == int(round(float(e.strike))) and t.side == e.option_type),
            "exit_same_time": bool(t and x is not None and D.m2hm(t.exit_m) == x.ts.strftime("%H:%M")),
            "exit_same_reason": bool(t and x is not None and (t.reason == x.backtest_role[6:-1] or
                                     (t.reason in ("BE", "TRAIL") and x.backtest_role == "EXIT (STOP)"))),
            "gk_reason": x.backtest_role if x is not None else None, "my_reason": t.reason if t else None,
        })
    df = pd.DataFrame(rows)
    both = df[df.gk & df.mine]
    print(f"GK marker trades: {df.gk.sum()} | port trades: {df.mine.sum()} | same day: {len(both)}")
    print(f"  same entry minute+contract+side: {both.entry_same.mean()*100:.1f}%")
    sm = both[both.entry_same]
    print(f"  of those, same exit minute: {sm.exit_same_time.mean()*100:.1f}% | same exit reason: {sm.exit_same_reason.mean()*100:.1f}%")
    print("  days only GK traded:", df[df.gk & ~df.mine].d.tolist()[:10], "| only port:", df[~df.gk & df.mine].d.tolist()[:10])
    print(pd.crosstab(sm.gk_reason, sm.my_reason))
    return df

if __name__ == "__main__":
    main()
