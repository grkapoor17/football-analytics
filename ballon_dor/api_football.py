"""Small API-Football (v3) client: disk cache, rate limiting, quota tracking.

Every response is cached under data/raw/api_football/, so re-running a load
never spends requests on data we already have. Set API_FOOTBALL_KEY in .env.

Usage:
    python -m ballon_dor.api_football status      # plan, quota left
    python -m ballon_dor.api_football coverage    # what the plan covers for this season
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data" / "raw" / "api_football"
BASE_URL = "https://v3.football.api-sports.io"

# API-Football league ids. A "season" is the year the season starts (2026 = 2026-27).
LEAGUES = {
    "Premier League": 39,
    "La Liga": 140,
    "Serie A": 135,
    "Bundesliga": 78,
    "Ligue 1": 61,
    "Champions League": 2,
}
CURRENT_SEASON = 2026


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class QuotaExhausted(Exception):
    """Daily request limit reached. Resets at 00:00 UTC."""


class RateLimited(Exception):
    """Per-minute limit hit. Safe to retry after a short wait."""


class PlanRestricted(Exception):
    """The plan doesn't allow this request (season, page). Retrying won't help."""


class ApiFootball:
    def __init__(self, key: str | None = None, min_interval_s: float = 6.5):
        _load_dotenv()
        self.key = key or os.environ.get("API_FOOTBALL_KEY")
        if not self.key:
            raise SystemExit("API_FOOTBALL_KEY is not set (add it to football-analytics/.env)")
        # Free tier allows 10 requests/minute, hence ~6.5s spacing by default.
        self.min_interval_s = min_interval_s
        self._last_call = 0.0
        self.requests_remaining: int | None = None

    def is_cached(self, endpoint: str, **params) -> bool:
        return self._cache_path(endpoint, params).exists()

    def quota_remaining(self) -> int:
        """Requests left today. The status endpoint doesn't count against the quota."""
        req = self.get("status", use_cache=False)["response"]["requests"]
        return req["limit_day"] - req["current"]

    def _cache_path(self, endpoint: str, params: dict) -> Path:
        key = json.dumps(params, sort_keys=True)
        digest = hashlib.sha1(key.encode()).hexdigest()[:16]
        return CACHE_DIR / endpoint.strip("/").replace("/", "_") / f"{digest}.json"

    def get(self, endpoint: str, use_cache: bool = True, **params) -> dict:
        path = self._cache_path(endpoint, params)
        if use_cache and path.exists():
            return json.loads(path.read_text())

        wait = self.min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        resp = requests.get(
            f"{BASE_URL}/{endpoint.strip('/')}",
            headers={"x-apisports-key": self.key},
            params=params,
            timeout=30,
        )
        self._last_call = time.monotonic()
        if resp.status_code == 429:
            raise RateLimited(resp.text[:200])
        resp.raise_for_status()
        remaining = resp.headers.get("x-ratelimit-requests-remaining")
        if remaining is not None:
            self.requests_remaining = int(remaining)
        body = resp.json()
        errors = body.get("errors")
        if errors:
            # API-Football returns 200 with an "errors" object, keyed by kind.
            msg = f"API-Football error on {endpoint} {params}: {errors}"
            if isinstance(errors, dict):
                if "requests" in errors:
                    raise QuotaExhausted(msg)
                if "rateLimit" in errors:
                    raise RateLimited(msg)
                if "plan" in errors:
                    raise PlanRestricted(msg)
            raise RuntimeError(msg)

        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"endpoint": endpoint, "params": params, "fetched_at": time.time(), **body}
        path.write_text(json.dumps(payload))
        return payload


def cmd_status(api: ApiFootball) -> None:
    body = api.get("status", use_cache=False)
    r = body["response"]
    sub, req = r.get("subscription", {}), r.get("requests", {})
    print(f"plan: {sub.get('plan')}  active: {sub.get('active')}  ends: {sub.get('end')}")
    print(f"requests today: {req.get('current')} / {req.get('limit_day')}")


def cmd_coverage(api: ApiFootball, season: int = CURRENT_SEASON) -> None:
    for name, league_id in LEAGUES.items():
        body = api.get("leagues", id=league_id, season=season)
        if not body["response"]:
            print(f"{name:18s} season {season}: NOT AVAILABLE on this plan")
            continue
        s = body["response"][0]["seasons"][0]
        cov = s.get("coverage", {})
        fx = cov.get("fixtures", {})
        print(
            f"{name:18s} {s['start']}..{s['end']}  "
            f"player_stats={fx.get('statistics_players')} "
            f"fixture_stats={fx.get('statistics_fixtures')} "
            f"lineups={fx.get('lineups')} events={fx.get('events')}"
        )
    print(f"requests remaining today: {api.requests_remaining}")


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    api = ApiFootball()
    if cmd == "status":
        cmd_status(api)
    elif cmd == "coverage":
        season = int(argv[2]) if len(argv) > 2 else CURRENT_SEASON
        cmd_coverage(api, season)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
