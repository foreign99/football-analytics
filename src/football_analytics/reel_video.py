"""Live-animated 9:16 (1080x1920, 30fps) broadcast motion-graphics Reel generator."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import duckdb
from PIL import Image, ImageDraw, ImageFont

from football_analytics.kroos_metrics import (
    is_open_play_pass,
    is_progressive_pass,
    is_switch_of_play,
)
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

# Deep broadcast obsidian + high-contrast electric palette
BG = (10, 14, 18)
PITCH_BG = (14, 21, 28)
PITCH_LINE = (42, 58, 74)
CARD_BG = (18, 26, 35)
TEXT_PRIMARY = (248, 250, 252)
TEXT_MUTED = (148, 163, 184)
ACCENT_GOLD = (250, 204, 21)
ACCENT_CYAN = (34, 211, 238)
ACCENT_RED = (248, 113, 113)
BAR_MUTED = (51, 65, 85)

ROOT = Path(__file__).resolve().parents[2]
FONTS_DIR = ROOT / "assets" / "fonts"
MADRID_DB = ROOT / "data" / "processed" / "kroos_real_madrid.duckdb"
EURO_DB = ROOT / "data" / "processed" / "euro2024_germany.duckdb"
REELS_DIR = ROOT / "reels" / "01-the-kroos-vacuum"
DEFAULT_MP4 = REELS_DIR / "01_the_kroos_vacuum_reel.mp4"

HIGHLIGHT_KEYWORDS = frozenset(
    {
        "kroos",
        "147",
        "102.4",
        "90.4",
        "90.4%",
        "87",
        "eighty-seven",
        "thermostat.",
        "thermostat",
        "chaos.",
        "chaos",
        "control",
        "deeper.",
        "casemiro",
        "modric",
        "madrid",
    }
)


def _load_font(filename: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    local = FONTS_DIR / filename
    if local.exists():
        return ImageFont.truetype(str(local), size)
    fallbacks = [
        "C:/Windows/Fonts/bahnschrift.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in fallbacks:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _load_fonts() -> dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    return {
        "hero": _load_font("BarlowCondensed-ExtraBold.ttf", 132),
        "h1": _load_font("BarlowCondensed-ExtraBold.ttf", 96),
        "h2": _load_font("BarlowCondensed-ExtraBold.ttf", 72),
        "h3": _load_font("BarlowCondensed-Bold.ttf", 52),
        "kpi": _load_font("BarlowCondensed-ExtraBold.ttf", 118),
        "kpi_sm": _load_font("BarlowCondensed-ExtraBold.ttf", 76),
        "label": _load_font("BarlowCondensed-Bold.ttf", 34),
        "sub": _load_font("SpaceGrotesk-Bold.ttf", 34),
        "body": _load_font("SpaceGrotesk-Bold.ttf", 28),
        "caption": _load_font("BarlowCondensed-ExtraBold.ttf", 62),
        "footer": _load_font("SpaceGrotesk-Bold.ttf", 24),
    }


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _blend(
    c1: tuple[int, int, int], c2: tuple[int, int, int], alpha: float
) -> tuple[int, int, int]:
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
    shadow: bool = False,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    x = (WIDTH - w) // 2
    if shadow:
        draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=color)


def _sb_to_vertical_px(
    sb_x: float, sb_y: float, box: tuple[int, int, int, int]
) -> tuple[float, float]:
    """Map StatsBomb (0..120 length, 0..80 width) to vertical pitch pixels (attacking UP)."""
    x0, y0, x1, y1 = box
    px = x0 + (sb_y / 80.0) * (x1 - x0)
    py = y1 - (sb_x / 120.0) * (y1 - y0)
    return px, py


def _draw_vector_pitch(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    highlight_kroos_zone: bool = True,
    zone_pulse: float = 0.0,
) -> None:
    """Draw a razor-sharp minimal 2D vertical tactical pitch."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0

    # Pitch base + subtle vertical grass stripes
    draw.rounded_rectangle([x0, y0, x1, y1], radius=16, fill=PITCH_BG, outline=PITCH_LINE, width=2)
    stripe_h = h // 10
    for i in range(0, 10, 2):
        sy0 = y0 + i * stripe_h
        sy1 = min(y1, sy0 + stripe_h)
        draw.rectangle([x0 + 2, sy0, x1 - 2, sy1], fill=(17, 25, 34))

    # Halfway line + center circle
    mid_y = (y0 + y1) // 2
    mid_x = (x0 + x1) // 2
    draw.line([(x0, mid_y), (x1, mid_y)], fill=PITCH_LINE, width=2)
    r_center = int(w * 0.13)
    draw.ellipse(
        [mid_x - r_center, mid_y - r_center, mid_x + r_center, mid_y + r_center],
        outline=PITCH_LINE,
        width=2,
    )

    # Top & bottom penalty boxes
    pb_w = int(w * 0.55)
    pb_h = int(h * 0.15)
    draw.rectangle([mid_x - pb_w // 2, y0, mid_x + pb_w // 2, y0 + pb_h], outline=PITCH_LINE, width=2)
    draw.rectangle([mid_x - pb_w // 2, y1 - pb_h, mid_x + pb_w // 2, y1], outline=PITCH_LINE, width=2)

    # Highlighted Left Half-Space ("Kroos Zone": sb_x 30..80, sb_y 12..34)
    if highlight_kroos_zone:
        zx0, zy1 = _sb_to_vertical_px(30.0, 12.0, box)
        zx1, zy0 = _sb_to_vertical_px(80.0, 34.0, box)
        alpha_fill = int(28 + 18 * (0.5 + 0.5 * math.sin(zone_pulse)))
        draw.rounded_rectangle(
            [zx0, zy0, zx1, zy1],
            radius=12,
            fill=(34, 211, 238, alpha_fill),
            outline=(34, 211, 238, 175),
            width=2,
        )


def _draw_animated_pass(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    progress: float,
    color: tuple[int, int, int],
    width: int = 5,
    glow: bool = True,
) -> None:
    """Draw a laser-sharp animated pass trajectory from p0 toward p1."""
    if progress <= 0.0:
        return
    p = _ease_out_cubic(min(1.0, progress))
    cx = p0[0] + (p1[0] - p0[0]) * p
    cy = p0[1] + (p1[1] - p0[1]) * p

    if glow:
        draw.line([p0, (cx, cy)], fill=(*color, 60), width=width + 8)
    draw.line([p0, (cx, cy)], fill=(*color, 235), width=width)

    # Glowing moving comet head + arrowhead when near completion
    r_head = 7 if progress < 1.0 else 5
    draw.ellipse([cx - r_head, cy - r_head, cx + r_head, cy + r_head], fill=(*TEXT_PRIMARY, 240))
    if p > 0.35:
        angle = math.atan2(cy - p0[1], cx - p0[0])
        head_len = 16
        a1 = angle + math.pi * 0.82
        a2 = angle - math.pi * 0.82
        draw.polygon(
            [
                (cx, cy),
                (cx + head_len * math.cos(a1), cy + head_len * math.sin(a1)),
                (cx + head_len * math.cos(a2), cy + head_len * math.sin(a2)),
            ],
            fill=(*color, 245),
        )


def _extract_passes(
    db_path: Path, player_name: str = "Toni Kroos"
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float, float, float]]]:
    """Load real open-play progressive passes & signature switches from DuckDB."""
    if not db_path.exists():
        # Deterministic fallback trajectories for offline unit tests.
        switches = [
            (48.0, 22.0, 74.0, 70.0),
            (55.0, 18.0, 82.0, 72.0),
            (42.0, 25.0, 68.0, 74.0),
            (60.0, 20.0, 88.0, 68.0),
        ]
        progs = [
            (45.0, 22.0, 72.0, 32.0),
            (52.0, 20.0, 80.0, 28.0),
            (58.0, 26.0, 88.0, 40.0),
            (40.0, 24.0, 68.0, 18.0),
        ]
        return progs, switches

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        df = con.execute(
            """
            SELECT x, y, pass_end_x, pass_end_y, pass_type
            FROM events
            WHERE type = 'Pass'
              AND player = ?
              AND pass_outcome IS NULL
              AND x IS NOT NULL AND y IS NOT NULL
              AND pass_end_x IS NOT NULL AND pass_end_y IS NOT NULL
            """,
            [player_name],
        ).df()
    finally:
        con.close()

    df = df[df["pass_type"].map(is_open_play_pass)]
    progs: list[tuple[float, float, float, float]] = []
    switches: list[tuple[float, float, float, float]] = []
    for r in df.itertuples(index=False):
        seg = (float(r.x), float(r.y), float(r.pass_end_x), float(r.pass_end_y))
        if is_switch_of_play(*seg):
            switches.append(seg)
        elif is_progressive_pass(*seg):
            progs.append(seg)

    # Sort switches by lateral distance descending and take top 14 cleanest lasers.
    switches.sort(key=lambda s: abs(s[3] - s[1]), reverse=True)
    progs.sort(key=lambda s: s[2] - s[0], reverse=True)
    return progs[:24], switches[:14]


def _render_hook_frame(
    t: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    bg_switches: list[tuple[float, float, float, float]],
    channel_name: str = "",
) -> Image.Image:
    """Scene 1: Instant motion from Frame 0 — live background pitch lasers + bold headline slam."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    # Full-height atmospheric tactical pitch drifting subtly upward
    drift = int(t * 14)
    pitch_box = (90, 220 - drift, WIDTH - 90, HEIGHT - 280 - drift)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=t * 4.0)

    # Fire 5 live golden pass arcs across the background right from t = 0.0s!
    for i, seg in enumerate(bg_switches[:5]):
        p0 = _sb_to_vertical_px(seg[0], seg[1], pitch_box)
        p1 = _sb_to_vertical_px(seg[2], seg[3], pitch_box)
        prog = (t - i * 0.35) / 0.75
        _draw_animated_pass(draw, p0, p1, prog, ACCENT_GOLD, width=4, glow=True)

    # Dark vignette overlay so broadcast headline pops cleanly
    draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(10, 14, 18, 155))

    if channel_name:
        _draw_centered(draw, channel_name.upper(), 280, fonts["label"], ACCENT_CYAN)

    # Kinetic oversized broadcast headline
    lines = [
        ("REAL MADRID", 470, 0.0, TEXT_PRIMARY),
        ("SIGNED SUPERSTARS.", 600, 0.25, TEXT_PRIMARY),
    ]
    for text, y_target, start, col in lines:
        p = _ease_out_cubic((t - start) / 0.28)
        if p > 0:
            y = int(y_target + (1.0 - p) * 45)
            _draw_centered(draw, text, y, fonts["hero"], _blend(BG, col, p), shadow=True)

    # Slam cut: LOST CONTROL?
    p_slam = _ease_out_cubic((t - 1.1) / 0.30)
    if p_slam > 0:
        # Expanding gold shockwave ring behind headline
        r_wave = int(60 + 260 * p_slam)
        alpha_wave = int(140 * (1.0 - p_slam))
        draw.ellipse(
            [WIDTH // 2 - r_wave, 920 - r_wave, WIDTH // 2 + r_wave, 920 + r_wave],
            outline=(*ACCENT_GOLD, alpha_wave),
            width=4,
        )
        _draw_centered(draw, "SO WHY DID THEY", 800, fonts["h2"], ACCENT_CYAN, shadow=True)
        _draw_centered(draw, "LOSE CONTROL?", 895, fonts["hero"], ACCENT_GOLD, shadow=True)

    p_sub = _ease_out_cubic((t - 2.0) / 0.3)
    if p_sub > 0:
        _draw_centered(
            draw, "LOOK 50 YARDS BEHIND THEM.", 1105, fonts["sub"], _blend(BG, TEXT_PRIMARY, p_sub)
        )

    return img.convert("RGB")


def _render_shift_frame(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
) -> Image.Image:
    """Scene 2: Live tactical board — Kroos physically drops deeper as passes/90 climb."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_centered(draw, "THE POST-CASEMIRO SHIFT", 170, fonts["h2"], TEXT_PRIMARY, shadow=True)
    _draw_centered(draw, "DEEPER POSITION  ·  HIGHER VOLUME", 252, fonts["label"], ACCENT_GOLD)

    # Top half: Live animated tactical pitch
    pitch_box = (110, 325, WIDTH - 110, 1085)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=t * 4.5)

    # Casemiro (#14) fades out in red between t=0.4s and t=1.6s
    cas_alpha = int(230 * (1.0 - _ease_out_cubic((t - 0.3) / 1.2)))
    if cas_alpha > 10:
        cx, cy = _sb_to_vertical_px(50.0, 40.0, pitch_box)
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=(*ACCENT_RED, cas_alpha))
        draw.text((cx - 14, cy - 16), "14", font=fonts["body"], fill=(*BG, cas_alpha))

    # Kroos (#8) physically glides from advanced left #8 (x=72, y=28) deeper into the Left Pocket (x=48, y=21)
    move_p = _ease_in_out((t - 0.8) / 1.8)
    kx_sb = 72.0 + (48.0 - 72.0) * move_p
    ky_sb = 28.0 + (21.0 - 28.0) * move_p
    kx, ky = _sb_to_vertical_px(kx_sb, ky_sb, pitch_box)

    # Trail showing his deeper drop
    if move_p > 0.05:
        start_px = _sb_to_vertical_px(72.0, 28.0, pitch_box)
        draw.line([start_px, (kx, ky)], fill=(*ACCENT_GOLD, 150), width=5)

    # Once deeper, Kroos fires live passing lanes forward!
    if t > 2.2:
        lanes = [(86.0, 14.0), (88.0, 42.0), (80.0, 72.0)]
        for idx, (tx, ty) in enumerate(lanes):
            target_px = _sb_to_vertical_px(tx, ty, pitch_box)
            _draw_animated_pass(
                draw, (kx, ky), target_px, (t - 2.2 - idx * 0.45) / 0.7, ACCENT_CYAN, width=4
            )

    # Pulsing radar ring around Kroos (#8)
    pulse_r = 34 + int(24 * ((t * 1.4) % 1.0))
    pulse_a = int(180 * (1.0 - ((t * 1.4) % 1.0)))
    draw.ellipse(
        [kx - pulse_r, ky - pulse_r, kx + pulse_r, ky + pulse_r],
        outline=(*ACCENT_GOLD, pulse_a),
        width=3,
    )
    draw.ellipse([kx - 30, ky - 30, kx + 30, ky + 30], fill=(*ACCENT_GOLD, 255))
    draw.text((kx - 10, ky - 18), "8", font=fonts["sub"], fill=(*BG, 255))

    # Bottom half: Fast, crisp 3-season bar race (La Liga passes/90)
    rows = [
        ("2021-22", 93.1, BAR_MUTED, 1.0),
        ("2022-23", 98.9, ACCENT_CYAN, 2.2),
        ("2023-24", 102.4, ACCENT_GOLD, 3.4),
    ]
    bar_x = 120
    bar_w_max = 840
    for idx, (yr, val, col, delay) in enumerate(rows):
        ry = 1135 + idx * 108
        p = _ease_out_cubic((t - delay) / 0.75)
        draw.text((bar_x, ry), yr, font=fonts["label"], fill=TEXT_MUTED)
        cur_val = val * max(0.0, p)
        fill_w = int(((cur_val - 65.0) / 42.0) * (bar_w_max - 150)) if p > 0 else 0
        fill_w = max(0, min(bar_w_max - 150, fill_w))
        draw.rounded_rectangle(
            [bar_x + 140, ry + 4, bar_x + bar_w_max, ry + 54], radius=10, fill=CARD_BG
        )
        if fill_w > 12:
            draw.rounded_rectangle(
                [bar_x + 140, ry + 4, bar_x + 140 + fill_w, ry + 54], radius=10, fill=col
            )
            num_col = BG if col == ACCENT_GOLD else TEXT_PRIMARY
            draw.text((bar_x + 160, ry + 8), f"{cur_val:.1f} / 90", font=fonts["sub"], fill=num_col)

    return img.convert("RGB")


