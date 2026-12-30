# Project 3: Ballon d'Or leaderboard

**Status:** in progress (started 2026-12-06)
**Live season:** 2026-27 (August 2026 to July 2027), for the 2027 Ballon d'Or
**Backtest seasons:** 2021-22 to 2025-26 (the 2022 to 2026 awards)

## What it is

A weekly leaderboard of the top Ballon d'Or candidates, with two rankings side by side:

| Ranking | Question it answers | Bias |
|---|---|---|
| **Model ranking** | Who *should* win, judged on the official criteria with every position treated fairly | Neutral by design |
| **Projected vote** | Who *will* win, given how the jury has actually voted | Learned from past voting, so it includes the jury's lean toward forwards and trophies |

On the site these are labelled **Merit ranking** and **Jury forecast** (since 2026-12-29), so a reader doesn't need to know what "the model" is. Code, tables and URLs keep `model` / `projected`.

Where the two disagree is the story ("the model has Saliba 4th; voters will have him 19th").
Every ranked player gets a breakdown of their score plus a short written explanation.

## Why two rankings

From the past results we parsed (`reference/ballon_dor_men.csv`, 2022 to 2026 awards):

- Forwards took **17 of 25 top-5 places**, midfielders 7, defenders 1, goalkeepers 0.
- Four of five winners were forwards. The exception was Rodri in 2024.

A ranking that is fair to defenders can't also predict the vote well. Rather than pick one,
we publish both and show the gap between them.

## Official criteria (2024 rules onward)

1. Individual performance and decisive character
2. Team performance and honours
3. Class and fair play

Season window: August to July. Jury: 100 journalists, one from each of the top 100 FIFA-ranked nations.
Points per voter changed in 2024 (10 picks, 15/12/10/8/7/5/4/3/2/1, 6,700 points in total),
so the backtest uses each player's **share of all points**, not raw points.

## Model ranking: scoring

Each player's score is a weighted sum of three pillars, which map to the official criteria.

### Pillar 1: Individual performance and decisive impact (55%)

| Part | Weight | How |
|---|---|---|
| Season performance | 25% | Per-90 stats turned into percentiles **within the player's position group** (GK, CB, FB, DM/CM, AM/W, ST), each group with its own stat set. Scaled by availability (share of team minutes). |
| Big-match performance | 20% | The same composite, counting only matches against top-quartile Elo opponents plus knockout ties (Champions League round of 16 onward, cup finals, international tournament knockouts). Each match is weighted by its importance. |
| Decisive moments | 10% | Goals, assists, saves and clearances that changed the result (equaliser, winner, last-minute save), weighted by the stage of the match. |

Position stat sets (first version, to be tuned):

- **ST / AM / W:** non-penalty goals, xG, assists, xA, shot-creating actions, successful dribbles, progressive carries
- **DM / CM:** progressive passes, passes into the final third, tackles + interceptions, ball recoveries, pass completion under pressure (if available)
- **FB / CB:** tackles + interceptions, aerials won, clearances, blocks, progressive passes, dribbled-past rate (inverted)
- **GK:** goals prevented (post-shot xG minus goals conceded), save %, crosses claimed, sweeper actions

### Pillar 2: Team performance and honours (35%)

- Trophies, weighted: Champions League > World Cup / Euros / Copa América > league title > domestic cup > others.
  Players only get credit in proportion to their share of the team's minutes.
- How far the team went in each competition, and how much its Elo rose over the season.
- The player's share of the team's output (goal contributions, or defensive actions for defenders).

### Pillar 3: Class and fair play (10%)

This is hard to measure, so it only ever **subtracts** points: straight red cards, suspensions, violent conduct.
Clean players score full marks.

### v1 as built (2026-12-28)

What the data allows, versus the plan above:

