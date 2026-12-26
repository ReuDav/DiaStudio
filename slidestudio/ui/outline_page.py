"""2. lépés: a vázlat – a diák címe és típusa, szerkeszthető táblázatban."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import FAILED, PLANNED, Deck, Layout, Slide
from .widgets import LAYOUT_TILES, hint_label

COLUMN_TITLE, COLUMN_TYPE, COLUMN_FOCUS, COLUMN_STATE = range(4)
_STATE_TEXT = {PLANNED: "Még hátravan", FAILED: "Nem sikerült"}


def state_text(slide: Slide) -> str:
    return _STATE_TEXT.get(slide.state, "Kész" if slide.has_text else "Üres")


class OutlinePage(QWidget):
    title_changed = Signal(int, str)
    focus_changed = Signal(int, str)
    ai_add_requested = Signal(int)
    layout_changed = Signal(int, object)
    add_requested = Signal(int)
    remove_requested = Signal(int)
    move_requested = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(10)
        heading = QLabel("A diasor vázlata")
        heading.setObjectName("H1")
        root.addWidget(heading)
        self.hint = hint_label(
            "Kattints duplán egy címre vagy leírásra az átírásához. "
            "Ha jó a vázlat, az AI ebből írja meg a diákat."
        )
        root.addWidget(self.hint)

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("Outline")
        self.table.setHorizontalHeaderLabels(
            ["A dia címe", "Típusa", "Miről szóljon? (nem kötelező)", "Állapot"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setSectionResizeMode(COLUMN_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COLUMN_FOCUS, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COLUMN_TYPE, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COLUMN_STATE, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(COLUMN_TYPE, 180)
        self.table.setColumnWidth(COLUMN_STATE, 130)
        self.table.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.table, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        for text, slot in (
            ("＋ Új dia ez alá", lambda: self.add_requested.emit(self.current_row())),
            (
                "＋ Új dia AI-val",
                lambda: self.ai_add_requested.emit(self.current_row()),
            ),
            ("▲ Feljebb", lambda: self.move_requested.emit(self.current_row(), -1)),
            ("▼ Lejjebb", lambda: self.move_requested.emit(self.current_row(), 1)),
            ("Dia törlése", lambda: self.remove_requested.emit(self.current_row())),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            self.actions.addWidget(button)
        self.actions.addStretch(1)
        root.addLayout(self.actions)

    def current_row(self) -> int:
        return max(0, self.table.currentRow())

    def load(self, deck: Deck, row: int) -> None:
        """A táblázat újraépítése a diasorból."""
        self._loading = True
        self.table.setRowCount(len(deck.slides))
        for index, slide in enumerate(deck.slides):
            self.table.setVerticalHeaderItem(index, QTableWidgetItem(f" {index + 1}. "))
            for column in (COLUMN_TITLE, COLUMN_FOCUS, COLUMN_STATE):
                self.table.setItem(index, column, QTableWidgetItem())
            combo = self.table.cellWidget(index, COLUMN_TYPE)
            if combo is None:
                combo = self._type_combo(index)
                self.table.setCellWidget(index, COLUMN_TYPE, combo)
            self.update_row(index, slide)
        if deck.slides:
            self.table.setCurrentCell(min(row, len(deck.slides) - 1), COLUMN_TITLE)
        self._loading = False

    def update_row(self, row: int, slide: Slide, *, running: bool = False) -> None:
        """Egy sor frissítése úgy, hogy a többiben futó átírás ne szakadjon meg."""
        if row >= self.table.rowCount():
            return
        was_loading, self._loading = self._loading, True
        state = self.table.item(row, COLUMN_STATE)
        state.setText("Készül…" if running else state_text(slide))
        state.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        state.setForeground(
            QBrush(QColor("#D05046")) if slide.state == FAILED else QBrush()
        )
        self.table.item(row, COLUMN_TITLE).setText(slide.title)
        focus = self.table.item(row, COLUMN_FOCUS)
        focus.setText(slide.focus)
        focus.setToolTip(slide.focus)
        combo = self.table.cellWidget(row, COLUMN_TYPE)
        combo.setCurrentIndex(max(0, combo.findData(str(slide.layout))))
        self._loading = was_loading

    def _type_combo(self, row: int) -> QComboBox:
        combo = QComboBox()
        for layout, label in LAYOUT_TILES:
            combo.addItem(label, str(layout))
        combo.currentIndexChanged.connect(
            lambda _i: self._on_type_changed(row, combo)
        )
        return combo

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        if item.column() == COLUMN_TITLE:
            self.title_changed.emit(item.row(), item.text())
        elif item.column() == COLUMN_FOCUS:
            self.focus_changed.emit(item.row(), item.text())

    def _on_type_changed(self, row: int, combo: QComboBox) -> None:
        if not self._loading:
            self.layout_changed.emit(row, Layout(combo.currentData()))


__all__ = ["OutlinePage", "state_text"]
