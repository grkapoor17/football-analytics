-- Data-quality gate between silver and gold (the SQL version of footdata/dq.py).
--
-- Every check writes one row to football.silver.dq_results (PASS / WARN / FAIL / INFO + detail),
-- all with the same run_at, so the history of every run is queryable. The last statement
-- raises if any check in this run FAILed: the task fails, gold isn't rebuilt, and the
-- job's failure email fires. Gold keeps yesterday's good version.
--
-- The goal reconciliations allow up to 1% mismatches (WARN): API-Football itself has
-- ~0.2-0.3% (a goal event listed twice, a scorer missing from the player stats),
-- spread evenly over 2015-2026. A pipeline bug shows up far above that (stats filed
-- under the wrong team broke ~10% of team-matches). Champions League qualifiers have
-- no player stats at all, so player checks only cover matches that have them.

CREATE TABLE IF NOT EXISTS football.silver.dq_results (
  run_at TIMESTAMP, check_name STRING, status STRING, detail STRING
)
COMMENT 'One row per data-quality check per football_daily run.';

INSERT INTO football.silver.dq_results
WITH
-- matches whose detail is loaded (the scope of the reconciliation checks)
m AS (
  SELECT f.* FROM football.silver.fixtures f JOIN football.silver.fixture_docs d USING (fixture_id)
),
-- ... and of those, matches with player stats (not Champions League qualifiers)
mp AS (
  SELECT * FROM m WHERE fixture_id IN (SELECT fixture_id FROM football.silver.fixture_player_stats)
),
scoring AS (  -- goals that count toward the score: not missed penalties, not shootout kicks
  SELECT * FROM football.silver.fixture_events
  WHERE type = 'Goal' AND detail <> 'Missed Penalty' AND coalesce(comments, '') <> 'Penalty Shootout'
),

-- 1. every league season is a full double round-robin: teams x (teams - 1) fixtures,
--    each ordered home/away pair exactly once
league_seasons AS (
  SELECT competition, season,
         count(*) AS n,
         count(DISTINCT home_team_id) AS teams,
         count(DISTINCT home_team_id || '-' || away_team_id) AS pairs
  FROM football.silver.fixtures
  WHERE league_id IN (39, 140, 135, 78, 61) AND round LIKE 'Regular Season%'
  GROUP BY ALL
),
c_counts AS (
  SELECT 'fixture_counts' AS check_name,
         CASE WHEN count_if(n <> teams * (teams - 1) OR pairs <> n) > 0 THEN 'FAIL' ELSE 'PASS' END AS status,
         coalesce(
           array_join(collect_list(CASE WHEN n <> teams * (teams - 1) OR pairs <> n
                      THEN concat(competition, ' ', season, ': ', n, ' fixtures, ', teams, ' teams, ', pairs, ' pairs') END), '; '),
           '')
         || CASE WHEN count_if(n <> teams * (teams - 1) OR pairs <> n) = 0
                 THEN concat(count(*), ' league seasons are full double round-robins') ELSE '' END AS detail
  FROM league_seasons
),

-- 2. every finished match older than 4 days has its detail (ingest fetches after
--    kickoff and re-fetches at +72h; anything older and still missing is a gap). Cup
--    matches only count when a club from that season's top-5 leagues played: the rest are
--    never fetched (footdata/handlers.py).
c_coverage AS (
  SELECT 'coverage' AS check_name,
         CASE WHEN count_if(d.fixture_id IS NULL AND f.kickoff_utc < current_timestamp() - INTERVAL 4 DAYS) > 0
              THEN 'FAIL' ELSE 'PASS' END,
         concat(count(d.fixture_id), '/', count(*), ' finished matches have detail; ',
                count_if(d.fixture_id IS NULL AND f.kickoff_utc < current_timestamp() - INTERVAL 4 DAYS),
                ' missing that are older than 4 days')
  FROM football.silver.fixtures f LEFT JOIN football.silver.fixture_docs d USING (fixture_id)
  WHERE f.status IN ('FT', 'AET', 'PEN')
    AND (NOT f.is_cup OR EXISTS (
      SELECT 1 FROM football.silver.fixtures l
      WHERE l.league_id IN (39, 140, 135, 78, 61) AND l.season = f.season
        AND l.home_team_id IN (f.home_team_id, f.away_team_id)))
),

