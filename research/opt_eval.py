"""Scoring of trade sets x exit settings on in-sample / held-back periods."""
from __future__ import annotations
import numpy as np
from research import data as D, opt_kernel as K
from research.runner import LOT

EXCH = {"BSE": 0.000325, "NSE": 0.0003503}

def kernel(ps, P):
    return K.run_all(ps.O, ps.H, ps.L, ps.C, ps.IC, ps.day_of, ps.sig_m, ps.side, ps.brk, ps.far, ps.sig,
                     ps.em_r, ps.raw_r, ps.em_c, ps.raw_c, P)

def pf(x):
    w, l = x[x > 0].sum(), -x[x <= 0].sum()
    return w / l if l > 0 else (np.inf if w > 0 else 0.0)

def score(ps, setkey, px, rs, P, j, periods: dict, halves=True):
    """Stats for trade set `setkey` under exit setting j, per named period."""
    s = ps.sets[setkey]
    lot = LOT[ps.sym]; ex = EXCH[D.EXCHANGE[ps.sym]]
    days = ps.days
    out = {}
    for name, (a, b) in periods.items():
        di = np.array([i for i in range(len(days)) if s[i] >= 0 and a <= days[i] <= b], dtype=int)
        if len(di) == 0:
            out[name] = {"n": 0, "pf": 0.0}
            continue
        pi = s[di]
        ok = rs[pi, j] > 0
        raw = (ps.raw_r if P[j, 0] < 0.5 else ps.raw_c)[pi][ok]
        net = K.net_per_lot(raw, px[pi, j][ok], lot, ex)
        srt = np.sort(net)[::-1]
        r = {"n": int(ok.sum()), "pf": round(pf(net), 3), "net": round(float(net.sum())), "ex3": round(pf(srt[3:]), 3),
             "win": round(float((net > 0).mean() * 100), 1)}
        eq = np.cumsum(net); r["dd"] = round(float((eq - np.maximum.accumulate(np.concatenate([[0], eq]))[1:]).min()))
        if halves:
            dd = [days[i] for i in di[ok]]
            hk = np.array([f"{d.year}H{1 + (d.month > 6)}" for d in dd])
            hp = [pf(net[hk == h]) for h in sorted(set(hk))]
            r["h+"] = f"{sum(1 for v in hp if v > 1)}/{len(hp)}"
        out[name] = r
    return out
