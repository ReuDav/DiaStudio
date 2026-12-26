"""A négylépéses munkafolyamat sávja és az üres állapotok."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

STEP_TOPIC, STEP_OUTLINE, STEP_EDIT, STEP_EXPORT = range(4)


@dataclass(frozen=True)
class StepInfo:
    title: str
    hint: str


STEPS: tuple[StepInfo, ...] = (
    StepInfo(
        "Téma és beállítások",
        "Írd be, miről és kinek szól az óra. Utána jön a vázlat.",
    ),
    StepInfo(
        "Vázlat",
        "Nézd át a diák címét és típusát, írd át, ami nem jó. Utána jön a szerkesztés.",
    ),
    StepInfo(
        "Diák szerkesztése",
        "Bal oldalt válassz diát, jobb oldalt írd át a szövegét. Utána jön az export.",
    ),
    StepInfo(
        "Export",
        "Válaszd ki, milyen formában kéred a kész anyagot. Ez az utolsó lépés.",
    ),
)


class StepBar(QFrame):
    """Hol tart a tanár, mi van kész, és mi a következő teendő."""

    step_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StepBar")
        self._current = 0
        self._done: frozenset[int] = frozenset()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 8, 16, 8)
        root.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for index in range(len(STEPS)):
            button = QPushButton()
            button.setObjectName("Step")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self.step_selected.emit(i))
            group.addButton(button)
            self.buttons.append(button)
            row.addWidget(button, 1)
        root.addLayout(row)
        self.hint = QLabel("")
        self.hint.setObjectName("Muted")
        root.addWidget(self.hint)
        self.set_state(0, frozenset())

    def set_state(self, current: int, done: frozenset[int]) -> None:
        self._current, self._done = current, done
        for index, (button, info) in enumerate(zip(self.buttons, STEPS)):
            mark = "✓  " if index in done and index != current else ""
            button.setText(f"{mark}{index + 1}. {info.title}")
            button.setChecked(index == current)
        self.hint.setText(
            f"{current + 1}. lépés a {len(STEPS)}-ből – {STEPS[current].hint}"
        )


class EmptyState(QWidget):
    """Üres állapot: megmondja, mi az első lépés, és oda is visz."""

    go_first = Signal()
    start_blank = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.addStretch(1)
        title = QLabel("Még nincs egyetlen diád sem")
        title.setObjectName("H1")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(title)
        text = QLabel(
            "Első lépésként add meg az óra témáját: ebből készül a vázlat, abból a diák.\n"
            "Ha inkább magad építenéd fel, kezdheted egy üres diával is."
        )
        text.setObjectName("Muted")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        root.addWidget(text)
        root.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch(1)
        self.first_button = QPushButton("Téma megadása")
        self.first_button.setObjectName("Primary")
        self.first_button.clicked.connect(self.go_first)
        row.addWidget(self.first_button)
        self.blank_button = QPushButton("Kezdés üres diával")
        self.blank_button.clicked.connect(self.start_blank)
        row.addWidget(self.blank_button)
        row.addStretch(1)
        root.addLayout(row)
        root.addStretch(1)


__all__ = [
    "EmptyState",
    "STEPS",
    "STEP_EDIT",
    "STEP_EXPORT",
    "STEP_OUTLINE",
    "STEP_TOPIC",
    "StepBar",
]
