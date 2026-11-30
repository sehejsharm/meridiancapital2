"""Stage 2: joint search (entry x contract x exit), ranked on in-sample only.

Selection rule, fixed before the run:
  in-sample (realistic fill): n >= 100, PF >= 1.3, PF without the 3 best trades
  >= 1.15, at least 3 of 4 half-years with PF > 1; ranked by a robustness score =
  the median in-sample PF over the setting's one-step exit neighbours. The
  held-back period is reported for the ranked list, never used to rank it.
"""
from __future__ import annotations

import itertools
import sys
import time
from datetime import date

import numpy as np
import pandas as pd

from research import data as D, opt_kernel as K, opt_paths as OP
from research.opt_eval import EXCH, kernel
from research.runner import LOT

IS = (date(2023, 8, 1), date(2025, 3, 31))
OOS = (date(2025, 4, 1), date(2026, 7, 2))

GRID = {
    "stop": [0.2, 0.3, 0.4, 0.5],
    "arm": [0.15, 0.25, 9.0],
    "trail": ["off", "gk", "flat30", "wide"],
    "late": ["off", "120_30", "180_40"],
    "tp": [9.0, 0.4, 0.8, 1.5],
    "brk": ["off", "gk", "k2"],
    "hold": [9999, 60, 120],
    "force": [354, 324],
}
TRAILS = {"off": dict(trail_on=9.0, trail_start=0.2, trail_end=0.2, narrow_min=0),
          "gk": dict(trail_on=0.20, trail_start=0.275, trail_end=0.20, narrow_min=180),
          "flat30": dict(trail_on=0.30, trail_start=0.30, trail_end=0.30, narrow_min=0),
          "wide": dict(trail_on=0.50, trail_start=0.40, trail_end=0.25, narrow_min=120)}
LATES = {"off": dict(late_after=99999, late_frac=0.4), "120_30": dict(late_after=120, late_frac=0.30),
         "180_40": dict(late_after=180, late_frac=0.40)}
BRKS = {"off": dict(failed_k=0.0, reverse_on=0), "gk": dict(failed_k=1.0, reverse_on=1), "k2": dict(failed_k=2.0, reverse_on=1)}


def exit_grid(fill=0):
    keys = list(GRID)
    rows, P = [], []
    for vals in itertools.product(*[GRID[k] for k in keys]):
        g = dict(zip(keys, vals))
        kw = dict(fill=fill, stop=g["stop"], arm=g["arm"], tp_frac=g["tp"], max_hold=g["hold"], force_bar=g["force"],
                  runner_at=0.90 if g["trail"] != "off" else 9.0, runner_gap=0.10)
        kw.update(TRAILS[g["trail"]]); kw.update(LATES[g["late"]]); kw.update(BRKS[g["brk"]])
        rows.append(g)
        P.append(K.default_params(**kw))
    return pd.DataFrame(rows), np.stack(P)


def pf_rows(net):
    """PF per column of a [n, k] matrix."""
    w = np.where(net > 0, net, 0).sum(0)
    l = -np.where(net <= 0, net, 0).sum(0)
    return np.where(l > 0, w / np.maximum(l, 1e-9), np.where(w > 0, 99.0, 0.0))


def evaluate(ps, px, rs, P, fill=0):
    lot, ex = LOT[ps.sym], EXCH[D.EXCHANGE[ps.sym]]
    days = np.array(ps.days)
    in_is = np.array([IS[0] <= d <= IS[1] for d in days])
    in_oos = np.array([OOS[0] <= d <= OOS[1] for d in days])
    half = np.array([f"{d.year}H{1 + (d.month > 6)}" for d in days])
    raw_all = ps.raw_r if fill == 0 else ps.raw_c
    out = []
    for key, s in ps.sets.items():
        res = {"key": key}
        for name, mask in (("is", in_is), ("oos", in_oos)):
            di = np.where((s >= 0) & mask)[0]
            pi = s[di]
            if len(pi) == 0:
                res[name] = None
                continue
            ok = rs[pi] > 0                       # [n, k]
            net = K.net_per_lot(raw_all[pi][:, None], px[pi], lot, ex)
            net = np.where(ok, net, 0.0)
            n = ok.sum(0)
            pf = pf_rows(net)
            srt = -np.sort(-net, axis=0)
            ex3 = pf_rows(srt[3:])
            hs = sorted(set(half[di]))
            hpos = np.zeros(net.shape[1], int)
            for h in hs:
                hpos += (pf_rows(net[half[di] == h]) > 1).astype(int)
            res[name] = dict(n=n, pf=pf, ex3=ex3, net=net.sum(0), hpos=hpos, nh=len(hs))
        out.append(res)
    return out


