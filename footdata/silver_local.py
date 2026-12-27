"""Local silver build: raw per-match JSON -> typed DuckDB tables.

A local stand-in for the Databricks job (bronze -> silver MERGE), used to check
the data before that exists. Only the latest fetched version of each match is used.

Tables (schema `silver` in data/football.duckdb):
    fixtures              one row per match (from the latest fixture list)
    fixture_player_stats  one row per player per match, with the team he played for
    fixture_team_stats    one row per team per match (fouls, cards, possession, xG, ...)
    fixture_events        goals, cards, substitutions, VAR decisions, with minutes
    fixture_lineups       starting XI and bench per team, with formation and coach

    python -m footdata.silver_local
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd

from footdata.api import COMPETITIONS
from footdata.store import LocalStore, RawStore

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "football.duckdb"


def _num(x):
    if x is None or x == "":
        return None
    try:
        return float(str(x).rstrip("%"))
    except ValueError:
        return None


def _latest(keys: list[str], level: str) -> list[str]:
    """Keep the newest key per partition (fixture=... or league/season)."""
    newest: dict[str, str] = {}
    for k in sorted(keys):
        newest[k.rsplit("/", 1)[0] if level == "fixture" else k.split("/fetched_at=")[0]] = k
    return sorted(newest.values())


def load(store: RawStore) -> dict[str, pd.DataFrame]:
    fixtures, players, team_stats, events, lineups = [], [], [], [], []

    for key in _latest(list(store.list_keys("api-football/fixtures_index/")), "index"):
        for f in store.get_json(key)["response"]:
            fx, lg, t, g, sc = f["fixture"], f["league"], f["teams"], f["goals"], f["score"]
            fixtures.append(
                {
                    "fixture_id": fx["id"],
                    "league_id": lg["id"],
                    "competition": COMPETITIONS.get(lg["id"], lg["name"]),
                    "season": lg["season"],
                    "round": lg["round"],
                    "kickoff_utc": pd.to_datetime(fx["date"], utc=True),
                    "status": fx["status"]["short"],
                    "referee": fx.get("referee"),
                    "home_team_id": t["home"]["id"],
                    "home_team": t["home"]["name"],
                    "away_team_id": t["away"]["id"],
                    "away_team": t["away"]["name"],
                    "home_goals": g["home"],
                    "away_goals": g["away"],
                    "pen_home": sc["penalty"]["home"],
                    "pen_away": sc["penalty"]["away"],
                }
            )

    for key in _latest(list(store.list_keys("api-football/fixture_detail/")), "fixture"):
        doc = store.get_json(key)
        f, fetched_at = doc["response"], pd.to_datetime(doc["fetched_at"], utc=True)
        fid = f["fixture"]["id"]

        for team in f.get("players") or []:
            for p in team["players"]:
                s = p["statistics"][0]
                gm, gl, sh, ps = s["games"], s["goals"], s["shots"], s["passes"]
                tk, du, dr, fo, cd, pe = s["tackles"], s["duels"], s["dribbles"], s["fouls"], s["cards"], s["penalty"]
                players.append(
                    {
                        "fixture_id": fid,
                        "team_id": team["team"]["id"],
                        "team": team["team"]["name"],
                        "player_id": p["player"]["id"],
                        "player": p["player"]["name"],
                        "position": gm.get("position"),  # G / D / M / F
                        "minutes": gm.get("minutes"),
                        "rating": _num(gm.get("rating")),
                        "substitute": gm.get("substitute"),
                        "captain": gm.get("captain"),
                        "goals": gl.get("total"),
                        "assists": gl.get("assists"),
                        "conceded": gl.get("conceded"),
                        "saves": gl.get("saves"),
                        "shots": sh.get("total"),
                        "shots_on": sh.get("on"),
                        "passes": ps.get("total"),
                        "key_passes": ps.get("key"),
                        "passes_accurate": _num(ps.get("accuracy")),  # a count per match, despite the name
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
                        "red": cd.get("red"),
                        "offsides": s.get("offsides"),
                        "pen_won": pe.get("won"),
                        "pen_committed": pe.get("commited"),  # sic
                        "pen_scored": pe.get("scored"),
                        "pen_missed": pe.get("missed"),
                        "pen_saved": pe.get("saved"),
                        "fetched_at": fetched_at,
                    }
                )

        for team in f.get("statistics") or []:
            row = {"fixture_id": fid, "team_id": team["team"]["id"], "team": team["team"]["name"]}
            for st in team["statistics"]:
                row[st["type"].lower().replace(" ", "_").replace("%", "pct")] = _num(st["value"])
            team_stats.append(row)

        for e in f.get("events") or []:
            events.append(
                {
                    "fixture_id": fid,
                    "minute": e["time"]["elapsed"],
                    "extra": e["time"]["extra"],
                    "team_id": e["team"]["id"],
                    "player_id": e["player"]["id"],
                    "player": e["player"]["name"],
                    "assist_id": e["assist"]["id"],
                    "type": e["type"],
                    "detail": e["detail"],
                    "comments": e["comments"],
                }
            )

        for lu in f.get("lineups") or []:
            for starter, group in ((True, lu.get("startXI") or []), (False, lu.get("substitutes") or [])):
                for item in group:
                    pl = item["player"]
                    lineups.append(
                        {
                            "fixture_id": fid,
                            "team_id": lu["team"]["id"],
                            "formation": lu.get("formation"),
                            "coach_id": (lu.get("coach") or {}).get("id"),
                            "player_id": pl["id"],
                            "number": pl.get("number"),
                            "pos": pl.get("pos"),
                            "grid": pl.get("grid"),
                            "starter": starter,
                        }
                    )

    return {
        "fixtures": pd.DataFrame(fixtures),
        "fixture_player_stats": pd.DataFrame(players),
        "fixture_team_stats": pd.DataFrame(team_stats),
        "fixture_events": pd.DataFrame(events),
        "fixture_lineups": pd.DataFrame(lineups),
    }


def build(store: RawStore | None = None, db_path: Path = DB_PATH) -> dict[str, int]:
    store = store or LocalStore(os.environ.get("RAW_DIR", ROOT / "data" / "raw"))
    tables = load(store)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute("create schema if not exists silver")
    counts = {}
    for name, df in tables.items():
        con.execute(f"drop table if exists silver.{name}")
        if not df.empty:
            con.register("df", df)
            con.execute(f"create table silver.{name} as select * from df")
            con.unregister("df")
        counts[name] = len(df)
        print(f"silver.{name:22s} {len(df):7d} rows")
    con.close()
    return counts


if __name__ == "__main__":
    build()
