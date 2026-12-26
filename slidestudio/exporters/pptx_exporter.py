"""PPTX exportáló (python-pptx) – minimalista, bőséges margókkal."""

from __future__ import annotations

import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .. import slide_plan as sp
from ..errors import friendly_error
from ..credits import with_credits
from ..models import Deck, Layout, Slide
from ..slide_plan import Block, plan_slide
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


@dataclass(frozen=True)
class Box:
    """Egy szövegdoboz helye hüvelykben, a tartalom tetejéhez képest."""

    top: float
    width: float
    height: float
    size: int = 0
    color: str = "ink"
    bold: bool = False
    line_spacing: float = 1.2
    space_after: int = 14
    # Más hely, ha a felsorolás miatt a tartalom feljebb kezdődik.
    raised_top: float | None = None


@dataclass(frozen=True)
class Frame:
    top: float
    boxes: dict[str, Box]
    raised_top: float | None = None


_FULL = 11.433  # a margók közti teljes szélesség
_RULE = Box(0, 0.56, 3)
_HEAD = {
    sp.RULE: Box(0, 0.5, 2.5),
    sp.TITLE: Box(0.18, _FULL, 1.0, 30, bold=True),
    sp.BULLETS: Box(1.45, 10.3, 4.2, 17),
    sp.COLUMNS: Box(1.45, 0, 4.2, 16),
}
_IMAGE = Frame(
    2.25,
    {
        sp.TITLE: Box(0, 0, 1.4, 26, bold=True),
        sp.BULLETS: Box(1.6, 0, 3.0, 15, space_after=11),
    },
)

_FRAMES: dict[Layout, Frame] = {
    Layout.TITLE: Frame(
        2.45,
        {
            sp.RULE: _RULE,
            sp.TITLE: Box(0.32, 9.8, 1.7, 40, bold=True),
            sp.SUBTITLE: Box(2.02, 8.4, 0.8, 18, "muted"),
            sp.BULLETS: Box(2.05, 10.4, 2.7, 16, space_after=7),
            sp.AUTHOR: Box(2.82, 8.4, 0.5, 12, "muted", raised_top=5.6),
        },
        raised_top=1.0,
    ),
    Layout.SECTION: Frame(
        2.05,
        {
            sp.NUMBER: Box(0, 2.0, 0.4, 13, "accent", bold=True),
            sp.RULE: Box(0.5, 0.56, 3),
            sp.TITLE: Box(0.9, 10.4, 2.6, 34, bold=True),
            sp.LEDE: Box(3.05, 9.5, 0.8, 15, "muted"),
            sp.BULLETS: Box(2.45, 10.4, 3.2, 16, space_after=8),
        },
        raised_top=0.75,
    ),
    Layout.QUOTE: Frame(
        1.75,
        {
            sp.QUOTE_MARK: Box(0, 1.2, 0.9, 54, "accent", bold=True),
            sp.QUOTE: Box(0.95, 9.8, 2.9, 26, line_spacing=1.25),
            sp.SOURCE: Box(4.0, 9.8, 0.5, 12, "muted"),
        },
    ),
    Layout.CLOSING: Frame(
        2.85,
        {
            sp.RULE: _RULE,
            sp.TITLE: Box(0.32, 9.8, 1.2, 34, bold=True),
            sp.LEDE: Box(1.42, 8.6, 0.7, 15, "muted"),
            sp.BULLETS: Box(1.95, 10.4, 3.3, 16, space_after=8),
            sp.AUTHOR: Box(2.1, 8.6, 0.5, 12, "muted", raised_top=5.4),
        },
        raised_top=1.2,
    ),
    Layout.IMAGE_LEFT: _IMAGE,
    Layout.IMAGE_RIGHT: _IMAGE,
    Layout.TWO_COLUMN: Frame(0.85, _HEAD),
    Layout.CONTENT: Frame(0.85, _HEAD),
}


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
        builder = _PptxBuilder(presentation, with_credits(deck), theme)
        builder.build()
        presentation.save(str(destination))
    except Exception as exc:  # python-pptx sokféle hibát dobhat
        raise PptxExportError(friendly_error(exc)) from exc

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

        plan = plan_slide(model, self.deck, index)
        frame = _FRAMES[model.layout]
        raised = plan.raised and frame.raised_top is not None
        origin = Inches(frame.raised_top if raised else frame.top)
        for block in plan.author_last():
            if block.role == sp.IMAGE:
                self._image(slide, model, plan.image_left)
                continue
            box = frame.boxes[block.role]
            offset = box.raised_top if raised and box.raised_top is not None else box.top
            # A címdián az alcím lejjebb tolja a felsorolást.
            if block.role == sp.BULLETS and plan.get(sp.SUBTITLE):
                offset += 0.75
            self._place(slide, block, box, origin + Inches(offset), plan)
        self._page_number(slide, index + 1, total)

    # ---------- elemek elhelyezése ----------

    def _place(self, slide, block: Block, box: Box, top: int, plan) -> None:
        left, width = MARGIN_X, Inches(box.width)
        if sp.IMAGE in plan.roles:
            left += IMAGE_W + GAP if plan.image_left else 0
            width = CONTENT_W - IMAGE_W - GAP
        height = Inches(box.height)
        if block.role == sp.RULE:
            # Díszvonalnál a doboz magassága pontban értendő.
            self._rule(slide, left, top, width, Pt(box.height))
        elif block.role == sp.BULLETS:
            self._bullets(
                slide,
                list(block.items),
                left,
                top,
                width,
                height,
                box.size,
                space_after=box.space_after,
            )
        elif block.role == sp.COLUMNS:
            gap = Inches(0.6)
            column_w = (CONTENT_W - gap) / 2
            for column, items in enumerate(block.columns):
                self._bullets(
                    slide,
                    list(items),
                    left + column * (column_w + gap),
                    top,
                    column_w,
                    height,
                    box.size,
                )
        else:
            self._text(
                slide,
                block.text,
                left,
                top,
                width,
                height,
                box.size,
                getattr(self, box.color),
                bold=box.bold,
                line_spacing=box.line_spacing,
            )

    def _image(self, slide, model: Slide, image_left: bool) -> None:
        image_x = MARGIN_X if image_left else SLIDE_W - MARGIN_X - IMAGE_W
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
