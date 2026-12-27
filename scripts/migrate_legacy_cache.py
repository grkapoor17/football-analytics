"""One-off: move responses fetched by the old per-team ingest (data/raw/api_football/,
keyed by request hash) into the new raw layout, so we don't pay for them twice.

Only fixture lists and single-match details carry over. The per-team season
aggregates are replaced by per-match data and stay where they are.

    python scripts/migrate_legacy_cache.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from footdata.ingest import envelope  # noqa: E402
from footdata.store import LocalStore, detail_key, index_key  # noqa: E402

LEGACY = ROOT / "data" / "raw" / "api_football" / "fixtures"


def main() -> int:
    store = LocalStore(ROOT / "data" / "raw")
    moved = 0
    for path in sorted(LEGACY.glob("*.json")):
        body = json.loads(path.read_text())
        params = body["params"]
        fetched_at = datetime.fromtimestamp(body["fetched_at"], tz=timezone.utc)
        if "league" in params and "season" in params:
            key = index_key(params["league"], params["season"], fetched_at)
            store.put_json(key, envelope("fixtures", params, fetched_at, body["response"]))
        elif "id" in params:
            item = body["response"][0]
            key = detail_key(item["league"]["id"], item["league"]["season"], item["fixture"]["id"], fetched_at)
            store.put_json(key, envelope("fixtures", params, fetched_at, item))
        else:
            continue
        moved += 1
        print("->", key)
    print(f"{moved} objects migrated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
