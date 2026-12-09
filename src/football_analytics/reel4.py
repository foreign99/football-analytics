"""Reel #4 "The Kroos Standard": World Cup 2026 midfielders against Kroos's Euro 2024 pass volume.

Every number on screen is read from outputs/wc2026_claims.json (built by wc2026_analysis.py).
World Cup data: FIFA post-match reports. Kroos benchmark: StatsBomb Open Data, Euro 2024.
Only passes per 90 and completion are compared across the two sources.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from football_analytics.reel_pipeline import FrameFn, cue_start, render_reel
from football_analytics.reel_v6 import (
    NEON_CYAN,
    NEON_GOLD,
    PURE_BLACK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TOOLTIP_BG,
    _draw_centered_text,
    _draw_chapter_hud,
)
from football_analytics.reel_video import (
    FPS,
    ROOT,
    WIDTH,
    _active_caption,
    _draw_kinetic_caption,
    _ease_out_cubic,
    _load_cutout_assets,
    _load_font,
    _load_fonts,
)
from football_analytics.reel_widgets import bar, new_frame, pill, text_w
from football_analytics.voiceover import DEFAULT_VOICE, CaptionCue
from football_analytics.wc2026_analysis import CLAIMS_PATH, load_wc2026_claims

Fonts = dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]

REEL4_DIR = ROOT / "reels" / "04-the-kroos-standard"
DEFAULT_MP4 = REEL4_DIR / "04_the_kroos_standard_reel.mp4"
DEFAULT_COVER = REEL4_DIR / "cover_9x16.png"
FILE_NO = 4
CHAPTERS = ["THE BAR", "THE FIELD", "TOP 3", "VERDICT"]
SCENE_CHAPTER = {"hook": (0, 0, 1), "field": (1, 0, 1), "top3": (2, 0, 1), "breaks": (3, 0, 2), "cta": (3, 1, 2)}

SCRIPT: list[tuple[str, str]] = [
    (
        "hook",
        "Toni Kroos retired in 2024 making a hundred passes per ninety. At the 2026 World Cup, only one midfielder beat that.",
    ),
    (
        "field",
        "We read FIFA's reports from all one hundred and four matches. Ninety-six midfielders played at least two hundred and seventy minutes, and only three got near the Kroos line.",
    ),
    (
        "top3",
        "Number three: Vitinha, ninety-five. Number two: Rodri, the world champion, ninety-nine. Number one: Leandro Paredes, one hundred and seven, at ninety-four percent. The next best managed eighty-seven and a half.",
    ),
    (
        "breaks",
        "Paredes and Rodri also led every midfielder in completed line breaks, the passes that cut through a defensive line.",
    ),
    ("cta", "Different data providers, so read it as a guide. Who is the real heir to Kroos? Drop one name below."),
]
SILENT_DURATIONS = {"hook": 5.0, "field": 7.5, "top3": 11.0, "breaks": 6.0, "cta": 5.5}
CAPTION_Y = {"hook": 1600, "field": 1600, "top3": 1600, "breaks": 1600, "cta": 1600}
CAPTION_DISPLAY: dict[str, str] = {}

DISPLAY_NAMES = {"Aleksandar PAVLOVIC": "PAVLOVIĆ", "Luka MODRIC": "MODRIĆ", "Fabian RUIZ": "FABIÁN RUIZ"}
AXIS_MAX = 110.0
GREY_DOT = (90, 104, 122)
TOP3_X = (330, 520, 330)  # pool_points is sorted by passes/90, so indexes 0-2 are the top 3


def display_name(fifa_name: str) -> str:
    return DISPLAY_NAMES.get(fifa_name, fifa_name.split()[-1].upper())


@dataclass(frozen=True)
class Reel4Data:
    kroos_p90: float
    kroos_pct: float
    pool_size: int
    matches: int
    min_minutes: int
    points: list[dict]
    top: list[dict]
    next_best: dict
    lb_top: list[dict]
    above_kroos: int

    @classmethod
    def load(cls, path: Path = CLAIMS_PATH) -> Reel4Data:
        c = load_wc2026_claims(path)
        if not c["passed"]:
            raise ValueError("wc2026 claims failed verification; rebuild outputs/wc2026_claims.json")
        k = c["kroos_benchmark"]
        return cls(
            k["passes_p90"], k["completion_pct"], c["pool_size"], c["matches"], 270, c["pool_points"],
            c["top_passes_p90"], c["next_best_after_top3"], c["top_lb_comp_p90"], len(c["above_kroos_passes_p90"]),
        )  # fmt: skip


def _hud(draw: ImageDraw.ImageDraw, scene: str, t: float, dur: float, fonts: Fonts) -> None:
    chapter, part, parts = SCENE_CHAPTER[scene]
    _draw_chapter_hud(draw, chapter, (part + t / max(dur, 0.01)) / parts, fonts, "Pitch Logic", FILE_NO, CHAPTERS)


def _chip(draw: ImageDraw.ImageDraw, y: int, text: str, font: ImageFont.ImageFont, color: tuple, p: float) -> None:
    w = text_w(draw, text, font) + 36
    x = (WIDTH - w) // 2
    y = int(y + (1 - p) * 20)
    draw.rounded_rectangle([x, y, x + w, y + 50], radius=12, fill=(*color, int(240 * p)))
    draw.text((x + 18, y + 5), text, font=font, fill=(*PURE_BLACK, int(255 * p)))


# ---------------------------------------------------------------- scenes


def _render_hook(t: float, dur: float, fonts: Fonts, data: Reel4Data, cutouts: dict) -> Image.Image:
    img, draw = new_frame()
    _hud(draw, "hook", t, dur, fonts)
    _draw_centered_text(draw, "THE KROOS STANDARD", 235, fonts["h1"], TEXT_PRIMARY)

    action = cutouts.get("kroos_action")
    p_k = _ease_out_cubic((t - 0.2) / 0.5)
    if action is not None and p_k > 0:
        small = action.resize((int(action.width * 0.85), int(action.height * 0.85)), Image.Resampling.LANCZOS)
        img.paste(small, ((WIDTH - small.width) // 2, int(400 + (1 - p_k) * 40)), small)

    count = data.kroos_p90 * _ease_out_cubic((t - 0.5) / 1.0)
    _draw_centered_text(draw, f"{count:.1f}", 900, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, "PASSES PER 90 · EURO 2024", 1050, fonts["h3"], TEXT_PRIMARY)
    line_p = _ease_out_cubic((t - 1.2) / 0.6)
    if line_p > 0:
        x1 = int(120 + (WIDTH - 240) * line_p)
        for x in range(120, x1, 28):
            draw.line([(x, 1135), (min(x + 16, x1), 1135)], fill=NEON_GOLD, width=4)
    beat = _ease_out_cubic((t - dur * 0.55) / 0.4)
    if beat > 0:
        _chip(draw, 1190, f"WORLD CUP 2026: ONLY {data.above_kroos} OF {data.pool_size} BEAT IT", fonts["label"], NEON_GOLD, beat)
    _draw_centered_text(draw, "KROOS: STATSBOMB OPEN DATA (EURO 2024)", 1290, fonts["footer"], TEXT_MUTED)
    return img


def _axis_y(value: float) -> float:
    """Passes per 90 on a 0-based vertical axis: 0 at y=1450, AXIS_MAX at y=380."""
    return 1450 - (value / AXIS_MAX) * (1450 - 380)


def _jitter_x(i: int) -> float:
    """Deterministic horizontal spread so dots never overlap the same way twice."""
    return 190 + ((i * 0.6180339887) % 1.0) * (WIDTH - 380)


def _draw_axis(draw: ImageDraw.ImageDraw, fonts: Fonts) -> None:
    for v in (0, 25, 50, 75, 100):
        y = _axis_y(v)
        draw.line([(150, y), (WIDTH - 110, y)], fill=(30, 40, 52), width=1)
        draw.text((100, y - 16), str(v), font=fonts["footer"], fill=TEXT_MUTED)


def _draw_kroos_line(draw: ImageDraw.ImageDraw, data: Reel4Data, fonts: Fonts, alpha: float) -> None:
    y = _axis_y(data.kroos_p90)
    for x in range(150, WIDTH - 110, 26):
        draw.line([(x, y), (x + 14, y)], fill=(*NEON_GOLD, int(255 * alpha)), width=4)
    draw.text((WIDTH - 420, y - 48), f"KROOS LINE {data.kroos_p90:.1f}", font=fonts["label"], fill=(*NEON_GOLD, int(255 * alpha)))


def _render_field(t: float, dur: float, fonts: Fonts, data: Reel4Data) -> Image.Image:
    img, draw = new_frame()
    _hud(draw, "field", t, dur, fonts)
    _draw_centered_text(draw, "EVERY WORLD CUP MIDFIELDER", 228, fonts["h2"], TEXT_PRIMARY)
    _draw_centered_text(draw, f"{data.pool_size} PLAYERS · {data.min_minutes}+ MIN · PASSES PER 90", 315, fonts["label"], TEXT_MUTED)
    _draw_axis(draw, fonts)
    _draw_kroos_line(draw, data, fonts, _ease_out_cubic((t - 0.3) / 0.5))

    top_names = {r["name"] for r in data.top[:3]}
    lit = _ease_out_cubic((t - dur * 0.55) / 0.5)
    for i, pt in enumerate(data.points):
        rise = _ease_out_cubic((t - 0.6 - i * 0.02) / 0.8)
        if rise <= 0:
            continue
        is_top = pt["name"] in top_names
        # Top 3 sit at fixed spots left of the Kroos-line label so labels never collide.
        x = TOP3_X[i] if is_top and i < len(TOP3_X) else _jitter_x(i)
        y = _axis_y(pt["passes_p90"] * rise)
        color = (*NEON_GOLD, int(120 + 135 * lit)) if is_top else (*GREY_DOT, 200)
        r = 12 if is_top else 9
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=PURE_BLACK, width=2)
        if is_top and lit > 0:
            phase = (t * 0.9 + i * 0.33) % 1.0
            ring = r + 6 + 26 * phase
            draw.ellipse([x - ring, y - ring, x + ring, y + ring], outline=(*NEON_GOLD, int(200 * (1 - phase) * lit)), width=3)
            draw.text((x + 18, y - 18), display_name(pt["name"]), font=fonts["label"], fill=(*TEXT_PRIMARY, int(255 * lit)))
    _draw_centered_text(draw, "WORLD CUP 2026: FIFA POST-MATCH REPORTS", 1490, fonts["footer"], TEXT_MUTED)
    return img


def _draw_player_card(draw: ImageDraw.ImageDraw, row: dict, y: int, p: float, data: Reel4Data, fonts: Fonts, t: float) -> None:
    a = int(255 * p)
    y = int(y + (1 - p) * 40)
    above = row["passes_p90"] > data.kroos_p90
    edge = int(a * (0.6 + 0.4 * math.sin(t * 5.0) ** 2)) if above else a
    draw.rounded_rectangle([95, y, WIDTH - 95, y + 300], radius=20, fill=(*TOOLTIP_BG, int(240 * p)), outline=(*(NEON_GOLD if above else (52, 66, 82)), edge), width=4 if above else 2)
    draw.text((130, y + 20), f"#{row['rank']}", font=fonts["kpi"], fill=(*NEON_GOLD, a))
    draw.text((300, y + 34), display_name(row["name"]), font=fonts["h2"], fill=(*TEXT_PRIMARY, a))
    draw.text((302, y + 118), row["team"].upper(), font=fonts["label"], fill=(*TEXT_MUTED, a))
    val = f"{row['passes_p90']:.1f}"
    draw.text((WIDTH - 130 - text_w(draw, val, fonts["kpi_sm"]), y + 40), val, font=fonts["kpi_sm"], fill=(*NEON_GOLD, a))

    track_x, track_w = 130, WIDTH - 260
    bar(draw, track_x, y + 178, track_w, 18, row["passes_p90"] / AXIS_MAX * _ease_out_cubic(p * 1.2), (*NEON_GOLD, a))
    kx = track_x + track_w * data.kroos_p90 / AXIS_MAX
    draw.line([(kx, y + 168), (kx, y + 206)], fill=(*TEXT_PRIMARY, a), width=3)
    stats = f"{row['completion_pct']:.1f}% COMPLETION   {int(row['minutes'])} MIN   {row['apps']} GAMES"
    draw.text((130, y + 218), stats, font=fonts["footer"], fill=(*TEXT_MUTED, a))
    tag = "ABOVE THE KROOS LINE" if above else f"{data.kroos_p90 - row['passes_p90']:.1f} SHORT OF KROOS"
    pill(draw, 130, y + 252, tag, fonts["footer"], NEON_GOLD if above else NEON_CYAN, p)


def _render_top3(t: float, dur: float, fonts: Fonts, data: Reel4Data, cues: list[CaptionCue]) -> Image.Image:
    img, draw = new_frame()
    _hud(draw, "top3", t, dur, fonts)
    _draw_centered_text(draw, "CLOSEST TO THE KROOS LINE", 222, fonts["h2"], TEXT_PRIMARY)
    defaults = (0.0, dur * 0.25, dur * 0.55)
    slots = {3: 1000, 2: 670, 1: 340}
    for order, row in enumerate(reversed(data.top[:3])):
        reveal = cue_start(cues, "Number", order, defaults[order])
        p = _ease_out_cubic((t - reveal + 0.1) / 0.45)
        if p > 0:
            _draw_player_card(draw, row, slots[row["rank"]], p, data, fonts, t)

    nb = data.next_best
    p_nb = _ease_out_cubic((t - cue_start(cues, "The", default=dur * 0.85) + 0.1) / 0.4)
    if p_nb > 0:
        _chip(draw, 1340, f"NEXT BEST: {display_name(nb['name'])} {nb['passes_p90']:.1f}", fonts["label"], NEON_CYAN, p_nb)
    _draw_centered_text(draw, "WHITE TICK = KROOS LINE · SCALE 0-110", 1420, fonts["footer"], TEXT_MUTED)
    return img


def _render_breaks(t: float, dur: float, fonts: Fonts, data: Reel4Data) -> Image.Image:
    img, draw = new_frame()
    _hud(draw, "breaks", t, dur, fonts)
    _draw_centered_text(draw, "LINE BREAKS COMPLETED", 228, fonts["h2"], TEXT_PRIMARY)
    _draw_centered_text(draw, "PER 90 · WORLD CUP 2026 MIDFIELDERS", 315, fonts["label"], TEXT_MUTED)
    rows = data.lb_top[:5]
    scale = math.ceil(rows[0]["lb_comp_p90"] / 5.0) * 5.0
    leaders = {r["name"] for r in rows[:2]}
    for i, row in enumerate(rows):
        p = _ease_out_cubic((t - 0.3 - i * 0.15) / 0.6)
        y = 430 + i * 150
        color = NEON_GOLD if row["name"] in leaders else GREY_DOT
        draw.text((120, y), display_name(row["name"]), font=fonts["h3"], fill=TEXT_PRIMARY)
        val = f"{row['lb_comp_p90'] * p:.1f}"
        draw.text((WIDTH - 120 - text_w(draw, val, fonts["h3"]), y), val, font=fonts["h3"], fill=TEXT_PRIMARY)
        bar(draw, 120, y + 70, WIDTH - 240, 34, row["lb_comp_p90"] / scale * p, color)
    _draw_centered_text(draw, f"SCALE 0-{int(scale)} · FIFA METRIC, NOT COMPARED WITH KROOS", 1220, fonts["footer"], TEXT_MUTED)
    return img


def _draw_source_cards(draw: ImageDraw.ImageDraw, t: float, fonts: Fonts) -> None:
    """The caveat beat: name both providers so the comparison is read for what it is."""
    _draw_centered_text(draw, "DIFFERENT DATA PROVIDERS", 470, fonts["h2"], TEXT_PRIMARY)
    cards = [
        ("WORLD CUP 2026", "FIFA POST-MATCH REPORTS", NEON_CYAN),
        ("KROOS · EURO 2024", "STATSBOMB OPEN DATA", NEON_GOLD),
    ]
    for i, (title, sub, color) in enumerate(cards):
        p = _ease_out_cubic((t - 0.15 - i * 0.25) / 0.4)
        if p <= 0:
            continue
        y = int(610 + i * 200 + (1 - p) * 24)
        draw.rounded_rectangle([140, y, WIDTH - 140, y + 160], radius=20, fill=(*TOOLTIP_BG, int(240 * p)), outline=(*color, int(220 * p)), width=3)
        _draw_centered_text(draw, title, y + 26, fonts["h3"], color)
        _draw_centered_text(draw, sub, y + 96, fonts["label"], TEXT_PRIMARY)
    p_g = _ease_out_cubic((t - 0.8) / 0.4)
    if p_g > 0:
        _draw_centered_text(draw, "PASSES & COMPLETION ONLY · READ IT AS A GUIDE", 1050, fonts["label"], TEXT_MUTED)


def _render_cta(t: float, dur: float, fonts: Fonts, data: Reel4Data, cues: list[CaptionCue]) -> Image.Image:
    img, draw = new_frame()
    _hud(draw, "cta", t, dur, fonts)
    q = cue_start(cues, "Who", default=dur * 0.35)
    if t < q - 0.15:
        _draw_source_cards(draw, t, fonts)
    p_q = _ease_out_cubic((t - q + 0.15) / 0.4)
    if p_q > 0:
        _draw_centered_text(draw, "WHO IS THE REAL", int(400 + (1 - p_q) * 20), fonts["h1"], TEXT_PRIMARY)
        _draw_centered_text(draw, "HEIR TO KROOS?", int(500 + (1 - p_q) * 20), fonts["h1"], NEON_GOLD)
        lit = int(t / 0.45) % 3
        for i, row in enumerate(data.top[:3]):
            p = _ease_out_cubic((t - q - 0.1 - i * 0.12) / 0.35)
            if p <= 0:
                continue
            y = int(680 + i * 130 + (1 - p) * 24)
            on = i == lit
            draw.rounded_rectangle([140, y, WIDTH - 140, y + 104], radius=52, fill=(*(NEON_GOLD if on else TOOLTIP_BG), int(240 * p)), outline=(*NEON_GOLD, int(200 * p)), width=2)
            ink = PURE_BLACK if on else TEXT_PRIMARY
            draw.text((190, y + 22), display_name(row["name"]), font=fonts["name"], fill=(*ink, int(255 * p)))
            v = f"{row['passes_p90']:.1f} / 90"
            draw.text((WIDTH - 190 - text_w(draw, v, fonts["label"]), y + 32), v, font=fonts["label"], fill=(*ink, int(255 * p)))
        if t > q + 0.9:
            cursor = "_" if int(t * 3.0) % 2 == 0 else " "
            _draw_centered_text(draw, f"DROP ONE NAME BELOW{cursor}", 1110, fonts["sub"], NEON_CYAN)
    _draw_centered_text(draw, "WC 2026: FIFA POST-MATCH REPORTS · KROOS: STATSBOMB OPEN DATA", 1700, fonts["footer"], TEXT_MUTED)
    return img


# ---------------------------------------------------------------- assembly


def _make_frame_fn(fonts: Fonts, cutouts: dict, data: Reel4Data) -> FrameFn:
    # Barlow Bold spaces some accented capitals badly, so names use the ExtraBold cut.
    fonts = {**fonts, "name": _load_font("BarlowCondensed-ExtraBold.ttf", 54), "label": _load_font("BarlowCondensed-ExtraBold.ttf", 34)}

    def frame_fn(scene: str, t: float, dur: float, cues: list[CaptionCue]) -> Image.Image:
        if scene == "hook":
            frame = _render_hook(t, dur, fonts, data, cutouts)
        elif scene == "field":
            frame = _render_field(t, dur, fonts, data)
        elif scene == "top3":
            frame = _render_top3(t, dur, fonts, data, cues)
        elif scene == "breaks":
            frame = _render_breaks(t, dur, fonts, data)
        else:
            frame = _render_cta(t, dur, fonts, data, cues)
            # The question card carries the CTA, so captions stop when it appears.
            if t >= cue_start(cues, "Who", default=dur * 0.35) - 0.15:
                return frame
        text = _active_caption(cues, t) if t >= 0.3 else ""
        return _draw_kinetic_caption(frame, text, fonts["caption"], y_center=CAPTION_Y[scene]) if text else frame

    return frame_fn


def render_reel4(
    output_mp4: Path = DEFAULT_MP4,
    claims_path: Path = CLAIMS_PATH,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = "+26%",
) -> Path:
    frame_fn = _make_frame_fn(_load_fonts(), _load_cutout_assets(), Reel4Data.load(claims_path))
    return render_reel(
        output_mp4, SCRIPT, frame_fn, SILENT_DURATIONS, CAPTION_DISPLAY,
        fps=fps, with_voiceover=with_voiceover, voice=voice, rate=rate,
    )  # fmt: skip


def render_reel4_cover(output_path: Path = DEFAULT_COVER, claims_path: Path = CLAIMS_PATH) -> Path:
    """Cover with title and visual inside the 1080x1350 grid crop (y 285-1635)."""
    fonts = _load_fonts()
    data = Reel4Data.load(claims_path)
    img, draw = new_frame()
    action = _load_cutout_assets().get("kroos_action")
    if action is not None:
        small = action.resize((int(action.width * 0.95), int(action.height * 0.95)), Image.Resampling.LANCZOS)
        img.paste(small, ((WIDTH - small.width) // 2, 760), small)
    draw = ImageDraw.Draw(img, "RGBA")
    _draw_centered_text(draw, "THE KROOS", 340, fonts["hero"], TEXT_PRIMARY)
    _draw_centered_text(draw, "STANDARD", 470, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, f"WORLD CUP 2026 · ONLY {data.above_kroos} OF {data.pool_size} BEAT IT", 650, fonts["label"], NEON_CYAN)
    for x in range(140, WIDTH - 140, 28):
        draw.line([(x, 720), (x + 16, 720)], fill=NEON_GOLD, width=4)
    _draw_centered_text(draw, f"PITCH LOGIC  ·  FILE {FILE_NO:02d}", 1400, fonts["label"], TEXT_MUTED)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path)
    return output_path


if __name__ == "__main__":
    print(f"Saved Reel #4 MP4 to {render_reel4()}")
    print(f"Saved Reel #4 cover to {render_reel4_cover()}")
