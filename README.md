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
.venv/bin/pip install duckdb pandas requests boto3 pytest "moto[s3,ssm]" databricks-sdk
cp .env.example .env                                   # add API_FOOTBALL_KEY
```

## Commands

```bash
# ingest (same steps the Step Functions state machine runs: plan, then fetch batches)
.venv/bin/python -m footdata.run_local --season 2024 --dry-run          # what would be fetched
.venv/bin/python -m footdata.run_local --season 2024                    # fetch within today's quota
.venv/bin/python -m footdata.run_local --season 2024 --leagues 39 --teams 49

.venv/bin/python -m footdata.silver_local     # raw per-match JSON -> DuckDB silver (local stand-in for Databricks)
.venv/bin/python -m footdata.dq               # data-quality checks (per-match goal reconciliation, ...)
.venv/bin/python -m ballon_dor.ground_truth   # Wikipedia -> reference/ballon_dor_men.csv
.venv/bin/python -m pytest -q
```

## Layout

- `footdata/`: shared data layer: API-Football client, raw store (local / S3), ingest plan, Lambda handlers, local silver + DQ
- `ballon_dor/`: project 3 code (ground truth now; features and scoring next)
- `reference/`: small, checked-by-hand reference data kept in git (Ballon d'Or results 2022 to 2026, raw Wikipedia text)
- `data/`: everything generated (raw JSON under `data/raw/api-football/`, DuckDB); not in git
- `docs/projects/`: specs for all three projects
