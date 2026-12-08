"""Generate neural voiceover clips and millisecond-synced SRT captions via edge-tts."""

from __future__ import annotations

import asyncio
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import edge_tts

DEFAULT_VOICE = "en-GB-RyanNeural"
DEFAULT_RATE = "+24%"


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
        "Real Madrid signed the best attackers on earth. So why did they lose control of big games? Look fifty yards behind them.",
    ),
    (
        "shift",
        "After Casemiro left in 2022, Ancelotti dropped Toni Kroos deeper. People thought his legs were gone. Instead, his La Liga passes per ninety climbed three straight years, peaking at 102.4 at age thirty-four.",
    ),
    (
        "madrid",
        "Across forty-five tracked Madrid games from 2014 to 2021, Kroos averaged 3.4 switches per ninety—nearly double Modric—with over a third of his passes coming from this left pocket. Modric created more threat near goal; Kroos controlled everything behind him.",
    ),
    (
        "euro",
        "Even in his final tournament at Euro 2024: eighty-seven open-play progressive passes and 90.4 percent accuracy under pressure.",
    ),
    (
        "outro",
        "Superstars win moments. Controllers win titles. Follow for Part Two—we use data to find who in Europe actually replaces him.",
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


def _group_word_boundaries(
    word_events: list[tuple[float, float, str]], max_words: int = 3
) -> list[CaptionCue]:
    """Group exact WordBoundary (start_s, end_s, word) events into snappy 2-3 word cues."""
    cues: list[CaptionCue] = []
    for i in range(0, len(word_events), max_words):
        chunk = word_events[i : i + max_words]
        if not chunk:
            continue
        start_s = chunk[0][0]
        end_s = chunk[-1][1]
        text = " ".join(w[2] for w in chunk)
        cues.append(CaptionCue(start_s=start_s, end_s=end_s, text=text))
    return cues


def _fallback_cues(text: str, duration_s: float) -> list[CaptionCue]:
    words = text.split()
    chunks = [" ".join(words[i : i + 3]) for i in range(0, len(words), 3)]
    total_chars = sum(len(c) for c in chunks) or 1
    cues: list[CaptionCue] = []
    cursor = 0.0
    for chunk in chunks:
        seg = duration_s * (len(chunk) / total_chars)
        cues.append(CaptionCue(start_s=cursor, end_s=cursor + seg, text=chunk))
        cursor += seg
    return cues


async def _synth_clip_with_boundaries(
    text: str, out_path: Path, voice: str, rate: str
) -> list[tuple[float, float, str]]:
    """Stream audio + exact WordBoundary timestamps from edge-tts."""
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    word_events: list[tuple[float, float, str]] = []
    with out_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                # edge-tts offsets and durations are in 100-nanosecond ticks (1e-7 s).
                start_s = float(chunk["offset"]) / 10_000_000.0
                dur_s = float(chunk["duration"]) / 10_000_000.0
                word_events.append((start_s, start_s + dur_s, str(chunk["text"])))
    return word_events


def generate_story_voiceover(
    ffmpeg_exe: str,
    work_dir: Path,
    script: list[tuple[str, str]] = STORY_1_SCRIPT,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    scene_pad_s: float = 0.14,
) -> tuple[list[SceneAudio], Path]:
    """Synthesize per-scene MP3s with millisecond-accurate WordBoundary captions."""
    work_dir.mkdir(parents=True, exist_ok=True)
    scenes: list[SceneAudio] = []
    padded_paths: list[Path] = []

    for idx, (scene_name, text) in enumerate(script):
        raw_mp3 = work_dir / f"{idx:02d}_{scene_name}_raw.mp3"
        padded_wav = work_dir / f"{idx:02d}_{scene_name}_padded.wav"
        word_events = asyncio.run(_synth_clip_with_boundaries(text, raw_mp3, voice=voice, rate=rate))
        speech_dur = _probe_audio_duration(ffmpeg_exe, raw_mp3)
        total_dur = speech_dur + scene_pad_s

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
        cues = (
            _group_word_boundaries(word_events, max_words=3)
            if word_events
            else _fallback_cues(text, speech_dur)
        )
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
