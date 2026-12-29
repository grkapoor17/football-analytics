# infra: AWS (ingest)

Account: the `football` AWS project, region **us-east-2**. Log in with
`aws login --profile football` (credentials expire; run it again when they do).
Terraform is at `~/.local/bin/terraform` (or on PATH as `terraform`).

```
bootstrap/   S3 bucket for Terraform state (local state, run once)
aws/         raw bucket, API key + Databricks token parameters, plan/fetch/sync/
             databricks-job Lambdas, Step Functions, daily schedule, failure alerts
```

Daily run (00:30 UTC): for each season, plan → fetch new or settled matches into S3;
then **sync** pushes every new S3 object into the Databricks volume
`/Volumes/football/bronze/raw` as a few gzipped NDJSON files; then, if anything was
synced, it starts the Databricks job `football_daily` (see `databricks/`) and waits for it.
A failed job (e.g. the DQ gate) fails the run and sends the alert email.

## First-time setup

```bash
# 1. state bucket (5 resources)
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap apply

# 2. local config (both files are git-ignored)
echo "bucket = \"$(terraform -chdir=infra/bootstrap output -raw state_bucket)\"" > infra/aws/backend.hcl
cp infra/aws/terraform.tfvars.example infra/aws/terraform.tfvars   # set alert_email

# 3. build the Lambda zip, then plan and apply the main stack
.venv/bin/python scripts/build_lambda.py
terraform -chdir=infra/aws init -backend-config=backend.hcl
terraform -chdir=infra/aws plan
terraform -chdir=infra/aws apply

# 4. put the real API key in SSM (never in Terraform or git)
aws ssm put-parameter --profile football --name /football-analytics/api-football-key \
  --type SecureString --overwrite --value "$(grep '^API_FOOTBALL_KEY=' .env | cut -d= -f2-)"

# 5. Databricks token: workspace → profile icon → Settings → Developer → Access tokens
#    → Generate new token (comment football-sync, long lifetime). Paste it at the silent
#    prompt; it never lands in shell history. Prints the new parameter version.
read -rs DBX_TOKEN && aws ssm put-parameter --profile football \
  --name /football-analytics/databricks-token --type SecureString --overwrite \
  --value "$DBX_TOKEN" --query Version --output text; unset DBX_TOKEN

# 6. click the confirmation link AWS emails to alert_email

# 7. optional: upload matches already fetched locally, so they aren't fetched again
aws s3 sync --profile football data/raw/api-football \
  "s3://$(terraform -chdir=infra/aws output -raw raw_bucket)/raw/api-football"

# 8. run once by hand instead of waiting for 00:30 UTC
eval "$(terraform -chdir=infra/aws output -raw run_now)"
```

## Day to day

- **Code change in `footdata/`:** rebuild the zip, then `terraform -chdir=infra/aws apply`
  (only the Lambdas change, because the zip is reproducible).
- **Switching to API-Football Pro:** in `terraform.tfvars`, put the current season first,
  set `api_batch_size = 20`, lower `api_min_interval_s`, then apply.
- **Pause the daily run:** `schedule_enabled = false`, then apply.
- **Databricks token expired or revoked:** the run fails at Sync within seconds with
  `DatabricksAuthError` (never retried). Generate a new token and repeat setup step 5;
  the next run picks it up. Nothing is lost: the sync cursor only moves after a
  successful upload, so the next run sends everything it missed.
- **Re-send everything to Databricks:** delete `s3://<raw bucket>/state/sync_watermark.json`.
- **Domestic cups** (FA Cup 45, Copa del Rey 143, Coppa Italia 137, DFB-Pokal 81, Coupe de France 66)
  are part of the daily jobs, like the leagues, but only matches with a club from that country's top
  flight are fetched (planned from the league's stored fixture list): about 230 a season, not the
  hundreds of amateur ties in the early rounds. A cup waits until its league's list is stored.
- **International tournaments** (World Cup, Euros, Copa America, league ids 1/4/9) are a
  one-off backfill, not part of the daily jobs: once played, their fixtures never change.
  `backfill_tournaments.json` lists every edition from 2016 (~40 requests with `ids=`). Run it
  with the same state machine; matches already in S3 are skipped, so re-running is free:
  ```sh
  aws stepfunctions start-execution --profile football \
    --state-machine-arn "$(terraform -chdir=infra/aws output -raw state_machine_arn)" \
    --input file://infra/aws/backfill_tournaments.json
  ```
  For a new edition (Euro 2028), add a job and run it again once the final is played.

## Cost

Everything here sits in the AWS free tier at one run a day: Step Functions (about 10–20
transitions a run), Lambda (a few minutes a day at 256–512 MB), EventBridge Scheduler,
SNS email, S3 (MBs), CloudWatch Logs (kept 14 days). The project's $20 spend limit is the
backstop.
