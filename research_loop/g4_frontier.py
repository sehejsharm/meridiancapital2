"""Return vs drawdown frontier of G4: the same rule at different risk levels (base vol target), with and
without the 200-day crash guard. Run: python -m research_loop.g4_frontier"""
import numpy as np, pandas as pd
from research_loop import g3_lab as L
from research_loop.agents2 import signals as SG, defensive as DF
idx=L.R().index
z=(SG.C("brd63")+SG.C("bond"))/2
f=(1+0.5*z).clip(0.5,1.5)
st=DF.stress_corr(63).reindex(idx).fillna(0); fri=pd.Series(idx.dayofweek==4,index=idx)
stw=st.where(fri).ffill().fillna(0)
m=DF.weekly_df(DF.norm_mix(DF.corr_switch("TLT",63,-0.3).reindex(idx)))
q=L.px("QQQ"); up=(q>q.rolling(200).mean()).astype(float)
def W(base,guard=False):
    w=L.weekly((base*f/L.vol("TQQQ")).clip(upper=1).fillna(0))*(1-0.2*stw)
    if guard: w=w*up
    X=m.mul(1-w,axis=0); X["TQQQ"]=w; return X
print("base | 2010-22 CAGR/DD | 2023-26 CAGR/DD | 1990-2026 CAGR/DD (guard off) || with crash guard: 2010-22 | 1990-2026")
for b in (0.05,0.08,0.10,0.15,0.20,0.30,0.40,0.50,0.60,0.80):
    out=[]
    for g in (False,True):
        r=L.run(W(b,g))
        for a,c in ((L.DESIGN),(L.RECENT),("1990-01-01","2026-12-05")):
            s=L.stats(r[a:c]); out.append(f"{s['cagr']:.1%}/{s['max_dd']:.0%}")
    print(f"{b:.2f} | {out[0]} | {out[1]} | {out[2]} || {out[3]} | {out[5]}")
