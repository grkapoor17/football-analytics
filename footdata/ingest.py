"""Ingest operations: talk to the API, write to the raw store. Used by the Lambda
handlers and the local runner."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime

from footdata.api import ApiFootballClient
from footdata.plan import FixtureRef, refs_from_index
from footdata.store import (
    RawStore,
    detail_key,
    detail_prefix,
    fetched_at_of,
    index_key,
    index_prefix,
)

FIXTURE_IN_KEY = re.compile(r"/fixture=(\d+)/")


def envelope(endpoint: str, params: dict, fetched_at: datetime, response) -> dict:
    """What's stored for every raw object: the response plus where it came from."""
    return {
        "source": "api-football",
        "endpoint": endpoint,
        "params": params,
        "fetched_at": fetched_at.isoformat(),
        "response": response,
    }


def refresh_index(client: ApiFootballClient, store: RawStore, league: int, season: int, now: datetime) -> list[FixtureRef]:
    """Fetch the season's fixture list (1 request) and keep it as a new version."""
    params = {"league": league, "season": season}
    body = client.get("fixtures", **params)
    store.put_json(index_key(league, season, now), envelope("fixtures", params, now, body["response"]))
    return refs_from_index(body["response"])


def latest_index(store: RawStore, league: int, season: int) -> list[FixtureRef] | None:
    """The most recent stored fixture list, or None if we've never fetched one."""
    keys = sorted(store.list_keys(index_prefix(league, season)))  # fetched_at sorts lexically
    if not keys:
        return None
    return refs_from_index(store.get_json(keys[-1])["response"])


def fetched_times(store: RawStore, league: int, season: int) -> dict[int, list[datetime]]:
    """fixture_id -> every time its detail was fetched, read from the keys alone."""
    out: dict[int, list[datetime]] = defaultdict(list)
    for key in store.list_keys(detail_prefix(league, season)):
        m = FIXTURE_IN_KEY.search(key)
        if m:
            out[int(m.group(1))].append(fetched_at_of(key))
    return dict(out)


def fetch_details(client: ApiFootballClient, store: RawStore, fixture_ids: list[int], now: datetime) -> int:
    """Fetch full match detail (events, lineups, team stats, player stats) for a batch.

    One id uses `fixtures?id=` (any plan). Several use `fixtures?ids=a-b-c` (paid
    plans, up to 20). Either way each match is stored as its own object.
    """
    if len(fixture_ids) == 1:
        params: dict = {"id": fixture_ids[0]}
    else:
        params = {"ids": "-".join(str(i) for i in fixture_ids)}
    body = client.get("fixtures", **params)
    for item in body["response"]:
        league, season, fid = item["league"]["id"], item["league"]["season"], item["fixture"]["id"]
        store.put_json(detail_key(league, season, fid, now), envelope("fixtures", params, now, item))
    return len(body["response"])
