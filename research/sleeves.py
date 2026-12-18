"""Round 13: raise CAGR / max drawdown by combining sleeves that do not fall together.

Diagnosis (round 12 rules): of nine drawdowns deeper than 8% in Jul 2018 - Aug 2026, only Feb-Mar 2020 was a
market crash; the others came while NIFTY was flat or rising (momentum names reversing in a 4-stock book), so
market filters cannot remove them. Sleeves: momentum variants from the round-12 plateau that turn over at
different times, and a gold sleeve. Each sleeve is a separate sub-account with its own share of the Rs 50,000
(whole shares, its own charges); the account is their sum, with no transfers between sleeves.

Gold sleeve: GOLDBEES while it closes above its 200-day SMA, else LIQUIDBEES (LIQUIDBEES' price is flat; its
daily dividend is paid in units and is not credited here, so parked money earns 0 -- conservative), or plain
GOLDBEES buy-and-hold. Switches at the next open, 0.1% slippage and full delivery charges.
Selection: weights and sleeves chosen on Jul 2018 - Dec 2022 by CAGR / max drawdown, with PF > 1.2 and
Sharpe > 1; held back Jan 2023 - Aug 2026 evaluated once.
"""
from __future__ import annotations

import itertools
import json
import sys
from functools import lru_cache

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom2_study as S

PERIODS = {"is": (M.START, M.IS_END), "oos": M.OOS}
MOM = {
    "A_L252_k4": dict(S.FINAL),
    "B_L126_k4": dict(S.FINAL, L=126),
    "C_L252_k8": dict(S.FINAL, k=8),
    "D_core5": dict(S.CORE5),
    # ETF rotation, the in-sample best of a 96-setting grid (round 13): broad assets + sector ETFs, 3-month
    # volatility-adjusted momentum, top 3 above their 200-day SMA, inverse-volatility weights, else LIQUIDBEES
    "R_rot": dict(uni=M.ASSETS_SECT, score="ramom", L=63, skip=0, k=3, buf=1.0, sma_f=200, absmom=False, regime=None,
                  off="LIQUIDBEES", sizing="ivol", stop=None, sma_exit=None, vt=None),
}


def gold_sleeve(cap, start, end, trend=True, slip=0.001):
    d = M.D()
    dates, C, O = d["dates"], d["C"], d["O"]
    g, lq = d["syms"].index("GOLDBEES"), d["syms"].index("LIQUIDBEES")
    Cg, Og = pd.Series(C[:, g]).ffill().to_numpy(), pd.Series(O[:, g]).ffill().to_numpy()
    Cl = pd.Series(C[:, lq]).ffill().to_numpy()
    t0 = int(np.searchsorted(dates, pd.Timestamp(start)))
    t1 = int(np.searchsorted(dates, pd.Timestamp(end), side="right")) - 1
    cash, q, basis, pnls = cap, 0, 0.0, []
    want = None
    eq = []
    for t in range(t0, t1 + 1):
        if want is not None:                       # execute at today's open
            if want and q == 0:
                fpx = Og[t] * (1 + slip)
                q = int((cash - 30) // (fpx * 1.0012))
                turn = q * fpx
                cost = turn + M.charges(turn, False, 20.0)
                cash -= cost
                basis = cost
            elif not want and q > 0:
                turn = q * Og[t] * (1 - slip)
                pro = turn - M.charges(turn, True, 20.0)
                cash += pro
                pnls.append(pro - basis)
                q, basis = 0, 0.0
            want = None
        eq.append(cash + q * Cg[t])                # parked cash is in LIQUIDBEES (flat price) = cash here
        hold_gold = bool(d["gold_up"][t]) if trend else True
        if t == t0 and not trend:
            hold_gold = True
        if hold_gold != (q > 0):
            want = hold_gold
    _ = Cl
    return pd.Series(eq, index=dates[t0:t1 + 1]), np.array(pnls)


@lru_cache(maxsize=None)
def sleeve(name, w, period):
    a, b = PERIODS[period]
    cap = M.CAP * w
    if name == "G_trend":
        return gold_sleeve(cap, a, b, True)
    if name == "G_hold":
        return gold_sleeve(cap, a, b, False)
    return M.sim(dict(MOM[name], cap=cap), a, b)


def combo(parts, period):
    """parts: list of (sleeve name, weight). Sum of the sleeves' equity curves and pooled trade P&L."""
    curves, pn = [], []
    for name, w in parts:
        if w <= 0:
            continue
        e, p = sleeve(name, round(w, 3), period)
        curves.append(e)
        pn.append(p)
    e = pd.concat(curves, axis=1).ffill().sum(axis=1)
    return e, np.concatenate(pn) if pn else np.array([])


def grid3():
    """Stock momentum A + rotation R + gold, weights in steps of 0.1."""
    out = []
    for wa in np.arange(0.3, 1.01, 0.1):
        for wr in np.arange(0.0, 1.0 - wa + 1e-9, 0.1):
            wg = round(1 - wa - wr, 2)
            for gk in (["G_hold", "G_trend"] if wg > 0 else ["G_hold"]):
                out.append([("A_L252_k4", round(wa, 2)), ("R_rot", round(wr, 2)), (gk, wg)])
    return out


def main3():
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 120)
    rets = pd.DataFrame({n: sleeve(n, 1.0, "is")[0].pct_change() for n in ["A_L252_k4", "R_rot", "G_hold"]}).dropna()
    print("In-sample correlations:\n", rets.corr().round(2).to_string())
    df = pd.DataFrame([evaluate(p) for p in grid3()])
    df.to_csv(f"{M.E.D.DATA}/cache/round13_sleeves3.csv", index=False)
    ok = df[(df.is_pf > 1.2) & (df.is_sharpe > 1)]
    cols = ["parts", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "is_calmar", "oos_pf", "oos_sharpe", "oos_cagr%", "oos_maxdd%", "oos_calmar"]
    print(f"{len(df)} combinations; in-sample Calmar >= 3: {(df.is_calmar >= 3).sum()}")
    print(ok.sort_values("is_calmar", ascending=False).head(12)[cols].to_string(index=False))


