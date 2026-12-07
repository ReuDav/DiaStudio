"""Minimalista helyi placeholder kép, ha nincs letölthető fotó."""

from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

from ..templates.themes import Theme
from ..utils import find_font, hex_to_rgb, mix
from .optimizer import ImageAsset, suffix_for


def create_placeholder(
    destination: str | Path,
    theme: Theme,
    label: str = "",
    *,
    width: int = 1600,
    height: int = 900,
) -> ImageAsset:
    """Nyugodt, geometrikus placeholder: nincs szövegzaj, csak finom motívum."""
    destination = Path(destination)
    if destination.suffix.lower() not in (".webp", ".jpg", ".jpeg", ".png"):
        destination = destination.with_suffix(suffix_for("webp"))
    destination.parent.mkdir(parents=True, exist_ok=True)

    width, height = max(320, int(width)), max(180, int(height))
    image = Image.new("RGB", (width, height), hex_to_rgb(theme.surface))
    draw = ImageDraw.Draw(image, "RGBA")

    # Finom keret és akcentsáv – a lehető legkevesebb vizuális elem.
    frame = mix(theme.surface, theme.ink, 0.10)
    draw.rectangle([0, 0, width - 1, height - 1], outline=frame, width=max(1, width // 600))

    accent = hex_to_rgb(theme.accent)
    bar_x = int(width * 0.08)
    bar_y = int(height * 0.40)
    draw.rectangle(
        [bar_x, bar_y, bar_x + max(2, width // 260), bar_y + int(height * 0.20)],
        fill=accent,
    )

    # Nagy, halvány kör a jobb felső sarokban – dekoráció, nem zaj.
    circle_r = int(min(width, height) * 0.30)
    cx, cy = int(width * 0.82), int(height * 0.30)
    draw.ellipse(
        [cx - circle_r, cy - circle_r, cx + circle_r, cy + circle_r],
        outline=(*mix(theme.surface, theme.accent, 0.35), 90),
        width=max(1, width // 700),
    )

    title_font = find_font(max(14, int(height * 0.042)))
    small_font = find_font(max(11, int(height * 0.026)))

    caption = " ".join(textwrap.wrap((label or "Dia illusztráció").strip(), width=38)[:2])
    text_x = bar_x + max(8, width // 110)
    draw.text((text_x, bar_y - int(height * 0.06)), caption, font=title_font, fill=hex_to_rgb(theme.ink))
    draw.text(
        (text_x, bar_y + int(height * 0.24)),
        "HELYI ILLUSZTRÁCIÓ",
        font=small_font,
        fill=hex_to_rgb(theme.muted),
    )

    image.save(destination, format="WEBP", quality=88, method=6)
    return ImageAsset(
        path=destination,
        width=width,
        height=height,
        source="placeholder",
        author="DiaStudio",
        is_placeholder=True,
    )


__all__ = ["create_placeholder"]
