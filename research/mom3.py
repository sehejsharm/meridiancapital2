"""Round 15: optimising the momentum + gold strategy without rebalance-day luck.

Finding that drives this round: the round-12/13 strategy rebalances on the first trading day of the month,
and that day turned out to be one of its best. Over all 19 possible rebalance days the 2018-26 Calmar
averages 1.56 (range 1.06-2.52) instead of 2.11. So every change here is scored by its average over five
rebalance days (offsets 0, 4, 8, 12, 16 trading days into the month), and the deployable version splits
the capital into tranches that rebalance on different days, which removes the luck instead of picking it.

Protocol: blocks are screened one at a time on 2018-07..2022-12 (offset-averaged Calmar); a change is kept
only if it also does not lower the offset-averaged Calmar on 2023-01..2026-08 (seen in earlier rounds, so
no longer a clean holdout) and over the whole period. A forward check on data after 2026-08-05, which no
round has seen, is in `forward.py`.

Data fix found here: about 29 ETFs (liquid funds such as LIQUIDCASE, gold, silver and index ETFs) rank among
the 300 most traded symbols and were eligible as "stocks". Return / volatility makes a liquid fund look like
the best momentum stock, so LIQUIDCASE was bought three times after 2023. `stocks_only=True` (mom2.py)
removes them by name, by tracking an ETF (return correlation > 0.95) or by near-zero volatility.
"""
from __future__ import annotations

import json
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom2_study as S

ROOT = "/home/user/meridian_data"
OFFS = (0, 4, 8, 12, 16)
PER = {"is": (M.START, M.IS_END), "oos": M.OOS, "full": (M.START, M.OOS[1])}
BASE = dict(S.FINAL, gold_core=0.2)   # round 13/14 reference


def robust(cfg, offs=OFFS):
    """Mean and min over rebalance offsets of each period's metrics (fresh Rs 50,000 per period)."""
    out = {}
    for tag, (a, b) in PER.items():
        ms = []
        for o in offs:
            e, p = M.sim(dict(cfg, reb_off=o), a, b)
            ms.append(M.metrics(e, p))
        df = pd.DataFrame(ms)
        for k in ("cagr%", "maxdd%", "calmar", "sharpe", "pf"):
            out[f"{tag}_{k}"] = round(float(df[k].mean()), 2)
        out[f"{tag}_calmar_min"] = round(float(df["calmar"].min()), 2)
        out[f"{tag}_trades"] = int(df["trades"].mean())
    return out


def _job(cfg):
    try:
        return dict(cfg=json.dumps(cfg), **robust(dict(BASE_CUR, **cfg)))
    except Exception as ex:  # noqa: BLE001
        return dict(cfg=json.dumps(cfg), err=repr(ex)[:120])


BASE_CUR = dict(BASE)


def run(chs, base, name):
    global BASE_CUR
    BASE_CUR = dict(base)
    M.D()
    for sc, L, sk in {(base["score"], base["L"], base["skip"])} | {(c.get("score", base["score"]), c.get("L", base["L"]),
                                                                     c.get("skip", base["skip"])) for c in chs}:
        M.score_mat(sc, L, sk)
    with Pool(4) as pool:
        rows = pool.map(_job, chs, chunksize=1)
    df = pd.DataFrame(rows)
    df.to_csv(f"{ROOT}/{name}.csv", index=False)
    return df


