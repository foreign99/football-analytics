"""Procedural royalty-free ambient pulse bed & subtle transition SFX for Reels."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100


def generate_sound_bed(
    duration_s: float,
    transition_times_s: list[float],
    output_wav: Path,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Create a subtle dark broadcast pulse bed with soft transition whooshes."""
    n_samples = max(1, int(duration_s * sample_rate))
    t = np.arange(n_samples, dtype=np.float32) / float(sample_rate)

    # Subtle 108 BPM sub-bass pulse (55 Hz A1 + warm 110 Hz harmonic)
    beat_hz = 108.0 / 60.0
    beat_phase = (t * beat_hz) % 1.0
    env = np.exp(-beat_phase * 5.5) * 0.22 + 0.04
    bed = (
        np.sin(2.0 * np.pi * 55.0 * t) * 0.65 + np.sin(2.0 * np.pi * 110.0 * t) * 0.35
    ) * env

    # Subtle soft whoosh + crisp tick at each scene transition
    rng = np.random.default_rng(42)
    for ts in transition_times_s:
        start_idx = int(max(0.0, ts - 0.10) * sample_rate)
        dur_samples = int(0.22 * sample_rate)
        end_idx = min(n_samples, start_idx + dur_samples)
        length = end_idx - start_idx
        if length <= 10:
            continue
        local_t = np.linspace(0.0, 1.0, length, dtype=np.float32)
        window = np.sin(np.pi * local_t) ** 2
        # Filtered noise whoosh + soft 880 Hz chime tick
        noise = rng.standard_normal(length).astype(np.float32)
        kernel = np.ones(18, dtype=np.float32) / 18.0
        smooth_noise = np.convolve(noise, kernel, mode="same")
        tick = np.sin(2.0 * np.pi * 880.0 * local_t * 0.22) * np.exp(-local_t * 14.0)
        bed[start_idx:end_idx] += (smooth_noise * 0.35 + tick * 0.14) * window

    # Smooth fade-in and fade-out
    fade_n = min(int(0.4 * sample_rate), n_samples // 4)
    if fade_n > 0:
        bed[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        bed[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    # Keep overall level quiet so narration sits cleanly on top
    peak = float(np.max(np.abs(bed))) or 1.0
    bed = (bed / peak) * 0.14
    pcm = np.clip(bed * 32767.0, -32768, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())
    return output_wav
