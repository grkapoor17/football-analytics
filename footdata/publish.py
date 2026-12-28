"""Publish the leaderboard: gold tables -> small JSON files the static site reads.

Runs after the Databricks job succeeds (a state-machine step), or locally:

    python -m footdata.publish --out web/public/data     # uses the CLI profile `football`

Files (all under data/ in the site bucket, cached 5 minutes by CloudFront):
    index.json          seasons on offer, which one is live, when the data was built
    season-YYYY.json    one season: leaderboard rows (both rankings) + real top-30 players
                        the model can't rank
    history.json        the live season's daily ranks (model and projected), for the
                        rank-over-time chart
    players/<season>/<player_id>.json
                        one per leaderboard row, loaded when the breakdown opens: the
                        position's stat set with percentiles, every match, decisive moments
                        and cards, and the clubs' league / Champions League finishes

Player photos (img/players/<player_id>.png, cached a week): copied from API-Football's
media server into the site bucket, so the page never links to theirs. Each run fetches
the ones the bucket lacks or holds for more than PHOTO_MAX_AGE_DAYS (kits change on a
transfer); rows carry `photo: true` when one is stored. Media requests don't count
against the API quota.

All shaping happens in SQL (databricks/sql/07_leaderboard.sql); this only groups rows
into files. Queries go through the SQL Statement Execution API on the Starter Warehouse
(found by name), with the same token as the sync.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import requests

from footdata.sync import PLACEHOLDER_TOKEN, DatabricksAuthError, _databricks_token

HISTORY_PLAYERS = 30  # live-season players with a rank-over-time line
CACHE_CONTROL = "public, max-age=300"
PHOTO_URL = "https://media.api-sports.io/football/players/{}.png"
PHOTO_CACHE_CONTROL = "public, max-age=604800"
PHOTO_MAX_AGE_DAYS = 30
PHOTO_WORKERS = 8


def _value(raw: str | None, type_name: str):
    """The Statement API returns every value as a string (JSON_ARRAY format)."""
    if raw is None:
        return None
    if type_name in ("INT", "LONG", "SHORT", "BYTE"):
        return int(raw)
    if type_name in ("DOUBLE", "FLOAT", "DECIMAL"):
        return float(raw)
    if type_name == "BOOLEAN":
        return raw.lower() == "true"
    return raw


def to_dicts(columns: list[dict], rows: list[list]) -> list[dict]:
    return [{c["name"]: _value(v, c["type_name"]) for c, v in zip(columns, row)} for row in rows]


class Warehouse:
    """Just enough of the SQL Statement Execution API: run a query, get typed rows."""

    def __init__(self, host: str, headers: Callable[[], dict], warehouse_name: str,
                 session: requests.Session | None = None):
        self.host = host.rstrip("/")
        self.headers = headers
        self.session = session or requests.Session()
        self.warehouse_name = warehouse_name
        self._id: str | None = None

    def _call(self, method: str, path: str, **kw) -> dict:
        for attempt in range(4):
            resp = self.session.request(method, f"{self.host}{path}", headers=self.headers(), timeout=60, **kw)
            if resp.status_code < 300:
                return resp.json()
            if resp.status_code in (401, 403):
                raise DatabricksAuthError(f"Databricks rejected the token ({resp.status_code}) on {path}: {resp.text[:200]}")
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"SQL API {method} {path} failed: {resp.status_code} {resp.text[:300]}")
        raise AssertionError("unreachable")

    def warehouse_id(self) -> str:
        if self._id is None:
            found = [w["id"] for w in self._call("GET", "/api/2.0/sql/warehouses").get("warehouses", [])
                     if w["name"] == self.warehouse_name]
            if len(found) != 1:
                raise RuntimeError(f"expected one SQL warehouse named {self.warehouse_name!r}, found {len(found)}")
            self._id = found[0]
        return self._id

    def query(self, sql: str, timeout_s: int = 600) -> list[dict]:
        r = self._call("POST", "/api/2.0/sql/statements", json={
            "statement": sql, "warehouse_id": self.warehouse_id(), "wait_timeout": "50s",
            "format": "JSON_ARRAY", "disposition": "INLINE", "on_wait_timeout": "CONTINUE",
        })
        deadline = time.monotonic() + timeout_s
        while r["status"]["state"] in ("PENDING", "RUNNING"):
            if time.monotonic() > deadline:
                raise TimeoutError(f"query still {r['status']['state']} after {timeout_s}s")
            time.sleep(2)
            r = self._call("GET", f"/api/2.0/sql/statements/{r['statement_id']}")
        if r["status"]["state"] != "SUCCEEDED":
            raise RuntimeError(f"query {r['status']['state']}: {r['status'].get('error')}")
        columns = r["manifest"]["schema"]["columns"]
        chunk = r.get("result") or {}
        rows = list(chunk.get("data_array") or [])
        while chunk.get("next_chunk_internal_link"):
            chunk = self._call("GET", chunk["next_chunk_internal_link"])
            rows += chunk.get("data_array") or []
        return to_dicts(columns, rows)


# --- shaping ---------------------------------------------------------------------------------

def season_label(season: int) -> str:
    return f"{season}-{str(season + 1)[-2:]}"


DETAIL_KINDS = ("stats", "matches", "events", "teams")


def build(leaderboard: list[dict], outside: list[dict], model_daily: list[dict], projected_daily: list[dict],
          weights: dict | None, now: datetime, photos: set[int] | frozenset[int] = frozenset(),
          detail: dict[str, list[dict]] | None = None) -> dict[str, dict]:
    """File name -> JSON payload. Pure, so it's tested without Databricks. `photos`: the
    player ids with a stored photo. `detail`: rows of gold.leaderboard_{stats,matches,events,teams},
    grouped into one breakdown file per player-season."""
    leaderboard = [{**r, "photo": r["player_id"] in photos} for r in leaderboard]
    seasons = sorted({r["season"] for r in leaderboard})
    if not seasons:
        raise ValueError("gold.leaderboard is empty: refusing to publish an empty site")
    live = seasons[-1]
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    files: dict[str, dict] = {}

    index = {"generated_at": generated_at, "live_season": live, "model": weights, "seasons": []}
    for s in reversed(seasons):
        rows = sorted((r for r in leaderboard if r["season"] == s), key=lambda r: r["model_rank"])
        out = sorted((o for o in outside if o["season"] == s), key=lambda o: o["real_rank"])
        has_result = any(r["real_rank"] is not None for r in rows) or bool(out)
        meta = {"season": s, "label": season_label(s), "award_year": s + 1, "live": s == live,
                "has_result": has_result, "season_progress": rows[0]["season_progress"]}
        index["seasons"].append(meta)
        files[f"season-{s}.json"] = {**meta, "generated_at": generated_at, "players": rows, "outside_pool": out}

    # rank over time: the live season's current top players, one rank per snapshot day
    current = [r for r in leaderboard if r["season"] == live]
    keep = {r["player_id"] for r in current if min(r["model_rank"], r["projected_rank"]) <= HISTORY_PLAYERS}
    dates = sorted({str(d["snapshot_date"]) for d in model_daily + projected_daily if d["season"] == live})
    pos = {d: i for i, d in enumerate(dates)}
    players: dict[str, dict] = {}
    for r in current:
        if r["player_id"] in keep:
            players[str(r["player_id"])] = {"player": r["player"], "model": [None] * len(dates), "projected": [None] * len(dates)}
    for kind, rows, col in (("model", model_daily, "model_rank"), ("projected", projected_daily, "projected_rank")):
        for d in rows:
            p = players.get(str(d["player_id"]))
            if p is not None and d["season"] == live:
                p[kind][pos[str(d["snapshot_date"])]] = d[col]
    files["history.json"] = {"season": live, "generated_at": generated_at, "dates": dates, "players": players}

    # one breakdown file per leaderboard row; season and player_id are in the path, so they're
    # dropped from the rows
    grouped: dict[tuple[int, int], dict[str, list[dict]]] = {
        (r["season"], r["player_id"]): {k: [] for k in DETAIL_KINDS} for r in leaderboard}
    for kind in DETAIL_KINDS:
        for row in (detail or {}).get(kind, []):
            g = grouped.get((row["season"], row["player_id"]))
            if g is not None:
                g[kind].append({k: round(v, 3) if isinstance(v, float) else v
                                for k, v in row.items() if k not in ("season", "player_id")})
    for (season, pid), g in grouped.items():
        g["matches"].sort(key=lambda m: str(m["match_date"]))
        g["events"].sort(key=lambda e: (str(e["match_date"]), e["minute"] or 0))
        g["teams"].sort(key=lambda t: -t["minutes"])
        files[f"players/{season}/{pid}.json"] = {"season": season, "player_id": pid, **g}

    files["index.json"] = index
    return files


def fetch(wh: Warehouse) -> dict[str, list[dict]]:
    return {
        "leaderboard": wh.query("SELECT * FROM football.gold.leaderboard"),
        "outside": wh.query("SELECT * FROM football.gold.leaderboard_outside"),
        "model_daily": wh.query(
            "SELECT snapshot_date, season, player_id, model_rank FROM football.gold.model_ranking_daily"),
        "projected_daily": wh.query(
            "SELECT snapshot_date, season, player_id, projected_rank FROM football.gold.projected_vote_daily"),
        "weights": wh.query(
            "SELECT any_value(trained_on) AS trained_on, any_value(fitted_at) AS fitted_at "
            "FROM football.silver.projected_vote_weights"),
        **{f"detail_{k}": wh.query(f"SELECT * FROM football.gold.leaderboard_{k}") for k in DETAIL_KINDS},
    }


def build_from(d: dict, now: datetime, photos: set[int] | frozenset[int]) -> dict[str, dict]:
    return build(d["leaderboard"], d["outside"], d["model_daily"], d["projected_daily"],
                 (d["weights"] or [None])[0], now, photos, {k: d.get(f"detail_{k}", []) for k in DETAIL_KINDS})


# --- photos ----------------------------------------------------------------------------------

def download_photo(player_id: int, session: requests.Session | None = None) -> bytes | None:
    """The PNG, or None when API-Football has no photo for this player (404)."""
    for attempt in range(3):
        resp = (session or requests).get(PHOTO_URL.format(player_id), timeout=30)
        if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
            return resp.content
        if resp.status_code == 404:
            return None
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        raise RuntimeError(f"photo {player_id}: {resp.status_code}")
    raise AssertionError("unreachable")


def sync_photos(player_ids: set[int], stored: dict[int, datetime], now: datetime,
                download: Callable[[int], bytes | None], put: Callable[[int, bytes], None]) -> tuple[set[int], dict]:
    """Copy the photos that are missing or stale. Returns (ids with a photo, counts).
    A failed refresh keeps the old photo; one failed download never fails the publish."""
    stale_before = now - timedelta(days=PHOTO_MAX_AGE_DAYS)
    todo = sorted(i for i in player_ids if i not in stored or stored[i] < stale_before)
    have = {i for i in player_ids if i in stored}
    counts = {"photos_fetched": 0, "photos_missing": 0, "photos_failed": 0}

    def one(pid: int) -> tuple[int, str]:
        try:
            body = download(pid)
        except Exception:  # noqa: BLE001 - logged as a count; the page falls back to initials
            return pid, "failed"
        if body is None:
            return pid, "missing"
        put(pid, body)
        return pid, "fetched"

    with ThreadPoolExecutor(PHOTO_WORKERS) as pool:
        for pid, result in pool.map(one, todo):
            counts[f"photos_{result}"] += 1
            if result == "fetched":
                have.add(pid)
    return have, counts


def _default(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    raise TypeError(type(o))


def encode(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=_default).encode()


def publish(files: dict[str, dict], write: Callable[[str, bytes], None], workers: int = 1) -> int:
    # index.json last: a reader never sees an index pointing at a file not yet written
    rest = [n for n in files if n != "index.json"]
    if workers > 1:
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(lambda n: write(n, encode(files[n])), rest))
    else:
        for n in rest:
            write(n, encode(files[n]))
    if "index.json" in files:
        write("index.json", encode(files["index.json"]))
    return len(files)


def _token_headers() -> dict:
    token = _databricks_token()
    if not token or token == PLACEHOLDER_TOKEN:
        raise DatabricksAuthError("Databricks token is not set (still the Terraform placeholder)")
    return {"Authorization": f"Bearer {token}"}


def publish_handler(event: dict | None = None, context=None, *, now: datetime | None = None) -> dict:
    """State-machine step. Env: DATABRICKS_HOST, DATABRICKS_TOKEN_PARAM, SITE_BUCKET,
    DATABRICKS_WAREHOUSE_NAME (default "Serverless Starter Warehouse")."""
    import boto3

    wh = Warehouse(os.environ["DATABRICKS_HOST"], _token_headers,
                   os.environ.get("DATABRICKS_WAREHOUSE_NAME", "Serverless Starter Warehouse"))
    bucket = os.environ["SITE_BUCKET"]
    s3 = boto3.client("s3")

    def write(name: str, body: bytes) -> None:
        s3.put_object(Bucket=bucket, Key=f"data/{name}", Body=body,
                      ContentType="application/json", CacheControl=CACHE_CONTROL)

    def put_photo(pid: int, body: bytes) -> None:
        s3.put_object(Bucket=bucket, Key=f"img/players/{pid}.png", Body=body,
                      ContentType="image/png", CacheControl=PHOTO_CACHE_CONTROL)

    try:
        d = fetch(wh)
    except DatabricksAuthError:
        _databricks_token.cache_clear()
        raise
    now = now or datetime.now(timezone.utc)
    stored: dict[int, datetime] = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="img/players/"):
        for o in page.get("Contents", []):
            stem = o["Key"].rsplit("/", 1)[-1].removesuffix(".png")
            if stem.isdigit():
                stored[int(stem)] = o["LastModified"]
    session = requests.Session()
    photos, counts = sync_photos({r["player_id"] for r in d["leaderboard"]}, stored, now,
                                 lambda pid: download_photo(pid, session), put_photo)
    files = build_from(d, now, photos)
    return {"files": publish(files, write, workers=16), "bucket": bucket,
            "players": sum(len(f.get("players", [])) for n, f in files.items() if n.startswith("season-")),
            **counts}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="directory to write the JSON files into; photos go to "
                    "../img/players next to it (web/public/img/players for web/public/data)")
    ap.add_argument("--profile", default="football", help="Databricks CLI profile")
    args = ap.parse_args()
    from databricks.sdk import WorkspaceClient

    cfg = WorkspaceClient(profile=args.profile).config
    wh = Warehouse(cfg.host, cfg.authenticate, os.environ.get("DATABRICKS_WAREHOUSE_NAME", "Serverless Starter Warehouse"))
    d = fetch(wh)
    now = datetime.now(timezone.utc)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    img = out.parent / "img" / "players"
    img.mkdir(parents=True, exist_ok=True)
    stored = {int(f.stem): datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
              for f in img.glob("*.png") if f.stem.isdigit()}
    session = requests.Session()
    photos, counts = sync_photos({r["player_id"] for r in d["leaderboard"]}, stored, now,
                                 lambda pid: download_photo(pid, session),
                                 lambda pid, body: (img / f"{pid}.png").write_bytes(body))
    files = build_from(d, now, photos)

    def write(name: str, body: bytes) -> None:
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(body)

    n = publish(files, write)
    print(f"{n} files -> {out}; {len(photos)} photos -> {img} {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
