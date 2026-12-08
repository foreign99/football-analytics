"""Deterministic buildup, progression, and tempo-control metrics (The Kroos Vacuum)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from football_analytics.pitch import METERS_LENGTH, METERS_WIDTH, statsbomb_to_meters
from football_analytics.verify import VerificationResult, check_probability_bounds

PROGRESSIVE_DISTANCE_THRESHOLD_M = 10.0
SWITCH_LATERAL_THRESHOLD_M = 35.0
SET_PIECE_PASS_TYPES = frozenset({"Corner", "Free Kick", "Goal Kick", "Kick Off", "Throw-in"})


def is_open_play_pass(pass_type: object) -> bool:
    """True when pass_type is not a set-piece restart."""
    return pass_type not in SET_PIECE_PASS_TYPES


@dataclass(frozen=True)
class MidfieldBuildupProfile:
    player: str
    passes_attempted: int
    passes_completed: int
    completion_rate: float
    progressive_passes: int
    switches_of_play: int
    under_pressure_passes: int
    under_pressure_completion_rate: float
    left_half_space_pass_share: float
    mean_pass_length_m: float
    std_pass_length_m: float
    verification: VerificationResult


def is_progressive_pass(start_x: float, start_y: float, end_x: float, end_y: float) -> bool:
    """True if a pass moves the ball at least 10m closer to the center of the opponent's goal."""
    sx, sy = statsbomb_to_meters(start_x, start_y)
    ex, ey = statsbomb_to_meters(end_x, end_y)
    goal_y = METERS_WIDTH / 2.0
    start_dist = math.hypot(METERS_LENGTH - sx, sy - goal_y)
    end_dist = math.hypot(METERS_LENGTH - ex, ey - goal_y)
    return (start_dist - end_dist) >= PROGRESSIVE_DISTANCE_THRESHOLD_M


def is_switch_of_play(start_x: float, start_y: float, end_x: float, end_y: float) -> bool:
    """True if a pass spans at least 35m laterally across pitch width."""
    _, sy = statsbomb_to_meters(start_x, start_y)
    _, ey = statsbomb_to_meters(end_x, end_y)
    return abs(ey - sy) >= SWITCH_LATERAL_THRESHOLD_M


def is_in_kroos_zone(x: float, y: float) -> bool:
    """StatsBomb coords for the left half-space / buildup pocket (x: 30-80, y: 12-34)."""
    return 30.0 <= x <= 80.0 and 12.0 <= y <= 34.0


def compute_midfield_buildup_profile(
    events: pd.DataFrame, player_name: str
) -> MidfieldBuildupProfile:
    """Compute verified buildup & tempo-control metrics for a player from StatsBomb events."""
    passes = events[
        (events["type"] == "Pass")
        & (events["player"] == player_name)
        & events["x"].notna()
        & events["y"].notna()
        & events["pass_end_x"].notna()
        & events["pass_end_y"].notna()
    ].copy()

    attempted = len(passes)
    if attempted == 0:
        raise ValueError(f"No valid passes found for player: {player_name}")

    completed_mask = passes["pass_outcome"].isna()
    completed = int(completed_mask.sum())
    completion_rate = completed / attempted

    completed_passes = passes[completed_mask]
    if "pass_type" in completed_passes.columns:
        open_play_completed = completed_passes[
            completed_passes["pass_type"].map(is_open_play_pass)
        ]
    else:
        open_play_completed = completed_passes

    progressive = sum(
        is_progressive_pass(r.x, r.y, r.pass_end_x, r.pass_end_y)
        for r in open_play_completed.itertuples(index=False)
    )
    switches = sum(
        is_switch_of_play(r.x, r.y, r.pass_end_x, r.pass_end_y)
        for r in open_play_completed.itertuples(index=False)
    )

    under_pressure = passes[passes["under_pressure"] == True]
    up_attempted = len(under_pressure)
    up_completed = int(under_pressure["pass_outcome"].isna().sum()) if up_attempted else 0
    up_rate = (up_completed / up_attempted) if up_attempted else 0.0

    kroos_zone_count = sum(
        is_in_kroos_zone(r.x, r.y) for r in passes.itertuples(index=False)
    )
    left_half_space_share = kroos_zone_count / attempted

    lengths_m = [
        math.hypot(
            statsbomb_to_meters(r.pass_end_x, r.pass_end_y)[0]
            - statsbomb_to_meters(r.x, r.y)[0],
            statsbomb_to_meters(r.pass_end_x, r.pass_end_y)[1]
            - statsbomb_to_meters(r.x, r.y)[1],
        )
        for r in passes.itertuples(index=False)
    ]
    mean_len = float(pd.Series(lengths_m).mean())
    std_len = float(pd.Series(lengths_m).std(ddof=0))

    verification = check_probability_bounds(
        [completion_rate, up_rate, left_half_space_share],
        name="buildup_rates",
    )

    return MidfieldBuildupProfile(
        player=player_name,
        passes_attempted=attempted,
        passes_completed=completed,
        completion_rate=completion_rate,
        progressive_passes=progressive,
        switches_of_play=switches,
        under_pressure_passes=up_attempted,
        under_pressure_completion_rate=up_rate,
        left_half_space_pass_share=left_half_space_share,
        mean_pass_length_m=mean_len,
        std_pass_length_m=std_len,
        verification=verification,
    )
