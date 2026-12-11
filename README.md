# football-analytics

Football (soccer) analytics side projects that share one data layer: API-Football → S3 / Databricks (bronze, silver, gold),
orchestrated with EventBridge Scheduler + Step Functions + Lambda. Architecture: [docs/projects/03-ballon-dor.md](docs/projects/03-ballon-dor.md#architecture-decided-2026-12-11-revised-aws-native-orchestration).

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

## Layout

- `ballon_dor/`: project 3 code (ingest, features, scoring)
- `reference/`: small, checked-by-hand reference data kept in git (Ballon d'Or results 2022 to 2026, raw Wikipedia text)
- `data/`: everything generated (API cache, DuckDB); not in git
- `docs/projects/`: specs for all three projects
