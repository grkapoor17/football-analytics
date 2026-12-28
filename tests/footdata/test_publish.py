import json
from datetime import datetime, timezone

import pytest

from footdata import publish as pub
from footdata.sync import DatabricksAuthError

NOW = datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body or {}, str(body)

    def json(self):
        return self._body


class Session:
    """Answers each (method, path) from a queue of responses; records calls."""

    def __init__(self, routes):
        self.routes, self.calls = {k: list(v) for k, v in routes.items()}, []

    def request(self, method, url, **kw):
        path = url.removeprefix("https://x")
        self.calls.append((method, path, kw))
        q = self.routes[(method, path)]
        return q.pop(0) if len(q) > 1 else q[0]


def wh(routes):
    s = Session(routes)
    return pub.Warehouse("https://x", lambda: {"Authorization": "Bearer t"}, "Starter", session=s), s


COLS = [{"name": "season", "type_name": "INT"}, {"name": "player", "type_name": "STRING"},
        {"name": "share", "type_name": "DOUBLE"}, {"name": "won", "type_name": "BOOLEAN"}]


def test_values_are_typed_from_the_manifest():
    assert pub.to_dicts(COLS, [["2026", "Kane", "0.25", "true"], ["2025", None, None, "false"]]) == [
        {"season": 2026, "player": "Kane", "share": 0.25, "won": True},
        {"season": 2025, "player": None, "share": None, "won": False},
    ]


def test_query_polls_until_done_and_follows_chunks(monkeypatch):
    monkeypatch.setattr(pub.time, "sleep", lambda s: None)
    w, s = wh({
        ("GET", "/api/2.0/sql/warehouses"): [Resp(200, {"warehouses": [{"id": "w1", "name": "Starter"}, {"id": "w2", "name": "Other"}]})],
        ("POST", "/api/2.0/sql/statements"): [Resp(200, {"statement_id": "st", "status": {"state": "PENDING"}})],
        ("GET", "/api/2.0/sql/statements/st"): [Resp(200, {
            "statement_id": "st", "status": {"state": "SUCCEEDED"}, "manifest": {"schema": {"columns": COLS}},
            "result": {"data_array": [["2026", "Kane", "0.2", "false"]], "next_chunk_internal_link": "/next/1"}})],
        ("GET", "/next/1"): [Resp(200, {"data_array": [["2026", "Yamal", "0.1", "true"]]})],
    })
    rows = w.query("SELECT 1")
    assert [r["player"] for r in rows] == ["Kane", "Yamal"]
    assert s.calls[1][2]["json"]["warehouse_id"] == "w1"


def test_failed_query_raises():
    w, _ = wh({
        ("GET", "/api/2.0/sql/warehouses"): [Resp(200, {"warehouses": [{"id": "w1", "name": "Starter"}]})],
        ("POST", "/api/2.0/sql/statements"): [Resp(200, {"statement_id": "st", "status": {"state": "FAILED", "error": {"message": "boom"}}})],
    })
    with pytest.raises(RuntimeError, match="FAILED"):
        w.query("SELECT 1")


def test_rejected_token_is_an_auth_error():
    w, _ = wh({("GET", "/api/2.0/sql/warehouses"): [Resp(403, {"message": "invalid token"})]})
    with pytest.raises(DatabricksAuthError):
        w.warehouse_id()


def row(season, pid, model_rank, projected_rank, real_rank=None, progress=1.0):
    return {"season": season, "player_id": pid, "player": f"P{pid}", "model_rank": model_rank,
            "projected_rank": projected_rank, "real_rank": real_rank, "season_progress": progress}


def test_build_one_file_per_season_live_is_the_latest():
    lb = [row(2025, 1, 2, 1, real_rank=1), row(2025, 2, 1, 5), row(2026, 1, 3, 1, progress=0.43)]
    files = pub.build(lb, [{"season": 2025, "real_rank": 3, "player": "Messi"}], [], [], {"trained_on": "awards 2022-2026"}, NOW)
    assert set(files) == {"index.json", "season-2025.json", "season-2026.json", "history.json",
                          "players/2025/1.json", "players/2025/2.json", "players/2026/1.json"}
    idx = files["index.json"]
    assert idx["live_season"] == 2026 and [s["season"] for s in idx["seasons"]] == [2026, 2025]
    assert idx["seasons"][0] == {"season": 2026, "label": "2026-27", "award_year": 2027, "live": True,
                                 "has_result": False, "season_progress": 0.43}
    s25 = files["season-2025.json"]
    assert [p["player_id"] for p in s25["players"]] == [2, 1]  # by model rank
    assert s25["has_result"] and s25["outside_pool"][0]["player"] == "Messi"