def grid():
    out = []
    singles = [[m] for m in MOM]
    pairs = [list(x) for x in itertools.combinations(MOM, 2)]
    for moms, wm, gk in itertools.product(singles + pairs, [0.5, 0.6, 0.7, 0.8, 0.9, 1.0], ["G_trend", "G_hold"]):
        parts = [(m, wm / len(moms)) for m in moms]
        if wm < 1.0:
            parts.append((gk, 1.0 - wm))
        elif gk == "G_hold":
            continue
        out.append(parts)
    return out


def evaluate(parts):
    row = {"parts": json.dumps([(n, round(w, 2)) for n, w in parts])}
    for tag in PERIODS:
        e, p = combo(parts, tag)
        row.update({f"{tag}_{k}": v for k, v in M.metrics(e, p).items()})
    return row


def main():
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 120)
    print("Single sleeves (full Rs 50,000 each):")
    for n in list(MOM) + ["G_trend", "G_hold"]:
        r = evaluate([(n, 1.0)])
        print(f"  {n:10s} IS CAGR {r['is_cagr%']:5.1f} DD {r['is_maxdd%']:6.1f} Calmar {r['is_calmar']:4.2f} | "
              f"OOS CAGR {r['oos_cagr%']:5.1f} DD {r['oos_maxdd%']:6.1f} Calmar {r['oos_calmar']:4.2f}")
    # correlation of daily returns between sleeves, in-sample
    rets = pd.DataFrame({n: sleeve(n, 1.0, "is")[0].pct_change() for n in list(MOM) + ["G_trend", "G_hold"]}).dropna()
    print("\nIn-sample daily-return correlations:\n", rets.corr().round(2).to_string())
    df = pd.DataFrame([evaluate(p) for p in grid()])
    df.to_csv(f"{M.E.D.DATA}/cache/round13_sleeves.csv", index=False)
    ok = df[(df.is_pf > 1.2) & (df.is_sharpe > 1)]
    print(f"\n{len(df)} combinations; in-sample Calmar >= 3: {(df.is_calmar >= 3).sum()}; held-back Calmar >= 3 (info): {(df.oos_calmar >= 3).sum()}")
    cols = ["parts", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "is_calmar", "oos_pf", "oos_sharpe", "oos_cagr%", "oos_maxdd%", "oos_calmar"]
    print("\nTop 12 by in-sample Calmar (PF > 1.2, Sharpe > 1):")
    print(ok.sort_values("is_calmar", ascending=False).head(12)[cols].to_string(index=False))


if __name__ == "__main__":
    main3() if sys.argv[1:] == ["3"] else main()
