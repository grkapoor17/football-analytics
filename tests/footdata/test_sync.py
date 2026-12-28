import gzip
import json
from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

from footdata.sync import WATERMARK_KEY, pack, sync, to_line

T0 = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
BUCKET = "raw-test"


def detail_key(fid, league=39, season=2026):
    return f"api-football/fixture_detail/league={league}/season={season}/fixture={fid}/fetched_at=20261227T120000Z.json"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-2")
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
        yield client


def put(s3, key, fid=1):
    s3.put_object(Bucket=BUCKET, Key="raw/" + key, Body=json.dumps({"fetched_at": "2026-12-27T12:00:00+00:00", "response": {"fixture": {"id": fid}}}))


class Uploads:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def __call__(self, path, data):
        self.files[path] = data

    def lines(self):
        return [json.loads(l) for data in self.files.values() for l in gzip.decompress(data).splitlines()]


def run(s3, uploads, now=T0, **kw):
    return sync(s3, BUCKET, "raw/", uploads, "/Volumes/football/bronze/raw", now, **kw)


def test_to_line_keeps_doc_and_parses_partitions():
    line = json.loads(to_line("fixture_detail", detail_key(123), {"fetched_at": "x", "response": {"a": 1}}))
    assert (line["league"], line["season"], line["fixture_id"]) == (39, 2026, 123)
    assert line["doc"]["response"] == {"a": 1} and line["kind"] == "fixture_detail"


def test_pack_splits_by_size_and_gzips():
    parts = list(pack([b"x" * 40 + b"\n"] * 10, max_bytes=100))
    assert [n for _, n in parts] == [2, 2, 2, 2, 2]
    assert gzip.decompress(parts[0][0]) == (b"x" * 40 + b"\n") * 2


def test_first_sync_uploads_everything_then_nothing(s3):
    for fid in range(1, 6):
        put(s3, detail_key(fid), fid)
    put(s3, "api-football/fixtures_index/league=39/season=2026/fetched_at=20261227T120000Z.json")
    up = Uploads()
    out = run(s3, up)
    assert out["objects"] == 6 and out["more"] is False
    assert {l["kind"] for l in up.lines()} == {"fixture_detail", "fixtures_index"}
    assert all(p.startswith("/Volumes/football/bronze/raw/") and p.endswith(".json.gz") for p in up.files)
    assert json.loads(s3.get_object(Bucket=BUCKET, Key=WATERMARK_KEY)["Body"].read())["objects"] == 6

    # Objects written after the watermark (beyond the overlap) are all that's re-read.
    up2 = Uploads()
    out2 = run(s3, up2, now=T0 + timedelta(hours=1))
    # moto stamps LastModified with the real clock, so everything is inside the 15-min
    # overlap here: duplicates are allowed, losses are not.
    assert out2["objects"] in (0, 6)


def test_cap_reports_more_and_resumes(s3):
    for fid in range(1, 11):
        put(s3, detail_key(fid), fid)
    up = Uploads()
    first = run(s3, up, max_objects=4)
    assert first["objects"] == 4 and first["more"] is True
    second = run(s3, up, max_objects=4)
    third = run(s3, up, max_objects=4)
    assert (second["objects"], second["more"]) == (4, True)
    assert (third["objects"], third["more"]) == (2, False)
    # each capped run continues after the last one: no repeats, nothing lost,
    # even though all 10 objects share (almost) the same LastModified
    fids = [l["fixture_id"] for l in up.lines()]
    assert sorted(fids) == list(range(1, 11))


def test_failed_upload_does_not_move_watermark(s3):
    put(s3, detail_key(1))

    def boom(path, data):
        raise RuntimeError("Files API down")

    with pytest.raises(RuntimeError):
        run(s3, boom)
    with pytest.raises(s3.exceptions.NoSuchKey):
        s3.get_object(Bucket=BUCKET, Key=WATERMARK_KEY)


def test_empty_bucket_is_a_no_op(s3):
    up = Uploads()
    assert run(s3, up)["objects"] == 0 and not up.files


# --- fast failure on a bad token ------------------------------------------------

from footdata import sync as sync_mod  # noqa: E402
from footdata.sync import DatabricksAuthError, FilesApi  # noqa: E402


class FakeResp:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text


class FakeSession:
    def __init__(self, *statuses):
        self.statuses = list(statuses)
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        return FakeResp(self.statuses.pop(0))


def test_placeholder_token_fails_without_any_request():
    session = FakeSession()
    with pytest.raises(DatabricksAuthError, match="placeholder"):
        FilesApi("https://x", "set-me", session).check("/Volumes/a/b/c")
    assert session.calls == []


def test_rejected_token_is_not_retried():
    session = FakeSession(401)
    with pytest.raises(DatabricksAuthError):
        FilesApi("https://x", "dapi-bad", session).put("/Volumes/a/b/c/f.gz", b"x")
    assert len(session.calls) == 1  # one try, then stop


def test_server_errors_are_retried_and_keep_headers(monkeypatch):
    monkeypatch.setattr(sync_mod.time, "sleep", lambda s: None)
    session = FakeSession(503, 200)
    FilesApi("https://x", "dapi-ok", session).put("/Volumes/a/b/c/f.gz", b"x")
    assert len(session.calls) == 2
    assert all(c[2]["headers"]["Content-Type"] == "application/octet-stream" for c in session.calls)


def test_handler_checks_token_before_touching_s3(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "https://x")
    monkeypatch.setenv("DATABRICKS_TOKEN", "set-me")
    monkeypatch.setenv("RAW_BUCKET", "never-read")
    sync_mod._databricks_token.cache_clear()
    monkeypatch.setattr(sync_mod, "sync", lambda **kw: pytest.fail("sync ran with a bad token"))
    with pytest.raises(DatabricksAuthError):
        sync_mod.sync_handler({})
    assert sync_mod._databricks_token.cache_info().currsize == 0  # bad token not kept
