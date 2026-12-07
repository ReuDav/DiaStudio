"""Újrahasználható felületi elemek: elrendezés-választó, színmező, címkék."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..models import Layout

LAYOUT_TILES: list[tuple[Layout, str]] = [
    (Layout.TITLE, "Nyitó dia"),
    (Layout.SECTION, "Fejezet"),
    (Layout.CONTENT, "Vázlatpontok"),
    (Layout.TWO_COLUMN, "Két hasáb"),
    (Layout.IMAGE_LEFT, "Kép balra"),
    (Layout.IMAGE_RIGHT, "Kép jobbra"),
    (Layout.QUOTE, "Idézet"),
    (Layout.CLOSING, "Záró dia"),
]


def section_label(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("Section")
    return label


def hint_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Hint")
    label.setWordWrap(True)
    return label


def _swatch(color: str, size: int = 14) -> QIcon:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(0, 0, 0, 40), 1))
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 3, 3)
    painter.end()
    return QIcon(pixmap)


def layout_glyph(
    layout: Layout | str,
    width: int = 44,
    height: int = 26,
    *,
    ink: str = "#1B1F24",
    line: str = "#C9CED6",
    accent: str = "#2F6FED",
) -> QIcon:
    """Apró, sematikus elrendezés-ábra a választóhoz."""
    scale = 2
    pixmap = QPixmap(width * scale, height * scale)
    pixmap.setDevicePixelRatio(float(scale))
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    w, h = float(width), float(height)
    painter.setPen(QPen(QColor(line), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 2.5, 2.5)

    def bar(x: float, y: float, bw: float, bh: float, color: str) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(x, y, max(0.6, bw), max(0.6, bh)), 0.8, 0.8)

    key = str(layout)
    pad = 4.5
    content_w = w - 2 * pad

    if key == Layout.TITLE:
        bar(pad, h * 0.36, 9, 1.6, accent)
        bar(pad, h * 0.50, content_w * 0.74, 2.4, ink)
        bar(pad, h * 0.68, content_w * 0.46, 1.5, line)
    elif key == Layout.SECTION:
        bar(pad, h * 0.28, 4, 1.6, accent)
        bar(pad, h * 0.42, content_w * 0.6, 2.4, ink)
        bar(pad, h * 0.62, content_w * 0.34, 1.5, line)
    elif key == Layout.CONTENT:
        bar(pad, h * 0.20, content_w * 0.56, 2.4, ink)
        for row in range(3):
            y = h * (0.42 + row * 0.17)
            bar(pad, y, 2.2, 1.4, accent)
            bar(pad + 4, y - 0.2, content_w * (0.62 - row * 0.06), 1.3, line)
    elif key == Layout.TWO_COLUMN:
        bar(pad, h * 0.18, content_w * 0.46, 2.3, ink)
        for row in range(3):
            y = h * (0.42 + row * 0.16)
            bar(pad, y, 2, 1.3, accent)
            bar(pad + 3.5, y - 0.2, content_w * 0.34, 1.2, line)
            bar(pad + content_w * 0.53, y, 2, 1.3, accent)
            bar(pad + 3.5 + content_w * 0.53, y - 0.2, content_w * 0.34, 1.2, line)
    elif key in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
        image_x = pad if key == Layout.IMAGE_LEFT else pad + content_w * 0.56
        text_x = pad + content_w * 0.56 if key == Layout.IMAGE_LEFT else pad
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ink))
        painter.setOpacity(0.24)
        painter.drawRoundedRect(
            QRectF(image_x, h * 0.20, content_w * 0.42, h * 0.60), 1.2, 1.2
        )
        painter.setOpacity(1.0)
        bar(text_x, h * 0.26, content_w * 0.38, 2.2, ink)
        for row in range(2):
            bar(text_x, h * (0.48 + row * 0.16), content_w * 0.34, 1.2, line)
    elif key == Layout.QUOTE:
        bar(pad, h * 0.26, 4, 4, accent)
        bar(pad + 7, h * 0.30, content_w * 0.7, 2.2, ink)
        bar(pad + 7, h * 0.48, content_w * 0.58, 1.8, ink)
        bar(pad + 7, h * 0.68, content_w * 0.3, 1.3, line)
    else:  # CLOSING
        bar(pad, h * 0.38, 9, 1.6, accent)
        bar(pad, h * 0.52, content_w * 0.62, 2.4, ink)
        bar(pad, h * 0.70, content_w * 0.3, 1.3, line)

    painter.end()
    return QIcon(pixmap)


class LayoutPicker(QWidget):
    """Vizuális, egymást kizáró elrendezés-választó (2 oszlop)."""

    layout_selected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colors = ("#1B1F24", "#C9CED6", "#2F6FED")
        self._buttons: dict[str, QToolButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)

        for index, (layout, label) in enumerate(LAYOUT_TILES):
            button = QToolButton()
            button.setObjectName("LayoutTile")
            button.setCheckable(True)
            button.setText(label)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(44, 26))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(62)
            button.setToolTip(label)
            button.clicked.connect(lambda _checked=False, value=layout: self._on_click(value))
            grid.addWidget(button, index // 2, index % 2)
            self._buttons[str(layout)] = button
            self._group.addButton(button)

        self._refresh_icons()

    def set_colors(self, ink: str, line: str, accent: str) -> None:
        self._colors = (ink, line, accent)
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        ink, line, accent = self._colors
        for layout, _label in LAYOUT_TILES:
            self._buttons[str(layout)].setIcon(
                layout_glyph(layout, 44, 26, ink=ink, line=line, accent=accent)
            )

    def _on_click(self, layout: Layout) -> None:
        self.layout_selected.emit(layout)

    def set_layout(self, layout: Layout | str) -> None:
        button = self._buttons.get(str(layout))
        if button is not None and not button.isChecked():
            button.setChecked(True)

    @property
    def current(self) -> str:
        for key, button in self._buttons.items():
            if button.isChecked():
                return key
        return str(Layout.CONTENT)


class ColorField(QWidget):
    """Egy színfelülírás: színminta, választó és visszaállítás."""

    changed = Signal(str)

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._value = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(section_label(title))

        row = QHBoxLayout()
        row.setSpacing(6)
        self._button = QPushButton("Alapértelmezett")
        self._button.setObjectName("Mini")
        self._button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._button.clicked.connect(self._pick)
        self._button.setToolTip(f"{title} kiválasztása")
        self._reset = QPushButton("×")
        self._reset.setObjectName("Mini")
        self._reset.setFixedWidth(30)
        self._reset.setToolTip("Visszaállítás a téma színére")
        self._reset.clicked.connect(self._clear)
        row.addWidget(self._button, 1)
        row.addWidget(self._reset)
        layout.addLayout(row)

    @property
    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        self._value = (value or "").strip().upper()
        self._sync()

    def _sync(self) -> None:
        if self._value:
            self._button.setText(self._value)
            self._button.setIcon(_swatch(self._value))
        else:
            self._button.setText("Alapértelmezett")
            self._button.setIcon(QIcon())
        self._reset.setEnabled(bool(self._value))

    def _pick(self) -> None:
        initial = QColor(self._value or "#FFFFFF")
        color = QColorDialog.getColor(initial, self, self._title)
        if color.isValid():
            self.set_value(color.name())
            self.changed.emit(self._value)

    def _clear(self) -> None:
        if not self._value:
            return
        self.set_value("")
        self.changed.emit("")


__all__ = [
    "ColorField",
    "LAYOUT_TILES",
    "LayoutPicker",
    "hint_label",
    "layout_glyph",
    "section_label",
]