def _render_live_passes_scene(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    title: str,
    subtitle: str,
    passes: list[tuple[float, float, float, float]],
    pass_color: tuple[int, int, int],
    kpi_left: tuple[float, str, str],
    kpi_right: tuple[str, str],
) -> Image.Image:
    """Scenes 3 & 4: Real DuckDB passes firing live across a sharp 2D vector pitch."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_centered(draw, title, 165, fonts["h1"], TEXT_PRIMARY, shadow=True)
    _draw_centered(draw, subtitle, 268, fonts["label"], pass_color)

    pitch_box = (110, 330, WIDTH - 110, 1270)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=t * 4.0)

    # Fire real DuckDB passes sequentially across the scene!
    n_p = max(1, len(passes))
    stagger = min(0.32, (dur * 0.68) / n_p)
    for i, seg in enumerate(passes):
        p0 = _sb_to_vertical_px(seg[0], seg[1], pitch_box)
        p1 = _sb_to_vertical_px(seg[2], seg[3], pitch_box)
        prog = (t - 0.15 - i * stagger) / 0.55
        _draw_animated_pass(draw, p0, p1, prog, pass_color, width=5, glow=True)

    # Live ticking KPI strip below the pitch
    target_num, left_fmt, left_label = kpi_left
    tick_p = _ease_out_cubic(t / min(2.2, dur * 0.6))
    cur_num = target_num * tick_p
    left_val_str = left_fmt.format(cur_num)

    # Left hero KPI
    b_l = draw.textbbox((0, 0), left_val_str, font=fonts["kpi"])
    draw.text((290 - (b_l[2] - b_l[0]) // 2, 1300), left_val_str, font=fonts["kpi"], fill=pass_color)
    b_ll = draw.textbbox((0, 0), left_label, font=fonts["label"])
    draw.text((290 - (b_ll[2] - b_ll[0]) // 2, 1435), left_label, font=fonts["label"], fill=TEXT_MUTED)

    # Right hero KPI
    right_val, right_label = kpi_right
    b_r = draw.textbbox((0, 0), right_val, font=fonts["kpi"])
    draw.text((790 - (b_r[2] - b_r[0]) // 2, 1300), right_val, font=fonts["kpi"], fill=TEXT_PRIMARY)
    b_rl = draw.textbbox((0, 0), right_label, font=fonts["label"])
    draw.text((790 - (b_rl[2] - b_rl[0]) // 2, 1435), right_label, font=fonts["label"], fill=TEXT_MUTED)

    return img.convert("RGB")


def _render_outro_frame(
    t: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    channel_name: str = "",
) -> Image.Image:
    """Scene 5: Animated CHAOS (scatter) vs THERMOSTAT (calm gold sine wave) punchline."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    # Top kinetic CHAOS visual
    p1 = _ease_out_cubic(t / 0.30)
    if p1 > 0:
        # Jittering cyan chaos lines
        for i in range(6):
            angle = t * 5.0 + i * 1.1
            x0 = 540 + int(math.cos(angle) * 260)
            y0 = 580 + int(math.sin(angle * 1.4) * 90)
            x1 = 540 + int(math.cos(angle + 2.3) * 280)
            y1 = 580 + int(math.sin(angle * 0.9 + 1.5) * 95)
            draw.line([(x0, y0), (x1, y1)], fill=(*ACCENT_CYAN, 70), width=3)

        _draw_centered(draw, "SUPERSTARS CREATE", 455, fonts["h2"], TEXT_PRIMARY, shadow=True)
        _draw_centered(draw, "CHAOS.", 540, fonts["hero"], ACCENT_CYAN, shadow=True)

    # Calm gold sine wave + THERMOSTAT slam
    p2 = _ease_out_cubic((t - 0.75) / 0.35)
    if p2 > 0:
        pts: list[tuple[float, float]] = []
        for x in range(100, WIDTH - 100, 12):
            y = 1040 + math.sin((x - 100) * 0.015 - t * 4.0) * 34 * p2
            pts.append((float(x), float(y)))
        if len(pts) > 1:
            draw.line(pts, fill=(*ACCENT_GOLD, 160), width=5)

        _draw_centered(draw, "KROOS WAS THE", 815, fonts["h2"], TEXT_PRIMARY, shadow=True)
        _draw_centered(draw, "THERMOSTAT.", 900, fonts["hero"], ACCENT_GOLD, shadow=True)

    p3 = _ease_out_cubic((t - 1.6) / 0.35)
    if p3 > 0:
        _draw_centered(draw, "PART 2 NEXT", 1185, fonts["label"], ACCENT_CYAN)
        _draw_centered(
            draw, "Who in Europe actually replaces him?", 1240, fonts["sub"], TEXT_PRIMARY
        )

    if channel_name:
        _draw_centered(draw, channel_name.upper(), 1690, fonts["label"], TEXT_MUTED)

    return img.convert("RGB")


