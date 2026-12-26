"""2. lépés: a vázlat – a diák címe és típusa, szerkeszthető táblázatban."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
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

from ..models import Deck, Layout
from .widgets import LAYOUT_TILES, hint_label

COLUMN_TITLE, COLUMN_TYPE = 0, 1


class OutlinePage(QWidget):
    title_changed = Signal(int, str)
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
            "Kattints egy címre az átírásához. A típus dönti el, hogyan néz ki a dia."
        )
        root.addWidget(self.hint)

        self.table = QTableWidget(0, 2)
        self.table.setObjectName("Outline")
        self.table.setHorizontalHeaderLabels(["A dia címe", "Típusa"])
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
        header.setSectionResizeMode(COLUMN_TYPE, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(COLUMN_TYPE, 190)
        self.table.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.table, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        for text, slot in (
            ("＋ Új dia ez alá", lambda: self.add_requested.emit(self.current_row())),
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
            self.table.setItem(index, COLUMN_TITLE, QTableWidgetItem(slide.title))
            combo = self.table.cellWidget(index, COLUMN_TYPE)
            if combo is None:
                combo = self._type_combo(index)
                self.table.setCellWidget(index, COLUMN_TYPE, combo)
            combo.setCurrentIndex(max(0, combo.findData(str(slide.layout))))
        if deck.slides:
            self.table.setCurrentCell(min(row, len(deck.slides) - 1), COLUMN_TITLE)
        self._loading = False

    def _type_combo(self, row: int) -> QComboBox:
        combo = QComboBox()
        for layout, label in LAYOUT_TILES:
            combo.addItem(label, str(layout))
        combo.currentIndexChanged.connect(
            lambda _i: self._on_type_changed(row, combo)
        )
        return combo

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._loading and item.column() == COLUMN_TITLE:
            self.title_changed.emit(item.row(), item.text())

    def _on_type_changed(self, row: int, combo: QComboBox) -> None:
        if not self._loading:
            self.layout_changed.emit(row, Layout(combo.currentData()))


__all__ = ["OutlinePage"]
