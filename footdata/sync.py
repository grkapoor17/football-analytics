"""Sync raw JSON from S3 into a Databricks Unity Catalog volume (bronze landing).

Databricks Free Edition can't read our S3 bucket, so new raw objects are pushed:

    S3 raw/api-football/...  (one object per match or fixture list, from the fetch Lambda)
      -> packed into gzipped NDJSON parts (one line per object, up to PART_MAX_BYTES)
      -> PUT to /Volumes/football/bronze/raw/<kind>/sync=<ts>-<run id>/part-NNNN.json.gz
         via the Databricks Files API

Few large files instead of tens of thousands of tiny ones: Spark and COPY INTO handle
them far better (the "small files problem").

Incremental by S3 (LastModified, key), with a cursor stored at
s3://<bucket>/state/sync_watermark.json. The cursor only moves after every part is
uploaded. After a run that finished everything, the next run re-reads a 15-minute
overlap (objects can land out of order around the boundary). After a run that hit
SYNC_MAX_OBJECTS, the next continues strictly after the cursor, so a big backfill
always makes progress. A crash can duplicate lines but never lose them; bronze keeps
duplicates, and silver dedupes by (fixture, fetched_at).

Config (environment):
    RAW_BUCKET, RAW_PREFIX (default "raw/")
    DATABRICKS_HOST                e.g. https://dbc-....cloud.databricks.com
    DATABRICKS_TOKEN or DATABRICKS_TOKEN_PARAM (SSM SecureString name)
    DATABRICKS_VOLUME_PATH         default /Volumes/football/bronze/raw

A missing or rejected token raises DatabricksAuthError straight away, before any S3
reads; the state machine doesn't retry it (only RuntimeError and friends).
    SYNC_MAX_OBJECTS               objects per invocation (default 30000); more -> "more": true
"""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Callable, Iterable

import requests

KINDS = {
    "fixture_detail": "api-football/fixture_detail/",
    "fixtures_index": "api-football/fixtures_index/",
}
WATERMARK_KEY = "state/sync_watermark.json"
OVERLAP = timedelta(minutes=15)
PART_MAX_BYTES = 64 * 1024 * 1024  # uncompressed; gzip makes it ~10x smaller
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
PARTITION = re.compile(r"(league|season|fixture)=(\d+)")


@dataclass(frozen=True)
class RawObject:
    key: str  # without RAW_PREFIX, e.g. api-football/fixture_detail/league=39/...
    last_modified: datetime


# --- S3 side -----------------------------------------------------------------

def list_new(s3, bucket: str, raw_prefix: str, kind_prefix: str, since: datetime) -> list[RawObject]:
    out = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=raw_prefix + kind_prefix):
        for obj in page.get("Contents", []):
            if obj["LastModified"] > since and obj["Key"].endswith(".json"):
                out.append(RawObject(obj["Key"][len(raw_prefix):], obj["LastModified"]))
    return out


@dataclass(frozen=True)
class Cursor:
    last_modified: datetime
    last_key: str
    complete: bool  # False when the previous run stopped at SYNC_MAX_OBJECTS


START = Cursor(EPOCH, "", True)


def read_cursor(s3, bucket: str) -> Cursor:
    try:
        body = s3.get_object(Bucket=bucket, Key=WATERMARK_KEY)["Body"].read()
    except s3.exceptions.NoSuchKey:
        return START
    d = json.loads(body)
    return Cursor(datetime.fromisoformat(d["last_modified"]), d.get("last_key", ""), d.get("complete", True))


def write_cursor(s3, bucket: str, cursor: Cursor, objects: int, now: datetime) -> None:
    doc = {
        "last_modified": cursor.last_modified.isoformat(),
        "last_key": cursor.last_key,
        "complete": cursor.complete,
        "synced_at": now.isoformat(),
        "objects": objects,
    }
    s3.put_object(Bucket=bucket, Key=WATERMARK_KEY, Body=json.dumps(doc).encode(), ContentType="application/json")


# --- packing -------------------------------------------------------------------

def to_line(kind: str, key: str, doc: dict) -> bytes:
    """One NDJSON line: where it came from, plus the stored document untouched."""
    parts = {k: int(v) for k, v in PARTITION.findall(key)}
    line = {
        "kind": kind,
        "s3_key": key,
        "league": parts.get("league"),
        "season": parts.get("season"),
        "fixture_id": parts.get("fixture"),
        "fetched_at": doc.get("fetched_at"),
        "doc": doc,
    }
    return json.dumps(line, separators=(",", ":")).encode() + b"\n"


def pack(lines: Iterable[bytes], max_bytes: int = PART_MAX_BYTES) -> Iterable[tuple[bytes, int]]:
    """Group lines into gzipped parts. Yields (gzip_bytes, line_count)."""
    buf, size, count = io.BytesIO(), 0, 0
    gz = gzip.GzipFile(fileobj=buf, mode="wb", mtime=0)
    for line in lines:
        if count and size + len(line) > max_bytes:
            gz.close()
            yield buf.getvalue(), count
            buf, size, count = io.BytesIO(), 0, 0
            gz = gzip.GzipFile(fileobj=buf, mode="wb", mtime=0)
        gz.write(line)
        size += len(line)
        count += 1
    gz.close()
    if count:
        yield buf.getvalue(), count


# --- Databricks side ------------------------------------------------------------

PLACEHOLDER_TOKEN = "set-me"  # what Terraform writes before a real token is stored


