"""Fit the projected-vote model on past Ballon d'Or results, test it leaving one award out.

    python -m ballon_dor.projected_vote            # fit, print the backtest, write the weights
    python -m ballon_dor.projected_vote --upload   # ...and upload them (+ the award ids) for the Databricks job

Reads gold.vote_features and silver.ballon_dor_results from Databricks (CLI profile
`football`). Writes reference/projected_vote_weights.csv (the job applies it in
sql/06_projected_vote.sql) and reference/projected_vote_backtest.csv.

Model: ridge regression on sqrt(points share), standardised features. Training rows per
award: the real top 30 (those in the model pool) plus the model's top 100 who weren't
nominated (share 0). sqrt squashes the winner's outsized share so the fit isn't only
about first place. With ~500 rows and 20 features the weights are readable, which is
the point: they say what the jury rewards.

Evaluation: leave one season out. For each award, the ridge strength is picked by an
inner leave-one-season-out on the other four (so the held-out award never chooses its
own alpha), the model is fitted on those four, and the held-out season's WHOLE pool is
ranked, as it would be live. Compared against the model ranking (milestone 7).

Extra test: the calendar-year awards 2016-2019 and 2021 (reference/ballon_dor_men_calendar.csv,
2020 was cancelled) are scored by the same model, trained on the 2022-26 awards only, so they
are a true out-of-sample check and double the test set to 10 votes. Award Y gets the inputs of
the season that ended in May of Y (score parts, trophies, UCL knockouts, that summer's
tournament: all decided inside year Y), with goals and assists counted over Jan-Dec of Y.
They are test cases only: training on them was tried (Dec 2026) and was no better.

won_individual_award: 1 if the player won one of the season's big individual awards
(reference/individual_awards.csv: the top-5 league player-of-the-season awards, UEFA Player of
the Year, UCL Player of the Season, the summer tournament's best player). It is the one input
that fixed the forecast's midfielder blind spot (Modric 2018, Van Dijk 2019, Rodri 2024): goals
alone can't see them, but the people who hand out these awards could. The awards come out in
May-August, so for a live season it is 0 for everyone until then. The table is kept by hand;
ballon_dor/match_players.py --awards links it to ids, and the SQL job reads the same file.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = ROOT / "reference" / "projected_vote_weights.csv"
BACKTEST = ROOT / "reference" / "projected_vote_backtest.csv"
VOLUME = "/Volumes/football/bronze/reference/projected_vote_weights.csv"

FEATURES = [
    "season_performance", "big_match", "decisive_moments", "team_honours", "fair_play",
    "goals", "assists", "ucl_ko_contrib", "ucl_goals", "won_ucl", "won_league", "ucl_stage",
    "is_attacker", "is_defender", "is_keeper", "club_prestige",
    "won_intl", "intl_stage", "intl_contrib",  # the season's World Cup / Euros / Copa America
    "won_individual_award",  # from reference/individual_awards_player_ids.csv, not gold.vote_features
]
TRAIN_SEASONS = [2021, 2022, 2023, 2024, 2025]  # awards 2022-2026
CALENDAR_AWARDS = [2016, 2017, 2018, 2019, 2021]  # test only; keyed -award_year in Data
CALENDAR_IDS = ROOT / "reference" / "ballon_dor_calendar_player_ids.csv"
BACKTEST_10 = ROOT / "reference" / "projected_vote_backtest_10.csv"
AWARD_IDS = ROOT / "reference" / "individual_awards_player_ids.csv"
AWARD_VOLUME = "/Volumes/football/bronze/reference/individual_awards_player_ids.csv"
NEGATIVES_FROM_MODEL_TOP = 100
ALPHAS = [0.3, 1, 3, 10, 30, 100, 300]


# --- pure numerics -------------------------------------------------------------------------

def standardise(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std == 0] = 1.0
    return mean, std


def ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    """Weights on standardised X, intercept = mean(y) (not penalised)."""
    mean, std = standardise(X)
    Z = (X - mean) / std
    b0 = float(y.mean())
    w = np.linalg.solve(Z.T @ Z + alpha * np.eye(Z.shape[1]), Z.T @ (y - b0))
    return w, b0, mean, std


def ridge_predict(X: np.ndarray, w: np.ndarray, b0: float, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    return b0 + ((X - mean) / std) @ w


def ranks(scores: np.ndarray) -> np.ndarray:
    """1 = highest score; ties share the best rank (like SQL rank())."""
    order = -scores
    return np.array([1 + int((order < o).sum()) for o in order])


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 3:
        return float("nan")
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


@dataclass
class SeasonResult:
    award_year: int
    winner: str
    winner_rank: int | None          # predicted rank of the real winner (None = not in pool)
    top5_in_top10: int
    top10_in_top20: int
    spearman_top10: float           # real rank vs predicted rank, real top 10 in the pool
    alpha: float | None = None


def evaluate(award_year: int, pool_names: list[str], pool_ids: np.ndarray, pred_rank: np.ndarray,
             truth: list[dict]) -> SeasonResult:
    """truth: real top 30 rows for this award with player_id (or None) and real_rank."""
    rank_of = dict(zip(pool_ids.tolist(), pred_rank.tolist()))
    winner = next(t for t in truth if t["real_rank"] == 1)
    got = [(t["real_rank"], rank_of.get(t["player_id"])) for t in truth]
    top10 = [(r, p) for r, p in got if r <= 10 and p is not None]
    return SeasonResult(
        award_year=award_year,
        winner=winner["player"],
        winner_rank=rank_of.get(winner["player_id"]),
        top5_in_top10=sum(1 for r, p in got if r <= 5 and p is not None and p <= 10),
        top10_in_top20=sum(1 for r, p in got if r <= 10 and p is not None and p <= 20),
        spearman_top10=spearman(np.array([r for r, _ in top10]), np.array([p for _, p in top10])),
    )


# --- data -----------------------------------------------------------------------------------

def query(sql: str) -> list[dict]:
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient(profile="football")
    wh = next(iter(w.warehouses.list())).id
    r = w.statement_execution.execute_statement(statement=sql, warehouse_id=wh, wait_timeout="50s")
    while r.status.state.value in ("PENDING", "RUNNING"):
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"query failed: {r.status.error}")
    cols = [c.name for c in r.manifest.schema.columns]
    rows = list(r.result.data_array or [])
    chunk = r.result
    while chunk.next_chunk_index is not None:
        chunk = w.statement_execution.get_statement_result_chunk_n(r.statement_id, chunk.next_chunk_index)
        rows += chunk.data_array or []
    return [dict(zip(cols, row)) for row in rows]


def award_winners() -> set[tuple[int, int]]:
    """(season, player_id) of every individual-award winner in the model pool."""
    with open(AWARD_IDS) as fh:
        return {(int(r["season"]), int(r["api_player_id"])) for r in csv.DictReader(fh) if r["api_player_id"]}


def feature_matrix(rows: list[dict], winners: set[tuple[int, int]]) -> np.ndarray:
    """gold.vote_features rows -> X in FEATURES order (the award input joined from the reference file)."""
    def value(r: dict, f: str) -> float:
        if f == "won_individual_award":
            return float((int(r["season"]), int(r["player_id"])) in winners)
        return float(r[f])
    return np.array([[value(r, f) for f in FEATURES] for r in rows])


@dataclass
class Data:
    features: dict[int, dict]   # season -> {"ids", "names", "model_rank", "X"}
    truth: dict[int, list[dict]]  # season -> real top 30 rows


def load() -> Data:
    seasons = ", ".join(str(s) for s in TRAIN_SEASONS)
    f_rows = query(f"SELECT * FROM football.gold.vote_features WHERE season IN ({seasons})")
    t_rows = query(f"SELECT season, real_rank, player, player_id, points_share FROM football.silver.ballon_dor_results WHERE season IN ({seasons})")
    winners = award_winners()
    features = {}
    for s in TRAIN_SEASONS:
        rows = [r for r in f_rows if int(r["season"]) == s]
        features[s] = {
            "ids": np.array([int(r["player_id"]) for r in rows]),
            "names": [r["player"] for r in rows],
            "model_rank": np.array([int(r["model_rank"]) for r in rows]),
            "X": feature_matrix(rows, winners),
        }
    truth = {s: [] for s in TRAIN_SEASONS}
    for r in t_rows:
        truth[int(r["season"])].append({
            "real_rank": int(r["real_rank"]), "player": r["player"],
            "player_id": int(r["player_id"]) if r["player_id"] else None,
            "share": float(r["points_share"]),
        })
    return Data(features, truth)


def training_rows(data: Data, seasons: list[int]) -> tuple[np.ndarray, np.ndarray]:
    Xs, ys = [], []
    for s in seasons:
        f = data.features[s]
        share = {t["player_id"]: t["share"] for t in data.truth[s] if t["player_id"] is not None}
        keep = np.array([pid in share or mr <= NEGATIVES_FROM_MODEL_TOP for pid, mr in zip(f["ids"], f["model_rank"])])
        Xs.append(f["X"][keep])
        ys.append(np.sqrt([share.get(pid, 0.0) for pid in f["ids"][keep]]))
    return np.vstack(Xs), np.concatenate(ys)


def pick_alpha(data: Data, seasons: list[int]) -> float:
    """Inner leave-one-season-out on training rows: lowest squared error."""
    best, best_err = ALPHAS[0], float("inf")
    for a in ALPHAS:
        err = 0.0
        for held in seasons:
            Xtr, ytr = training_rows(data, [s for s in seasons if s != held])
            Xte, yte = training_rows(data, [held])
            w, b0, m, sd = ridge_fit(Xtr, ytr, a)
            err += float(((ridge_predict(Xte, w, b0, m, sd) - yte) ** 2).sum())
        if err < best_err:
            best, best_err = a, err
    return best


def backtest(data: Data) -> tuple[list[SeasonResult], list[SeasonResult]]:
    projected, baseline = [], []
    for held in TRAIN_SEASONS:
        train = [s for s in TRAIN_SEASONS if s != held]
        alpha = pick_alpha(data, train)
        w, b0, m, sd = ridge_fit(*training_rows(data, train), alpha)
        f = data.features[held]
        res = evaluate(held + 1, f["names"], f["ids"], ranks(ridge_predict(f["X"], w, b0, m, sd)), data.truth[held])
        res.alpha = alpha
        projected.append(res)
        baseline.append(evaluate(held + 1, f["names"], f["ids"], f["model_rank"], data.truth[held]))
    return projected, baseline


def load_calendar(data: Data) -> None:
    """Add the calendar-year awards to data, keyed -award_year (see the module docstring)."""
    seasons = ", ".join(str(y - 1) for y in CALENDAR_AWARDS)
    years = ", ".join(str(y) for y in CALENDAR_AWARDS)
    rows = query(f"SELECT * FROM football.gold.vote_features WHERE season IN ({seasons})")
    cal = query(f"""SELECT year(kickoff_utc) AS yr, player_id, sum(coalesce(goals, 0)) AS goals, sum(coalesce(assists, 0)) AS assists
                    FROM football.gold.player_match WHERE NOT is_international AND NOT is_cup AND year(kickoff_utc) IN ({years})
                    GROUP BY ALL""")
    ga = {(int(r["yr"]), int(r["player_id"])): (float(r["goals"]), float(r["assists"])) for r in cal if r["player_id"]}
    gi, ai = FEATURES.index("goals"), FEATURES.index("assists")
    truth: dict[int, list[dict]] = {}
    with open(CALENDAR_IDS) as fh:
        for r in csv.DictReader(fh):
            truth.setdefault(int(r["award_year"]), []).append({
                "real_rank": int(r["rank"]), "player": r["player"],
                "player_id": int(r["api_player_id"]) if r["api_player_id"] else None, "share": float(r["points_share"]),
            })
    winners = award_winners()
    for y in CALENDAR_AWARDS:
        rs = [r for r in rows if int(r["season"]) == y - 1]
        X = feature_matrix(rs, winners)
        ids = np.array([int(r["player_id"]) for r in rs])
        for k, pid in enumerate(ids):
            X[k, gi], X[k, ai] = ga.get((y, int(pid)), (0.0, 0.0))
        data.features[-y] = {"ids": ids, "names": [r["player"] for r in rs],
                             "model_rank": np.array([int(r["model_rank"]) for r in rs]), "X": X}
        data.truth[-y] = truth[y]


def backtest_calendar(data: Data) -> tuple[list[SeasonResult], list[SeasonResult]]:
    """The calendar-year awards, scored by the model fitted on all five 2022-26 awards."""
    alpha = pick_alpha(data, TRAIN_SEASONS)
    w, b0, m, sd = ridge_fit(*training_rows(data, TRAIN_SEASONS), alpha)
    projected, baseline = [], []
    for y in CALENDAR_AWARDS:
        f = data.features[-y]
        r = evaluate(y, f["names"], f["ids"], ranks(ridge_predict(f["X"], w, b0, m, sd)), data.truth[-y])
        r.alpha = alpha
        projected.append(r)
        baseline.append(evaluate(y, f["names"], f["ids"], f["model_rank"], data.truth[-y]))
    return projected, baseline


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload", action="store_true", help="upload the weights and award ids to the Databricks reference volume")
    args = ap.parse_args()

    data = load()
    projected, baseline = backtest(data)
    load_calendar(data)
    cal_projected, cal_baseline = backtest_calendar(data)
    print(f"{'award':>5}  {'winner':22s} {'proj #':>6} {'model #':>7}  {'top5 in 10':>10}  {'top10 in 20':>11}  {'spearman10':>10}  alpha")
    for p, b in zip(cal_projected + projected, cal_baseline + baseline):
        print(f"{p.award_year:>5}  {p.winner:22s} {str(p.winner_rank):>6} {str(b.winner_rank):>7}  "
              f"{p.top5_in_top10:>4} vs {b.top5_in_top10:<3}  {p.top10_in_top20:>5} vs {b.top10_in_top20:<3}  "
              f"{p.spearman_top10:>4.2f} vs {b.spearman_top10:<4.2f}  {p.alpha:g}")

    def summary(rs):
        return (sum(r.winner_rank == 1 for r in rs), sum((r.winner_rank or 999) <= 3 for r in rs),
                sum(r.top5_in_top10 for r in rs), sum(r.top10_in_top20 for r in rs),
                float(np.nanmean([r.spearman_top10 for r in rs])))
    for scope, pr, bl in (("2022-26", projected, baseline),
                          ("2016-26", cal_projected + projected, cal_baseline + baseline)):
        n = len(pr)
        print(f"{scope} ({n} votes):")
        for label, rs in (("projected vote", pr), ("model ranking", bl)):
            w1, w3, t5, t10, sp = summary(rs)
            print(f"  {label:15s} winner #1: {w1}/{n}, winner top 3: {w3}/{n}, real top 5 in top 10: {t5}/{5 * n}, "
                  f"real top 10 in top 20: {t10}/{10 * n}, mean spearman (top 10): {sp:.2f}")

    with open(BACKTEST, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["award_year", "ranking", "winner", "winner_rank", "real_top5_in_top10", "real_top10_in_top20", "spearman_top10", "alpha"])
        for label, rs in (("projected_vote", projected), ("model_ranking", baseline)):
            for r in rs:
                wr.writerow([r.award_year, label, r.winner, r.winner_rank, r.top5_in_top10, r.top10_in_top20,
                             round(r.spearman_top10, 3), r.alpha if r.alpha is not None else ""])

    with open(BACKTEST_10, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["award_year", "ranking", "winner", "winner_rank", "real_top5_in_top10", "real_top10_in_top20", "spearman_top10", "tested"])
        for label, rs in (("projected_vote", cal_projected + projected), ("model_ranking", cal_baseline + baseline)):
            for r in rs:
                tested = "out of sample (fit on 2022-26)" if r.award_year < 2022 else "leave one award out"
                wr.writerow([r.award_year, label, r.winner, r.winner_rank, r.top5_in_top10, r.top10_in_top20,
                             round(r.spearman_top10, 3), tested])

    # final fit on every award
    alpha = pick_alpha(data, TRAIN_SEASONS)
    w, b0, m, sd = ridge_fit(*training_rows(data, TRAIN_SEASONS), alpha)
    trained_on = f"awards {TRAIN_SEASONS[0] + 1}-{TRAIN_SEASONS[-1] + 1}"
    fitted_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(WEIGHTS, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["feature", "mean", "std", "weight", "alpha", "trained_on", "fitted_at"])
        wr.writerow(["(intercept)", 0, 1, round(b0, 6), alpha, trained_on, fitted_at])
        for name, mu, s_, wt in zip(FEATURES, m, sd, w):
            wr.writerow([name, round(float(mu), 6), round(float(s_), 6), round(float(wt), 6), alpha, trained_on, fitted_at])
    print(f"\nweights (alpha={alpha:g}, per 1 std of the feature, in sqrt(points share)):")
    for name, wt in sorted(zip(FEATURES, w), key=lambda t: -abs(t[1])):
        print(f"  {name:20s} {wt:+.4f}")
    print(f"-> {WEIGHTS.relative_to(ROOT)}, {BACKTEST.relative_to(ROOT)}, {BACKTEST_10.relative_to(ROOT)}")

    if args.upload:
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient(profile="football")
        for local, remote in ((AWARD_IDS, AWARD_VOLUME), (WEIGHTS, VOLUME)):
            with open(local, "rb") as fh:
                w.files.upload(remote, fh, overwrite=True)
            print(f"uploaded -> {remote}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
