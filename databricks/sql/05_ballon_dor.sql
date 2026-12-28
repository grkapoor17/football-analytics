-- Ballon d'Or model ranking v1 (docs/projects/03-ballon-dor.md, "Model ranking: scoring").
--
-- One season = one award: season 2024 (2024-25) -> the 2025 Ballon d'Or. Scope: top-5
-- leagues + Champions League main stage (qualifiers have no player stats).
--
--   score = 100 x ( 0.25 season performance x availability     -- pillar 1 (55%)
--                 + 0.20 big-match performance
--                 + 0.10 decisive moments
--                 + 0.35 team performance and honours           -- pillar 2
--                 + 0.10 class and fair play )                  -- pillar 3
--
-- Every part is on 0..1. Performance parts are percentiles WITHIN the player's position
-- group (GK, CB, FB, DM/CM, AM/W, ST), so a centre-back is compared with centre-backs.
--
-- Club football only: national-team tournaments (is_international) are left out here and
-- feed the projected vote instead (gold.player_tournament, 06_projected_vote.sql).
--
-- v1 limits, from the data we have (API-Football, no Elo, no cups):
--   * no player xG/xA/progressive passes: stat sets use what the API has (below)
--   * big matches = opponents in the top quarter of their league table, plus Champions
--     League knockouts (weighted by round); no Elo
--   * honours = league title + Champions League only
--
-- Tables (all rebuilt each run; the ranking also gets a daily snapshot):
--   gold.player_match_role      role per player per match, from formation + grid slot
--   gold.team_season            league table + Champions League progress per team-season
--   gold.player_season          per-season totals, per-90s, availability, role, big-match totals
--   gold.model_ranking          the ranking, every season (backtests use 2021-2025)
--   gold.model_ranking_daily    snapshot of the live season's top 100, one per day

-- 1. role per player per match -----------------------------------------------------------
-- formation "4-2-3-1" + grid "row:col" (row 1 = keeper, row 2 = back line, ...; col 1 and
-- col n are the touchline ends of a line). Back four/five ends = FB; back three's wing
-- backs sit at the ends of the first midfield line. 2015-16 has no grid: fall back to
-- the API's G/D/M/F letter (and for substitutes, who have no grid slot).
-- Grids are only trusted when the lineup agrees with the API's position letters (keeper
-- in row 1, defenders in the back line, no forwards in the first two lines): before
-- 2022-23, 30-60% of lineups fail that (slots filled in list order, e.g. Son as a
-- Tottenham wing-back in 2021-22); from 2022-23 it's 1-2%. Untrusted lineups use the letter.