def _draw_kinetic_caption(
    img: Image.Image,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    y_center: int = 1600,
) -> Image.Image:
    """Draw modern borderless kinetic captions with drop-shadow & gold keyword pop."""
    if not text:
        return img

    draw = ImageDraw.Draw(img, "RGBA")
    words = text.upper().split()

    # Measure total line width with spaces
    space_w = 18
    word_widths: list[int] = []
    max_h = 0
    for w in words:
        b = draw.textbbox((0, 0), w, font=font)
        word_widths.append(b[2] - b[0])
        max_h = max(max_h, b[3] - b[1])

    total_w = sum(word_widths) + space_w * max(0, len(words) - 1)
    x_cur = (WIDTH - total_w) // 2
    y_top = y_center - max_h // 2

    for w, ww in zip(words, word_widths, strict=True):
        clean = w.strip(".,?!—").lower()
        is_key = clean in HIGHLIGHT_KEYWORDS or any(ch.isdigit() for ch in clean)
        col = ACCENT_GOLD if is_key else TEXT_PRIMARY
        # Crisp multi-offset black drop shadow (zero box border!)
        for dx, dy in [(-3, 3), (3, 3), (0, 5)]:
            draw.text((x_cur + dx, y_top + dy), w, font=font, fill=(0, 0, 0, 230))
        draw.text((x_cur, y_top), w, font=font, fill=(*col, 255))
        x_cur += ww + space_w

    return img


