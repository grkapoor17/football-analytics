-- Silver: the latest version of each match, as typed tables.
--
-- 1. MERGE the newest bronze document per match into fixture_docs (and per
--    league-season fixture list into fixture_index_docs). Only bronze rows loaded since
--    the last run are read; a newer fetched_at replaces an older one, never the reverse.
-- 2. Rebuild the flat tables from those latest documents. At ~23k matches this is
--    quick, and a full rebuild can't drift (a corrected match that lost an event loses
--    it here too). CREATE OR REPLACE is atomic and keeps table history.
--
-- Same columns as the local DuckDB build (footdata/silver_local.py).
-- API-Football quirks kept as-is: counting stats are null rather than 0; own-goal events
-- are filed under the team that BENEFITS. Player id 0 (players the API never registered,
-- mostly youth/qualifier squads) becomes NULL: the rows stay (their goals count) but
-- they don't all collapse into one fake "player 0". A few ids are shared by two people
-- (e.g. brothers); those can't be repaired here, the DQ step reports them.

-- 1a. latest detail document per match ------------------------------------------------

CREATE TABLE IF NOT EXISTS football.silver.fixture_docs (
  fixture_id BIGINT, league INT, season INT, fetched_at TIMESTAMP, doc VARIANT,
  s3_key STRING, bronze_loaded_at TIMESTAMP, updated_at TIMESTAMP
)
COMMENT 'Latest fetched detail document per match (events, lineups, team and player stats).'
CLUSTER BY (fixture_id);

MERGE INTO football.silver.fixture_docs t
USING (
  SELECT fixture_id, league, season, fetched_at, doc, s3_key, loaded_at AS bronze_loaded_at
  FROM football.bronze.api_football_raw
  WHERE kind = 'fixture_detail'
    AND loaded_at > (SELECT coalesce(max(bronze_loaded_at), TIMESTAMP'1970-01-01') FROM football.silver.fixture_docs)
  QUALIFY row_number() OVER (PARTITION BY fixture_id ORDER BY fetched_at DESC, s3_key DESC) = 1
) s
ON t.fixture_id = s.fixture_id
WHEN MATCHED AND s.fetched_at > t.fetched_at THEN UPDATE SET
  league = s.league, season = s.season, fetched_at = s.fetched_at, doc = s.doc,
  s3_key = s.s3_key, bronze_loaded_at = s.bronze_loaded_at, updated_at = current_timestamp()
WHEN MATCHED THEN UPDATE SET bronze_loaded_at = greatest(t.bronze_loaded_at, s.bronze_loaded_at)
WHEN NOT MATCHED THEN INSERT (fixture_id, league, season, fetched_at, doc, s3_key, bronze_loaded_at, updated_at)
  VALUES (s.fixture_id, s.league, s.season, s.fetched_at, s.doc, s.s3_key, s.bronze_loaded_at, current_timestamp());

-- 1b. latest fixture list per league-season -------------------------------------------

CREATE TABLE IF NOT EXISTS football.silver.fixture_index_docs (
  league INT, season INT, fetched_at TIMESTAMP, doc VARIANT,
  s3_key STRING, bronze_loaded_at TIMESTAMP, updated_at TIMESTAMP
)
COMMENT 'Latest fetched fixture list per league-season (every scheduled match, any status).';

MERGE INTO football.silver.fixture_index_docs t
USING (
  SELECT league, season, fetched_at, doc, s3_key, loaded_at AS bronze_loaded_at
  FROM football.bronze.api_football_raw
  WHERE kind = 'fixtures_index'
    AND loaded_at > (SELECT coalesce(max(bronze_loaded_at), TIMESTAMP'1970-01-01') FROM football.silver.fixture_index_docs)
  QUALIFY row_number() OVER (PARTITION BY league, season ORDER BY fetched_at DESC, s3_key DESC) = 1
) s
ON t.league = s.league AND t.season = s.season
WHEN MATCHED AND s.fetched_at > t.fetched_at THEN UPDATE SET
  fetched_at = s.fetched_at, doc = s.doc, s3_key = s.s3_key,
  bronze_loaded_at = s.bronze_loaded_at, updated_at = current_timestamp()
