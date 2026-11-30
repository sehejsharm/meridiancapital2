"""Stage 1a: entry settings (1,200) with GK v19.1 exits, SENSEX, contract fixed
(3 strikes in the money, 2-6 days). Ranked on in-sample only."""
from __future__ import annotations
import time
from datetime import date
import numpy as np, pandas as pd
from research import opt_paths as OP, opt_kernel as K, opt_eval as E

IS = (date(2023, 8, 1), date(2025, 3, 31))
OOS = (date(2025, 4, 1), date(2026, 7, 2))
EXITS = {"gk_real": K.default_params(fill=0), "gk_close": K.default_params(fill=1)}

def main(sym="SENSEX", offsets=(3,), dtes=((2, 6),)):
    t = time.time()
    ps = OP.build(sym, lookbacks=(30, 60, 90, 120, 180), clearances=(0.0, 0.0005, 0.001, 0.002),
                  starts=(29, 59, 89, 119), ends=(194, 254, 284), filters=OP.FILTERS,
                  dte_windows=dtes, offsets=offsets)
    print("paths", ps.O.shape, "sets", len(ps.sets), "build s", round(time.time() - t))
    P = np.stack(list(EXITS.values()))
    px, rs, xm = E.kernel(ps, P)
    rows = []
    for key in ps.sets:
        (Lb, clr, st, en, flt), (dte, off) = key
        r = {"L": Lb, "clr": clr, "start": st, "end": en, "filt": flt, "dte": str(dte), "off": off}
        for j, name in enumerate(EXITS):
            sc = E.score(ps, key, px, rs, P, j, {"is": IS, "oos": OOS})
            for per, v in sc.items():
                for k2, val in v.items():
                    r[f"{name}_{per}_{k2}"] = val
        rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(f"{OP.D.DATA}/cache/stage1_{sym}.csv", index=False)
    ok = df[(df.gk_real_is_n >= 100) & (df.gk_close_is_pf >= 1.2) & (df.gk_real_is_ex3 >= 1.15)]
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 60)
    cols = ["L", "clr", "start", "end", "filt", "dte", "off", "gk_real_is_n", "gk_real_is_pf", "gk_real_is_ex3", "gk_real_is_h+",
            "gk_close_is_pf", "gk_real_oos_n", "gk_real_oos_pf", "gk_real_oos_ex3", "gk_close_oos_pf"]
    print(f"settings: {len(df)} | pass in-sample constraints: {len(ok)} | IS PF>1.3 (real): {(df.gk_real_is_pf>1.3).sum()}")
    print(ok.sort_values("gk_real_is_pf", ascending=False)[cols].head(30).to_string(index=False))
    print("\nmedian IS PF by factor (all settings):")
    for f in ["L", "clr", "start", "end", "filt"]:
        print(df.groupby(f)[["gk_real_is_pf", "gk_real_oos_pf"]].median().round(3).T.to_string())

if __name__ == "__main__":
    main()
