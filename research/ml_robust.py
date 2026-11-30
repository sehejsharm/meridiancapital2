"""Robustness of the walk-forward classifier: model settings, seeds, training
pool; bootstrap intervals on held-back PF."""
from __future__ import annotations
from datetime import date
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from research import ml_walkforward as W
from research.study_features import PER, pf

CFGS = {"base": dict(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0, min_samples_leaf=200),
        "shallow": dict(max_depth=2, learning_rate=0.05, max_iter=300, l2_regularization=1.0, min_samples_leaf=300),
        "deeper": dict(max_depth=4, learning_rate=0.03, max_iter=300, l2_regularization=2.0, min_samples_leaf=150)}

def walk(df, cfg, seed, pool="both", horizon="eod"):
    out = df[["sym", "d", "m", "month"]].copy(); out["p_ce"] = np.nan; out["p_pe"] = np.nan
    for mo in sorted(df.month.unique()):
        if mo < pd.Period("2022-06", "M"):
            continue
        tr = df[df.month < mo]
        if pool == "sensex":
            tr = tr[tr.is_sensex == 1]
            if len(tr) < 3000:
                continue
        te = df.month == mo
        for side in ("ce", "pe"):
            lab = f"pnl_{side}_{horizon}"; t = tr[tr[lab].notna()]
            clf = HistGradientBoostingClassifier(random_state=seed, **cfg)
            clf.fit(t[W.FEATS], (t[lab] > 0).astype(int))
            out.loc[te, f"p_{side}"] = clf.predict_proba(df.loc[te, W.FEATS])[:, 1]
    return out

def boot(x, n=2000, seed=0):
    rng = np.random.default_rng(seed)
    if len(x) < 10: return (np.nan, np.nan)
    v = [pf(rng.choice(x, len(x))) for _ in range(n)]
    return tuple(np.round(np.nanquantile(v, [0.05, 0.95]), 2))

def main():
    df = W.load()
    rows = []
    for name, cfg in CFGS.items():
        for seed in (0, 1):
            for pool in ("both", "sensex"):
                if pool == "sensex" and (name != "base" or seed != 0):
                    continue
                pred = walk(df, cfg, seed, pool)
                for tau in (0.45, 0.50, 0.55, 0.60):
                    t = W.trades(df, pred, tau)
                    r = {"cfg": name, "seed": seed, "pool": pool, "tau": tau}
                    for sym, (is_, oos) in PER.items():
                        for tag, (a, b) in (("is", (date(2022, 6, 1), is_[1])), ("oos", oos)):
                            s = t[(t.sym == sym) & (t.d >= a) & (t.d <= b)].pnl.to_numpy()
                            r[f"{sym[:2]}_{tag}_n"], r[f"{sym[:2]}_{tag}_pf"] = len(s), round(pf(s), 2) if len(s) else 0
                            if tag == "oos": r[f"{sym[:2]}_oos_ci90"] = boot(s)
                    rows.append(r)
                print(name, seed, pool, "done", flush=True)
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
    print(pd.DataFrame(rows).to_string(index=False))

if __name__ == "__main__":
    main()