class DatabricksAuthError(Exception):
    """The token was rejected (or never set). Not retried: a retry can't fix it."""


class FilesApi:
    """Minimal Databricks Files API client (PUT a file into a UC volume)."""

    def __init__(self, host: str, token: str, session: requests.Session | None = None):
        self.host = host.rstrip("/")
        self.token = token
        self.session = session or requests.Session()

    def _call(self, method: str, url: str, what: str, **kw) -> requests.Response:
        headers = {"Authorization": f"Bearer {self.token}", **kw.pop("headers", {})}
        for attempt in range(4):
            resp = self.session.request(method, url, headers=headers, timeout=120, **kw)
            if resp.status_code < 300:
                return resp
            if resp.status_code in (401, 403):
                raise DatabricksAuthError(
                    f"Databricks rejected the token ({resp.status_code}) on {what}: create a new one and store it "
                    f"in SSM ({os.environ.get('DATABRICKS_TOKEN_PARAM', 'DATABRICKS_TOKEN')}). {resp.text[:200]}"
                )
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"Files API {what} failed: {resp.status_code} {resp.text[:300]}")
        raise AssertionError("unreachable")

    def check(self, volume_path: str) -> None:
        """Fail fast, before any S3 reads: the token is set, valid, and can see the volume."""
        if not self.token or self.token == PLACEHOLDER_TOKEN:
            raise DatabricksAuthError("Databricks token is not set (still the Terraform placeholder)")
        self._call("GET", f"{self.host}/api/2.0/fs/directories{volume_path}", f"list {volume_path}", params={"page_size": 1})

    def put(self, path: str, data: bytes) -> None:
        self._call(
            "PUT",
            f"{self.host}/api/2.0/fs/files{path}",
            f"PUT {path}",
            params={"overwrite": "true"},
            headers={"Content-Type": "application/octet-stream"},
            data=data,
        )


# --- the sync itself ------------------------------------------------------------------

def sync(
    s3,
    bucket: str,
    raw_prefix: str,
    upload: Callable[[str, bytes], None],
    volume_path: str,
    now: datetime,
    max_objects: int = 30000,
    part_max_bytes: int = PART_MAX_BYTES,
) -> dict:
    cursor = read_cursor(s3, bucket)
    if cursor.complete:
        since = cursor.last_modified - OVERLAP if cursor.last_modified > EPOCH else EPOCH
        after = lambda o: True  # noqa: E731
    else:
        since = cursor.last_modified - timedelta(seconds=1)
        after = lambda o: (o.last_modified, o.key) > (cursor.last_modified, cursor.last_key)  # noqa: E731

    todo: list[tuple[str, RawObject]] = []
    for kind, kind_prefix in KINDS.items():
        todo += [(kind, o) for o in list_new(s3, bucket, raw_prefix, kind_prefix, since) if after(o)]
    # oldest first, key as tie-break: a stable order the cursor can resume from
    todo.sort(key=lambda t: (t[1].last_modified, t[1].key))
    more = len(todo) > max_objects
    todo = todo[:max_objects]
    if not todo:
        return {"objects": 0, "files": 0, "bytes_uploaded": 0, "more": False, "watermark": cursor.last_modified.isoformat()}

    def read(item: tuple[str, RawObject]) -> bytes:
        kind, obj = item
        body = s3.get_object(Bucket=bucket, Key=raw_prefix + obj.key)["Body"].read()
        return to_line(kind, obj.key, json.loads(body))

    # unique per run, so two runs in the same second can never overwrite each other's parts
    stamp = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    files = uploaded = 0
    for kind in KINDS:
        items = [t for t in todo if t[0] == kind]
        if not items:
            continue
        with ThreadPoolExecutor(max_workers=32) as pool:
            lines = pool.map(read, items)  # streamed in order, never all in memory
            for i, (data, _count) in enumerate(pack(lines, part_max_bytes)):
                upload(f"{volume_path}/{kind}/sync={stamp}/part-{i:04d}.json.gz", data)
                files += 1
                uploaded += len(data)

    last = todo[-1][1]
    write_cursor(s3, bucket, Cursor(last.last_modified, last.key, complete=not more), len(todo), now)
    return {
        "objects": len(todo),
        "files": files,
        "bytes_uploaded": uploaded,
        "more": more,
        "watermark": last.last_modified.isoformat(),
    }


@lru_cache(maxsize=1)
def _databricks_token() -> str:
    if token := os.environ.get("DATABRICKS_TOKEN"):
        return token
    import boto3

    name = os.environ["DATABRICKS_TOKEN_PARAM"]
    return boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def sync_handler(event: dict | None = None, context=None) -> dict:
    """Lambda entry point. Event is ignored (state lives in the watermark)."""
    import boto3

    volume_path = os.environ.get("DATABRICKS_VOLUME_PATH", "/Volumes/football/bronze/raw")
    files_api = FilesApi(os.environ["DATABRICKS_HOST"], _databricks_token())
    try:
        files_api.check(volume_path)
        return sync(
            s3=boto3.client("s3"),
            bucket=os.environ["RAW_BUCKET"],
            raw_prefix=os.environ.get("RAW_PREFIX", "raw/"),
            upload=files_api.put,
            volume_path=volume_path,
            now=datetime.now(timezone.utc),
            max_objects=int(os.environ.get("SYNC_MAX_OBJECTS", "30000")),
        )
    except DatabricksAuthError:
        # a warm Lambda would otherwise keep the bad token after it's replaced in SSM
        _databricks_token.cache_clear()
        raise
