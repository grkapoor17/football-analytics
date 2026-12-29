-- Gold: analysis-ready marts, rebuilt after the DQ gate passes.
--
--   player_match   one row per player per match, with the match context (competition,
--                  opponent, home/away, result, team xG). The base for Ballon d'Or scoring.
--   team_match     one row per team per match: result, goals and xG for/against, team stats.
--   referee_match  one row per match: who refereed, fouls, cards, penalties, VAR reviews.
--                  The base for project 2 (referee analytics).
--
-- Club competitions, domestic cups (is_cup) and national-team tournaments (is_international)
-- are all here; the Ballon d'Or club tables filter on both flags, tournaments use club_season.
--
-- Only matches with detail loaded. "result" is after extra time; shootouts are a draw
-- with won_shootout set.

CREATE OR REPLACE TABLE football.gold.team_match
COMMENT 'One row per team per match: result, goals and xG for/against, and team stats.'
CLUSTER BY (team_id, season)
AS
WITH sides AS (
  SELECT f.*, true AS is_home, home_team_id AS team_id, home_team AS team, away_team_id AS opp_id, away_team AS opponent,
         home_goals AS goals_for, away_goals AS goals_against, pen_home AS pens_for, pen_away AS pens_against
  FROM football.silver.fixtures f
  UNION ALL
  SELECT f.*, false, away_team_id, away_team, home_team_id, home_team,
         away_goals, home_goals, pen_away, pen_home
  FROM football.silver.fixtures f
)
SELECT
  s.fixture_id, s.competition, s.league_id, s.season, s.round, s.kickoff_utc, s.status, s.referee,
  s.is_international, s.is_qualifier, s.is_cup,
  -- the club season (= award) a match counts for. API seasons of national-team tournaments
  -- are calendar years: Euro 2024 (June) belongs to 2023-24, the 2022 World Cup (Nov) to 2022-23
  CASE WHEN NOT s.is_international THEN s.season
       WHEN month(s.kickoff_utc) >= 8 THEN year(s.kickoff_utc) ELSE year(s.kickoff_utc) - 1 END AS club_season,
  s.team_id, s.team, s.is_home, s.opp_id, s.opponent,
  s.goals_for, s.goals_against,
  CASE WHEN s.goals_for > s.goals_against THEN 'W' WHEN s.goals_for < s.goals_against THEN 'L' ELSE 'D' END AS result,
  CASE WHEN s.status = 'PEN' THEN s.pens_for > s.pens_against END AS won_shootout,
  CASE WHEN s.goals_for > s.goals_against THEN 3 WHEN s.goals_for = s.goals_against THEN 1 ELSE 0 END AS points,
  t.expected_goals AS xg_for, o.expected_goals AS xg_against,
  t.total_shots AS shots_for, o.total_shots AS shots_against,
  t.shots_on_goal AS shots_on_for, o.shots_on_goal AS shots_on_against,
  t.ball_possession_pct AS possession_pct, t.passes_pct,
  t.fouls, o.fouls AS fouls_against, t.yellow_cards, t.red_cards, t.corner_kicks,
  t.goalkeeper_saves, t.goals_prevented
FROM sides s
JOIN football.silver.fixture_docs d USING (fixture_id)
LEFT JOIN football.silver.fixture_team_stats t ON t.fixture_id = s.fixture_id AND t.team_id = s.team_id
LEFT JOIN football.silver.fixture_team_stats o ON o.fixture_id = s.fixture_id AND o.team_id = s.opp_id;

