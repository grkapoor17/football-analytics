"""Bronze ingest: land raw API-Football JSON for one season, within the daily quota.

Idempotent and resumable: every response is cached on disk by ApiFootball, so a
re-run only spends requests on pages it doesn't have yet. When the daily quota
drops to RESERVE it stops cleanly; run it again tomorrow to continue.

Order of work (cheapest and most useful first):
  1. fixtures per competition       (1 request each)
  2. standings per competition      (1 request each)
  3. player season stats per team   (1-3 pages of 20 players per team)

Usage:
    python -m ballon_dor.ingest 2024          # 2024 = the 2024-25 season
"""

from __future__ import annotations

import sys

from ballon_dor.api_football import LEAGUES, ApiFootball

RESERVE = 2  # leave a couple of requests for ad-hoc checks


class QuotaExhausted(Exception):
    pass


def _get(api: ApiFootball, endpoint: str, **params) -> dict:
    path = api._cache_path(endpoint, params)
    if not path.exists() and api.requests_remaining is not None and api.requests_remaining <= RESERVE:
        raise QuotaExhausted
    return api.get(endpoint, **params)


def ingest_season(season: int) -> bool:
    """Returns True when the season is fully landed."""
    api = ApiFootball()
    status = api.get("status", use_cache=False)["response"]["requests"]
    api.requests_remaining = status["limit_day"] - status["current"]
    start_remaining = api.requests_remaining
    print(f"season {season}: {api.requests_remaining} requests left today")

    try:
        for name, lid in LEAGUES.items():
            n = len(_get(api, "fixtures", league=lid, season=season)["response"])
            print(f"  fixtures  {name:18s} {n}")
        for name, lid in LEAGUES.items():
            _get(api, "standings", league=lid, season=season)
        print("  standings done")

        # Player season stats per team. (The per-league players endpoint is capped at
        # page 3 on the free plan, i.e. 60 players per league.) One team response holds
        # each player's stats for every competition that season: league, UCL, cups.
        # Teams near the top of the table go first so likely candidates land first.
        teams = []
        for name, lid in LEAGUES.items():
            if name == "Champions League":
                continue
            table = _get(api, "standings", league=lid, season=season)["response"][0]["league"]["standings"][0]
            teams += [(row["rank"], name, row["team"]["id"], row["team"]["name"]) for row in table]
        teams.sort()
        for i, (rank, league, team_id, team) in enumerate(teams, 1):
            first = _get(api, "players", team=team_id, season=season, page=1)
            for page in range(2, min(first["paging"]["total"], 3) + 1):
                _get(api, "players", team=team_id, season=season, page=page)
            if i % 10 == 0 or i == len(teams):
                print(f"  players   {i}/{len(teams)} teams done (last: {team}, {league} #{rank})")
    except QuotaExhausted:
        used = start_remaining - api.requests_remaining
        print(f"stopped: daily quota reached ({used} requests used this run). Re-run tomorrow to continue.")
        return False

    used = start_remaining - (api.requests_remaining or start_remaining)
    print(f"season {season} fully landed ({used} requests used this run)")
    return True


if __name__ == "__main__":
    season = int(sys.argv[1]) if len(sys.argv) > 1 else 2024
    sys.exit(0 if ingest_season(season) else 3)
