"""Kérdésbank-áttekintő a dolgozat exportja előtt.

Egy listában mutatja a teljes diasor összes ellenőrző kérdését, diánként
csoportosítva. A kérdés és a válasz helyben szerkeszthető, a jelölőnégyzettel
pedig kiválasztható, mely kérdések kerüljenek a dolgozatba. A dialógus a diasor
másolatán dolgozik, így a „Mégse” nem módosít semmit; elfogadáskor a hívó a
`deck` tulajdonságból veszi át a válogatást.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import Deck

_CHECKED = Qt.CheckState.Checked
_UNCHECKED = Qt.CheckState.Unchecked


class QuizPickerDialog(QDialog):
    """A dolgozatba kerülő kérdések kiválasztása és szerkesztése."""

    def __init__(
        self,
        deck: Deck,
        *,
        teacher: bool = True,
        only_missing: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Kérdésbank – dolgozat összeállítása")
        self.resize(900, 540)
        # A módosítások másolaton történnek: a Mégse nem írja át a projektet.
        self.deck = deck.model_copy_deep()
        self._rows: list[tuple[QTreeWidgetItem, int, int]] = []
        self._groups: list[QTreeWidgetItem] = []
        self._loading = False
        self._teacher = teacher

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("KÉRDÉSBANK")
        title.setObjectName("Section")
        head.addWidget(title)
        head.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        head.addWidget(self.count_label)
        root.addLayout(head)

        hint = QLabel(
            "A bejelölt kérdések kerülnek a dolgozatba – a tanári és a tanulói "
            "példány ugyanezt a válogatást kapja. A kérdés és a válasz itt "
            "helyben szerkeszthető (dupla kattintás), a módosítás a projektbe kerül. "
            + (
                "A tanári példány a válaszokat is tartalmazza."
                if teacher
                else "A tanulói példány válaszkulcs nélkül készül."
            )
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.only_checked = QCheckBox("Csak a bejelöltek")
        self.only_checked.toggled.connect(self._apply_filter)
        controls.addWidget(self.only_checked)
        self.only_missing = QCheckBox("Csak válasz nélküliek")
        self.only_missing.setToolTip(
            "A válasz nélküli kérdésekre szűr, hogy helyben pótolhasd a választ."
        )
        self.only_missing.setChecked(only_missing)
        self.only_missing.toggled.connect(self._apply_filter)
        controls.addWidget(self.only_missing)
        controls.addStretch(1)
        self.all_button = QPushButton("Mind kijelölése")
        self.all_button.setObjectName("Mini")
        self.all_button.clicked.connect(lambda: self._set_all(True))
        controls.addWidget(self.all_button)
        self.none_button = QPushButton("Egy sem")
        self.none_button.setObjectName("Mini")
        self.none_button.clicked.connect(lambda: self._set_all(False))
        controls.addWidget(self.none_button)
        root.addLayout(controls)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Kérdés", "Válasz"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Csak dupla kattintás / F2 szerkeszt, hogy a jelölőnégyzet kattintása
        # biztosan a válogatást váltsa, ne a szövegszerkesztőt nyissa.
        self.tree.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tree.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.tree, 1)

        self.empty_label = QLabel("Ebben a diasorban nincsenek ellenőrző kérdések.")
        self.empty_label.setObjectName("Hint")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.hide()
        root.addWidget(self.empty_label, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Mégse")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.next_button = QPushButton("Dolgozat…")
        self.next_button.setObjectName("Primary")
        self.next_button.setDefault(True)
        self.next_button.setToolTip("A kijelölt kérdésekből elkészülő dolgozat mentése")
        self.next_button.clicked.connect(self.accept)
        buttons.addWidget(self.next_button)
        root.addLayout(buttons)

        self._fill_tree()
        self._apply_filter()
        self._update_count()

    # ---------- felépítés ----------

    def _fill_tree(self) -> None:
        bold = QFont(self.font())
        bold.setBold(True)
        for slide_index, slide in enumerate(self.deck.slides):
            if not slide.questions:
                continue
            group = QTreeWidgetItem(
                [f"{slide_index + 1:02d} · {slide.title}", ""]
            )
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            group.setFont(0, bold)
            group.setToolTip(0, "A dia kérdései – a jelölés a dolgozatba kerülést szabályozza")
            self.tree.addTopLevelItem(group)
            self._groups.append(group)
            for question_index, question in enumerate(slide.questions):
                answer = (
                    slide.answers[question_index]
                    if question_index < len(slide.answers)
                    else ""
                )
                item = QTreeWidgetItem([question, answer])
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEditable
                )
                item.setCheckState(
                    0,
                    _CHECKED if slide.is_in_quiz(question_index) else _UNCHECKED,
                )
                item.setData(0, Qt.ItemDataRole.UserRole, (slide_index, question_index))
                item.setToolTip(1, "Kattints a válaszra a szerkesztéshez")
                group.addChild(item)
                self._rows.append((item, slide_index, question_index))
        self.tree.expandAll()

    # ---------- szerkesztés és jelölés ----------

    def _on_item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._loading:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple):
            return
        slide_index, question_index = int(data[0]), int(data[1])
        slide = self.deck.slides[slide_index]
        if not 0 <= question_index < len(slide.questions):
            return

        question = item.text(0).strip()
        answer = item.text(1).strip()
        if not question:
            # Üres kérdés nem maradhat: visszaállítjuk az előző szöveget.
            self._loading = True
            item.setText(0, slide.questions[question_index])
            self._loading = False
            question = slide.questions[question_index]

        slide.questions[question_index] = question
        while len(slide.answers) <= question_index:
            slide.answers.append("")
        slide.answers[question_index] = answer
        # A szerkesztőben a kérdések közvetlenül is átírhatók, ilyenkor a
        # jelölés-lista rövidebb lehet a kérdéseknél: igazítsuk a kérdéshez.
        while len(slide.in_quiz) <= question_index:
            slide.in_quiz.append(True)
        slide.in_quiz[question_index] = item.checkState(0) == _CHECKED

        self._update_count()
        # Csak válasz nélküliek szűrőnél a sor nem tűnhet el írás közben.
        if not self.only_missing.isChecked():
            self._apply_filter()

    def _set_all(self, checked: bool) -> None:
        # A _loading alatt az itemChanged nem írja a modellt, ezért itt magunk tesszük.
        self._loading = True
        for item, slide_index, question_index in self._rows:
            item.setCheckState(0, _CHECKED if checked else _UNCHECKED)
            slide = self.deck.slides[slide_index]
            if question_index < len(slide.in_quiz):
                slide.in_quiz[question_index] = checked
        self._loading = False
        self._apply_filter()
        self._update_count()

    def _apply_filter(self) -> None:
        only = self.only_checked.isChecked()
        only_missing = self.only_missing.isChecked()
        for item, _slide_index, _question_index in self._rows:
            matches = not only or item.checkState(0) == _CHECKED
            if only_missing:
                matches = matches and not item.text(1).strip()
            item.setHidden(not matches)
        for group in self._groups:
            group.setHidden(
                all(
                    group.child(index).isHidden()
                    for index in range(group.childCount())
                )
            )
        # Ugyanez kezeli az üres diasort és az összes sort kiszűrő állapotot is.
        visible = any(not item.isHidden() for item, _s, _q in self._rows)
        self.tree.setVisible(visible)
        self.empty_label.setVisible(not visible)
        if not visible:
            self.empty_label.setText(
                "Nincs a szűrésnek megfelelő kérdés."
                if self._rows
                else "Ebben a diasorban nincsenek ellenőrző kérdések."
            )

    def _selected_count(self) -> int:
        return sum(
            1 for item, _s, _q in self._rows if item.checkState(0) == _CHECKED
        )

    def _update_count(self) -> None:
        total = len(self._rows)
        selected = self._selected_count()
        self.count_label.setText(f"{selected} / {total} kérdés kijelölve")
        self.next_button.setEnabled(selected > 0)
        self.next_button.setToolTip(
            "A kijelölt kérdésekből elkészülő dolgozat mentése"
            if selected
            else "Jelölj be legalább egy kérdést a dolgozathoz."
        )

    # ---------- lezárás ----------

    def accept(self) -> None:  # noqa: D102 - Qt felülírás
        if self._selected_count() == 0:
            return
        super().accept()


__all__ = ["QuizPickerDialog"]