CREATE OR REPLACE TABLE football.gold.player_match_role
COMMENT 'Position group per player per match (GK, CB, FB, DM/CM, AM/W, ST), from formation + grid slot.'
AS
WITH trusted AS (
  SELECT fixture_id, team_id
  FROM (SELECT fixture_id, team_id, try_cast(split_part(grid, ':', 1) AS INT) AS r, pos,
               max(try_cast(split_part(grid, ':', 1) AS INT)) OVER (PARTITION BY fixture_id, team_id) AS front
        FROM football.silver.fixture_lineups WHERE starter AND grid IS NOT NULL)
  GROUP BY ALL
  HAVING count_if((r = 1) <> (pos = 'G')) + count_if(r = 2 AND pos <> 'D')
       + count_if(pos = 'D' AND r > 3) + count_if(pos = 'F' AND r <= 3) = 0
     -- a forward behind a non-forward in the front line = slots in list order
     -- (Lewandowski in Bayern's No. 10 row, 2021-22)
     AND NOT (count_if(pos = 'F' AND r < front) > 0 AND count_if(pos <> 'F' AND r = front) > 0)
),
lu AS (
  SELECT fixture_id, team_id, player_id,
         try_cast(split_part(grid, ':', 1) AS INT) AS r,
         try_cast(split_part(grid, ':', 2) AS INT) AS c,
         transform(split(formation, '-'), x -> try_cast(x AS INT)) AS lines
  FROM football.silver.fixture_lineups JOIN trusted USING (fixture_id, team_id)
  WHERE starter AND player_id IS NOT NULL AND grid IS NOT NULL AND formation IS NOT NULL
),
g AS (
  SELECT *, size(lines) AS k, r - 1 AS i,
         CASE WHEN r >= 2 AND r - 1 <= size(lines) THEN element_at(lines, r - 1) END AS n
  FROM lu
),
from_grid AS (
  SELECT fixture_id, team_id, player_id,
    CASE
      WHEN r = 1 THEN 'GK'
      WHEN n IS NULL THEN NULL
      WHEN i = 1 THEN CASE WHEN n >= 4 AND c IN (1, n) THEN 'FB' ELSE 'CB' END
      WHEN i = k THEN CASE WHEN n >= 3 AND c IN (1, n) THEN 'AM/W' ELSE 'ST' END
      WHEN i = 2 THEN CASE WHEN n >= 4 AND c IN (1, n)
                           THEN CASE WHEN element_at(lines, 1) = 3 THEN 'FB' ELSE 'AM/W' END
                           ELSE 'DM/CM' END
      ELSE CASE WHEN n >= 3 AND c IN (1, n) THEN 'AM/W' WHEN n >= 4 THEN 'DM/CM' ELSE 'AM/W' END
    END AS role
  FROM g
)
SELECT p.fixture_id, p.team_id, p.player_id,
       coalesce(fg.role, CASE p.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB' WHEN 'M' THEN 'DM/CM' WHEN 'F' THEN 'ST' END) AS role,
       fg.role IS NOT NULL AS from_grid
FROM football.gold.player_match p
LEFT JOIN from_grid fg USING (fixture_id, team_id, player_id)
WHERE p.player_id IS NOT NULL AND p.played;

-- 2. team seasons: league table, Champions League progress, strength ------------------

CREATE OR REPLACE TABLE football.gold.team_season
COMMENT 'Per team-season: league table (points, rank, title), Champions League stage reached, strength percentile.'
AS
WITH lg AS (
  SELECT season, league_id, competition, team_id, team,
         count(*) AS played, sum(points) AS points,
         sum(goals_for) - sum(goals_against) AS gd, sum(goals_for) AS gf,
         sum(points) / count(*) AS ppg
  FROM football.gold.team_match
  WHERE league_id <> 2 AND round LIKE 'Regular Season%' AND status IN ('FT', 'AET', 'PEN')
  GROUP BY ALL
),
sched AS (  -- a league season is complete when no fixture is still to be played
  -- (awarded / cancelled matches count as settled: e.g. Nantes v Toulouse 2026 was AWD,
  -- and 2019-20 Ligue 1 was cut short by COVID)
  SELECT season, league_id,
         count_if(status NOT IN ('FT', 'AET', 'PEN', 'AWD', 'WO', 'CANC', 'ABD')) = 0 AS complete
  FROM football.silver.fixtures
  WHERE league_id <> 2 AND round LIKE 'Regular Season%' GROUP BY ALL
),
ranked AS (
  SELECT lg.*,
         row_number() OVER (PARTITION BY lg.season, lg.league_id ORDER BY points DESC, gd DESC, gf DESC) AS league_rank,
         count(*) OVER (PARTITION BY lg.season, lg.league_id) AS league_teams,
         coalesce(s.complete, false) AS complete,
         percent_rank() OVER (PARTITION BY lg.season ORDER BY ppg) AS strength
  FROM lg LEFT JOIN sched s USING (season, league_id)
),
ucl AS (
  SELECT season, team_id,
    max(CASE
          WHEN round = 'Final' AND (result = 'W' OR won_shootout) THEN 1.0
          WHEN round = 'Final' THEN 0.9
          WHEN round = 'Semi-finals' THEN 0.8
          WHEN round = 'Quarter-finals' THEN 0.6
          WHEN round IN ('Round of 16', '8th Finals') THEN 0.4
          WHEN round = 'Play-offs' AND month(kickoff_utc) BETWEEN 1 AND 3 THEN 0.3   -- knockout play-off (2024-)
          WHEN round LIKE 'Group%' OR round LIKE 'League Stage%' THEN 0.2
          ELSE 0 END) AS ucl_stage,
    max(round = 'Final' AND (result = 'W' OR won_shootout)) AS ucl_winner
  FROM football.gold.team_match
  WHERE league_id = 2 AND status IN ('FT', 'AET', 'PEN')
  GROUP BY ALL
)
SELECT r.season, r.league_id, r.competition, r.team_id, r.team, r.played, r.points, r.gd, r.ppg,
       r.league_rank, r.league_teams, r.complete,
       r.league_rank = 1 AND r.complete AS league_champion,
       r.league_rank <= ceil(r.league_teams / 4) AS top_quarter,
       r.strength,
       coalesce(u.ucl_stage, 0) AS ucl_stage,
       coalesce(u.ucl_winner, false) AS ucl_winner
FROM ranked r LEFT JOIN ucl u USING (season, team_id);

-- 3. player seasons --------------------------------------------------------------------
-- big match weight: Champions League knockouts by round, or a league/UCL match against a
-- top-quarter team. Possible minutes: all of his team's matches in the season, or, for a
-- player who moved mid-season, his team's matches between his first and last appearance.

CREATE OR REPLACE TABLE football.gold.player_match_model
COMMENT 'The club matches the model counts (top-5 leagues + UCL main stage), per player: role and big-match weight. The site''s match log reads it.'
CLUSTER BY (season, player_id)
AS
SELECT p.*, r.role, r.from_grid,
  CASE
    WHEN p.league_id = 2 AND p.round = 'Final' THEN 2.0
    WHEN p.league_id = 2 AND p.round = 'Semi-finals' THEN 1.6
    WHEN p.league_id = 2 AND p.round = 'Quarter-finals' THEN 1.3
    WHEN p.league_id = 2 AND p.round IN ('Round of 16', '8th Finals') THEN 1.1
    WHEN p.league_id = 2 AND p.round = 'Play-offs' AND month(p.kickoff_utc) BETWEEN 1 AND 3 THEN 1.0
    WHEN ot.top_quarter THEN 1.0
    ELSE 0 END AS big_w,
  coalesce(p.tackles, 0) + coalesce(p.interceptions, 0) AS tkl_int,
  -- goals prevented is a team stat (2024-25 on): credit it to the keeper who played the match
  CASE WHEN r.role = 'GK' AND p.minutes >= 80 THEN tmx.goals_prevented END AS gk_goals_prevented,
  CASE WHEN r.role = 'GK' AND p.minutes >= 80 AND tmx.goals_prevented IS NOT NULL THEN p.minutes END AS gk_gp_minutes
FROM football.gold.player_match p
JOIN football.gold.player_match_role r USING (fixture_id, player_id, team_id)
LEFT JOIN football.gold.team_match tmx ON tmx.fixture_id = p.fixture_id AND tmx.team_id = p.team_id
LEFT JOIN (SELECT DISTINCT season, team_id, top_quarter FROM football.gold.team_season) ot
  ON ot.season = p.season AND ot.team_id = p.opp_id
WHERE p.player_id IS NOT NULL AND p.played AND NOT p.is_international
  AND (p.league_id <> 2 OR p.round NOT LIKE '%Qualifying%' AND p.round NOT LIKE 'Preliminary%'
       AND NOT (p.round = 'Play-offs' AND month(p.kickoff_utc) NOT BETWEEN 1 AND 3));

CREATE OR REPLACE TABLE football.gold.player_season
COMMENT 'Per player-season (top-5 leagues + UCL main stage): totals, per-90s, availability, role, big-match totals, fair play.'
AS
WITH pm AS (SELECT * FROM football.gold.player_match_model),
spells AS (  -- each team the player played for this season, and the matches it played meanwhile
  SELECT s.season, s.player_id, s.team_id, s.mins,
         count(DISTINCT tm.fixture_id) AS team_matches
  FROM (SELECT season, player_id, team_id, sum(minutes) AS mins, min(kickoff_utc) AS first_ko, max(kickoff_utc) AS last_ko,
               count(*) OVER (PARTITION BY season, player_id) AS n_teams
        FROM pm GROUP BY season, player_id, team_id) s
  JOIN football.gold.team_match tm
    ON tm.team_id = s.team_id AND tm.season = s.season AND tm.status IN ('FT', 'AET', 'PEN')
   AND (tm.league_id <> 2 OR tm.round NOT LIKE '%Qualifying%' AND tm.round NOT LIKE 'Preliminary%'
        AND NOT (tm.round = 'Play-offs' AND month(tm.kickoff_utc) NOT BETWEEN 1 AND 3))
   AND (s.n_teams = 1 OR tm.kickoff_utc BETWEEN s.first_ko AND s.last_ko)
  GROUP BY ALL
),
team_parts AS (  -- his share of minutes at each team, with that team's season
  SELECT sp.season, sp.player_id,
         sum(sp.team_matches) * 90 AS possible_minutes,
         -- minutes-weighted team context
         -- honours: Champions League 1.0 + league title 0.6, scaled so the double = 1
         sum(sp.mins * (0.45 * (CASE WHEN ts.ucl_winner THEN 1.0 ELSE 0 END
                                + CASE WHEN ts.league_champion THEN 0.6 ELSE 0 END) / 1.6
                        + 0.30 * coalesce(ts.ucl_stage, 0)
                        + 0.25 * coalesce(ts.strength, 0))) / sum(sp.mins) AS team_component,
         max_by(sp.team_id, sp.mins) AS main_team_id,
         max(coalesce(ts.league_champion, false)) AS won_league,
         max(coalesce(ts.ucl_winner, false)) AS won_ucl,
         max(coalesce(ts.ucl_stage, 0)) AS ucl_stage
  FROM spells sp
  LEFT JOIN (SELECT season, team_id, max(league_champion) AS league_champion, max(ucl_winner) AS ucl_winner,
                    max(ucl_stage) AS ucl_stage, max(strength) AS strength
             FROM football.gold.team_season GROUP BY ALL) ts
    ON ts.season = sp.season AND ts.team_id = sp.team_id
  GROUP BY ALL
),
roles AS (  -- main role = most minutes, grid-based roles first; a tie goes to the role he
             -- played most recently (a bare max_by on a tie picked a different role per run)
  SELECT season, player_id, max_by(role, struct(w, last_ko)) AS role
  FROM (SELECT season, player_id, role, sum(minutes * CASE WHEN from_grid THEN 1 ELSE 0.25 END) AS w,
               max(kickoff_utc) AS last_ko
        FROM pm GROUP BY ALL)
  GROUP BY ALL
),
team_out AS (  -- team totals in the matches each player played, for output share
  SELECT p.season, p.player_id,
         sum(t.goals) AS team_goals_when_played,
         sum(t.def) AS team_def_when_played
  FROM pm p
  JOIN (SELECT fixture_id, team_id, sum(coalesce(goals, 0)) AS goals,
               sum(coalesce(tackles, 0) + coalesce(interceptions, 0) + coalesce(blocks, 0)) AS def
        FROM football.gold.player_match GROUP BY ALL) t USING (fixture_id, team_id)
  GROUP BY ALL
),
names AS (  -- fullest name the API has used for the player in any season ("Declan Rice", not "D. Rice")
  SELECT player_id, max_by(player, length(player)) AS full_name
  FROM football.silver.fixture_player_stats WHERE player_id IS NOT NULL GROUP BY 1
),
reds AS (
  SELECT f.season, e.player_id,
         count_if(e.detail = 'Red Card') AS straight_reds,
         count_if(e.detail = 'Second Yellow card') AS second_yellows,
         count_if(e.detail = 'Yellow Card') AS yellows
  FROM football.silver.fixture_events e JOIN football.silver.fixtures f USING (fixture_id)
  WHERE e.type = 'Card' AND e.player_id IS NOT NULL AND NOT f.is_international
  GROUP BY ALL
)
SELECT
  p.season, p.player_id,
  coalesce(max(nm.full_name), max_by(p.player, p.kickoff_utc)) AS player,
  tp.main_team_id,
  max_by(p.team, p.team_id = tp.main_team_id) AS main_team,
  ro.role,
  count(*) AS apps, count_if(NOT p.substitute) AS starts,
  sum(p.minutes) AS minutes, tp.possible_minutes,
  least(1.0, sum(p.minutes) / (0.9 * tp.possible_minutes)) AS availability,
  -- totals
  sum(coalesce(p.goals, 0)) AS goals, sum(p.non_pen_goals) AS non_pen_goals, sum(coalesce(p.assists, 0)) AS assists,
  sum(coalesce(p.pen_scored, 0)) AS pen_goals,
  -- per 90
  sum(p.non_pen_goals) * 90 / sum(p.minutes)              AS npg_90,
  sum(coalesce(p.assists, 0)) * 90 / sum(p.minutes)       AS ast_90,
  sum(coalesce(p.shots_on, 0)) * 90 / sum(p.minutes)      AS shots_on_90,
  sum(coalesce(p.key_passes, 0)) * 90 / sum(p.minutes)    AS key_passes_90,
  sum(coalesce(p.dribbles_succ, 0)) * 90 / sum(p.minutes) AS dribbles_90,
  sum(coalesce(p.fouls_drawn, 0)) * 90 / sum(p.minutes)   AS fouls_drawn_90,
  sum(coalesce(p.passes, 0)) * 90 / sum(p.minutes)        AS passes_90,
  sum(coalesce(p.passes_accurate, 0)) * 90 / sum(p.minutes) AS passes_acc_90,
  sum(p.tkl_int) * 90 / sum(p.minutes)                    AS tkl_int_90,
  sum(coalesce(p.blocks, 0)) * 90 / sum(p.minutes)        AS blocks_90,
  sum(coalesce(p.duels_won, 0)) * 90 / sum(p.minutes)     AS duels_won_90,
  sum(coalesce(p.dribbled_past, 0)) * 90 / sum(p.minutes) AS dribbled_past_90,
  sum(p.team_conceded * p.minutes / 90.0) * 90 / sum(p.minutes) AS team_conceded_90,
  sum(coalesce(p.saves, 0)) * 90 / sum(p.minutes)         AS saves_90,
  sum(coalesce(p.conceded, 0)) * 90 / sum(p.minutes)      AS conceded_90,
  sum(coalesce(p.pen_saved, 0))                           AS pen_saved,
  sum(p.gk_goals_prevented) * 90 / nullif(sum(p.gk_gp_minutes), 0) AS goals_prevented_90,
  count_if(p.clean_sheet) / count(*)                      AS clean_sheet_rate,
  sum(p.rating * p.minutes) / sum(CASE WHEN p.rating IS NOT NULL THEN p.minutes END) AS rating,
  -- big matches (weighted)
  sum(p.minutes * p.big_w)                                AS big_minutes_w,
  count_if(p.big_w > 0)                                   AS big_apps,
  sum(p.non_pen_goals * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_npg_90,
  sum(coalesce(p.assists, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_ast_90,
  sum(coalesce(p.shots_on, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_shots_on_90,
  sum(coalesce(p.key_passes, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_key_passes_90,
  sum(coalesce(p.dribbles_succ, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_dribbles_90,
  sum(coalesce(p.fouls_drawn, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_fouls_drawn_90,
  sum(coalesce(p.passes, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_passes_90,
  sum(coalesce(p.passes_accurate, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_passes_acc_90,
  sum(p.tkl_int * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_tkl_int_90,
  sum(coalesce(p.blocks, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_blocks_90,
  sum(coalesce(p.duels_won, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_duels_won_90,
  sum(coalesce(p.dribbled_past, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_dribbled_past_90,
  sum(p.team_conceded * p.minutes / 90.0 * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_team_conceded_90,
  sum(coalesce(p.saves, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_saves_90,
  sum(coalesce(p.conceded, 0) * p.big_w) * 90 / nullif(sum(p.minutes * p.big_w), 0) AS big_conceded_90,
  sum(coalesce(p.pen_saved, 0) * p.big_w) AS big_pen_saved,
  sum(p.gk_goals_prevented * p.big_w) * 90 / nullif(sum(p.gk_gp_minutes * p.big_w), 0) AS big_goals_prevented_90,
  sum(CASE WHEN p.big_w > 0 AND p.clean_sheet THEN p.big_w END) / nullif(sum(CASE WHEN p.big_w > 0 THEN p.big_w END), 0) AS big_clean_sheet_rate,
  sum(p.rating * p.minutes * p.big_w) / nullif(sum(CASE WHEN p.rating IS NOT NULL THEN p.minutes * p.big_w END), 0) AS big_rating,
  -- team and honours
  tp.team_component, tp.won_league, tp.won_ucl, tp.ucl_stage,
  (sum(coalesce(p.goals, 0)) + sum(coalesce(p.assists, 0))) / nullif(max(o.team_goals_when_played), 0) AS goal_share,
  sum(p.tkl_int + coalesce(p.blocks, 0)) / nullif(max(o.team_def_when_played), 0) AS def_share,
  -- fair play
  coalesce(max(rd.straight_reds), 0) AS straight_reds,
  coalesce(max(rd.second_yellows), 0) AS second_yellows,
  coalesce(max(rd.yellows), 0) AS yellows
FROM pm p
JOIN team_parts tp USING (season, player_id)
JOIN roles ro USING (season, player_id)
LEFT JOIN team_out o USING (season, player_id)
LEFT JOIN reds rd USING (season, player_id)
LEFT JOIN names nm USING (player_id)
GROUP BY p.season, p.player_id, tp.main_team_id, tp.possible_minutes, tp.team_component,
         tp.won_league, tp.won_ucl, tp.ucl_stage, ro.role;

-- 4. the ranking ---------------------------------------------------------------------------
-- Stat sets per position group (sign -1 = lower is better). Percentiles are within
-- season x group, among players with at least 900 minutes (the ranking pool).

CREATE OR REPLACE TABLE football.gold.model_stat_percentiles
COMMENT 'Per player-season x stat in his position''s set: value and percentile, season and big matches. Ranking pool only (900+ minutes).'
CLUSTER BY (season)
AS
WITH stat_sets AS (
  SELECT * FROM VALUES
    ('ST',    'npg_90', 1), ('ST', 'ast_90', 1), ('ST', 'shots_on_90', 1), ('ST', 'key_passes_90', 1),
    ('ST',    'dribbles_90', 1), ('ST', 'rating', 1),
    ('AM/W',  'npg_90', 1), ('AM/W', 'ast_90', 1), ('AM/W', 'key_passes_90', 1), ('AM/W', 'dribbles_90', 1),
    ('AM/W',  'shots_on_90', 1), ('AM/W', 'fouls_drawn_90', 1), ('AM/W', 'rating', 1),
    ('DM/CM', 'key_passes_90', 1), ('DM/CM', 'passes_90', 1), ('DM/CM', 'passes_acc_90', 1), ('DM/CM', 'tkl_int_90', 1),
    ('DM/CM', 'duels_won_90', 1), ('DM/CM', 'ast_90', 1), ('DM/CM', 'npg_90', 1), ('DM/CM', 'rating', 1),
    ('FB',    'tkl_int_90', 1), ('FB', 'duels_won_90', 1), ('FB', 'key_passes_90', 1), ('FB', 'ast_90', 1),
    ('FB',    'dribbles_90', 1), ('FB', 'dribbled_past_90', -1), ('FB', 'rating', 1),
    ('CB',    'tkl_int_90', 1), ('CB', 'blocks_90', 1), ('CB', 'duels_won_90', 1), ('CB', 'passes_acc_90', 1),
    ('CB',    'dribbled_past_90', -1), ('CB', 'team_conceded_90', -1), ('CB', 'rating', 1),
    ('GK',    'goals_prevented_90', 1), ('GK', 'saves_90', 1), ('GK', 'conceded_90', -1), ('GK', 'clean_sheet_rate', 1), ('GK', 'pen_saved', 1),
    ('GK',    'rating', 1)
  AS t(role, stat, sign)
),
pool AS (SELECT * FROM football.gold.player_season WHERE minutes >= 900),
long AS (  -- one row per player x stat, season and big-match values side by side
  SELECT p.season, p.player_id, p.role, s.stat, s.sign,
    CASE s.stat
      WHEN 'npg_90' THEN p.npg_90 WHEN 'ast_90' THEN p.ast_90 WHEN 'shots_on_90' THEN p.shots_on_90
      WHEN 'key_passes_90' THEN p.key_passes_90 WHEN 'dribbles_90' THEN p.dribbles_90
      WHEN 'fouls_drawn_90' THEN p.fouls_drawn_90 WHEN 'passes_90' THEN p.passes_90
      WHEN 'passes_acc_90' THEN p.passes_acc_90 WHEN 'tkl_int_90' THEN p.tkl_int_90
      WHEN 'blocks_90' THEN p.blocks_90 WHEN 'duels_won_90' THEN p.duels_won_90
      WHEN 'dribbled_past_90' THEN p.dribbled_past_90 WHEN 'team_conceded_90' THEN p.team_conceded_90
      WHEN 'saves_90' THEN p.saves_90 WHEN 'conceded_90' THEN p.conceded_90 WHEN 'pen_saved' THEN p.pen_saved
      WHEN 'clean_sheet_rate' THEN p.clean_sheet_rate WHEN 'rating' THEN p.rating
      WHEN 'goals_prevented_90' THEN p.goals_prevented_90 END AS v,
    CASE s.stat
      WHEN 'npg_90' THEN p.big_npg_90 WHEN 'ast_90' THEN p.big_ast_90 WHEN 'shots_on_90' THEN p.big_shots_on_90
      WHEN 'key_passes_90' THEN p.big_key_passes_90 WHEN 'dribbles_90' THEN p.big_dribbles_90
      WHEN 'fouls_drawn_90' THEN p.big_fouls_drawn_90 WHEN 'passes_90' THEN p.big_passes_90
      WHEN 'passes_acc_90' THEN p.big_passes_acc_90 WHEN 'tkl_int_90' THEN p.big_tkl_int_90
      WHEN 'blocks_90' THEN p.big_blocks_90 WHEN 'duels_won_90' THEN p.big_duels_won_90
      WHEN 'dribbled_past_90' THEN p.big_dribbled_past_90 WHEN 'team_conceded_90' THEN p.big_team_conceded_90
      WHEN 'saves_90' THEN p.big_saves_90 WHEN 'conceded_90' THEN p.big_conceded_90 WHEN 'pen_saved' THEN p.big_pen_saved
      WHEN 'clean_sheet_rate' THEN p.big_clean_sheet_rate WHEN 'rating' THEN p.big_rating
      WHEN 'goals_prevented_90' THEN p.big_goals_prevented_90 END AS big_v,
    p.big_minutes_w >= 180 AS big_eligible
  FROM pool p JOIN stat_sets s ON s.role = p.role
),
ranked AS (  -- missing values are skipped, not ranked last
  SELECT season, player_id, role, stat, sign, v, big_v, big_eligible,
    CASE WHEN v IS NOT NULL
         THEN percent_rank() OVER (PARTITION BY season, role, stat, v IS NOT NULL ORDER BY sign * v) END AS pr,
    -- big-match percentile only among players with >= 180 weighted big minutes
    CASE WHEN big_eligible AND big_v IS NOT NULL
         THEN percent_rank() OVER (PARTITION BY season, role, stat, big_eligible AND big_v IS NOT NULL ORDER BY sign * big_v) END AS big_pr
  FROM long
)
SELECT * FROM ranked;

-- decisive moments, one row per goal / assist / shootout save, so the site can list them
CREATE OR REPLACE TABLE football.gold.decisive_events
COMMENT 'Decisive moments per player: winning goals, late equalisers (scored or assisted) and shootout saves, with the points each earned.'
CLUSTER BY (season)
AS
-- winners and late equalisers, from the running score of each match
SELECT g.season, g.fixture_id, x.player_id, g.kind, x.is_scorer, g.minute, g.stage_w,
       (CASE g.kind WHEN 'winner' THEN 1.0 ELSE 0.6 END)
       * (CASE WHEN g.minute >= 80 THEN 1.5 ELSE 1.0 END)
       * g.stage_w * (CASE WHEN x.is_scorer THEN 1.0 ELSE 0.5 END) AS pts
FROM (
  SELECT e.*, f.season, tm.result, tm.goals_against,
         CASE WHEN f.league_id = 2 AND f.round = 'Final' THEN 3.0
              WHEN f.league_id = 2 AND f.round IN ('Semi-finals', 'Quarter-finals', 'Round of 16', '8th Finals') THEN 2.0
              ELSE 1.0 END AS stage_w,
         CASE WHEN tm.result = 'W' AND e.team_goal_no = tm.goals_against + 1 THEN 'winner'
              WHEN tm.result = 'D' AND e.team_goal_no = tm.goals_for AND e.lead_before = -1 THEN 'equaliser' END AS kind
  FROM (
    SELECT fixture_id, team_id, player_id, assist_id, minute, detail,
           row_number() OVER (PARTITION BY fixture_id, team_id ORDER BY minute, coalesce(extra, 0), seq) AS team_goal_no,
           -- lead before this goal = own goals so far - opponent goals so far
           (row_number() OVER (PARTITION BY fixture_id, team_id ORDER BY minute, coalesce(extra, 0), seq) - 1)
           - (row_number() OVER (PARTITION BY fixture_id ORDER BY minute, coalesce(extra, 0), seq) - 1
              - (row_number() OVER (PARTITION BY fixture_id, team_id ORDER BY minute, coalesce(extra, 0), seq) - 1)) AS lead_before
    FROM football.silver.fixture_events
    WHERE type = 'Goal' AND detail <> 'Missed Penalty' AND coalesce(comments, '') <> 'Penalty Shootout'
  ) e
  JOIN football.silver.fixtures f USING (fixture_id)
  JOIN football.gold.team_match tm ON tm.fixture_id = e.fixture_id AND tm.team_id = e.team_id
  WHERE NOT f.is_international
) g
LATERAL VIEW inline(array(
  named_struct('player_id', CASE WHEN g.detail <> 'Own Goal' THEN g.player_id END, 'is_scorer', true),
  named_struct('player_id', CASE WHEN g.detail <> 'Own Goal' THEN g.assist_id END, 'is_scorer', false))) x AS player_id, is_scorer
WHERE g.kind IS NOT NULL AND x.player_id IS NOT NULL
UNION ALL
-- a missed shootout kick is credited to the keeper facing it (0.5 x stage)
SELECT f.season, e.fixture_id, r.player_id, 'shootout_save' AS kind, false AS is_scorer, e.minute,
       CASE WHEN f.round = 'Final' THEN 3.0 WHEN f.league_id = 2 THEN 2.0 ELSE 1.0 END AS stage_w,
       0.5 * CASE WHEN f.round = 'Final' THEN 3.0 WHEN f.league_id = 2 THEN 2.0 ELSE 1.0 END AS pts
FROM football.silver.fixture_events e
JOIN football.silver.fixtures f USING (fixture_id)
JOIN football.gold.player_match_role r ON r.fixture_id = e.fixture_id AND r.team_id <> e.team_id AND r.role = 'GK' AND r.from_grid
WHERE e.type = 'Goal' AND e.detail = 'Missed Penalty' AND e.comments = 'Penalty Shootout' AND NOT f.is_international;

CREATE OR REPLACE TABLE football.gold.model_ranking
COMMENT 'Ballon d''Or model ranking v1, every season: score, the five parts, and the facts behind them.'
CLUSTER BY (season)
AS
WITH pool AS (SELECT * FROM football.gold.player_season WHERE minutes >= 900),
pct AS (
  SELECT season, player_id, avg(pr) AS perf, avg(big_pr) AS big FROM football.gold.model_stat_percentiles GROUP BY ALL
),
decisive AS (
  SELECT season, player_id, sum(pts) AS decisive_pts, count_if(kind = 'winner' AND is_scorer) AS winning_goals,
         count_if(kind = 'equaliser' AND is_scorer) AS equalisers
  FROM football.gold.decisive_events WHERE kind IN ('winner', 'equaliser') GROUP BY ALL
),
shootouts AS (
  SELECT season, player_id, sum(pts) AS shootout_pts, count(*) AS shootout_stops
  FROM football.gold.decisive_events WHERE kind = 'shootout_save' GROUP BY ALL
),
parts AS (
  SELECT p.*, c.perf, c.big AS big_raw, coalesce(c.big, 0) * least(1.0, p.big_minutes_w / 540) AS big_part,
         coalesce(d.decisive_pts, 0) + CASE WHEN p.role = 'GK' THEN p.pen_saved + coalesce(so.shootout_pts, 0) ELSE 0 END AS decisive_pts,
         coalesce(so.shootout_stops, 0) AS shootout_stops,
         coalesce(d.winning_goals, 0) AS winning_goals, coalesce(d.equalisers, 0) AS equalisers,
         CASE WHEN p.role IN ('CB', 'FB', 'GK') THEN p.def_share ELSE p.goal_share END AS output_share
  FROM pool p JOIN pct c USING (season, player_id) LEFT JOIN decisive d USING (season, player_id)
  LEFT JOIN shootouts so USING (season, player_id)
),
scored AS (
  SELECT *,
    percent_rank() OVER (PARTITION BY season, role ORDER BY decisive_pts) AS decisive,
    percent_rank() OVER (PARTITION BY season, role ORDER BY coalesce(output_share, 0)) AS output_pct,
    0.7 * team_component * availability
      + 0.3 * percent_rank() OVER (PARTITION BY season, role ORDER BY coalesce(output_share, 0)) AS team_part,
    greatest(0.0, 1.0 - 0.3 * straight_reds - 0.1 * second_yellows) AS fair_play
  FROM parts
)
SELECT
  season, season + 1 AS award_year,
  rank() OVER (PARTITION BY season ORDER BY score DESC) AS model_rank,
  player_id, player, main_team AS team, role, minutes, apps, availability,
  round(score, 2) AS score,
  round(perf * availability, 4) AS season_performance, round(big_part, 4) AS big_match,
  round(decisive, 4) AS decisive_moments, round(team_part, 4) AS team_honours, round(fair_play, 4) AS fair_play,
  goals, non_pen_goals, assists, winning_goals, equalisers, shootout_stops, goals_prevented_90, rating,
  won_league, won_ucl, ucl_stage, straight_reds, second_yellows, yellows,
  -- the inputs behind each part, for the site's breakdown
  possible_minutes, round(perf, 4) AS perf_pct, round(big_raw, 4) AS big_pct, round(big_minutes_w, 1) AS big_minutes_w, big_apps,
  round(decisive_pts, 2) AS decisive_pts, pen_saved, round(team_component, 4) AS team_component,
  round(output_share, 4) AS output_share, round(output_pct, 4) AS output_pct
FROM (
  SELECT *, 100 * (0.25 * perf * availability + 0.20 * big_part + 0.10 * decisive + 0.35 * team_part + 0.10 * fair_play) AS score
  FROM scored
);

-- 5. daily snapshot of the live season -----------------------------------------------------

CREATE TABLE IF NOT EXISTS football.gold.model_ranking_daily (
  snapshot_date DATE, season INT, model_rank INT, player_id BIGINT, player STRING, team STRING,
  role STRING, score DOUBLE, season_performance DOUBLE, big_match DOUBLE, decisive_moments DOUBLE,
  team_honours DOUBLE, fair_play DOUBLE
)
COMMENT 'Top 100 of the live season, one snapshot per day (rank-over-time chart).';

MERGE INTO football.gold.model_ranking_daily t
USING (
  SELECT current_date() AS snapshot_date, season, model_rank, player_id, player, team, role, score,
         season_performance, big_match, decisive_moments, team_honours, fair_play
  FROM football.gold.model_ranking
  WHERE season = (SELECT max(season) FROM football.gold.model_ranking) AND model_rank <= 100
) s
ON t.snapshot_date = s.snapshot_date AND t.season = s.season AND t.player_id = s.player_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *;

-- 6. backtest: the model against the real votes ---------------------------------------------
-- The model ranking is "who should win", neutral by design, so this is a sanity check, not
-- a target to tune to (tuning to voters belongs in the projected vote, milestone 8).
-- reference/ballon_dor_player_ids.csv (top 30 per award, linked to API ids by
-- ballon_dor/match_players.py) is uploaded to the reference volume by hand when it changes.

CREATE OR REPLACE TABLE football.silver.ballon_dor_results
COMMENT 'Real Ballon d''Or top 30 per award (Wikipedia), with the API-Football player id.'
AS
SELECT award_year::int AS award_year, season AS season_label, award_year::int - 1 AS season, rank::int AS real_rank,
       player, nationality, position, club, points::int AS points,
       points::double / sum(points::int) OVER (PARTITION BY award_year) AS points_share,
       try_cast(api_player_id AS BIGINT) AS player_id, api_name, method
FROM read_files('/Volumes/football/bronze/reference/ballon_dor_player_ids.csv', format => 'csv', header => true, inferSchema => false);

CREATE OR REPLACE TABLE football.gold.model_backtest
COMMENT 'Real top 30 per award next to the model rank (null = outside the model pool: < 900 minutes or outside the top-5 leagues).'
AS
SELECT r.award_year, r.real_rank, r.player, r.position, r.club, r.points_share,
       m.model_rank, m.score, m.role, m.team AS api_team
FROM football.silver.ballon_dor_results r
LEFT JOIN football.gold.model_ranking m ON m.season = r.season AND m.player_id = r.player_id;
