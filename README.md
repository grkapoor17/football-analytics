# football-analytics

Football (soccer) analytics side projects that share one data layer (API-Football, then DuckDB).

| # | Project | Status | Spec |
|---|---|---|---|
| 3 | **Ballon d'Or leaderboard**: model ranking vs. projected vote, with explanations | In progress | [docs/projects/03-ballon-dor.md](docs/projects/03-ballon-dor.md) |
| 2 | Referee and foul analytics: home bias, cards per foul, per-referee effects | Backlog | [docs/projects/02-referee-analytics.md](docs/projects/02-referee-analytics.md) |
| 1 | AI referee for disputed decisions: consistent rulings based on the Laws and past cases | Backlog | [docs/projects/01-ai-referee.md](docs/projects/01-ai-referee.md) |

## Setup

```bash
~/.pyenv/versions/3.11.9/bin/python -m venv .venv.nosync && ln -s .venv.nosync .venv
mkdir data.nosync && ln -s data.nosync data          # Desktop is iCloud-synced; *.nosync is skipped
.venv/bin/pip install duckdb pandas requests pytest
cp .env.example .env                                   # add API_FOOTBALL_KEY
```

## Commands

```bash
.venv/bin/python -m ballon_dor.ground_truth            # Wikipedia -> reference/ballon_dor_men.csv
.venv/bin/python -m ballon_dor.api_football status     # API-Football plan + quota
.venv/bin/python -m ballon_dor.api_football coverage   # what the plan covers this season
.venv/bin/python -m pytest -q
```

## Orchestration (Temporal, TypeScript)

The daily ingest runs as a durable Temporal workflow in `orchestration/`. It plans which
requests are still missing, fetches them under the API's per-minute limit, sleeps until the
daily quota resets (00:05 UTC), resumes, and builds silver and runs the data-quality checks at the end.

```bash
brew install temporal
cd orchestration && npm ci
npm run server                 # terminal 1: Temporal dev server (state in data/temporal.db), UI at :8233
npm run worker                 # terminal 2: runs workflow and activity code
npm run ingest -- 2024         # start (or attach to) the 2024-25 ingest
npm run status -- 2024         # live progress
npm test                       # workflow tests on Temporal's time-skipping test server
```

Python stays the data layer. TypeScript only decides when and how often each step runs.
Each activity shells out to `python -m ballon_dor.tasks <cmd>`, a single idempotent step whose exit code
tells Temporal whether to retry (rate limit), wait (quota) or stop (plan restriction).

## Layout

- `ballon_dor/`: project 3 code (ingest, features, scoring)
- `reference/`: small, checked-by-hand reference data kept in git (Ballon d'Or results 2022 to 2026, raw Wikipedia text)
- `data/`: everything generated (API cache, DuckDB); not in git
- `orchestration/`: Temporal workflow, worker and client (TypeScript)
- `docs/projects/`: specs for all three projects
