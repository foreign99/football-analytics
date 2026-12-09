from pathlib import Path

from PIL import Image

from football_analytics.reel4 import (
    Reel4Data,
    display_name,
    render_reel4,
    render_reel4_cover,
)


def test_reel4_data_loads_verified_claims() -> None:
    data = Reel4Data.load()
    assert data.above_kroos == 1
    assert data.top[0]["passes_p90"] > data.kroos_p90 > data.top[1]["passes_p90"]


def test_display_names() -> None:
    assert display_name("Leandro PAREDES") == "PAREDES"
    assert display_name("RODRI") == "RODRI"
    assert display_name("Aleksandar PAVLOVIC") == "PAVLOVIĆ"


def test_render_reel4_and_cover(tmp_path: Path) -> None:
    saved = render_reel4(output_mp4=tmp_path / "reel4.mp4", fps=2, with_voiceover=False)
    assert saved.exists() and saved.stat().st_size > 10_000
    with Image.open(render_reel4_cover(output_path=tmp_path / "cover.png")) as img:
        assert img.size == (1080, 1920)
