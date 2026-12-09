"""Small drawing helpers shared by the Reel #3 and #4 renderers."""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from football_analytics.reel_v6 import PURE_BLACK
from football_analytics.reel_video import HEIGHT, WIDTH

BAR_TRACK = (20, 28, 36)


def new_frame() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), PURE_BLACK)
    return img, ImageDraw.Draw(img, "RGBA")


def text_w(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> int:
    b = draw.textbbox((0, 0), text, font=font)
    return b[2] - b[0]


def bar(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, frac: float, color: tuple) -> None:
    """0-based horizontal bar: the track is the full scale, the fill is the value."""
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 3, fill=BAR_TRACK)
    fill = int(w * max(0.0, min(1.0, frac)))
    if fill > 8:
        draw.rounded_rectangle([x, y, x + fill, y + h], radius=h // 3, fill=color)


def pill(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font: ImageFont.ImageFont, color: tuple, alpha: float = 1.0) -> int:
    w = text_w(draw, text, font) + 28
    draw.rounded_rectangle([x, y, x + w, y + 40], radius=10, outline=(*color, int(220 * alpha)), width=2)
    draw.text((x + 14, y + 4), text, font=font, fill=(*color, int(255 * alpha)))
    return w