WHEN MATCHED THEN UPDATE SET bronze_loaded_at = greatest(t.bronze_loaded_at, s.bronze_loaded_at)
WHEN NOT MATCHED THEN INSERT (league, season, fetched_at, doc, s3_key, bronze_loaded_at, updated_at)
  VALUES (s.league, s.season, s.fetched_at, s.doc, s.s3_key, s.bronze_loaded_at, current_timestamp());

-- 2a. fixtures: one row per scheduled match --------------------------------------------

CREATE OR REPLACE TABLE football.silver.fixtures
COMMENT 'One row per scheduled match, from the latest fixture list of its league-season.'
CLUSTER BY (season, league_id)
AS
-- is_qualifier: a tournament's API season can include its qualifiers (Euro 2020, AFCON 2019,
-- whose qualifying groups are also called "Group Stage"). Anything more than 60 days before
-- that edition's final, or in a qualifying / preliminary round, is a qualifier.
SELECT *,
  coalesce(is_international AND (round LIKE 'Qualif%' OR round LIKE 'Preliminary%'
           OR kickoff_utc < max(CASE WHEN round = 'Final' THEN kickoff_utc END) OVER (PARTITION BY league_id, season)
                            - INTERVAL 60 DAYS), false) AS is_qualifier
FROM (
SELECT
  f.value:fixture:id::bigint                AS fixture_id,
  f.value:league:id::int                    AS league_id,
  CASE f.value:league:id::int
    WHEN 39 THEN 'Premier League' WHEN 140 THEN 'La Liga' WHEN 135 THEN 'Serie A'
    WHEN 78 THEN 'Bundesliga' WHEN 61 THEN 'Ligue 1' WHEN 2 THEN 'Champions League'
    WHEN 1 THEN 'World Cup' WHEN 4 THEN 'Euros' WHEN 9 THEN 'Copa America'
    WHEN 6 THEN 'Africa Cup of Nations' WHEN 7 THEN 'Asian Cup'
    WHEN 45 THEN 'FA Cup' WHEN 143 THEN 'Copa del Rey' WHEN 137 THEN 'Coppa Italia'
    WHEN 81 THEN 'DFB-Pokal' WHEN 66 THEN 'Coupe de France'
    ELSE f.value:league:name::string END    AS competition,
  -- national-team tournaments (footdata/api.py TOURNAMENTS): kept out of the club tables
  f.value:league:id::int IN (1, 4, 9, 6, 7) AS is_international,
  -- domestic cups (footdata/api.py CUPS): only matches with a top-flight club are fetched
  f.value:league:id::int IN (45, 143, 137, 81, 66) AS is_cup,
  f.value:league:season::int                AS season,
  f.value:league:round::string              AS round,
  f.value:fixture:date::timestamp           AS kickoff_utc,
  f.value:fixture:status:short::string      AS status,
  f.value:fixture:referee::string           AS referee,
  f.value:fixture:venue:name::string        AS venue,
  f.value:teams:home:id::int                AS home_team_id,
  f.value:teams:home:name::string           AS home_team,
  f.value:teams:away:id::int                AS away_team_id,
  f.value:teams:away:name::string           AS away_team,
  -- source corrections (hand-checked): the API has the 2019-20 Copa del Rey final (338399,
  -- played April 2021) as Real Sociedad 0-1 Athletic with Oyarzabal's penalty for Athletic;
  -- Real Sociedad won 1-0. The goal event is corrected in fixture_events below.
  CASE WHEN f.value:fixture:id::bigint = 338399 THEN 1 ELSE f.value:goals:home::int END AS home_goals,
  CASE WHEN f.value:fixture:id::bigint = 338399 THEN 0 ELSE f.value:goals:away::int END AS away_goals,
  f.value:score:halftime:home::int          AS ht_home,
  f.value:score:halftime:away::int          AS ht_away,
  f.value:score:penalty:home::int           AS pen_home,
  f.value:score:penalty:away::int           AS pen_away,
  d.fetched_at                              AS index_fetched_at
FROM football.silver.fixture_index_docs d,
LATERAL variant_explode(d.doc:response) f
);

-- 2b. player stats: one row per player per match ---------------------------------------

