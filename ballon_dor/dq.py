"""Data-quality checks on the silver layer. Exit code 1 if any check FAILs.

Each check returns (status, detail). WARN = worth a look, not blocking.

Usage:
    python -m ballon_dor.dq
"""

from __future__ import annotations

import sys

import duckdb

from ballon_dor.silver import DB_PATH

# Fixtures per domestic league season (20 teams x 38 rounds / 18 teams x 34 rounds).
EXPECTED_LEAGUE_FIXTURES = {
    "Premier League": 380,
    "La Liga": 380,
    "Serie A": 380,
    "Bundesliga": 306,
    "Ligue 1": 306,
}
FINISHED = ("FT", "AET", "PEN")


def check_fixture_counts(con):
    bad = []
    # Regular season only: Bundesliga and Ligue 1 add a two-leg relegation playoff
    # against a second-division club.
    for comp, n in con.execute(
        "select competition, count(*) from silver.fixtures where round like 'Regular Season%' group by 1"
    ).fetchall():
        exp = EXPECTED_LEAGUE_FIXTURES.get(comp)
        if exp and n != exp:
            bad.append(f"{comp}: {n} (expected {exp})")
    return ("FAIL", "; ".join(bad)) if bad else ("PASS", "domestic fixture counts match")


def check_unique_keys(con):
    dup_fx = con.execute(
        "select count(*) - count(distinct fixture_id) from silver.fixtures"
    ).fetchone()[0]
    dup_ps = con.execute(
        """select count(*) from (select player_id, team_id, league_id, season
           from silver.player_season_stats group by all having count(*) > 1)"""
    ).fetchone()[0]
    if dup_fx or dup_ps:
        return "FAIL", f"duplicate fixtures={dup_fx}, duplicate player rows={dup_ps}"
    return "PASS", "fixture_id and player x team x competition x season are unique"


def check_all_finished(con):
    rows = con.execute(
        f"""select competition, count(*) from silver.fixtures
            where status not in {FINISHED} group by 1"""
    ).fetchall()
    if rows:
        return "WARN", "unfinished/postponed: " + ", ".join(f"{c}={n}" for c, n in rows)
    return "PASS", "every fixture finished"


def check_referee_present(con):
    n, missing = con.execute(
        "select count(*), count(*) filter (where referee is null) from silver.fixtures"
    ).fetchone()
    pct = missing / n if n else 0
    status = "PASS" if pct < 0.02 else "WARN"
    return status, f"{missing}/{n} fixtures have no referee ({pct:.1%})"


def check_goal_reconciliation(con):
    """Team goals from fixtures vs. the sum of its players' goals.

    The gap should be small and non-negative: own goals scored *for* the team
    appear in the fixture score but in no player's total. A negative gap or a
    big one means missing player pages or bad data.
    """
    rows = con.execute(
        """
        with team_goals as (
            select competition, home_team_id as team_id, home_team as team, home_goals as g
            from silver.fixtures where status in ('FT','AET','PEN') and round like 'Regular Season%'
            union all
            select competition, away_team_id, away_team, away_goals
            from silver.fixtures where status in ('FT','AET','PEN') and round like 'Regular Season%'
        ),
        t as (select competition, team_id, any_value(team) team, sum(g) team_goals
              from team_goals group by 1, 2),
        p as (select competition, team_id, sum(coalesce(goals, 0)) player_goals
              from silver.player_season_stats group by 1, 2)
        select t.competition, t.team, t.team_goals, coalesce(p.player_goals, 0) player_goals,
               t.team_goals - coalesce(p.player_goals, 0) gap
        from t join p using (competition, team_id)   -- only teams whose players are loaded
        where t.competition in ('Premier League','La Liga','Serie A','Bundesliga','Ligue 1')
          and p.player_goals > 0
        order by abs(gap) desc
        """
    ).fetchall()
    if not rows:
        return "FAIL", "no rows to reconcile"
    # Known cause of negative gaps: API-Football files a past season's stats under the
    # player's *current* club, so post-season transfers inflate the new club's totals
    # (e.g. 2024-25 Chelsea includes Joao Pedro's Brighton goals).
    bad = [r for r in rows if r[4] < 0 or r[4] > 6]
    worst = ", ".join(f"{r[1]} ({r[0]}) fixtures={r[2]} players={r[3]:.0f}" for r in bad[:5])
    detail = f"{len(rows) - len(bad)}/{len(rows)} loaded teams within 0..6 own-goal gap"
    if bad:
        return "FAIL", f"{detail}; worst: {worst}"
    return "PASS", detail


def check_minutes_plausible(con):
    n = con.execute(
        """select count(*) from silver.player_season_stats
           where minutes > 120 * coalesce(appearances, 0) or minutes < 0"""
    ).fetchone()[0]
    return ("FAIL", f"{n} rows with impossible minutes") if n else ("PASS", "minutes plausible")


CHECKS = [
    check_fixture_counts,
    check_unique_keys,
    check_all_finished,
    check_referee_present,
    check_goal_reconciliation,
    check_minutes_plausible,
]


def main() -> int:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    failed = False
    for check in CHECKS:
        status, detail = check(con)
        failed |= status == "FAIL"
        print(f"[{status}] {check.__name__.removeprefix('check_')}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
