from ballon_dor.ground_truth import RAW_DIR, REF, first_ranking_table, parse_table

WINNERS = {
    2022: "Karim Benzema",
    2023: "Lionel Messi",
    2024: "Rodri",
    2025: "Ousmane Dembélé",
    2026: "Harry Kane",
}


def _rows(year: int) -> list[dict]:
    text = (RAW_DIR / f"bdo_{year}.wiki").read_text()
    return parse_table(first_ranking_table(REF.sub("", text)))


def test_every_year_has_30_nominees_with_points_and_positions():
    for year in WINNERS:
        rows = _rows(year)
        assert len(rows) == 30, year
        assert all(r["points"] is not None for r in rows), year
        assert all(r["position"] in {"Forward", "Midfielder", "Defender", "Goalkeeper"} for r in rows), year
        assert all(r["player"] for r in rows), year


def test_winners():
    for year, winner in WINNERS.items():
        top = _rows(year)[0]
        assert top["rank"] == 1 and top["player"] == winner, year


def test_tied_ranks_are_carried_down():
    # 2022 had 11 players tied at rank 20 on 0 points.
    tied = [r for r in _rows(2022) if r["rank"] == 20]
    assert len(tied) == 11
    assert {r["points"] for r in tied} == {0}
