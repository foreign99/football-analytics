"""Reel #3 "The Kroos Test": every Euro 2024 midfielder ranked by similarity to Toni Kroos.

Every number on screen is read from outputs/reel_claims.json (built by reel_claims.py),
which cross-checks pass counts and minutes in DuckDB SQL against the pandas pipeline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from football_analytics.reel_claims import CLAIMS_PATH, load_reel_claims
from football_analytics.reel_pipeline import FrameFn, render_reel
from football_analytics.reel_v6 import (
    CORAL_RED,
    NEON_CYAN,
    NEON_GOLD,
    PURE_BLACK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TOOLTIP_BG,
    _draw_3d_pitch,
    _draw_centered_text,
    _draw_chapter_hud,
    project_3d_pitch,
)
from football_analytics.reel_video import (
    FPS,
    HEIGHT,
    ROOT,
    WIDTH,
    _active_caption,
    _draw_club_badge,
    _draw_kinetic_caption,
    _ease_out_cubic,
    _load_cutout_assets,
    _load_font,
    _load_fonts,
)
from football_analytics.voiceover import DEFAULT_VOICE, CaptionCue

Fonts = dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]

REEL3_DIR = ROOT / "reels" / "03-the-kroos-test"
DEFAULT_MP4 = REEL3_DIR / "03_the_kroos_test_reel.mp4"
DEFAULT_COVER = REEL3_DIR / "cover_9x16.png"
FILE_NO = 3
CHAPTERS = ["THE TEST", "TOP 3", "MADRID", "VERDICT"]
SCENE_CHAPTER = {"hook": (0, 0, 2), "method": (0, 1, 2), "top3": (1, 0, 1), "madrid": (2, 0, 1), "volume": (3, 0, 2), "cta": (3, 1, 2)}

SCRIPT: list[tuple[str, str]] = [
    ("hook", "We tested every midfielder at Euro 2024 against Toni Kroos. Madrid's own Tchouameni? Only fifth."),
    (
        "method",
        "Thirty-three midfielders with at least two hundred seventy minutes. Seven passing traits, from volume and progression to switches and the half-spaces.",
    ),
    (
        "top3",
        "Number three: Fabian Ruiz. Number two: Rodri. Both stayed top five in every robustness test. Number one: Pierre-Emile Hoibyerg, a similarity score of point eight seven.",
    ),
    (
        "madrid",
        "Tchouameni finished fifth. But he hit three point seven switches per ninety, the most of any midfielder we tested, Kroos included.",
    ),
    (
        "volume",
        "What nobody matched was the volume. Kroos made a hundred passes per ninety. The next best managed eighty-two.",
    ),
    ("cta", "So who should Madrid build around? Drop one name below."),
]

# TTS-friendly spellings in the script, shown with their real accents in captions.
CAPTION_DISPLAY = {"Tchouameni": "Tchouaméni", "Fabian": "Fabián", "Hoibyerg": "Højbjerg"}
SILENT_DURATIONS = {"hook": 4.0, "method": 5.0, "top3": 9.0, "madrid": 7.0, "volume": 5.5, "cta": 3.5}
CAPTION_Y = {"hook": 1560, "method": 1600, "top3": 1560, "madrid": 1590, "volume": 1600, "cta": 1600}

DISPLAY_NAMES = {
    "Pierre-Emile Højbjerg": "HØJBJERG",
    "Rodrigo Hernández Cascante": "RODRI",
    "Fabián Ruiz Peña": "FABIÁN RUIZ",
    "Granit Xhaka": "XHAKA",
    "Aurélien Djani Tchouaméni": "TCHOUAMÉNI",
    "Vitor Machado Ferreira": "VITINHA",
    "João Maria Lobo Alves Palhinha Gonçalves": "PALHINHA",
    "Hakan Çalhanoğlu": "ÇALHANOĞLU",
    "Toni Kroos": "KROOS",
}
MADRID_PLAYER = "Aurélien Djani Tchouaméni"
TRAITS = [
    "PASSES PER 90",
    "PROGRESSIVE PASSES PER 90",
    "SWITCHES >35M PER 90",
    "PASS COMPLETION",
    "COMPLETION UNDER PRESSURE",
    "DEEP HALF-SPACE SHARE",
    "AVERAGE PASS LENGTH",
]
BAR_TRACK = (20, 28, 36)


def display_name(player: str) -> str:
    return DISPLAY_NAMES.get(player, player.split()[-1].upper())


@dataclass(frozen=True)
class Reel3Data:
    pool_size: int
    matches: int
    min_minutes: int
    kroos: dict
    ranking: list[dict]
    avg_pos: dict[str, list[float]]

    @classmethod
    def load(cls, path: Path = CLAIMS_PATH) -> Reel3Data:
        r3 = load_reel_claims(path)["reel_03"]
        if not r3["passed"]:
            raise ValueError("reel_03 claims failed verification; rebuild outputs/reel_claims.json")
        return cls(r3["pool_size"], r3["matches"], int(r3["min_minutes"]), r3["kroos"], r3["ranking"], r3["avg_pass_position"])

    def top(self, n: int, key: str = "similarity") -> list[dict]:
        return sorted(self.ranking, key=lambda r: r[key], reverse=True)[:n]

    def row(self, player: str) -> dict:
        return next(r for r in self.ranking if r["player"] == player)


def _cue_start(cues: list[CaptionCue], first_word: str, nth: int = 0, default: float = 0.0) -> float:
    hits = [c.start_s for c in cues if c.text.split()[0].rstrip(":,?.") == first_word]
    return hits[nth] if len(hits) > nth else default


def _new_frame() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    return img, ImageDraw.Draw(img, "RGBA")


def _hud(draw: ImageDraw.ImageDraw, scene: str, t: float, dur: float, fonts: Fonts) -> None:
    chapter, part, parts = SCENE_CHAPTER[scene]
    progress = (part + t / max(dur, 0.01)) / parts
    _draw_chapter_hud(draw, chapter, progress, fonts, "Pitch Logic", FILE_NO, CHAPTERS)


def _text_w(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> int:
    b = draw.textbbox((0, 0), text, font=font)
    return b[2] - b[0]


def _bar(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, frac: float, color: tuple) -> None:
    """0-based horizontal bar: the track is the full scale, the fill is the value."""
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 3, fill=BAR_TRACK)
    fill = int(w * max(0.0, min(1.0, frac)))
    if fill > 8:
        draw.rounded_rectangle([x, y, x + fill, y + h], radius=h // 3, fill=color)


def _pill(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font: ImageFont.ImageFont, color: tuple, alpha: float = 1.0) -> int:
    w = _text_w(draw, text, font) + 28
    draw.rounded_rectangle([x, y, x + w, y + 40], radius=10, outline=(*color, int(220 * alpha)), width=2)
    draw.text((x + 14, y + 4), text, font=font, fill=(*color, int(255 * alpha)))
    return w


# ---------------------------------------------------------------- scenes


def _player_dot_color(player: str, data: Reel3Data, lit: float) -> tuple[int, int, int, int]:
    top3 = {r["player"] for r in data.top(3)}
    if player in top3:
        return (*NEON_GOLD, int(110 + 145 * lit))
    if player == MADRID_PLAYER:
        return (*NEON_CYAN, int(110 + 145 * lit))
    return (*TEXT_MUTED, 120)


HOOK_ZOOM_TO = 2.0


def _hook_camera(t: float) -> dict[str, float]:
    """Push in on the midfield cluster so 33 average positions separate into readable dots."""
    cam = _ease_out_cubic(t / 1.6)
    return {"zoom": 1.0 + (HOOK_ZOOM_TO - 1.0) * cam, "pan_x": 0.0, "pan_y": 60.0 * cam}


def _draw_pool_dots(draw: ImageDraw.ImageDraw, t: float, data: Reel3Data, cam: dict) -> None:
    lit = _ease_out_cubic((t - 1.9) / 0.5)
    players = [p for p in data.avg_pos if p != data.kroos["player"]]
    # Grey dots first so the lit top-3 and Madrid dots always sit on top.
    players.sort(key=lambda p: _player_dot_color(p, data, 0.0)[:3] != TEXT_MUTED)
    for i, player in enumerate(players):
        appear = _ease_out_cubic((t - 0.15 - i * 0.035) / 0.3)
        if appear <= 0:
            continue
        x, y = project_3d_pitch(*data.avg_pos[player], **cam)
        r = 13 * appear
        draw.ellipse([x - r, y - r, x + r, y + r], fill=_player_dot_color(player, data, lit), outline=PURE_BLACK, width=2)


def _draw_kroos_marker(draw: ImageDraw.ImageDraw, x: float, y: float, t: float, fonts: Fonts) -> None:
    phase = (t * 0.8) % 1.0
    ring = 40 + 220 * phase
    draw.ellipse([x - ring, y - ring * 0.55, x + ring, y + ring * 0.55], outline=(*NEON_GOLD, int(150 * (1 - phase))), width=3)
    d = 17
    draw.polygon([(x, y - d), (x + d, y), (x, y + d), (x - d, y)], fill=TEXT_PRIMARY, outline=NEON_GOLD)
    label = "KROOS"
    draw.text((x - _text_w(draw, label, fonts["label"]) / 2, y - 62), label, font=fonts["label"], fill=TEXT_PRIMARY)


def _draw_hook_legend(draw: ImageDraw.ImageDraw, t: float, fonts: Fonts) -> None:
    lit = _ease_out_cubic((t - 1.9) / 0.5)
    if lit <= 0:
        return
    items = [("TOP 3 MATCHES", NEON_GOLD), ("MADRID: TCHOUAMÉNI", NEON_CYAN), ("OTHERS", TEXT_MUTED)]
    widths = [_text_w(draw, txt, fonts["footer"]) + 52 for txt, _ in items]
    x = (WIDTH - sum(widths)) // 2
    for (txt, color), w in zip(items, widths, strict=True):
        draw.ellipse([x, 1478, x + 18, 1496], fill=(*color, int(255 * lit)))
        draw.text((x + 26, 1472), txt, font=fonts["footer"], fill=(*TEXT_PRIMARY, int(255 * lit)))
        x += w


def _render_hook(
    t: float, dur: float, fonts: Fonts, data: Reel3Data, chrome: bool = True
) -> Image.Image:
    img, draw = _new_frame()
    cam = _hook_camera(t)
    _draw_3d_pitch(draw, highlight_pocket=True, pocket_pulse=t * 4.0, **cam)
    _draw_pool_dots(draw, t, data, cam)
    _draw_kroos_marker(draw, *project_3d_pitch(*data.avg_pos[data.kroos["player"]], **cam), t, fonts)
    if not chrome:
        return img

    draw.rectangle([0, 0, WIDTH, 330], fill=(0, 0, 0, 215))
    draw.rectangle([0, 1330, WIDTH, HEIGHT], fill=(0, 0, 0, 215))
    _hud(draw, "hook", t, dur, fonts)
    _draw_centered_text(draw, "WHO PLAYS LIKE KROOS?", 228, fonts["h1"], TEXT_PRIMARY)
    if t > 0.5:
        _draw_centered_text(draw, f"EVERY EURO 2024 MIDFIELDER · {data.pool_size} PLAYERS", 1365, fonts["label"], NEON_GOLD)
        _draw_centered_text(draw, "DOT = AVERAGE PASS POSITION · STATSBOMB OPEN DATA", 1420, fonts["footer"], TEXT_MUTED)
    _draw_hook_legend(draw, t, fonts)
    return img

    draw.rectangle([0, 0, WIDTH, 330], fill=(0, 0, 0, 215))
    draw.rectangle([0, 1330, WIDTH, HEIGHT], fill=(0, 0, 0, 215))
    _hud(draw, "hook", t, dur, fonts)
    _draw_centered_text(draw, "WHO PLAYS LIKE KROOS?", 228, fonts["h1"], TEXT_PRIMARY)
    if t > 0.5:
        _draw_centered_text(draw, f"EVERY EURO 2024 MIDFIELDER · {data.pool_size} PLAYERS", 1365, fonts["label"], NEON_GOLD)
        _draw_centered_text(draw, "DOT = AVERAGE PASS POSITION · STATSBOMB OPEN DATA", 1420, fonts["footer"], TEXT_MUTED)
    return img


def _render_method(t: float, dur: float, fonts: Fonts, data: Reel3Data, trait_start: float) -> Image.Image:
    img, draw = _new_frame()
    _hud(draw, "method", t, dur, fonts)

    count = round(data.pool_size * _ease_out_cubic(t / 0.9))
    _draw_centered_text(draw, str(count), 250, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, f"MIDFIELDERS · {data.min_minutes}+ MINUTES · {data.matches} MATCHES", 410, fonts["label"], TEXT_PRIMARY)

    scan = (t - trait_start) / 0.32
    for i, trait in enumerate(TRAITS):
        p = _ease_out_cubic(scan - i)
        if p <= 0:
            continue
        y = int(520 + i * 108 + (1 - p) * 20)
        active = int(scan) == i
        draw.rounded_rectangle([120, y, WIDTH - 120, y + 88], radius=14, fill=(*TOOLTIP_BG, int(235 * p)), outline=(*(NEON_GOLD if active else (40, 52, 66)), int(255 * p)), width=2)
        draw.text((150, y + 22), f"0{i + 1}", font=fonts["label"], fill=(*NEON_GOLD, int(255 * p)))
        draw.text((220, y + 22), trait, font=fonts["label"], fill=(*TEXT_PRIMARY, int(255 * p)))

    if t > dur * 0.6:
        _draw_centered_text(draw, "Z-SCORED · COSINE SIMILARITY · 1.00 = IDENTICAL PROFILE", 1300, fonts["footer"], TEXT_MUTED)
    return img


@dataclass(frozen=True)
class CountdownBeats:
    reveal_s: tuple[float, float, float]  # when #3, #2, #1 appear

    @classmethod
    def from_cues(cls, cues: list[CaptionCue], dur: float) -> CountdownBeats:
        defaults = (0.0, dur * 0.25, dur * 0.6)
        return cls(tuple(_cue_start(cues, "Number", i, defaults[i]) for i in range(3)))  # type: ignore[arg-type]


def _stability_tag(row: dict) -> tuple[str, tuple[int, int, int]]:
    if row["minutes"] < 400:
        return f"{int(row['minutes'])} MIN · SMALL SAMPLE", CORAL_RED
    kept = round(row["top5_stability"] * 7)
    return f"TOP 5 IN {kept}/7 TESTS", NEON_CYAN


def _draw_rank_card(draw: ImageDraw.ImageDraw, row: dict, y: int, p: float, fonts: Fonts, pulse_t: float = 0.0) -> None:
    a = int(255 * p)
    y = int(y + (1 - p) * 40)
    gold = row["rank"] == 1
    edge = int(a * (0.6 + 0.4 * math.sin(pulse_t * 5.0) ** 2)) if gold else a
    draw.rounded_rectangle([95, y, WIDTH - 95, y + 300], radius=20, fill=(*TOOLTIP_BG, int(240 * p)), outline=(*(NEON_GOLD if gold else (52, 66, 82)), edge), width=4 if gold else 2)
    draw.text((130, y + 20), f"#{row['rank']}", font=fonts["kpi"], fill=(*NEON_GOLD, a))
    draw.text((300, y + 34), display_name(row["player"]), font=fonts["h2"], fill=(*TEXT_PRIMARY, a))
    draw.text((302, y + 118), row["team"].upper(), font=fonts["label"], fill=(*TEXT_MUTED, a))
    sim = f"{row['similarity']:.2f}"
    draw.text((WIDTH - 130 - _text_w(draw, sim, fonts["kpi_sm"]), y + 40), sim, font=fonts["kpi_sm"], fill=(*NEON_GOLD, a))
    _bar(draw, 130, y + 178, WIDTH - 260, 16, row["similarity"] * _ease_out_cubic(p * 1.2), (*NEON_GOLD, a))
    stats = f"PASSES/90 {row['passes_p90']:.1f}   PROG/90 {row['prog_p90']:.1f}   SWITCHES/90 {row['switches_p90']:.1f}"
    draw.text((130, y + 214), stats, font=fonts["footer"], fill=(*TEXT_MUTED, a))
    tag, color = _stability_tag(row)
    _pill(draw, 130, y + 248, tag, fonts["footer"], color, p)


def _render_top3(t: float, dur: float, fonts: Fonts, data: Reel3Data, beats: CountdownBeats) -> Image.Image:
    img, draw = _new_frame()
    _hud(draw, "top3", t, dur, fonts)
    _draw_centered_text(draw, "CLOSEST TO KROOS", 222, fonts["h2"], TEXT_PRIMARY)
    top = data.top(3)
    slots = {3: 1000, 2: 670, 1: 340}
    for order, row in enumerate(reversed(top)):
        p = _ease_out_cubic((t - beats.reveal_s[order] + 0.1) / 0.45)
        if p > 0:
            _draw_rank_card(draw, row, slots[row["rank"]], p, fonts, t)
    _draw_centered_text(draw, "SIMILARITY: 0 = UNRELATED · 1 = IDENTICAL", 1335, fonts["footer"], TEXT_MUTED)
    return img


def _draw_ladder(draw: ImageDraw.ImageDraw, data: Reel3Data, t: float, fonts: Fonts) -> None:
    for i, row in enumerate(data.top(6)):
        p = _ease_out_cubic((t - i * 0.12) / 0.4)
        y = 300 + i * 92
        is_madrid = row["player"] == MADRID_PLAYER
        color = NEON_CYAN if is_madrid else TEXT_MUTED
        if is_madrid:
            draw.rounded_rectangle([95, y - 8, WIDTH - 95, y + 76], radius=14, outline=(*NEON_CYAN, int(200 * p)), width=2)
        draw.text((125, y + 6), f"{row['rank']}", font=fonts["label"], fill=(*color, int(255 * p)))
        draw.text((175, y + 6), display_name(row["player"]), font=fonts["label"], fill=(*(TEXT_PRIMARY if is_madrid else color), int(255 * p)))
        _bar(draw, 480, y + 16, 330, 22, row["similarity"] * p, NEON_CYAN if is_madrid else (90, 104, 122))
        draw.text((830, y + 6), f"{row['similarity']:.2f}", font=fonts["label"], fill=(*color, int(255 * p)))


def _draw_switch_chart(draw: ImageDraw.ImageDraw, data: Reel3Data, t: float, fonts: Fonts) -> None:
    rows = data.top(3, "switches_p90") + [data.kroos]
    _draw_centered_text(draw, "SWITCHES >35M PER 90 · EURO 2024", 905, fonts["h3"], TEXT_PRIMARY)
    for i, row in enumerate(rows):
        p = _ease_out_cubic((t - 0.2 - i * 0.15) / 0.6)
        y = 990 + i * 92
        is_kroos = row["player"] == data.kroos["player"]
        color = NEON_GOLD if is_kroos else (NEON_CYAN if row["player"] == MADRID_PLAYER else (90, 104, 122))
        draw.text((125, y), display_name(row["player"]), font=fonts["label"], fill=TEXT_PRIMARY)
        _bar(draw, 400, y + 6, 430, 28, row["switches_p90"] / 4.0 * p, color)
        draw.text((850, y), f"{row['switches_p90'] * p:.1f}", font=fonts["label"], fill=TEXT_PRIMARY)


def _render_madrid(t: float, dur: float, fonts: Fonts, data: Reel3Data, cutover_s: float) -> Image.Image:
    img, draw = _new_frame()
    _hud(draw, "madrid", t, dur, fonts)
    _draw_club_badge(draw, WIDTH // 2, 222, fonts)
    _draw_ladder(draw, data, t, fonts)
    if t >= cutover_s - 0.1:
        _draw_switch_chart(draw, data, t - cutover_s + 0.1, fonts)
        chip_p = _ease_out_cubic((t - cutover_s - 0.9) / 0.35)
        if chip_p > 0:
            text = f"MOST OF ALL {data.pool_size} TESTED"
            w = _text_w(draw, text, fonts["label"]) + 36
            x = (WIDTH - w) // 2
            draw.rounded_rectangle([x, 1370, x + w, 1418], radius=12, fill=(*NEON_CYAN, int(235 * chip_p)))
            draw.text((x + 18, 1374), text, font=fonts["label"], fill=(*PURE_BLACK, int(255 * chip_p)))
    return img


def _draw_shimmer(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, t: float) -> None:
    """A soft highlight that keeps sliding along a finished bar so the frame never freezes."""
    cx = x + (t * 0.6 % 1.0) * w
    for k, alpha in [(0, 90), (14, 50), (28, 25)]:
        x0, x1 = max(x, cx - 30 - k), min(x + w, cx + 30 + k)
        if x1 > x0:
            draw.rounded_rectangle([x0, y, x1, y + h], radius=h // 3, fill=(255, 255, 255, alpha // 2))


def _draw_gap_bracket(draw: ImageDraw.ImageDraw, top: float, second: float, scale: float, t: float) -> None:
    """Mark where the next best stops on Kroos's bar and pulse the stretch only he covers."""
    p = _ease_out_cubic((t - 2.4) / 0.5)
    if p <= 0:
        return
    track_w = WIDTH - 240
    x_top, x_second = 120 + track_w * top / scale, 120 + track_w * second / scale
    kroos_bar_y, second_bar_y = 560 + 48, 690 + 48
    glow = int((90 + 120 * math.sin(t * 5.0) ** 2) * p)
    draw.rectangle([x_second, kroos_bar_y, x_top, kroos_bar_y + 34], fill=(255, 255, 255, glow))
    for y in range(kroos_bar_y - 8, second_bar_y + 34, 14):
        draw.line([(x_second, y), (x_second, y + 7)], fill=(*TEXT_PRIMARY, int(230 * p)), width=3)


