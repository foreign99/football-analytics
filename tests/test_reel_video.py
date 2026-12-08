from pathlib import Path

from PIL import Image

from football_analytics.reel_video import HEIGHT, WIDTH, render_kroos_vacuum_reel
from football_analytics.voiceover import CaptionCue, SceneAudio, write_srt_file


def test_render_kroos_vacuum_reel_creates_mp4(tmp_path: Path) -> None:
    dummy_madrid = tmp_path / "madrid.png"
    dummy_euro = tmp_path / "euro.png"
    Image.new("RGB", (WIDTH, HEIGHT), (15, 20, 25)).save(dummy_madrid)
    Image.new("RGB", (WIDTH, HEIGHT), (15, 20, 25)).save(dummy_euro)

    out_mp4 = tmp_path / "test_reel.mp4"
    saved = render_kroos_vacuum_reel(
        output_mp4=out_mp4,
        madrid_chart=dummy_madrid,
        euro_chart=dummy_euro,
        fps=2,
        with_voiceover=False,
    )
    assert saved.exists()
    assert saved.stat().st_size > 10_000


def test_write_srt_file_formats_timestamps(tmp_path: Path) -> None:
    scenes = [
        SceneAudio(
            scene="hook",
            audio_path=tmp_path / "hook.wav",
            duration_s=3.5,
            cues=[CaptionCue(start_s=0.0, end_s=3.0, text="Real Madrid signed the best attackers.")],
        ),
        SceneAudio(
            scene="outro",
            audio_path=tmp_path / "outro.wav",
            duration_s=2.0,
            cues=[CaptionCue(start_s=0.0, end_s=1.8, text="Kroos was the thermostat.")],
        ),
    ]
    srt = write_srt_file(scenes, tmp_path / "test.srt")
    content = srt.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:03,000" in content
    assert "00:00:03,500 --> 00:00:05,300" in content
    assert "Kroos was the thermostat." in content
