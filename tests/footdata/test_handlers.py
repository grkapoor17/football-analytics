import json
from datetime import timedelta

import pytest

from footdata.api import QuotaExhausted
from footdata.handlers import fetch_handler, plan_handler
from footdata.ingest import fetched_times

from .conftest import NOW, FakeClient, fixture_item


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_RESERVE", "2")
    monkeypatch.setenv("API_FOOTBALL_BATCH_SIZE", "1")


def run_day(client, store, now, **event):
    """What one Step Functions execution does: plan, then fetch every batch."""
    out = plan_handler({"season": 2026, "leagues": [39], **event}, client=client, store=store, now=now)
    for b in out["batches"]:
        fetch_handler(b, client=client, store=store, now=now)
    return out


def test_plan_schedules_only_finished_matches(store):
    client = FakeClient([fixture_item(1), fixture_item(2, status="NS", hours_ago=-24), fixture_item(3, status="PST")])
    out = plan_handler({"season": 2026, "leagues": [39]}, client=client, store=store, now=NOW)
    assert out["batches"] == [{"fixture_ids": [1]}]
    assert out["indexes_refreshed"] == 1
    json.dumps(out)  # Step Functions needs plain JSON


def test_quota_caps_the_plan_and_keeps_the_reserve(store):
    client = FakeClient([fixture_item(i, hours_ago=i) for i in range(1, 11)], quota=6)
    out = run_day(client, store, NOW)
    # 6 left: 1 spent on the fixture list, 2 held in reserve -> 3 matches
    assert out["scheduled"] == 3 and out["deferred"] == 7
    assert [b["fixture_ids"][0] for b in out["batches"]] == [1, 2, 3]  # newest first
    assert client.quota == 2


def test_rerun_same_day_fetches_nothing_new(store):
    client = FakeClient([fixture_item(1), fixture_item(2)])
    run_day(client, store, NOW)
    out = run_day(client, store, NOW + timedelta(hours=1))
    assert out["scheduled"] == 0


def test_match_is_refetched_once_after_settling(store):
    client = FakeClient([fixture_item(1, hours_ago=10)])
    run_day(client, store, NOW)  # new
    assert run_day(client, store, NOW + timedelta(days=1))["scheduled"] == 0
    assert run_day(client, store, NOW + timedelta(days=3))["settle"] == 1  # settle refetch
    assert run_day(client, store, NOW + timedelta(days=4))["scheduled"] == 0
    assert len(fetched_times(store, 39, 2026)[1]) == 2  # both versions kept


def test_batched_ids_on_paid_plans(store, monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_BATCH_SIZE", "20")
    client = FakeClient([fixture_item(i, hours_ago=i) for i in range(1, 46)])
    out = run_day(client, store, NOW)
    assert [len(b["fixture_ids"]) for b in out["batches"]] == [20, 20, 5]
    assert sum(1 for e, p in client.calls if "ids" in p) == 3
    assert len(fetched_times(store, 39, 2026)) == 45


def test_no_index_refresh_uses_stored_list(store):
    client = FakeClient([fixture_item(1)])
    run_day(client, store, NOW, max_fetch=0)  # stores the index only
    out = plan_handler({"season": 2026, "leagues": [39], "refresh_index": False}, client=client, store=store, now=NOW)
    assert out["indexes_refreshed"] == 0 and out["scheduled"] == 1


def test_fetch_raises_typed_quota_error(store):
    client = FakeClient([fixture_item(1)], quota=0)
    with pytest.raises(QuotaExhausted):
        fetch_handler({"fixture_ids": [1]}, client=client, store=store, now=NOW)
