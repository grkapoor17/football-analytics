-- What the leaderboard site shows (milestone 10). footdata/publish.py reads these two tables
-- after the job and writes them to the site bucket as JSON; nothing else is shaped there.
--
-- gold.leaderboard          per season: every player in the top 50 of either ranking, plus
--                           the real top 30 once the award is in. Both ranks side by side,
--                           the model's five parts, and the facts behind them.
-- gold.leaderboard_outside  real top-30 players the model can't rank (outside the top-5
--                           leagues or under 900 minutes), so the site can say so.
--
-- The player breakdown, for leaderboard players only (one file per player-season on the site):
-- gold.leaderboard_matches  every match the model counted: score, minutes, output, big-match weight
-- gold.leaderboard_events   decisive moments (with points) and cards, with their match
-- gold.leaderboard_teams    each club he played for: league finish, Champions League stage, cup run, strength
-- gold.leaderboard_stats    his position's stat set: value and percentile, season and big matches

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
  m.won_league, m.won_ucl, m.ucl_stage, m.won_cup, m.cup_won,
  t.tournament, t.national_team, t.intl_stage, coalesce(t.won_intl, false) AS won_intl,
  t.intl_goals, t.intl_assists,
  b.real_rank, round(b.points_share, 4) AS real_points_share,
  p.season_progress,
  -- the inputs behind each part (05_ballon_dor.sql), for the breakdown
  m.availability, m.possible_minutes, m.perf_pct, m.big_pct, m.big_minutes_w, m.big_apps,
  m.decisive_pts, m.pen_saved, m.team_component, m.output_share, m.output_pct,
  m.straight_reds, m.second_yellows, m.yellows,
  m.intl_honour, m.intl_won, m.big_intl_apps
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

CREATE OR REPLACE TABLE football.gold.leaderboard_matches
COMMENT 'Every match the model counted, for leaderboard players: the breakdown''s match log.'
CLUSTER BY (season)
AS
SELECT pm.season, pm.player_id, pm.fixture_id, cast(pm.kickoff_utc AS DATE) AS match_date,
       pm.competition, pm.league_id, pm.round, pm.team, pm.opponent, pm.is_home,
       pm.team_goals, pm.team_conceded, pm.result, pm.won_shootout,
       pm.minutes, pm.substitute, pm.goals, pm.assists, round(pm.rating, 1) AS rating,
       pm.shots_on, pm.key_passes, pm.dribbles_succ, pm.tkl_int, pm.saves, pm.pen_saved, pm.big_w, pm.is_international, pm.is_cup
FROM football.gold.player_match_model pm
JOIN (SELECT DISTINCT season, player_id FROM football.gold.leaderboard) l USING (season, player_id);

CREATE OR REPLACE TABLE football.gold.leaderboard_events
COMMENT 'Decisive moments (winners, late equalisers, shootout saves, with points) and cards, for leaderboard players.'
CLUSTER BY (season)
AS
WITH ev AS (
  SELECT season, player_id, fixture_id, kind, is_scorer, minute, stage_w, round(pts, 2) AS pts
  FROM football.gold.decisive_events
  UNION ALL
  SELECT CASE WHEN NOT f.is_international THEN f.season
              WHEN month(f.kickoff_utc) >= 8 THEN year(f.kickoff_utc) ELSE year(f.kickoff_utc) - 1 END,
         e.player_id, e.fixture_id,
         CASE e.detail WHEN 'Yellow Card' THEN 'yellow' WHEN 'Second Yellow card' THEN 'second_yellow' ELSE 'red' END,
         NULL, e.minute, NULL, NULL
  FROM football.silver.fixture_events e JOIN football.silver.fixtures f USING (fixture_id)
  WHERE e.type = 'Card' AND e.player_id IS NOT NULL AND (NOT f.is_international OR NOT f.is_qualifier)
    AND e.detail IN ('Yellow Card', 'Second Yellow card', 'Red Card')
)
SELECT ev.*, cast(pm.kickoff_utc AS DATE) AS match_date, pm.competition, pm.round, pm.opponent, pm.is_home,
       pm.team_goals, pm.team_conceded
FROM ev
JOIN (SELECT DISTINCT season, player_id FROM football.gold.leaderboard) l USING (season, player_id)
LEFT JOIN football.gold.player_match pm ON pm.fixture_id = ev.fixture_id AND pm.player_id = ev.player_id;

CREATE OR REPLACE TABLE football.gold.leaderboard_teams
COMMENT 'Each club a leaderboard player played for that season: his league + UCL minutes, the league finish, Champions League stage, domestic cup run, strength.'
AS
SELECT s.season, s.player_id, s.team_id, s.team, s.minutes, s.apps,
       ts.competition, ts.league_rank, ts.league_teams, ts.played, ts.points, ts.complete, ts.league_champion,
       round(ts.strength, 4) AS strength, ts.ucl_stage, ts.ucl_winner,
       ts.cup_competition, ts.cup_round, ts.cup_winner
FROM (SELECT season, player_id, team_id, max(team) AS team, sum(minutes) AS minutes, count(*) AS apps
      FROM football.gold.player_match_model
      JOIN (SELECT DISTINCT season, player_id FROM football.gold.leaderboard) l USING (season, player_id)
      WHERE NOT is_international AND NOT is_cup
      GROUP BY ALL) s
LEFT JOIN football.gold.team_season ts USING (season, team_id);

CREATE OR REPLACE TABLE football.gold.leaderboard_stats
COMMENT 'Per leaderboard player: his position''s stat set, value and percentile, season and big matches.'
AS
SELECT s.season, s.player_id, s.stat, s.sign, s.v, s.pr, s.big_v, s.big_pr, s.big_eligible
FROM football.gold.model_stat_percentiles s
JOIN (SELECT DISTINCT season, player_id FROM football.gold.leaderboard) l USING (season, player_id);
