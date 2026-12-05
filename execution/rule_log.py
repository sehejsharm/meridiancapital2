"""White-box rule log: every decision with the rule that fired and its inputs (JSONL)."""
from __future__ import annotations

import json
import math
import os
from datetime import datetime

from execution.scheduler import IST


def _clean(v):
    if isinstance(v, float):
        return None if (math.isnan(v) or math.isinf(v)) else round(v, 6)
    if hasattr(v, "item"):
        return _clean(v.item())
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v if isinstance(v, (int, str, bool, type(None))) else str(v)


class RuleLogger:
    def __init__(self, log_dir: str, mode: str):
        os.makedirs(log_dir, exist_ok=True)
        self.path = os.path.join(log_dir, f"rules_{mode}.jsonl")

    def log(self, event: str, **fields) -> dict:
        rec = {"ts": datetime.now(IST).isoformat(timespec="seconds"), "event": event, **_clean(fields)}
        with open(self.path, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        return rec
