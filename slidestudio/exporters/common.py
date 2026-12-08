"""Közös segédek az exportálókhoz."""

from __future__ import annotations

import base64
import html
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from ..models import Deck, Layout
from ..templates.themes import Theme
from ..utils import slugify

SLIDE_RATIO = 16 / 9
_MIME = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


@dataclass
class ExportResult:
    path: Path
    engine: str = ""
    note: str = ""

    def __str__(self) -> str:
        return str(self.path)


def escape(text: str) -> str:
    return html.escape(text or "", quote=True)


# ---------- vektoros PDF (WeasyPrint) ----------

_NO_WEASYPRINT = "A weasyprint nincs telepítve (pip install weasyprint)"


def _prepare_pango() -> None:
    """A fagyasztott build saját Pango-DLL-jeit és fontconfig-ját használja."""
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        return
    fonts = Path(bundle) / "etc" / "fonts"
    os.environ.setdefault("FONTCONFIG_PATH", str(fonts))
    os.environ.setdefault("FONTCONFIG_FILE", str(fonts / "fonts.conf"))


def write_pdf(document: str, destination: Path) -> str | None:
    """HTML dokumentumból PDF a WeasyPrint-tel.

    Siker esetén ``None``, különben a hiba magyar leírása (a hívó dönt a
    tartalékról: raszteres PDF vagy nyomtatható HTML).
    """
    _prepare_pango()
    try:
        from weasyprint import HTML  # type: ignore[import-not-found]

        HTML(string=document, base_url=str(destination.parent)).write_pdf(str(destination))
    except ImportError:
        return _NO_WEASYPRINT
    except Exception as exc:  # GTK hiány, betűtípus-hiba, stb.
        return f"A WeasyPrint nem használható ({exc.__class__.__name__})"
    if destination.is_file() and destination.stat().st_size > 0:
        return None
    return "A WeasyPrint nem írt fájlt"


def image_mime(path: Path) -> str:
    return _MIME.get(path.suffix.lower(), "image/webp")


def image_data_uri(path: str | Path | None) -> str:
    """Kép beágyazása base64 adat-URI-ként (önálló HTML/PDF-hez)."""
    if not path:
        return ""
    file_path = Path(path)
    if not file_path.is_file():
        return ""
    try:
        data = file_path.read_bytes()
    except OSError:
        return ""
    return f"data:{image_mime(file_path)};base64,{base64.b64encode(data).decode('ascii')}"


def safe_filename(name: str, extension: str) -> str:
    extension = extension if extension.startswith(".") else f".{extension}"
    return f"{slugify(name, fallback='diasor', max_length=60)}{extension}"


def theme_font(theme: Theme) -> str:
    """PPT-hez használt betűtípus-név (az első található család)."""
    first = theme.heading_font_stack.split(",")[0].strip()
    if "Semibold" in first:
        first = first.replace("Semibold", "").strip()
    return first or "Segoe UI"


def wrap_text_lines(text: str, font, max_width: float, measure) -> list[str]:
    """Egyszerű szó-tördelés a megadott mérőfüggvénnyel."""
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if measure(candidate, font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def strip_trailing_punctuation(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


# Az elrendezés szerinti időigény: cím/fejezet rövidebb, tartalmas/képes dia hosszabb.
_MINUTE_WEIGHTS: dict[Layout, float] = {
    Layout.TITLE: 0.5,
    Layout.SECTION: 0.5,
    Layout.CLOSING: 0.5,
    Layout.QUOTE: 0.8,
    Layout.CONTENT: 1.0,
    Layout.TWO_COLUMN: 1.0,
    Layout.IMAGE_LEFT: 1.15,
    Layout.IMAGE_RIGHT: 1.15,
}


def _minute_weight(slide) -> float:
    weight = _MINUTE_WEIGHTS.get(slide.layout, 1.0)
    if slide.questions:
        weight += 0.15
    return max(0.1, weight)


def slide_minutes(deck: Deck) -> list[int]:
    """A tanóra perceit diákra osztja (egész percek).

    A diánként kézzel beállított ``Slide.minutes`` felülírja az elrendezés
    szerinti becslést; a fennmaradó idő a többi dia közt oszlik el, a
    legnagyobb törtrészű diák kapják a plusz perceket. Ha a felülírt diák
    többre mennek, mint az órakeret, a többi dia 0 percet kap, és ha kevesebb
    perc marad, mint ahány szabad dia, mindegyik 1 percet kap.
    """
    slides = list(deck.slides or [])
    if not slides:
        return []

    # A Deck validátora 5–300 perc közé vágja az órakeretet, a Slide-é 0–120
    # közé a kézi értéket, ezért itt már nincs szükség külön tartománykezelésre.
    fixed = [max(0, int(slide.minutes)) for slide in slides]
    free = [index for index, value in enumerate(fixed) if value == 0]
    minutes = list(fixed)
    remaining = int(deck.lesson_minutes) - sum(fixed)
    if not free or remaining <= 0:
        # Nincs szabad dia, vagy a felülírt diák már kitöltik az órát.
        return minutes

    weights = [_minute_weight(slides[index]) for index in free]
    weight_sum = sum(weights)
    raw = {index: remaining * weight / weight_sum for index, weight in zip(free, weights)}
    # Legalább 1 perc jut minden szabad diára, akkor is, ha kevés az idő;
    # a maradékot a legnagyobb törtrészű diák kapják (largest remainder).
    for index in free:
        minutes[index] = max(1, int(raw[index]))
    left = remaining - sum(minutes[index] for index in free)
    if left > 0:
        order = sorted(free, key=lambda i: raw[i] - int(raw[i]), reverse=True)
        for index in order[:left]:
            minutes[index] += 1
    return minutes


__all__ = [
    "ExportResult",
    "SLIDE_RATIO",
    "escape",
    "image_data_uri",
    "image_mime",
    "safe_filename",
    "slide_minutes",
    "strip_trailing_punctuation",
    "theme_font",
    "wrap_text_lines",
]
