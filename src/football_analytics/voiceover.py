"""Generate neural voiceover clips and synced SRT captions for Instagram Reels."""

from __future__ import annotations

import asyncio
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import edge_tts

DEFAULT_VOICE = "en-GB-RyanNeural"
DEFAULT_RATE = "+4%"


@dataclass(frozen=True)
class CaptionCue:
    start_s: float
    end_s: float
    text: str


@dataclass(frozen=True)
class SceneAudio:
    scene: str
    audio_path: Path
    duration_s: float
    cues: list[CaptionCue]


STORY_1_SCRIPT: list[tuple[str, str]] = [
    (
        "hook",
        "Real Madrid signed the best attackers in the world. So why did they lose control of big games? The answer started fifty yards behind them.",
    ),
    (
        "shift",
        "When Casemiro left in 2022, Carlo Ancelotti dropped Toni Kroos deeper. Most fans thought his legs were gone. Instead, his passes per ninety went up three seasons in a row, peaking at 102.4 at age thirty-four.",
    ),
    (
        "madrid",
        "Across forty-five verified Real Madrid matches, Kroos completed 147 open-play switches over thirty-five meters. That is more than Luka Modric and Casemiro combined, with over a third of all his passes coming from this left half-space pocket.",
    ),
    (
        "euro",
        "Even in his final tournament at Euro 2024, he delivered eighty-seven open-play progressive passes and 90.4 percent accuracy under pressure.",
    ),
    (
        "outro",
        "Superstars create chaos. Toni Kroos was the thermostat. Follow for Part Two, where we find who in Europe can actually replace him.",
    ),
]


def _probe_audio_duration(ffmpeg_exe: str, audio_path: Path) -> float:
    """Measure exact MP3 duration in seconds using ffmpeg stderr output."""
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        raise RuntimeError(f"Could not parse duration for {audio_path}")
    hrs, mins, secs = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return hrs * 3600.0 + mins * 60.0 + secs


def _chunk_text_for_captions(text: str, max_words: int = 6) -> list[str]:
    words = text.split()
    return [
        " ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)
    ]


def _build_scene_cues(text: str, duration_s: float, offset_s: float = 0.0) -> list[CaptionCue]:
    chunks = _chunk_text_for_captions(text, max_words=6)
    total_chars = sum(len(c) for c in chunks) or 1
    cues: list[CaptionCue] = []
    cursor = offset_s
    for chunk in chunks:
        seg = duration_s * (len(chunk) / total_chars)
        cues.append(CaptionCue(start_s=cursor, end_s=cursor + seg, text=chunk))
        cursor += seg
    return cues


async def _synth_clip(text: str, out_path: Path, voice: str, rate: str) -> None:
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
    await communicate.save(str(out_path))


def generate_story_voiceover(
    ffmpeg_exe: str,
    work_dir: Path,
    script: list[tuple[str, str]] = STORY_1_SCRIPT,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    scene_pad_s: float = 0.45,
) -> tuple[list[SceneAudio], Path]:
    """Synthesize per-scene MP3s, build synced cues, and concatenate into one audio track."""
    work_dir.mkdir(parents=True, exist_ok=True)
    scenes: list[SceneAudio] = []
    padded_paths: list[Path] = []

    for idx, (scene_name, text) in enumerate(script):
        raw_mp3 = work_dir / f"{idx:02d}_{scene_name}_raw.mp3"
        padded_wav = work_dir / f"{idx:02d}_{scene_name}_padded.wav"
        asyncio.run(_synth_clip(text, raw_mp3, voice=voice, rate=rate))
        speech_dur = _probe_audio_duration(ffmpeg_exe, raw_mp3)
        total_dur = speech_dur + scene_pad_s

        # Add clean trailing silence so scene transitions breathe naturally.
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(raw_mp3),
                "-af",
                f"apad=pad_dur={scene_pad_s:.3f}",
                "-t",
                f"{total_dur:.3f}",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(padded_wav),
            ],
            capture_output=True,
            check=True,
        )
        cues = _build_scene_cues(text, speech_dur, offset_s=0.0)
        scenes.append(
            SceneAudio(
                scene=scene_name,
                audio_path=padded_wav,
                duration_s=total_dur,
                cues=cues,
            )
        )
        padded_paths.append(padded_wav)

    concat_list = work_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in padded_paths) + "\n",
        encoding="utf-8",
    )
    full_audio = work_dir / "full_voiceover.wav"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(full_audio),
        ],
        capture_output=True,
        check=True,
    )
    return scenes, full_audio


def _format_srt_timestamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1_000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def write_srt_file(scenes: list[SceneAudio], srt_path: Path) -> Path:
    """Export an SRT subtitle file aligned to the concatenated scene durations."""
    lines: list[str] = []
    idx = 1
    timeline_offset = 0.0
    for scene in scenes:
        for cue in scene.cues:
            start = _format_srt_timestamp(timeline_offset + cue.start_s)
            end = _format_srt_timestamp(timeline_offset + cue.end_s)
            lines.append(f"{idx}\n{start} --> {end}\n{cue.text}\n")
            idx += 1
        timeline_offset += scene.duration_s

    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path