c_player_coverage AS (
  SELECT 'player_stats_coverage', 'INFO',
         concat((SELECT count(*) FROM mp), '/', (SELECT count(*) FROM m), ' loaded matches have player stats; without: ',
                coalesce(array_join(collect_list(concat(competition, ' ', n)), ', '), 'none'))
  FROM (SELECT CASE WHEN league_id = 2 AND round NOT LIKE 'League Stage%' AND round NOT LIKE 'Group%'
                         AND round NOT IN ('Round of 16', 'Quarter-finals', 'Semi-finals', 'Final')
                    THEN 'Champions League qualifying' ELSE competition END AS competition, count(*) AS n
        FROM m WHERE fixture_id NOT IN (SELECT fixture_id FROM mp) GROUP BY 1)
),

-- 3. one row per player per match (player id + name: a few ids are shared by two people).
--    Checked on the API's id: silver drops an id listed twice in one match, which the API
--    does very rarely (2 people, same id and name); a pipeline bug duplicating rows would
--    hit thousands, so more than 5 FAILs.
c_unique AS (
  SELECT 'unique_keys', CASE WHEN count(*) > 5 THEN 'FAIL' WHEN count(*) > 0 THEN 'WARN' ELSE 'PASS' END,
         CASE WHEN count(*) > 0 THEN concat(count(*), ' duplicate (match, player id, name) rows from the API, player id dropped: ',
                                            array_join(slice(collect_list(concat(player, ' (', fixture_id, ')')), 1, 5), ', '))
              ELSE 'one row per player per match' END
  FROM (SELECT fixture_id, api_player_id, player FROM football.silver.fixture_player_stats
        WHERE api_player_id IS NOT NULL GROUP BY ALL HAVING count(*) > 1)
),
c_shared_ids AS (
  SELECT 'shared_player_ids', 'INFO',
         concat(count(*), ' player ids used for more than one name: ',
                coalesce(array_join(slice(collect_list(concat(player_id, ' (', names, ')')), 1, 10), '; '), ''))
  FROM (SELECT player_id, array_join(collect_set(player), ' / ') AS names
        FROM football.silver.fixture_player_stats p
        WHERE player_id IS NOT NULL
        GROUP BY player_id
        HAVING count(DISTINCT player) > 1
           AND count(*) > count(DISTINCT fixture_id))  -- appears twice in the same match
),

-- 4. every player row belongs to one of the two teams in its match. In league and Champions
--    League matches a stray row means a pipeline bug (FAIL). The API has filed one lower-league
--    cup side under another club (Leioa as Albacete, Copa del Rey 2020-21): WARN, since gold joins
--    player rows to the match by team and drops them.
c_belong AS (
  SELECT 'players_belong_to_match',
         CASE WHEN count_if(NOT f.is_cup) > 0 THEN 'FAIL' WHEN count(*) > 0 THEN 'WARN' ELSE 'PASS' END,
         CASE WHEN count(*) > 0 THEN concat(count(*), ' player rows for a team not in the match (', count_if(f.is_cup), ' in cup matches: ',
                                            coalesce(array_join(collect_set(CASE WHEN f.is_cup THEN concat(f.home_team, ' v ', f.away_team, ' ', f.season) END), '; '), ''), ')')
              ELSE 'every player row belongs to a team in its match' END
  FROM football.silver.fixture_player_stats p JOIN football.silver.fixtures f USING (fixture_id)
  WHERE p.team_id NOT IN (f.home_team_id, f.away_team_id)
),

-- 5. per match: final score = goal events
c_goal_events AS (
  SELECT 'goals_match_events',
         CASE WHEN count_if(m.home_goals + m.away_goals <> coalesce(e.n, 0)) = 0 THEN 'PASS'
              WHEN count_if(m.home_goals + m.away_goals <> coalesce(e.n, 0)) <= 0.01 * count(*) THEN 'WARN' ELSE 'FAIL' END,
         concat(count_if(m.home_goals + m.away_goals <> coalesce(e.n, 0)), '/', count(*),
                ' matches where score != goal events',
                coalesce(concat('; e.g. ', array_join(slice(collect_list(
                  CASE WHEN m.home_goals + m.away_goals <> coalesce(e.n, 0)
                       THEN concat(m.home_team, ' v ', m.away_team, ' (', m.fixture_id, ') score=',
                                   m.home_goals + m.away_goals, ' events=', coalesce(e.n, 0)) END), 1, 3), ', ')), ''))
  FROM m LEFT JOIN (SELECT fixture_id, count(*) AS n FROM scoring GROUP BY 1) e USING (fixture_id)
),

