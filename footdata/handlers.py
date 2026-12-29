"""AWS Lambda entry points, called by the Step Functions state machines.

    plan_handler   refresh fixture lists, decide what to fetch within today's quota,
                   return chunks of request batches for a Map state
    fetch_handler  fetch one chunk (a list of batches) of match details into the raw store,
                   pacing requests to the API's per-minute limit

One Lambda invocation per chunk (not per request) keeps Step Functions state
transitions, and so cost, low: a free-plan day is ~100 requests in 2 chunks.

Errors are raised as typed exceptions. Lambda reports the class name as the
error type, so the state machine can Retry on RateLimited and Catch
QuotaExhausted / PlanRestricted.

Config (environment):
    API_FOOTBALL_KEY or API_FOOTBALL_KEY_PARAM (SSM SecureString name)
    RAW_BUCKET (+ RAW_PREFIX) on AWS, or RAW_DIR locally
    API_FOOTBALL_BATCH_SIZE   1 on the free plan, up to 20 on paid plans
    API_FOOTBALL_RESERVE      requests to leave unused each day (default 2)
    REQUESTS_PER_CHUNK        API requests per fetch invocation (default 60; at 6.5s
                              spacing that's ~6.5 min, well under Lambda's 15 min cap)
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache

from footdata.api import COMPETITIONS, CUP_LEAGUE, CUPS, ApiFootballClient
from footdata.ingest import fetch_details, fetched_times, latest_index, refresh_index
from footdata.plan import batches, plan
from footdata.store import store_from_env

# Step Functions caps state payloads at 256 KB; a batch of ids is tiny, but cap anyway.
MAX_SCHEDULED = 5000


@lru_cache(maxsize=1)
def _api_key() -> str:
    if key := os.environ.get("API_FOOTBALL_KEY"):
        return key
    name = os.environ["API_FOOTBALL_KEY_PARAM"]
    import boto3

    return boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def _refresh_mode(value) -> bool | str:
    """Normalize refresh_index. Terraform/JSON may send "true"/"false" as strings
    (a list mixing true and "if_missing" gets unified to strings), so accept both."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "false"):
        return text == "true"
    if text == "if_missing":
        return "if_missing"
    raise ValueError(f"refresh_index must be true, false or 'if_missing', got {value!r}")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def plan_handler(event: dict, context=None, *, client: ApiFootballClient | None = None, store=None, now=None) -> dict:
    """Event: {"season": 2024, "leagues"?: [39, ...], "teams"?: [49], "max_fetch"?: 50,
    "refresh_index"?: true | false | "if_missing"}

    leagues defaults to the leagues, the Champions League and the domestic cups. A cup only
    fetches matches with a club from its country's top flight that season (from the
    league's stored fixture list, so leagues are listed first); with no league list stored
    yet, the cup waits for a later run.

    refresh_index: true for the current season (fixtures get rescheduled), "if_missing"
    for finished seasons (their fixture list never changes, so don't pay for it daily).
    """
    season = int(event["season"])
    leagues = [int(x) for x in event.get("leagues") or [*COMPETITIONS, *CUPS]]
    teams = set(int(t) for t in event.get("teams") or []) or None
    reserve = int(os.environ.get("API_FOOTBALL_RESERVE", "2"))
    batch_size = int(os.environ.get("API_FOOTBALL_BATCH_SIZE", "1"))
    per_chunk = int(os.environ.get("REQUESTS_PER_CHUNK", "60"))
    refresh = _refresh_mode(event.get("refresh_index", True))
    client = client or ApiFootballClient(_api_key())
    store = store or store_from_env()
    now = now or _now()

    remaining = client.quota_remaining()
    todo = []
    indexes_refreshed = 0
    for league in leagues:
        league_teams = teams
        if league in CUP_LEAGUE:
            top_flight = latest_index(store, CUP_LEAGUE[league], season)
            if not top_flight:
                continue
            clubs = {t for r in top_flight for t in (r.home_team_id, r.away_team_id)}
            league_teams = clubs & teams if teams else clubs
            if not league_teams:
                continue
        stored = None if refresh is True else latest_index(store, league, season)
        want_refresh = refresh is True or (refresh == "if_missing" and stored is None)
        if want_refresh and remaining > reserve:
            refs = refresh_index(client, store, league, season, now)
            remaining -= 1
            indexes_refreshed += 1
        else:
            refs = stored if stored is not None else (latest_index(store, league, season) or [])
        todo += plan(refs, fetched_times(store, league, season), now, teams=league_teams)
    todo.sort(key=lambda t: t.ref.kickoff, reverse=True)

    budget = max(0, remaining - reserve)
    if event.get("max_fetch") is not None:
        budget = min(budget, int(event["max_fetch"]))
    chosen = [t.ref.fixture_id for t in todo[: min(budget * batch_size, MAX_SCHEDULED)]]
    request_batches = batches(chosen, batch_size)
    return {
        "season": season,
        "chunks": [{"batches": c} for c in batches(request_batches, per_chunk)] if request_batches else [],
        "pending": len(todo),
        "scheduled": len(chosen),
        "deferred": len(todo) - len(chosen),
        "new": sum(t.reason == "new" for t in todo),
        "settle": sum(t.reason == "settle" for t in todo),
        "indexes_refreshed": indexes_refreshed,
        "quota_remaining": remaining,
    }


def fetch_handler(event: dict, context=None, *, client: ApiFootballClient | None = None, store=None, now=None) -> dict:
    """Event: {"batches": [[1208029], [1208030], ...]} (one chunk), or {"fixture_ids": [...]}
    for a single batch. Raises QuotaExhausted if the quota runs out mid-chunk; every
    match fetched before that is already saved."""
    groups = event["batches"] if "batches" in event else [event["fixture_ids"]]
    client = client or ApiFootballClient(_api_key())
    store = store or store_from_env()
    now = now or _now()
    fetched = 0
    for ids in groups:
        fetched += fetch_details(client, store, [int(i) for i in ids], now)
    return {
        "requests": len(groups),
        "fetched": fetched,
        "quota_remaining": client.requests_remaining,
    }
