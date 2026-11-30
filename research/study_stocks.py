"""Run the stock-options permutation study on all NIFTY 50 names and save it."""
from __future__ import annotations
import os
import numpy as np
from research import stocks as ST
from research import data as D

def main():
    G, P = ST.exit_subset()
    keys, acc, top3, hw, hl = ST.run_all(P)
    np.savez(os.path.join(D.DATA, "cache", "stocks_study.npz"), keys=np.array([repr(k) for k in keys]),
             **acc, top3_is=top3["is"], top3_oos=top3["oos"], hw=hw, hl=hl)
    G.to_csv(os.path.join(D.DATA, "cache", "stocks_exits.csv"), index=False)
    print("saved")

if __name__ == "__main__":
    main()
