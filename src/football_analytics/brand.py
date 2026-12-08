"""Generate the Pitch Logic brand mark (SVG + 1080x1080 Instagram avatar PNG)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
BRAND_DIR = ROOT / "assets" / "brand"
FONTS_DIR = ROOT / "assets" / "fonts"

BG = (10, 14, 18)
PITCH_LINE = (42, 58, 74)
TEXT_PRIMARY = (248, 250, 252)
ACCENT_CYAN = (34, 211, 238)
ACCENT_GOLD = (250, 204, 21)

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <rect width="512" height="512" rx="96" fill="#0A0E12"/>
  <!-- Minimal tactical pitch frame -->
  <rect x="76" y="76" width="360" height="360" rx="28" fill="#101820" stroke="#2A3A4A" stroke-width="6"/>
  <line x1="76" y1="256" x2="436" y2="256" stroke="#2A3A4A" stroke-width="5"/>
  <circle cx="256" cy="256" r="64" fill="none" stroke="#2A3A4A" stroke-width="5"/>
  <!-- Highlighted Left Half-Space ("Logic") pocket -->
  <rect x="118" y="152" width="94" height="208" rx="14" fill="#22D3EE" fill-opacity="0.14" stroke="#22D3EE" stroke-width="4"/>
  <!-- Rising pass-trajectory / data vector forming dynamic diagonal -->
  <line x1="165" y1="316" x2="262" y2="232" stroke="#22D3EE" stroke-width="14" stroke-linecap="round"/>
  <line x1="262" y1="232" x2="364" y2="148" stroke="#FACC15" stroke-width="14" stroke-linecap="round"/>
  <!-- Nodes -->
  <circle cx="165" cy="316" r="18" fill="#0A0E12" stroke="#22D3EE" stroke-width="8"/>
  <circle cx="262" cy="232" r="16" fill="#22D3EE"/>
  <circle cx="364" cy="148" r="22" fill="#FACC15"/>
  <circle cx="364" cy="148" r="9" fill="#0A0E12"/>
</svg>
"""


def _load_font(filename: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = FONTS_DIR / filename
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def generate_pitch_logic_brand(brand_dir: Path = BRAND_DIR) -> tuple[Path, Path]:
    """Export pitch_logic_logo.svg and a crisp 1080x1080 Instagram avatar PNG."""
    brand_dir.mkdir(parents=True, exist_ok=True)
    svg_path = brand_dir / "pitch_logic_logo.svg"
    svg_path.write_text(LOGO_SVG, encoding="utf-8")

    # Supersample at 2160x2160 -> downscale to 1080x1080 for razor-sharp antialiased edges.
    s = 2160
    img = Image.new("RGB", (s, s), BG)
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle outer tactical pitch frame (keeps clear inside IG circular avatar crop!)
    pad = 360
    p0, p1 = pad, s - pad
    draw.rounded_rectangle([p0, p0, p1, p1], radius=96, fill=(16, 24, 32), outline=PITCH_LINE, width=14)
    mid = s // 2
    draw.line([(p0, mid), (p1, mid)], fill=PITCH_LINE, width=10)
    rc = 220
    draw.ellipse([mid - rc, mid - rc, mid + rc, mid + rc], outline=PITCH_LINE, width=10)

    # Translucent cyan half-space pocket
    draw.rounded_rectangle(
        [p0 + 140, p0 + 230, p0 + 490, p1 - 260],
        radius=44,
        fill=(*ACCENT_CYAN, 36),
        outline=(*ACCENT_CYAN, 170),
        width=10,
    )

    # Rising pass-vector / data signal
    pt1 = (p0 + 315, p1 - 400)
    pt2 = (mid + 30, mid - 70)
    pt3 = (p1 - 240, p0 + 250)

    # Subtle glow behind trajectories
    draw.line([pt1, pt2], fill=(*ACCENT_CYAN, 65), width=64)
    draw.line([pt2, pt3], fill=(*ACCENT_GOLD, 65), width=64)
    draw.line([pt1, pt2], fill=(*ACCENT_CYAN, 255), width=36)
    draw.line([pt2, pt3], fill=(*ACCENT_GOLD, 255), width=36)

    # Arrowhead at pt3
    angle = math.atan2(pt3[1] - pt2[1], pt3[0] - pt2[0])
    hlen = 90
    a1, a2 = angle + math.pi * 0.80, angle - math.pi * 0.80
    draw.polygon(
        [
            pt3,
            (pt3[0] + hlen * math.cos(a1), pt3[1] + hlen * math.sin(a1)),
            (pt3[0] + hlen * math.cos(a2), pt3[1] + hlen * math.sin(a2)),
        ],
        fill=(*ACCENT_GOLD, 255),
    )

    # Anchor nodes
    draw.ellipse([pt1[0] - 52, pt1[1] - 52, pt1[0] + 52, pt1[1] + 52], fill=BG, outline=ACCENT_CYAN, width=22)
    draw.ellipse([pt2[0] - 42, pt2[1] - 42, pt2[0] + 42, pt2[1] + 42], fill=ACCENT_CYAN)

    # Wordmark cleanly below pitch mark (inside IG circle safe zone)
    f_title = _load_font("BarlowCondensed-ExtraBold.ttf", 210)
    b1 = draw.textbbox((0, 0), "PITCH", font=f_title)
    b2 = draw.textbbox((0, 0), "LOGIC", font=f_title)
    w1, w2 = b1[2] - b1[0], b2[2] - b2[0]
    gap = 36
    x_start = (s - (w1 + gap + w2)) // 2
    y_word = p1 + 55
    draw.text((x_start, y_word), "PITCH", font=f_title, fill=TEXT_PRIMARY)
    draw.text((x_start + w1 + gap, y_word), "LOGIC", font=f_title, fill=ACCENT_GOLD)

    avatar = img.resize((1080, 1080), Image.Resampling.LANCZOS)
    png_path = brand_dir / "pitch_logic_avatar_1080.png"
    avatar.save(png_path)
    return svg_path, png_path


if __name__ == "__main__":
    svg, png = generate_pitch_logic_brand()
    print(f"Saved Pitch Logic brand assets:\n - {svg}\n - {png}")
