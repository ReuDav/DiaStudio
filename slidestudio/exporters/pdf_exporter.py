"""PDF exportáló: WeasyPrint, ha elérhető; egyébként Pillow-alapú raszter fallback.

A fallback szándékos: a WeasyPrint Windows-on GTK/Pango könyvtárakat igényel,
ezért egy friss telepítésen gyakran nem indul el. Ilyenkor minden dia
1280×720 px-es képként renderelődik és egy többoldalas PDF-be kerül.
A vektoros szöveg ilyenkor nem másolható, de a fájl mindig elkészül.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from ..models import Deck, Layout, Slide
from ..templates.themes import SlidePalette, Theme, slide_palette
from ..utils import find_font, hex_to_rgb
from .common import ExportResult, write_pdf
from .html_exporter import build_document

PAGE_W, PAGE_H = 1280, 720


class PdfExportError(RuntimeError):
    """A PDF elkészítése sikertelen."""


def export_pdf(deck: Deck, destination: str | Path, theme: Theme) -> ExportResult:
    destination = Path(destination)
    if destination.suffix.lower() != ".pdf":
        destination = destination.with_suffix(".pdf")
    destination.parent.mkdir(parents=True, exist_ok=True)

    error = write_pdf(build_document(deck, theme, print_mode=True), destination)
    if error is None:
        return ExportResult(path=destination, engine="weasyprint")

    try:
        _raster_pdf(deck, destination, theme)
    except Exception as exc:
        raise PdfExportError(f"PDF export sikertelen: {exc}") from exc

    return ExportResult(
        path=destination,
        engine="pillow",
        note=f"{error}, ezért raszteres PDF készült (Pillow); a szöveg nem másolható.",
    )


# ---------- Pillow fallback ----------


def _raster_pdf(deck: Deck, destination: Path, theme: Theme) -> None:
    pages = [
        render_slide_image(deck, slide, index, len(deck.slides), theme)
        for index, slide in enumerate(deck.slides)
    ]
    if not pages:
        raise PdfExportError("Nincs exportálható dia.")
    pages[0].save(
        destination,
        format="PDF",
        save_all=True,
        append_images=pages[1:],
        resolution=150.0,
    )


def render_slide_image(
    deck: Deck, slide: Slide, index: int, total: int, theme: Theme
) -> Image.Image:
    palette = slide_palette(theme, slide)
    image = Image.new("RGB", (PAGE_W, PAGE_H), hex_to_rgb(palette.background))
    draw = ImageDraw.Draw(image)
    margin_x, margin_y = 84, 66
    width = PAGE_W - 2 * margin_x
    ink = hex_to_rgb(palette.ink)
    muted = hex_to_rgb(palette.muted)
    accent = hex_to_rgb(palette.accent)

    def title_font(size: int):
        return find_font(size, bold=True)

    def body_font(size: int):
        return find_font(size, bold=False)

    if slide.layout is Layout.TITLE:
        # Vázlatpontokkal feljebb kezdünk, hogy a felsorolás is kiférjen.
        y = 110 if slide.bullets else 214
        draw.rectangle([margin_x, y, margin_x + 56, y + 5], fill=accent)
        y += 44
        y = _draw_paragraph(draw, slide.title, title_font(52), margin_x, y, width - 120, ink, 1.12)
        if deck.subtitle:
            y = _draw_paragraph(draw, deck.subtitle, body_font(24), margin_x, y + 24, width - 180, muted, 1.35)
        if deck.author:
            y = _draw_paragraph(draw, deck.author, body_font(16), margin_x, y + 26, width - 180, muted, 1.3)
        _draw_bullets(draw, slide.bullets, body_font(19), margin_x, y + 30, width - 180, ink, accent)

    elif slide.layout is Layout.SECTION:
        several = len(slide.bullets) > 1
        y = 120 if several else 250
        _draw_paragraph(draw, f"{index + 1:02d}", title_font(16), margin_x, y, width, accent, 1.2)
        y += 42
        draw.rectangle([margin_x, y, margin_x + 56, y + 5], fill=accent)
        y += 38
        title_end = _draw_paragraph(draw, slide.title, title_font(44), margin_x, y, width - 160, ink, 1.15)
        if several:
            _draw_bullets(draw, slide.bullets, body_font(19), margin_x, title_end + 30, width - 180, ink, accent)
        elif slide.bullets:
            _draw_paragraph(draw, slide.bullets[0], body_font(19), margin_x, y + 130, width - 220, muted, 1.4)

    elif slide.layout is Layout.QUOTE:
        _draw_paragraph(draw, "\u201c", title_font(72), margin_x, 148, 80, accent, 1.0)
        quote_text = " ".join(slide.bullets) or slide.notes or slide.title
        _draw_paragraph(draw, quote_text, body_font(32), margin_x, 268, width - 140, ink, 1.32)
        _draw_paragraph(draw, slide.title, body_font(16), margin_x, 560, width - 140, muted, 1.3)

    elif slide.layout is Layout.CLOSING:
        several = len(slide.bullets) > 1
        y = 120 if several else 286
        draw.rectangle([margin_x, y, margin_x + 56, y + 5], fill=accent)
        y += 40
        y = _draw_paragraph(draw, slide.title, title_font(46), margin_x, y, width - 140, ink, 1.15)
        if several:
            y = _draw_bullets(draw, slide.bullets, body_font(19), margin_x, y + 30, width - 180, ink, accent)
        elif slide.bullets:
            y = _draw_paragraph(draw, slide.bullets[0], body_font(19), margin_x, y + 22, width - 220, muted, 1.4)
        if deck.author:
            _draw_paragraph(draw, deck.author, body_font(16), margin_x, y + 34, width - 220, muted, 1.3)

    elif slide.layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
        image_w, image_h = 470, 520
        if slide.layout is Layout.IMAGE_LEFT:
            image_x, text_x = margin_x, margin_x + image_w + 56
        else:
            image_x, text_x = PAGE_W - margin_x - image_w, margin_x
        text_w = width - image_w - 56
        _draw_image_box(
            image,
            slide.image_path,
            palette,
            (image_x, margin_y + 32, image_w, image_h),
            contain=str(slide.image_fit) == "contain",
        )
        y = 214
        y = _draw_paragraph(draw, slide.title, title_font(34), text_x, y, text_w, ink, 1.18)
        _draw_bullets(draw, slide.bullets, body_font(19), text_x, y + 34, text_w, ink, accent)

    elif slide.layout is Layout.TWO_COLUMN:
        draw.rectangle([margin_x, margin_y, margin_x + 50, margin_y + 4], fill=accent)
        y = _draw_paragraph(draw, slide.title, title_font(38), margin_x, margin_y + 32, width - 120, ink, 1.15)
        gap = 56
        column_w = (width - gap) // 2
        half = (len(slide.bullets) + 1) // 2
        _draw_bullets(draw, slide.bullets[:half], body_font(19), margin_x, y + 42, column_w, ink, accent)
        _draw_bullets(
            draw,
            slide.bullets[half:],
            body_font(19),
            margin_x + column_w + gap,
            y + 42,
            column_w,
            ink,
            accent,
        )

    else:
        draw.rectangle([margin_x, margin_y, margin_x + 50, margin_y + 4], fill=accent)
        y = _draw_paragraph(draw, slide.title, title_font(38), margin_x, margin_y + 32, width - 120, ink, 1.15)
        _draw_bullets(draw, slide.bullets, body_font(21), margin_x, y + 42, width - 200, ink, accent)

    _draw_paragraph(
        draw,
        f"{index + 1} / {total}",
        body_font(13),
        PAGE_W - margin_x - 90,
        PAGE_H - 42,
        90,
        muted,
        1.2,
    )
    return image


def _draw_image_box(
    image: Image.Image,
    path: str | None,
    palette: SlidePalette,
    box,
    *,
    contain: bool = False,
) -> None:
    x, y, w, h = (int(v) for v in box)
    draw = ImageDraw.Draw(image)
    if not path or not Path(path).is_file():
        draw.rectangle([x, y, x + w, y + h], fill=hex_to_rgb(palette.surface))
        draw.rectangle([x, y, x + 3, y + h], fill=hex_to_rgb(palette.accent))
        return
    try:
        with Image.open(path) as source:
            if contain:
                draw.rectangle([x, y, x + w, y + h], fill=hex_to_rgb(palette.surface))
                fitted = ImageOps.contain(
                    source.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS
                )
                image.paste(fitted, (x + (w - fitted.width) // 2, y + (h - fitted.height) // 2))
            else:
                fitted = ImageOps.fit(
                    source.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS
                )
                image.paste(fitted, (x, y))
    except OSError:
        draw.rectangle([x, y, x + w, y + h], fill=hex_to_rgb(palette.surface))


def _draw_paragraph(
    draw: ImageDraw.ImageDraw,
    text: str,
    font,
    x: int,
    y: int,
    max_width: int,
    color: tuple[int, int, int],
    line_spacing: float = 1.3,
) -> int:
    """Szöveg tördelése és kirajzolása; visszaadja a következő y-t."""
    lines = _wrap(draw, text, font, max_width)
    ascent, descent = font.getmetrics()
    line_height = int((ascent + descent) * line_spacing)
    for line in lines:
        draw.text((x, y), line, font=font, fill=color)
        y += line_height
    return y


def _draw_bullets(
    draw: ImageDraw.ImageDraw,
    bullets: list[str],
    font,
    x: int,
    y: int,
    max_width: int,
    color: tuple[int, int, int],
    accent: tuple[int, int, int],
) -> int:
    """Felsorolás kirajzolása; visszaadja a következő y-t."""
    ascent, descent = font.getmetrics()
    line_height = int((ascent + descent) * 1.32)
    for bullet in bullets:
        draw.rectangle([x, y + int(line_height * 0.45), x + 12, y + int(line_height * 0.45) + 2], fill=accent)
        y = _draw_paragraph(draw, bullet, font, x + 26, y, max_width - 26, color, 1.32)
        y += int(line_height * 0.45)
    return y


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


__all__ = ["export_pdf", "PdfExportError", "render_slide_image"]
