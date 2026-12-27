"""Data-quality checks on the per-match silver tables. Exit code 1 on any FAIL.

    python -m footdata.dq
"""

from __future__ import annotations

import sys

import duckdb

from footdata.silver_local import DB_PATH

EXPECTED_LEAGUE_FIXTURES = {"Premier League": 380, "La Liga": 380, "Serie A": 380, "Bundesliga": 306, "Ligue 1": 306}
FINAL = "('FT','AET','PEN')"

# Goals that count toward the score: not missed penalties, not shootout kicks.
SCORING_EVENTS = """
    type = 'Goal' and detail <> 'Missed Penalty' and coalesce(comments, '') <> 'Penalty Shootout'
"""


def _has(con, table: str) -> bool:
    return bool(con.execute(
        "select count(*) from information_schema.tables where table_schema='silver' and table_name=?", [table]
    ).fetchone()[0])


def check_fixture_counts(con):
    bad = []
    rows = con.execute(
        "select competition, season, count(*) from silver.fixtures where round like 'Regular Season%' group by all"
    ).fetchall()
    for comp, season, n in rows:
        exp = EXPECTED_LEAGUE_FIXTURES.get(comp)
        if exp and n != exp:
            bad.append(f"{comp} {season}: {n} (expected {exp})")
    seasons = sorted({r[1] for r in rows})
    return ("FAIL", "; ".join(bad)) if bad else ("PASS", f"regular-season fixture counts match for seasons {seasons}")


def check_unique_keys(con):
    dup = con.execute(
        """select count(*) from (select fixture_id, player_id from silver.fixture_player_stats
           group by all having count(*) > 1)"""
    ).fetchone()[0]
    return ("FAIL", f"{dup} duplicate player-match rows") if dup else ("PASS", "one row per player per match")


def check_coverage(con):
    n_final, n_detail = con.execute(
        f"""select count(*), count(*) filter (where fixture_id in (select distinct fixture_id from silver.fixture_player_stats))
            from silver.fixtures where status in {FINAL}"""
    ).fetchone()
    return "INFO", f"{n_detail}/{n_final} finished matches have detail loaded"


def check_goals_match_events(con):
    """Per match: the final score equals the number of goal events."""
    rows = con.execute(
        f"""
        with ev as (select fixture_id, count(*) n from silver.fixture_events where {SCORING_EVENTS} group by 1)
        select f.fixture_id, f.home_team, f.away_team, f.home_goals + f.away_goals score_goals, coalesce(ev.n, 0) event_goals
        from silver.fixtures f
        join (select distinct fixture_id from silver.fixture_player_stats) d using (fixture_id)
        left join ev using (fixture_id)
        where f.home_goals + f.away_goals <> coalesce(ev.n, 0)
        """
    ).fetchall()
    n = con.execute("select count(distinct fixture_id) from silver.fixture_player_stats").fetchone()[0]
    if rows:
        ex = ", ".join(f"{r[1]} v {r[2]} score={r[3]} events={r[4]}" for r in rows[:3])
        return "FAIL", f"{len(rows)}/{n} matches where score != goal events; e.g. {ex}"
    return "PASS", f"score = goal events in all {n} matches"


def check_goals_match_players(con):
    """Per match: players' goals plus own goals equal the final score."""
    rows = con.execute(
        f"""
        with pg as (select fixture_id, sum(coalesce(goals, 0)) g from silver.fixture_player_stats group by 1),
             og as (select fixture_id, count(*) n from silver.fixture_events
                    where {SCORING_EVENTS} and detail = 'Own Goal' group by 1)
        select f.fixture_id, f.home_team, f.away_team, f.home_goals + f.away_goals, pg.g, coalesce(og.n, 0)
        from silver.fixtures f join pg using (fixture_id) left join og using (fixture_id)
        where f.home_goals + f.away_goals <> pg.g + coalesce(og.n, 0)
        """
    ).fetchall()
    n = con.execute("select count(distinct fixture_id) from silver.fixture_player_stats").fetchone()[0]
    if rows:
        ex = ", ".join(f"{r[1]} v {r[2]} score={r[3]} players={r[4]:.0f} og={r[5]}" for r in rows[:3])
        return "FAIL", f"{len(rows)}/{n} matches where score != player goals + own goals; e.g. {ex}"
    return "PASS", f"score = player goals + own goals in all {n} matches"


def check_team_goals_match_players(con):
    """Per match, per team: the team's score equals its own players' goals plus
    own goals in its favour. (API-Football files an own-goal event under the team
    that benefits.) This is what catches stats filed under the wrong team."""
    rows = con.execute(
        f"""
        with sides as (
            select fixture_id, home_team_id team_id, home_team team, home_goals score from silver.fixtures
            union all
            select fixture_id, away_team_id, away_team, away_goals from silver.fixtures
        ),
        pg as (select fixture_id, team_id, sum(coalesce(goals, 0)) g from silver.fixture_player_stats group by all),
        og as (select fixture_id, team_id, count(*) n from silver.fixture_events
               where {SCORING_EVENTS} and detail = 'Own Goal' group by all)
        select s.fixture_id, s.team, s.score, coalesce(pg.g, 0), coalesce(og.n, 0)
        from sides s
        join (select distinct fixture_id from silver.fixture_player_stats) d using (fixture_id)
        left join pg using (fixture_id, team_id)
        left join og using (fixture_id, team_id)
        where s.score <> coalesce(pg.g, 0) + coalesce(og.n, 0)
        """
    ).fetchall()
    n = con.execute("select count(distinct fixture_id) * 2 from silver.fixture_player_stats").fetchone()[0]
    if rows:
        ex = ", ".join(f"{r[1]} (fixture {r[0]}) score={r[2]} players={r[3]:.0f} og={r[4]}" for r in rows[:3])
        return "FAIL", f"{len(rows)}/{n} team-matches where score != own players' goals + own goals for; e.g. {ex}"
    return "PASS", f"every team's score = its players' goals + own goals for ({n} team-matches)"


def check_players_belong_to_match(con):
    """Every player row is for one of the two teams in that match."""
    n = con.execute(
        """select count(*) from silver.fixture_player_stats p join silver.fixtures f using (fixture_id)
           where p.team_id not in (f.home_team_id, f.away_team_id)"""
    ).fetchone()[0]
    return ("FAIL", f"{n} player rows for a team not in the match") if n else ("PASS", "every player row belongs to a team in its match")


def check_minutes(con):
    n = con.execute(
        "select count(*) from silver.fixture_player_stats where minutes < 0 or minutes > 130"
    ).fetchone()[0]
    return ("FAIL", f"{n} rows with impossible minutes") if n else ("PASS", "minutes within 0..130")


CHECKS = [
    check_fixture_counts,
    check_coverage,
    check_unique_keys,
    check_players_belong_to_match,
    check_goals_match_events,
    check_goals_match_players,
    check_team_goals_match_players,
    check_minutes,
]


def main() -> int:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    if not _has(con, "fixture_player_stats"):
        print("[FAIL] no per-match player stats loaded yet")
        return 1
    failed = False
    for check in CHECKS:
        status, detail = check(con)
        failed |= status == "FAIL"
        print(f"[{status}] {check.__name__.removeprefix('check_')}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
