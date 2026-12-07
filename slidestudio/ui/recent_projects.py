"""Legutóbbi projektek: gyors váltás tantárgy/évfolyam szűréssel."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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

from ..project import ProjectSummary, list_project_summaries

_EMPTY = "–"
_NUMBER = re.compile(r"(\d+)")


def _modified_label(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y. %m. %d.  %H:%M")
    except (OSError, OverflowError, ValueError):
        return _EMPTY


def _sort_grade(text: str) -> tuple[int, str]:
    match = _NUMBER.search(text)
    return (int(match.group(1)) if match else 99, text.lower())


class RecentProjectsDialog(QDialog):
    """A ``projects`` mappa mentett projektjei, szűrhető listában."""

    def __init__(
        self,
        folder: str | Path,
        current_path: str | Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Legutóbbi projektek")
        self.resize(780, 470)
        self._current = Path(current_path) if current_path else None
        self._summaries = list_project_summaries(folder)
        self._rows: list[tuple[QTreeWidgetItem, ProjectSummary]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("LEGUTÓBBI PROJEKTEK")
        title.setObjectName("Section")
        head.addWidget(title)
        head.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        head.addWidget(self.count_label)
        root.addLayout(head)

        hint = QLabel(
            "Válassz projektet – dupla kattintás vagy Enter megnyitja. "
            "A szűrés a projekt közönség mezőjéből vett tantárgyat és évfolyamot használja."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        subject_label = QLabel("Tantárgy")
        subject_label.setObjectName("Muted")
        filters.addWidget(subject_label)
        self.subject_filter = QComboBox()
        self.subject_filter.addItem("Minden tantárgy", "")
        self.subject_filter.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.subject_filter, 1)
        grade_label = QLabel("Évfolyam")
        grade_label.setObjectName("Muted")
        filters.addWidget(grade_label)
        self.grade_filter = QComboBox()
        self.grade_filter.addItem("Minden évfolyam", "")
        self.grade_filter.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.grade_filter, 1)
        root.addLayout(filters)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Projekt", "Tantárgy", "Évfolyam", "Diák", "Módosítva"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.tree.itemActivated.connect(lambda *_: self.accept())
        root.addWidget(self.tree, 1)

        self.empty_label = QLabel(
            "Ebben a mappában még nincs mentett projekt. "
            "A Projekt menü „Mentés” parancsával kerül ide az első."
        )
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
        self.open_button = QPushButton("Megnyitás")
        self.open_button.setObjectName("Primary")
        self.open_button.setDefault(True)
        self.open_button.clicked.connect(self.accept)
        self.open_button.setEnabled(False)
        buttons.addWidget(self.open_button)
        root.addLayout(buttons)

        self._fill_filters()
        self._fill_tree()
        self._apply_filter()

    # ---------- felépítés ----------

    def _fill_filters(self) -> None:
        subjects = sorted(
            {subject for summary in self._summaries for subject in summary.subjects},
            key=str.lower,
        )
        for subject in subjects:
            self.subject_filter.addItem(subject, subject)
        grades = sorted(
            {summary.grade for summary in self._summaries if summary.grade},
            key=_sort_grade,
        )
        for grade in grades:
            self.grade_filter.addItem(grade, grade)

    def _fill_tree(self) -> None:
        bold = QFont(self.font())
        bold.setBold(True)
        for summary in self._summaries:
            item = QTreeWidgetItem(
                [
                    summary.title,
                    ", ".join(summary.subjects) or _EMPTY,
                    summary.grade or _EMPTY,
                    str(summary.slide_count),
                    _modified_label(summary.modified),
                ]
            )
            item.setData(0, Qt.ItemDataRole.UserRole, str(summary.path))
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(0, summary.audience or summary.path.name)
            item.setToolTip(4, str(summary.path))
            if self._current is not None and summary.path == self._current:
                font = QFont(bold)
                item.setFont(0, font)
                item.setToolTip(0, f"{summary.audience or summary.path.name}\n(Most megnyitva)")
            self.tree.addTopLevelItem(item)
            self._rows.append((item, summary))

    # ---------- szűrés ----------

    def _apply_filter(self) -> None:
        subject = self.subject_filter.currentData() or ""
        grade = self.grade_filter.currentData() or ""
        visible = 0
        first_visible: QTreeWidgetItem | None = None
        for item, summary in self._rows:
            matches = (not subject or subject in summary.subjects) and (
                not grade or summary.grade == grade
            )
            item.setHidden(not matches)
            if matches:
                visible += 1
                if first_visible is None:
                    first_visible = item
        self.count_label.setText(f"{visible} / {len(self._rows)} projekt")
        has_rows = bool(self._rows)
        self.tree.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)
        current = self.tree.currentItem()
        if current is None or current.isHidden():
            self.tree.setCurrentItem(first_visible)
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.open_button.setEnabled(self._selected_summary() is not None)

    def _selected_summary(self) -> ProjectSummary | None:
        item = self.tree.currentItem()
        if item is None or item.isHidden():
            return None
        for row_item, summary in self._rows:
            if row_item is item:
                return summary
        return None

    def selected_path(self) -> Path | None:
        summary = self._selected_summary()
        return summary.path if summary is not None else None

    def accept(self) -> None:  # noqa: D102 - Qt felülírás
        if self._selected_summary() is None:
            return
        super().accept()


__all__ = ["RecentProjectsDialog"]
