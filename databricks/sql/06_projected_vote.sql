-- Projected vote: who the jury WILL pick (docs/projects/03-ballon-dor.md, "Projected vote").
--
-- gold.player_tournament  one row per player per major international tournament (World Cup,
--                      Euros, Copa America), on the club season / award it counts for.
-- gold.vote_features   one row per player-season in the model pool: the model's pillar
--                      scores plus what voters seem to reward (goals, trophies, position,
--                      club prestige, Champions League knockout output, the summer's
--                      international tournament).
-- gold.projected_vote  the live and past seasons scored with the ridge weights fitted by
--                      ballon_dor/projected_vote.py on past awards (leave-one-season-out
--                      tested), read from reference/projected_vote_weights.csv.
--
-- The weights are fitted offline: the training data (past votes) changes once a year,
-- and a linear model is just a weighted sum, so scoring it here is one join.

-- Stage reached, like ucl_stage. A player gets his team's stage if he played at least once.
-- Euro 2020's API season also lists the qualifiers (2019-20); only the tournament counts.
CREATE OR REPLACE TABLE football.gold.player_tournament
COMMENT 'Per player per World Cup / Euros / Copa America: stage reached, won, goals, assists; season = the club season (award) it counts for.'
AS
WITH tm AS (
  SELECT * FROM football.gold.team_match
  WHERE is_international AND round NOT LIKE 'Qualifying%' AND status IN ('FT', 'AET', 'PEN')
),
team_stage AS (
  SELECT league_id, season, team_id,
    max(CASE
          WHEN round = 'Final' AND (result = 'W' OR won_shootout) THEN 1.0
          WHEN round = 'Final' THEN 0.9
          WHEN round IN ('Semi-finals', '3rd Place Final') THEN 0.8
          WHEN round = 'Quarter-finals' THEN 0.6
          WHEN round IN ('Round of 16', '8th Finals') THEN 0.4
          WHEN round = 'Round of 32' THEN 0.3
          ELSE 0.2 END) AS stage,
    coalesce(max(round = 'Final' AND (result = 'W' OR won_shootout)), false) AS won
  FROM tm GROUP BY ALL
)
SELECT p.club_season AS season, p.club_season + 1 AS award_year,
       p.league_id, p.competition AS tournament, p.season AS edition,
       p.player_id, max_by(p.player, length(p.player)) AS player, p.team_id, p.team,
       count(*) AS apps, sum(p.minutes) AS minutes,
       sum(coalesce(p.goals, 0)) AS goals, sum(coalesce(p.assists, 0)) AS assists,
       coalesce(sum(CASE WHEN p.round NOT LIKE 'Group%' THEN coalesce(p.goals, 0) + coalesce(p.assists, 0) END), 0) AS ko_contrib,
       ts.stage, ts.won
FROM football.gold.player_match p
JOIN tm ON tm.fixture_id = p.fixture_id AND tm.team_id = p.team_id
JOIN team_stage ts ON ts.league_id = p.league_id AND ts.season = p.season AND ts.team_id = p.team_id
WHERE p.played AND p.player_id IS NOT NULL
GROUP BY p.club_season, p.league_id, p.competition, p.season, p.player_id, p.team_id, p.team, ts.stage, ts.won;

CREATE OR REPLACE TABLE football.gold.vote_features
COMMENT 'Projected-vote features per player-season (model pool: >= 900 minutes).'
AS
WITH ko AS (  -- goals + assists in Champions League knockouts (the stat lines people talk about)
  SELECT season, player_id,
         sum(coalesce(goals, 0) + coalesce(assists, 0)) AS ucl_ko_contrib,
         sum(coalesce(goals, 0)) AS ucl_goals
  FROM football.gold.player_match
  WHERE league_id = 2 AND round IN ('Round of 16', '8th Finals', 'Quarter-finals', 'Semi-finals', 'Final')
  GROUP BY ALL
),
progress AS (  -- share of the season's league fixtures already played (1.0 once it's over)
  SELECT season,
         count_if(status IN ('FT', 'AET', 'PEN', 'AWD', 'WO', 'CANC', 'ABD')) / count(*) AS season_progress
  FROM football.silver.fixtures
  WHERE league_id <> 2 AND round LIKE 'Regular Season%'
  GROUP BY 1
),
intl AS (  -- the season's World Cup / Euros / Copa America (one per player)
  SELECT season, player_id, max(CAST(won AS INT)) AS won_intl, max(stage) AS intl_stage,
         sum(goals + assists) AS intl_contrib
  FROM football.gold.player_tournament GROUP BY ALL
),
prestige AS (  -- share of the previous 5 seasons the club reached the UCL knockouts
  SELECT a.season, a.team_id,
         count(DISTINCT CASE WHEN b.ucl_stage >= 0.4 THEN b.season END) / 5 AS club_prestige
  FROM (SELECT DISTINCT season, team_id FROM football.gold.team_season) a
  LEFT JOIN football.gold.team_season b ON b.team_id = a.team_id AND b.season BETWEEN a.season - 5 AND a.season - 1
  GROUP BY ALL
)
SELECT
  m.season, m.award_year, m.player_id, m.player, m.team, m.role, m.model_rank,
  m.season_performance, m.big_match, m.decisive_moments, m.team_honours, m.fair_play,
  m.score / 100 AS model_score,
  -- season totals are scaled to a full season while it's running: halfway through, everyone
  -- has half the goals of a training season, which would drag every attacker toward 0
  m.goals / pg.season_progress AS goals, m.assists / pg.season_progress AS assists,
  m.goals AS goals_so_far, m.assists AS assists_so_far, pg.season_progress, m.minutes,
  coalesce(ko.ucl_ko_contrib, 0) AS ucl_ko_contrib,
  coalesce(ko.ucl_goals, 0) AS ucl_goals,
  CAST(m.won_ucl AS INT) AS won_ucl,
  CAST(m.won_league AS INT) AS won_league,
  m.ucl_stage,
  CAST(m.role IN ('ST', 'AM/W') AS INT) AS is_attacker,
  CAST(m.role IN ('CB', 'FB') AS INT) AS is_defender,
  CAST(m.role = 'GK' AS INT) AS is_keeper,
  coalesce(pr.club_prestige, 0) AS club_prestige,
  coalesce(i.won_intl, 0) AS won_intl,
  coalesce(i.intl_stage, 0) AS intl_stage,
  coalesce(i.intl_contrib, 0) AS intl_contrib
