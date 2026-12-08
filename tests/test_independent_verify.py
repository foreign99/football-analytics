import duckdb
import pandas as pd

from football_analytics.independent_verify import (
    verify_duckdb_vs_python_passes,
    verify_match_goals_reconciliation,
)
from football_analytics.xt import fit_xt_grid, score_player_open_play_xt


def test_xt_grid_satisfies_invariants() -> None:
    df = pd.DataFrame(
        [
            {"type": "Pass", "player": "Toni Kroos", "pass_outcome": None, "pass_type": None, "x": 40.0, "y": 25.0, "pass_end_x": 95.0, "pass_end_y": 40.0, "shot_outcome": None},
            {"type": "Pass", "player": "Toni Kroos", "pass_outcome": "Incomplete", "pass_type": None, "x": 40.0, "y": 25.0, "pass_end_x": 85.0, "pass_end_y": 40.0, "shot_outcome": None},
            {"type": "Pass", "player": "Toni Kroos", "pass_outcome": None, "pass_type": None, "x": 95.0, "y": 40.0, "pass_end_x": 110.0, "pass_end_y": 40.0, "shot_outcome": None},
            {"type": "Shot", "player": "Forward", "pass_outcome": None, "pass_type": None, "x": 110.0, "y": 40.0, "pass_end_x": None, "pass_end_y": None, "shot_outcome": "Goal"},
            {"type": "Shot", "player": "Forward", "pass_outcome": None, "pass_type": None, "x": 110.0, "y": 40.0, "pass_end_x": None, "pass_end_y": None, "shot_outcome": "Saved"},
        ]
    )
    model = fit_xt_grid(df)
    assert model.verification.passed
    assert score_player_open_play_xt(df, model, "Toni Kroos") > 0.0


def test_independent_sql_vs_python_and_score_reconciliation() -> None:
    con = duckdb.connect(":memory:")
    matches = pd.DataFrame(
        [{"match_id": 1, "match_date": "2024-06-14", "home_team": "Germany", "away_team": "Scotland", "home_score": 1, "away_score": 0}]
    )
    events = pd.DataFrame(
        [
            {"match_id": 1, "period": 1, "team": "Germany", "player": "Toni Kroos", "type": "Pass", "pass_outcome": None, "pass_type": None, "under_pressure": True, "x": 50.0, "y": 20.0, "pass_end_x": 80.0, "pass_end_y": 70.0, "shot_outcome": None},
            {"match_id": 1, "period": 1, "team": "Germany", "player": "Forward", "type": "Shot", "pass_outcome": None, "pass_type": None, "under_pressure": False, "x": 110.0, "y": 40.0, "pass_end_x": None, "pass_end_y": None, "shot_outcome": "Goal"},
        ]
    )
    con.register("matches", matches)
    con.register("events", events)

    score_check = verify_match_goals_reconciliation(con)
    assert score_check.passed

    sql_check = verify_duckdb_vs_python_passes(con, "Toni Kroos")
    assert sql_check.passed
    assert sql_check.details["attempted"] == 1
    assert sql_check.details["completed"] == 1
