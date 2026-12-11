"""AWS Lambda entry points, called by the Step Functions state machines.

    plan_handler   refresh fixture lists, decide what to fetch within today's quota,
                   return batches for a Map state
    fetch_handler  fetch one batch of match details into the raw store

Errors are raised as typed exceptions. Lambda reports the class name as the
error type, so the state machine can Retry on RateLimited and Catch
QuotaExhausted / PlanRestricted.

Config (environment):
    API_FOOTBALL_KEY or API_FOOTBALL_KEY_PARAM (SSM SecureString name)
    RAW_BUCKET (+ RAW_PREFIX) on AWS, or RAW_DIR locally
    API_FOOTBALL_BATCH_SIZE   1 on the free plan, up to 20 on paid plans
    API_FOOTBALL_RESERVE      requests to leave unused each day (default 2)
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache

from footdata.api import COMPETITIONS, ApiFootballClient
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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def plan_handler(event: dict, context=None, *, client: ApiFootballClient | None = None, store=None, now=None) -> dict:
    """Event: {"season": 2024, "leagues"?: [39, ...], "teams"?: [49], "max_fetch"?: 50,
    "refresh_index"?: true}"""
    season = int(event["season"])
    leagues = [int(x) for x in event.get("leagues") or COMPETITIONS]
    teams = set(int(t) for t in event.get("teams") or []) or None
    reserve = int(os.environ.get("API_FOOTBALL_RESERVE", "2"))
    batch_size = int(os.environ.get("API_FOOTBALL_BATCH_SIZE", "1"))
    client = client or ApiFootballClient(_api_key())
    store = store or store_from_env()
    now = now or _now()

    remaining = client.quota_remaining()
    todo = []
    indexes_refreshed = 0
    for league in leagues:
        if event.get("refresh_index", True) and remaining > reserve:
            refs = refresh_index(client, store, league, season, now)
            remaining -= 1
            indexes_refreshed += 1
        else:
            refs = latest_index(store, league, season) or []
        todo += plan(refs, fetched_times(store, league, season), now, teams=teams)
    todo.sort(key=lambda t: t.ref.kickoff, reverse=True)

    budget = max(0, remaining - reserve)
    if event.get("max_fetch") is not None:
        budget = min(budget, int(event["max_fetch"]))
    chosen = [t.ref.fixture_id for t in todo[: min(budget * batch_size, MAX_SCHEDULED)]]
    return {
        "season": season,
        "batches": [{"fixture_ids": b} for b in batches(chosen, batch_size)],
        "pending": len(todo),
        "scheduled": len(chosen),
        "deferred": len(todo) - len(chosen),
        "new": sum(t.reason == "new" for t in todo),
        "settle": sum(t.reason == "settle" for t in todo),
        "indexes_refreshed": indexes_refreshed,
        "quota_remaining": remaining,
    }


def fetch_handler(event: dict, context=None, *, client: ApiFootballClient | None = None, store=None, now=None) -> dict:
    """Event: {"fixture_ids": [1208029, ...]}"""
    ids = [int(i) for i in event["fixture_ids"]]
    client = client or ApiFootballClient(_api_key())
    store = store or store_from_env()
    fetched = fetch_details(client, store, ids, now or _now())
    return {"requested": len(ids), "fetched": fetched, "quota_remaining": client.requests_remaining}
