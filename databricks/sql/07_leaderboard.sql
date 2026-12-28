-- What the leaderboard site shows (milestone 10). footdata/publish.py reads these two tables
-- after the job and writes them to the site bucket as JSON; nothing else is shaped there.
--
-- gold.leaderboard          per season: every player in the top 50 of either ranking, plus
--                           the real top 30 once the award is in. Both ranks side by side,
--                           the model's five parts, and the facts behind them.
-- gold.leaderboard_outside  real top-30 players the model can't rank (outside the top-5
--                           leagues or under 900 minutes), so the site can say so.

CREATE OR REPLACE TABLE football.gold.leaderboard
COMMENT 'Leaderboard rows per season: model rank and projected-vote rank side by side, score parts, key facts, real result.'
CLUSTER BY (season)
AS
WITH t AS (  -- the season's tournament (at most one per player)
  SELECT season, player_id,
         max_by(tournament, stage) AS tournament, max_by(team, stage) AS national_team,
         max(stage) AS intl_stage, max(won) AS won_intl,
         sum(goals) AS intl_goals, sum(assists) AS intl_assists
  FROM football.gold.player_tournament GROUP BY ALL
)
SELECT
  m.season, m.award_year, m.player_id, m.player, m.team, m.role,
  m.model_rank, p.projected_rank,
  p.projected_rank - m.model_rank AS gap,  -- > 0: the jury will rate him lower than the model does
  m.score, m.season_performance, m.big_match, m.decisive_moments, m.team_honours, m.fair_play,
  p.projected_share,
  m.minutes, m.apps, m.goals, m.assists, m.winning_goals, m.equalisers, m.shootout_stops,
  round(m.rating, 2) AS rating,
  m.won_league, m.won_ucl, m.ucl_stage,
  t.tournament, t.national_team, t.intl_stage, coalesce(t.won_intl, false) AS won_intl,
  t.intl_goals, t.intl_assists,
  b.real_rank, round(b.points_share, 4) AS real_points_share,
  p.season_progress
FROM football.gold.model_ranking m
JOIN football.gold.projected_vote p USING (season, player_id)
LEFT JOIN t USING (season, player_id)
LEFT JOIN football.silver.ballon_dor_results b USING (season, player_id)
WHERE m.model_rank <= 50 OR p.projected_rank <= 50 OR b.real_rank IS NOT NULL;

CREATE OR REPLACE TABLE football.gold.leaderboard_outside
COMMENT 'Real Ballon d''Or top-30 players outside the model pool, per season.'
AS
SELECT b.season, b.award_year, b.real_rank, b.player, b.club, b.position, round(b.points_share, 4) AS real_points_share
FROM football.silver.ballon_dor_results b
LEFT JOIN football.gold.model_ranking m USING (season, player_id)
WHERE m.player_id IS NULL;
