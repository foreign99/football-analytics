from pathlib import Path

from PIL import Image

from football_analytics.reel_v6 import (
    ICONIC_SWITCHES,
    project_3d_pitch,
    render_reel_v6,
    render_v6_cover,
)


def test_3d_pitch_projection_narrows_with_depth() -> None:
    left_bot, y_bot = project_3d_pitch(0.0, 0.0)
    right_bot, _ = project_3d_pitch(0.0, 80.0)
    left_top, y_top = project_3d_pitch(120.0, 0.0)
    right_top, _ = project_3d_pitch(120.0, 80.0)
    assert y_top < y_bot
    assert (right_top - left_top) < (right_bot - left_bot)


def test_render_reel_v6_and_cover(tmp_path: Path) -> None:
    assert len(ICONIC_SWITCHES) == 3
    out_mp4 = tmp_path / "reel_v6.mp4"
    saved = render_reel_v6(
        output_mp4=out_mp4,
        madrid_db=tmp_path / "missing.duckdb",
        fps=2,
        with_voiceover=False,
    )
    assert saved.exists()
    assert saved.stat().st_size > 10_000

    cov = render_v6_cover(output_path=tmp_path / "cover.png")
    assert cov.exists()
    with Image.open(cov) as img:
        assert img.size == (1080, 1920)
