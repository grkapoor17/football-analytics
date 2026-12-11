"""Silver layer: parse bronze API-Football JSON into typed DuckDB tables.

Full rebuild from bronze every run (cheap at this size), so it's always
reproducible and there's no partial-update state to repair.

Tables (schema `silver` in data/football.duckdb):
  fixtures              one row per fixture
  standings             one row per team per competition (per group for UCL)
  player_season_stats   one row per player x team x competition x season

Usage:
    python -m ballon_dor.silver
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

from ballon_dor.api_football import CACHE_DIR, LEAGUES

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "football.duckdb"
LEAGUE_NAMES = {v: k for k, v in LEAGUES.items()}


def _bronze(endpoint: str):
    for path in sorted((CACHE_DIR / endpoint).glob("*.json")):
        body = json.loads(path.read_text())
        yield body["params"], body["response"]


def build_fixtures() -> pd.DataFrame:
    rows = []
    for params, resp in _bronze("fixtures"):
        if "league" not in params:
            continue
        for f in resp:
            fx, lg, t, g, sc = f["fixture"], f["league"], f["teams"], f["goals"], f["score"]
            rows.append(
                {
                    "fixture_id": fx["id"],
                    "league_id": lg["id"],
                    "competition": LEAGUE_NAMES.get(lg["id"], lg["name"]),
                    "season": lg["season"],
                    "round": lg["round"],
                    "kickoff_utc": pd.to_datetime(fx["date"], utc=True),
                    "status": fx["status"]["short"],
                    "referee": fx.get("referee"),
                    "venue": (fx.get("venue") or {}).get("name"),
                    "home_team_id": t["home"]["id"],
                    "home_team": t["home"]["name"],
                    "away_team_id": t["away"]["id"],
                    "away_team": t["away"]["name"],
                    "home_goals": g["home"],
                    "away_goals": g["away"],
                    "ht_home": sc["halftime"]["home"],
                    "ht_away": sc["halftime"]["away"],
                    "et_home": sc["extratime"]["home"],
                    "et_away": sc["extratime"]["away"],
                    "pen_home": sc["penalty"]["home"],
                    "pen_away": sc["penalty"]["away"],
                    "home_winner": t["home"]["winner"],
                    "away_winner": t["away"]["winner"],
                }
            )
    return pd.DataFrame(rows)


def build_standings() -> pd.DataFrame:
    rows = []
    for params, resp in _bronze("standings"):
        for entry in resp:
            lg = entry["league"]
            for group in lg["standings"]:
                for s in group:
                    rows.append(
                        {
                            "league_id": lg["id"],
                            "competition": LEAGUE_NAMES.get(lg["id"], lg["name"]),
                            "season": lg["season"],
                            "group_name": s.get("group"),
                            "rank": s["rank"],
                            "team_id": s["team"]["id"],
                            "team": s["team"]["name"],
                            "points": s["points"],
                            "goal_diff": s["goalsDiff"],
                            "played": s["all"]["played"],
                            "won": s["all"]["win"],
                            "drawn": s["all"]["draw"],
                            "lost": s["all"]["lose"],
                            "goals_for": s["all"]["goals"]["for"],
                            "goals_against": s["all"]["goals"]["against"],
                            "description": s.get("description"),
                        }
                    )
    return pd.DataFrame(rows)


def _num(x):
    """API-Football sends some numbers as strings ("7.12", "85")."""
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def build_player_season_stats() -> pd.DataFrame:
    rows = []
    for params, resp in _bronze("players"):
        for item in resp:
            p = item["player"]
            for st in item["statistics"]:
                # Per-league pages: keep only that league. Per-team pages: keep every
                # competition, but only for the team we asked for (the player's other
                # club shows up in that club's own pages).
                if "league" in params and st["league"]["id"] != params["league"]:
                    continue
                if "team" in params and st["team"]["id"] != params["team"]:
                    continue
                league_id = st["league"]["id"]
                gm, sh, gl, ps = st["games"], st["shots"], st["goals"], st["passes"]
                tk, du, dr, fo = st["tackles"], st["duels"], st["dribbles"], st["fouls"]
                cd, pe = st["cards"], st["penalty"]
                rows.append(
                    {
                        "player_id": p["id"],
                        "player": p["name"],
                        "firstname": p.get("firstname"),
                        "lastname": p.get("lastname"),
                        "nationality": p.get("nationality"),
                        "birth_date": (p.get("birth") or {}).get("date"),
                        "team_id": st["team"]["id"],
                        "team": st["team"]["name"],
                        "league_id": league_id,
                        "competition": LEAGUE_NAMES.get(league_id, st["league"]["name"]),
                        "season": st["league"]["season"],
                        "position": gm.get("position"),
                        "appearances": gm.get("appearences"),  # sic, API spelling
                        "starts": gm.get("lineups"),
                        "minutes": gm.get("minutes"),
                        "rating": _num(gm.get("rating")),
                        "captain": gm.get("captain"),
                        "goals": gl.get("total"),
                        "assists": gl.get("assists"),
                        "saves": gl.get("saves"),
                        "conceded": gl.get("conceded"),
                        "shots": sh.get("total"),
                        "shots_on": sh.get("on"),
                        "passes": ps.get("total"),
                        "key_passes": ps.get("key"),
                        "pass_accuracy": _num(ps.get("accuracy")),
                        "tackles": tk.get("total"),
                        "blocks": tk.get("blocks"),
                        "interceptions": tk.get("interceptions"),
                        "duels": du.get("total"),
                        "duels_won": du.get("won"),
                        "dribbles_att": dr.get("attempts"),
                        "dribbles_succ": dr.get("success"),
                        "dribbled_past": dr.get("past"),
                        "fouls_drawn": fo.get("drawn"),
                        "fouls_committed": fo.get("committed"),
                        "yellow": cd.get("yellow"),
                        "yellowred": cd.get("yellowred"),
                        "red": cd.get("red"),
                        "pen_won": pe.get("won"),
                        "pen_committed": pe.get("commited"),  # sic
                        "pen_scored": pe.get("scored"),
                        "pen_missed": pe.get("missed"),
                        "pen_saved": pe.get("saved"),
                    }
                )
    df = pd.DataFrame(rows)
    # The same player can appear on two pages if the API's paging shifts between calls.
    if not df.empty:
        df = df.drop_duplicates(["player_id", "team_id", "league_id", "season"], keep="last")
    return df


def build() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    con.execute("create schema if not exists silver")
    for name, df in {
        "fixtures": build_fixtures(),
        "standings": build_standings(),
        "player_season_stats": build_player_season_stats(),
    }.items():
        if df.empty:
            print(f"silver.{name:20s}      0 rows (no bronze yet, skipped)")
            continue
        con.register("df", df)
        con.execute(f"create or replace table silver.{name} as select * from df")
        con.unregister("df")
        print(f"silver.{name:20s} {len(df):6d} rows")
    con.close()


if __name__ == "__main__":
    build()
