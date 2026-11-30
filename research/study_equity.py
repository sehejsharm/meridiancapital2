"""Round 8: daily equity frameworks on NSE cash stocks (delivery), Rs 50k.
In-sample Jul 2017 - Dec 2022; held back Jan 2023 - Aug 2026."""
from __future__ import annotations

import itertools
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import equity as E

IS = ("2017-07-01", "2022-12-31")
OOS = ("2023-01-01", "2026-08-05")


def setup():
    p = E.panel()
    C = p.C
    nb = p.syms.index("NIFTYBEES")
    mkt_up = (C[:, nb] > E.sma(C[:, nb:nb + 1], 200)[:, 0])
    return p, {"sma200": E.sma(C, 200), "sma5": E.sma(C, 5), "rsi2": E.rsi(C, 2), "mkt_up": mkt_up}


P, X = None, None


def init():
    global P, X
    P, X = setup()


def run(args):
    fam, prm = args
    p, x = P, X
    C, O = p.C, p.O
    T, N = C.shape
    univ = p.rank <= prm.get("N", 100)
    mkt = x["mkt_up"][:, None] if prm.get("mkt") else np.ones((T, 1), bool)
    if fam == "RSI2":
        mask = univ & (C > x["sma200"]) & (x["rsi2"] < prm["lvl"]) & mkt
        score = x["rsi2"]
        def ex(t, j, et):
            return "open" if C[t, j] > x["sma5"][t, j] else None
        hold = prm.get("hold", 10)
    elif fam == "REV5":
        r5 = C / np.vstack([np.full((5, N), np.nan), C[:-5]]) - 1
        reb = np.zeros(T, bool); reb[::5] = True
        mask = univ & (C > x["sma200"]) & mkt & reb[:, None] & np.isfinite(r5)
        score = r5
        ex = lambda t, j, et: None
        hold = 5
    elif fam == "HI52":
        hi = pd.DataFrame(C).rolling(250, min_periods=200).max().to_numpy()
        r126 = C / np.vstack([np.full((126, N), np.nan), C[:-126]]) - 1
        reb = np.r_[True, p.dates[1:].month != p.dates[:-1].month]
        mask = univ & (C >= prm["near"] * hi) & (r126 > 0) & mkt & reb[:, None]
        score = -(C / hi)
        ex = lambda t, j, et: None
        hold = 21
    elif fam == "MOM":
        mom = np.vstack([np.full((252, N), np.nan), C[:-252]])
        mom = np.vstack([np.full((21, N), np.nan), C[:-21]]) / mom - 1
        reb = np.r_[True, p.dates[1:].month != p.dates[:-1].month]
        mask = univ & np.isfinite(mom) & mkt & reb[:, None] & (C > x["sma200"])
        score = -mom
        ex = lambda t, j, et: None
        hold = 21
    elif fam == "DON":
        hiN = pd.DataFrame(C).shift(1).rolling(prm["n"], min_periods=prm["n"]).max().to_numpy()
        loM = pd.DataFrame(C).shift(1).rolling(prm["m"], min_periods=prm["m"]).min().to_numpy()
        mask = univ & (C > hiN) & mkt
        score = -(C / hiN)
        def ex(t, j, et):
            return "open" if C[t, j] < loM[t, j] else None
        hold = 60
    elif fam == "GAP":
        nxt = np.vstack([O[1:], np.full((1, N), np.nan)])
        gap = nxt / C - 1
        mask = univ & (C > x["sma200"]) & (gap < -prm["g"]) & mkt
        score = gap
        ex = lambda t, j, et: "close" if t >= et else None
        hold = 0
    out = {"fam": fam, **{k: v for k, v in prm.items()}}
    for tag, (a, b) in (("is", IS), ("oos", OOS)):
        s = E.stats(E.simulate(p, mask, score, ex, hold, a, b))
        for k in ("n", "pf", "pf_ex3", "win%", "net", "dd"):
            out[f"{tag}_{k}"] = s.get(k, 0)
    return out


def jobs():
    J = []
    for N, lvl, mkt in itertools.product([100, 200], [5, 10], [False, True]):
        J.append(("RSI2", dict(N=N, lvl=lvl, mkt=mkt)))
    for N, mkt in itertools.product([100, 200], [False, True]):
        J.append(("REV5", dict(N=N, mkt=mkt)))
    for N, near, mkt in itertools.product([100, 200], [0.95, 0.9], [False, True]):
        J.append(("HI52", dict(N=N, near=near, mkt=mkt)))
    for N in (100, 200):
        J.append(("MOM", dict(N=N, mkt=True)))
    for N, (n, m), mkt in itertools.product([100, 200], [(50, 20), (20, 10)], [False, True]):
        J.append(("DON", dict(N=N, n=n, m=m, mkt=mkt)))
    for N, g, mkt in itertools.product([100, 200], [0.02, 0.03], [False, True]):
        J.append(("GAP", dict(N=N, g=g, mkt=mkt)))
    return J


def main():
    with Pool(4, initializer=init) as pool:
        df = pd.DataFrame(pool.map(run, jobs()))
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    print(df.to_string(index=False))
    df.to_csv(f"{E.D.DATA}/cache/study_equity.csv", index=False)


if __name__ == "__main__":
    main()