def main(sym="SENSEX"):
    t = time.time()
    ps = OP.build(sym, lookbacks=(60, 90, 120), clearances=(0.0, 0.0005, 0.001), starts=(59, 89, 119), ends=(194, 284),
                  filters=("none", "twap", "gapdir"), dte_windows=((2, 6), (1, 6), (0, 6)), offsets=(1, 2, 3, 4))
    print("paths", ps.O.shape, "sets", len(ps.sets), "build s", round(time.time() - t))
    G, P = exit_grid(0)
    print("exit settings", len(G))
    t = time.time()
    px, rs, xm = kernel(ps, P)
    print("kernel s", round(time.time() - t))
    del xm
    t = time.time()
    res = evaluate(ps, px, rs, P, 0)
    print("eval s", round(time.time() - t))
    # candidates passing the in-sample rule
    cand = []
    codes = np.stack([pd.factorize(G[k])[0] for k in GRID], axis=1)
    lookup = {tuple(row): j for j, row in enumerate(codes)}
    sizes = [len(GRID[k]) for k in GRID]
    NB = []
    for j, row in enumerate(codes):
        lst = []
        for a_, sz in enumerate(sizes):
            for v in range(sz):
                if v != row[a_]:
                    r2 = row.copy(); r2[a_] = v
                    lst.append(lookup[tuple(r2)])
        NB.append(np.array(lst))
    for r in res:
        a = r["is"]
        if a is None:
            continue
        mask = (a["n"] >= 100) & (a["pf"] >= 1.3) & (a["ex3"] >= 1.15) & (a["hpos"] >= max(3, a["nh"] - 1))
        for j in np.where(mask)[0]:
            # one-step exit neighbours: same settings except one grid key changed
            nb = a["pf"][NB[j]]
            o = r["oos"]
            cand.append({"entry": r["key"][0], "contract": r["key"][1], **G.iloc[j].to_dict(), "j": j,
                         "is_n": int(a["n"][j]), "is_pf": round(float(a["pf"][j]), 3), "is_ex3": round(float(a["ex3"][j]), 3),
                         "is_h": f"{a['hpos'][j]}/{a['nh']}", "robust": round(float(np.median(nb)), 3),
                         "oos_n": int(o["n"][j]) if o else 0, "oos_pf": round(float(o["pf"][j]), 3) if o else 0,
                         "oos_ex3": round(float(o["ex3"][j]), 3) if o else 0, "oos_h": f"{o['hpos'][j]}/{o['nh']}" if o else ""})
    cdf = pd.DataFrame(cand)
    total = len(res) * len(G)
    print(f"variants evaluated: {total:,} | pass in-sample rule: {len(cdf):,}")
    if len(cdf):
        cdf = cdf.sort_values(["robust", "is_pf"], ascending=False)
        cdf.to_csv(f"{D.DATA}/cache/stage2_{sym}.csv", index=False)
        pd.set_option("display.width", 340); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 40)
        print(cdf.head(30).to_string(index=False))
        top = cdf.head(200)
        print(f"\nheld-back PF of the top 200 by in-sample robustness: median {top.oos_pf.median():.2f}, "
              f"share > 1.3: {(top.oos_pf > 1.3).mean():.2f}, share > 1.0: {(top.oos_pf > 1).mean():.2f}")
        print(f"held-back PF of all passing: median {cdf.oos_pf.median():.2f}, share > 1.3: {(cdf.oos_pf > 1.3).mean():.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
