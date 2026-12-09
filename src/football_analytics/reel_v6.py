"""Pitch Logic v6 Broadcast Reel Engine — 3D Perspective Pitch, Chapter HUD & Data Tooltips.

Inspired by @teactics (3D obsidian pitch), @plaibook.soccer (segmented chapter HUD + camera zoom),
@admir_footy (StatsBomb floating UI tooltips with leader lines), and @tacticsunfolded (cutouts + hooks).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from football_analytics.reel_pipeline import FrameFn, render_reel
from football_analytics.reel_video import (
    FPS,
    HEIGHT,
    MADRID_DB,
    ROOT,
    WIDTH,
    _active_caption,
    _draw_club_badge,
    _draw_kinetic_caption,
    _ease_in_out,
    _ease_out_cubic,
    _extract_passes,
    _load_cutout_assets,
    _load_fonts,
)
from football_analytics.voiceover import DEFAULT_VOICE, CaptionCue

# Pure matte obsidian palette (@teactics / @admir_footy)
PURE_BLACK = (0, 0, 0)
TURF_DARK = (12, 16, 20)
TURF_BAND = (17, 23, 29)
PITCH_WIRE = (52, 66, 82)
TOOLTIP_BG = (14, 18, 24)
TEXT_PRIMARY = (248, 250, 252)
TEXT_MUTED = (148, 163, 184)
NEON_GOLD = (250, 204, 21)
NEON_CYAN = (34, 211, 238)
CORAL_RED = (248, 113, 113)

REEL2_DIR = ROOT / "reels" / "02-the-one-pass"
DEFAULT_V6_MP4 = REEL2_DIR / "02_the_one_pass_reel.mp4"
DEFAULT_V6_COVER = REEL2_DIR / "cover_9x16.png"

REEL_2_CHAPTERS = ["THE PASS", "THE POCKET", "BIG GAMES", "VERDICT"]

REEL_2_SCRIPT: list[tuple[str, str]] = [
    (
        "hook",
        "There is one pass Real Madrid still cannot replace. Sixty-three meters across the pitch, without breaking stride.",
    ),
    (
        "pocket",
        "Toni Kroos dropped into this exact left pocket outside the press. Over a third of his passes started here, dragging defenders left so the entire weak side opened up.",
    ),
    (
        "proof",
        "Look at three real big-game switches from StatsBomb data. Forty-seven meters to Carvajal in the 2017 Champions League Final. Fifty-one meters against Liverpool in 2018. And sixty-three meters in El Clasico.",
    ),
    (
        "verdict",
        "Three point four switches per ninety across forty-five tracked Madrid games, nearly double Luka Modric. Can any current Madrid midfielder make this pass? Drop one name below.",
    ),
]

# TTS-friendly spellings in the script, shown with their real accents in captions.
CAPTION_DISPLAY = {"Modric": "Modrić", "Clasico": "Clásico"}
CTA_FIRST_WORD = "Can"


@dataclass(frozen=True)
class IconicSwitch:
    tag: str
    headline: str
    sub: str
    x: float
    y: float
    ex: float
    ey: float
    tooltip_anchor: tuple[int, int]  # (left_x, top_y) for floating UI card


# 100% verified from data/processed/kroos_real_madrid.duckdb (StatsBomb Open Data, 2014-21)
ICONIC_SWITCHES: list[IconicSwitch] = [
    IconicSwitch(
        tag="2017 UCL FINAL · 42'",
        headline="47.4m to Carvajal",
        sub="vs Juventus · Cardiff",
        x=74.0,
        y=19.0,
        ex=91.0,
        ey=72.0,
        tooltip_anchor=(530, 495),
    ),
    IconicSwitch(
        tag="2018 UCL FINAL · 45'",
        headline="50.7m to Nacho",
        sub="vs Liverpool · Kyiv",
        x=48.2,
        y=19.9,
        ex=68.3,
        ey=75.9,
        tooltip_anchor=(535, 815),
    ),
    IconicSwitch(
        tag="EL CLÁSICO · 51'",
        headline="63.1m to Carvajal",
        sub="vs Barcelona · 2017",
        x=75.6,
        y=12.2,
        ex=118.9,
        ey=71.6,
        tooltip_anchor=(120, 395),
    ),
]


def project_3d_pitch(
    sb_x: float,
    sb_y: float,
    y_top: float = 415.0,
    y_bottom: float = 1315.0,
    top_half_w: float = 345.0,
    bottom_half_w: float = 475.0,
    zoom: float = 1.0,
    pan_x: float = 0.0,
    pan_y: float = 0.0,
) -> tuple[float, float]:
    """Project StatsBomb (x: 0..120 up, y: 0..80 left->right) onto a 3D perspective pitch."""
    # Depth factor u in [0, 1] (0 = bottom/own goal, 1 = top/opponent goal)
    u = max(0.0, min(1.0, sb_x / 120.0))
    # Subtle foreshortening curve for realistic broadcast camera tilt
    u_persp = u ** 0.90
    py = y_bottom - u_persp * (y_bottom - y_top)
    half_w = bottom_half_w + (top_half_w - bottom_half_w) * u_persp
    v = (sb_y - 40.0) / 40.0  # -1 left touchline .. +1 right touchline
    px = (WIDTH / 2.0) + v * half_w

    # Apply smooth camera zoom & pan around screen center
    cx, cy = WIDTH / 2.0, (y_top + y_bottom) / 2.0
    px = cx + (px - cx) * zoom + pan_x
    py = cy + (py - cy) * zoom + pan_y
    return px, py


def _draw_3d_pitch(
    draw: ImageDraw.ImageDraw,
    zoom: float = 1.0,
    pan_x: float = 0.0,
    pan_y: float = 0.0,
    highlight_pocket: bool = True,
    pocket_pulse: float = 0.0,
) -> None:
    """Draw a sleek 3D perspective-tilted obsidian pitch floating in pure black."""

    def pt(x: float, y: float) -> tuple[float, float]:
        return project_3d_pitch(x, y, zoom=zoom, pan_x=pan_x, pan_y=pan_y)

    # Outer trapezoid turf
    corners = [pt(0, 0), pt(0, 80), pt(120, 80), pt(120, 0)]
    draw.polygon(corners, fill=TURF_DARK)

    # Subtle mowed turf bands in perspective
    for i in range(0, 12, 2):
        band = [pt(i * 10, 0), pt(i * 10, 80), pt((i + 1) * 10, 80), pt((i + 1) * 10, 0)]
        draw.polygon(band, fill=TURF_BAND)

    # Pitch outline & halfway line
    draw.polygon(corners, outline=PITCH_WIRE, width=2)
    draw.line([pt(60, 0), pt(60, 80)], fill=PITCH_WIRE, width=2)

    # Perspective center circle (24-segment polygon)
    circle_pts = [
        pt(60.0 + 10.0 * math.cos(a), 40.0 + 10.0 * math.sin(a))
        for a in [k * (2.0 * math.pi / 24.0) for k in range(25)]
    ]
    draw.line(circle_pts, fill=PITCH_WIRE, width=2)

    # Both penalty boxes in 3D perspective
    for x_a, x_b in [(0, 18), (102, 120)]:
        box_pts = [pt(x_a, 18), pt(x_a, 62), pt(x_b, 62), pt(x_b, 18), pt(x_a, 18)]
        draw.line(box_pts, fill=PITCH_WIRE, width=2)

    # Glowing Left Half-Space ("Kroos Pocket": x 30..80, y 12..34)
    if highlight_pocket:
        pocket_pts = [pt(30, 12), pt(30, 34), pt(80, 34), pt(80, 12)]
        alpha_fill = int(32 + 20 * (0.5 + 0.5 * math.sin(pocket_pulse)))
        draw.polygon(pocket_pts, fill=(*NEON_CYAN, alpha_fill))
        draw.line(pocket_pts + [pocket_pts[0]], fill=(*NEON_CYAN, 210), width=2)


def _draw_3d_arc_pass(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    progress: float,
    color: tuple[int, int, int],
    arc_height: float = 55.0,
    width: int = 5,
) -> tuple[float, float]:
    """Draw a lofted 3D parabolic switch-of-play arc with glowing comet tip."""
    p = _ease_out_cubic(max(0.0, min(1.0, progress)))
    if p <= 0.0:
        return p0

    # Quadratic Bezier with upward loft so switches look like real aerial balls!
    mid_x = (p0[0] + p1[0]) * 0.5
    mid_y = (p0[1] + p1[1]) * 0.5 - arc_height

    steps = 28
    pts: list[tuple[float, float]] = []
    for k in range(steps + 1):
        u = (k / steps) * p
        bx = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * mid_x + u**2 * p1[0]
        by = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * mid_y + u**2 * p1[1]
        pts.append((bx, by))

    # Subtle ground shadow line directly under aerial ball
    shadow_end = (p0[0] + (p1[0] - p0[0]) * p, p0[1] + (p1[1] - p0[1]) * p)
    draw.line([p0, shadow_end], fill=(*color, 35), width=2)

    if len(pts) > 1:
        draw.line(pts, fill=(*color, 55), width=width + 8)
        draw.line(pts, fill=(*color, 245), width=width)

    tip = pts[-1]
    r = 8 if p < 1.0 else 6
    draw.ellipse([tip[0] - r, tip[1] - r, tip[0] + r, tip[1] + r], fill=(*TEXT_PRIMARY, 255))
    draw.ellipse([tip[0] - r - 5, tip[1] - r - 5, tip[0] + r + 5, tip[1] + r + 5], outline=(*color, 180), width=2)
    return tip


def _draw_chapter_hud(
    draw: ImageDraw.ImageDraw,
    chapter_idx: int,
    chapter_progress: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    channel_name: str = "Pitch Logic",
    file_no: int = 2,
    chapters: list[str] = REEL_2_CHAPTERS,
) -> None:
    """Draw the persistent top HUD and the segmented chapter progress bar."""
    label = f"{channel_name.upper()}  ·  FILE {file_no:02d}"
    draw.text((88, 128), label, font=fonts["body"], fill=TEXT_MUTED)

    active_txt = f"•  0{chapter_idx + 1} {chapters[chapter_idx]}"
    b = draw.textbbox((0, 0), active_txt, font=fonts["body"])
    pw = (b[2] - b[0]) + 34
    px = WIDTH - 88 - pw
    draw.rounded_rectangle(
        [px, 122, px + pw, 166],
        radius=12,
        fill=(20, 28, 36, 230),
        outline=(*NEON_GOLD, 160),
        width=1,
    )
    draw.text((px + 17, 128), active_txt, font=fonts["body"], fill=NEON_GOLD)

    n = len(chapters)
    bar_left = 88
    bar_total_w = WIDTH - 176
    gap = 14
    seg_w = (bar_total_w - gap * (n - 1)) // n
    y_bar = 186
    for i in range(n):
        sx = bar_left + i * (seg_w + gap)
        draw.rounded_rectangle([sx, y_bar, sx + seg_w, y_bar + 7], radius=3, fill=(32, 42, 54))
        if i < chapter_idx:
            draw.rounded_rectangle([sx, y_bar, sx + seg_w, y_bar + 7], radius=3, fill=NEON_GOLD)
        elif i == chapter_idx:
            fill_w = max(6, int(seg_w * max(0.0, min(1.0, chapter_progress))))
            draw.rounded_rectangle([sx, y_bar, sx + fill_w, y_bar + 7], radius=3, fill=NEON_GOLD)


def _draw_tooltip_card(
    draw: ImageDraw.ImageDraw,
    target_px: tuple[float, float],
    anchor: tuple[int, int],
    tag: str,
    headline: str,
    sub: str,
    progress: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
) -> None:
    """Draw an @admir_footy-style floating dark UI tooltip tethered by a dashed leader line."""
    p = _ease_out_cubic(progress)
    if p <= 0.0:
        return

    x0, y0 = anchor
    card_w, card_h = 435, 138
    y_anim = int(y0 + (1.0 - p) * 18)

    # Tether point from card center-bottom/edge to target dot on the 3D pitch
    tether_x = x0 + card_w // 2
    tether_y = y_anim + card_h if y_anim + card_h < target_px[1] else y_anim
    # Dashed leader line
    steps = 12
    for k in range(0, steps, 2):
        u0, u1 = k / steps, min(1.0, (k + 1) / steps)
        lx0 = tether_x + (target_px[0] - tether_x) * u0
        ly0 = tether_y + (target_px[1] - tether_y) * u0
        lx1 = tether_x + (target_px[0] - tether_x) * u1
        ly1 = tether_y + (target_px[1] - tether_y) * u1
        draw.line([(lx0, ly0), (lx1, ly1)], fill=(*NEON_GOLD, int(190 * p)), width=2)

    draw.rounded_rectangle(
        [x0, y_anim, x0 + card_w, y_anim + card_h],
        radius=14,
        fill=(*TOOLTIP_BG, int(238 * p)),
        outline=(*NEON_GOLD, int(195 * p)),
        width=2,
    )
    draw.text((x0 + 22, y_anim + 14), tag, font=fonts["footer"], fill=(*NEON_GOLD, int(255 * p)))
    draw.text((x0 + 22, y_anim + 48), headline, font=fonts["sub"], fill=(*TEXT_PRIMARY, int(255 * p)))
    draw.text((x0 + 22, y_anim + 94), sub, font=fonts["footer"], fill=(*TEXT_MUTED, int(255 * p)))


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    color: tuple[int, int, int],
) -> None:
    b = draw.textbbox((0, 0), text, font=font)
    x = (WIDTH - (b[2] - b[0])) // 2
    draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=color)


def _render_v6_hook(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    cutouts: dict[str, Image.Image | None],
    channel_name: str,
) -> Image.Image:
    """Chapter 1: 3D tilted pitch alive on Frame 0 + 63.1m iconic switch laser + headline."""
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_chapter_hud(draw, 0, t / max(dur, 0.01), fonts, channel_name)
    _draw_3d_pitch(draw, zoom=1.0 + 0.04 * (t / max(dur, 0.01)), highlight_pocket=True, pocket_pulse=t * 4.0)

    # Fire the real 63.1m El Clasico switch right from Frame 0!
    sw = ICONIC_SWITCHES[2]
    p0 = project_3d_pitch(sw.x, sw.y, zoom=1.0 + 0.04 * (t / max(dur, 0.01)))
    p1 = project_3d_pitch(sw.ex, sw.ey, zoom=1.0 + 0.04 * (t / max(dur, 0.01)))
    _draw_3d_arc_pass(draw, p0, p1, t / 1.35, NEON_GOLD, arc_height=85.0, width=6)

    # Crisp headline locked cleanly at top-center
    _draw_centered_text(draw, "THE ONE PASS", 240, fonts["h1"], TEXT_PRIMARY)
    p_slam = _ease_out_cubic((t - 0.55) / 0.30)
    if p_slam > 0:
        _draw_centered_text(draw, "MADRID CAN'T REPLACE.", 335, fonts["h2"], NEON_GOLD)

    # Subtle Kroos action cutout rising on bottom-left
    action = cutouts.get("kroos_action")
    p_k = _ease_out_cubic((t - 1.1) / 0.4)
    if action is not None and p_k > 0:
        small_act = action.resize((int(action.width * 0.72), int(action.height * 0.72)), Image.Resampling.LANCZOS)
        yk = int(1120 + (1.0 - p_k) * 40)
        img.paste(small_act, (70, yk), small_act)

    # Big verified distance badge bottom-right
    if t > 0.8:
        _draw_centered_text(draw, "63.1 METERS", 1365, fonts["h2"], NEON_GOLD)
        _draw_centered_text(draw, "EL CLÁSICO · REAL STATSBOMB DATA", 1445, fonts["footer"], TEXT_MUTED)

    return img


def _render_v6_pocket(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    cutouts: dict[str, Image.Image | None],
    channel_name: str,
) -> Image.Image:
    """Chapter 2: Smooth camera zoom into the Left Pocket on the 3D pitch."""
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    # Smooth camera zoom from 1.0 -> 1.32 panning toward the Left Pocket!
    cam_p = _ease_in_out(t / min(2.4, dur * 0.6))
    zoom = 1.0 + 0.32 * cam_p
    pan_x = 135.0 * cam_p
    pan_y = -40.0 * cam_p

    _draw_3d_pitch(draw, zoom=zoom, pan_x=pan_x, pan_y=pan_y, highlight_pocket=True, pocket_pulse=t * 5.0)

    # 3 red opposition pressers dragged toward the left pocket
    press_shift = _ease_in_out((t - 0.9) / 1.4)
    pressers = [(68.0, 38.0 - 10.0 * press_shift), (56.0, 44.0 - 11.0 * press_shift), (78.0, 46.0 - 9.0 * press_shift)]
    for px_sb, py_sb in pressers:
        px, py = project_3d_pitch(px_sb, py_sb, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
        draw.ellipse([px - 18, py - 18, px + 18, py + 18], fill=(*CORAL_RED, 220), outline=PURE_BLACK, width=2)

    # Kroos glides into pocket & fires weak-side switch
    drop_p = _ease_in_out(t / 1.5)
    kx, ky = project_3d_pitch(68.0 - 18.0 * drop_p, 26.0 - 6.0 * drop_p, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
    if t > 1.8:
        tx, ty = project_3d_pitch(86.0, 74.0, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
        _draw_3d_arc_pass(draw, (kx, ky), (tx, ty), (t - 1.8) / 1.0, NEON_GOLD, arc_height=70.0, width=6)

    kroos_node = cutouts.get("kroos_node")
    if kroos_node is not None:
        img.paste(kroos_node, (int(kx - kroos_node.width / 2), int(ky - kroos_node.height / 2)), kroos_node)

    # Dark top/bottom scrims for crisp readability over zoomed pitch
    draw.rectangle([0, 0, WIDTH, 330], fill=(0, 0, 0, 210))
    draw.rectangle([0, 1340, WIDTH, HEIGHT], fill=(0, 0, 0, 225))
    _draw_chapter_hud(draw, 1, t / max(dur, 0.01), fonts, channel_name)
    _draw_centered_text(draw, "OUTSIDE THE PRESS", 235, fonts["h2"], TEXT_PRIMARY)

    # Clean 2-KPI bottom strip
    b1 = draw.textbbox((0, 0), "36.2%", font=fonts["kpi_sm"])
    draw.text((290 - (b1[2] - b1[0]) // 2, 1360), "36.2%", font=fonts["kpi_sm"], fill=NEON_CYAN)
    b1l = draw.textbbox((0, 0), "FROM LEFT POCKET", font=fonts["footer"])
    draw.text((290 - (b1l[2] - b1l[0]) // 2, 1445), "FROM LEFT POCKET", font=fonts["footer"], fill=TEXT_MUTED)

    b2 = draw.textbbox((0, 0), "WEAK SIDE", font=fonts["kpi_sm"])
    draw.text((790 - (b2[2] - b2[0]) // 2, 1360), "WEAK SIDE", font=fonts["kpi_sm"], fill=NEON_GOLD)
    b2l = draw.textbbox((0, 0), "WIDE OPEN", font=fonts["footer"])
    draw.text((790 - (b2l[2] - b2l[0]) // 2, 1445), "WIDE OPEN", font=fonts["footer"], fill=TEXT_MUTED)

    return img


def _render_v6_proof(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    bg_switches: list[tuple[float, float, float, float]],
    channel_name: str,
) -> Image.Image:
    """Chapter 3 (@admir_footy style): 3D pitch + 3 real big-game switches with floating UI tooltips."""
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_chapter_hud(draw, 2, t / max(dur, 0.01), fonts, channel_name)
    _draw_centered_text(draw, "REAL BIG-GAME SWITCHES", 225, fonts["h2"], TEXT_PRIMARY)
    _draw_centered_text(draw, "STATSBOMB OPEN DATA · 45 MADRID GAMES (2014-21)", 305, fonts["footer"], TEXT_MUTED)

    _draw_3d_pitch(draw, highlight_pocket=True, pocket_pulse=t * 3.0)

    # Background ghost layer of Kroos's other real Madrid switches
    for seg in bg_switches:
        gp0 = project_3d_pitch(seg[0], seg[1])
        gp1 = project_3d_pitch(seg[2], seg[3])
        draw.line([gp0, gp1], fill=(*NEON_GOLD, 28), width=2)

    # Reveal each of the 3 iconic switches sequentially with its tethered floating tooltip!
    slot = dur / 3.0
    for idx, sw in enumerate(ICONIC_SWITCHES):
        local_t = t - idx * slot
        if local_t <= 0:
            continue
        p0 = project_3d_pitch(sw.x, sw.y)
        p1 = project_3d_pitch(sw.ex, sw.ey)
        tip = _draw_3d_arc_pass(draw, p0, p1, local_t / 0.85, NEON_GOLD, arc_height=72.0, width=6)
        # Keep only the active tooltip visible so cards never stack on top of each other
        if idx == min(2, int(t / max(slot, 0.01))):
            _draw_tooltip_card(
                draw,
                target_px=tip,
                anchor=sw.tooltip_anchor,
                tag=sw.tag,
                headline=sw.headline,
                sub=sw.sub,
                progress=(local_t - 0.35) / 0.35,
                fonts=fonts,
            )

    return img


KROOS_SWITCHES_P90 = 3.38
MODRIC_SWITCHES_P90 = 1.91
MINI_PITCH = {"zoom": 0.5, "pan_x": 0.0, "pan_y": 430.0}
SWITCH_LOOP_S = 1.3


@dataclass(frozen=True)
class VerdictBeats:
    """Scene-relative times (s) when the CTA question and the 'drop a name' line start."""

    cta_s: float
    drop_s: float

    @classmethod
    def from_cues(cls, cues: list[CaptionCue], dur: float) -> VerdictBeats:
        cta = next((c.start_s for c in cues if c.text.startswith(CTA_FIRST_WORD)), dur * 0.55)
        drop = next((c.start_s for c in cues if c.text.startswith("Drop")), dur * 0.85)
        return cls(cta_s=cta, drop_s=drop)


def _draw_switch_replay(draw: ImageDraw.ImageDraw, t: float, alpha: float) -> None:
    """Mini 3D pitch that re-fires the three big-game switches in a loop."""
    if alpha <= 0.0:
        return
    _draw_3d_pitch(draw, highlight_pocket=True, pocket_pulse=t * 3.0, **MINI_PITCH)
    active = int(t / SWITCH_LOOP_S) % len(ICONIC_SWITCHES)
    for idx, sw in enumerate(ICONIC_SWITCHES):
        p0 = project_3d_pitch(sw.x, sw.y, **MINI_PITCH)
        p1 = project_3d_pitch(sw.ex, sw.ey, **MINI_PITCH)
        if idx == active:
            _draw_3d_arc_pass(draw, p0, p1, (t % SWITCH_LOOP_S) / 0.7, NEON_GOLD, arc_height=40.0, width=4)
        else:
            draw.line([p0, p1], fill=(*NEON_GOLD, 40), width=2)
    # Fade the whole replay by painting black over it as it exits.
    if alpha < 1.0:
        draw.rectangle([0, 1000, WIDTH, 1530], fill=(0, 0, 0, int(255 * (1.0 - alpha))))


def _draw_stat_block(draw: ImageDraw.ImageDraw, t: float, fonts: dict) -> None:
    tick_p = _ease_out_cubic(t / 1.2)
    _draw_centered_text(draw, f"{KROOS_SWITCHES_P90 * tick_p:.1f}", 360, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, "SWITCHES > 35M PER 90", 510, fonts["h3"], TEXT_PRIMARY)
    _draw_centered_text(draw, "45 TRACKED MADRID GAMES · 2014-21", 580, fonts["footer"], TEXT_MUTED)

    # Honest 0-based comparison bars on a 0-4 per-90 scale.
    rows = [("TONI KROOS", KROOS_SWITCHES_P90, NEON_GOLD), ("LUKA MODRIĆ", MODRIC_SWITCHES_P90, NEON_CYAN)]
    for idx, (name, val, col) in enumerate(rows):
        by = 690 + idx * 105
        draw.text((120, by), f"{name}  {val:.1f}", font=fonts["body"], fill=TEXT_PRIMARY)
        bw = int((val / 4.0) * 840 * _ease_out_cubic((t - 0.3 - 0.3 * idx) / 0.8))
        draw.rounded_rectangle([120, by + 40, 960, by + 82], radius=8, fill=(20, 28, 36))
        if bw > 10:
            draw.rounded_rectangle([120, by + 40, 120 + bw, by + 82], radius=8, fill=col)

    # Delta chip pops once both bars have landed.
    p_chip = _ease_out_cubic((t - 1.6) / 0.35)
    if p_chip > 0:
        ratio = KROOS_SWITCHES_P90 / MODRIC_SWITCHES_P90
        chip = f"{ratio:.1f}X MODRIĆ"
        b = draw.textbbox((0, 0), chip, font=fonts["label"])
        cw = b[2] - b[0] + 36
        cx = WIDTH - 120 - cw
        cy = int(672 - (1.0 - p_chip) * 16)
        draw.rounded_rectangle([cx, cy, cx + cw, cy + 46], radius=10, fill=(*NEON_GOLD, int(240 * p_chip)))
        draw.text((cx + 18, cy + 4), chip, font=fonts["label"], fill=(*PURE_BLACK, int(255 * p_chip)))


def _draw_cta_card(draw: ImageDraw.ImageDraw, t: float, beats: VerdictBeats, fonts: dict) -> None:
    p_q = _ease_out_cubic((t - beats.cta_s + 0.15) / 0.4)
    if p_q <= 0:
        return
    yq = int(1000 + (1.0 - p_q) * 60)
    glow = 140 + int(100 * (0.5 + 0.5 * math.sin(t * 6.0)))
    draw.rounded_rectangle(
        [95, yq, WIDTH - 95, yq + 270],
        radius=20,
        fill=(*TOOLTIP_BG, int(245 * p_q)),
        outline=(*NEON_GOLD, int(glow * p_q)),
        width=3,
    )
    _draw_centered_text(draw, "CAN ANY CURRENT MADRID", yq + 32, fonts["h3"], TEXT_PRIMARY)
    _draw_centered_text(draw, "MIDFIELDER MAKE THIS PASS?", yq + 94, fonts["h3"], NEON_GOLD)
    if t >= beats.drop_s - 0.1:
        cursor = "_" if int(t * 3.0) % 2 == 0 else " "
        _draw_centered_text(draw, f"DROP ONE NAME BELOW{cursor}", yq + 180, fonts["sub"], NEON_CYAN)


def _draw_part3_teaser(draw: ImageDraw.ImageDraw, t: float, beats: VerdictBeats, fonts: dict) -> None:
    p_t = _ease_out_cubic((t - beats.drop_s) / 0.4)
    if p_t <= 0:
        return
    y = int(1330 + (1.0 - p_t) * 30)
    text = "NEXT · FILE 03 · WHO PLAYS LIKE KROOS?"
    b = draw.textbbox((0, 0), text, font=fonts["label"])
    w = b[2] - b[0] + 44
    x = (WIDTH - w) // 2
    draw.rounded_rectangle([x, y, x + w, y + 56], radius=28, outline=(*NEON_CYAN, int(220 * p_t)), width=2)
    draw.text((x + 22, y + 8), text, font=fonts["label"], fill=(*NEON_CYAN, int(255 * p_t)))


def _render_v6_verdict(
    t: float,
    dur: float,
    fonts: dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont],
    channel_name: str,
    beats: VerdictBeats | None = None,
) -> Image.Image:
    """Chapter 4: per-90 stat with a live switch replay, then the comment question and Part 3 teaser."""
    beats = beats or VerdictBeats(cta_s=dur * 0.55, drop_s=dur * 0.85)
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_chapter_hud(draw, 3, t / max(dur, 0.01), fonts, channel_name)
    _draw_club_badge(draw, WIDTH // 2, 265, fonts)
    _draw_stat_block(draw, t, fonts)

    replay_alpha = 1.0 - _ease_out_cubic((t - beats.cta_s + 0.3) / 0.35)
    _draw_switch_replay(draw, t, replay_alpha * _ease_out_cubic((t - 0.6) / 0.4))
    _draw_cta_card(draw, t, beats, fonts)
    _draw_part3_teaser(draw, t, beats, fonts)

    _draw_centered_text(
        draw,
        f"{channel_name.upper()}  ·  StatsBomb Open Data (2014-21)",
        1710,
        fonts["footer"],
        TEXT_MUTED,
    )
    return img


def render_v6_cover(
    output_path: Path = DEFAULT_V6_COVER,
    channel_name: str = "Pitch Logic",
) -> Path:
    """Render a 1080x1920 poster-grade cover locked inside the 1080x1350 IG grid safe crop."""
    fonts = _load_fonts()
    cutouts = _load_cutout_assets()
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    _draw_3d_pitch(draw, highlight_pocket=True, pocket_pulse=1.2)
    sw = ICONIC_SWITCHES[2]
    _draw_3d_arc_pass(
        draw, project_3d_pitch(sw.x, sw.y), project_3d_pitch(sw.ex, sw.ey), 1.0, NEON_GOLD, arc_height=85.0, width=6
    )
    draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(0, 0, 0, 125))

    # Same promise as the video's hook so the grid tile and the reel never disagree.
    _draw_club_badge(draw, WIDTH // 2, 330, fonts)
    _draw_centered_text(draw, "THE ONE PASS", 405, fonts["hero"], TEXT_PRIMARY)
    _draw_centered_text(draw, "MADRID CAN'T", 535, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, "REPLACE.", 665, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, "63.1M · REAL STATSBOMB DATA", 830, fonts["label"], NEON_CYAN)

    action = cutouts.get("kroos_action")
    if action is not None:
        small = action.resize((int(action.width * 0.82), int(action.height * 0.82)), Image.Resampling.LANCZOS)
        img.paste(small, ((WIDTH - small.width) // 2, 900), small)

    _draw_centered_text(draw, f"{channel_name.upper()}  ·  FILE 02", 1350, fonts["label"], TEXT_MUTED)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path)
    return output_path


# Per scene: (caption y, seconds of caption silence at scene start)
CAPTION_LAYOUT = {"hook": (1560, 1.4), "pocket": (1585, 0.3), "proof": (1545, 0.3), "verdict": (1610, 0.5)}
SILENT_DURATIONS = {"hook": 3.5, "pocket": 4.5, "proof": 6.0, "verdict": 6.0}


def _make_v6_frame_fn(fonts: dict, cutouts: dict, madrid_switches: list, channel_name: str) -> FrameFn:
    def frame_fn(scene: str, t: float, dur: float, cues: list[CaptionCue]) -> Image.Image:
        mute_after = math.inf
        if scene == "hook":
            frame = _render_v6_hook(t, dur, fonts, cutouts, channel_name)
        elif scene == "pocket":
            frame = _render_v6_pocket(t, dur, fonts, cutouts, channel_name)
        elif scene == "proof":
            frame = _render_v6_proof(t, dur, fonts, madrid_switches, channel_name)
        else:
            beats = VerdictBeats.from_cues(cues, dur)
            frame = _render_v6_verdict(t, dur, fonts, channel_name, beats)
            # The CTA card shows the question, so captions step aside for it.
            mute_after = beats.cta_s - 0.15
        cap_y, suppress = CAPTION_LAYOUT[scene]
        text = _active_caption(cues, t) if suppress <= t < mute_after else ""
        return _draw_kinetic_caption(frame, text, fonts["caption"], y_center=cap_y) if text else frame

    return frame_fn


def render_reel_v6(
    output_mp4: Path = DEFAULT_V6_MP4,
    madrid_db: Path = MADRID_DB,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = "+26%",
    channel_name: str = "Pitch Logic",
) -> Path:
    """Render Reel #2 in the v6 3D-pitch + chapter HUD + floating tooltip broadcast engine."""
    _, madrid_switches = _extract_passes(madrid_db)
    frame_fn = _make_v6_frame_fn(_load_fonts(), _load_cutout_assets(), madrid_switches, channel_name)
    return render_reel(
        output_mp4, REEL_2_SCRIPT, frame_fn, SILENT_DURATIONS, CAPTION_DISPLAY,
        fps=fps, with_voiceover=with_voiceover, voice=voice, rate=rate,
    )  # fmt: skip


if __name__ == "__main__":
    mp4 = render_reel_v6()
    cov = render_v6_cover()
    print(f"Saved v6 Reel #2 MP4 to {mp4}")
    print(f"Saved v6 Cover Frame to {cov}")
