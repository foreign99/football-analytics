"""Markov-chain Expected Threat (xT) grid with strict mathematical verification."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from football_analytics.kroos_metrics import is_open_play_pass
from football_analytics.pitch import STATSBOMB_LENGTH, STATSBOMB_WIDTH
from football_analytics.verify import (
    VerificationResult,
    check_markov_rows,
    check_probability_bounds,
)

DEFAULT_NX = 12
DEFAULT_NY = 8


@dataclass(frozen=True)
class XTModel:
    nx: int
    ny: int
    grid: np.ndarray  # shape (ny, nx)
    iterations: int
    max_delta: float
    verification: VerificationResult


def coord_to_bin(x: float, y: float, nx: int = DEFAULT_NX, ny: int = DEFAULT_NY) -> tuple[int, int]:
    """Map StatsBomb (x, y) to zero-indexed (row, col) grid bin."""
    col = min(max(int((x / STATSBOMB_LENGTH) * nx), 0), nx - 1)
    row = min(max(int((y / STATSBOMB_WIDTH) * ny), 0), ny - 1)
    return row, col


def fit_xt_grid(
    events: pd.DataFrame,
    nx: int = DEFAULT_NX,
    ny: int = DEFAULT_NY,
    max_iter: int = 100,
    tol: float = 1e-6,
    smoothing: float = 1.0,
) -> XTModel:
    """Fit a Markov-chain Expected Threat (xT) grid including turnover absorption."""
    n_cells = nx * ny
    shots_count = np.zeros(n_cells, dtype=float)
    goals_count = np.zeros(n_cells, dtype=float)
    moves_attempted = np.zeros(n_cells, dtype=float)
    # Column n_cells is the absorbing "possession lost" state (value = 0).
    transitions = np.zeros((n_cells, n_cells + 1), dtype=float)

    valid_shots = events[(events["type"] == "Shot") & events["x"].notna() & events["y"].notna()]
    for r in valid_shots.itertuples(index=False):
        row, col = coord_to_bin(float(r.x), float(r.y), nx, ny)
        idx = row * nx + col
        shots_count[idx] += 1.0
        if getattr(r, "shot_outcome", None) == "Goal":
            goals_count[idx] += 1.0

    valid_passes = events[
        (events["type"] == "Pass")
        & events["x"].notna()
        & events["y"].notna()
        & events["pass_end_x"].notna()
        & events["pass_end_y"].notna()
    ]
    if "pass_type" in valid_passes.columns:
        valid_passes = valid_passes[valid_passes["pass_type"].map(is_open_play_pass)]

    for r in valid_passes.itertuples(index=False):
        s_row, s_col = coord_to_bin(float(r.x), float(r.y), nx, ny)
        s_idx = s_row * nx + s_col
        moves_attempted[s_idx] += 1.0
        if pd.isna(r.pass_outcome):
            e_row, e_col = coord_to_bin(float(r.pass_end_x), float(r.pass_end_y), nx, ny)
            transitions[s_idx, e_row * nx + e_col] += 1.0
        else:
            transitions[s_idx, n_cells] += 1.0

    total_actions = shots_count + moves_attempted
    p_shot = np.divide(
        shots_count, total_actions, out=np.zeros_like(shots_count), where=total_actions > 0
    )
    p_move = np.where(total_actions > 0, 1.0 - p_shot, 0.0)
    p_goal = (goals_count + 0.05 * smoothing) / (shots_count + smoothing)

    # Row-stochastic transition matrix over (n_cells + 1) states (last col = turnover).
    row_sums = transitions.sum(axis=1, keepdims=True)
    fallback = np.zeros((n_cells, n_cells + 1), dtype=float)
    fallback[:, n_cells] = 1.0
    t_mat = np.divide(transitions, row_sums, out=fallback, where=row_sums > 0)
    t_pitch = t_mat[:, :n_cells]

    xt = np.zeros(n_cells, dtype=float)
    max_delta = 0.0
    iterations = 0
    for it in range(1, max_iter + 1):
        new_xt = p_shot * p_goal + p_move * (t_pitch @ xt)
        max_delta = float(np.max(np.abs(new_xt - xt)))
        xt = new_xt
        iterations = it
        if max_delta < tol:
            break

    grid = xt.reshape((ny, nx))

    errors: list[str] = []
    warnings: list[str] = []

    markov_check = check_markov_rows(t_mat.tolist())
    errors.extend(markov_check.errors)

    prob_check = check_probability_bounds(xt.tolist(), name="xT")
    errors.extend(prob_check.errors)

    attacking_third_mean = float(grid[:, (2 * nx) // 3 :].mean())
    defensive_third_mean = float(grid[:, : nx // 3].mean())
    if attacking_third_mean <= defensive_third_mean:
        errors.append(
            f"Spatial monotonicity violated: attacking_third={attacking_third_mean:.4f} <= defensive_third={defensive_third_mean:.4f}"
        )

    if max_delta >= tol:
        warnings.append(f"xT did not converge below {tol}; final max_delta={max_delta:.6f}")

    return XTModel(
        nx=nx,
        ny=ny,
        grid=grid,
        iterations=iterations,
        max_delta=max_delta,
        verification=VerificationResult(passed=not errors, errors=errors, warnings=warnings),
    )


def score_player_open_play_xt(events: pd.DataFrame, model: XTModel, player_name: str) -> float:
    """Return total open-play passing delta-xT for a player."""
    passes = events[
        (events["type"] == "Pass")
        & (events["player"] == player_name)
        & events["pass_outcome"].isna()
        & events["x"].notna()
        & events["y"].notna()
        & events["pass_end_x"].notna()
        & events["pass_end_y"].notna()
    ]
    if "pass_type" in passes.columns:
        passes = passes[passes["pass_type"].map(is_open_play_pass)]

    total_dxt = 0.0
    for r in passes.itertuples(index=False):
        s_row, s_col = coord_to_bin(float(r.x), float(r.y), model.nx, model.ny)
        e_row, e_col = coord_to_bin(float(r.pass_end_x), float(r.pass_end_y), model.nx, model.ny)
        total_dxt += float(model.grid[e_row, e_col] - model.grid[s_row, s_col])
    return total_dxt
