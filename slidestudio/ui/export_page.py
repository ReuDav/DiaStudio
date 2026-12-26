"""4. lépés: a kész anyag exportálása – minden formátum külön, feliratozott gomb."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .widgets import section_label

# (csoport, [(kulcs, felirat, leírás)])
EXPORT_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Vetítéshez",
        (
            ("pptx", "PowerPoint-fájl", "PowerPointban tovább szerkeszthető, jegyzetekkel."),
            ("pdf", "PDF-fájl", "Bárhol megnyílik, nyomtatható."),
            ("html", "Weboldal-fájl", "Böngészőben vetíthető, internet nélkül is."),
        ),
    ),
    (
        "Tanárnak és diákoknak",
        (
            ("teacher", "Tanári forgatókönyv", "Jegyzetek, időbeosztás, kérdések válaszokkal."),
            ("student", "Tanulói kivonat", "Rövid, nyomtatható összefoglaló a diákoknak."),
            ("quiz-teacher", "Dolgozat – tanári példány", "Kérdések megoldással."),
            ("quiz-student", "Dolgozat – tanulói példány", "Kérdések üres válaszhellyel."),
            ("package", "Minden egyben", "Az összes fájl egy mappába mentve."),
        ),
    ),
)


class ExportPage(QScrollArea):
    export_requested = Signal(str)
    present_requested = Signal()
    save_requested = Signal()
    check_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        holder.setObjectName("Page")
        self.setWidget(holder)
        root = QVBoxLayout(holder)
        root.setContentsMargins(28, 20, 28, 20)
        root.setSpacing(10)

        heading = QLabel("Kész vagy? Vidd magaddal az anyagot!")
        heading.setObjectName("H1")
        root.addWidget(heading)

        check_row = QHBoxLayout()
        self.check_label = QLabel("")
        self.check_label.setWordWrap(True)
        check_row.addWidget(self.check_label, 1)
        self.check_button = QPushButton("Hiányosságok megnézése")
        self.check_button.clicked.connect(self.check_requested)
        check_row.addWidget(self.check_button)
        root.addLayout(check_row)

        self.buttons: dict[str, QPushButton] = {}
        for title, entries in EXPORT_GROUPS:
            root.addWidget(section_label(title))
            grid = QGridLayout()
            grid.setSpacing(10)
            for index, (key, label, description) in enumerate(entries):
                grid.addWidget(self._tile(key, label, description), index // 3, index % 3)
            for column in range(3):
                grid.setColumnStretch(column, 1)
            root.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(10)
        present = QPushButton("▶ Vetítés indítása most")
        present.clicked.connect(self.present_requested)
        row.addWidget(present)
        save = QPushButton("Projekt mentése, hogy később folytathasd")
        save.clicked.connect(self.save_requested)
        row.addWidget(save)
        row.addStretch(1)
        root.addSpacing(8)
        root.addLayout(row)
        root.addStretch(1)

    def _tile(self, key: str, label: str, description: str) -> QWidget:
        tile = QFrame()
        tile.setObjectName("Card")
        box = QVBoxLayout(tile)
        box.setContentsMargins(14, 12, 14, 12)
        text = QLabel(description)
        text.setObjectName("Hint")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignTop)
        button = QPushButton(label)
        button.setObjectName("Export")
        button.clicked.connect(lambda _=False, k=key: self.export_requested.emit(k))
        box.addWidget(button)
        box.addWidget(text, 1)
        self.buttons[key] = button
        return tile

    def set_busy(self, busy: bool) -> None:
        for button in self.buttons.values():
            button.setEnabled(not busy)

    def set_issue_count(self, count: int) -> None:
        self.check_button.setVisible(count > 0)
        self.check_label.setText(
            f"{count} apróság még hiányzik (például kép vagy jegyzet). "
            "Így is exportálhatsz, de előtte érdemes átnézni."
            if count
            else "Minden rendben, nincs hiányosság."
        )


__all__ = ["EXPORT_GROUPS", "ExportPage"]
