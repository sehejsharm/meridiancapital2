"""Generic stage-3 style optimisation for any (symbol, data source, expiry
windows, periods). Saves per-(set, exit) statistics for in-sample / held-back."""
from __future__ import annotations
import os, time
import numpy as np
from research import data as D, opt_kernel as K, opt_paths as OP, runner
from research.opt_eval import EXCH, kernel
from research.opt_stage2 import exit_grid, pf_rows
from research.runner import LOT

def stats_arrays(name, sym, periods, entry, dte_windows, offsets, source="tm", max_days=7, use_next=True):
    out_path = os.path.join(D.DATA, "cache", f"gen_{name}.npz")
    if os.path.exists(out_path):
        z = np.load(out_path, allow_pickle=True)
        return {k: z[k] for k in z.files}
    for sk in ((0, 1) if use_next else (0,)):
        runner.build_cache(sym, source, sk, max_days=max_days)
    t = time.time()
    ps = OP.build(sym, dte_windows=dte_windows, offsets=offsets, use_next=use_next, source=source, max_days=max_days, **entry)
    print(name, "paths", ps.O.shape, "sets", len(ps.sets), "build s", round(time.time() - t), flush=True)
    G, P = exit_grid(0)
    t = time.time(); px, rs, xm = kernel(ps, P); del xm
    print(name, "kernel s", round(time.time() - t), flush=True)
    lot, ex = LOT[sym], EXCH[D.EXCHANGE[sym]]
    days = np.array(ps.days)
    (a0, a1), (b0, b1) = periods
    masks = {"is": np.array([a0 <= d <= a1 for d in days]), "oos": np.array([b0 <= d <= b1 for d in days])}
    half = np.array([f"{d.year}H{1 + (d.month > 6)}" for d in days])
    keys = list(ps.sets); S, J = len(keys), len(G)
    res = {}
    for nm in masks:
        for f, dt in (("n", np.int16), ("pf", np.float32), ("ex3", np.float32), ("hpos", np.int8), ("net", np.float32)):
            res[f"{nm}_{f}"] = np.zeros((S, J), dt)
        res[f"{nm}_nh"] = np.zeros(S, np.int8)
    t = time.time()
    for si, key in enumerate(keys):
        s = ps.sets[key]
        for nm, mask in masks.items():
            di = np.where((s >= 0) & mask)[0]
            if len(di) == 0:
                continue
            pi = s[di]; ok = rs[pi] > 0
            net = np.where(ok, K.net_per_lot(ps.raw_r[pi][:, None], px[pi], lot, ex), 0.0)
            res[f"{nm}_n"][si] = ok.sum(0); res[f"{nm}_pf"][si] = pf_rows(net)
            res[f"{nm}_ex3"][si] = pf_rows(-np.sort(-net, axis=0)[3:]); res[f"{nm}_net"][si] = net.sum(0)
            hs = sorted(set(half[di])); res[f"{nm}_nh"][si] = len(hs)
            hp = np.zeros(J, np.int8)
            for h in hs:
                hp += (pf_rows(net[half[di] == h]) > 1).astype(np.int8)
            res[f"{nm}_hpos"][si] = hp
    print(name, "eval s", round(time.time() - t), flush=True)
    res["keys"] = np.array([repr(k) for k in keys])
    np.savez(out_path, **res)
    return res

def passes(r, nmin=100, a="is"):
    return ((r[f"{a}_n"] >= nmin) & (r[f"{a}_pf"] >= 1.3) & (r[f"{a}_ex3"] >= 1.15)
            & (r[f"{a}_hpos"] >= np.maximum(1, r[f"{a}_nh"][:, None] - 1)))