BLOCKS = {
    "score": [dict(score=s, L=L, skip=sk) for s in ("ramom", "ramom_ens", "resmom", "clenow", "mom")
              for L in (126, 189, 252) for sk in (21,) if not (s in ("clenow", "ramom_ens") and L != 252)]
             + [dict(score="ramom", L=252, skip=0), dict(score="resmom", L=252, skip=0)],
    "k_buf": [dict(k=k, buf=b) for k in (3, 4, 5, 6, 8) for b in (1.5, 2.0, 3.0, 4.0)],
    "reb": [dict(reb="2W"), dict(reb="W")],
    "smooth": [dict(id_max=x) for x in (0.0, -0.02, -0.05, -0.08)],
    "volcap": [dict(volcap=x) for x in (0.35, 0.45, 0.6)],
    "corr": [dict(corr_cap=x) for x in (0.5, 0.6, 0.7)],
    "gold": [dict(gold_core=x) for x in (0.0, 0.1, 0.3, 0.4)] + [dict(off_liq=0.5), dict(off="LIQUIDBEES")],
    "stop": [dict(stop=None), dict(stop=["pct", 0.15]), dict(stop=["pct", 0.2]), dict(stop=["pct", 0.3]),
             dict(stop=["atr", 4.0])],
    "sma_exit": [dict(sma_exit=None), dict(sma_exit=50), dict(sma_exit=200)],
    "regime": [dict(bthr=(0.45, 0.55)), dict(bthr=(0.4, 0.5)), dict(bthr=(0.55, 0.45)), dict(bsma=100),
               dict(regime="both"), dict(regime="sma200")],
    "filters": [dict(absmom=False), dict(sma_f=None), dict(sma_f=100), dict(sizing="eq"), dict(N=100), dict(N=300)],
}


def stage_a():
    chs = [{}] + [c for v in BLOCKS.values() for c in v]
    df = run(chs, BASE, "round15_A")
    show(df)
    return df


def show(df, n=None):
    pd.set_option("display.width", 250)
    cols = ["cfg", "is_calmar", "is_calmar_min", "oos_calmar", "oos_calmar_min", "full_calmar", "full_cagr%",
            "full_maxdd%", "full_sharpe", "full_pf", "full_trades"]
    d = df.sort_values("is_calmar", ascending=False)
    print(d[cols].head(n).to_string(index=False) if n else d[cols].to_string(index=False))




def stage_b():
    import itertools
    chs = []
    for k, buf, g, sk, idm, reb, am in itertools.product((3, 4), (2.0, 3.0), (0.2, 0.3, 0.4), (0, 21), (None, 0.0),
                                                         ("M", "W"), (True, False)):
        chs.append(dict(k=k, buf=buf, gold_core=g, skip=sk, id_max=idm, reb=reb, absmom=am))
    df = run(chs, BASE, "round15_B")
    show(df, 40)
    return df




R15 = dict(BASE, k=3, buf=3.0, gold_core=0.35, absmom=False, stocks_only=True)   # round 15 pick: centre of the k=3 plateau
REF = dict(BASE, stocks_only=True)                                                   # round 13 rules, ETFs excluded


def tranches(cfg, n, start, end, brk=None):
    """Split the capital into n books rebalancing on staggered days of the month; sum of their equity."""
    offs = [round(i * 20 / n) for i in range(n)]
    curves, pn = [], []
    for o in offs:
        c = dict(cfg, reb_off=o, cap=M.CAP / n)
        if brk is not None:
            c["brk"] = brk
        e, p = M.sim(c, start, end)
        curves.append(e)
        pn.append(p)
    return pd.concat(curves, axis=1).ffill().sum(axis=1), np.concatenate(pn)


def stage_d():
    rows = []
    for name, cfg in (("reference (round 13)", REF), ("round 15", R15)):
        for n in (1, 2, 3, 4):
            for brk in (20.0, 0.0):
                r = {"strategy": name, "tranches": n, "brokerage": brk}
                for tag, (a, b) in PER.items():
                    e, p = tranches(cfg, n, a, b, brk)
                    m = M.metrics(e, p)
                    r.update({f"{tag}_{k}": m[k] for k in ("cagr%", "maxdd%", "calmar", "sharpe", "pf")})
                rows.append(r)
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    print(df.to_string(index=False))
    return df


if __name__ == "__main__":
    {"a": stage_a, "b": stage_b, "d": stage_d}[sys.argv[1]]()
