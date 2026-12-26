"""Élő dia-előnézet, filmstrip-miniatűrök és helyben szerkesztés.

A dia rajzolása egyetlen közös függvényben él (`paint_slide`), így az
előnézet, a filmstrip és az exportált PDF is ugyanazt a szerkezetet látja.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QWidget

from ..models import Deck, Layout, Slide
from ..templates.themes import Theme, slide_palette

BASE_W, BASE_H = 1280.0, 720.0


# ---------------------------------------------------------------- rajzolás


def _font(px: float, bold: bool = False) -> QFont:
    font = QFont("Segoe UI")
    font.setPixelSize(max(6, int(round(px))))
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


def _wrap(value: str, metrics: QFontMetricsF, max_width: float) -> list[str]:
    words = (value or "").split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if metrics.horizontalAdvance(candidate) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _draw_text(
    painter: QPainter,
    value: str,
    x: float,
    y: float,
    max_width: float,
    px: float,
    color: QColor,
    bold: bool = False,
    line_gap: float = 1.32,
    max_lines: int | None = None,
) -> float:
    font = _font(px, bold)
    painter.setFont(font)
    painter.setPen(color)
    metrics = QFontMetricsF(font)
    line_height = (metrics.ascent() + metrics.descent()) * line_gap
    lines = _wrap(value, metrics, max_width)
    if max_lines:
        lines = lines[:max_lines]
    for line in lines:
        painter.drawText(QPointF(x, y + metrics.ascent()), line)
        y += line_height
    return y


def _draw_bullets(
    painter: QPainter,
    bullets: list[str],
    x: float,
    y: float,
    max_width: float,
    px: float,
    color: QColor,
    accent: QColor,
) -> float:
    font = _font(px)
    metrics = QFontMetricsF(font)
    line_height = (metrics.ascent() + metrics.descent()) * 1.34
    start = y
    for bullet in bullets:
        top = y + metrics.ascent() * 0.62
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRect(QRectF(x, top, max(6.0, px * 0.55), max(1.0, px * 0.11)))
        y = _draw_text(
            painter, bullet, x + px * 1.3, y, max_width - px * 1.3, px, color, False, 1.34
        )
        y += line_height * 0.42
    if y == start:
        return start
    return y - line_height * 0.42


def _draw_image(
    painter: QPainter, slide: Slide, target: QRectF, surface: QColor, accent: QColor
) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(surface)
    painter.drawRect(target)

    path = slide.image_path
    if not path or not Path(path).is_file():
        painter.setBrush(accent)
        painter.drawRect(
            QRectF(target.x(), target.y(), max(2.0, target.width() * 0.015), target.height())
        )
        return
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return

    if str(slide.image_fit) == "contain":
        scaled = pixmap.scaled(
            int(target.width()),
            int(target.height()),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawPixmap(
            QPointF(
                target.center().x() - scaled.width() / 2,
                target.center().y() - scaled.height() / 2,
            ),
            scaled,
        )
        return

    scaled = pixmap.scaled(
        int(target.width()),
        int(target.height()),
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    painter.save()
    painter.setClipRect(target)
    painter.drawPixmap(
        QPointF(
            target.center().x() - scaled.width() / 2,
            target.center().y() - scaled.height() / 2,
        ),
        scaled,
    )
    painter.restore()


def paint_slide(
    painter: QPainter,
    rect: QRectF,
    slide: Slide,
    deck: Deck | None,
    index: int,
    theme: Theme,
) -> tuple[QRectF | None, QRectF | None]:
    """A dia kirajzolása; visszaadja a címsor és a törzs kattintható téglalapját."""
    palette = slide_palette(theme, slide)
    s = rect.width() / BASE_W
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(palette.background))
    painter.drawRect(rect)

    ink = QColor(palette.ink)
    muted = QColor(palette.muted)
    accent = QColor(palette.accent)
    surface = QColor(palette.surface)

    x = rect.x() + 84 * s
    width = rect.width() - 168 * s
    title_hit: QRectF | None = None
    body_hit: QRectF | None = None

    def rule(y: float, w: float = 48.0, h: float = 3.0) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRect(QRectF(x, y, w * s, max(1.0, h * s)))

    def text(
        value: str,
        ty: float,
        size: float,
        color: QColor,
        max_width: float,
        *,
        bold: bool = False,
        line_gap: float = 1.32,
        max_lines: int | None = None,
        tx: float | None = None,
    ) -> float:
        return _draw_text(
            painter,
            value,
            x if tx is None else tx,
            ty,
            max_width,
            size * s,
            color,
            bold,
            line_gap,
            max_lines,
        )

    def points(top: float) -> QRectF:
        """A nyitó, fejezet- és záró dia pontjai; a kattintható területet adja vissza."""
        end = _draw_bullets(
            painter, slide.bullets, x, top, width - 180 * s, 17 * s, ink, accent
        )
        return QRectF(x, top, width - 180 * s, max(48 * s, end - top))

    several = len(slide.bullets) > 1

    if slide.layout is Layout.TITLE:
        # Vázlatpontokkal feljebb kezdünk, hogy a felsorolás is kiférjen.
        y = rect.y() + (110 if slide.bullets else 230) * s
        rule(y, 56, 4)
        y += 44 * s
        top = y
        y = text(slide.title, y, 50, ink, width - 140 * s, bold=True, line_gap=1.14)
        title_hit = QRectF(x, top, width - 140 * s, max(1.0, y - top))
        subtitle = (deck.subtitle if deck else "") or ""
        if subtitle:
            y = text(subtitle, y + 24 * s, 21, muted, width - 200 * s, line_gap=1.35)
        if deck and deck.author:
            y = text(deck.author, y + 26 * s, 13, muted, width - 200 * s)
        if slide.bullets:
            body_hit = points(y + 30 * s)

    elif slide.layout is Layout.SECTION:
        y = rect.y() + (120 if several else 236) * s
        text(f"{index + 1:02d}", y, 13, accent, width, bold=True)
        rule(y + 40 * s, 56, 4)
        y += 68 * s
        top = y
        y = text(slide.title, y, 40, ink, width - 140 * s, bold=True, line_gap=1.16)
        title_hit = QRectF(x, top, width - 140 * s, max(1.0, y - top))
        if several:
            body_hit = points(y + 30 * s)
        elif slide.bullets:
            text(slide.bullets[0], y + 24 * s, 16, muted, width - 220 * s)

    elif slide.layout is Layout.QUOTE:
        y = rect.y() + 148 * s
        text("\u201c", y, 66, accent, width, bold=True)
        quote = " ".join(slide.bullets) or slide.notes or slide.title
        y += 92 * s
        top = y
        y = text(quote, y, 30, ink, width - 170 * s, line_gap=1.3)
        body_hit = QRectF(x, top, width - 170 * s, max(1.0, y - top))
        top = y + 26 * s
        y = text(slide.title, top, 13, muted, width - 170 * s)
        title_hit = QRectF(x, top, width - 170 * s, max(1.0, y - top))

    elif slide.layout is Layout.CLOSING:
        y = rect.y() + (120 if several else 268) * s
        rule(y, 56, 4)
        y += 44 * s
        top = y
        y = text(slide.title, y, 42, ink, width - 140 * s, bold=True, line_gap=1.16)
        title_hit = QRectF(x, top, width - 140 * s, max(1.0, y - top))
        if several:
            body_hit = points(y + 30 * s)
            y = body_hit.bottom()
        elif slide.bullets:
            y = text(slide.bullets[0], y + 22 * s, 16, muted, width - 220 * s)
        if deck and deck.author:
            text(deck.author, y + 24 * s, 13, muted, width - 220 * s)

    elif slide.layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
        image_left = slide.layout is Layout.IMAGE_LEFT
        image_w, image_h = 470 * s, 510 * s
        image_x = x if image_left else rect.right() - 84 * s - image_w
        image_y = rect.y() + 96 * s
        text_x = x + (image_w + 52 * s if image_left else 0)
        text_w = width - image_w - 52 * s
        _draw_image(
            painter, slide, QRectF(image_x, image_y, image_w, image_h), surface, accent
        )
        top = rect.y() + 206 * s
        y = _draw_text(
            painter, slide.title, text_x, top, text_w, 30 * s, ink, True, 1.2
        )
        title_hit = QRectF(text_x, top, text_w, max(1.0, y - top))
        body_start = y + 30 * s
        body_end = _draw_bullets(
            painter, slide.bullets, text_x, body_start, text_w, 17 * s, ink, accent
        )
        body_hit = QRectF(
            text_x, body_start, text_w, max(48 * s, body_end - body_start)
        )

    elif slide.layout is Layout.TWO_COLUMN:
        rule(rect.y() + 72 * s, 50, 3)
        top = rect.y() + 100 * s
        y = text(slide.title, top, 33, ink, width - 100 * s, bold=True, line_gap=1.18)
        title_hit = QRectF(x, top, width - 100 * s, max(1.0, y - top))
        column_gap = 56 * s
        column_w = (width - column_gap) / 2
        half = (len(slide.bullets) + 1) // 2
        body_start = y + 34 * s
        left_end = _draw_bullets(
            painter, slide.bullets[:half], x, body_start, column_w, 18 * s, ink, accent
        )
        right_end = _draw_bullets(
            painter,
            slide.bullets[half:],
            x + column_w + column_gap,
            body_start,
            column_w,
            18 * s,
            ink,
            accent,
        )
        body_hit = QRectF(
            x,
            body_start,
            width,
            max(64 * s, max(left_end, right_end) - body_start),
        )

    else:
        rule(rect.y() + 72 * s, 50, 3)
        top = rect.y() + 100 * s
        y = text(
            slide.title, top, 34, ink, width - 100 * s, bold=True, line_gap=1.18
        )
        title_hit = QRectF(x, top, width - 100 * s, max(1.0, y - top))
        body_start = y + 34 * s
        body_end = _draw_bullets(
            painter, slide.bullets, x, body_start, width - 160 * s, 20 * s, ink, accent
        )
        body_hit = QRectF(
            x, body_start, width - 160 * s, max(64 * s, body_end - body_start)
        )

    total = len(deck.slides) if deck else 1
    painter.setFont(_font(11 * s))
    painter.setPen(muted)
    painter.drawText(
        QRectF(rect.right() - 180 * s, rect.bottom() - 44 * s, 120 * s, 20 * s),
        Qt.AlignmentFlag.AlignRight,
        f"{index + 1} / {total}",
    )
    return title_hit, body_hit


def slide_pixmap(
    slide: Slide, deck: Deck | None, index: int, theme: Theme, width: int = 240
) -> QPixmap:
    """Kicsinyített, éles dia-kép a filmstriphez."""
    width = max(80, int(width))
    height = max(45, round(width * 9 / 16))
    pixmap = QPixmap(width * 2, height * 2)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing
        | QPainter.RenderHint.SmoothPixmapTransform
        | QPainter.RenderHint.TextAntialiasing
    )
    rect = QRectF(0, 0, width, height)
    clip = QPainterPath()
    clip.addRoundedRect(rect, 3, 3)
    painter.setClipPath(clip)
    paint_slide(painter, rect, slide, deck, index, theme)
    painter.end()
    return pixmap


# ---------------------------------------------------------------- widget


class SlidePreview(QWidget):
    """Nagyítható dia-előnézet, dupla kattintással helyben szerkeszthető."""

    title_edited = Signal(str)
    bullets_edited = Signal(str)
    edit_finished = Signal()
    step_requested = Signal(int)

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self._slide: Slide | None = None
        self._deck: Deck | None = None
        self._index = 0
        self._zoom: float | None = None
        self._backdrop = "#EEF1F5"
        self._title_hit: QRectF | None = None
        self._body_hit: QRectF | None = None
        self._editor: QWidget | None = None
        self._editor_kind = ""
        self.setMinimumSize(280, 158)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setToolTip(
            "Dupla kattintás a címre vagy a pontokra: helyben szerkesztés.\n"
            "Balra/jobbra nyíl: dia-léptetés."
        )

    # ---------- állapot ----------

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.update()

    def set_backdrop(self, color: str) -> None:
        self._backdrop = color or "#EEF1F5"
        self.update()

    def set_zoom(self, zoom: float | None) -> None:
        self._zoom = zoom
        self.updateGeometry()
        self.update()

    @property
    def zoom(self) -> float | None:
        return self._zoom

    @property
    def is_editing(self) -> bool:
        return self._editor is not None

    def set_slide(self, slide: Slide | None, deck: Deck | None = None, index: int = 0) -> None:
        self._slide = slide
        self._deck = deck
        self._index = index
        if self._editor is not None:
            self._close_editor()
        self.update()

    def sizeHint(self) -> QSize:
        if self._zoom:
            return QSize(int(BASE_W * self._zoom) + 28, int(BASE_H * self._zoom) + 28)
        return QSize(760, 428)

    def heightForWidth(self, width: int) -> int:  # pragma: no cover - Qt elrendezés
        return int(width * 9 / 16)

    # ---------- rajzolás ----------

    def _slide_rect(self) -> QRectF:
        margin = 14
        available_w = max(1, self.width() - 2 * margin)
        available_h = max(1, self.height() - 2 * margin)
        if self._zoom:
            width = BASE_W * self._zoom
            height = BASE_H * self._zoom
        else:
            scale = min(available_w / BASE_W, available_h / BASE_H)
            width = BASE_W * scale
            height = BASE_H * scale
        return QRectF(
            (self.width() - width) / 2,
            (self.height() - height) / 2,
            width,
            height,
        )

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        painter.fillRect(self.rect(), QColor(self._backdrop))
        if self._slide is None:
            painter.end()
            return

        rect = self._slide_rect()
        scale = rect.width() / BASE_W
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 28))
        painter.drawRoundedRect(rect.adjusted(0, 2.5 * scale, 0, 2.5 * scale), 6, 6)

        clip = QPainterPath()
        clip.addRoundedRect(rect, 6, 6)
        painter.save()
        painter.setClipPath(clip)
        self._title_hit, self._body_hit = paint_slide(
            painter, rect, self._slide, self._deck, self._index, self.theme
        )
        painter.restore()

        painter.setPen(QPen(QColor(0, 0, 0, 32), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 6, 6)
        painter.end()

    # ---------- helyben szerkesztés ----------

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._editor is not None:
            return
        position = event.position()
        if self._title_hit is not None and self._title_hit.contains(position):
            self._open_title_editor()
        elif self._body_hit is not None and self._body_hit.contains(position):
            self._open_bullets_editor()
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._editor is None:
            position = event.position()
            over_text = (self._title_hit and self._title_hit.contains(position)) or (
                self._body_hit and self._body_hit.contains(position)
            )
            self.setCursor(
                Qt.CursorShape.IBeamCursor if over_text else Qt.CursorShape.ArrowCursor
            )
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._editor is not None:
            super().keyPressEvent(event)
            return
        if event.key() in (
            Qt.Key.Key_Right,
            Qt.Key.Key_PageDown,
            Qt.Key.Key_Space,
        ):
            self.step_requested.emit(1)
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.step_requested.emit(-1)
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        if self._editor is not None:
            self._close_editor()
        super().resizeEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        if self._editor is not None:
            self._close_editor()
        super().hideEvent(event)

    def _open_title_editor(self) -> None:
        slide = self._slide
        target = self._title_hit
        if slide is None or target is None:
            return
        palette = slide_palette(self.theme, slide)
        editor = QLineEdit(self)
        editor.setText(slide.title)
        editor.setFont(_font(max(10.0, min(34.0, target.height() * 0.62))))
        editor.setStyleSheet(
            "QLineEdit {"
            f" background: {palette.background}; color: {palette.ink};"
            f" border: 1px solid {palette.accent}; border-radius: 4px;"
            " padding: 1px 6px; selection-background-color: "
            f"{palette.accent}; selection-color: {palette.background};"
            " }"
        )
        rect = target.adjusted(-6, -4, 6, 4).toRect()
        rect.setHeight(max(30, rect.height()))
        editor.setGeometry(rect.intersected(self.rect()))
        editor.textEdited.connect(self.title_edited.emit)
        editor.editingFinished.connect(self._close_editor)
        editor.installEventFilter(self)
        editor.show()
        editor.setFocus()
        editor.selectAll()
        self._editor = editor
        self._editor_kind = "title"

    def _open_bullets_editor(self) -> None:
        slide = self._slide
        target = self._body_hit
        if slide is None or target is None:
            return
        palette = slide_palette(self.theme, slide)
        editor = QPlainTextEdit(self)
        editor.setPlainText("\n".join(slide.bullets))
        editor.setStyleSheet(
            "QPlainTextEdit {"
            f" background: {palette.background}; color: {palette.ink};"
            f" border: 1px solid {palette.accent}; border-radius: 5px;"
            " padding: 4px 6px;"
            " }"
        )
        rect = target.adjusted(-8, -8, 8, 8).toRect()
        rect.setHeight(max(118, rect.height()))
        rect.setWidth(max(240, rect.width()))
        editor.setGeometry(rect.intersected(self.rect()))
        editor.setTabChangesFocus(True)
        editor.textChanged.connect(
            lambda: self.bullets_edited.emit(editor.toPlainText())
        )
        editor.installEventFilter(self)
        editor.show()
        editor.setFocus()
        self._editor = editor
        self._editor_kind = "bullets"

    def _close_editor(self, *, cancel: bool = False) -> None:
        editor = self._editor
        if editor is None:
            return
        self._editor = None
        kind = self._editor_kind
        self._editor_kind = ""
        if isinstance(editor, QPlainTextEdit) and not cancel:
            self.bullets_edited.emit(editor.toPlainText())
        editor.hide()
        editor.deleteLater()
        self.setFocus()
        self.edit_finished.emit()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self._editor:
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Escape:
                    self._close_editor(cancel=True)
                    return True
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                    event.modifiers() & Qt.KeyboardModifier.ControlModifier
                ):
                    self._close_editor()
                    return True
            elif event.type() == QEvent.Type.FocusOut:
                self._close_editor()
        return super().eventFilter(obj, event)


__all__ = ["BASE_H", "BASE_W", "SlidePreview", "paint_slide", "slide_pixmap"]
