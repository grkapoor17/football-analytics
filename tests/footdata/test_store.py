from datetime import datetime, timezone

import boto3
import pytest
from moto import mock_aws

from footdata.store import LocalStore, S3Store, detail_key, fetched_at_of, index_key

T = datetime(2026, 12, 12, 9, 30, 5, tzinfo=timezone.utc)


def test_key_layout_is_hive_partitioned():
    assert index_key(39, 2026, T) == "api-football/fixtures_index/league=39/season=2026/fetched_at=20261212T093005Z.json"
    k = detail_key(39, 2026, 123, T)
    assert k == "api-football/fixture_detail/league=39/season=2026/fixture=123/fetched_at=20261212T093005Z.json"
    assert fetched_at_of(k) == T


def _roundtrip(store):
    store.put_json(detail_key(39, 2026, 1, T), {"a": 1})
    store.put_json(detail_key(39, 2026, 2, T), {"a": 2})
    store.put_json(index_key(39, 2026, T), {"i": 1})
    keys = sorted(store.list_keys("api-football/fixture_detail/league=39/"))
    assert len(keys) == 2
    assert store.get_json(keys[1]) == {"a": 2}
    assert list(store.list_keys("api-football/nothing/")) == []


def test_local_store(tmp_path):
    _roundtrip(LocalStore(tmp_path))


@mock_aws
def test_s3_store():
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="raw-test")
    store = S3Store("raw-test", prefix="raw/", client=s3)
    _roundtrip(store)
    # everything lives under the prefix
    assert all(o["Key"].startswith("raw/api-football/") for o in s3.list_objects_v2(Bucket="raw-test")["Contents"])


def test_local_store_writes_atomically(tmp_path):
    store = LocalStore(tmp_path)
    store.put_json("x/y.json", {"ok": True})
    assert not list(tmp_path.rglob("*.tmp"))
