"""Decide which matches need their detail fetched. Pure functions, no I/O.

A finished match is fetched at most twice:
  1. "new":    the first run after it's final
  2. "settle": once more after SETTLE (72h) past kickoff, because API-Football
               corrects stats, ratings and events for a few days after a match
After that it never changes, so it's never fetched again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

FINAL = frozenset({"FT", "AET", "PEN"})
SETTLE = timedelta(hours=72)


@dataclass(frozen=True)
class FixtureRef:
    fixture_id: int
    league: int
    season: int
    kickoff: datetime
    status: str
    home_team_id: int
    away_team_id: int


@dataclass(frozen=True)
class Todo:
    ref: FixtureRef
    reason: str  # "new" | "settle"


def refs_from_index(items: list[dict]) -> list[FixtureRef]:
    """FixtureRefs from a `fixtures?league=&season=` response."""
    refs = []
    for f in items:
        refs.append(
            FixtureRef(
                fixture_id=f["fixture"]["id"],
                league=f["league"]["id"],
                season=f["league"]["season"],
                kickoff=datetime.fromisoformat(f["fixture"]["date"]),
                status=f["fixture"]["status"]["short"],
                home_team_id=f["teams"]["home"]["id"],
                away_team_id=f["teams"]["away"]["id"],
            )
        )
    return refs


def reason_to_fetch(
    ref: FixtureRef, fetch_times: list[datetime], now: datetime, settle: timedelta = SETTLE
) -> str | None:
    if ref.status not in FINAL:
        return None  # not played, postponed, cancelled, abandoned: nothing to fetch
    if not fetch_times:
        return "new"
    settle_at = ref.kickoff + settle
    if max(fetch_times) < settle_at <= now:
        return "settle"
    return None


def plan(
    refs: list[FixtureRef],
    fetched: dict[int, list[datetime]],
    now: datetime,
    settle: timedelta = SETTLE,
    teams: set[int] | None = None,
) -> list[Todo]:
    """Matches to fetch, most recent kickoff first, so the daily run stays fresh
    even when a backfill is competing for the same quota."""
    todo = []
    for ref in refs:
        if teams and not ({ref.home_team_id, ref.away_team_id} & teams):
            continue
        reason = reason_to_fetch(ref, fetched.get(ref.fixture_id, []), now, settle)
        if reason:
            todo.append(Todo(ref, reason))
    todo.sort(key=lambda t: t.ref.kickoff, reverse=True)
    return todo


def batches(ids: list[int], size: int) -> list[list[int]]:
    """Split fixture ids into request-sized batches (1 on the free plan, up to 20 with `ids=`)."""
    if size < 1:
        raise ValueError("batch size must be >= 1")
    return [ids[i : i + size] for i in range(0, len(ids), size)]
