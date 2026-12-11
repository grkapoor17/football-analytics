from datetime import datetime, timedelta, timezone

import pytest

from footdata.api import QuotaExhausted
from footdata.store import LocalStore

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)


def fixture_item(fid: int, league=39, season=2026, hours_ago=24, status="FT", home=49, away=50, detail=False):
    item = {
        "fixture": {
            "id": fid,
            "date": (NOW - timedelta(hours=hours_ago)).isoformat(),
            "referee": "A. Taylor",
            "status": {"short": status},
        },
        "league": {"id": league, "season": season, "round": "Regular Season - 1"},
        "teams": {"home": {"id": home, "name": f"T{home}"}, "away": {"id": away, "name": f"T{away}"}},
        "goals": {"home": 1, "away": 0},
    }
    if detail:
        item.update({"events": [], "lineups": [], "statistics": [], "players": []})
    return item


class FakeClient:
    """Stands in for ApiFootballClient: serves canned fixtures, counts quota."""

    def __init__(self, fixtures: list[dict], quota: int = 100):
        self.fixtures = {f["fixture"]["id"]: f for f in fixtures}
        self.quota = quota
        self.requests_remaining = quota
        self.calls: list[tuple[str, dict]] = []

    def quota_remaining(self) -> int:
        return self.quota

    def get(self, endpoint: str, **params):
        if self.quota <= 0:
            raise QuotaExhausted("limit reached")
        self.quota -= 1
        self.requests_remaining = self.quota
        self.calls.append((endpoint, params))
        if "league" in params:
            items = [f for f in self.fixtures.values() if f["league"]["id"] == params["league"]]
        elif "id" in params:
            items = [dict(self.fixtures[params["id"]], events=[], lineups=[], statistics=[], players=[])]
        else:
            ids = [int(i) for i in params["ids"].split("-")]
            items = [dict(self.fixtures[i], events=[], lineups=[], statistics=[], players=[]) for i in ids]
        return {"response": items, "results": len(items), "errors": []}


@pytest.fixture
def store(tmp_path):
    return LocalStore(tmp_path)
