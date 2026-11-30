"""Ganesh Kavach v19.1 ported to SENSEX, with NIFTY as the baseline."""
from __future__ import annotations
from datetime import date
from multiprocessing import Pool
from research import gk_port as G
from research.sim import stats, by_period, frame

def ex3(tr):
    s = frame(tr).net.sort_values(ascending=False).to_numpy()[3:]
    return round(s[s > 0].sum() / -s[s <= 0].sum(), 2)

def job(a):
    sym, label, rules, fill, s0, s1, src = a
    tr = G.run(sym, rules, fill=fill, start=s0, end=s1, source=src)
    return (sym, label, fill, s0, s1, src, tr)

def report(res):
    for sym, label, fill, s0, s1, src, tr in res:
        st = stats(tr)
        print(f"\n{sym:6} {label:28} fill={fill:5} {s0}..{s1} src={src}: n={st.get('n')} PF={st.get('pf')} "
              f"PF_ex3={ex3(tr) if tr else '-'} win%={st.get('win%')} net={st.get('net')} maxDD={st.get('max_dd')} ({st.get('max_dd%')}%)")
        if tr and label.endswith("*"):
            print(by_period(tr).to_string())
            f = frame(tr); print(" exits:", f.reason.value_counts().to_dict(), "| lots:", f.lots.value_counts().to_dict(),
                  "| median premium per lot Rs", round((f.entry_px * f.qty / f.lots).median()))

if __name__ == "__main__":
    nocap = G.with_(G.V19, risk_rs=1e12, equity_cap=1e9, capital_per_lot=1e12, max_lots=1)
    A, B = date(2021, 5, 1), date(2026, 5, 31)
    S0, S1 = date(2023, 8, 1), date(2026, 7, 2)
    jobs = [
        ("NIFTY", "v19.1 one lot, no caps", nocap, "close", A, B, "tm"),
        ("NIFTY", "v19.1 one lot, no caps*", nocap, "real", A, B, "tm"),
        ("NIFTY", "v19.1 Rs50k sizing", G.V19, "real", A, B, "tm"),
        ("SENSEX", "v19.1, 3 ITM (matched)*", G.with_(G.V19, offset=3), "real", S0, S1, "tm"),
        ("SENSEX", "v19.1, 3 ITM (matched)", G.with_(G.V19, offset=3), "close", S0, S1, "tm"),
        ("SENSEX", "v19.1, 2 ITM (literal)", G.V19, "real", S0, S1, "tm"),
        ("SENSEX", "v19.1, 2 ITM (literal)", G.V19, "close", S0, S1, "tm"),
        ("SENSEX", "v18 (no failed-brk), 3 ITM", G.with_(G.V19, offset=3, failed_k=None), "real", S0, S1, "tm"),
        ("SENSEX", "v19.1 3 ITM, one lot no caps", G.with_(nocap, offset=3), "real", S0, S1, "tm"),
    ]
    with Pool(4) as pool:
        res = pool.map(job, jobs)
    report(res)
