"""Link each Ballon d'Or top-30 row to an API-Football player id.

    python -m ballon_dor.match_players POOL_JSON
    python -m ballon_dor.match_players POOL_JSON --calendar   # the 2015-2021 calendar-year awards
    python -m ballon_dor.match_players POOL_JSON --awards     # reference/individual_awards.csv

POOL_JSON is an export of gold.player_season (season, player_id, player, main_team,
role, minutes) for the award seasons. Writes reference/ballon_dor_player_ids.csv with
one row per award row: the matched id, the API's name, and how it was matched. Rows
that can't be matched (players outside the top-5 leagues, e.g. at Inter Miami or
Al-Hilal) keep an empty id and are listed, so the backtest can say "not in the model".

Matching, within the award's season only (so namesakes from other years can't match):
  1. exact name, after folding accents and punctuation
  2. same surname + same first initial, or the API's short form ("O. Dembélé")
  3. every name part of one appears in the other ("Vinícius Júnior" / "Vinicius Jose ... Junior")
Several candidates (two "Vitinha"s) are narrowed to the one at the award's club; if that
still leaves more than one, the row is left for OVERRIDES, never guessed.
"""

from __future__ import annotations

import csv
import json
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUTH = ROOT / "reference" / "ballon_dor_men.csv"
OUT = ROOT / "reference" / "ballon_dor_player_ids.csv"
# calendar-year awards (2015-2021): a year spans two seasons, e.g. 2016 = end of 2015-16 + start of 2016-17
CAL_TRUTH = ROOT / "reference" / "ballon_dor_men_calendar.csv"
CAL_OUT = ROOT / "reference" / "ballon_dor_calendar_player_ids.csv"
# the season's big individual awards (a projected-vote input): season = the season the award covers
AWARDS = ROOT / "reference" / "individual_awards.csv"
AWARDS_OUT = ROOT / "reference" / "individual_awards_player_ids.csv"

# (award_year, Wikipedia name) -> API player id, for names the rules can't resolve.
OVERRIDES: dict[tuple[int, str], int] = {
    (2023, "Yassine Bounou"): 2701,  # listed by the API under his nickname, "Bono" (Sevilla GK)
}

# (season, award table name) -> API player id, or None for a winner known to be outside the pool.
AWARD_OVERRIDES: dict[tuple[int, str], int | None] = {
    (2022, "Rodri"): 44, (2023, "Rodri"): 44,  # the API names him "Rodrigo" in these seasons
    (2023, "James Rodríguez"): None,  # at São Paulo; "surname+initial" would pick Jay Rodriguez (Burnley)
}

GENERIC = {"fc", "cf", "sc", "ac", "as", "ssc", "club", "de", "real", "sporting", "united", "city"}


def same_club(truth_club: str, api_team: str) -> bool:
    """'Paris Saint-Germain' ~ 'Paris Saint Germain', 'Tottenham Hotspur' ~ 'Tottenham'."""
    a, b = set(parts(truth_club)) - GENERIC, set(parts(api_team)) - GENERIC
    return bool(a & b)


def fold(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("ø", "o").replace("Ø", "o").replace("ß", "ss").replace("ı", "i").replace("ł", "l")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in s.lower()).split())


def parts(name: str) -> list[str]:
    return fold(name).split()


def candidates(truth_name: str, pool: list[dict]) -> tuple[list[dict], str]:
    """Pool players matching truth_name at the first rule that finds any."""
    t = parts(truth_name)
    if not t:
        return [], "none"
    rules = [
        ("exact", lambda p: parts(p["player"]) == t),
        ("surname+initial", lambda p: (q := parts(p["player"])) and q[-1] == t[-1] and q[0][0] == t[0][0] and len(q) >= 2),
        ("all parts", lambda p: (q := parts(p["player"])) and (set(t) <= set(q) or set(q) <= set(t)) and len(set(t) & set(q)) >= 1),
    ]
    if len(t) == 1:  # mononyms: Rodri, Raphinha, Pedri, Vitinha
        rules = [("exact", rules[0][1]), ("all parts", lambda p: parts(p["player"]) and t[0] in parts(p["player"]))]
    for label, rule in rules:
        found = [p for p in pool if rule(p)]
        if found:
            return found, label
    return [], "none"


