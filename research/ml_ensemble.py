"""Ensemble of the six walk-forward classifiers (3 settings x 2 seeds,
pooled SENSEX+NIFTY training); threshold chosen in-sample by the fixed rule;
held-back trades examined month by month."""
from __future__ import annotations
import os
from datetime import date
import numpy as np, pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.ensemble import HistGradientBoostingClassifier
from research import ml_walkforward as W, ml_robust as R
from research import data as D
from research.study_features import PER, pf

def main():
    df = W.load()
    path = os.path.join(D.DATA, "cache", "ml_ensemble_pred.parquet")
    if os.path.exists(path):
        pred = pd.read_parquet(path)
    else:
        preds = [R.walk(df, cfg, seed) for cfg in R.CFGS.values() for seed in (0, 1)]
        pred = preds[0][["sym", "d", "m", "month"]].copy()
        pred["p_ce"] = np.mean([p.p_ce for p in preds], axis=0)
        pred["p_pe"] = np.mean([p.p_pe for p in preds], axis=0)
        pred.drop(columns=["month"]).to_parquet(path)
    rows = []
    for tau in (0.45, 0.48, 0.50, 0.52, 0.55, 0.58, 0.60):
        t = W.trades(df, pred, tau)
        r = {"tau": tau}
        for sym, (is_, oos) in PER.items():
            for tag, (a, b) in (("is", (date(2022, 6, 1), is_[1])), ("oos", oos)):
                s = t[(t.sym == sym) & (t.d >= a) & (t.d <= b)].pnl.to_numpy()
                r[f"{sym[:2]}_{tag}_n"], r[f"{sym[:2]}_{tag}_pf"] = len(s), round(pf(s), 2) if len(s) else 0
                if tag == "oos": r[f"{sym[:2]}_ci90"] = R.boot(s)
        rows.append(r)
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
    print(res.to_string(index=False))
    ok = res[(res.SE_is_n >= 100) & (res.NI_is_n >= 100)]
    pick = ok.loc[ok[["SE_is_pf", "NI_is_pf"]].min(axis=1).idxmax()]
    tau = float(pick.tau)
    print(f"\ntau chosen in-sample: {tau}")
    t = W.trades(df, pred, tau)
    for sym, (is_, oos) in PER.items():
        s = t[(t.sym == sym) & (t.d >= oos[0]) & (t.d <= oos[1])].copy()
        s["mo"] = pd.to_datetime(s.d).dt.to_period("M")
        eq = s.pnl.cumsum(); dd = (eq - eq.cummax()).min()
        print(f"\n{sym} held-back: n={len(s)} PF={pf(s.pnl.to_numpy()):.2f} win%={100*(s.pnl>0).mean():.0f} net/lot=Rs{s.pnl.sum():,.0f} "
              f"maxDD/lot=Rs{dd:,.0f} avg premium/lot=Rs{(s.prem_ce.where(s.side=='ce', s.prem_pe)).mean()*(20 if sym=='SENSEX' else 65):,.0f}")
        print("  by month:", {str(k): round(v) for k, v in s.groupby("mo").pnl.sum().items()})
        print("  by side:", {k: (len(g), round(pf(g.pnl.to_numpy()), 2)) for k, g in s.groupby("side")})
        print("  by dte:", {int(k): (len(g), round(pf(g.pnl.to_numpy()), 2)) for k, g in s.groupby("dte")})
        print("  by hour:", {int(k): (len(g), round(pf(g.pnl.to_numpy()), 2)) for k, g in s.groupby(9 + (s.m + 15) // 60)})
        top = s.pnl.sort_values(ascending=False).to_numpy()
        print(f"  PF without its 3 best trades: {pf(top[3:]):.2f}")
    # what drives it: permutation importance of a model trained on all in-sample rows
    tr = df[df.d <= date(2025, 3, 31)]
    for side in ("ce", "pe"):
        lab = f"pnl_{side}_eod"; x = tr[tr[lab].notna()]
        clf = HistGradientBoostingClassifier(random_state=0, **R.CFGS["base"]).fit(x[W.FEATS], (x[lab] > 0).astype(int))
        pi = permutation_importance(clf, x[W.FEATS].iloc[::5], (x[lab] > 0).astype(int).iloc[::5], n_repeats=3, random_state=0)
        imp = pd.Series(pi.importances_mean, index=W.FEATS).sort_values(ascending=False)
        print(f"\nfeature importance ({side}):", imp.head(8).round(4).to_dict())

if __name__ == "__main__":
    main()