| Plan | v1 |
|---|---|
| Position groups GK, CB, FB, DM/CM, AM/W, ST | From each lineup's formation + grid slot, when the lineup is consistent with the API's G/D/M/F letters; otherwise the letter (D → CB, M → DM/CM, F → ST). Season role = minutes-weighted, grid roles counted 4× the letter. |
| Per-90 stat sets with xG, xA, progressive actions | No player xG/xA/progressive data. ST: npG, assists, shots on target, key passes, dribbles, rating. AM/W: + fouls drawn. DM/CM: key passes, passes, accurate passes, tackles + interceptions, duels won, assists, npG, rating. FB: tkl+int, duels, key passes, assists, dribbles, dribbled past (−), rating. CB: tkl+int, blocks, duels, accurate passes, dribbled past (−), team conceded (−), rating. GK: goals prevented (2024-25 on), saves, conceded (−), clean-sheet rate, penalties saved, rating. Pool: ≥ 900 minutes. |
| Availability | Minutes ÷ 90% of the team's matches (a mid-season mover: his teams' matches between his first and last appearance). |
| Big matches vs top-quartile Elo | Opponent in the top quarter of its league table, or Champions League knockouts weighted by round (R16 1.1, QF 1.3, SF 1.6, final 2.0). ≥ 180 weighted minutes to qualify, scaled up to 540. |
| Decisive moments | Winning goals (the goal that made it one more than the loser's total) 1.0, equalisers that earned a draw 0.6; ×1.5 from the 80th minute, ×2 in UCL knockouts, ×3 in the final; assists half. Keepers: penalties saved + missed shootout kicks they faced (0.5 × stage). |
| Honours, progress, Elo rise | League title (0.6) + Champions League (1.0), UCL stage reached, team PPG percentile; weighted by the player's minutes at each club and his availability (70%), plus his share of team output (30%: goals + assists, or defensive actions for CB/FB/GK). No cups, no internationals. |
| Fair play | 1 − 0.3 per straight red − 0.1 per second yellow. |

**Backtest (sanity check, not a tuning target):** every winner 2022–2026 is in the model's top 5.

| Award | Winner (model rank) | Real top 5 in model top 10 | Real top 10 in model top 20 | Real top 30 in model top 50 |
|---|---|---|---|---|
| 2022 | Benzema (4) | 3 | 8 | 23 |
| 2023 | Messi (4) | 5 | 7 | 21 |
| 2024 | Rodri (5) | 3 | 6 | 21 |
| 2025 | Dembélé (4) | 4 | 8 | 24 |
| 2026 | Kane (2) | 3 | 7 | 17 |

Where it disagrees, it's usually something the data can't see: Rodri 4th in 2026 (941st here) after 1,860 club minutes in 2025-26, so presumably the World Cup; Carvajal 4th in 2024 (29th), probably on Euro 2024. The model ranking stays club-only; the projected vote now sees the tournaments (Carvajal 5th there, Rodri 2026 49th).
147 of 150 real top-30 rows link to an API id (`reference/ballon_dor_player_ids.csv`); the other 3 play outside Europe.

**Known v1 limits:** pre-2022 grids are often in list order, so some attackers get the wrong attacking role (Benzema AM/W in 2021-22); mid-season the honours part barely separates players (no titles yet, every UCL side in the league stage), so the live ranking is noisier until spring; no cups or internationals.

## Projected vote: learned from past voting

- Training rows: every player in the top 30 for each award from 2022 to 2026, plus a sample of strong players who weren't nominated (all with a share of 0).
- Features: the three pillar scores, plus things voters seem to reward: goals, Champions League winner, major international trophy, a forward flag, how famous the club is, and the stat lines people talk about.
- Model: something simple and readable (ridge regression on points share, or pairwise logistic ranking).
  With about 150 to 300 rows, the weights *are* the finding ("voters reward a Champions League title as much as X goals").
- Evaluation: **leave one season out**. Train on four awards, predict the fifth. Measure: was the winner ranked 1st? Was the winner in the top 3? How many of the real top 5 are in our top 10? Rank correlation over the real top 10.

### v1 as built (2026-12-28)

- **Features** (`gold.vote_features`, one row per player-season in the model pool): the five model parts; goals and assists
  (scaled to a full season while the season is running); goals and goal contributions in Champions League knockouts;
  won the Champions League / league; Champions League stage reached; attacker / defender / keeper flags; club prestige
  (share of the previous 5 seasons the club reached the Champions League knockouts); and, from the international
  tournaments below, won a World Cup / Euros / Copa América, stage reached, goals + assists there.
- **Training:** per award, the real top 30 that are in the pool plus the model's top 100 who weren't nominated (share 0).
  Target sqrt(points share). Ridge, standardised features, strength picked by inner leave-one-season-out.
- **Fitted offline, scored daily:** the weights go to `reference/projected_vote_weights.csv`, uploaded to the reference
  volume; task `projected_vote` applies them to every season as a weighted sum. Refit once a year after the award:
  add the new top 30 to `reference/ballon_dor_men.csv` and that season's individual-award winners to
  `reference/individual_awards.csv` (see 2026-12-30 below), rerun `match_players` (and `--awards`) and `projected_vote --upload`.

**Backtest (leave one award out; the held-out season's whole pool is ranked, as live).** "Before" = v1 without international
tournaments (PR #5); the model ranking is club-only and didn't change.

| Award | Winner | Projected rank (before → now) | Model rank | Real top 5 in top 10 (proj / model) | Spearman, real top 10 (proj / model) |
|---|---|---|---|---|---|
| 2022 | Benzema | **1** → **1** | 4 | 4 / 3 | 0.39 / −0.04 |
| 2023 | Messi | 18 → **2** | 4 | 4 / 5 | 0.83 / 0.79 |
| 2024 | Rodri | 12 → 6 | 5 | 4 / 3 | 0.03 / 0.41 |
| 2025 | Dembélé | 2 → 2 | 4 | 3 / 4 | 0.37 / 0.73 |
| 2026 | Kane | **1** → **1** | 2 | 3 / 3 | 0.50 / 0.32 |
| **Total** | | 2/5 first, 3/5 → **4/5 top 3** | 0/5 first, 1/5 top 3 | 17 → 18 / 18 of 25 | 0.31 → 0.42 / 0.44 |

Real top 10 in our top 20: 38 → 41 of 50 (model ranking 36). The projected vote picks the winner more often; the model ranking
still orders the rest of the top 10 slightly better. Rodri 2024 is the remaining miss: a midfielder with 1 Euro goal, behind
the season's big scorers (Kane 44, Mbappé 35); the jury rewarded control the features don't capture. A pairwise logistic ranking
(the spec's other option) was tried under the same protocol before the tournaments were added and did worse (12–13 of 25 real
top-5 in its top 10), so ridge stays.

**What the jury rewards** (final fit, weight per standard deviation of the feature, in sqrt(points share)): goals +0.033 >
won a World Cup / Euros / Copa America +0.022 ≈ goals + assists at that tournament +0.019 > Champions League winner +0.016 ≈
UCL knockout goal contributions +0.015 > UCL knockout goals +0.012 ≈ the model's team & honours part +0.011. Being an attacker is
−0.013 *once goals are counted*: the jury rewards the goals, not the position. Stage reached has a small negative weight because
it overlaps "won" (a lost final adds nothing beyond the goals scored there). With 5 awards these are rough.

### International tournaments (2026-12-28)

- World Cup (league id 1), Euros (4), Copa America (9), every edition from 2016; Africa Cup of Nations (6) 2019, 2021, 2023, 2025
  and Asian Cup (7) 2023 (AFCON 2017 and Asian Cup 2019 have no player stats). One-off backfills
  (`infra/aws/backfill_tournaments.json`), not part of the daily jobs.
- **Qualifiers:** some API seasons include them (Euro 2020; AFCON 2019, whose qualifying groups are also called "Group Stage").
  `silver.fixtures.is_qualifier` = a qualifying / preliminary round, or more than 60 days before that edition's final.
- **In the model ranking (since 2026-12-28)**, where the award's criteria point; season performance, availability, role and team
  strength stay club-only (3-7 matches, and not every player gets a tournament):
  - big matches: tournament knockouts, weighted like the Champions League (×1.1 round of 16 … ×2 final; round of 32 and the
    third-place match ×1); group games aren't big;
  - decisive moments: winners, late equalisers and shootout saves; knockouts ×2, the final ×3;
  - team and honours: a win adds to the club honours (World Cup 1, Euros / Copa 0.8, AFCON / Asian Cup 0.6; Champions League 1,
    league 0.6), divided by 1.6 and capped at 1;
  - fair play: tournament reds and second yellows count.
- **An awarded final counts:** the data has the AFCON 2025 final as a walkover (Morocco 3–0 Senegal, status WO, no match
  detail), so tournament stages come from the fixture list, not from matches with detail.
- **Season mapping:** a tournament's API season is the calendar year. `club_season` = the season the match falls in (August
  boundary): Euro 2024 → 2023-24 (2024 award), the 2022 World Cup (Nov–Dec) → 2022-23, the 2026 World Cup → 2025-26.
- `gold.player_tournament`: one row per player per tournament: apps, minutes, goals, assists, knockout goals + assists, stage
  reached (like `ucl_stage`; 3rd-place final = semi-final, round of 32 = 0.3), won. A player gets his team's stage if he played.

### Domestic cups (2026-12-29)

- FA Cup (45), Copa del Rey (143), Coppa Italia (137), DFB-Pokal (81), Coupe de France (66), 2015-16 on. Ingested daily with
  the leagues, but only ties with a club from that season's top flight (planned from the league's fixture list): 2,455
  matches, about 230 a season, ~190 requests for the whole backfill.
- **In the model ranking**, where the criteria point, lighter than the Champions League; season performance, availability,
  role and output share stay league + Champions League (early rounds are rotated sides against lower divisions):
  - big matches: the final ×1.6 and semi-finals ×1.3; earlier rounds only against a top-quarter side (×1, like the league);
  - decisive moments: final ×2, semi-finals ×1.5, earlier rounds ×1 but only against a top-flight side; shootout saves too;
  - honours: a win adds 0.2 (Champions League 1, league 0.6), inside the same ÷1.6 and cap;
  - fair play: cup reds and second yellows count (Mbappé's red in the 2019 Coupe de France final: 8th → 14th).
- `gold.team_season` gets `cup_competition`, `cup_round` (the last round played, replays folded in) and `cup_winner`.
- Effect: every winner's merit rank unchanged (2022-2026: 4, 1, 2, 4, 2). Inside each season's top 20 the moves are cup
  doubles (Lewandowski 2018-19 13th → 6th, two goals in the DFB-Pokal final; Alex Sandro 2016-17 23rd → 8th). The biggest
  score moves (up to +17) are fringe players whose few big matches were cup games: cup keepers (Safonov, PSG 2024-25) and
  Buffon in Juventus's 2019-20 Coppa Italia run. Jury forecast refitted: same winner ranks, 20/25 and 42/50, mean Spearman
  0.46 → 0.48.

## Explanations

- Each player gets a structured JSON payload: their pillar scores, the 3 parts of their score that help most and the 3 that hurt most, key facts (for example "4 goals in 3 Champions League knockout matches against top-10 Elo teams"), and the trophies they've won.
- A Claude model writes 2 or 3 sentences **using only facts from that payload**.
- Guardrail: every number in the generated text must appear in the payload, or the text is regenerated. This is a cheap automated check that stops invented stats.
- Cost: about 30 players a week means pennies per run.

## Data

| Source | What | Cost | Status (2026-12-06) |
|---|---|---|---|
| **API-Football** | Fixtures, lineups, per-match player stats (passes, tackles, duels, dribbles, saves, rating), Champions League and international matches, referee per fixture | Free: 100 requests/day. Pro: about $19/mo, 7,500/day (price not verified on their live page) | **Needs sign-up and a key.** Main source. |
| Wikipedia | Past Ballon d'Or top 30 with points (ground truth) | Free | Done: 150 rows, 2022 to 2026 |
| Club Elo (api.clubelo.com) | Opponent strength for big-match weighting | Free | Timing out today. Fallback: compute our own Elo from API-Football results. |
| Understat | xG and xA for the top 5 leagues | Free | Site down for maintenance today ("We will come back soon") |
| FBref | Basic stats only | Free | Lost its Opta advanced stats in January 2026, so not useful for this |

**Plan (updated 2026-12-11): API-Football Pro (~$19/mo), pulled daily.** Data is stored per match:
each match's player stats, team stats, events and lineups, about 4 requests per match.
A normal day is about 50–200 requests, well under Pro's 7,500/day.
Backfilling past seasons is about 40k requests, done by a separate lower-priority workflow over roughly a week.
Storing per match also fixes the transfer bug by construction: each match row records who the player actually played for that day.

## Architecture (decided 2026-12-11, revised: AWS-native orchestration)

Goal: mirror Flagler Health's data stack (Databricks bronze/silver/gold, Unity Catalog, MongoDB → lakehouse CDC,
Vue/TypeScript/Express, Terraform) and run it for about $0 on top of API-Football Pro.
Orchestration uses AWS's own services. Temporal was tried (commit 5626a49, `orchestration/`) and dropped:
it needs an always-on server, and for a daily batch it's just a cron replacement. It gets its own project later.

```
EventBridge Scheduler (cron 09:00 UTC)
  └─> Step Functions: daily-pipeline
        1. Lambda plan         which matches are new or recent (re-fetch 3 days for corrections)
        2. Map (concurrency 1) → Lambda fetch_batch
                                 API-Football → S3 raw archive (bronze, dated keys)
                                              → Unity Catalog volume (Databricks Files API)
        3. Lambda cdc_mongo    fan votes changed since the saved checkpoint → volume
        4. Lambda databricks   run-now on job `football_daily`; then Wait 60s / get status loop
             Databricks job: bronze → silver (MERGE) → DQ gate → gold → scoring → leaderboard.json
        5. Lambda publish      leaderboard.json → S3 → CloudFront
        Catch on any step → SNS email
  └─> Step Functions: backfill (daily after the main run, until done)
        same fetch steps for past seasons, capped by whatever quota the daily run left
```

| Piece | Service | Monthly cost |
|---|---|---|
| Trigger | EventBridge Scheduler | free tier |
| Orchestration | Step Functions Standard (~50 state transitions a day, under the free tier) | ~$0 |
| Python tasks | Lambda (no VPC, so no NAT gateway) | free tier |
| Raw archive + site | S3 + CloudFront | ~$0 |
| Secrets | SSM Parameter Store (standard parameters, free) | $0 |
| Alerts | SNS email + AWS Budgets ($10) | $0 |
| Lakehouse | Databricks Free Edition: Delta, Spark, Unity Catalog, jobs | $0 |
| App database | MongoDB Atlas free tier (fan votes) | $0 |
| Vote API | Express (TypeScript) on a Lambda function URL | free tier |
| Infrastructure as code | Terraform: AWS, MongoDB Atlas, Databricks (if Free Edition allows) | $0 |

**Mapping to Flagler:** Databricks, Unity Catalog, MongoDB → lakehouse CDC, Vue/TypeScript/Express and Terraform all match.
Orchestration differs (Step Functions instead of Temporal). It's the AWS counterpart of the Google Workflows setup at Trajektory.

**Known compromises:**
- Free Edition can't connect to our own S3, so raw files are written to both S3 (the durable archive) and a Unity Catalog volume.
- Lambda has no fixed IP, so the Atlas free tier must allow connections from 0.0.0.0/0, protected by a strong per-user password.
  The proper fix is a VPC with a NAT gateway or PrivateLink, which costs real money. Accepted for a hobby project.
- Polling the Databricks job uses Step Functions transitions (about 2 per minute of job time). Fine at one run a day.

## Milestones

1. ✅ Repo scaffold and Ballon d'Or ground truth for 2022 to 2026
2. ✅ API-Football client, bronze cache, silver in DuckDB, DQ checks (free plan, 2024-25)
3. ✅ (dropped) Temporal ingest workflow, kept in git history for a separate Temporal project
4. ✅ Per-match ingest (fixture players, statistics, events, lineups) as Lambda handlers, with an S3-backed cache; tested locally on the free plan with a few 2024-25 matches
5. ✅ Terraform: S3, Lambdas, Step Functions (daily + backfill), EventBridge Scheduler, SSM, SNS, budget
6. ✅ Databricks Free Edition: Unity Catalog, volume, bronze → silver MERGE + DQ as job `football_daily`, started by Step Functions (bundle in `databricks/`)
7. ✅ Gold: player_match / team_match / referee_match; position groups and percentiles; model ranking v1; daily snapshots (`databricks/sql/05_ballon_dor.sql`)
8. ✅ Projected-vote model and leave-one-season-out backtest (`ballon_dor/projected_vote.py`, `databricks/sql/06_projected_vote.sql`)
   + ✅ International tournaments (World Cup / Euros / Copa America / AFCON / Asian Cup) as projected-vote features and in the model ranking (`gold.player_tournament`)
9. ⬜ Explanations with the number-checking guardrail
10. 🟡 Vue 3 leaderboard on S3 + CloudFront (model vs. projected jury vs. fans, rank-over-time chart): built (`web/`, `footdata/publish.py`, `infra/aws/site.tf`); fans column waits for milestone 11
11. ⬜ Fan votes: Express on Lambda + MongoDB Atlas, CDC into Databricks, MongoDB ↔ Delta count check

### Leaderboard v1 as built (2026-12-28)

- **Serving tables** (`databricks/sql/07_leaderboard.sql`, task `leaderboard`): `gold.leaderboard`, per season the top 50 of
  either ranking plus the real top 30, both ranks and the gap side by side; `gold.leaderboard_outside`, real top-30 players the
  model can't rank. `gold.projected_vote_daily` snapshots the live projected vote next to `gold.model_ranking_daily`.
- **Publish:** state-machine step `PublishLeaderboard` after a successful job → Lambda `football-publish` → `data/index.json`,
  `data/season-YYYY.json` (one per season, 2015-16 on), `data/history.json` (live season, daily ranks) in the site bucket,
  5-minute cache. All shaping is SQL; the Lambda only groups rows into files.
- **Site** (`web/`, Vue 3 + TS + Vite): season picker, model / projected toggle, one table with the other ranking's rank and
  the gap, the model score as a five-part bar, projected share of jury points, the real rank for past seasons; a row opens the
  breakdown, the facts and the rank-over-time chart. Links: `?season=&rank=projected&player=`. Past seasons' projections are
  in-sample (the final fit has seen them); the page says so and points to the backtest.
- **Hosting:** private S3 bucket + CloudFront (origin access control, default `*.cloudfront.net` domain, PriceClass_100).
  `scripts/deploy_site.sh` uploads the build; it never touches `data/` or `img/`.
- **Player photos** (added 2026-12-28): the publish step copies API-Football's headshots
  (`media.api-sports.io/football/players/<id>.png`, 150×150) into `img/players/` in the site bucket, so the page never links to
  their server; new players are fetched each run and stored ones refreshed after 30 days. Media requests don't use the API
  quota (checked: 0 requests counted). Rows carry `photo: true`; the page falls back to initials. They are current photos, so
  old seasons show players in today's kits.
- **Player breakdown** (added 2026-12-28): a row opens tabs per part, each showing the part's sum with the player's own
  numbers, plus a match log. Per player-season file `data/players/<season>/<id>.json` from four tables in
  `07_leaderboard.sql` (`leaderboard_matches` / `_events` / `_teams` / `_stats`), which read new intermediate tables in
  `05_ballon_dor.sql` (`player_match_model`, `model_stat_percentiles`, `decisive_events`); `model_ranking` also keeps the
  inputs behind each part. Checked: the shown sums reproduce every part for all 870 leaderboard rows.
- **Design: the ballot** (2026-12-29): the first look was the generic generated-page kit (system font, off-white page,
  identical rounded cards, an all-caps eyebrow, middle-dot meta strings, a dark stat-tile hero). The page now looks like the
  thing the award is decided on, a jury ballot. The top five sit on a printed slip in merit order; the jury forecast is
  written over it in blue pen (a ring where it agrees, "↓ 22 lower" where it doesn't), and the jury's top-five picks the
  slip leaves out are written in underneath. Gold appears only on the leader's box and the real winner's stamp. Type:
  Archivo (variable width; condensed for names, ranks and scores) and Kalam for anything the jury forecast says; both
  self-hosted in `web/public/fonts/` (OFL). The five part colours were re-picked for the paper and checked with the dataviz
  palette validator in light and dark. Mockups of this and a "matchday kit" alternative were compared before building.

## Open questions

- Do players at clubs outside Europe count (Messi in 2026, Quiñones)? First version: top 5 leagues only, with a "not in the model" note for the rare outside nominee.
- International matches count for a lot in tournament years. 2026-27 has no men's major tournament, so this season is simpler.
- Pillar weights (55/35/10) are a starting point. Fiddling with them until the backtest looks good would bias the model ranking toward voters, so tune only the projected vote against the backtest.

## Data log

**2026-12-11: free plan limits found**
- Seasons **2022 to 2024 only** (the 2022-23, 2023-24 and 2024-25 seasons). The current 2026-27 season needs a paid plan.
- The `players?league=` endpoint stops at **page 3** (60 players per league). We switched to `players?team=&season=`.
  That's about 2 pages per team, 96 teams, roughly 190 requests (2 days). Each response also includes the Champions League, Europa League and domestic cup stats.
- So we're building and testing everything on **2024-25** (the 2025 award, won by Dembélé) first.

**2026-12-11: stats filed under the wrong team after transfers (open)**
- Found by the goal-reconciliation check (`python -m ballon_dor.dq`): team goals from match results vs. the sum of its players' goals.
- Cause: the per-team endpoint files a past season's stats under the player's **current** club.
  2024-25 Chelsea includes João Pedro (10 Premier League goals, scored for Brighton) and Garnacho (6, for Man United).
  Without those 16 goals, Chelsea's gap is +3, which is normal for own goals.
- Planned fix: once every team is loaded, flag players whose rows show up on more than one club in the same competition and season, or whose club's goal total doesn't add up.
  For flagged players only, call `transfers?player=` (1 request each) and build a dated history of which club each player was at.
  Then assign each season's stats to the club the player was actually at. Keep the gap check as a regression test.

**2026-12-12: stats-under-the-wrong-team bug fixed by storing per match**
- Switched from per-team season totals to per-match detail (`fixtures?id=`, one request returns events, lineups, team stats with xG, and player stats).
- Chelsea 2024-25 Premier League: team goals 64 = players' goals 61 + 3 own goals in Chelsea's favour. The gap was −13 under the old per-team data.
  João Pedro now appears under Brighton and Garnacho under Man United.
- API-Football files an own-goal event under the team that **benefits**. The DQ check `team_goals_match_players` relies on this.
  Every team's score equals its players' goals plus own goals in its favour, in all 216 team-matches loaded so far.

**2026-12-12: quota timing and limits**
- The daily quota reset between 00:01 and 00:16 UTC, not exactly at 00:00. Schedule the daily run for 00:30 UTC or later.
  `plan_handler` reads the remaining quota from `/status` and never assumes a reset time.
- `fixtures?ids=` (20 matches per request) is blocked on the free plan. On the free plan one season is about 2,000 requests (about 3 weeks).
  On Pro, with `ids`, it should be about 100 requests. Check `ids` coverage after upgrading.

**2026-12-28: the full backfill in Databricks (23,204 matches, 2015-16 to 2026-27)**
- Sync → bronze → silver → DQ → gold runs in about 1 minute on the Starter Warehouse (job `football_daily`, 41 s).
- **Team xG exists only from 2022-23**: about half of 2022-23 team-matches, then nearly all from 2023-24. `goals_prevented` from 2024-25.
  So the model ranking can't lean on xG for 2015-2021; use goals, shots and ratings there, xG only where present.
- **Champions League qualifiers have no player stats** (781 matches); the main stage is covered except 13 matches.
  Only 6 league matches in 11 seasons lack player stats.
- **Player id 0** = players the API never registered (youth, qualifier squads). Silver stores NULL; their goals still count.
- **Two ids are shared by brothers**: 26242 (Nico / Keven Schlotterbeck), 21435 (Theo / Lucas Valls). Can't be repaired from the API;
  the DQ step reports them (INFO). Nico Schlotterbeck's early-career totals under 26242 include his brother's matches.
- **The source data has ~0.3% goal mismatches**, spread evenly across seasons: 41 matches with a goal event listed twice
  (e.g. Lazio v Genoa 2020, Radu at 40' and 41'), 75 where a scorer is missing from the player stats.
  The DQ gate WARNs up to 1% and FAILs above (the wrong-team bug broke ~10%).
- Sanity check, 2025-26 league goals: Kane 36 (Bayern), Haaland 27, Mbappé 25.

**2026-12-28: lineup grids before 2022-23 are unreliable**
- 30–60% of 2016-17 to 2021-22 lineups have grid slots that contradict the API's own position letters (slots filled in list order: Son as a Tottenham wing-back and Dier in midfield in 2021-22; Lewandowski in Bayern's No. 10 row). From 2022-23 it's 1–2%. 2015-16 has no grids.
- The role step only trusts a lineup's grid when keeper, back line and front line agree with the letters; about 20–49% of pre-2022 player-matches get a grid role, about 70% from 2022-23.
- Ligue 1 2025-26 had one awarded match (Nantes v Toulouse, AWD) with no match detail; "season complete" now means every fixture is in a final state (FT/AET/PEN/AWD/WO/CANC/ABD), not every team having played every match.
- Bounou is "Bono" in the API (manual override in `ballon_dor/match_players.py`).

**2026-12-28: international tournaments**
- Coverage (`leagues?id=`): events, lineups, team and player stats for every World Cup / Euros / Copa America from 2016 (2014
  World Cup has no stats). Euro 2020's season includes the 2019-20 qualifiers; only the tournament is used.
- Checks against known facts: Messi 7 goals + 3 assists at the 2022 World Cup, Mbappé 8; Yamal 1 + 4 and Rodri 1 goal at Euro
  2024; Kane 6 at the 2018 World Cup; winners Portugal/Chile 2016, France 2018, Brazil 2019, Italy/Argentina 2021, Argentina 2022,
  Spain/Argentina 2024; the data has Spain winning the 2026 World Cup.
- **A shared id with the same name:** Copa 2016 Mexico v Venezuela lists the keeper and the winger, both "Jesús Corona", as id 389.
  Name can't split them, so silver drops the id when it appears twice in one match (`api_player_id` keeps the API's value); the
  `unique_keys` check runs on the API id and WARNs up to 5 such rows, FAILs above (a pipeline duplication bug would hit thousands).

