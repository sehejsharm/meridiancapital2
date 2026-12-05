"""Daily session-token management (OAuth + 2FA) and static-IP guard.

Indian broker APIs issue an access token that expires every day (Kite: around
06:00 IST the next morning; Upstox: 03:30 IST; Dhan: per the token's validity).
SEBI's retail-algo framework requires OAuth-based login with two-factor
authentication for API access and no open-ended API keys, so the token is
refreshed once a day by a human login (or the broker's approved TOTP flow).

* ``TokenManager.token()`` returns today's token or raises ``TokenExpired``.
* ``TokenManager.refresh(fn)`` runs the broker-specific login hook ``fn`` and
  stores ``{"access_token", "expires_at"}`` (never the API secret).
* Secrets come from environment variables only (``KITE_API_KEY``,
  ``KITE_API_SECRET`` ...); nothing secret is written to the repository.

Static IP: under SEBI's retail-algo framework (circular of 4 Feb 2025, rolled
out by the exchanges through 2025-26) brokers whitelist the static IP from
which a client's API orders originate.  Register the server's static IP with
the broker, set ``static_ip`` in config/live.json, and enable
``verify_static_ip`` so ``check_static_ip`` refuses to trade from any other IP.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
EXPIRY_IST = {"kite": time(6, 0), "upstox": time(3, 30), "dhan": time(6, 0)}


class TokenExpired(RuntimeError):
    pass


class TokenManager:
    def __init__(self, broker: str, state_dir: str):
        self.broker = broker
        self.path = os.path.join(state_dir, f"{broker}_token.json")

    def _load(self) -> dict | None:
        if not os.path.exists(self.path):
            return None
        with open(self.path) as f:
            return json.load(f)

    def token(self, now: datetime | None = None) -> str:
        rec = self._load()
        now = now or datetime.now(IST)
        if not rec or datetime.fromisoformat(rec["expires_at"]) <= now:
            raise TokenExpired(f"{self.broker} access token missing or expired: run "
                               f"`python -m execution.runner --login --broker {self.broker}`")
        return rec["access_token"]

    def store(self, access_token: str, now: datetime | None = None) -> None:
        now = now or datetime.now(IST)
        exp_t = EXPIRY_IST.get(self.broker, time(6, 0))
        exp = datetime.combine(now.date(), exp_t, IST)
        if exp <= now:
            exp += timedelta(days=1)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as f:
            json.dump({"access_token": access_token, "expires_at": exp.isoformat(), "created": now.isoformat()}, f)
        os.chmod(self.path, 0o600)

    def refresh(self, login_hook) -> str:
        """``login_hook()`` performs the broker OAuth + 2FA flow and returns an access token."""
        tok = login_hook()
        self.store(tok)
        return tok


def check_static_ip(expected: str | None, url: str = "https://api.ipify.org") -> tuple[bool, str]:
    if not expected:
        return False, "static_ip not configured in config/live.json (required by brokers for API orders)"
    import requests

    try:
        ip = requests.get(url, timeout=10).text.strip()
    except Exception as e:  # pragma: no cover - network
        return False, f"could not determine public IP: {e}"
    return ip == expected, f"public IP {ip}, whitelisted {expected}"