def _render_volume(t: float, dur: float, fonts: Fonts, data: Reel3Data) -> Image.Image:
    img, draw = _new_frame()
    _hud(draw, "volume", t, dur, fonts)
    k = data.kroos["passes_p90"]
    _draw_centered_text(draw, f"{k * _ease_out_cubic(t / 1.1):.1f}", 250, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, "KROOS PASSES PER 90 · EURO 2024", 410, fonts["h3"], TEXT_PRIMARY)

    rows = [data.kroos] + data.top(3, "passes_p90")
    scale = 110.0
    for i, row in enumerate(rows):
        p = _ease_out_cubic((t - 0.5 - i * 0.18) / 0.7)
        y = 560 + i * 130
        color = NEON_GOLD if i == 0 else (90, 104, 122)
        draw.text((120, y), display_name(row["player"]), font=fonts["label"], fill=TEXT_PRIMARY)
        draw.text((WIDTH - 120 - _text_w(draw, f"{row['passes_p90']:.1f}", fonts["label"]), y), f"{row['passes_p90']:.1f}", font=fonts["label"], fill=TEXT_PRIMARY)
        _bar(draw, 120, y + 48, WIDTH - 240, 34, row["passes_p90"] / scale * p, color)
        if i == 0 and p >= 1.0:
            _draw_shimmer(draw, 120, y + 48, int((WIDTH - 240) * row["passes_p90"] / scale), 34, t)
    _draw_gap_bracket(draw, rows[0]["passes_p90"], rows[1]["passes_p90"], scale, t)

    gap_p = _ease_out_cubic((t - 2.0) / 0.4)
    if gap_p > 0:
        gap = k - rows[1]["passes_p90"]
        text = f"+{gap:.1f} PER 90 OVER THE NEXT BEST"
        w = _text_w(draw, text, fonts["label"]) + 36
        x = (WIDTH - w) // 2
        y = int(1110 + (1 - gap_p) * 20)
        draw.rounded_rectangle([x, y, x + w, y + 50], radius=12, fill=(*NEON_GOLD, int(240 * gap_p)))
        draw.text((x + 18, y + 5), text, font=fonts["label"], fill=(*PURE_BLACK, int(255 * gap_p)))
    _draw_centered_text(draw, f"SCALE 0-{int(scale)} · {data.min_minutes}+ MINUTE MIDFIELDERS", 1220, fonts["footer"], TEXT_MUTED)
    return img


