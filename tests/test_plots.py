from pathlib import Path

import pandas as pd
from PIL import Image

from football_analytics.plots import (
    plot_kroos_reel_vertical,
    plot_kroos_zone_from_events,
)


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


def test_plot_kroos_reel_vertical_is_1080x1920(tmp_path: Path) -> None:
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
        ]
    )
    out = tmp_path / "reel_test.png"
    saved = plot_kroos_reel_vertical(df, output_path=out)
    assert saved.exists()
    with Image.open(saved) as img:
        assert img.size == (1080, 1920)