def _active_caption(cues: list[CaptionCue], t: float) -> str:
    for cue in cues:
        if cue.start_s <= t <= cue.end_s:
            return cue.text
    return ""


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


def render_kroos_vacuum_reel(
    output_mp4: Path = DEFAULT_MP4,
    madrid_db: Path = MADRID_DB,
    euro_db: Path = EURO_DB,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    channel_name: str = "",
) -> Path:
    """Render the live-animated 1080x1920 9:16 broadcast Reel MP4 with voiceover + captions."""
    ffmpeg = _resolve_ffmpeg()
    fonts = _load_fonts()
    _, madrid_switches = _extract_passes(madrid_db)
    euro_progs, _ = _extract_passes(euro_db)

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
                ("hook", 3.5, []),
                ("shift", 5.0, []),
                ("madrid", 5.5, []),
                ("euro", 4.0, []),
                ("outro", 3.5, []),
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
            "19",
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
                        frame = _render_hook_frame(t, fonts, madrid_switches, channel_name)
                        cap_y = 1480
                    elif scene_name == "shift":
                        frame = _render_shift_frame(t, dur, fonts)
                        cap_y = 1600
                    elif scene_name == "madrid":
                        frame = _render_live_passes_scene(
                            t,
                            dur,
                            fonts,
                            title="45 REAL MADRID GAMES",
                            subtitle="MORE SWITCHES THAN MODRIC (72) + CASEMIRO (73) COMBINED",
                            passes=madrid_switches,
                            pass_color=ACCENT_GOLD,
                            kpi_left=(147.0, "{:.0f}", "SWITCHES > 35M"),
                            kpi_right=("36.2%", "LEFT POCKET SHARE"),
                        )
                        cap_y = 1600
                    elif scene_name == "euro":
                        frame = _render_live_passes_scene(
                            t,
                            dur,
                            fonts,
                            title="EURO 2024 · FINAL DANCE",
                            subtitle="OPEN-PLAY PROGRESSIVE PASSES FROM THE LEFT POCKET",
                            passes=euro_progs[:16],
                            pass_color=ACCENT_CYAN,
                            kpi_left=(87.0, "{:.0f}", "PROG. PASSES"),
                            kpi_right=("90.4%", "UNDER PRESSURE"),
                        )
                        cap_y = 1600
                    else:
                        frame = _render_outro_frame(t, fonts, channel_name)
                        cap_y = 1520

                    caption_text = _active_caption(cues, t)
                    if caption_text:
                        frame = _draw_kinetic_caption(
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
    print(f"Saved live-animated 9:16 Reel MP4 to {out}")
