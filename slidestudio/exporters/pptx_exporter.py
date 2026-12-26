"""PPTX exportáló (python-pptx) – minimalista, bőséges margókkal."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from ..models import Deck, Layout, Slide
from ..templates.themes import Theme, slide_palette
from ..utils import hex_to_rgb, mix
from .common import ExportResult, theme_font

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN_X = Inches(0.95)
MARGIN_TOP = Inches(0.85)
MARGIN_BOTTOM = Inches(0.72)
CONTENT_W = SLIDE_W - 2 * MARGIN_X
IMAGE_W = Inches(5.75)
GAP = Inches(0.55)

# A python-pptx nem ismeri a WEBP-t, ezért azt ideiglenes JPEG-gé alakítjuk.
_PPTX_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff"}


class PptxExportError(RuntimeError):
    """A PPTX elkészítése sikertelen."""


def export_pptx(deck: Deck, destination: str | Path, theme: Theme) -> ExportResult:
    destination = Path(destination)
    if destination.suffix.lower() != ".pptx":
        destination = destination.with_suffix(".pptx")
    destination.parent.mkdir(parents=True, exist_ok=True)

    try:
        presentation = Presentation()
        presentation.slide_width = SLIDE_W
        presentation.slide_height = SLIDE_H
        builder = _PptxBuilder(presentation, deck, theme)
        builder.build()
        presentation.save(str(destination))
    except Exception as exc:  # python-pptx sokféle hibát dobhat
        raise PptxExportError(f"PPTX export sikertelen: {exc}") from exc

    return ExportResult(path=destination, engine="python-pptx")


class _PptxBuilder:
    def __init__(self, presentation: Presentation, deck: Deck, theme: Theme) -> None:
        self.prs = presentation
        self.deck = deck
        self.theme = theme
        self.font = theme_font(theme)
        self.accent = self._rgb(theme.accent)
        self.ink = self._rgb(theme.ink)
        self.muted = self._rgb(theme.muted)
        self.background = self._rgb(theme.background)
        self.surface = self._rgb(theme.surface)

    # ---------- alap ----------

    def build(self) -> None:
        total = len(self.deck.slides)
        for index, slide_model in enumerate(self.deck.slides):
            slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])
            self._render(slide, slide_model, index, total)
            if slide_model.notes:
                slide.notes_slide.notes_text_frame.text = slide_model.notes

    def _render(self, slide, model: Slide, index: int, total: int) -> None:
        palette = slide_palette(self.theme, model)
        self.background = self._rgb(palette.background)
        self.surface = self._rgb(palette.surface)
        self.ink = self._rgb(palette.ink)
        self.muted = self._rgb(palette.muted)
        self.accent = self._rgb(palette.accent)

        background = slide.background.fill
        background.solid()
        background.fore_color.rgb = self.background

        if model.layout is Layout.TITLE:
            self._title_slide(slide, model)
        elif model.layout is Layout.SECTION:
            self._section_slide(slide, model, index)
        elif model.layout is Layout.QUOTE:
            self._quote_slide(slide, model)
        elif model.layout is Layout.CLOSING:
            self._closing_slide(slide, model)
        elif model.layout is Layout.TWO_COLUMN:
            self._columns_slide(slide, model)
        elif model.layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
            self._image_slide(slide, model)
        else:
            self._content_slide(slide, model)
        self._page_number(slide, index + 1, total)

    # ---------- elrendezések ----------

    def _title_slide(self, slide, model: Slide) -> None:
        # Vázlatpontokkal feljebb kezdünk, hogy a felsorolás is kiférjen.
        top = Inches(1.0) if model.bullets else Inches(2.45)
        self._rule(slide, MARGIN_X, top, Inches(0.56), Pt(3))
        self._text(
            slide,
            model.title,
            MARGIN_X,
            top + Inches(0.32),
            Inches(9.8),
            Inches(1.7),
            40,
            self.ink,
            bold=True,
        )
        if self.deck.subtitle:
            self._text(
                slide,
                self.deck.subtitle,
                MARGIN_X,
                top + Inches(2.02),
                Inches(8.4),
                Inches(0.8),
                18,
                self.muted,
            )
        self._bullets(
            slide,
            model.bullets,
            MARGIN_X,
            top + Inches(2.8 if self.deck.subtitle else 2.05),
            Inches(10.4),
            Inches(2.7),
            16,
            space_after=7,
        )
        if self.deck.author:
            self._text(
                slide,
                self.deck.author,
                MARGIN_X,
                top + Inches(5.6 if model.bullets else 2.82),
                Inches(8.4),
                Inches(0.5),
                12,
                self.muted,
            )

    def _section_slide(self, slide, model: Slide, index: int) -> None:
        several = len(model.bullets) > 1
        lift = Inches(1.3) if several else Inches(0)
        self._text(
            slide,
            f"{index + 1:02d}",
            MARGIN_X,
            Inches(2.05) - lift,
            Inches(2.0),
            Inches(0.4),
            13,
            self.accent,
            bold=True,
        )
        self._rule(slide, MARGIN_X, Inches(2.55) - lift, Inches(0.56), Pt(3))
        self._text(
            slide,
            model.title,
            MARGIN_X,
            Inches(2.95) - lift,
            Inches(10.4),
            Inches(2.6),
            34,
            self.ink,
            bold=True,
        )
        if several:
            self._bullets(
                slide,
                model.bullets,
                MARGIN_X,
                Inches(3.2),
                Inches(10.4),
                Inches(3.2),
                16,
                space_after=8,
            )
        elif model.bullets:
            self._text(
                slide,
                model.bullets[0],
                MARGIN_X,
                Inches(5.1),
                Inches(9.5),
                Inches(0.8),
                15,
                self.muted,
            )

    def _content_slide(self, slide, model: Slide) -> None:
        self._rule(slide, MARGIN_X, MARGIN_TOP, Inches(0.5), Pt(2.5))
        self._text(
            slide,
            model.title,
            MARGIN_X,
            MARGIN_TOP + Inches(0.18),
            CONTENT_W,
            Inches(1.0),
            30,
            self.ink,
            bold=True,
        )
        self._bullets(
            slide,
            model.bullets,
            MARGIN_X,
            MARGIN_TOP + Inches(1.45),
            Inches(10.3),
            Inches(4.2),
            17,
        )

    def _image_slide(self, slide, model: Slide) -> None:
        image_left = model.layout is Layout.IMAGE_LEFT
        image_x = MARGIN_X if image_left else SLIDE_W - MARGIN_X - IMAGE_W
        text_x = MARGIN_X + (IMAGE_W + GAP if image_left else 0)
        text_w = CONTENT_W - IMAGE_W - GAP
        image_h = SLIDE_H - MARGIN_TOP - Inches(0.55)

        if model.image_path and Path(model.image_path).is_file():
            self._picture_fill(
                slide,
                Path(model.image_path),
                image_x,
                MARGIN_TOP,
                IMAGE_W,
                image_h,
                contain=str(model.image_fit) == "contain",
            )
        else:
            self._box(slide, image_x, MARGIN_TOP, IMAGE_W, image_h, self.surface)
            self._rule(slide, image_x, MARGIN_TOP, Pt(3), image_h)

        top = Inches(2.25)
        self._text(
            slide,
            model.title,
            text_x,
            top,
            text_w,
            Inches(1.4),
            26,
            self.ink,
            bold=True,
        )
        self._bullets(
            slide,
            model.bullets,
            text_x,
            top + Inches(1.6),
            text_w,
            Inches(3.0),
            15,
            space_after=11,
        )

    def _columns_slide(self, slide, model: Slide) -> None:
        self._rule(slide, MARGIN_X, MARGIN_TOP, Inches(0.5), Pt(2.5))
        self._text(
            slide,
            model.title,
            MARGIN_X,
            MARGIN_TOP + Inches(0.18),
            CONTENT_W,
            Inches(1.0),
            30,
            self.ink,
            bold=True,
        )
        gap = Inches(0.6)
        column_w = (CONTENT_W - gap) / 2
        half = (len(model.bullets) + 1) // 2
        for column, bullets in enumerate(
            (model.bullets[:half], model.bullets[half:])
        ):
            self._bullets(
                slide,
                bullets,
                MARGIN_X + column * (column_w + gap),
                MARGIN_TOP + Inches(1.45),
                column_w,
                Inches(4.2),
                16,
            )

    def _quote_slide(self, slide, model: Slide) -> None:
        self._text(
            slide,
            "\u201c",
            MARGIN_X,
            Inches(1.75),
            Inches(1.2),
            Inches(0.9),
            54,
            self.accent,
            bold=True,
        )
        quote_text = " ".join(model.bullets) or model.notes or model.title
        self._text(
            slide,
            quote_text,
            MARGIN_X,
            Inches(2.7),
            Inches(9.8),
            Inches(2.9),
            26,
            self.ink,
            line_spacing=1.25,
        )
        self._text(
            slide,
            model.title,
            MARGIN_X,
            Inches(5.75),
            Inches(9.8),
            Inches(0.5),
            12,
            self.muted,
        )

    def _closing_slide(self, slide, model: Slide) -> None:
        several = len(model.bullets) > 1
        top = Inches(1.2) if several else Inches(2.85)
        self._rule(slide, MARGIN_X, top, Inches(0.56), Pt(3))
        self._text(
            slide,
            model.title,
            MARGIN_X,
            top + Inches(0.32),
            Inches(9.8),
            Inches(1.2),
            34,
            self.ink,
            bold=True,
        )
        if several:
            self._bullets(
                slide,
                model.bullets,
                MARGIN_X,
                top + Inches(1.95),
                Inches(10.4),
                Inches(3.3),
                16,
                space_after=8,
            )
        elif model.bullets:
            self._text(
                slide,
                model.bullets[0],
                MARGIN_X,
                top + Inches(1.42),
                Inches(8.6),
                Inches(0.7),
                15,
                self.muted,
            )
        if self.deck.author:
            self._text(
                slide,
                self.deck.author,
                MARGIN_X,
                top + Inches(5.4 if several else 2.1),
                Inches(8.6),
                Inches(0.5),
                12,
                self.muted,
            )

    # ---------- építőelemek ----------

    def _text(
        self,
        slide,
        text: str,
        left,
        top,
        width,
        height,
        size: int,
        color: RGBColor,
        *,
        bold: bool = False,
        align=PP_ALIGN.LEFT,
        line_spacing: float = 1.2,
    ):
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = 0
        frame.margin_right = 0
        frame.margin_top = 0
        frame.margin_bottom = 0
        frame.vertical_anchor = MSO_ANCHOR.TOP
        paragraph = frame.paragraphs[0]
        paragraph.alignment = align
        paragraph.line_spacing = line_spacing
        run = paragraph.add_run()
        run.text = text or ""
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = self.font
        run.font.color.rgb = color
        return box

    def _bullets(
        self,
        slide,
        bullets: list[str],
        left,
        top,
        width,
        height,
        size: int,
        *,
        space_after: int = 14,
    ) -> None:
        if not bullets:
            return
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = 0
        frame.margin_right = 0
        frame.margin_top = 0
        frame.margin_bottom = 0
        for index, bullet in enumerate(bullets):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.line_spacing = 1.2
            paragraph.space_after = Pt(space_after)
            paragraph.level = 0
            self._set_bullet(paragraph)
            run = paragraph.add_run()
            run.text = bullet
            run.font.size = Pt(size)
            run.font.name = self.font
            run.font.color.rgb = self.ink

    def _set_bullet(self, paragraph, char: str = "–") -> None:
        p_pr = paragraph._p.get_or_add_pPr()
        p_pr.set("marL", str(Inches(0.26)))
        p_pr.set("indent", str(-Inches(0.26)))
        for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
            for element in p_pr.findall(qn(tag)):
                p_pr.remove(element)
        bu_font = p_pr.makeelement(qn("a:buFont"), {"typeface": "Arial"})
        bu_char = p_pr.makeelement(qn("a:buChar"), {"char": char})
        p_pr.append(bu_font)
        p_pr.append(bu_char)

    def _rule(self, slide, left, top, width, height) -> None:
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = self.accent
        shape.line.fill.background()
        shape.shadow.inherit = False

    def _box(self, slide, left, top, width, height, color: RGBColor) -> None:
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        shape.fill.solid()
        shape.fill.fore_color.rgb = color
        shape.line.fill.background()
        shape.shadow.inherit = False

    def _picture_fill(
        self, slide, path: Path, left, top, width, height, *, contain: bool = False
    ) -> None:
        temp_path: Path | None = None
        try:
            with Image.open(path) as image:
                source_ratio = image.width / image.height
                if path.suffix.lower() not in _PPTX_IMAGE_SUFFIXES:
                    temp_path = Path(tempfile.gettempdir()) / (
                        f"diastudio-{uuid.uuid4().hex}.jpg"
                    )
                    image.convert("RGB").save(temp_path, "JPEG", quality=90)
        except OSError:
            self._box(slide, left, top, width, height, self.surface)
            return

        if contain:
            self._box(slide, left, top, width, height, self.surface)
            target_ratio = width / height
            if source_ratio > target_ratio:
                draw_w = width
                draw_h = int(width / source_ratio)
            else:
                draw_h = height
                draw_w = int(height * source_ratio)
            inner_left = left + int((width - draw_w) / 2)
            inner_top = top + int((height - draw_h) / 2)
            try:
                slide.shapes.add_picture(
                    str(temp_path or path), inner_left, inner_top, draw_w, draw_h
                )
            finally:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)
            return

        try:
            picture = slide.shapes.add_picture(
                str(temp_path or path), left, top, width, height
            )
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        target_ratio = width / height
        if source_ratio > target_ratio:
            crop = (1 - target_ratio / source_ratio) / 2
            picture.crop_left = crop
            picture.crop_right = crop
        else:
            crop = (1 - source_ratio / target_ratio) / 2
            picture.crop_top = crop
            picture.crop_bottom = crop

    def _page_number(self, slide, number: int, total: int) -> None:
        self._text(
            slide,
            f"{number} / {total}",
            SLIDE_W - MARGIN_X - Inches(1.2),
            SLIDE_H - Inches(0.52),
            Inches(1.2),
            Inches(0.3),
            9,
            self.muted,
            align=PP_ALIGN.RIGHT,
        )

    @staticmethod
    def _rgb(color: str) -> RGBColor:
        r, g, b = hex_to_rgb(color)
        return RGBColor(r, g, b)


__all__ = ["export_pptx", "PptxExportError", "mix"]
