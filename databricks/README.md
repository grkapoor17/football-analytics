# databricks: the bronze → silver → gold job

A [Databricks Asset Bundle](https://docs.databricks.com/dev-tools/bundles/) with one job,
`football_daily`, run on the workspace's Serverless Starter Warehouse. The AWS state machine
starts it after the sync step (see `infra/`); it has no schedule of its own.

```
sql/01_bronze.sql   COPY INTO bronze.api_football_raw from /Volumes/football/bronze/raw (each file once)
sql/02_silver.sql   MERGE latest doc per match / per fixture list; rebuild the 5 typed tables
sql/03_dq.sql       checks → silver.dq_results; raises (stops the job) if any FAIL
sql/04_gold.sql     gold.team_match, gold.player_match, gold.referee_match
```

```bash
cd databricks
databricks bundle validate             # uses the `football` CLI profile
databricks bundle deploy
databricks bundle run football_daily   # by hand; normally the AWS pipeline starts it
```

Everything is idempotent: re-running loads no file twice, MERGE only moves to newer
documents, and the silver/gold tables are rebuilt atomically (`CREATE OR REPLACE`, with
table history).

**One-time setup (already done):** catalog `football` (UI, Default Storage), schemas
`bronze` / `silver` / `gold`, managed volume `football.bronze.raw`.

**When the DQ gate fails:** the job and the AWS run both fail and email you; gold keeps the
last good version. See what failed:

```sql
SELECT check_name, status, detail FROM football.silver.dq_results
WHERE run_at = (SELECT max(run_at) FROM football.silver.dq_results);
```
