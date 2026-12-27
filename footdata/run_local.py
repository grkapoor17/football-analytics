"""Run the daily ingest locally, the same way the Step Functions state machine will:
plan -> fetch each batch -> stop cleanly if the quota runs out.

Usage:
    python -m footdata.run_local --season 2024                  # all competitions
    python -m footdata.run_local --season 2024 --leagues 39 --teams 49 --max-fetch 40
    python -m footdata.run_local --season 2024 --dry-run        # plan only, no fetching
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from footdata.api import ApiFootballClient, PlanRestricted, QuotaExhausted
from footdata.handlers import _api_key, fetch_handler, plan_handler
from footdata.store import LocalStore

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--leagues", type=int, nargs="*")
    ap.add_argument("--teams", type=int, nargs="*")
    ap.add_argument("--max-fetch", type=int)
    ap.add_argument("--refresh-index", choices=["true", "false", "if_missing"], default="true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    _load_dotenv()
    client = ApiFootballClient(_api_key())
    store = LocalStore(os.environ.get("RAW_DIR", ROOT / "data" / "raw"))

    refresh = {"true": True, "false": False, "if_missing": "if_missing"}[args.refresh_index]
    event = {"season": args.season, "refresh_index": refresh}
    if args.leagues:
        event["leagues"] = args.leagues
    if args.teams:
        event["teams"] = args.teams
    if args.max_fetch is not None:
        event["max_fetch"] = 0 if args.dry_run else args.max_fetch
    elif args.dry_run:
        event["max_fetch"] = 0

    out = plan_handler(event, client=client, store=store)
    summary = {k: v for k, v in out.items() if k != "chunks"}
    print("plan:", json.dumps(summary))

    fetched = 0
    for i, chunk in enumerate(out["chunks"], 1):
        try:
            res = fetch_handler(chunk, client=client, store=store)
        except QuotaExhausted:
            print(f"quota exhausted in chunk {i}; the rest is picked up next run")
            break
        except PlanRestricted as e:
            print(f"plan restriction, stopping: {e}")
            return 2
        fetched += res["fetched"]
        print(f"  chunk {i}/{len(out['chunks'])}: {res['fetched']} matches, quota left {res['quota_remaining']}")
    print(f"done: {fetched} matches fetched, {out['deferred']} deferred to the next run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
