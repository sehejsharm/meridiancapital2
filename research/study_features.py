"""Round 7a: single-feature screen on the option-chain table, in-sample only;
a rule must show PF > 1.3 in the same feature fifth, same side and horizon, on
BOTH SENSEX and NIFTY; held-back reported afterwards."""
from __future__ import annotations
from datetime import date
import numpy as np, pandas as pd
from research import features as FT

PER = {"SENSEX": ((date(2023, 8, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
       "NIFTY": ((date(2021, 5, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 6, 30)))}
FEATS = ["ret_15", "ret_30", "ret_60", "ret_open", "gap", "range_pos", "twap_dev", "pcr", "pcr_chg", "ce_oi_chg",
         "pe_oi_chg", "d_maxce", "d_maxpe", "iv_atm", "iv_chg", "skew"]
LABELS = [f"pnl_{s}_{h}" for s in ("ce", "pe") for h in ("30", "60", "eod")]

def pf(x):
    x = x[np.isfinite(x)]
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return w / l if l > 0 else np.nan

def screen():
    out = {}
    for sym, (is_, oos) in PER.items():
        df = FT.build(sym)
        df["d"] = pd.to_datetime(df.d).dt.date
        a = df[(df.d >= is_[0]) & (df.d <= is_[1])].copy()
        b = df[(df.d >= oos[0]) & (df.d <= oos[1])].copy()
        for f in FEATS:
            edges = np.nanquantile(a[f], [0.2, 0.4, 0.6, 0.8])   # in-sample cut points, reused held-back
            qa = np.digitize(a[f], edges); qb = np.digitize(b[f], edges)
            for lab in LABELS:
                for q in range(5):
                    xa = a[lab].to_numpy()[qa == q]; xb = b[lab].to_numpy()[qb == q]
                    out[(f, lab, q, sym)] = (pf(xa), np.isfinite(xa).sum(), pf(xb), np.isfinite(xb).sum())
    rows = []
    for (f, lab, q, sym), v in out.items():
        if sym != "SENSEX":
            continue
        n = out.get((f, lab, q, "NIFTY"))
        rows.append({"feature": f, "label": lab, "fifth": q, "SE_is_pf": v[0], "SE_is_n": v[1], "NI_is_pf": n[0], "NI_is_n": n[1],
                     "SE_oos_pf": v[2], "SE_oos_n": v[3], "NI_oos_pf": n[2], "NI_oos_n": n[3]})
    r = pd.DataFrame(rows)
    r["is_min"] = r[["SE_is_pf", "NI_is_pf"]].min(axis=1)
    return r

if __name__ == "__main__":
    r = screen()
    pd.set_option("display.width", 250)
    print(f"cells: {len(r)} | SENSEX IS PF>1.3: {(r.SE_is_pf>1.3).sum()} | both IS PF>1.3: {((r.SE_is_pf>1.3)&(r.NI_is_pf>1.3)).sum()} | both IS PF>1.1: {((r.SE_is_pf>1.1)&(r.NI_is_pf>1.1)).sum()}")
    print(r.sort_values("is_min", ascending=False).head(25).round(3).to_string(index=False))
    print("\nunconditional PF (all decision points) by label, IS:")
    for sym, (is_, oos) in PER.items():
        df = FT.build(sym); df["d"] = pd.to_datetime(df.d).dt.date
        a = df[(df.d >= is_[0]) & (df.d <= is_[1])]
        print(sym, {lab: round(pf(a[lab].to_numpy()), 3) for lab in LABELS})