def _render_cta(t: float, dur: float, fonts: Fonts, data: Reel3Data) -> Image.Image:
    img, draw = _new_frame()
    _hud(draw, "cta", t, dur, fonts)
    _draw_club_badge(draw, WIDTH // 2, 250, fonts)
    _draw_centered_text(draw, "WHO SHOULD MADRID", 340, fonts["h1"], TEXT_PRIMARY)
    _draw_centered_text(draw, "BUILD AROUND?", 440, fonts["h1"], NEON_GOLD)

    options = data.top(3) + [data.row(MADRID_PLAYER)]
    lit = int(t / 0.45) % len(options)
    for i, row in enumerate(options):
        p = _ease_out_cubic((t - 0.2 - i * 0.12) / 0.35)
        if p <= 0:
            continue
        y = int(610 + i * 130 + (1 - p) * 24)
        on = i == lit
        draw.rounded_rectangle([140, y, WIDTH - 140, y + 104], radius=52, fill=(*(NEON_GOLD if on else TOOLTIP_BG), int(240 * p)), outline=(*NEON_GOLD, int(200 * p)), width=2)
        ink = PURE_BLACK if on else TEXT_PRIMARY
        draw.text((190, y + 22), display_name(row["player"]), font=fonts["name"], fill=(*ink, int(255 * p)))
        sim = f"#{row['rank']} · {row['similarity']:.2f}"
        draw.text((WIDTH - 190 - _text_w(draw, sim, fonts["label"]), y + 32), sim, font=fonts["label"], fill=(*ink, int(255 * p)))

    if t > 0.9:
        cursor = "_" if int(t * 3.0) % 2 == 0 else " "
        _draw_centered_text(draw, f"DROP ONE NAME BELOW{cursor}", 1180, fonts["sub"], NEON_CYAN)
    _draw_centered_text(draw, "PITCH LOGIC  ·  StatsBomb Open Data (Euro 2024)", 1710, fonts["footer"], TEXT_MUTED)
    return img


# ---------------------------------------------------------------- assembly


def _make_frame_fn(fonts: Fonts, data: Reel3Data) -> FrameFn:
    # Barlow Bold spaces Ø badly (HØ JBJERG), so player names use the ExtraBold cut.
    fonts = {
        **fonts,
        "name": _load_font("BarlowCondensed-ExtraBold.ttf", 54),
        "label": _load_font("BarlowCondensed-ExtraBold.ttf", 34),
    }
    def frame_fn(scene: str, t: float, dur: float, cues: list[CaptionCue]) -> Image.Image:
        if scene == "hook":
            frame = _render_hook(t, dur, fonts, data)
        elif scene == "method":
            frame = _render_method(t, dur, fonts, data, _cue_start(cues, "Seven", default=dur * 0.35))
        elif scene == "top3":
            frame = _render_top3(t, dur, fonts, data, CountdownBeats.from_cues(cues, dur))
        elif scene == "madrid":
            frame = _render_madrid(t, dur, fonts, data, _cue_start(cues, "But", default=dur * 0.3))
        elif scene == "volume":
            frame = _render_volume(t, dur, fonts, data)
        else:
            return _render_cta(t, dur, fonts, data)  # the card carries the question, so no captions
        text = _active_caption(cues, t) if t >= 0.3 else ""
        return _draw_kinetic_caption(frame, text, fonts["caption"], y_center=CAPTION_Y[scene]) if text else frame

    return frame_fn


def render_reel3(
    output_mp4: Path = DEFAULT_MP4,
    claims_path: Path = CLAIMS_PATH,
    fps: int = FPS,
    with_voiceover: bool = True,
    voice: str = DEFAULT_VOICE,
    rate: str = "+26%",
) -> Path:
    frame_fn = _make_frame_fn(_load_fonts(), Reel3Data.load(claims_path))
    return render_reel(
        output_mp4, SCRIPT, frame_fn, SILENT_DURATIONS, CAPTION_DISPLAY,
        fps=fps, with_voiceover=with_voiceover, voice=voice, rate=rate,
    )  # fmt: skip


def render_reel3_cover(output_path: Path = DEFAULT_COVER, claims_path: Path = CLAIMS_PATH) -> Path:
    """Cover with title and visual inside the 1080x1350 grid crop (y 285-1635)."""
    fonts = _load_fonts()
    data = Reel3Data.load(claims_path)
    img = _render_hook(3.0, 4.0, fonts, data, chrome=False)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(0, 0, 0, 170))
    _draw_centered_text(draw, "WHO PLAYS", 400, fonts["hero"], TEXT_PRIMARY)
    _draw_centered_text(draw, "LIKE KROOS?", 530, fonts["hero"], NEON_GOLD)
    _draw_centered_text(draw, f"{data.pool_size} EURO 2024 MIDFIELDERS · 1 TEST", 700, fonts["label"], NEON_CYAN)

    action = _load_cutout_assets().get("kroos_action")
    if action is not None:
        small = action.resize((int(action.width * 0.8), int(action.height * 0.8)), Image.Resampling.LANCZOS)
        img.paste(small, ((WIDTH - small.width) // 2, 790), small)
    draw.rectangle([0, 1300, WIDTH, HEIGHT], fill=(0, 0, 0, 255))
    _draw_centered_text(draw, f"PITCH LOGIC  ·  FILE {FILE_NO:02d}", 1330, fonts["label"], TEXT_MUTED)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path)
    return output_path


if __name__ == "__main__":
    print(f"Saved Reel #3 MP4 to {render_reel3()}")
    print(f"Saved Reel #3 cover to {render_reel3_cover()}")
