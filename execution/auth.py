"""Daily broker session (OAuth + 2FA) refresh hook.

Indian broker API tokens are valid for one trading day (e.g. Kite Connect access
tokens expire at ~06:00 IST the next morning). SEBI's retail-algo framework
requires OAuth-based login with two-factor authentication, so the login itself
must go through the broker's official flow. This module only decides WHEN a
refresh is due and calls a hook you supply; it never stores passwords or TOTP
seeds in the repository. Keep credentials in environment variables or a secrets
manager (see README). Automating the broker's web login (screen scraping) may
breach the broker's API terms - use the documented OAuth redirect flow.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, time, timedelta
from typing import Callable

from execution.scheduler import IST

log = logging.getLogger(__name__)
TOKEN_EXPIRY_IST = time(6, 0)


class TokenManager:
    def __init__(self, path: str, refresh_hook: Callable[[], dict] | None = None):
        """``refresh_hook`` performs the broker login and returns {'access_token': ..., ...}."""
        self.path = path
        self.refresh_hook = refresh_hook

    def _load(self) -> dict:
        if os.path.exists(self.path):
            with open(self.path) as fh:
                return json.load(fh)
        return {}

    def expires_at(self, issued: datetime) -> datetime:
        nxt = (issued + timedelta(days=1)).date() if issued.time() >= TOKEN_EXPIRY_IST else issued.date()
        return datetime.combine(nxt, TOKEN_EXPIRY_IST, IST)

    def needs_refresh(self, now: datetime | None = None) -> bool:
        now = (now or datetime.now(IST)).astimezone(IST)
        tok = self._load()
        if not tok.get("issued_at"):
            return True
        return now >= self.expires_at(datetime.fromisoformat(tok["issued_at"]))

    def ensure_fresh(self, now: datetime | None = None) -> dict:
        if not self.needs_refresh(now):
            return self._load()
        if self.refresh_hook is None:
            raise RuntimeError("broker session expired and no refresh hook is configured")
        log.info("refreshing broker session (daily OAuth/2FA)")
        tok = self.refresh_hook() or {}
        rec = {"issued_at": (now or datetime.now(IST)).astimezone(IST).isoformat(),
               "has_token": bool(tok.get("access_token"))}
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w") as fh:           # the token itself is NOT written to disk
            json.dump(rec, fh)
        return rec
