# Ballon d'Or leaderboard

Who *should* win the Ballon d'Or, and who the jury *will* pick, ranked every night from match data.

**Live:** https://jury.football

![The 2023 award as a ballot: the merit ranking printed with Messi first, the jury forecast written over it in pen](docs/img/leaderboard.png)

Two rankings, side by side:

- **Merit ranking** (who should win): scores every player in the top-5 leagues on the award's official criteria (individual
  performance, big matches, decisive moments, team success and honours, fair play). Each player is compared with
  players in the same position, so a centre-back is judged against centre-backs.
- **Jury forecast** (who will win): a ridge regression fitted on how the jury actually voted in 2022–2026, which learns what voters
  reward (goals, Champions League knockouts, the summer's tournament) beyond the criteria.

The interesting part is where they disagree. Opening a player shows each part of the score with the sum filled in and
what's behind it: stat percentiles, every big match, every decisive goal with the points it earned, the club's league
and Champions League finish, cards, and a filterable match log.

![A player's breakdown: Messi's team and honours part, with PSG's league title and Argentina's World Cup](docs/img/breakdown.png)

## Results

Backtest on 10 awards. 2022–2026 (judged on the season) are tested leave-one-award-out: each is predicted by a model
fitted on the other four, ranking the whole player pool as it would live. 2016–2019 and 2021 (judged on the calendar year;
2020 was cancelled) are scored by the model fitted on 2022–2026, which never saw them, so they're a true out-of-sample test.

| Award | Winner | Merit ranking | Jury forecast |
|---|---|---|---|
| 2016 | Cristiano Ronaldo | **1st** | **1st** |
| 2017 | Cristiano Ronaldo | **1st** | **1st** |
| 2018 | Luka Modrić | 84th | 4th |
| 2019 | Lionel Messi | 2nd | **1st** |
| 2021 | Lionel Messi | **1st** | **1st** |
| 2022 | Karim Benzema | 4th | **1st** |
| 2023 | Lionel Messi | **1st** | 2nd |
| 2024 | Rodri | 2nd | 5th |
| 2025 | Ousmane Dembélé | 4th | 2nd |
| 2026 | Harry Kane | 2nd | **1st** |

- Jury forecast: the winner is 1st in 6 of 10 awards and in its top 3 in 8 of 10; 42 of the 50 real top 5s are in its
  top 10, and 84 of the 100 real top 10s in its top 20.
- Its biggest inputs are goals and whether the player won one of the season's big individual awards (a league's player of
  the season, UEFA Player of the Year, the Euros / World Cup / Copa América best player). Goals alone can't see midfielders
  and defenders who win on trophies and control; adding the awards took Modrić 2018 from 33rd to 4th, Van Dijk 2019 (2nd in
  the real vote) from 13th to 4th, and Rodri 2024 from 6th to 5th. The awards come out in May–August, so during a season the
  forecast leans on goals and trophies. Player positions before 2022 are less reliable in the source data, which also hurts
  Modrić's merit rank.
- The merit ranking is deliberately not tuned to the votes: it answers "who should win", so it's a sanity check rather
  than a target. Adding national-team tournaments took Messi 2023 from 4th to 1st and Rodri 2024 from 5th to 2nd.

## How it works

```
EventBridge Scheduler (00:30 UTC)
  └─ Step Functions: football-ingest
       ├─ plan    (Lambda)  which fixtures are new or changed, within the API quota
       ├─ fetch   (Lambda)  API-Football → raw JSON in S3, batched 20 matches per request
       ├─ sync    (Lambda)  new raw objects → a Databricks volume
       ├─ job     (Lambda)  runs the Databricks job football_daily and waits
       │    bronze → silver → data-quality gate → gold → merit ranking → jury forecast → leaderboard
       └─ publish (Lambda)  gold tables → small JSON files + player photos in the site bucket
Site: Vue 3 + TypeScript, private S3 bucket behind CloudFront, served on jury.football by a Cloudflare Worker
```

- **Data**: 26,000+ matches and 900,000+ player-match rows from 2015-16 on: Premier League, La Liga, Serie A,
  Bundesliga, Ligue 1, Champions League, the domestic cups (FA Cup, Copa del Rey, Coppa Italia, DFB-Pokal, Coupe de
  France: only ties with a top-flight club), and the World Cup, Euros, Copa América, Africa Cup of Nations and Asian Cup.
- **Data quality**: every run checks score vs. player goals vs. goal events, coverage, full round-robins, key
  uniqueness and minutes. A FAIL stops the job before gold, so a bad load never reaches the site.
- **Merit ranking** (`databricks/sql/05_ballon_dor.sql`): position-relative percentiles over per-90 stat sets,
  big-match weighting by round and opponent strength, decisive points from the running score of each match, team
  honours (league, Champions League, domestic cup, national-team tournament) and strength weighted by minutes at each club.
- **Jury forecast** (`ballon_dor/projected_vote.py`, `databricks/sql/06_projected_vote.sql`): ridge regression on
  sqrt(points share) with standardised features, fitted offline with numpy; the job scores it with a join.
- **Infrastructure**: everything in Terraform (`infra/`); secrets in SSM Parameter Store, never in state or git. The
  whole thing runs inside the AWS and Databricks free tiers.

## Repository

| Path | What's there |
|---|---|
| `footdata/` | API-Football client, ingest planning, Lambda handlers, the Databricks sync and publish steps |
| `databricks/` | the Databricks Asset Bundle: the daily job and its SQL (bronze → leaderboard) |
| `ballon_dor/` | ground truth from Wikipedia, player matching, the jury-forecast fit and backtest |
| `infra/` | Terraform: Step Functions, Lambdas, scheduler, alerts, S3 + CloudFront site; the jury.football Worker (`infra/cloudflare/`) |
| `web/` | the leaderboard site (Vue 3 + TypeScript + Vite) |
| `reference/` | small hand-checked reference data: past results, fitted weights, backtest |
| `docs/projects/` | the design doc and decision log ([Ballon d'Or](docs/projects/03-ballon-dor.md)), plus two planned projects |

## Running it

```bash
python3.11 -m venv .venv && .venv/bin/pip install duckdb pandas requests boto3 pytest "moto[s3,ssm]" databricks-sdk numpy
cp .env.example .env                                     # API_FOOTBALL_KEY
.venv/bin/python -m pytest -q                            # unit tests
.venv/bin/python -m footdata.run_local --season 2025 --dry-run   # what an ingest would fetch
```

Deploying needs an AWS account, a Databricks workspace and an API-Football key: see [infra/README.md](infra/README.md)
and [databricks/README.md](databricks/README.md). The site: [web/README.md](web/README.md).

## Data and credits

- Match data and player photos: [API-Football](https://www.api-football.com). Not redistributed here; the pipeline
  fetches it with your own key.
- Past Ballon d'Or results: Wikipedia, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
  (`reference/wikipedia/`, `reference/ballon_dor_men.csv`).
- Not affiliated with the Ballon d'Or, France Football or any club.