**2026-12-28: role ties made deterministic**
- Saving the model's intermediate steps as tables changed 1,588 ranks between two runs on the same data. The cause was older:
  a player's main role was `max_by(role, weighted minutes)`, and an exact tie (Castrop 2025-26: 704 weighted minutes at both FB
  and AM/W; Ginter 2016-17, Holding 2016-17) picked a different role per run, which moves every percentile in both role groups.
  A tie now goes to the role he played most recently. Against the run before: 4 players change role, six top-50 places swap by
  one (score changes ≤ 0.08). The rest of the diff is float noise (≤ 0.002 on a part).

**2026-12-28: tournaments in the model ranking**
- Real winners' model rank, before → after: Benzema 2022 4 → 4, Messi 2023 4 → 1, Rodri 2024 5 → 2, Dembélé 2025 4 → 4,
  Kane 2026 2 → 2 (winner in the top 3: 1/5 → 3/5). Mané 2022 (2nd) 29 → 14 with AFCON. Carvajal 2024 (4th) 29 → 49: his
  honours were already capped (Champions League + La Liga), and his Euro quarter-final red now costs fair play.
- Rank correlation with the real top 30, per award: 0.39/0.57/0.39/0.51/0.34 → 0.42/0.57/0.39/0.51/0.37.
- Projected vote refitted (alpha 100): real top 5 in our top 10 18 → 20 of 25, top 10 in top 20 41 → 42 of 50, mean Spearman
  (top 10) 0.42 → 0.46; winners' projected rank unchanged (1, 2, 6, 2, 1). The live 2026-27 season has no tournament, so its
  model ranking doesn't change; the projected vote now has Mbappé 1st and Raphinha 2nd.

