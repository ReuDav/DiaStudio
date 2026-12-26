"""PDF exportáló: WeasyPrint, ha elérhető; egyébként Pillow-alapú raszter fallback.

A fallback szándékos: a WeasyPrint Windows-on GTK/Pango könyvtárakat igényel,
ezért egy friss telepítésen gyakran nem indul el. Ilyenkor minden dia
1280×720 px-es képként renderelődik és egy többoldalas PDF-be kerül.
A vektoros szöveg ilyenkor nem másolható, de a fájl mindig elkészül.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from .. import slide_plan as sp
from ..errors import friendly_error
from ..credits import with_credits
from ..models import Deck, Layout, Slide
from ..slide_plan import Block, FlowStyle, Step, flow, plan_slide
from ..templates.themes import SlidePalette, Theme, slide_palette
from ..utils import find_font, hex_to_rgb
from .common import ExportResult, write_pdf
from .html_exporter import build_document

PAGE_W, PAGE_H = 1280, 720
MARGIN_X = 84
IMAGE_BOX = (470, 520)
IMAGE_GAP = COLUMN_GAP = 56

_POINTS = Step(19, gap=30, inset=180)
_HEAD_RULE = Step(50, at=66, height=4)
_HEAD_TITLE = Step(38, at=98, inset=120, bold=True, line_gap=1.15)
_IMAGE = FlowStyle(
    0,
    {
        sp.IMAGE: Step(at=98),
        sp.TITLE: Step(34, at=214, bold=True, line_gap=1.18),
        sp.BULLETS: Step(19, gap=34),
    },
)

_STYLES: dict[Layout, FlowStyle] = {
    Layout.TITLE: FlowStyle(
        214,
        {
            sp.RULE: Step(56, at=0, height=5),
            sp.TITLE: Step(52, at=44, inset=120, bold=True, line_gap=1.12),
            sp.SUBTITLE: Step(24, gap=24, inset=180, color="muted", line_gap=1.35),
            sp.AUTHOR: Step(16, gap=26, inset=180, color="muted", line_gap=1.3),
            sp.BULLETS: _POINTS,
        },
        raised_top=110,
    ),
    Layout.SECTION: FlowStyle(
        250,
        {
            sp.NUMBER: Step(16, at=0, color="accent", bold=True, line_gap=1.2),
            sp.RULE: Step(56, at=42, height=5),
            sp.TITLE: Step(44, at=80, inset=160, bold=True, line_gap=1.15),
            sp.LEDE: Step(19, at=210, inset=220, color="muted", line_gap=1.4),
            sp.BULLETS: _POINTS,
        },
        raised_top=120,
    ),
    Layout.QUOTE: FlowStyle(
        148,
        {
            sp.QUOTE_MARK: Step(72, at=0, color="accent", bold=True, line_gap=1.0),
            sp.QUOTE: Step(32, at=120, inset=140, line_gap=1.32),
            sp.SOURCE: Step(16, at=412, inset=140, color="muted", line_gap=1.3),
        },
    ),
    Layout.CLOSING: FlowStyle(
        286,
        {
            sp.RULE: Step(56, at=0, height=5),
            sp.TITLE: Step(46, at=40, inset=140, bold=True, line_gap=1.15),
            sp.LEDE: Step(19, gap=22, inset=220, color="muted", line_gap=1.4),
            sp.BULLETS: _POINTS,
            sp.AUTHOR: Step(16, gap=34, inset=220, color="muted", line_gap=1.3),
        },
        raised_top=120,
    ),
    Layout.IMAGE_LEFT: _IMAGE,
    Layout.IMAGE_RIGHT: _IMAGE,
    Layout.TWO_COLUMN: FlowStyle(
        0,
        {sp.RULE: _HEAD_RULE, sp.TITLE: _HEAD_TITLE, sp.COLUMNS: Step(19, gap=42)},
    ),
    Layout.CONTENT: FlowStyle(
        0,
        {
            sp.RULE: _HEAD_RULE,
            sp.TITLE: _HEAD_TITLE,
            sp.BULLETS: Step(21, gap=42, inset=200),
        },
    ),
}


class PdfExportError(RuntimeError):
    """A PDF elkészítése sikertelen."""


def export_pdf(deck: Deck, destination: str | Path, theme: Theme) -> ExportResult:
    destination = Path(destination)
    if destination.suffix.lower() != ".pdf":
        destination = destination.with_suffix(".pdf")
    destination.parent.mkdir(parents=True, exist_ok=True)

    deck = with_credits(deck)
    error = write_pdf(build_document(deck, theme, print_mode=True), destination)
    if error is None:
        return ExportResult(path=destination, engine="weasyprint")

    try:
        _raster_pdf(deck, destination, theme)
    except Exception as exc:
        raise PdfExportError(friendly_error(exc)) from exc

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
    margin_x = MARGIN_X
    width = PAGE_W - 2 * margin_x
    colors = {
        name: hex_to_rgb(getattr(palette, name)) for name in ("ink", "muted", "accent")
    }
    ink, muted, accent = colors["ink"], colors["muted"], colors["accent"]
    plan = plan_slide(slide, deck, index)
    x = margin_x
    if sp.IMAGE in plan.roles:
        image_w, image_h = IMAGE_BOX
        image_x = margin_x if plan.image_left else PAGE_W - margin_x - image_w
        x += image_w + IMAGE_GAP if plan.image_left else 0
        width -= image_w + IMAGE_GAP

    def paint(block: Block, step: Step, top: int) -> int:
        room = width - step.inset
        if block.role == sp.RULE:
            draw.rectangle([x, top, x + step.size, top + step.height], fill=accent)
            return top
        if block.role == sp.IMAGE:
            _draw_image_box(
                image,
                slide.image_path,
                palette,
                (image_x, top, image_w, image_h),
                contain=str(slide.image_fit) == "contain",
            )
            return top
        font = find_font(step.size, bold=step.bold)
        if block.role == sp.BULLETS:
            return _draw_bullets(draw, list(block.items), font, x, top, room, ink, accent)
        if block.role == sp.COLUMNS:
            column_w = (width - COLUMN_GAP) // 2
            return max(
                _draw_bullets(
                    draw,
                    list(items),
                    font,
                    x + column * (column_w + COLUMN_GAP),
                    top,
                    column_w,
                    ink,
                    accent,
                )
                for column, items in enumerate(block.columns)
            )
        return _draw_paragraph(
            draw, block.text, font, x, top, room, colors[step.color], step.line_gap
        )

    for _ in flow(plan, _STYLES[slide.layout], paint):
        pass

    _draw_paragraph(
        draw,
        f"{index + 1} / {total}",
        find_font(13),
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