-- 6. per match: players' goals + own goals = final score
c_goal_players AS (
  SELECT 'goals_match_players',
         CASE WHEN count_if(m.home_goals + m.away_goals <> coalesce(pg.g, 0) + coalesce(og.n, 0)) = 0 THEN 'PASS'
              WHEN count_if(m.home_goals + m.away_goals <> coalesce(pg.g, 0) + coalesce(og.n, 0)) <= 0.01 * count(*) THEN 'WARN' ELSE 'FAIL' END,
         concat(count_if(m.home_goals + m.away_goals <> coalesce(pg.g, 0) + coalesce(og.n, 0)), '/', count(*),
                ' matches where score != player goals + own goals',
                coalesce(concat('; e.g. ', array_join(slice(collect_list(
                  CASE WHEN m.home_goals + m.away_goals <> coalesce(pg.g, 0) + coalesce(og.n, 0)
                       THEN concat(m.home_team, ' v ', m.away_team, ' (', m.fixture_id, ') score=',
                                   m.home_goals + m.away_goals, ' players=', coalesce(pg.g, 0), ' og=', coalesce(og.n, 0)) END), 1, 3), ', ')), ''))
  FROM mp AS m
  LEFT JOIN (SELECT fixture_id, sum(coalesce(goals, 0)) AS g FROM football.silver.fixture_player_stats GROUP BY 1) pg USING (fixture_id)
  LEFT JOIN (SELECT fixture_id, count(*) AS n FROM scoring WHERE detail = 'Own Goal' GROUP BY 1) og USING (fixture_id)
),

-- 7. per team per match: score = own players' goals + own goals in its favour
--    (catches stats filed under the wrong team)
sides AS (
  SELECT fixture_id, home_team_id AS team_id, home_team AS team, home_goals AS score FROM mp
  UNION ALL
  SELECT fixture_id, away_team_id, away_team, away_goals FROM mp
),
c_team_goals AS (
  SELECT 'team_goals_match_players',
         CASE WHEN count_if(s.score <> coalesce(pg.g, 0) + coalesce(og.n, 0)) = 0 THEN 'PASS'
              WHEN count_if(s.score <> coalesce(pg.g, 0) + coalesce(og.n, 0)) <= 0.01 * count(*) THEN 'WARN' ELSE 'FAIL' END,
         concat(count_if(s.score <> coalesce(pg.g, 0) + coalesce(og.n, 0)), '/', count(*),
                ' team-matches where score != own players'' goals + own goals for',
                coalesce(concat('; e.g. ', array_join(slice(collect_list(
                  CASE WHEN s.score <> coalesce(pg.g, 0) + coalesce(og.n, 0)
                       THEN concat(s.team, ' (', s.fixture_id, ') score=', s.score,
                                   ' players=', coalesce(pg.g, 0), ' og=', coalesce(og.n, 0)) END), 1, 3), ', ')), ''))
  FROM sides s
  LEFT JOIN (SELECT fixture_id, team_id, sum(coalesce(goals, 0)) AS g FROM football.silver.fixture_player_stats GROUP BY ALL) pg
    USING (fixture_id, team_id)
  LEFT JOIN (SELECT fixture_id, team_id, count(*) AS n FROM scoring WHERE detail = 'Own Goal' GROUP BY ALL) og
    USING (fixture_id, team_id)
),

-- 8. minutes are possible
c_minutes AS (
  SELECT 'minutes', CASE WHEN count(*) > 0 THEN 'FAIL' ELSE 'PASS' END,
         CASE WHEN count(*) > 0 THEN concat(count(*), ' rows with minutes outside 0..130') ELSE 'minutes within 0..130' END
  FROM football.silver.fixture_player_stats WHERE minutes < 0 OR minutes > 130
)

SELECT current_timestamp() AS run_at, * FROM (
  SELECT * FROM c_counts
  UNION ALL SELECT * FROM c_coverage
  UNION ALL SELECT * FROM c_player_coverage
  UNION ALL SELECT * FROM c_unique
  UNION ALL SELECT * FROM c_shared_ids
  UNION ALL SELECT * FROM c_belong
  UNION ALL SELECT * FROM c_goal_events
  UNION ALL SELECT * FROM c_goal_players
  UNION ALL SELECT * FROM c_team_goals
  UNION ALL SELECT * FROM c_minutes
);

-- the gate: fail the task if anything in this run failed
SELECT CASE
  WHEN count_if(status = 'FAIL') > 0
  THEN raise_error(concat('DQ failed: ', array_join(collect_list(
         CASE WHEN status = 'FAIL' THEN concat(check_name, ': ', detail) END), ' | ')))
  ELSE concat('DQ passed: ', count(*), ' checks')
END AS result
FROM football.silver.dq_results
WHERE run_at = (SELECT max(run_at) FROM football.silver.dq_results);
