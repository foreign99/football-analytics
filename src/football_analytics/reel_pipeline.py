"""Shared reel pipeline: voiceover + SRT, raw-frame H.264 encode, and voice/bed/subtitle mux."""

from __future__ import annotations

import math
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

from PIL import Image

from football_analytics.audio_fx import generate_sound_bed
from football_analytics.reel_video import FPS, HEIGHT, WIDTH, _resolve_ffmpeg
from football_analytics.voiceover import (
    DEFAULT_VOICE,
    CaptionCue,
    generate_story_voiceover,
    write_srt_file,
)

Scene = tuple[str, float, list[CaptionCue]]
# (scene_name, t_in_scene, scene_duration, scene_cues) -> finished frame
FrameFn = Callable[[str, float, float, list[CaptionCue]], Image.Image]

MIX_FILTER = "[1:a]volume=1.0[vo];[2:a]volume=0.30[bed];[vo][bed]amix=inputs=2:duration=first:dropout_transition=2[aout]"


def cue_start(cues: list[CaptionCue], first_word: str, nth: int = 0, default: float = 0.0) -> float:
    """Scene-relative start of the nth caption cue whose first word is first_word."""
    hits = [c.start_s for c in cues if c.text.split()[0].rstrip(":,?.") == first_word]
    return hits[nth] if len(hits) > nth else default


def _encode_cmd(ffmpeg: str, fps: int, out: Path) -> list[str]:
    return [
        ffmpeg, "-y", "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}", "-r", str(fps), "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "19",
        "-movflags", "+faststart", str(out),
    ]  # fmt: skip


def _iter_frames(scenes: list[Scene], frame_fn: FrameFn, fps: int) -> Iterator[Image.Image]:
    for name, dur, cues in scenes:
        for i in range(math.ceil(dur * fps)):
            yield frame_fn(name, i / fps, dur, cues)


def encode_frames(ffmpeg: str, frames: Iterator[Image.Image], out: Path, fps: int) -> Path:
    proc = subprocess.Popen(_encode_cmd(ffmpeg, fps, out), stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame in frames:
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg video encode failed: {stderr[-500:]}")
    finally:
        if proc.poll() is None:
            proc.kill()
    return out


def mux_voice_and_bed(
    ffmpeg: str, video: Path, voice: Path, srt: Path, scenes: list[Scene], out: Path, work_dir: Path
) -> Path:
    cuts = [sum(d for _, d, _ in scenes[: i + 1]) for i in range(len(scenes) - 1)]
    bed = generate_sound_bed(sum(d for _, d, _ in scenes), cuts, work_dir / "sound_bed.wav")
    cmd = [
        ffmpeg, "-y", "-i", str(video), "-i", str(voice), "-i", str(bed), "-i", str(srt),
        "-filter_complex", MIX_FILTER, "-map", "0:v", "-map", "[aout]", "-map", "3:s",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-c:s", "mov_text",
        "-metadata:s:s:0", "language=eng", "-shortest", "-movflags", "+faststart", str(out),
    ]  # fmt: skip
    mux = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if mux.returncode != 0:
        raise RuntimeError(f"ffmpeg mux failed: {mux.stderr[-500:]}")
    return out


def render_reel(
    output_mp4: Path,
    script: list[tuple[str, str]],
    frame_fn: FrameFn,
    silent_durations: dict[str, float],
    display_map: dict[str, str] | None = None,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = "+26%",
) -> Path:
    """Voice the script, draw every frame with frame_fn, and write MP4 + SRT side by side."""
    ffmpeg = _resolve_ffmpeg()
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    srt_path = output_mp4.with_suffix(".srt")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if not with_voiceover:
            scenes: list[Scene] = [(name, silent_durations[name], []) for name, _ in script]
            return encode_frames(ffmpeg, _iter_frames(scenes, frame_fn, fps), output_mp4, fps)

        scene_audios, voice_wav = generate_story_voiceover(
            ffmpeg_exe=ffmpeg, work_dir=work / "voice", script=script, voice=voice,
            rate=rate, scene_pad_s=0.14, display_map=display_map,
        )  # fmt: skip
        write_srt_file(scene_audios, srt_path)
        scenes = [(sa.scene, sa.duration_s, sa.cues) for sa in scene_audios]
        video = encode_frames(ffmpeg, _iter_frames(scenes, frame_fn, fps), work / "video_only.mp4", fps)
        return mux_voice_and_bed(ffmpeg, video, voice_wav, srt_path, scenes, output_mp4, work)
