"""Raw (bronze) storage: a local directory or an S3 bucket, same interface.

Objects are immutable JSON documents. Every fetch writes a new key that carries
its fetch time, so a corrected match never overwrites the earlier version.
Keys use Hive-style partitions (league=39/season=2024/...) so Databricks can
load them with partition columns.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Protocol

SOURCE = "api-football"


def ts(dt: datetime) -> str:
    """Compact UTC timestamp used inside keys: 20261211T232900Z."""
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def index_prefix(league: int, season: int) -> str:
    return f"{SOURCE}/fixtures_index/league={league}/season={season}/"


def index_key(league: int, season: int, fetched_at: datetime) -> str:
    return f"{index_prefix(league, season)}fetched_at={ts(fetched_at)}.json"


def detail_prefix(league: int, season: int, fixture_id: int | None = None) -> str:
    base = f"{SOURCE}/fixture_detail/league={league}/season={season}/"
    return base if fixture_id is None else f"{base}fixture={fixture_id}/"


def detail_key(league: int, season: int, fixture_id: int, fetched_at: datetime) -> str:
    return f"{detail_prefix(league, season, fixture_id)}fetched_at={ts(fetched_at)}.json"


def fetched_at_of(key: str) -> datetime:
    return parse_ts(key.rsplit("fetched_at=", 1)[1].removesuffix(".json"))


class RawStore(Protocol):
    def put_json(self, key: str, doc: dict) -> None: ...
    def get_json(self, key: str) -> dict: ...
    def list_keys(self, prefix: str) -> Iterator[str]: ...


class LocalStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def put_json(self, key: str, doc: dict) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc))
        tmp.replace(path)  # atomic: a crash never leaves half a file

    def get_json(self, key: str) -> dict:
        return json.loads((self.root / key).read_text())

    def list_keys(self, prefix: str) -> Iterator[str]:
        base = self.root / prefix
        if not base.exists():
            return iter(())
        return (
            str(p.relative_to(self.root))
            for p in sorted(base.rglob("*.json"))
        )


class S3Store:
    def __init__(self, bucket: str, prefix: str = "raw/", client=None):
        import boto3  # available in the Lambda runtime

        self.bucket = bucket
        self.prefix = prefix
        self.s3 = client or boto3.client("s3")

    def put_json(self, key: str, doc: dict) -> None:
        self.s3.put_object(
            Bucket=self.bucket,
            Key=self.prefix + key,
            Body=json.dumps(doc).encode(),
            ContentType="application/json",
        )

    def get_json(self, key: str) -> dict:
        obj = self.s3.get_object(Bucket=self.bucket, Key=self.prefix + key)
        return json.loads(obj["Body"].read())

    def list_keys(self, prefix: str) -> Iterator[str]:
        paginator = self.s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=self.prefix + prefix):
            for obj in page.get("Contents", []):
                yield obj["Key"][len(self.prefix):]


def store_from_env() -> RawStore:
    """RAW_BUCKET (S3, on Lambda) wins over RAW_DIR (local)."""
    if bucket := os.environ.get("RAW_BUCKET"):
        return S3Store(bucket, prefix=os.environ.get("RAW_PREFIX", "raw/"))
    return LocalStore(os.environ.get("RAW_DIR", "data/raw"))
