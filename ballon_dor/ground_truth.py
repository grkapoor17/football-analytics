"""Parse official Ballon d'Or men's rankings out of Wikipedia wikitext.

These rankings are the ground truth for the backtest: did the model's
"projected vote" put the real winner (and the real top 5/10) near the top?

Usage:
    python -m ballon_dor.ground_truth           # parses reference/wikipedia/*.wiki
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "reference" / "wikipedia"
OUT_DIR = ROOT / "reference"

LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")  # [[Target|Label]] -> Label
TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.S)


def clean(cell: str) -> str:
    """Strip wiki markup from one table cell."""
    cell = REF.sub("", cell)
    # {{sortname|Karim|Benzema}} -> Karim Benzema
    cell = re.sub(r"\{\{\s*sortname\s*\|([^|}]+)\|([^|}]*)[^}]*\}\}",
                  r"\1 \2", cell, flags=re.I)
    # {{sort|3|[[Forward (association football)|Forward]]}} -> the second argument
    cell = re.sub(r"\{\{\s*sort\s*\|[^|}]*\|(.*?)\}\}", r"\1", cell, flags=re.I)
    # Flag templates hold the nationality: {{Flagu|France}} / {{flagicon|ENG}}.
    flag = re.match(r"\s*\{\{\s*flag[a-z]*\s*\|([^|}]+)", cell, re.I)
    if flag and not LINK.search(cell):
        return flag.group(1).strip()
    cell = TEMPLATE.sub("", cell)
    cell = LINK.sub(r"\1", cell)
    cell = cell.replace("'''", "").replace("''", "")
    # Drop a leading attribute block such as `style="..." |` or `scope="row" |`.
    if "|" in cell:
        head, _, tail = cell.partition("|")
        if "=" in head:
            cell = tail
    return cell.strip()


def first_ranking_table(text: str) -> str:
    """Return the first wikitable whose header has Rank and Points (the men's award)."""
    for m in re.finditer(r"\{\|.*?\n\|\}", text, re.S):
        table = REF.sub("", m.group(0))
        header = table.split("\n|-", 1)[0]
        if re.search(r"\bRank\b", header) and re.search(r"\bPoints\b", header):
            return table
    raise ValueError("no ranking table found")


def parse_table(table: str) -> list[dict]:
    rows = []
    carry_rank, carry_left = "", 0
    for chunk in re.split(r"\n\|-[^\n]*", table)[1:]:
        cells: list[str] = []
        for line in chunk.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("|}") or line.startswith("|+"):
                continue
            if line[0] in "|!":
                cells.extend(re.split(r"\|\||!!", line[1:]))
        # Tied players share one rank cell via rowspan="N"; carry it down.
        span = re.search(r'rowspan="?(\d+)', cells[0]) if cells else None
        cells = [clean(c) for c in cells]
        if len(cells) == 5 and carry_left > 0:
            cells.insert(0, carry_rank)
            carry_left -= 1
        elif span:
            carry_rank, carry_left = cells[0], int(span.group(1)) - 1
        if len(cells) < 6:
            continue
        rank_raw, player, nationality, position, club, points_raw = cells[:6]
        rank_digits = re.sub(r"[^0-9]", "", rank_raw)
        points_digits = re.sub(r"[^0-9]", "", points_raw)
        if not rank_digits:
            continue
        rows.append(
            {
                "rank": int(rank_digits),
                "player": player,
                "nationality": nationality,
                "position": position,
                "club": club,
                "points": int(points_digits) if points_digits else None,
            }
        )
    return rows


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_rows = []
    for path in sorted(RAW_DIR.glob("bdo_*.wiki")):
        year = int(re.search(r"(\d{4})", path.name).group(1))
        rows = parse_table(first_ranking_table(REF.sub("", path.read_text())))
        for r in rows:
            r["award_year"] = year
            r["season"] = f"{year - 1}-{str(year)[2:]}"
        all_rows.extend(rows)
        top = ", ".join(f"{r['rank']}. {r['player']}" for r in rows[:3])
        print(f"{year}: {len(rows)} players  ({top})")
    out = OUT_DIR / "ballon_dor_men.csv"
    fields = ["award_year", "season", "rank", "player", "nationality", "position", "club", "points"]
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)
    print(f"wrote {len(all_rows)} rows -> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
