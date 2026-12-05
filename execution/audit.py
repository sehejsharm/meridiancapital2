"""Append-only, hash-chained audit log (JSON lines).

Every run writes the strategy's plain-English rules, its parameters, the
signals read, each order (with the rule that caused it), fills, risk events and
kill-switch actions.  Each record carries the SHA-256 of the previous one, so
any later edit breaks the chain (``verify()``).  This is the white-box trail a
broker or the exchange can ask for under SEBI's retail-algo framework.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._seq, self._prev = 0, "0" * 64
        if os.path.exists(path):
            with open(path) as f:
                for line in f:
                    if line.strip():
                        rec = json.loads(line)
                        self._seq, self._prev = rec["seq"], rec["hash"]

    def log(self, event: str, **data) -> dict:
        self._seq += 1
        rec = {"seq": self._seq, "ts": datetime.now().isoformat(timespec="seconds"), "event": event,
               "data": data, "prev": self._prev}
        rec["hash"] = hashlib.sha256(json.dumps(rec, sort_keys=True, default=str).encode()).hexdigest()
        with open(self.path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        self._prev = rec["hash"]
        return rec

    @staticmethod
    def verify(path: str) -> bool:
        prev = "0" * 64
        with open(path) as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                h = rec.pop("hash")
                if rec["prev"] != prev:
                    return False
                if hashlib.sha256(json.dumps(rec, sort_keys=True, default=str).encode()).hexdigest() != h:
                    return False
                prev = h
        return True
