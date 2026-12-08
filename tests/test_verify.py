import math

import pytest

from football_analytics.pitch import (
    METERS_LENGTH,
    METERS_WIDTH,
    shot_distance_and_angle_meters,
    statsbomb_to_meters,
)
from football_analytics.verify import (
    check_markov_rows,
    check_match_reconciliation,
    check_probability_bounds,
    check_sample_size,
)


def test_statsbomb_center_maps_to_meter_center() -> None:
    x_m, y_m = statsbomb_to_meters(60.0, 40.0)
    assert math.isclose(x_m, METERS_LENGTH / 2.0)
    assert math.isclose(y_m, METERS_WIDTH / 2.0)


def test_statsbomb_out_of_bounds_raises() -> None:
    with pytest.raises(ValueError):
        statsbomb_to_meters(125.0, 40.0)


def test_penalty_spot_distance_and_angle() -> None:
    dist, angle = shot_distance_and_angle_meters(METERS_LENGTH - 11.0, METERS_WIDTH / 2.0)
    assert math.isclose(dist, 11.0, rel_tol=1e-6)
    assert 0.60 < angle < 0.66


def test_probability_bounds_guardrail() -> None:
    assert check_probability_bounds([0.0, 0.25, 1.0]).passed
    bad = check_probability_bounds([0.1, 1.05])
    assert not bad.passed
    assert len(bad.errors) == 1


def test_markov_rows_guardrail() -> None:
    assert check_markov_rows([[0.2, 0.8], [0.5, 0.5]]).passed
    assert not check_markov_rows([[0.2, 0.7]]).passed


def test_match_reconciliation_guardrail() -> None:
    assert check_match_reconciliation(2, 1, 2, 1).passed
    assert not check_match_reconciliation(2, 0, 2, 1).passed


def test_sample_size_warning() -> None:
    res = check_sample_size(270.0)
    assert res.passed
    assert len(res.warnings) == 1
