"""Single-step CLI tasks for the Temporal workflow (orchestration/) to call.

Each command does one small, idempotent unit of work and prints one JSON line on
stdout. Temporal decides *when* and *how often* to run them; this module only
knows *how*. Exit codes tell the TypeScript side what kind of failure happened:

    0   ok
    75  daily quota exhausted       -> workflow sleeps until 00:00 UTC
    76  per-minute rate limit       -> Temporal retries with backoff
    77  plan restriction            -> non-retryable; needs a human
    1   anything else               -> Temporal retries with backoff

Commands:
    python -m ballon_dor.tasks quota
    python -m ballon_dor.tasks plan <season>
    python -m ballon_dor.tasks fetch '<json request>'
    python -m ballon_dor.tasks silver
    python -m ballon_dor.tasks dq
"""

from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout

from ballon_dor import dq, silver
from ballon_dor.api_football import (
    LEAGUES,
    ApiFootball,
    PlanRestricted,
    QuotaExhausted,
    RateLimited,
)

EXIT_QUOTA, EXIT_RATE, EXIT_PLAN = 75, 76, 77
MAX_FREE_PAGE = 3  # free plan: page parameter capped at 3


def plan(api: ApiFootball, season: int) -> list[dict]:
    """Every request still missing from the bronze cache, highest priority first.

    The plan grows as data lands: player pages 2-3 only appear once page 1 says
    how many pages a team has, and teams only appear once standings are cached.
    The workflow re-plans after each batch until this returns [].
    """
    todo: list[dict] = []

    def need(endpoint: str, **params) -> None:
        if not api.is_cached(endpoint, **params):
            todo.append({"endpoint": endpoint, "params": params})

    for lid in LEAGUES.values():
        need("fixtures", league=lid, season=season)
    for lid in LEAGUES.values():
        need("standings", league=lid, season=season)

    teams = []
    for name, lid in LEAGUES.items():
        if name == "Champions League" or not api.is_cached("standings", league=lid, season=season):
            continue
        table = api.get("standings", league=lid, season=season)["response"][0]["league"]["standings"][0]
        teams += [(row["rank"], row["team"]["id"]) for row in table]
    for _, team_id in sorted(teams):  # top of each table first
        if not api.is_cached("players", team=team_id, season=season, page=1):
            need("players", team=team_id, season=season, page=1)
            continue
        total = api.get("players", team=team_id, season=season, page=1)["paging"]["total"]
        for page in range(2, min(total, MAX_FREE_PAGE) + 1):
            need("players", team=team_id, season=season, page=page)
    return todo


def _quiet(fn, *args):
    """Run fn with its prints captured, so stdout stays one JSON line."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        result = fn(*args)
    return result, buf.getvalue()


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd == "quota":
            out = {"remaining": ApiFootball().quota_remaining()}
        elif cmd == "plan":
            todo = plan(ApiFootball(), int(argv[2]))
            out = {"pending": len(todo), "requests": todo}
        elif cmd == "fetch":
            req = json.loads(argv[2])
            api = ApiFootball(min_interval_s=0)  # Temporal's worker does the rate limiting
            cached = api.is_cached(req["endpoint"], **req["params"])
            body = api.get(req["endpoint"], **req["params"])
            out = {"cached": cached, "results": body.get("results"), "remaining": api.requests_remaining}
        elif cmd == "silver":
            _, log = _quiet(silver.build)
            out = {"log": log.strip().splitlines()}
        elif cmd == "dq":
            code, log = _quiet(dq.main)
            out = {"passed": code == 0, "checks": log.strip().splitlines()}
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except QuotaExhausted as e:
        print(json.dumps({"error": "quota", "detail": str(e)}))
        return EXIT_QUOTA
    except RateLimited as e:
        print(json.dumps({"error": "rate_limit", "detail": str(e)}))
        return EXIT_RATE
    except PlanRestricted as e:
        print(json.dumps({"error": "plan", "detail": str(e)}))
        return EXIT_PLAN
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
