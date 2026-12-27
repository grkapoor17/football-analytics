from datetime import datetime, timedelta, timezone

import pytest

from footdata.plan import SETTLE, FixtureRef, batches, plan, reason_to_fetch

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)


def ref(fid=1, hours_ago=24, status="FT", home=49, away=50):
    return FixtureRef(fid, 39, 2026, NOW - timedelta(hours=hours_ago), status, home, away)


def test_new_final_match_is_fetched():
    assert reason_to_fetch(ref(), [], NOW) == "new"


@pytest.mark.parametrize("status", ["NS", "1H", "HT", "PST", "CANC", "ABD", "TBD"])
def test_unfinished_or_dead_matches_are_skipped(status):
    assert reason_to_fetch(ref(status=status), [], NOW) is None


@pytest.mark.parametrize("status", ["FT", "AET", "PEN"])
def test_all_final_statuses_count(status):
    assert reason_to_fetch(ref(status=status), [], NOW) == "new"


def test_refetched_once_after_settling():
    r = ref(hours_ago=100)  # kicked off 100h ago, settle point was 28h ago
    first_fetch = r.kickoff + timedelta(hours=20)
    assert reason_to_fetch(r, [first_fetch], NOW) == "settle"


def test_not_refetched_before_settle_point():
    r = ref(hours_ago=30)
    assert reason_to_fetch(r, [r.kickoff + timedelta(hours=3)], NOW) is None


def test_settled_match_is_never_fetched_again():
    r = ref(hours_ago=500)
    fetches = [r.kickoff + timedelta(hours=3), r.kickoff + SETTLE + timedelta(hours=1)]
    assert reason_to_fetch(r, fetches, NOW) is None


def test_backfilled_old_match_fetched_once():
    # A match from last season fetched for the first time today is already settled.
    r = ref(hours_ago=24 * 400)
    assert reason_to_fetch(r, [NOW - timedelta(minutes=5)], NOW) is None


def test_plan_orders_newest_first_and_filters_teams():
    refs = [ref(1, hours_ago=48), ref(2, hours_ago=5), ref(3, hours_ago=30, home=40, away=33)]
    todo = plan(refs, {}, NOW)
    assert [t.ref.fixture_id for t in todo] == [2, 3, 1]
    assert [t.ref.fixture_id for t in plan(refs, {}, NOW, teams={49})] == [2, 1]


def test_batches():
    assert batches([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
    assert batches([], 20) == []
    with pytest.raises(ValueError):
        batches([1], 0)