CREATE OR REPLACE TABLE football.silver.fixture_player_stats
COMMENT 'One row per player per match, with the team he played for in that match.'
CLUSTER BY (player_id)
AS
WITH p AS (
  SELECT d.fixture_id, d.fetched_at, t.value AS team, pl.value AS player, pl.value:statistics[0] AS s
  FROM football.silver.fixture_docs d,
  LATERAL variant_explode(d.doc:response:players) t,
  LATERAL variant_explode(t.value:players) pl
)
SELECT
  fixture_id,
  team:team:id::int                          AS team_id,
  team:team:name::string                     AS team,
  -- id 0 = unknown; an id listed twice in one match can't be told apart either (Copa 2016
  -- Mexico v Venezuela gives keeper and winger, both "Jesús Corona", id 389): no player id
  CASE WHEN count(*) OVER (PARTITION BY fixture_id, nullif(player:player:id::bigint, 0)) = 1
       THEN nullif(player:player:id::bigint, 0) END AS player_id,
  nullif(player:player:id::bigint, 0)        AS api_player_id,  -- as the API sent it (DQ checks this)
  player:player:name::string                 AS player,
  s:games:position::string                   AS position,   -- G / D / M / F
  s:games:minutes::int                       AS minutes,
  try_cast(s:games:rating::string AS DOUBLE) AS rating,
  s:games:substitute::boolean                AS substitute,
  s:games:captain::boolean                   AS captain,
  s:goals:total::int                         AS goals,
  s:goals:assists::int                       AS assists,
  s:goals:conceded::int                      AS conceded,
  s:goals:saves::int                         AS saves,
  s:shots:total::int                         AS shots,
  s:shots:on::int                            AS shots_on,
  s:passes:total::int                        AS passes,
  s:passes:key::int                          AS key_passes,
  -- a count per match, despite the name; before 2020-21 the API sends a percentage ("86%") instead,
  -- so the count is worked out from the total
  CASE WHEN endswith(s:passes:accuracy::string, '%')
       THEN CAST(round(s:passes:total::int * try_cast(replace(s:passes:accuracy::string, '%', '') AS DOUBLE) / 100) AS INT)
       ELSE try_cast(s:passes:accuracy::string AS INT) END AS passes_accurate,
  s:tackles:total::int                       AS tackles,
  s:tackles:blocks::int                      AS blocks,
  s:tackles:interceptions::int               AS interceptions,
  s:duels:total::int                         AS duels,
  s:duels:won::int                           AS duels_won,
  s:dribbles:attempts::int                   AS dribbles_att,
  s:dribbles:success::int                    AS dribbles_succ,
  s:dribbles:past::int                       AS dribbled_past,
  s:fouls:drawn::int                         AS fouls_drawn,
  s:fouls:committed::int                     AS fouls_committed,
  s:cards:yellow::int                        AS yellow,
  s:cards:red::int                           AS red,
  s:offsides::int                            AS offsides,
  s:penalty:won::int                         AS pen_won,
  s:penalty:commited::int                    AS pen_committed,  -- sic, the API's spelling
  s:penalty:scored::int                      AS pen_scored,
  s:penalty:missed::int                      AS pen_missed,
  s:penalty:saved::int                       AS pen_saved,
  fetched_at
FROM p;

-- 2c. team stats: one row per team per match -------------------------------------------

