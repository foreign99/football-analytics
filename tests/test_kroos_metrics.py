import pandas as pd

from football_analytics.kroos_metrics import (
    compute_midfield_buildup_profile,
    is_in_kroos_zone,
    is_progressive_pass,
    is_switch_of_play,
)


def test_progressive_pass_detection() -> None:
    assert is_progressive_pass(50.0, 40.0, 70.0, 40.0)
    assert not is_progressive_pass(50.0, 40.0, 45.0, 40.0)


def test_switch_of_play_detection() -> None:
    # From y=10 to y=70 on 80-yard width is 60/80 * 68 = 51m lateral switch
    assert is_switch_of_play(55.0, 10.0, 65.0, 70.0)
    assert not is_switch_of_play(55.0, 30.0, 65.0, 45.0)


def test_kroos_zone_detection() -> None:
    assert is_in_kroos_zone(55.0, 22.0)
    assert not is_in_kroos_zone(55.0, 65.0)


def test_compute_midfield_buildup_profile() -> None:
    df = pd.DataFrame(
        [
            {
                "type": "Pass",
                "player": "Toni Kroos",
                "x": 50.0,
                "y": 20.0,
                "pass_end_x": 75.0,
                "pass_end_y": 70.0,
                "pass_outcome": None,
                "under_pressure": True,
            },
            {
                "type": "Pass",
                "player": "Toni Kroos",
                "x": 55.0,
                "y": 25.0,
                "pass_end_x": 50.0,
                "pass_end_y": 30.0,
                "pass_outcome": "Incomplete",
                "under_pressure": False,
            },
        ]
    )
    profile = compute_midfield_buildup_profile(df, "Toni Kroos")
    assert profile.passes_attempted == 2
    assert profile.passes_completed == 1
    assert profile.progressive_passes == 1
    assert profile.switches_of_play == 1
    assert profile.under_pressure_passes == 1
    assert profile.under_pressure_completion_rate == 1.0
    assert profile.left_half_space_pass_share == 1.0
    assert profile.verification.passed
