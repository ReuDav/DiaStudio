"""1. lépés: miről, kinek és mennyi időre készül a diasor."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..models import Deck
from ..templates.themes import theme_choices
from .widgets import hint_label, section_label

STARTER_TITLE = "Új diasor"

PURPOSE_CHOICES: list[tuple[str, str]] = [
    ("bemutato", "Új anyag bemutatása"),
    ("gyakorlas", "Gyakorlás, feladatok"),
    ("ismetles", "Ismétlés, összefoglalás"),
]


class TopicPage(QScrollArea):
    # A diasor egyik mezője megváltozott: (mezőnév, érték).
    field_changed = Signal(str, object)
    blank_requested = Signal()
    open_requested = Signal()
    count_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._loading = False

        holder = QWidget()
        holder.setObjectName("Page")
        outer = QHBoxLayout(holder)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("Card")
        card.setMaximumWidth(1000)
        card.setMinimumWidth(640)
        outer.addWidget(card, 8, Qt.AlignmentFlag.AlignTop)
        outer.addStretch(1)
        self.setWidget(holder)

        root = QVBoxLayout(card)
        root.setContentsMargins(28, 22, 28, 24)
        root.setSpacing(8)
        heading = QLabel("Miről szóljon az óra?")
        heading.setObjectName("H1")
        root.addWidget(heading)

        self.ai_notice = QLabel("")
        self.ai_notice.setObjectName("Notice")
        self.ai_notice.setWordWrap(True)
        self.ai_notice.setVisible(False)
        root.addWidget(self.ai_notice)
        self._notice_actions = QVBoxLayout()
        root.addLayout(self._notice_actions)

        root.addWidget(section_label("Téma"))
        self.topic_edit = QLineEdit()
        self.topic_edit.setObjectName("Topic")
        self.topic_edit.setPlaceholderText("például: A fotoszintézis")
        self.topic_edit.textEdited.connect(
            lambda text: self._emit("title", text.strip() or STARTER_TITLE)
        )
        root.addWidget(self.topic_edit)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for column in range(3):
            grid.setColumnStretch(column, 1)

        self.audience_edit = QLineEdit()
        self.audience_edit.setPlaceholderText("például: 7. évfolyam, biológia")
        self.audience_edit.textEdited.connect(
            lambda text: self._emit("audience", text.strip())
        )
        self.purpose_combo = QComboBox()
        for key, label in PURPOSE_CHOICES:
            self.purpose_combo.addItem(label, key)
        self.purpose_combo.currentIndexChanged.connect(
            lambda _i: self._emit("purpose", self.purpose_combo.currentData())
        )
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(5, 300)
        self.minutes_spin.setSingleStep(5)
        self.minutes_spin.setSuffix(" perc")
        self.count_spin = QSpinBox()
        self.count_spin.setRange(3, 30)
        self.count_spin.setValue(8)
        self.count_spin.setSuffix(" dia")
        self.count_spin.valueChanged.connect(self.count_changed)
        self.subtitle_edit = QLineEdit()
        self.subtitle_edit.setPlaceholderText("nem kötelező")
        self.subtitle_edit.textEdited.connect(
            lambda text: self._emit("subtitle", text.strip())
        )
        self.author_edit = QLineEdit()
        self.author_edit.setPlaceholderText("nem kötelező")
        self.author_edit.textEdited.connect(
            lambda text: self._emit("author", text.strip())
        )
        self.theme_combo = QComboBox()
        for key, name in theme_choices():
            self.theme_combo.addItem(name, key)

        cells = (
            ("Kinek szól?", self.audience_edit),
            ("Mi az óra célja?", self.purpose_combo),
            ("Az óra hossza", self.minutes_spin),
            ("Hány diát kérsz?", self.count_spin),
            ("Alcím a címdiára", self.subtitle_edit),
            ("Szerző a címdiára", self.author_edit),
            ("A diák színvilága", self.theme_combo),
        )
        for index, (label, widget) in enumerate(cells):
            row, column = divmod(index, 3)
            grid.addWidget(section_label(label), row * 2, column)
            grid.addWidget(widget, row * 2 + 1, column)
        root.addLayout(grid)

        root.addWidget(section_label("Mire figyeljen az AI? (nem kötelező)"))
        self.brief_edit = QPlainTextEdit()
        self.brief_edit.setPlaceholderText(
            "Ide írhatod vagy másolhatod a saját jegyzetedet, a tankönyvi részt vagy "
            "azt, aminek biztosan szerepelnie kell."
        )
        self.brief_edit.setMinimumHeight(96)
        self.brief_edit.textChanged.connect(
            lambda: self._emit("brief", self.brief_edit.toPlainText().strip())
        )
        root.addWidget(self.brief_edit)

        self.duration_hint = hint_label("")
        root.addWidget(self.duration_hint)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.blank_button = QPushButton("Magam építem fel, AI nélkül")
        self.blank_button.clicked.connect(self.blank_requested)
        row.addWidget(self.blank_button)
        row.addStretch(1)
        self.open_button = QPushButton("Korábbi munka megnyitása")
        self.open_button.clicked.connect(self.open_requested)
        row.addWidget(self.open_button)
        root.addLayout(row)

    def _emit(self, name: str, value) -> None:
        if not self._loading:
            self.field_changed.emit(name, value)

    def load(self, deck: Deck) -> None:
        """A mezők frissítése a diasorból (betöltés, visszavonás után)."""
        self._loading = True
        title = "" if deck.title == STARTER_TITLE else deck.title
        for edit, text in (
            (self.topic_edit, title),
            (self.audience_edit, deck.audience),
            (self.subtitle_edit, deck.subtitle),
            (self.author_edit, deck.author),
        ):
            # Gépelés közben a kurzor ne ugorjon a sor végére.
            if edit.text().strip() != text:
                edit.setText(text)
        self.purpose_combo.setCurrentIndex(
            max(0, self.purpose_combo.findData(deck.purpose))
        )
        if self.brief_edit.toPlainText().strip() != deck.brief:
            self.brief_edit.setPlainText(deck.brief)
        self._loading = False

    def add_notice_actions(self, row: QHBoxLayout) -> None:
        self._notice_actions.addLayout(row)

    def show_ai_notice(self, text: str) -> None:
        self.ai_notice.setText(text)
        self.ai_notice.setVisible(bool(text))


__all__ = ["PURPOSE_CHOICES", "STARTER_TITLE", "TopicPage"]