CREATE OR REPLACE TABLE football.silver.fixture_team_stats
COMMENT 'One row per team per match: shots, fouls, cards, possession, passes, xG (xG/goals_prevented only in recent seasons).'
CLUSTER BY (fixture_id)
AS
WITH s AS (
  SELECT d.fixture_id, t.value:team:id::int AS team_id, t.value:team:name::string AS team,
         st.value:type::string AS type,
         try_cast(replace(st.value:value::string, '%', '') AS DOUBLE) AS value
  FROM football.silver.fixture_docs d,
  LATERAL variant_explode(d.doc:response:statistics) t,
  LATERAL variant_explode(t.value:statistics) st
)
SELECT
  fixture_id, team_id, team,
  max(CASE WHEN type = 'Shots on Goal'     THEN value END)::int AS shots_on_goal,
  max(CASE WHEN type = 'Shots off Goal'    THEN value END)::int AS shots_off_goal,
  max(CASE WHEN type = 'Total Shots'       THEN value END)::int AS total_shots,
  max(CASE WHEN type = 'Blocked Shots'     THEN value END)::int AS blocked_shots,
  max(CASE WHEN type = 'Shots insidebox'   THEN value END)::int AS shots_insidebox,
  max(CASE WHEN type = 'Shots outsidebox'  THEN value END)::int AS shots_outsidebox,
  max(CASE WHEN type = 'Fouls'             THEN value END)::int AS fouls,
  max(CASE WHEN type = 'Corner Kicks'      THEN value END)::int AS corner_kicks,
  max(CASE WHEN type = 'Offsides'          THEN value END)::int AS offsides,
  max(CASE WHEN type = 'Ball Possession'   THEN value END)      AS ball_possession_pct,
  max(CASE WHEN type = 'Yellow Cards'      THEN value END)::int AS yellow_cards,
  max(CASE WHEN type = 'Red Cards'         THEN value END)::int AS red_cards,
  max(CASE WHEN type = 'Goalkeeper Saves'  THEN value END)::int AS goalkeeper_saves,
  max(CASE WHEN type = 'Total passes'      THEN value END)::int AS total_passes,
  max(CASE WHEN type = 'Passes accurate'   THEN value END)::int AS passes_accurate,
  max(CASE WHEN type = 'Passes %'          THEN value END)      AS passes_pct,
  max(CASE WHEN type = 'expected_goals'    THEN value END)      AS expected_goals,
  max(CASE WHEN type = 'goals_prevented'   THEN value END)      AS goals_prevented
FROM s
GROUP BY fixture_id, team_id, team;

-- 2d. events: goals, cards, substitutions, VAR -----------------------------------------

CREATE OR REPLACE TABLE football.silver.fixture_events
COMMENT 'Match events in order. Own goals are filed under the team that benefits (API quirk).'
CLUSTER BY (fixture_id)
AS
SELECT
  d.fixture_id,
  e.pos                              AS seq,
  e.value:time:elapsed::int          AS minute,
  e.value:time:extra::int            AS extra,
  -- 338399: see silver.fixtures (Oyarzabal's goal belongs to Real Sociedad, 548)
  CASE WHEN d.fixture_id = 338399 AND e.value:type::string = 'Goal' THEN 548 ELSE e.value:team:id::int END AS team_id,
  nullif(e.value:player:id::bigint, 0) AS player_id,
  e.value:player:name::string        AS player,
  nullif(e.value:assist:id::bigint, 0) AS assist_id,
  e.value:assist:name::string        AS assist,
  e.value:type::string               AS type,
  e.value:detail::string             AS detail,
  e.value:comments::string           AS comments
FROM football.silver.fixture_docs d,
LATERAL variant_explode(d.doc:response:events) e;

-- 2e. lineups: starting XI and bench --------------------------------------------------

CREATE OR REPLACE TABLE football.silver.fixture_lineups
COMMENT 'Starting XI and bench per team per match, with formation, coach and grid position.'
CLUSTER BY (fixture_id)
AS
WITH lu AS (
  SELECT d.fixture_id, l.value AS lu
  FROM football.silver.fixture_docs d,
  LATERAL variant_explode(d.doc:response:lineups) l
)
SELECT fixture_id, lu:team:id::int AS team_id, lu:formation::string AS formation,
       lu:coach:id::bigint AS coach_id, lu:coach:name::string AS coach,
       nullif(x.value:player:id::bigint, 0) AS player_id, x.value:player:name::string AS player,
       x.value:player:number::int AS number, x.value:player:pos::string AS pos,
       x.value:player:grid::string AS grid, true AS starter
FROM lu, LATERAL variant_explode(lu:startXI) x
UNION ALL
SELECT fixture_id, lu:team:id::int, lu:formation::string,
       lu:coach:id::bigint, lu:coach:name::string,
       nullif(x.value:player:id::bigint, 0), x.value:player:name::string,
       x.value:player:number::int, x.value:player:pos::string,
       x.value:player:grid::string, false
FROM lu, LATERAL variant_explode(lu:substitutes) x;
