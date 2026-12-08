from pathlib import Path

import pandas as pd

from football_analytics.plots import plot_kroos_zone_from_events


def test_plot_kroos_zone_writes_png(tmp_path: Path) -> None:
    df = pd.DataFrame(
        [
            {
                "type": "Pass",
                "player": "Toni Kroos",
                "x": 50.0,
                "y": 20.0,
                "pass_end_x": 78.0,
                "pass_end_y": 70.0,
                "pass_outcome": None,
                "under_pressure": True,
            },
            {
                "type": "Pass",
                "player": "Toni Kroos",
                "x": 45.0,
                "y": 24.0,
                "pass_end_x": 68.0,
                "pass_end_y": 28.0,
                "pass_outcome": None,
                "under_pressure": False,
            },
        ]
    )
    out = tmp_path / "kroos_test.png"
    saved = plot_kroos_zone_from_events(df, output_path=out)
    assert saved.exists()
    assert saved.stat().st_size > 10_000
