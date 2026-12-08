from pathlib import Path

from PIL import Image

from football_analytics.reel_video import HEIGHT, WIDTH, render_kroos_vacuum_reel


def test_render_kroos_vacuum_reel_creates_mp4(tmp_path: Path) -> None:
    dummy_madrid = tmp_path / "madrid.png"
    dummy_euro = tmp_path / "euro.png"
    Image.new("RGB", (WIDTH, HEIGHT), (15, 20, 25)).save(dummy_madrid)
    Image.new("RGB", (WIDTH, HEIGHT), (15, 20, 25)).save(dummy_euro)

    out_mp4 = tmp_path / "test_reel.mp4"
    # Render at 2 fps in unit test for fast CI verification (<1s)
    saved = render_kroos_vacuum_reel(
        output_mp4=out_mp4,
        madrid_chart=dummy_madrid,
        euro_chart=dummy_euro,
        fps=2,
    )
    assert saved.exists()
    assert saved.stat().st_size > 10_000
