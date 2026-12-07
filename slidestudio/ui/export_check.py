"""Export előtti ellenőrzés felugró listája.

A hiányosságokat mutatja, és kattintásra a megfelelő diára ugrik – közben
nyitva marad, hogy több hiányosságot is végig lehessen nézni. Az exportot nem
blokkolja: a „Mégis exportálom” gombbal (vagy Enterrel) tovább lehet lépni.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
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

from ..quality import Issue

_NO_SLIDE = "–"

# A lista csoportjai a fontosság/áttekintés sorrendjében: kulcs -> címke.
_GROUPS: tuple[tuple[str, str], ...] = (
    ("empty", "Üres dia"),
    ("missing_image", "Kép nélküli dia"),
    ("missing_notes", "Jegyzet nélküli dia"),
    ("missing_answer", "Válasz nélküli kérdés"),
    ("over_time", "Időkeret-túllépés"),
)
_LABELS = dict(_GROUPS)
_OTHER = "other"
_SUMMARY_NOUNS = {
    "empty": "üres dia",
    "missing_image": "kép nélküli dia",
    "missing_notes": "jegyzet nélküli dia",
    "missing_answer": "válasz nélküli kérdés",
    "over_time": "időkeret-túllépés",
    _OTHER: "egyéb hiányosság",
}


class ExportCheckDialog(QDialog):
    """Hiányosság-lista ugrással, az exportot nem blokkoló figyelmeztetésként."""

    jump_requested = Signal(int)

    def __init__(
        self,
        issues: list[Issue],
        *,
        action: str = "export",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Export előtti ellenőrzés – {action}")
        self.resize(720, 430)
        self._issues = list(issues)
        self._action = action
        # A hívó a dialógus lezárása után nézi meg: a javítás nem itt,
        # hanem a szerkesztőben történik ("answers" = kérdésbank, "time" = óra).
        self.fix_requested: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("EXPORT ELŐTTI ELLENŐRZÉS")
        title.setObjectName("Section")
        head.addWidget(title)
        head.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        head.addWidget(self.count_label)
        root.addLayout(head)

        hint = QLabel(
            "Ezek a hiányosságok nem blokkolják az exportot – csak figyelmeztetés. "
            "Kattints egy sorra (vagy dupla kattintással), és a szerkesztő a "
            "megfelelő diára ugrik; ez az ablak közben nyitva marad. A válasz "
            "nélküli kérdéseket a „Válaszok pótlása…” gomb nyitja meg "
            "szerkesztésre, az időkeret-sorra kattintva pedig az óra hossza "
            "mezőre ugrik a szerkesztő."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("Muted")
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Dia", "Hiányosság"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tree.itemActivated.connect(self._on_activated)
        self.tree.itemClicked.connect(self._on_activated)
        root.addWidget(self.tree, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Mégse")
        cancel.setToolTip("Visszatérés szerkesztéshez, export nélkül")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.jump_button = QPushButton("Ugrás a diára")
        self.jump_button.clicked.connect(self._jump_selected)
        buttons.addWidget(self.jump_button)
        self.fix_answers_button = QPushButton("Válaszok pótlása…")
        self.fix_answers_button.setObjectName("Mini")
        self.fix_answers_button.setToolTip(
            "A hiányos válaszú kérdések helyben szerkeszthetők a kérdésbankban"
        )
        self.fix_answers_button.clicked.connect(self._request_answer_fix)
        # A gomb állapota a nyitott lista tartalmától függ, nem a kijelöléstől.
        self.fix_answers_button.setEnabled(
            any(issue.key == "missing_answer" for issue in self._issues)
        )
        buttons.addWidget(self.fix_answers_button)
        self.export_button = QPushButton("Mégis exportálom")
        self.export_button.setObjectName("Primary")
        self.export_button.setDefault(True)
        self.export_button.setToolTip("A hiányosságok ellenére folytatjuk az exportot")
        self.export_button.clicked.connect(self.accept)
        buttons.addWidget(self.export_button)
        root.addLayout(buttons)

        self._fill_tree()
        self._update_buttons()

    # ---------- felépítés ----------

    def _fill_tree(self) -> None:
        grouped: dict[str, list[Issue]] = {}
        for issue in self._issues:
            key = issue.key if issue.key in _LABELS else _OTHER
            grouped.setdefault(key, []).append(issue)
        order = [key for key, _label in _GROUPS if key in grouped]
        if _OTHER in grouped:
            order.append(_OTHER)

        bold = QFont(self.font())
        bold.setBold(True)
        for key in order:
            issues = grouped[key]
            group = QTreeWidgetItem(
                [f"{_LABELS.get(key, 'Egyéb hiányosság')} ({len(issues)})", ""]
            )
            # A csoport fejléc nem választható, csak a konkrét hiányosságok.
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            group.setFont(0, bold)
            self.tree.addTopLevelItem(group)
            for issue in issues:
                label = (
                    f"{issue.slide_index + 1:02d}. dia"
                    if issue.slide_index >= 0
                    else _NO_SLIDE
                )
                item = QTreeWidgetItem([label, issue.message])
                item.setData(0, Qt.ItemDataRole.UserRole, issue)
                if issue.key == "over_time":
                    item.setToolTip(0, "Kattintásra az óra hossza mezőre ugrik")
                elif issue.slide_index >= 0:
                    item.setToolTip(0, "Kattintásra ide ugrik a szerkesztő")
                else:
                    item.setToolTip(0, "Az egész diasorra vonatkozik")
                group.addChild(item)
        self.tree.expandAll()

        self.summary_label.setText(
            "Összesen "
            + " · ".join(
                f"{len(grouped[key])} {_SUMMARY_NOUNS[key]}" for key in order
            )
            if order
            else ""
        )
        self.count_label.setText(f"{len(self._issues)} hiányosság")
        self.tree.setVisible(bool(self._issues))
        first = self.tree.topLevelItem(0)
        if first is not None and first.childCount():
            self.tree.setCurrentItem(first.child(0))

    # ---------- interakció ----------

    def current_issue(self) -> Issue | None:
        item = self.tree.currentItem()
        return None if item is None else item.data(0, Qt.ItemDataRole.UserRole)

    def _activate_issue(self, issue: Issue | None) -> None:
        if issue is None:
            return
        if issue.key == "over_time":
            # Az időkeret nem egy diához tartozik: az óra hossza mezőt kell
            # elérhetővé tenni, ezért az ablak bezárul, és a hívó fókuszál.
            self.fix_requested = "time"
            self.reject()
            return
        if issue.slide_index >= 0:
            self.jump_requested.emit(issue.slide_index)

    def _on_activated(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        self._activate_issue(item.data(0, Qt.ItemDataRole.UserRole))
        self._update_buttons()

    def _jump_selected(self) -> None:
        self._activate_issue(self.current_issue())

    def _update_buttons(self) -> None:
        issue = self.current_issue()
        self.jump_button.setEnabled(issue is not None and issue.slide_index >= 0)

    def _request_answer_fix(self) -> None:
        """Jelzi a hívónak, hogy a válaszpótlást kéri, és bezárja az ablakot."""
        self.fix_requested = "answers"
        self.reject()


__all__ = ["ExportCheckDialog"]
