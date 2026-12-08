"""Generate a 9:16 (1080x1920, 30fps) animated Instagram Reel MP4 for Story #1."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from football_analytics.voiceover import (
    DEFAULT_RATE,
    DEFAULT_VOICE,
    STORY_1_SCRIPT,
    CaptionCue,
    generate_story_voiceover,
    write_srt_file,
)

WIDTH = 1080
HEIGHT = 1920
FPS = 30

BG = (15, 20, 25)
CARD_BG = (22, 29, 36)
TEXT_PRIMARY = (247, 250, 252)
TEXT_SECONDARY = (160, 174, 192)
ACCENT_GOLD = (246, 201, 69)
ACCENT_CYAN = (56, 189, 248)
BAR_MUTED = (74, 85, 104)

ROOT = Path(__file__).resolve().parents[2]
REELS_DIR = ROOT / "reels" / "01-the-kroos-vacuum"
MADRID_IMG = REELS_DIR / "kroos_real_madrid_reel_9x16.png"
EURO_IMG = REELS_DIR / "kroos_zone_euro2024_reel_9x16.png"
DEFAULT_MP4 = REELS_DIR / "01_the_kroos_vacuum_reel.mp4"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _blend(c1: tuple[int, int, int], c2: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    a = max(0.0, min(1.0, alpha))
    return (
        int(c1[0] + (c2[0] - c1[0]) * a),
        int(c1[1] + (c2[1] - c1[1]) * a),
        int(c1[2] + (c2[2] - c1[2]) * a),
    )


def _draw_centered(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    color: tuple[int, int, int],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    draw.text(((WIDTH - text_w) // 2, y), text, font=font, fill=color)


def _render_hook_frame(
    t: float, fonts: dict[str, ImageFont.FreeTypeFont], channel_name: str = ""
) -> Image.Image:
    """Scene 1: Fast pattern-interrupt hook (no placeholder branding)."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    if channel_name:
        a_badge = _ease_out_cubic(t / 0.35)
        _draw_centered(
            draw, channel_name.upper(), 390, fonts["tag"], _blend(BG, ACCENT_CYAN, a_badge)
        )

    bar_w = int(200 * _ease_out_cubic(t / 0.45))
    if bar_w > 0:
        draw.rectangle(
            [(WIDTH - bar_w) // 2, 465, (WIDTH + bar_w) // 2, 471],
            fill=ACCENT_GOLD,
        )

    lines = [
        ("REAL MADRID SIGNED", 545, 0.15, TEXT_PRIMARY),
        ("THE BEST ATTACKERS", 650, 0.38, TEXT_PRIMARY),
        ("ON EARTH.", 755, 0.60, TEXT_PRIMARY),
    ]
    for text, y_target, start, col in lines:
        p = _ease_out_cubic((t - start) / 0.35)
        if p > 0:
            y = int(y_target + (1.0 - p) * 28)
            _draw_centered(draw, text, y, fonts["h1"], _blend(BG, col, p))

    # Clean, border-light punchline card
    p_slam = _ease_out_cubic((t - 1.25) / 0.38)
    if p_slam > 0:
        y_box = int(950 + (1.0 - p_slam) * 32)
        draw.rounded_rectangle(
            [100, y_box, WIDTH - 100, y_box + 230],
            radius=24,
            fill=_blend(BG, CARD_BG, p_slam),
            outline=_blend(BG, ACCENT_GOLD, p_slam * 0.55),
            width=2,
        )
        _draw_centered(
            draw, "SO WHY DID THEY", y_box + 36, fonts["h2"], _blend(BG, ACCENT_GOLD, p_slam)
        )
        _draw_centered(
            draw, "LOSE CONTROL?", y_box + 112, fonts["h1_sm"], _blend(BG, TEXT_PRIMARY, p_slam)
        )

    p_sub = _ease_out_cubic((t - 1.95) / 0.4)
    if p_sub > 0:
        _draw_centered(
            draw,
            "Look 50 yards behind them.",
            1270,
            fonts["body"],
            _blend(BG, TEXT_SECONDARY, p_sub),
        )

    return img


def _render_shift_frame(t: float, fonts: dict[str, ImageFont.FreeTypeFont]) -> Image.Image:
    """Scene 2 (4.0-10.0s): Post-Casemiro deeper shift animated bar chart."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    a_head = _ease_out_cubic(t / 0.45)
    _draw_centered(
        draw, "AFTER CASEMIRO LEFT (2022)", 260, fonts["tag"], _blend(BG, ACCENT_GOLD, a_head)
    )
    _draw_centered(
        draw, "KROOS DROPPED DEEPER", 330, fonts["h2"], _blend(BG, TEXT_PRIMARY, a_head)
    )
    _draw_centered(
        draw,
        "La Liga Passes Attempted per 90 (FBref / Opta)",
        420,
        fonts["body_sm"],
        _blend(BG, TEXT_SECONDARY, a_head),
    )

    seasons = [
        ("2021-22", "With Casemiro (KCM)", 93.1, "95.1% comp", BAR_MUTED, 0.4),
        ("2022-23", "Post-Casemiro #6", 98.9, "94.4% comp", ACCENT_CYAN, 1.1),
        ("2023-24", "Age 34 · Liga + UCL", 102.4, "94.7% comp", ACCENT_GOLD, 1.8),
    ]

    bar_left = 110
    bar_max_w = 860
    base_y = 580
    row_gap = 260

    for idx, (yr, role, val, acc, color, delay) in enumerate(seasons):
        y = base_y + idx * row_gap
        p = _ease_out_cubic((t - delay) / 0.85)
        if p <= 0:
            continue

        draw.text((bar_left, y), f"{yr}   ·   {role}", font=fonts["body"], fill=_blend(BG, TEXT_PRIMARY, p))
        cur_val = val * p
        bar_w = int(((cur_val - 60.0) / 48.0) * bar_max_w)
        bar_w = max(80, min(bar_max_w, bar_w))

        # Background track
        draw.rounded_rectangle(
            [bar_left, y + 60, bar_left + bar_max_w, y + 148],
            radius=18,
            fill=CARD_BG,
        )
        # Filled animated bar
        draw.rounded_rectangle(
            [bar_left, y + 60, bar_left + bar_w, y + 148],
            radius=18,
            fill=color,
        )
        label_col = BG if color == ACCENT_GOLD else TEXT_PRIMARY
        draw.text((bar_left + 28, y + 78), f"{cur_val:.1f} / 90", font=fonts["h3"], fill=label_col)
        draw.text((bar_left + bar_max_w - 220, y + 162), acc, font=fonts["body_sm"], fill=TEXT_SECONDARY)

    p_punch = _ease_out_cubic((t - 3.3) / 0.5)
    if p_punch > 0:
        _draw_centered(
            draw,
            "Older. Deeper. MORE volume every season.",
            1470,
            fonts["body_bold"],
            _blend(BG, ACCENT_GOLD, p_punch),
        )

    return img


def _render_chart_spotlight(
    base_img: Image.Image,
    t: float,
    duration: float,
    callout_top: str,
    callout_sub: str,
    fonts: dict[str, ImageFont.FreeTypeFont],
) -> Image.Image:
    """Smooth subtle Ken Burns zoom on a 1080x1920 verified chart + floating callout pill."""
    # Gentle zoom from 1.00 to 1.045
    zoom = 1.0 + 0.045 * (t / max(duration, 0.01))
    new_w = int(WIDTH * zoom)
    new_h = int(HEIGHT * zoom)
    resized = base_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - WIDTH) // 2
    top = (new_h - HEIGHT) // 2
    frame = resized.crop((left, top, left + WIDTH, top + HEIGHT))

    # Fade in slightly on entry
    fade = min(1.0, t / 0.35)
    if fade < 1.0:
        bg_layer = Image.new("RGB", (WIDTH, HEIGHT), BG)
        frame = Image.blend(bg_layer, frame, fade)

    # Subtle floating verified callout pill (thin border, clean spacing)
    p_pill = _ease_out_cubic((t - 0.35) / 0.35)
    if p_pill > 0:
        draw = ImageDraw.Draw(frame, "RGBA")
        y_pill = int(340 + (1.0 - p_pill) * 18)
        draw.rounded_rectangle(
            [95, y_pill, WIDTH - 95, y_pill + 112],
            radius=18,
            fill=(15, 20, 25, 225),
            outline=(246, 201, 69, 140),
            width=1,
        )
        _draw_centered(draw, callout_top, y_pill + 14, fonts["h3"], ACCENT_GOLD)
        _draw_centered(draw, callout_sub, y_pill + 66, fonts["body_sm"], TEXT_PRIMARY)

    return frame


def _render_outro_frame(
    t: float, fonts: dict[str, ImageFont.FreeTypeFont], channel_name: str = ""
) -> Image.Image:
    """Scene 5: Thermostat punchline + Part 2 CTA."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)

    p1 = _ease_out_cubic(t / 0.35)
    if p1 > 0:
        _draw_centered(
            draw, "SUPERSTARS CREATE", 540, fonts["h1_sm"], _blend(BG, TEXT_PRIMARY, p1)
        )
        _draw_centered(draw, "CHAOS.", 635, fonts["h1"], _blend(BG, ACCENT_CYAN, p1))

    p2 = _ease_out_cubic((t - 0.65) / 0.35)
    if p2 > 0:
        _draw_centered(
            draw, "KROOS WAS THE", 840, fonts["h1_sm"], _blend(BG, TEXT_PRIMARY, p2)
        )
        _draw_centered(draw, "THERMOSTAT.", 935, fonts["h1"], _blend(BG, ACCENT_GOLD, p2))

    p3 = _ease_out_cubic((t - 1.35) / 0.4)
    if p3 > 0:
        draw.rounded_rectangle(
            [110, 1180, WIDTH - 110, 1360],
            radius=20,
            fill=_blend(BG, CARD_BG, p3),
            outline=_blend(BG, ACCENT_CYAN, p3 * 0.55),
            width=1,
        )
        _draw_centered(
            draw, "PART 2 NEXT", 1210, fonts["tag"], _blend(BG, ACCENT_CYAN, p3)
        )
        _draw_centered(
            draw,
            "Who in Europe actually replaces him?",
            1272,
            fonts["body_bold"],
            _blend(BG, TEXT_PRIMARY, p3),
        )

    if channel_name:
        _draw_centered(draw, channel_name, 1690, fonts["footer"], TEXT_SECONDARY)
    return img


def _resolve_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except ImportError as exc:
        raise RuntimeError(
            "ffmpeg not found. Install ffmpeg or `pip install imageio-ffmpeg`."
        ) from exc


def _draw_caption_overlay(
    img: Image.Image,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    y_center: int = 1510,
) -> Image.Image:
    """Burn in a crisp, high-contrast Instagram Reel caption pill."""
    if not text:
        return img

    draw = ImageDraw.Draw(img, "RGBA")
    # Wrap cleanly if line is wider than 900px
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= 880 or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    line_heights: list[int] = []
    line_widths: list[int] = []
    for ln in lines:
        b = draw.textbbox((0, 0), ln, font=font)
        line_widths.append(b[2] - b[0])
        line_heights.append(b[3] - b[1])

    pad_x, pad_y, gap = 28, 14, 10
    box_w = max(line_widths) + pad_x * 2
    box_h = sum(line_heights) + gap * (len(lines) - 1) + pad_y * 2
    left = (WIDTH - box_w) // 2
    top = y_center - box_h // 2

    # Modern borderless translucent dark pill + crisp text shadow (zero thick border)
    draw.rounded_rectangle(
        [left, top, left + box_w, top + box_h],
        radius=16,
        fill=(10, 14, 18, 175),
    )

    cur_y = top + pad_y
    for ln, lw, lh in zip(lines, line_widths, line_heights, strict=True):
        x_txt = (WIDTH - lw) // 2
        draw.text((x_txt + 2, cur_y + 2), ln, font=font, fill=(0, 0, 0, 190))
        draw.text((x_txt, cur_y), ln, font=font, fill=TEXT_PRIMARY)
        cur_y += lh + gap

    return img


def _active_caption(cues: list[CaptionCue], t: float) -> str:
    for cue in cues:
        if cue.start_s <= t <= cue.end_s:
            return cue.text
    return ""


def render_kroos_vacuum_reel(
    output_mp4: Path = DEFAULT_MP4,
    madrid_chart: Path = MADRID_IMG,
    euro_chart: Path = EURO_IMG,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
) -> Path:
    """Render the 1080x1920 9:16 Instagram Reel MP4 with synced voiceover + captions."""
    ffmpeg = _resolve_ffmpeg()
    madrid_img = Image.open(madrid_chart).convert("RGB").resize((WIDTH, HEIGHT))
    euro_img = Image.open(euro_chart).convert("RGB").resize((WIDTH, HEIGHT))

    fonts = {
        "h1": _load_font(84, bold=True),
        "h1_sm": _load_font(68, bold=True),
        "h2": _load_font(56, bold=True),
        "h3": _load_font(44, bold=True),
        "tag": _load_font(34, bold=True),
        "body_bold": _load_font(40, bold=True),
        "body": _load_font(38, bold=False),
        "body_sm": _load_font(30, bold=False),
        "caption": _load_font(36, bold=True),
        "footer": _load_font(26, bold=False),
    }

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    srt_path = output_mp4.with_suffix(".srt")

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        audio_path: Path | None = None

        if with_voiceover:
            scene_audios, audio_path = generate_story_voiceover(
                ffmpeg_exe=ffmpeg,
                work_dir=tmp_dir / "voice",
                script=STORY_1_SCRIPT,
                voice=voice,
                rate=rate,
            )
            write_srt_file(scene_audios, srt_path)
            scenes: list[tuple[str, float, list[CaptionCue]]] = [
                (sa.scene, sa.duration_s, sa.cues) for sa in scene_audios
            ]
        else:
            scenes = [
                ("hook", 4.0, []),
                ("shift", 6.0, []),
                ("madrid", 6.5, []),
                ("euro", 4.5, []),
                ("outro", 4.0, []),
            ]

        video_only_mp4 = tmp_dir / "video_only.mp4" if audio_path else output_mp4
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{WIDTH}x{HEIGHT}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-movflags",
            "+faststart",
            str(video_only_mp4),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for scene_name, dur, cues in scenes:
                n_frames = math.ceil(dur * fps)
                for i in range(n_frames):
                    t = i / fps
                    if scene_name == "hook":
                        frame = _render_hook_frame(t, fonts)
                        cap_y = 1520
                    elif scene_name == "shift":
                        frame = _render_shift_frame(t, fonts)
                        cap_y = 1660
                    elif scene_name == "madrid":
                        frame = _render_chart_spotlight(
                            madrid_img,
                            t,
                            dur,
                            "147 SWITCHES > 35m (45 MATCHES)",
                            "More than Modric (72) + Casemiro (73) combined",
                            fonts,
                        )
                        cap_y = 1430
                    elif scene_name == "euro":
                        frame = _render_chart_spotlight(
                            euro_img,
                            t,
                            dur,
                            "90.4% ACCURACY UNDER PRESSURE",
                            "87 open-play progressive passes in 5 Euro 2024 games",
                            fonts,
                        )
                        cap_y = 1430
                    else:
                        frame = _render_outro_frame(t, fonts)
                        cap_y = 1525

                    caption_text = _active_caption(cues, t)
                    if caption_text:
                        frame = _draw_caption_overlay(
                            frame, caption_text, fonts["caption"], y_center=cap_y
                        )
                    proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"ffmpeg video encode failed (code {ret}): {stderr[-500:]}")
        finally:
            if proc.poll() is None:
                proc.kill()

        if audio_path is not None:
            mux_cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(video_only_mp4),
                "-i",
                str(audio_path),
                "-i",
                str(srt_path),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-c:s",
                "mov_text",
                "-metadata:s:s:0",
                "language=eng",
                "-shortest",
                "-movflags",
                "+faststart",
                str(output_mp4),
            ]
            mux = subprocess.run(mux_cmd, capture_output=True, text=True, check=False)
            if mux.returncode != 0:
                raise RuntimeError(f"ffmpeg mux failed: {mux.stderr[-500:]}")

    return output_mp4


if __name__ == "__main__":
    out = render_kroos_vacuum_reel()
    print(f"Saved 9:16 Instagram Reel MP4 to {out}")