**2026-12-29: accurate passes recovered for 2015-16 to 2019-20**
- The API's `passes.accuracy` is a count from 2020-21 on but a percentage string before ("86%", next to `total`), so
  `try_cast(... AS INT)` made it null for five seasons, and `sum(coalesce(..., 0))` then turned that into 0 accurate passes
  for every player. "Accurate passes" (in the centre-back and midfielder stat sets) ranked everyone equal-lowest.
- Silver now works the count out from the percentage (37 passes at 86% → 32). The per-90 rate (season and big matches) is
  taken only over matches that report it, so a missing value is skipped instead of counting as 0 (2-3% of matches lately).
- Centre-backs' pass completion in 2015-19 now reads 79-83% (later seasons 82-88%). Centre-backs and midfielders in those
  seasons gain about 2-2.5 points; e.g. Van Dijk 2019 18th → 7th, Kroos 2017 6th → 3rd. 2020-21 on: largest score change
  0.87, no top-10 change, every real winner's model rank the same. Projected-vote backtest identical after the refit.

**2026-12-29: domestic cups: gaps and fixes in the source data**
- **Missing cup-seasons:** the API has no Copa del Rey before 2018-19 and no Coppa Italia 2015-16 (empty fixture lists). Their
  winners (Barcelona 2015-16, 2016-17, 2017-18; Juventus 2015-16) are hand-entered in `gold.team_season` so honours match
  other seasons; without matches they add no big matches or decisive moments.
