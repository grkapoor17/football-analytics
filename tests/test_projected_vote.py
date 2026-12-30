import numpy as np

from ballon_dor.projected_vote import evaluate, ranks, ridge_fit, ridge_predict, spearman


def test_ridge_recovers_a_linear_signal():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 3)) * [1, 10, 0.1] + [0, 5, 0]
    y = 0.5 + 2 * (X[:, 0] - X[:, 0].mean()) / X[:, 0].std()
    w, b0, mean, std = ridge_fit(X, y, alpha=1e-6)
    assert np.allclose(w, [2, 0, 0], atol=1e-3) and abs(b0 - 0.5) < 1e-9
    assert np.allclose(ridge_predict(X, w, b0, mean, std), y, atol=1e-3)


def test_heavier_ridge_shrinks_weights():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(100, 2))
    y = X[:, 0] + rng.normal(scale=0.1, size=100)
    assert abs(ridge_fit(X, y, 1000)[0][0]) < abs(ridge_fit(X, y, 0.1)[0][0])


def test_constant_feature_does_not_divide_by_zero():
    X = np.column_stack([np.arange(10.0), np.ones(10)])
    w, b0, mean, std = ridge_fit(X, np.arange(10.0), 1.0)
    assert np.isfinite(w).all()


def test_ranks_like_sql_rank():
    assert ranks(np.array([0.3, 0.9, 0.3, 0.1])).tolist() == [2, 1, 2, 4]


def test_spearman():
    assert spearman(np.array([1, 2, 3, 4]), np.array([10, 20, 30, 40])) == 1.0
    assert spearman(np.array([1, 2, 3, 4]), np.array([4, 3, 2, 1])) == -1.0


def test_evaluate_counts_players_outside_the_pool_as_misses():
    truth = [{"real_rank": 1, "player": "A", "player_id": 1},
             {"real_rank": 2, "player": "B", "player_id": None},   # e.g. at Inter Miami
             {"real_rank": 3, "player": "C", "player_id": 3}]
    res = evaluate(2026, ["A", "C", "D"], np.array([1, 3, 4]), np.array([2, 1, 3]), truth)
    assert (res.winner, res.winner_rank, res.top5_in_top10) == ("A", 2, 2)


def test_every_fitted_feature_is_scored_in_sql():
    # a feature missing from the SQL stack() would silently get no weight in the daily job
    import re
    from pathlib import Path

    from ballon_dor.projected_vote import FEATURES

    sql = (Path(__file__).resolve().parent.parent / "databricks" / "sql" / "06_projected_vote.sql").read_text()
    stack = re.search(r"stack\((\d+),(.*?)\) AS feature, value", sql, re.S)
    names = re.findall(r"'(\w+)', CAST", stack.group(2))
    assert int(stack.group(1)) == len(names)
    assert set(FEATURES) <= set(names)


def test_award_input_joins_on_season_and_player():
    from ballon_dor.projected_vote import FEATURES, feature_matrix

    base = {f: "0.5" for f in FEATURES if f != "won_individual_award"}
    rows = [{**base, "season": "2023", "player_id": "44"}, {**base, "season": "2024", "player_id": "44"}]
    X = feature_matrix(rows, {(2023, 44)})
    col = FEATURES.index("won_individual_award")
    assert X[:, col].tolist() == [1.0, 0.0] and X[0, 0] == 0.5


def test_award_ids_file_has_no_unexplained_gaps():
    # every winner is linked, except ones an override places outside the pool
    import csv

    from ballon_dor.match_players import AWARDS_OUT

    rows = list(csv.DictReader(open(AWARDS_OUT)))
    assert rows and all(r["api_player_id"] or r["method"] == "override: outside the pool" for r in rows)
