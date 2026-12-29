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
    """What one Step Functions execution does: plan, then fetch every chunk."""
    out = plan_handler({"season": 2026, "leagues": [39], **event}, client=client, store=store, now=now)
    for chunk in out["chunks"]:
        fetch_handler(chunk, client=client, store=store, now=now)
    return out


def ids_in(out):
    return [i for c in out["chunks"] for b in c["batches"] for i in b]


def test_plan_schedules_only_finished_matches(store):
    client = FakeClient([fixture_item(1), fixture_item(2, status="NS", hours_ago=-24), fixture_item(3, status="PST")])
    out = plan_handler({"season": 2026, "leagues": [39]}, client=client, store=store, now=NOW)
    assert out["chunks"] == [{"batches": [[1]]}]
    assert out["indexes_refreshed"] == 1
    json.dumps(out)  # Step Functions needs plain JSON


def test_quota_caps_the_plan_and_keeps_the_reserve(store):
    client = FakeClient([fixture_item(i, hours_ago=i) for i in range(1, 11)], quota=6)
    out = run_day(client, store, NOW)
    # 6 left: 1 spent on the fixture list, 2 held in reserve -> 3 matches
    assert out["scheduled"] == 3 and out["deferred"] == 7
    assert ids_in(out) == [1, 2, 3]  # newest first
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
    assert [len(b) for c in out["chunks"] for b in c["batches"]] == [20, 20, 5]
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


def test_requests_are_grouped_into_chunks(store, monkeypatch):
    monkeypatch.setenv("REQUESTS_PER_CHUNK", "4")
    client = FakeClient([fixture_item(i, hours_ago=i) for i in range(1, 11)])
    out = run_day(client, store, NOW)
    assert [len(c["batches"]) for c in out["chunks"]] == [4, 4, 2]
    assert len(fetched_times(store, 39, 2026)) == 10


def test_nothing_to_do_gives_no_chunks(store):
    client = FakeClient([fixture_item(1, status="NS", hours_ago=-5)])
    assert run_day(client, store, NOW)["chunks"] == []


def test_if_missing_refreshes_index_only_once(store):
    client = FakeClient([fixture_item(1, hours_ago=24 * 300)])
    first = run_day(client, store, NOW, refresh_index="if_missing")
    second = run_day(client, store, NOW + timedelta(days=1), refresh_index="if_missing")
    assert first["indexes_refreshed"] == 1 and second["indexes_refreshed"] == 0
    assert sum(1 for e, p in client.calls if "league" in p) == 1


def test_quota_running_out_mid_chunk_keeps_what_was_fetched(store):
    client = FakeClient([fixture_item(i, hours_ago=i) for i in range(1, 6)], quota=100)
    out = plan_handler({"season": 2026, "leagues": [39]}, client=client, store=store, now=NOW)
    client.quota = 2  # someone else used the quota after planning
    with pytest.raises(QuotaExhausted):
        fetch_handler(out["chunks"][0], client=client, store=store, now=NOW)
    assert len(fetched_times(store, 39, 2026)) == 2  # the two that fit are saved


@pytest.mark.parametrize("value", [True, "true", "TRUE", " True "])
def test_refresh_index_true_as_bool_or_string(store, value):
    # Terraform unifies [true, "if_missing"] into strings, so "true" must work too.
    client = FakeClient([fixture_item(1)])
    out = plan_handler({"season": 2026, "leagues": [39], "refresh_index": value}, client=client, store=store, now=NOW)
    assert out["indexes_refreshed"] == 1 and out["scheduled"] == 1


@pytest.mark.parametrize("value", [False, "false"])
def test_refresh_index_false_as_bool_or_string(store, value):
    client = FakeClient([fixture_item(1)])
    out = plan_handler({"season": 2026, "leagues": [39], "refresh_index": value}, client=client, store=store, now=NOW)
    assert out["indexes_refreshed"] == 0


def test_refresh_index_rejects_unknown_values(store):
    with pytest.raises(ValueError):
        plan_handler({"season": 2026, "leagues": [39], "refresh_index": "sometimes"},
                     client=FakeClient([]), store=store, now=NOW)


def test_cup_fetches_only_matches_with_a_top_flight_club(store):
    # Premier League clubs 49 and 50; the FA Cup also has a non-league tie (900 v 901)
    client = FakeClient([
        fixture_item(1, league=39, home=49, away=50),
        fixture_item(10, league=45, home=49, away=900),   # PL club v lower league: fetched
        fixture_item(11, league=45, home=900, away=901),  # no PL club: skipped
        fixture_item(12, league=45, home=50, away=49),    # PL v PL: fetched
    ])
    out = plan_handler({"season": 2026, "leagues": [39, 45]}, client=client, store=store, now=NOW)
    assert sorted(ids_in(out)) == [1, 10, 12]
    assert out["indexes_refreshed"] == 2


def test_cup_waits_until_its_league_list_is_stored(store):
    client = FakeClient([fixture_item(10, league=45, home=49, away=900)])
    out = plan_handler({"season": 2026, "leagues": [45]}, client=client, store=store, now=NOW)
    assert out["chunks"] == [] and out["indexes_refreshed"] == 0
    assert client.calls == []  # not even the cup's fixture list


def test_default_leagues_include_the_cups(store):
    client = FakeClient([fixture_item(1, league=39), fixture_item(10, league=45, home=49, away=900)])
    out = plan_handler({"season": 2026}, client=client, store=store, now=NOW)
    assert 10 in ids_in(out)
    assert ("fixtures", {"league": 45, "season": 2026}) in client.calls
