"""Live-animated 9:16 (1080x1920, 30fps) broadcast motion-graphics Reel generator."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import duckdb
from PIL import Image, ImageDraw, ImageFont

from football_analytics.audio_fx import generate_sound_bed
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
CUTOUTS_DIR = ROOT / "reels" / "assets" / "cutouts"
MADRID_DB = ROOT / "data" / "processed" / "kroos_real_madrid.duckdb"
EURO_DB = ROOT / "data" / "processed" / "euro2024_germany.duckdb"
REELS_DIR = ROOT / "reels" / "01-the-kroos-vacuum"
DEFAULT_MP4 = REELS_DIR / "01_the_kroos_vacuum_reel.mp4"


def _load_circular_portrait(path: Path, size: int, ring_color: tuple[int, int, int] = ACCENT_GOLD) -> Image.Image | None:
    """Crop an image into a sharp circular broadcast cutout badge with a thin gold rim."""
    if not path.exists():
        return None
    src = Image.open(path).convert("RGBA")
    w, h = src.size
    side = min(w, h)
    # Bias crop slightly upward to center on face
    left = (w - side) // 2
    top = max(0, int((h - side) * 0.18))
    cropped = src.crop((left, top, left + side, top + side)).resize(
        (size, size), Image.Resampling.LANCZOS
    )

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([3, 3, size - 4, size - 4], fill=255)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(cropped, (0, 0), mask)
    ImageDraw.Draw(out).ellipse([2, 2, size - 3, size - 3], outline=(*ring_color, 235), width=4)
    return out


def _load_action_cutout(path: Path, target_h: int) -> Image.Image | None:
    """Load a transparent full/upper-body action PNG with subtle bottom fade."""
    if not path.exists():
        return None
    src = Image.open(path).convert("RGBA")
    # Trim transparent margins cleanly
    bbox = src.getbbox()
    if bbox:
        src = src.crop(bbox)
    w, h = src.size
    new_w = max(1, int(w * (target_h / h)))
    resized = src.resize((new_w, target_h), Image.Resampling.LANCZOS)

    # Smooth gradient fade across the bottom 18% so the cutout melts into the dark canvas.
    alpha = resized.getchannel("A")
    fade_start = int(target_h * 0.82)
    alpha_px = alpha.load()
    if alpha_px is not None:
        for y in range(fade_start, target_h):
            factor = 1.0 - (y - fade_start) / max(1, target_h - fade_start)
            for x in range(new_w):
                alpha_px[x, y] = int(alpha_px[x, y] * factor)
    resized.putalpha(alpha)
    return resized


def _load_cutout_assets() -> dict[str, Image.Image | None]:
    kroos_path = (
        CUTOUTS_DIR / "kroos.png"
        if (CUTOUTS_DIR / "kroos.png").exists()
        else CUTOUTS_DIR / "kroos.jpg"
    )
    action_path = CUTOUTS_DIR / "kroos_action.png"
    return {
        "kroos_action": _load_action_cutout(action_path, 520),
        "kroos_lg": _load_circular_portrait(kroos_path, 250),
        "kroos_node": _load_circular_portrait(kroos_path, 86),
    }


def _draw_club_badge(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y_top: int,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
) -> None:
    """Legal, trademark-free minimal broadcast club badge (royal white & gold RMA band)."""
    w, h = 156, 54
    x0 = center_x - w // 2
    draw.rounded_rectangle(
        [x0, y_top, x0 + w, y_top + h],
        radius=12,
        fill=(248, 250, 252, 235),
        outline=(*ACCENT_GOLD, 240),
        width=3,
    )
    b = draw.textbbox((0, 0), "RMA", font=fonts["label"])
    tw = b[2] - b[0]
    th = b[3] - b[1]
    draw.text((center_x - tw // 2, y_top + (h - th) // 2 - 4), "RMA", font=fonts["label"], fill=BG)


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
        "caption": _load_font("BarlowCondensed-ExtraBold.ttf", 54),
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
    cutouts: dict[str, Image.Image | None],
    channel_name: str = "",
) -> Image.Image:
    """Scene 1: Instant motion — live pitch lasers + Real Madrid crest + Kroos cutout."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    drift = int(t * 14)
    pitch_box = (90, 220 - drift, WIDTH - 90, HEIGHT - 280 - drift)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=t * 4.0)

    for i, seg in enumerate(bg_switches[:5]):
        p0 = _sb_to_vertical_px(seg[0], seg[1], pitch_box)
        p1 = _sb_to_vertical_px(seg[2], seg[3], pitch_box)
        prog = (t - i * 0.35) / 0.75
        _draw_animated_pass(draw, p0, p1, prog, ACCENT_GOLD, width=4, glow=True)

    draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(10, 14, 18, 155))

    # Legal minimal RMA royal-white & gold broadcast badge (no trademarked crest)
    p_c = _ease_out_cubic(t / 0.35)
    if p_c > 0:
        _draw_club_badge(draw, WIDTH // 2, int(295 + (1.0 - p_c) * 20), fonts)

    if channel_name:
        _draw_centered(draw, channel_name.upper(), 215, fonts["label"], ACCENT_CYAN)

    lines = [
        ("REAL MADRID", 415, 0.0, TEXT_PRIMARY),
        ("SIGNED SUPERSTARS.", 545, 0.22, TEXT_PRIMARY),
    ]
    for text, y_target, start, col in lines:
        p = _ease_out_cubic((t - start) / 0.25)
        if p > 0:
            y = int(y_target + (1.0 - p) * 38)
            _draw_centered(draw, text, y, fonts["hero"], _blend(BG, col, p), shadow=True)

    p_slam = _ease_out_cubic((t - 1.0) / 0.28)
    if p_slam > 0:
        _draw_centered(draw, "SO WHY DID THEY", 745, fonts["h2"], ACCENT_CYAN, shadow=True)
        _draw_centered(draw, "LOSE CONTROL?", 835, fonts["hero"], ACCENT_GOLD, shadow=True)

    # True transparent on-pitch action cutout rises cleanly (falls back to portrait badge)
    kroos_action = cutouts.get("kroos_action")
    kroos_lg = cutouts.get("kroos_lg")
    p_k = _ease_out_cubic((t - 1.55) / 0.40)
    if kroos_action is not None and p_k > 0:
        yk = int(995 + (1.0 - p_k) * 45)
        img.paste(kroos_action, ((WIDTH - kroos_action.width) // 2, yk), kroos_action)
    elif kroos_lg is not None and p_k > 0:
        yk = int(1055 + (1.0 - p_k) * 35)
        img.paste(kroos_lg, ((WIDTH - kroos_lg.width) // 2, yk), kroos_lg)

    return img


def _render_shift_frame(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    cutouts: dict[str, Image.Image | None],
) -> Image.Image:
    """Scene 2: Live tactical board — Kroos portrait glides deeper as passes/90 climb."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_centered(draw, "THE POST-CASEMIRO SHIFT", 170, fonts["h2"], TEXT_PRIMARY, shadow=True)
    _draw_centered(draw, "DEEPER POSITION  ·  HIGHER VOLUME", 252, fonts["label"], ACCENT_GOLD)

    pitch_box = (110, 325, WIDTH - 110, 1085)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=t * 4.5)

    # Casemiro (#14) fades out in red
    cas_alpha = int(230 * (1.0 - _ease_out_cubic((t - 0.3) / 1.2)))
    if cas_alpha > 10:
        cx, cy = _sb_to_vertical_px(50.0, 40.0, pitch_box)
        draw.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=(*ACCENT_RED, cas_alpha))
        draw.text((cx - 14, cy - 16), "14", font=fonts["body"], fill=(*BG, cas_alpha))

    # Kroos glides from advanced #8 into the Left Half-Space Pocket
    move_p = _ease_in_out((t - 0.8) / 1.8)
    kx_sb = 72.0 + (48.0 - 72.0) * move_p
    ky_sb = 28.0 + (21.0 - 28.0) * move_p
    kx, ky = _sb_to_vertical_px(kx_sb, ky_sb, pitch_box)

    if move_p > 0.05:
        start_px = _sb_to_vertical_px(72.0, 28.0, pitch_box)
        draw.line([start_px, (kx, ky)], fill=(*ACCENT_GOLD, 165), width=5)

    if t > 2.2:
        lanes = [(86.0, 14.0), (88.0, 42.0), (80.0, 72.0)]
        for idx, (tx, ty) in enumerate(lanes):
            target_px = _sb_to_vertical_px(tx, ty, pitch_box)
            _draw_animated_pass(
                draw, (kx, ky), target_px, (t - 2.2 - idx * 0.45) / 0.7, ACCENT_CYAN, width=4
            )

    pulse_r = 46 + int(24 * ((t * 1.4) % 1.0))
    pulse_a = int(180 * (1.0 - ((t * 1.4) % 1.0)))
    draw.ellipse(
        [kx - pulse_r, ky - pulse_r, kx + pulse_r, ky + pulse_r],
        outline=(*ACCENT_GOLD, pulse_a),
        width=3,
    )

    kroos_node = cutouts.get("kroos_node")
    if kroos_node is not None:
        img.paste(kroos_node, (int(kx - kroos_node.width / 2), int(ky - kroos_node.height / 2)), kroos_node)
    else:
        draw.ellipse([kx - 30, ky - 30, kx + 30, ky + 30], fill=(*ACCENT_GOLD, 255))
        draw.text((kx - 10, ky - 18), "8", font=fonts["sub"], fill=(*BG, 255))

    # Honest 0-based bar chart (max scale = 115) + bold +9.3/90 delta badge
    rows = [
        ("2021-22", 93.1, BAR_MUTED, 0.9),
        ("2022-23", 98.9, ACCENT_CYAN, 2.0),
        ("2023-24", 102.4, ACCENT_GOLD, 3.1),
    ]
    bar_x = 120
    bar_track_w = 690
    for idx, (yr, val, col, delay) in enumerate(rows):
        ry = 1135 + idx * 102
        p = _ease_out_cubic((t - delay) / 0.70)
        draw.text((bar_x, ry + 6), yr, font=fonts["label"], fill=TEXT_MUTED)
        cur_val = val * max(0.0, p)
        # Strict 0-based proportion (no truncated baseline!)
        fill_w = int((cur_val / 115.0) * bar_track_w) if p > 0 else 0
        draw.rounded_rectangle(
            [bar_x + 145, ry + 4, bar_x + 145 + bar_track_w, ry + 54], radius=10, fill=CARD_BG
        )
        if fill_w > 12:
            draw.rounded_rectangle(
                [bar_x + 145, ry + 4, bar_x + 145 + fill_w, ry + 54], radius=10, fill=col
            )
            num_col = BG if col == ACCENT_GOLD else TEXT_PRIMARY
            draw.text((bar_x + 165, ry + 8), f"{cur_val:.1f} / 90", font=fonts["sub"], fill=num_col)

    p_delta = _ease_out_cubic((t - 3.6) / 0.4)
    if p_delta > 0:
        _draw_centered(
            draw,
            "+9.3 PASSES / 90 AFTER CASEMIRO LEFT  ·  FBREF / OPTA",
            1455,
            fonts["label"],
            _blend(BG, ACCENT_GOLD, p_delta),
        )

    return img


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
    cutouts: dict[str, Image.Image | None],
    channel_name: str = "",
) -> Image.Image:
    """Scene 5: Animated split tactical pitch — Stretched Chaos vs. Controlled Structure."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    p1 = _ease_out_cubic(t / 0.30)
    if p1 > 0:
        _draw_centered(draw, "SUPERSTARS WIN MOMENTS.", 185, fonts["h2"], TEXT_PRIMARY, shadow=True)
    p2 = _ease_out_cubic((t - 0.5) / 0.30)
    if p2 > 0:
        _draw_centered(draw, "CONTROLLERS WIN TITLES.", 270, fonts["h1"], ACCENT_GOLD, shadow=True)

    # Animated split horizontal mini-pitches (Left = Without Controller, Right = With Kroos)
    left_box = (80, 420, 515, 1110)
    right_box = (565, 420, 1000, 1110)

    _draw_vector_pitch(draw, left_box, highlight_kroos_zone=False)
    _draw_vector_pitch(draw, right_box, highlight_kroos_zone=True, zone_pulse=t * 4.5)

    # Labels above split pitches
    b_l = draw.textbbox((0, 0), "NO CONTROLLER", font=fonts["label"])
    draw.text((297 - (b_l[2] - b_l[0]) // 2, 372), "NO CONTROLLER", font=fonts["label"], fill=ACCENT_RED)
    b_r = draw.textbbox((0, 0), "WITH KROOS", font=fonts["label"])
    draw.text((782 - (b_r[2] - b_r[0]) // 2, 372), "WITH KROOS", font=fonts["label"], fill=ACCENT_GOLD)

    # Left pitch: erratic back-and-forth red turnover arrows
    chaos_segs = [
        (35.0, 20.0, 92.0, 62.0),
        (92.0, 62.0, 28.0, 55.0),
        (28.0, 55.0, 88.0, 18.0),
        (88.0, 18.0, 32.0, 40.0),
    ]
    for i, seg in enumerate(chaos_segs):
        p0 = _sb_to_vertical_px(seg[0], seg[1], left_box)
        p1_pt = _sb_to_vertical_px(seg[2], seg[3], left_box)
        _draw_animated_pass(draw, p0, p1_pt, (t - 0.6 - i * 0.45) / 0.55, ACCENT_RED, width=4, glow=False)

    # Right pitch: calm structured triangle + clean vertical line-breaker from Left Pocket
    ctrl_segs = [
        (42.0, 22.0, 56.0, 36.0),
        (56.0, 36.0, 48.0, 20.0),
        (48.0, 20.0, 84.0, 68.0),
        (48.0, 20.0, 92.0, 30.0),
    ]
    for i, seg in enumerate(ctrl_segs):
        p0 = _sb_to_vertical_px(seg[0], seg[1], right_box)
        p1_pt = _sb_to_vertical_px(seg[2], seg[3], right_box)
        col = ACCENT_GOLD if i >= 2 else ACCENT_CYAN
        _draw_animated_pass(draw, p0, p1_pt, (t - 0.8 - i * 0.45) / 0.55, col, width=4, glow=True)

    # Kroos portrait anchored cleanly on his pocket in the right pitch
    kroos_node = cutouts.get("kroos_node")
    if kroos_node is not None:
        kx, ky = _sb_to_vertical_px(48.0, 20.0, right_box)
        img.paste(
            kroos_node,
            (int(kx - kroos_node.width / 2), int(ky - kroos_node.height / 2)),
            kroos_node,
        )

    # Verified bottom summary + Part 2 CTA + StatsBomb attribution
    _draw_centered(draw, "102.4 PASSES / 90  ·  94.7% ACCURACY", 1155, fonts["sub"], TEXT_PRIMARY)
    p3 = _ease_out_cubic((t - 1.6) / 0.35)
    if p3 > 0:
        _draw_centered(draw, "PART 2 NEXT", 1235, fonts["label"], ACCENT_CYAN)
        _draw_centered(
            draw, "Who in Europe actually replaces him?", 1285, fonts["sub"], TEXT_PRIMARY
        )

    footer = (
        f"{channel_name.upper()}  ·  StatsBomb Open Data & FBref/Opta"
        if channel_name
        else "Data: StatsBomb Open Data & FBref / Opta"
    )
    _draw_centered(draw, footer, 1690, fonts["footer"], TEXT_MUTED)
    return img


def render_cover_frame(
    output_path: Path = REELS_DIR / "cover_9x16.png",
    channel_name: str = "Pitch Logic",
) -> Path:
    """Render a dedicated 1080x1920 Reel cover (title + portrait locked in 1080x1350 grid safe crop)."""
    fonts = _load_fonts()
    cutouts = _load_cutout_assets()
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    pitch_box = (90, 280, WIDTH - 90, HEIGHT - 280)
    _draw_vector_pitch(draw, pitch_box, highlight_kroos_zone=True, zone_pulse=1.2)
    draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(10, 14, 18, 165))

    _draw_club_badge(draw, WIDTH // 2, 415, fonts)
    _draw_centered(draw, "THE KROOS", 525, fonts["hero"], TEXT_PRIMARY, shadow=True)
    _draw_centered(draw, "VACUUM.", 650, fonts["hero"], ACCENT_GOLD, shadow=True)
    _draw_centered(
        draw, "WHY SUPERSTARS COULDN'T REPLACE HIM", 815, fonts["label"], ACCENT_CYAN
    )

    kroos_action = cutouts.get("kroos_action")
    kroos_lg = cutouts.get("kroos_lg")
    if kroos_action is not None:
        img.paste(kroos_action, ((WIDTH - kroos_action.width) // 2, 870), kroos_action)
    elif kroos_lg is not None:
        img.paste(kroos_lg, ((WIDTH - kroos_lg.width) // 2, 910), kroos_lg)

    _draw_centered(draw, "102.4 PASSES / 90  ·  3.4 SWITCHES / 90", 1425, fonts["sub"], TEXT_PRIMARY)
    if channel_name:
        _draw_centered(draw, channel_name.upper(), 1500, fonts["label"], TEXT_MUTED)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path)
    return output_path


def _draw_kinetic_caption(
    img: Image.Image,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    y_center: int = 1600,
) -> Image.Image:
    """Draw clean, pure-white borderless captions synced to millisecond WordBoundaries."""
    if not text:
        return img

    draw = ImageDraw.Draw(img, "RGBA")
    clean_text = text.upper()
    bbox = draw.textbbox((0, 0), clean_text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    x = (WIDTH - text_w) // 2
    y = y_center - text_h // 2

    # Crisp dark drop shadow, pure white text — zero rainbow clutter, zero thick borders.
    for dx, dy in [(-2, 2), (2, 2), (0, 4)]:
        draw.text((x + dx, y + dy), clean_text, font=font, fill=(0, 0, 0, 220))
    draw.text((x, y), clean_text, font=font, fill=(*TEXT_PRIMARY, 255))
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
    channel_name: str = "Pitch Logic",
) -> Path:
    """Render the live-animated 1080x1920 9:16 broadcast Reel MP4 with voiceover + captions."""
    ffmpeg = _resolve_ffmpeg()
    fonts = _load_fonts()
    cutouts = _load_cutout_assets()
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
                        frame = _render_hook_frame(
                            t, fonts, madrid_switches, cutouts, channel_name
                        )
                        cap_y = 1520
                        suppress_until = 2.2
                    elif scene_name == "shift":
                        frame = _render_shift_frame(t, dur, fonts, cutouts)
                        cap_y = 1600
                        suppress_until = 0.35
                    elif scene_name == "madrid":
                        frame = _render_live_passes_scene(
                            t,
                            dur,
                            fonts,
                            title="45 TRACKED GAMES · 2014-21",
                            subtitle="3.4 SWITCHES/90 (1.8X MODRIC) · MODRIC LED xT (+7.28 vs +5.50)",
                            passes=madrid_switches,
                            pass_color=ACCENT_GOLD,
                            kpi_left=(3.38, "{:.1f}", "SWITCHES / 90"),
                            kpi_right=("36.2%", "LEFT POCKET SHARE"),
                        )
                        cap_y = 1600
                        suppress_until = 0.35
                    elif scene_name == "euro":
                        frame = _render_live_passes_scene(
                            t,
                            dur,
                            fonts,
                            title="EURO 2024 · FINAL DANCE",
                            subtitle="OPEN-PLAY PROGRESSIVE PASSES · STATSBOMB OPEN DATA",
                            passes=euro_progs[:16],
                            pass_color=ACCENT_CYAN,
                            kpi_left=(87.0, "{:.0f}", "PROG. PASSES"),
                            kpi_right=("90.4%", "UNDER PRESSURE"),
                        )
                        cap_y = 1600
                        suppress_until = 0.35
                    else:
                        frame = _render_outro_frame(t, fonts, cutouts, channel_name)
                        cap_y = 1520
                        suppress_until = 1.0

                    caption_text = _active_caption(cues, t) if t >= suppress_until else ""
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
            # Generate royalty-free subtle pulse bed + transition SFX synced to scene cuts
            transitions: list[float] = []
            acc_t = 0.0
            for _, d, _ in scenes[:-1]:
                acc_t += d
                transitions.append(acc_t)
            total_dur = sum(d for _, d, _ in scenes)
            bed_wav = generate_sound_bed(total_dur, transitions, tmp_dir / "sound_bed.wav")

            mux_cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(video_only_mp4),
                "-i",
                str(audio_path),
                "-i",
                str(bed_wav),
                "-i",
                str(srt_path),
                "-filter_complex",
                "[1:a]volume=1.0[vo];[2:a]volume=0.32[bed];[vo][bed]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map",
                "0:v",
                "-map",
                "[aout]",
                "-map",
                "3:s",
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
    cover = render_cover_frame()
    print(f"Saved v5 Reel MP4 to {out}")
    print(f"Saved 9:16 Cover Frame to {cover}")
