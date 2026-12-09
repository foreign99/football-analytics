from pathlib import Path

from PIL import Image

from football_analytics.reel3 import (
    MADRID_PLAYER,
    CountdownBeats,
    Reel3Data,
    display_name,
    render_reel3,
    render_reel3_cover,
)
from football_analytics.voiceover import CaptionCue


def test_reel3_data_loads_verified_claims() -> None:
    data = Reel3Data.load()
    assert data.pool_size == len(data.ranking)
    assert [r["rank"] for r in data.top(3)] == [1, 2, 3]
    assert data.row(MADRID_PLAYER)["rank"] == 5


def test_countdown_beats_follow_number_cues() -> None:
    cues = [CaptionCue(0.1, 0.5, "Number three:"), CaptionCue(2.0, 2.4, "Number two:"), CaptionCue(5.0, 5.4, "Number one:")]
    assert CountdownBeats.from_cues(cues, 9.0).reveal_s == (0.1, 2.0, 5.0)


def test_display_names_fall_back_to_surname() -> None:
    assert display_name("Rodrigo Hernández Cascante") == "RODRI"
    assert display_name("Declan Rice") == "RICE"


def test_render_reel3_and_cover(tmp_path: Path) -> None:
    saved = render_reel3(output_mp4=tmp_path / "reel3.mp4", fps=2, with_voiceover=False)
    assert saved.exists()
    assert saved.stat().st_size > 10_000

    cov = render_reel3_cover(output_path=tmp_path / "cover.png")
    with Image.open(cov) as img:
        assert img.size == (1080, 1920)
