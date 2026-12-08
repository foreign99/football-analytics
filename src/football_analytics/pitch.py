"""Pitch coordinate transforms and bounds normalization."""

from __future__ import annotations

import math

STATSBOMB_LENGTH = 120.0
STATSBOMB_WIDTH = 80.0
METERS_LENGTH = 105.0
METERS_WIDTH = 68.0
GOAL_WIDTH_METERS = 7.32


def statsbomb_to_meters(x: float, y: float) -> tuple[float, float]:
    """Convert StatsBomb (120x80) coordinates to standard meters (105x68)."""
    if not (0.0 <= x <= STATSBOMB_LENGTH and 0.0 <= y <= STATSBOMB_WIDTH):
        raise ValueError(f"StatsBomb coordinates out of bounds: ({x}, {y})")
    return (x / STATSBOMB_LENGTH) * METERS_LENGTH, (y / STATSBOMB_WIDTH) * METERS_WIDTH


def shot_distance_and_angle_meters(x_m: float, y_m: float) -> tuple[float, float]:
    """Return (distance_m, visible_goal_angle_rad) attacking toward x = 105m."""
    if not (0.0 <= x_m <= METERS_LENGTH and 0.0 <= y_m <= METERS_WIDTH):
        raise ValueError(f"Meter coordinates out of bounds: ({x_m}, {y_m})")

    dx = METERS_LENGTH - x_m
    goal_center_y = METERS_WIDTH / 2.0
    dy = y_m - goal_center_y
    distance = math.hypot(dx, dy)

    left_post_y = goal_center_y - GOAL_WIDTH_METERS / 2.0
    right_post_y = goal_center_y + GOAL_WIDTH_METERS / 2.0

    angle = abs(
        math.atan2(right_post_y - y_m, dx) - math.atan2(left_post_y - y_m, dx)
    )
    return distance, angle