CREATE OR REPLACE TABLE football.gold.player_match
COMMENT 'One row per player per match with match context: the base for player ratings and Ballon d''Or scoring.'
CLUSTER BY (player_id, season)
AS
SELECT
  p.fixture_id, tm.competition, tm.league_id, tm.season, tm.round, tm.kickoff_utc,
  tm.is_international, tm.is_qualifier, tm.is_cup, tm.club_season,
  p.player_id, p.player, p.team_id, p.team, tm.is_home, tm.opp_id, tm.opponent,
  tm.goals_for AS team_goals, tm.goals_against AS team_conceded, tm.result, tm.won_shootout,
  tm.xg_for AS team_xg, tm.xg_against AS team_xg_against,
  p.position, p.minutes, p.rating, p.substitute, p.captain,
  coalesce(p.minutes, 0) > 0 AS played,
  p.goals, p.assists, p.pen_scored, p.pen_missed, p.pen_won,
  coalesce(p.goals, 0) - coalesce(p.pen_scored, 0) AS non_pen_goals,
  p.shots, p.shots_on, p.passes, p.key_passes, p.passes_accurate,
  p.tackles, p.blocks, p.interceptions, p.duels, p.duels_won,
  p.dribbles_att, p.dribbles_succ, p.dribbled_past,
  p.fouls_drawn, p.fouls_committed, p.yellow, p.red, p.offsides,
  p.conceded, p.saves, p.pen_saved, p.pen_committed,
  -- a clean sheet only counts for keepers/defenders who played at least 60 minutes
  p.position IN ('G', 'D') AND coalesce(p.minutes, 0) >= 60 AND tm.goals_against = 0 AS clean_sheet
FROM football.silver.fixture_player_stats p
JOIN football.gold.team_match tm ON tm.fixture_id = p.fixture_id AND tm.team_id = p.team_id;

CREATE OR REPLACE TABLE football.gold.referee_match
COMMENT 'One row per match with its referee: fouls, cards, penalties and VAR reviews. Base for referee analytics.'
CLUSTER BY (referee_name, season)
AS
WITH ev AS (
  SELECT fixture_id,
    count_if(type = 'Goal' AND detail = 'Penalty' AND coalesce(comments, '') <> 'Penalty Shootout')        AS pens_scored,
    count_if(type = 'Goal' AND detail = 'Missed Penalty' AND coalesce(comments, '') <> 'Penalty Shootout') AS pens_missed,
    count_if(type = 'Card' AND detail = 'Yellow Card')                                                     AS yellow_events,
    count_if(type = 'Card' AND detail IN ('Red Card', 'Second Yellow card'))                               AS red_events,
    count_if(type = 'Var')                                                                                 AS var_reviews,
    count_if(type = 'Var' AND detail = 'Goal cancelled')                                                   AS var_goals_cancelled,
    count_if(type = 'Var' AND detail IN ('Penalty awarded', 'Penalty cancelled'))                          AS var_penalty_changes
  FROM football.silver.fixture_events GROUP BY 1
)
SELECT
  f.fixture_id, f.competition, f.league_id, f.season, f.round, f.kickoff_utc,
  f.referee                                          AS referee_raw,      -- e.g. "A. Taylor, England"
  trim(split_part(f.referee, ',', 1))                AS referee_name,
  nullif(trim(split_part(f.referee, ',', 2)), '')    AS referee_country,
  f.home_team, f.away_team, f.home_goals, f.away_goals,
  h.fouls AS home_fouls, a.fouls AS away_fouls, coalesce(h.fouls, 0) + coalesce(a.fouls, 0) AS fouls,
  coalesce(h.yellow_cards, 0) + coalesce(a.yellow_cards, 0) AS yellow_cards,
  coalesce(h.red_cards, 0) + coalesce(a.red_cards, 0)       AS red_cards,
  ev.pens_scored + ev.pens_missed AS penalties, ev.pens_scored, ev.pens_missed,
  ev.var_reviews, ev.var_goals_cancelled, ev.var_penalty_changes,
  ev.yellow_events, ev.red_events
FROM football.silver.fixtures f
JOIN football.silver.fixture_docs d USING (fixture_id)
LEFT JOIN football.silver.fixture_team_stats h ON h.fixture_id = f.fixture_id AND h.team_id = f.home_team_id
LEFT JOIN football.silver.fixture_team_stats a ON a.fixture_id = f.fixture_id AND a.team_id = f.away_team_id
LEFT JOIN ev USING (fixture_id)
WHERE f.referee IS NOT NULL;