- **No player stats** for some cup-seasons (FA Cup 2017-18, Coupe de France 2015-16 / 2017-18 / 2018-19, DFB-Pokal 2015-16,
  Coppa Italia 2017-18; about half of each Coppa Italia 2016-2020 and Copa del Rey 2022- season, the early rounds). Goal
  events exist for every match, so honours and decisive moments are complete; big matches only count cup games with player stats.
- **2019-20 Copa del Rey final** (338399, April 2021): the API has Real Sociedad 0-1 Athletic, Oyarzabal's penalty filed under
  Athletic. Real Sociedad won 1-0. Corrected in `silver.fixtures` and `silver.fixture_events`.
- **Leioa v Villarreal, Copa del Rey 2020-21**: Leioa's 20 player rows are filed under Albacete. `players_belong_to_match`
  now WARNs for cup ties (gold drops rows whose team isn't in the match) and still FAILs for league and Champions League.

**2026-12-30: model v2 experiments (jury forecast unchanged)**
- **Older awards as a test set:** the 2016–2019 and 2021 awards (calendar year; 2015 = joint FIFA award, top 3 only) are
  parsed into `reference/ballon_dor_men_calendar.csv` (`ground_truth.calendar_main()`; its own file, so they never become a
  season's real result) and matched with `match_players --calendar` (153/153; a calendar year searches seasons Y-1 and Y).
  Award Y gets season Y-1's inputs (score parts, trophies, UCL knockouts, the summer tournament: decided inside year Y) and
  Jan–Dec goals/assists. `projected_vote` now also scores them with the model fitted on 2022–26 and writes
  `reference/projected_vote_backtest_10.csv`: winner 1st 6/10, top 3 8/10, real top 5 in top 10 39/50, real top 10 in top 20
  81/100 (merit ranking 4/10, 7/10, 36/50, 67/100).
- **New inputs (pre-chosen):** last award's points share, career podiums, league top scorer, trophy count. None improved the
  2022–26 leave-one-out (top scorer hurt: top 3 4/5 → 3/5); all four together 3/5. A goals × won-a-trophy term (chosen after
  seeing the Rodri miss) didn't help either.
- **Training on the older awards** (weight 0.25 / 0.5 / 1, or picked by inner CV): no better on 2022–26 (Rodri 6th → 8th–12th),
  and over all 10 votes no better than 2022–26 only (top 5 in top 10 34 vs 39 of 50). Adding the merit score as an input: no
  change. The two eras reward much the same things (goals is the top weight in both).
- **Conclusion:** the forecast is limited by the inputs, not the amount of data: its blind spot is midfielders who win on
  trophies and tournaments. Next: live win probabilities (simulate the rest of the season); later, the pre-2022 position data.

**2026-12-30: individual-award input (jury forecast v2, shipped)**
- **Input** `won_individual_award` (0/1): won one of the season's big individual awards. `reference/individual_awards.csv`
  (66 rows, seasons 2015-16 to 2024-25, kept by hand from the pages in `reference/wikipedia/awards/`): Premier League Player
  of the Season; La Liga Player of the Season / Best Player, with the Trofeo Alfredo Di Stéfano for the years La Liga gave no
  award; Serie A Footballer of the Year, then MVP; Bundesliga Player of the Season (from 2019-20); Ligue 1 Player of the
  Year; UEFA Men's Player of the Year (until 2022-23); UCL Player of the Season (from 2021-22); best player of the summer's
  World Cup / Euros / Copa América. `match_players --awards` links them (65/66; James Rodríguez, Copa 2024, was at São Paulo).
  Chosen before testing, as the one thing that could see the midfielders that goals can't.
- **Backtest, 10 votes (before → after):** winner 1st 6 → 6, top 3 8 → 8, real top 5 in top 10 39 → **42** of 50, real top 10
  in top 20 81 → **84** of 100, mean Spearman over the real top 10 0.49 → **0.60**. Modrić 2018 33rd → 4th, Van Dijk 2019
  13th → 4th, Rodri 2024 6th → 5th. 2022–26 alone: top 3 4/5 and top 5 in top 10 20/25 unchanged, top 10 in top 20 42 → 41,
  Spearman 0.48 → 0.56.
- **Weights** (final fit, alpha 30): individual award +0.027 ≈ goals +0.026 > goals + assists at the summer tournament +0.019 >
  won that tournament +0.016 ≈ won the Champions League +0.016 > UCL knockout goals +0.012.
- **Caveats:** the UEFA awards are given in late August, around the time the jury votes in the season format (2022–26), so they
  may partly reflect the same opinion; the gain comes from the calendar years (2016–21), where that can't happen. During a
  season the input is 0 for everyone until the awards come out (May–August). The refit still shifted the other weights, so
  the live 2027 forecast changed on release: Raphinha 2nd → 1st, Mbappé 1st → 2nd, 3rd–6th unchanged. The table has to be
  extended by hand each summer.