def test_history_aligns_ranks_to_dates_and_keeps_only_the_live_top():
    lb = [row(2026, 1, 1, 2), row(2026, 2, 40, 45), row(2025, 3, 1, 1)]
    model = [{"snapshot_date": "2026-12-28", "season": 2026, "player_id": 1, "model_rank": 1},
             {"snapshot_date": "2026-12-29", "season": 2026, "player_id": 1, "model_rank": 2},
             {"snapshot_date": "2026-12-29", "season": 2026, "player_id": 2, "model_rank": 40}]
    proj = [{"snapshot_date": "2026-12-29", "season": 2026, "player_id": 1, "projected_rank": 3}]
    h = pub.build(lb, [], model, proj, None, NOW)["history.json"]
    assert h["dates"] == ["2026-12-28", "2026-12-29"]
    assert h["players"] == {"1": {"player": "P1", "model": [1, 2], "projected": [None, 3]}}


def test_empty_leaderboard_is_refused():
    with pytest.raises(ValueError):
        pub.build([], [], [], [], None, NOW)


def test_index_is_written_last():
    written = []
    files = pub.build([row(2026, 1, 1, 1)], [], [], [], None, NOW)
    pub.publish(files, lambda name, body: written.append((name, json.loads(body))))
    assert written[-1][0] == "index.json" and len(written) == 4  # + players/2026/1.json


def test_rows_say_whether_a_photo_is_stored():
    files = pub.build([row(2026, 1, 1, 1), row(2026, 2, 2, 2)], [], [], [], None, NOW, photos={1})
    assert [(p["player_id"], p["photo"]) for p in files["season-2026.json"]["players"]] == [(1, True), (2, False)]


def test_photo_sync_fetches_only_missing_or_stale_and_survives_failures():
    from datetime import timedelta
    fresh, stale = NOW - timedelta(days=2), NOW - timedelta(days=pub.PHOTO_MAX_AGE_DAYS + 1)
    stored = {1: fresh, 2: stale, 3: stale}
    asked, put = [], {}

    def download(pid):
        asked.append(pid)
        if pid == 3:
            raise RuntimeError("media server down")
        return None if pid == 5 else f"png{pid}".encode()

    have, counts = pub.sync_photos({1, 2, 3, 4, 5}, stored, NOW, download, put.__setitem__)
    assert sorted(asked) == [2, 3, 4, 5]          # 1 is fresh: not fetched again
    assert put == {2: b"png2", 4: b"png4"}
    assert have == {1, 2, 3, 4}                   # 3 keeps its old photo; 5 has none
    assert counts == {"photos_fetched": 2, "photos_missing": 1, "photos_failed": 1}


def test_download_photo_none_on_404_and_png_on_200():
    class Resp:
        def __init__(self, code, ctype, body=b""):
            self.status_code, self.headers, self.content = code, {"content-type": ctype}, body

    class Session:
        def __init__(self, resp):
            self.resp, self.urls = resp, []

        def get(self, url, timeout):
            self.urls.append(url)
            return self.resp

    s = Session(Resp(200, "image/png", b"PNG"))
    assert pub.download_photo(278, s) == b"PNG"
    assert s.urls == ["https://media.api-sports.io/football/players/278.png"]
    assert pub.download_photo(9, Session(Resp(404, "text/html"))) is None


def test_one_breakdown_file_per_row_with_its_own_detail_only():
    lb = [row(2026, 1, 1, 1), row(2025, 1, 3, 2)]
    detail = {
        "stats": [{"season": 2026, "player_id": 1, "stat": "npg_90", "v": 0.8, "pr": 0.9}],
        "matches": [{"season": 2026, "player_id": 1, "fixture_id": 11, "match_date": "2026-10-02", "goals": 1},
                    {"season": 2026, "player_id": 1, "fixture_id": 10, "match_date": "2026-09-01", "goals": 0},
                    {"season": 2026, "player_id": 9, "fixture_id": 12, "match_date": "2026-09-01", "goals": 3}],
        "events": [{"season": 2026, "player_id": 1, "fixture_id": 11, "match_date": "2026-10-02", "minute": 88, "kind": "winner"}],
        "teams": [{"season": 2025, "player_id": 1, "team": "A", "minutes": 100}, {"season": 2025, "player_id": 1, "team": "B", "minutes": 900}],
    }
    files = pub.build(lb, [], [], [], None, NOW, detail=detail)
    f26, f25 = files["players/2026/1.json"], files["players/2025/1.json"]
    assert [m["fixture_id"] for m in f26["matches"]] == [10, 11]          # by date; player 9's match isn't here
    assert f26["stats"] == [{"stat": "npg_90", "v": 0.8, "pr": 0.9}]      # season/player_id dropped
    assert f26["events"][0]["kind"] == "winner" and f26["teams"] == []
    assert [t["team"] for t in f25["teams"]] == ["B", "A"]                # most minutes first
    assert "players/2026/9.json" not in files


def test_parallel_publish_still_writes_index_last():
    import threading
    written, lock = [], threading.Lock()
    files = pub.build([row(2026, p, p, p) for p in range(1, 30)], [], [], [], None, NOW)

    def write(name, body):
        with lock:
            written.append(name)

    assert pub.publish(files, write, workers=8) == len(files)
    assert written[-1] == "index.json" and len(written) == len(set(written)) == len(files)
