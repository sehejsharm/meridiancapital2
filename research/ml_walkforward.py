"""Round 7b: gradient-boosting classifier, walk-forward, on the option-chain
feature table (SENSEX and NIFTY pooled).

* Two classifiers per horizon: P(buying the ATM call is profitable after costs)
  and P(buying the ATM put is profitable).
* Walk-forward: for each calendar month from 2022-06 on, train on every row
  before that month (both indices), predict that month. No row is ever scored
  by a model that saw it.
* Trading rule: at each decision bar, take the side with the higher
  probability if it exceeds tau; first such bar of the day only (one trade per
  day per index). tau is chosen on the in-sample months only (the best of a
  small list, subject to >= 100 trades per index), then applied unchanged to
  the held-back months.
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from research import features as FT
from research.study_features import PER, pf

FEATS = ["m", "dte", "ret_5", "ret_15", "ret_30", "ret_60", "ret_open", "gap", "range_pos", "twap_dev", "pcr", "pcr_chg",
         "ce_oi_chg", "pe_oi_chg", "d_maxce", "d_maxpe", "iv_atm", "iv_chg", "skew", "is_sensex"]
TAUS = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65]


def load():
    parts = []
    for sym in PER:
        df = FT.build(sym).copy()
        df["d"] = pd.to_datetime(df.d).dt.date
        df["is_sensex"] = int(sym == "SENSEX")
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    df["month"] = pd.to_datetime(df.d).dt.to_period("M")
    return df


def walk(df, horizon="eod"):
    out = df[["sym", "d", "m", "month"]].copy()
    out["p_ce"] = np.nan
    out["p_pe"] = np.nan
    months = sorted(df.month.unique())
    start = pd.Period("2022-06", "M")
    for mo in months:
        if mo < start:
            continue
        tr = df[df.month < mo]
        te = df.month == mo
        for side in ("ce", "pe"):
            lab = f"pnl_{side}_{horizon}"
            t = tr[tr[lab].notna()]
            clf = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0,
                                                 min_samples_leaf=200, random_state=0)
            clf.fit(t[FEATS], (t[lab] > 0).astype(int))
            out.loc[te, f"p_{side}"] = clf.predict_proba(df.loc[te, FEATS])[:, 1]
        print("month", mo, flush=True) if mo.month == 1 else None
    return out


def trades(df, pred, tau, horizon="eod"):
    x = df.join(pred[["p_ce", "p_pe"]]).dropna(subset=["p_ce", "p_pe"])
    best = np.where(x.p_ce >= x.p_pe, "ce", "pe")
    pbest = np.maximum(x.p_ce, x.p_pe)
    x = x.assign(side=best, pbest=pbest)
    x = x[x.pbest > tau].sort_values(["sym", "d", "m"]).groupby(["sym", "d"]).head(1)
    x["pnl"] = np.where(x.side == "ce", x[f"pnl_ce_{horizon}"], x[f"pnl_pe_{horizon}"])
    return x.dropna(subset=["pnl"])


def main(horizon="eod"):
    df = load()
    pred = walk(df, horizon)
    res = []
    for tau in TAUS:
        t = trades(df, pred, tau, horizon)
        r = {"tau": tau}
        for sym, (is_, oos) in PER.items():
            for tag, (a, b) in (("is", (max(is_[0], date(2022, 6, 1)), is_[1])), ("oos", oos)):
                s = t[(t.sym == sym) & (t.d >= a) & (t.d <= b)].pnl.to_numpy()
                r[f"{sym[:2]}_{tag}_n"], r[f"{sym[:2]}_{tag}_pf"] = len(s), round(pf(s), 3) if len(s) else 0
        res.append(r)
    res = pd.DataFrame(res)
    pd.set_option("display.width", 250)
    print(f"horizon {horizon}")
    print(res.to_string(index=False))
    ok = res[(res.SE_is_n >= 100) & (res.NI_is_n >= 100)]
    if len(ok):
        pick = ok.loc[ok[["SE_is_pf", "NI_is_pf"]].min(axis=1).idxmax()]
        print(f"tau chosen in-sample: {pick.tau} -> held-back PF SENSEX {pick.SE_oos_pf} (n={pick.SE_oos_n}), NIFTY {pick.NI_oos_pf} (n={pick.NI_oos_n})")


if __name__ == "__main__":
    main(*sys.argv[1:])
