"""Segédfüggvények: színek, betűtípus-keresés, slugify."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

_WINDOWS_FONT_DIR = Path("C:/Windows/Fonts")
_FONT_CANDIDATES = {
    False: ("segoeui.ttf", "Inter-Regular.ttf", "arial.ttf", "DejaVuSans.ttf", "Helvetica.ttc"),
    True: ("segoeuib.ttf", "Inter-Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"),
}
_LOCAL_FONT_DIRS = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts"),
)


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        raise ValueError(f"Érvénytelen szín: {value!r}")
    return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(color: str, other: str, ratio: float) -> tuple[int, int, int]:
    """Két hex szín keverése (ratio=0 -> color, 1 -> other)."""
    a, b = hex_to_rgb(color), hex_to_rgb(other)
    ratio = max(0.0, min(1.0, ratio))
    return tuple(round(a[i] + (b[i] - a[i]) * ratio) for i in range(3))  # type: ignore[return-value]


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = rgb
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def with_alpha(color: str, alpha: int) -> tuple[int, int, int, int]:
    r, g, b = hex_to_rgb(color)
    return (r, g, b, max(0, min(255, alpha)))


@lru_cache(maxsize=64)
def find_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Elérhető TrueType betűtípus, végső esetben a Pillow alap betűtípusa."""
    for directory in (_WINDOWS_FONT_DIR, *_LOCAL_FONT_DIRS):
        for name in _FONT_CANDIDATES[bold]:
            path = directory / name
            if path.is_file():
                try:
                    return ImageFont.truetype(str(path), max(6, int(size)))
                except OSError:
                    continue
    try:
        return ImageFont.load_default(size=max(6, int(size)))
    except TypeError:  # régebbi Pillow
        return ImageFont.load_default()


def slugify(text: str, fallback: str = "kep", max_length: int = 48) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:max_length].strip("-") or fallback)


def readable_text_color(background: str) -> str:
    r, g, b = hex_to_rgb(background)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return "#FFFFFF" if luminance < 0.55 else "#1B1F24"