FROM football.gold.model_ranking m
JOIN football.gold.player_season ps USING (season, player_id)
LEFT JOIN ko USING (season, player_id)
JOIN progress pg ON pg.season = m.season
LEFT JOIN prestige pr ON pr.season = m.season AND pr.team_id = ps.main_team_id
LEFT JOIN intl i ON i.season = m.season AND i.player_id = m.player_id;

-- Weights: feature, mean, std, weight (+ one row feature = '(intercept)'). Predicts
-- sqrt(points share); the ranking is by that prediction.
CREATE OR REPLACE TABLE football.silver.projected_vote_weights
COMMENT 'Ridge weights for the projected vote (ballon_dor/projected_vote.py), standardised features.'
AS
SELECT feature, mean::double AS mean, std::double AS std, weight::double AS weight, alpha::double AS alpha,
       trained_on, fitted_at
FROM read_files('/Volumes/football/bronze/reference/projected_vote_weights.csv', format => 'csv', header => true, inferSchema => false);

CREATE OR REPLACE TABLE football.gold.projected_vote
COMMENT 'Projected Ballon d''Or vote per season: predicted points share and rank, next to the model rank.'
CLUSTER BY (season)
AS
WITH long AS (
  SELECT season, player_id, feature, value
  FROM football.gold.vote_features
  LATERAL VIEW stack(20,
    'season_performance', CAST(season_performance AS DOUBLE), 'big_match', CAST(big_match AS DOUBLE),
    'decisive_moments', CAST(decisive_moments AS DOUBLE), 'team_honours', CAST(team_honours AS DOUBLE),
    'fair_play', CAST(fair_play AS DOUBLE), 'model_score', CAST(model_score AS DOUBLE),
    'goals', CAST(goals AS DOUBLE), 'assists', CAST(assists AS DOUBLE),
    'ucl_ko_contrib', CAST(ucl_ko_contrib AS DOUBLE), 'ucl_goals', CAST(ucl_goals AS DOUBLE),
    'won_ucl', CAST(won_ucl AS DOUBLE), 'won_league', CAST(won_league AS DOUBLE),
    'ucl_stage', CAST(ucl_stage AS DOUBLE), 'is_attacker', CAST(is_attacker AS DOUBLE),
    'is_defender', CAST(is_defender AS DOUBLE), 'is_keeper', CAST(is_keeper AS DOUBLE),
    'club_prestige', CAST(club_prestige AS DOUBLE), 'won_intl', CAST(won_intl AS DOUBLE),
    'intl_stage', CAST(intl_stage AS DOUBLE), 'intl_contrib', CAST(intl_contrib AS DOUBLE)) AS feature, value
),
pred AS (
  SELECT l.season, l.player_id,
         (SELECT weight FROM football.silver.projected_vote_weights WHERE feature = '(intercept)')
         + sum(w.weight * (l.value - w.mean) / nullif(w.std, 0)) AS sqrt_share_pred
  FROM long l JOIN football.silver.projected_vote_weights w USING (feature)
  GROUP BY ALL
)
SELECT f.season, f.award_year,
       rank() OVER (PARTITION BY f.season ORDER BY p.sqrt_share_pred DESC) AS projected_rank,
       f.player_id, f.player, f.team, f.role, f.model_rank,
       round(pow(greatest(p.sqrt_share_pred, 0), 2), 4) AS projected_share,
       round(p.sqrt_share_pred, 4) AS sqrt_share_pred,
       f.goals_so_far AS goals, f.assists_so_far AS assists, f.won_ucl, f.won_league,
       f.won_intl, f.intl_stage, f.season_progress
FROM football.gold.vote_features f JOIN pred p USING (season, player_id);

-- Daily snapshot of the live season (rank-over-time chart, next to gold.model_ranking_daily).
CREATE TABLE IF NOT EXISTS football.gold.projected_vote_daily (
  snapshot_date DATE, season INT, projected_rank INT, player_id BIGINT, player STRING, team STRING,
  projected_share DOUBLE
)
COMMENT 'Top 100 of the live season''s projected vote, one snapshot per day.';

MERGE INTO football.gold.projected_vote_daily t
USING (
  SELECT current_date() AS snapshot_date, season, projected_rank, player_id, player, team, projected_share
  FROM football.gold.projected_vote
  WHERE season = (SELECT max(season) FROM football.gold.projected_vote) AND projected_rank <= 100
) s
ON t.snapshot_date = s.snapshot_date AND t.season = s.season AND t.player_id = s.player_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;
