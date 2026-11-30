"""Monthly cross-sectional momentum on NSE cash equities, Rs 50,000 (round 8b).

Each month's first session t (signal on t's close, trades at t+1's open):
* universe: top N by 60-session median traded value (known at t);
* score: total return from t-L to t-21 (skip the latest month);
* optional filters: stock above its 200-day average; market (NIFTYBEES) above
  its 200-day average (else hold cash);
* hold the top k; with buffer b, a holding is kept while it ranks within k*b,
  so only names that fall out are sold. Equal Rs 50,000 / k per name.
Trade P&L = sell-buy with slippage and full delivery charges (equity.py).
"""
from __future__ import annotations

import itertools
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import equity as E

IS = ("2017-07-01", "2022-12-31")
OOS = ("2023-01-01", "2026-08-05")
CAP = 50_000.0


def simulate(p, k=3, N=100, L=252, sma_f=True, mkt_f=True, buf=1.0, start=None, end=None, whole=False, slip=None):
    C, O = p.C, p.O
    T, _ = C.shape
    s200 = E.sma(C, 200)
    nb = p.syms.index("NIFTYBEES")
    mkt_up = C[:, nb] > s200[:, nb]
    reb = np.where(np.r_[True, p.dates[1:].month != p.dates[:-1].month])[0]
    t0 = np.searchsorted(p.dates, pd.Timestamp(start)); t1 = np.searchsorted(p.dates, pd.Timestamp(end), side="right")
    hold = {}            # j -> (entry_t, buy_px, qty)
    trades = []
    pos_rs = CAP / k

    def sell(j, t_exec):
        et, bp, q = hold.pop(j)
        px = O[t_exec, j]
        if not np.isfinite(px):
            back = t_exec - 1
            while back > et and not np.isfinite(C[back, j]):
                back -= 1
            px = C[back, j]
        sl = E.SLIP if slip is None else slip
        e, x = bp * (1 + sl), px * (1 - sl)
        trades.append((p.dates[et], p.dates[t_exec], p.syms[j], e, x, (x - e) * q - E.charges(e, x, q)))

    for t in reb:
        if t < max(t0, L + 5) or t >= min(t1, T - 1):
            continue
        mom = C[t - 21] / C[t - L] - 1
        ok = (p.rank[t] <= N) & np.isfinite(mom) & np.isfinite(O[t + 1])
        if whole:   # at least one whole share must fit in a position
            ok &= C[t] <= pos_rs
        if sma_f:
            ok &= C[t] > s200[t]
        order = np.argsort(-np.where(ok, mom, -np.inf))
        ranked = [j for j in order if ok[j]]
        if mkt_f and not mkt_up[t]:
            target = []
        else:
            keep_zone = set(ranked[: int(round(k * buf))])
            target = [j for j in hold if j in keep_zone]
            for j in ranked:
                if len(target) >= k:
                    break
                if j not in target:
                    target.append(j)
        for j in list(hold):
            if j not in target:
                sell(j, t + 1)
        for j in target:
            if j not in hold:
                bp = O[t + 1, j]
                q = pos_rs / (bp * (1 + E.SLIP))
                if whole:
                    q = float(np.floor(q))
                    if q < 1:
                        continue
                hold[j] = (t + 1, bp, q)
    # close what is left at the period end
    last = min(t1, T - 1) - 1
    for j in list(hold):
        sell(j, last)
    return trades


def portfolio_stats(trades, start, end):
    s = E.stats(trades)
    if not trades:
        return s
    years = (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25
    s["ret%/yr"] = round(100 * s["net"] / CAP / years, 1)
    return s


def job(a):
    prm = a
    p = E.panel()
    out = dict(prm)
    for tag, (s0, s1) in (("is", IS), ("oos", OOS)):
        st = portfolio_stats(simulate(p, start=s0, end=s1, **prm), s0, s1)
        for kk in ("n", "pf", "pf_ex3", "win%", "net", "dd", "ret%/yr"):
            out[f"{tag}_{kk}"] = st.get(kk, 0)
    return out


def main():
    J = [dict(k=k, N=N, L=L, sma_f=sf, mkt_f=mf, buf=b) for k, N, L, sf, mf, b in
         itertools.product([3, 5], [100, 200], [126, 252], [True, False], [True, False], [1.0, 2.0])]
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(job, J))
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    df = df.sort_values("is_pf", ascending=False)
    print(df.to_string(index=False))
    print(f"\nsettings: {len(df)} | IS PF>1.3: {(df.is_pf>1.3).sum()} | IS&OOS PF>1.3: {((df.is_pf>1.3)&(df.oos_pf>1.3)).sum()} | "
          f"median PF IS {df.is_pf.median():.2f} OOS {df.oos_pf.median():.2f}")
    df.to_csv(f"{E.D.DATA}/cache/momentum_grid.csv", index=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
