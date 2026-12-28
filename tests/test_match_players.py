from ballon_dor.match_players import fold, match, same_club


def row(name, club="X", year=2025, rank=1):
    return {"award_year": str(year), "season": "", "rank": str(rank), "player": name, "nationality": "",
            "position": "", "club": club, "points": "1"}


def p(pid, name, team="X", season=2024, minutes=2000):
    return {"season": str(season), "player_id": str(pid), "player": name, "main_team": team, "role": "ST", "minutes": str(minutes)}


def test_fold_strips_accents_and_punctuation():
    assert fold("Vinícius Júnior") == "vinicius junior"
    assert fold("Martin Ødegaard") == "martin odegaard"
    assert fold("Trent Alexander-Arnold") == "trent alexander arnold"


def test_exact_then_surname_initial():
    out = match([row("Erling Haaland"), row("Dani Carvajal", rank=2)],
                [p(1100, "Erling Braut Haaland"), p(733, "Daniel Carvajal")])
    assert [(r["api_player_id"], r["method"]) for r in out] == [("1100", "surname+initial"), ("733", "surname+initial")]


def test_only_the_awards_season_is_searched():
    out = match([row("Kylian Mbappé", year=2025)], [p(278, "Kylian Mbappé", season=2023)])
    assert out[0]["api_player_id"] == "" and "not in" in out[0]["method"]


def test_namesakes_are_split_by_club_and_never_guessed():
    pool = [p(128384, "Vitinha", "Paris Saint Germain"), p(999, "Vitinha", "Genoa")]
    assert match([row("Vitinha", "Paris Saint-Germain")], pool)[0]["api_player_id"] == "128384"
    unresolved = match([row("Vitinha", "Benfica")], pool)[0]
    assert unresolved["api_player_id"] == "" and unresolved["method"].startswith("ambiguous")


def test_override_wins():
    out = match([row("Yassine Bounou", "Sevilla", year=2023)], [p(2701, "Bono", "Sevilla", season=2022)])
    assert (out[0]["api_player_id"], out[0]["api_name"], out[0]["method"]) == (2701, "Bono", "override")


def test_same_club_ignores_generic_words():
    assert same_club("Tottenham Hotspur", "Tottenham")
    assert not same_club("Real Madrid", "Real Betis")
