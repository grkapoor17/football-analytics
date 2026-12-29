"""Thin API-Football (v3) HTTP client: auth, spacing between calls, typed errors.

No caching here. Deciding what to fetch is plan.py's job, and keeping what was
fetched is the store's job.
"""

from __future__ import annotations

import os
import time
from typing import Any

import requests

BASE_URL = "https://v3.football.api-sports.io"

# API-Football league ids. A "season" is the year the season starts (2026 = 2026-27).
COMPETITIONS: dict[int, str] = {
    39: "Premier League",
    140: "La Liga",
    135: "Serie A",
    78: "Bundesliga",
    61: "Ligue 1",
    2: "Champions League",
}

# Domestic cups, each mapped to its country's top flight. Ingested daily like the leagues,
# but only the matches with a club from that top flight (planned from the league's stored
# fixture list): the early rounds are hundreds of amateur matches nobody here plays in.
# Same season numbering as the leagues (2025 = 2025-26).
CUPS: dict[int, str] = {
    45: "FA Cup",
    143: "Copa del Rey",
    137: "Coppa Italia",
    81: "DFB-Pokal",
    66: "Coupe de France",
}
CUP_LEAGUE: dict[int, int] = {45: 39, 143: 140, 137: 135, 81: 78, 66: 61}

# National-team tournaments. Not ingested daily: they're one-off backfills (see
# infra/README.md), since their fixture lists never change once played. Their API season
# is the calendar year; gold maps each match to the club season it counts for.
TOURNAMENTS: dict[int, str] = {
    1: "World Cup",
    4: "Euro Championship",
    9: "Copa America",
    6: "Africa Cup of Nations",
    7: "Asian Cup",
}


class ApiError(Exception):
    """Base class for API-Football errors."""


class QuotaExhausted(ApiError):
    """Daily request limit reached. Resets at 00:00 UTC."""


class RateLimited(ApiError):
    """Per-minute limit hit. Safe to retry after a short wait."""


class PlanRestricted(ApiError):
    """The plan doesn't allow this request (season, page, ids). Retrying won't help."""


class ApiFootballClient:
    def __init__(self, key: str, min_interval_s: float | None = None, session: requests.Session | None = None):
        if not key:
            raise ValueError("API-Football key is empty")
        self.key = key
        # Free plan: 10 requests/minute. Override with API_FOOTBALL_MIN_INTERVAL_S on Pro.
        if min_interval_s is None:
            min_interval_s = float(os.environ.get("API_FOOTBALL_MIN_INTERVAL_S", "6.5"))
        self.min_interval_s = min_interval_s
        self.session = session or requests.Session()
        self._last_call = 0.0
        self.requests_remaining: int | None = None
        self.calls = 0

    def get(self, endpoint: str, **params: Any) -> dict:
        wait = self.min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0 and self.calls:
            time.sleep(wait)
        resp = self.session.get(
            f"{BASE_URL}/{endpoint.strip('/')}",
            headers={"x-apisports-key": self.key},
            params=params,
            timeout=30,
        )
        self._last_call = time.monotonic()
        self.calls += 1
        if resp.status_code == 429:
            raise RateLimited(resp.text[:200])
        resp.raise_for_status()
        remaining = resp.headers.get("x-ratelimit-requests-remaining")
        if remaining is not None:
            self.requests_remaining = int(remaining)
        body = resp.json()
        errors = body.get("errors")
        if errors:
            # API-Football answers 200 with an "errors" object keyed by kind.
            msg = f"{endpoint} {params}: {errors}"
            if isinstance(errors, dict):
                if "requests" in errors:
                    raise QuotaExhausted(msg)
                if "rateLimit" in errors:
                    raise RateLimited(msg)
                if "plan" in errors:
                    raise PlanRestricted(msg)
            raise ApiError(msg)
        return body

    def quota_remaining(self) -> int:
        """Requests left today. The status endpoint doesn't count against the quota."""
        req = self.get("status")["response"]["requests"]
        return req["limit_day"] - req["current"]
