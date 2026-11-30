"""Stage 3: the stage-2 grid on SENSEX and NIFTY; a setting must pass the
in-sample rule on BOTH before either held-back period is read.

Strikes are matched by moneyness: NIFTY 1/2/3 strikes in the money (50-pt
steps, ~0.2/0.4/0.6% at 25,000) pair with SENSEX 2/3/4 (100-pt steps,
~0.25/0.37/0.5% at 80,000).
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date

import numpy as np
import pandas as pd

from research import data as D, opt_kernel as K, opt_paths as OP, runner
from research.opt_eval import EXCH, kernel
from research.opt_stage2 import exit_grid, pf_rows
from research.runner import LOT

PERIODS = {"SENSEX": ((date(2023, 8, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
           "NIFTY": ((date(2021, 5, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 6, 30))),
           "BANKNIFTY": ((date(2021, 8, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2)))}
OFFSETS = {"SENSEX": (2, 3, 4), "NIFTY": (1, 2, 3), "BANKNIFTY": (1, 2, 3)}
ENTRY = dict(lookbacks=(60, 90, 120), clearances=(0.0, 0.0005, 0.001), starts=(59, 89, 119), ends=(194, 284),
             filters=("none", "twap", "gapdir"), dte_windows=((2, 6), (1, 6), (0, 6)))


def stats_arrays(sym: str):
    out_path = os.path.join(D.DATA, "cache", f"stage3_{sym}.npz")
    if os.path.exists(out_path):
        z = np.load(out_path, allow_pickle=True)
        return {k: z[k] for k in z.files}
    use_next = sym != "BANKNIFTY"   # monthly contracts: only the expiry week has near-the-money data
    if use_next:
        runner.build_cache(sym, skip=1)
    t = time.time()
    ps = OP.build(sym, offsets=OFFSETS[sym], use_next=use_next, **ENTRY)
    print(sym, "paths", ps.O.shape, "build s", round(time.time() - t), flush=True)
    G, P = exit_grid(0)
    t = time.time()
    px, rs, xm = kernel(ps, P)
    del xm
    print(sym, "kernel s", round(time.time() - t), flush=True)
    lot, ex = LOT[sym], EXCH[D.EXCHANGE[sym]]
    days = np.array(ps.days)
    (a0, a1), (b0, b1) = PERIODS[sym]
    masks = {"is": np.array([a0 <= d <= a1 for d in days]), "oos": np.array([b0 <= d <= b1 for d in days])}
    half = np.array([f"{d.year}H{1 + (d.month > 6)}" for d in days])
    keys = list(ps.sets)
    S, J = len(keys), len(G)
    res = {}
    for name in masks:
        for f, dt in (("n", np.int16), ("pf", np.float32), ("ex3", np.float32), ("hpos", np.int8), ("net", np.float32)):
            res[f"{name}_{f}"] = np.zeros((S, J), dt)
        res[f"{name}_nh"] = np.zeros(S, np.int8)
    t = time.time()
    for si, key in enumerate(keys):
        s = ps.sets[key]
        for name, mask in masks.items():
            di = np.where((s >= 0) & mask)[0]
            if len(di) == 0:
                continue
            pi = s[di]
            ok = rs[pi] > 0
            net = np.where(ok, K.net_per_lot(ps.raw_r[pi][:, None], px[pi], lot, ex), 0.0)
            res[f"{name}_n"][si] = ok.sum(0)
            res[f"{name}_pf"][si] = pf_rows(net)
            res[f"{name}_ex3"][si] = pf_rows(-np.sort(-net, axis=0)[3:])
            res[f"{name}_net"][si] = net.sum(0)
            hs = sorted(set(half[di]))
            res[f"{name}_nh"][si] = len(hs)
            hp = np.zeros(J, np.int8)
            for h in hs:
                hp += (pf_rows(net[half[di] == h]) > 1).astype(np.int8)
            res[f"{name}_hpos"][si] = hp
    print(sym, "eval s", round(time.time() - t), flush=True)
    res["keys"] = np.array([repr(k) for k in keys])
    np.savez(out_path, **res)
    return res


def passes(r, a="is"):
    return ((r[f"{a}_n"] >= 100) & (r[f"{a}_pf"] >= 1.3) & (r[f"{a}_ex3"] >= 1.15)
            & (r[f"{a}_hpos"] >= np.maximum(3, r[f"{a}_nh"][:, None] - 1)))


def main():
    rS = stats_arrays("SENSEX")
    rN = stats_arrays("NIFTY")
    kS = [eval(k) for k in rS["keys"]]
    kN = [eval(k) for k in rN["keys"]]
    # pair sets: same entry and expiry window, moneyness-matched strikes
    off_map = dict(zip(OFFSETS["NIFTY"], OFFSETS["SENSEX"]))
    iN = {k: i for i, k in enumerate(kN)}
    pairs = []
    for si, (entry, (dte, off)) in enumerate(kS):
        noff = [n for n, s_ in off_map.items() if s_ == off]
        if noff and (entry, (dte, noff[0])) in iN:
            pairs.append((si, iN[(entry, (dte, noff[0]))]))
    G, _ = exit_grid(0)
    pS, pN = passes(rS), passes(rN)
    rows = []
    for si, ni in pairs:
        both = np.where(pS[si] & pN[ni])[0]
        for j in both:
            rows.append({"entry": kS[si][0], "dte": kS[si][1][0], "off_S": kS[si][1][1], "off_N": kN[ni][1][1],
                         **G.iloc[j].to_dict(),
                         "S_is_n": int(rS["is_n"][si, j]), "S_is_pf": float(rS["is_pf"][si, j]), "N_is_n": int(rN["is_n"][ni, j]),
                         "N_is_pf": float(rN["is_pf"][ni, j]),
                         "S_oos_n": int(rS["oos_n"][si, j]), "S_oos_pf": float(rS["oos_pf"][si, j]), "S_oos_ex3": float(rS["oos_ex3"][si, j]),
                         "N_oos_n": int(rN["oos_n"][ni, j]), "N_oos_pf": float(rN["oos_pf"][ni, j]), "N_oos_ex3": float(rN["oos_ex3"][ni, j])})
    df = pd.DataFrame(rows)
    nS, nN = int(pS.sum()), int(pN.sum())
    print(f"pass in-sample: SENSEX {nS:,} | NIFTY {nN:,} | both (paired) {len(df):,} of {len(pairs) * len(G):,}")
    if len(df):
        df["is_min"] = df[["S_is_pf", "N_is_pf"]].min(axis=1)
        df = df.sort_values("is_min", ascending=False)
        df.to_csv(os.path.join(D.DATA, "cache", "stage3_both.csv"), index=False)
        pd.set_option("display.width", 340); pd.set_option("display.max_columns", 40)
        print(df.head(30).round(3).to_string(index=False))
        top = df.head(200)
        print(f"\ntop 200 by in-sample (worse market): held-back PF median SENSEX {top.S_oos_pf.median():.2f} "
              f"(>1.3: {(top.S_oos_pf > 1.3).mean():.2f}) | NIFTY {top.N_oos_pf.median():.2f} (>1.3: {(top.N_oos_pf > 1.3).mean():.2f})")
        print(f"all passing both: held-back PF median SENSEX {df.S_oos_pf.median():.2f} | NIFTY {df.N_oos_pf.median():.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