def match(truth: list[dict], pool: list[dict], seasons_for=lambda year: [year - 1],
          overrides: dict[tuple[int, str], int | None] = OVERRIDES) -> list[dict]:
    by_season: dict[int, list[dict]] = {}
    for p in pool:
        by_season.setdefault(int(p["season"]), []).append(p)
    out = []
    for row in truth:
        year, name = int(row["award_year"]), row["player"]
        season_pool = [p for s in seasons_for(year) for p in by_season.get(s, [])]
        if (year, name) in overrides:
            pid = overrides[(year, name)]
            if pid is None:
                out.append({**row, "api_player_id": "", "api_name": "", "method": "override: outside the pool"})
                continue
            hit = next((p for p in season_pool if int(p["player_id"]) == pid), None)
            out.append({**row, "api_player_id": pid, "api_name": hit["player"] if hit else "", "method": "override"})
            continue
        found, label = candidates(name, season_pool)
        if len({int(p["player_id"]) for p in found}) > 1:  # namesakes: keep the one at the right club
            at_club = [p for p in found if same_club(row["club"], p["main_team"])]
            if at_club:
                found, label = at_club, label + "+club"
        ids = {int(p["player_id"]) for p in found}
        if len(ids) == 1:
            best = max(found, key=lambda p: int(p["minutes"]))
            out.append({**row, "api_player_id": best["player_id"], "api_name": best["player"], "method": label})
        else:
            note = f"ambiguous: {sorted(p['player'] for p in found)}" if found else "not in the top-5 leagues / UCL pool"
            out.append({**row, "api_player_id": "", "api_name": "", "method": note})
    return out


def match_awards(awards: list[dict], pool: list[dict]) -> list[dict]:
    """Award winners -> ids, searching only the season the award covers (award_year = season + 1)."""
    overrides = {(season + 1, name): pid for (season, name), pid in AWARD_OVERRIDES.items()}
    rows = match([{**a, "award_year": str(int(a["season"]) + 1)} for a in awards], pool, overrides=overrides)
    return [{k: v for k, v in r.items() if k != "award_year"} for r in rows]


def awards_main(pool: list[dict]) -> int:
    awards = list(csv.DictReader(open(AWARDS)))
    rows = match_awards(awards, pool)
    with open(AWARDS_OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(awards[0].keys()) + ["api_player_id", "api_name", "method"])
        w.writeheader()
        w.writerows(rows)
    missing = [r for r in rows if not r["api_player_id"]]
    print(f"{len(rows) - len(missing)}/{len(rows)} matched -> {AWARDS_OUT.relative_to(ROOT)}")
    for r in missing:
        print(f"  {r['season']} {r['award']}: {r['player']} ({r['club']}): {r['method']}")
    return 0


def main(pool_path: str, calendar: bool = False, awards: bool = False) -> int:
    pool = json.load(open(pool_path))
    if awards:
        return awards_main(pool)
    truth = list(csv.DictReader(open(CAL_TRUTH if calendar else TRUTH)))
    rows = match(truth, pool, (lambda year: [year - 1, year]) if calendar else (lambda year: [year - 1]))
    OUT_PATH = CAL_OUT if calendar else OUT
    fields = list(truth[0].keys()) + ["api_player_id", "api_name", "method"]
    with open(OUT_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    missing = [r for r in rows if not r["api_player_id"]]
    print(f"{len(rows) - len(missing)}/{len(rows)} matched -> {OUT_PATH.relative_to(ROOT)}")
    for r in missing:
        print(f"  {r['award_year']} #{r['rank']} {r['player']} ({r['club']}): {r['method']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], calendar="--calendar" in sys.argv[2:], awards="--awards" in sys.argv[2:]))
