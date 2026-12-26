"""DiaStudio főablak: filmstrip, füles szerkesztő, zoomolható előnézet, exportok."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import EXPORT_DIR, PROJECTS_DIR, Settings
from ..exporters import (
    export_handout,
    export_html,
    export_package,
    export_pdf,
    export_pptx,
    export_quiz,
    question_count,
    quiz_filenames,
    safe_filename,
    slide_minutes,
)
from ..history import DeckHistory
from ..images import (
    ImageService,
    attribution_html,
    ensure_placeholders,
    provider_label,
)
from ..llm import OllamaClient, SlideEditRequest
from ..models import (
    Deck,
    ImageFit,
    Layout,
    Slide,
    clean_color,
    normalize_layout,
    parse_answer_lines,
    parse_bullet_lines,
    remap_quiz_flags,
)
from ..project import (
    PROJECT_SUFFIX,
    ProjectError,
    default_project_path,
    load_project,
    project_fingerprint,
    save_project,
    with_project_suffix,
)
from ..slide_target import SlideTarget
from ..templates.themes import THEMES, get_theme, theme_choices
from .generate_dialog import GenerateDialog
from .image_dialog import ImageSearchDialog
from .presenter import PresenterWindow
from .preview import SlidePreview, slide_pixmap
from ..quality import check_deck, plan_summary
from .export_check import ExportCheckDialog
from .quiz_picker import QuizPickerDialog
from .recent_projects import RecentProjectsDialog
from .settings_dialog import SettingsDialog, _OllamaCheckWorker
from .slide_ai import SlideAIWorker
from .uithemes import UI_THEMES, build_stylesheet, get_ui_palette, ui_theme_choices
from .widgets import ColorField, LayoutPicker, hint_label, section_label

AI_ACTIONS: list[tuple[str, str]] = [
    ("regenerate", "Újragenerálás"),
    ("shorten", "Tömörítés"),
    ("expand", "Bővítés"),
    ("rephrase", "Átfogalmazás"),
    ("notes", "Előadói jegyzet"),
    ("questions", "Ellenőrző kérdések"),
]

_AUTOSAVE_INTERVAL_MS = 30_000
AUTOSAVE_PATH = PROJECTS_DIR / "autosave.diastudio.json"


class _ExportWorker(QThread):
    """Egy exportművelet a háttérben: diasor, tananyag vagy teljes csomag."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        kind: str,
        deck: Deck,
        theme,
        path: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.kind = kind
        self.deck = deck
        self.theme = theme
        self.path = path

    def run(self) -> None:  # pragma: no cover - fájlművelet
        try:
            ensure_placeholders(self.deck, self.theme)
            if self.kind == "package":
                results = export_package(self.deck, self.path, self.theme)
            elif self.kind in ("teacher", "student"):
                results = [
                    export_handout(
                        self.deck, self.path, teacher=self.kind == "teacher"
                    )
                ]
            elif self.kind in ("quiz-teacher", "quiz-student"):
                results = [
                    export_quiz(
                        self.deck,
                        self.path,
                        teacher=self.kind == "quiz-teacher",
                    )
                ]
            else:
                exporter = {
                    "pptx": export_pptx,
                    "html": export_html,
                    "pdf": export_pdf,
                }[self.kind]
                results = [exporter(self.deck, self.path, self.theme)]
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(results)


class _AutosaveWorker(QThread):
    """Automatikus mentés háttérszálon, hogy a kép-beágyazás ne akassza meg a felületet."""

    saved = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        deck: Deck,
        settings: Settings,
        path: Path,
        fingerprint: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.deck = deck
        self.settings = settings
        self.path = path
        self.fingerprint = fingerprint

    def run(self) -> None:  # pragma: no cover - fájlművelet
        try:
            save_project(self.deck, self.settings, self.path)
        except (OSError, ProjectError) as exc:
            self.failed.emit(str(exc))
            return
        self.saved.emit(self.fingerprint)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings.normalized()
        self.theme = get_theme(self.settings.theme)
        self.deck: Deck = _starter_deck()
        self.history = DeckHistory()
        self._index = 0
        self._loading = False
        self._dirty = False
        self._project_path: Path | None = None
        self._last_snapshot = 0.0
        self._zoom: float | None = None
        self._pending_drag_snapshot: dict | None = None
        self._export_worker: _ExportWorker | None = None
        self._ai_worker: SlideAIWorker | None = None
        # Melyik diára indult az AI-művelet (közben a tanár máshová léphet).
        self._ai_target: SlideTarget | None = None
        # Diasorcserénél nő: régi művelet eredménye ne kerülhessen az új diasorba.
        self._document_id = 0
        self._ollama_worker: _OllamaCheckWorker | None = None
        self._presenter: PresenterWindow | None = None
        self._autosave_worker: _AutosaveWorker | None = None
        # Az utoljára lemezre írt tartalom ujjlenyomata – változatlanul nem mentünk újra.
        self._autosave_fingerprint = ""

        self.setMinimumSize(1120, 720)
        self.resize(1400, 880)
        self._build_ui()
        self._apply_ui_palette(self.settings.ui_theme, persist=False)
        self._refresh_all(0)
        self._update_history_buttons()
        self._update_window_title()
        self.status.setText("Kész. Generálj diasort az Ollamával, vagy szerkeszd a diát.")
        QTimer.singleShot(350, self._check_ollama)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(_AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()
        QTimer.singleShot(600, self._maybe_restore_autosave)
        if self._is_starter_deck():
            QTimer.singleShot(0, self._focus_topic)

    # ------------------------------------------------------------ felület

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_topbar())

        self.filmstrip = self._build_filmstrip()
        self.rail = self._build_rail()
        self.editor_panel = self._build_editor()
        self.stage = self._build_stage()

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.filmstrip)
        body.addWidget(self.rail)
        body.addWidget(self.editor_panel)
        body.addWidget(self.stage, 1)
        outer.addLayout(body, 1)
        outer.addWidget(self._build_statusbar())

        self.rail.setVisible(False)

        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._redo)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self._save_project())
        QShortcut(
            QKeySequence("Ctrl+Shift+S"),
            self,
            activated=lambda: self._save_project(save_as=True),
        )
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._open_project)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._add_slide)
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, activated=self._present)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self._delete_shortcut)

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(58)
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 9, 16, 9)
        row.setSpacing(8)

        mark = QLabel("DIASTUDIO")
        mark.setObjectName("Wordmark")
        row.addWidget(mark)

        self.deck_title = QLineEdit(self.deck.title)
        self.deck_title.setObjectName("DeckTitle")
        self.deck_title.setPlaceholderText("A diasor címe")
        self.deck_title.setMinimumWidth(180)
        self.deck_title.setToolTip("A diasor címe")
        self.deck_title.textEdited.connect(self._on_deck_title)
        row.addWidget(self.deck_title, 1)

        self.undo_button = QToolButton()
        self.undo_button.setObjectName("Tool")
        self.undo_button.setText("↶")
        self.undo_button.setToolTip("Visszavonás (Ctrl+Z)")
        self.undo_button.clicked.connect(self._undo)
        row.addWidget(self.undo_button)

        self.redo_button = QToolButton()
        self.redo_button.setObjectName("Tool")
        self.redo_button.setText("↷")
        self.redo_button.setToolTip("Újra (Ctrl+Y)")
        self.redo_button.clicked.connect(self._redo)
        row.addWidget(self.redo_button)

        row.addWidget(_vline())

        theme_label = QLabel("Felület")
        theme_label.setObjectName("Muted")
        row.addWidget(theme_label)
        self.ui_theme_combo = QComboBox()
        self.ui_theme_combo.setObjectName("TopCombo")
        for key, name in ui_theme_choices():
            self.ui_theme_combo.addItem(name, key)
        self.ui_theme_combo.currentIndexChanged.connect(self._on_ui_theme_changed)
        row.addWidget(self.ui_theme_combo)

        self.present_button = QPushButton("Előadás")
        self.present_button.setObjectName("Ghost")
        self.present_button.setToolTip("Teljes képernyős előadói nézet (Ctrl+Shift+P)")
        self.present_button.clicked.connect(self._present)
        row.addWidget(self.present_button)

        self.project_button = QToolButton()
        self.project_button.setObjectName("Tool")
        self.project_button.setText("Projekt")
        self.project_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.project_button)
        menu.addAction("Új projekt", self._new_project)
        menu.addAction("Megnyitás…", self._open_project)
        recent = menu.addAction("Legutóbbi projektek…", self._open_recent_projects)
        recent.setShortcut(QKeySequence("Ctrl+Shift+O"))
        menu.addSeparator()
        menu.addAction("Mentés", lambda: self._save_project())
        menu.addAction("Mentés másként…", lambda: self._save_project(save_as=True))
        self.project_button.setMenu(menu)
        row.addWidget(self.project_button)
        return bar

    def _build_filmstrip(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("Filmstrip")
        frame.setFixedWidth(226)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(6)
        label = QLabel("DIÁK")
        label.setObjectName("Section")
        head.addWidget(label)
        self.slide_count_label = QLabel("")
        self.slide_count_label.setObjectName("Muted")
        head.addWidget(self.slide_count_label)
        head.addStretch(1)
        collapse = QToolButton()
        collapse.setObjectName("Tool")
        collapse.setText("‹")
        collapse.setToolTip("Diasor-sáv összecsukása")
        collapse.clicked.connect(lambda: self._toggle_filmstrip(True))
        head.addWidget(collapse)
        layout.addLayout(head)

        self.list = QListWidget()
        self.list.setObjectName("FilmstripList")
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setIconSize(QSize(88, 50))
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setDragEnabled(True)
        self.list.setAcceptDrops(True)
        self.list.setDropIndicatorShown(True)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._filmstrip_menu)
        self.list.itemPressed.connect(self._on_item_pressed)
        self.list.model().rowsMoved.connect(self._on_rows_moved)
        self.list.currentRowChanged.connect(self._select_slide)
        layout.addWidget(self.list, 1)

        add_button = QPushButton("＋ Dia")
        add_button.setObjectName("Mini")
        add_button.setToolTip("Új dia beszúrása (Ctrl+N)")
        add_button.clicked.connect(self._add_slide)
        layout.addWidget(add_button)

        row = QHBoxLayout()
        row.setSpacing(6)
        duplicate = QPushButton("Duplikálás")
        duplicate.setObjectName("Mini")
        duplicate.clicked.connect(lambda: self._duplicate_slide(self._index))
        remove = QPushButton("Törlés")
        remove.setObjectName("Mini")
        remove.clicked.connect(lambda: self._remove_slide(self._index))
        row.addWidget(duplicate)
        row.addWidget(remove)
        layout.addLayout(row)
        return frame

    def _build_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedWidth(46)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(4, 10, 4, 10)
        layout.setSpacing(8)

        expand = QToolButton()
        expand.setObjectName("Tool")
        expand.setText("›")
        expand.setToolTip("Diasor-sáv kinyitása")
        expand.clicked.connect(lambda: self._toggle_filmstrip(False))
        layout.addWidget(expand)

        self.rail_count = QLabel("")
        self.rail_count.setObjectName("Muted")
        self.rail_count.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.rail_count.setWordWrap(True)
        layout.addWidget(self.rail_count)
        layout.addStretch(1)
        return rail

    def _build_editor(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setFixedWidth(388)

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(6)
        heading = QLabel("Dia")
        heading.setObjectName("H1")
        head.addWidget(heading)
        self.slide_index_label = QLabel("1 / 1")
        self.slide_index_label.setObjectName("Muted")
        head.addWidget(self.slide_index_label)
        head.addStretch(1)

        self.ai_button = QToolButton()
        self.ai_button.setObjectName("Tool")
        self.ai_button.setText("AI ▾")
        self.ai_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.ai_button.setToolTip("Célzott Ollama-műveletek az aktuális dián")
        ai_menu = QMenu(self.ai_button)
        for action, label in AI_ACTIONS:
            ai_menu.addAction(
                label, lambda checked=False, value=action: self._start_slide_ai(value)
            )
        self.ai_button.setMenu(ai_menu)
        head.addWidget(self.ai_button)
        outer.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_content_tab(), "Tartalom")
        self.tabs.addTab(self._build_appearance_tab(), "Megjelenés & kép")
        self.tabs.addTab(self._build_notes_tab(), "Jegyzet")
        outer.addWidget(self.tabs, 1)
        return panel

    def _build_content_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(section_label("Cím"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("A dia címe")
        self.title_edit.textEdited.connect(self._apply_fields)
        layout.addWidget(self.title_edit)

        layout.addWidget(section_label("Vázlatpontok"))
        self.bullets_edit = QPlainTextEdit()
        self.bullets_edit.setPlaceholderText("Soronként egy rövid pont…")
        self.bullets_edit.setMinimumHeight(132)
        self.bullets_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.bullets_edit, 1)

        layout.addWidget(section_label("Elrendezés"))
        self.layout_picker = LayoutPicker()
        self.layout_picker.layout_selected.connect(self._on_layout_selected)
        layout.addWidget(self.layout_picker)

        layout.addWidget(section_label("Időkeret"))
        lesson_row = QHBoxLayout()
        lesson_row.setSpacing(8)
        self.lesson_minutes_spin = QSpinBox()
        self.lesson_minutes_spin.setRange(5, 300)
        self.lesson_minutes_spin.setSingleStep(5)
        self.lesson_minutes_spin.setSuffix(" perc")
        self.lesson_minutes_spin.setToolTip(
            "A tanóra teljes hossza – ehhez igazodik a diák becsült ideje"
        )
        self.lesson_minutes_spin.valueChanged.connect(self._apply_lesson_minutes)
        lesson_row.addWidget(self.lesson_minutes_spin)
        self.plan_hint = QLabel("")
        self.plan_hint.setObjectName("Muted")
        self.plan_hint.setToolTip(
            "A diákra osztott idő összege a jelenlegi órakerethez képest"
        )
        lesson_row.addWidget(self.plan_hint)
        lesson_row.addStretch(1)
        layout.addLayout(lesson_row)

        minutes_row = QHBoxLayout()
        minutes_row.setSpacing(8)
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(0, 120)
        self.minutes_spin.setSpecialValueText("automatikus")
        self.minutes_spin.setToolTip(
            "0 = automatikus becslés; a maradék idő a többi dia közt oszlik el"
        )
        self.minutes_spin.valueChanged.connect(self._apply_fields)
        minutes_row.addWidget(self.minutes_spin)
        self.minutes_hint = QLabel("")
        self.minutes_hint.setObjectName("Muted")
        self.minutes_hint.setToolTip(
            "A jelenlegi órakeretből erre a diára jutó becsült idő. "
            "Ha kézi értéket állítasz be, az ezt írja felül."
        )
        minutes_row.addWidget(self.minutes_hint)
        minutes_row.addWidget(
            hint_label(
                "0 = automatikus: a maradék idő a többi dia közt oszlik el."
            ),
            1,
        )
        layout.addLayout(minutes_row)

        layout.addWidget(
            hint_label(
                "Dupla kattintás az előnézeten: helyben szerkesztés. "
                "Ctrl+Z visszavonás, Ctrl+N új dia."
            )
        )
        return page

    def _build_appearance_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(section_label("Kép kulcsszó"))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.image_edit = QLineEdit()
        self.image_edit.setPlaceholderText("angol kulcsszó, pl. classroom students")
        self.image_edit.textEdited.connect(self._apply_fields)
        row.addWidget(self.image_edit, 1)
        self.image_search_button = QPushButton("Keresés")
        self.image_search_button.setObjectName("Mini")
        self.image_search_button.clicked.connect(self._open_image_search)
        row.addWidget(self.image_search_button)
        self.image_clear_button = QPushButton("Törlés")
        self.image_clear_button.setObjectName("Mini")
        self.image_clear_button.setToolTip("A dia képének eltávolítása")
        self.image_clear_button.clicked.connect(self._remove_image)
        row.addWidget(self.image_clear_button)
        layout.addLayout(row)
        layout.addWidget(
            hint_label(
                "Csak vízjelmentes stock források: Pexels, Unsplash, Pixabay. "
                "A fotó a szolgáltató CDN-jéről töltődik be (hotlink), a fotóst "
                "és az Unsplash-t linkelve jelöljük a dia alatt."
            )
        )

        layout.addWidget(section_label("Kép illesztése"))
        self.fit_combo = QComboBox()
        self.fit_combo.addItem("Kitöltés (cover) – körbevág", ImageFit.COVER.value)
        self.fit_combo.addItem("Befoglalás (contain) – aránytartó", ImageFit.CONTAIN.value)
        self.fit_combo.currentIndexChanged.connect(self._on_fit_changed)
        layout.addWidget(self.fit_combo)

        self.image_thumb = QLabel("Nincs kép – keress kulcsszóval")
        self.image_thumb.setObjectName("ImageThumb")
        self.image_thumb.setFixedHeight(96)
        self.image_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.image_thumb)

        self.credit_label = QLabel("")
        self.credit_label.setObjectName("Hint")
        self.credit_label.setWordWrap(True)
        self.credit_label.setTextFormat(Qt.TextFormat.RichText)
        self.credit_label.setOpenExternalLinks(True)
        self.credit_label.setToolTip("A fotós neve és a forrás is kattintható.")
        layout.addWidget(self.credit_label)

        layout.addSpacing(2)
        layout.addWidget(section_label("Dia téma"))
        self.deck_theme_combo = QComboBox()
        for key, name in theme_choices():
            self.deck_theme_combo.addItem(name, key)
        self.deck_theme_combo.currentIndexChanged.connect(self._on_deck_theme_changed)
        layout.addWidget(self.deck_theme_combo)

        colors = QHBoxLayout()
        colors.setSpacing(8)
        self.accent_field = ColorField("Akcentszín")
        self.accent_field.changed.connect(
            lambda value: self._on_color_changed("accent", value)
        )
        self.background_field = ColorField("Háttérszín")
        self.background_field.changed.connect(
            lambda value: self._on_color_changed("background", value)
        )
        colors.addWidget(self.accent_field)
        colors.addWidget(self.background_field)
        layout.addLayout(colors)
        layout.addStretch(1)
        return page

    def _build_notes_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(section_label("Előadói jegyzet"))
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText(
            "Csak neked – nem jelenik meg a dián, de bekerül a PPTX jegyzetébe."
        )
        self.notes_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.notes_edit, 1)

        layout.addWidget(section_label("Ellenőrző kérdések"))
        self.questions_edit = QPlainTextEdit()
        self.questions_edit.setPlaceholderText(
            "Soronként egy kérdés – a tanulói kivonatba és a tanári jegyzetbe kerül."
        )
        self.questions_edit.setFixedHeight(92)
        self.questions_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.questions_edit)

        layout.addWidget(section_label("Válaszok (a kérdések sorrendjében)"))
        self.answers_edit = QPlainTextEdit()
        self.answers_edit.setPlaceholderText(
            "Soronként egy válasz – a tanári forgatókönyvbe kerül, a tanulói kivonatba nem."
        )
        self.answers_edit.setFixedHeight(76)
        self.answers_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.answers_edit)

        ai_row = QHBoxLayout()
        ai_row.setSpacing(6)
        suggest = QPushButton("Jegyzet javaslata (AI)")
        suggest.setObjectName("Mini")
        suggest.clicked.connect(lambda: self._start_slide_ai("notes"))
        ask = QPushButton("Kérdések (AI)")
        ask.setObjectName("Mini")
        ask.setToolTip("Két ellenőrző kérdés és a hozzájuk tartozó válasz készítése")
        ask.clicked.connect(lambda: self._start_slide_ai("questions"))
        ai_row.addWidget(suggest)
        ai_row.addWidget(ask)
        layout.addLayout(ai_row)
        layout.addWidget(
            hint_label(
                "A jegyzet a teljes képernyős előadói nézetben is látható, "
                "a következő diával együtt."
            )
        )
        return page

    def _build_stage(self) -> QFrame:
        stage = QFrame()
        stage.setObjectName("Stage")

        layout = QVBoxLayout(stage)
        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.prev_button = QToolButton()
        self.prev_button.setObjectName("Tool")
        self.prev_button.setText("‹")
        self.prev_button.setToolTip("Előző dia")
        self.prev_button.clicked.connect(lambda: self._step(-1))
        bar.addWidget(self.prev_button)

        self.nav_label = QLabel("1 / 1")
        self.nav_label.setObjectName("Muted")
        self.nav_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nav_label.setMinimumWidth(46)
        bar.addWidget(self.nav_label)

        self.next_button = QToolButton()
        self.next_button.setObjectName("Tool")
        self.next_button.setText("›")
        self.next_button.setToolTip("Következő dia")
        self.next_button.clicked.connect(lambda: self._step(1))
        bar.addWidget(self.next_button)

        bar.addSpacing(10)
        inline_hint = QLabel("Dupla kattintás a dián: helyben szerkesztés")
        inline_hint.setObjectName("Hint")
        bar.addWidget(inline_hint)
        bar.addStretch(1)

        zoom_group = QButtonGroup(self)
        zoom_group.setExclusive(True)
        self.zoom_buttons: list[QPushButton] = []
        for key, label, zoom in (
            ("fit", "Fit", None),
            ("50", "50%", 0.5),
            ("75", "75%", 0.75),
            ("100", "100%", 1.0),
        ):
            button = QPushButton(label)
            button.setObjectName("Seg")
            button.setCheckable(True)
            button.setFixedHeight(26)
            button.setProperty("zoomKey", key)
            button.setToolTip("Automatikus méret" if zoom is None else f"{label} nagyítás")
            button.clicked.connect(lambda checked=False, z=zoom: self._set_zoom(z))
            zoom_group.addButton(button)
            self.zoom_buttons.append(button)
            bar.addWidget(button)
        layout.addLayout(bar)

        self.stage_scroll = QScrollArea()
        self.stage_scroll.setObjectName("StageScroll")
        self.stage_scroll.setWidgetResizable(True)
        self.stage_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.stage_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview = SlidePreview(self.theme)
        self.preview.title_edited.connect(self._on_inline_title)
        self.preview.bullets_edited.connect(self._on_inline_bullets)
        self.preview.edit_finished.connect(self._on_inline_finished)
        self.preview.step_requested.connect(self._step)
        self.stage_scroll.setWidget(self.preview)
        self.stage_scroll.viewport().installEventFilter(self)
        layout.addWidget(self.stage_scroll, 1)
        return stage

    def _build_statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(56)
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(8)

        generate = QPushButton("Diasor generálása")
        generate.setObjectName("Primary")
        generate.setToolTip("Teljes diasor készítése Ollamával")
        generate.clicked.connect(self._generate)
        row.addWidget(generate)

        settings_button = QPushButton("Beállítások")
        settings_button.setObjectName("Ghost")
        settings_button.setToolTip("API-kulcsok, Ollama, képméretek")
        settings_button.clicked.connect(self._open_settings)
        row.addWidget(settings_button)

        row.addWidget(_vline())

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #9AA4AE; font-size: 11pt;")
        self.status_dot.setToolTip("Ollama állapota")
        row.addWidget(self.status_dot)

        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setSizePolicy(self.status.sizePolicy().horizontalPolicy(), self.status.sizePolicy().verticalPolicy())
        row.addWidget(self.status, 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(110)
        self.progress.setVisible(False)
        row.addWidget(self.progress)

        row.addWidget(_vline())

        self.export_button = QPushButton("Export ▾")
        self.export_button.setObjectName("Export")
        self.export_button.setToolTip("Diasor vagy teljes tananyag exportálása")
        export_menu = QMenu(self.export_button)
        export_menu.addAction("Diasor – PPTX", lambda: self._export("pptx"))
        export_menu.addAction("Diasor – PDF", lambda: self._export("pdf"))
        export_menu.addAction("Diasor – HTML", lambda: self._export("html"))
        export_menu.addSeparator()
        export_menu.addAction(
            "Tanári forgatókönyv…", lambda: self._export_handout(teacher=True)
        )
        export_menu.addAction(
            "Tanulói kivonat…", lambda: self._export_handout(teacher=False)
        )
        export_menu.addSeparator()
        export_menu.addAction(
            "Kérdésbank – tanári példány…", lambda: self._export_quiz(teacher=True)
        )
        export_menu.addAction(
            "Kérdésbank – tanulói példány…", lambda: self._export_quiz(teacher=False)
        )
        export_menu.addSeparator()
        export_menu.addAction("Tananyag-csomag…", self._export_package)
        self.export_button.setMenu(export_menu)
        row.addWidget(self.export_button)
        return bar

    # ------------------------------------------------------------ téma

    def _apply_ui_palette(self, key: str, *, persist: bool = False) -> None:
        palette = get_ui_palette(key)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(palette))
        self.settings.ui_theme = palette.key
        self.preview.set_backdrop(palette.bg)
        self.layout_picker.set_colors(palette.ink, palette.line, palette.accent)

        index = self.ui_theme_combo.findData(palette.key)
        self.ui_theme_combo.blockSignals(True)
        self.ui_theme_combo.setCurrentIndex(max(0, index))
        self.ui_theme_combo.blockSignals(False)

        deck_index = self.deck_theme_combo.findData(self.settings.theme)
        self.deck_theme_combo.blockSignals(True)
        self.deck_theme_combo.setCurrentIndex(max(0, deck_index))
        self.deck_theme_combo.blockSignals(False)

        if persist:
            self._save_settings_quietly()

    def _on_ui_theme_changed(self, _index: int) -> None:
        key = self.ui_theme_combo.currentData()
        if not key:
            return
        self._apply_ui_palette(str(key), persist=True)

    def _on_deck_theme_changed(self, _index: int) -> None:
        if self._loading:
            return
        key = self.deck_theme_combo.currentData()
        if not key:
            return
        self.settings.theme = str(key)
        self.theme = get_theme(self.settings.theme)
        self.preview.set_theme(self.theme)
        self._refresh_filmstrip_icons()
        self._refresh_preview()
        self._save_settings_quietly()
        self.status.setText(f"Dia téma: {self.theme.name}")

    def _save_settings_quietly(self) -> None:
        try:
            self.settings.save()
        except OSError as exc:
            self.status.setText(f"A beállítások mentése nem sikerült: {exc}")

    # ------------------------------------------------------------ állapot

    @property
    def _slide(self) -> Slide | None:
        return self.deck.slide(self._index)

    def _refresh_all(self, select: int | None = None) -> None:
        self._loading = True
        self.list.clear()
        for index, slide in enumerate(self.deck.slides):
            item = QListWidgetItem(f"{index + 1:02d}  {slide.title}")
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setIcon(QIcon(slide_pixmap(slide, self.deck, index, self.theme, 176)))
            item.setSizeHint(QSize(0, 62))
            item.setToolTip(f"{index + 1}. dia · {slide.title}")
            self.list.addItem(item)
        self.deck_title.setText(self.deck.title)
        self._loading = False

        target = 0 if select is None else max(0, min(select, len(self.deck.slides) - 1))
        self._loading = True
        self.list.setCurrentRow(target)
        self._loading = False
        self._load_slide(target)
        self._update_filmstrip_counts()

    def _update_filmstrip_counts(self) -> None:
        total = len(self.deck.slides)
        self.slide_count_label.setText(f"{total} dia")
        self.rail_count.setText(f"{total}\ndia")
        self.nav_label.setText(f"{self._index + 1} / {total}")
        self.slide_index_label.setText(f"{self._index + 1} / {total}")

    def _refresh_filmstrip_icons(self) -> None:
        for index, slide in enumerate(self.deck.slides):
            item = self.list.item(index)
            if item is not None:
                item.setIcon(
                    QIcon(slide_pixmap(slide, self.deck, index, self.theme, 176))
                )

    def _update_filmstrip_item(self, index: int) -> None:
        item = self.list.item(index)
        slide = self.deck.slide(index)
        if item is None or slide is None:
            return
        item.setText(f"{index + 1:02d}  {slide.title}")
        item.setToolTip(f"{index + 1}. dia · {slide.title}")
        item.setIcon(QIcon(slide_pixmap(slide, self.deck, index, self.theme, 176)))

    def _select_slide(self, row: int) -> None:
        if self._loading or row < 0 or row >= len(self.deck.slides):
            return
        self._load_slide(row)

    def _load_slide(self, index: int) -> None:
        slide = self.deck.slide(index)
        if slide is None:
            return
        self._index = index
        self._loading = True
        self.title_edit.setText(slide.title)
        self.bullets_edit.setPlainText("\n".join(slide.bullets))
        self.notes_edit.setPlainText(slide.notes)
        self.questions_edit.setPlainText("\n".join(slide.questions))
        self.answers_edit.setPlainText("\n".join(slide.answers))
        self.image_edit.setText(slide.image_query)
        self.layout_picker.set_layout(slide.layout)
        self.minutes_spin.setValue(slide.minutes)
        self.lesson_minutes_spin.setValue(self.deck.lesson_minutes)
        self.accent_field.set_value(slide.accent)
        self.background_field.set_value(slide.background)
        fit_index = self.fit_combo.findData(str(slide.image_fit))
        self.fit_combo.setCurrentIndex(max(0, fit_index))
        deck_index = self.deck_theme_combo.findData(self.settings.theme)
        self.deck_theme_combo.setCurrentIndex(max(0, deck_index))
        self._loading = False

        self._update_image_thumb(slide)
        self._update_filmstrip_counts()
        self.preview.set_slide(slide, self.deck, index)
        self._update_nav_buttons()
        self._update_minutes_hint()

    def _update_minutes_hint(self) -> None:
        """A becsült dia-időt és az egész óra tervét mutatja a mezők mellett."""
        plan_text, over = plan_summary(self.deck)
        self.plan_hint.setText(plan_text)
        self.plan_hint.setStyleSheet("color: #A4512F; font-weight: 600;" if over else "")

        slide = self._slide
        if slide is None:
            self.minutes_hint.setText("")
            return
        minutes = slide_minutes(self.deck)[self._index]
        if slide.minutes > 0:
            self.minutes_hint.setText(f"{minutes} perc (kézi felülírás)")
        else:
            self.minutes_hint.setText(f"≈ {minutes} perc becsült")

    def _apply_lesson_minutes(self, value: int) -> None:
        """Az óra hossza szerkesztése a főablakból, visszavonható lépésként."""
        if self._loading or value == self.deck.lesson_minutes:
            return
        self._push_history()
        self.deck.lesson_minutes = int(value)
        self._mark_dirty()
        self._update_minutes_hint()

    def _update_nav_buttons(self) -> None:
        total = len(self.deck.slides)
        self.prev_button.setEnabled(self._index > 0)
        self.next_button.setEnabled(self._index < total - 1)

    def _refresh_preview(self) -> None:
        if self.preview.is_editing:
            self.preview.update()
        else:
            self.preview.set_slide(self._slide, self.deck, self._index)

    def _apply_fields(self, *_args) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        new_title = self.title_edit.text().strip() or "Cím nélküli dia"
        new_bullets = parse_bullet_lines(self.bullets_edit.toPlainText())
        new_notes = self.notes_edit.toPlainText().strip()
        new_minutes = int(self.minutes_spin.value())
        new_questions = parse_bullet_lines(self.questions_edit.toPlainText())
        new_answers = parse_answer_lines(
            self.answers_edit.toPlainText(), len(new_questions)
        )
        # A lista végén álló üres válasz nem módosítás, csak hiányzó válasz.
        old_answers = parse_answer_lines("\n".join(slide.answers), len(new_questions))
        new_query = self.image_edit.text().strip()
        if (
            slide.title == new_title
            and slide.bullets == new_bullets
            and slide.notes == new_notes
            and slide.minutes == new_minutes
            and slide.questions == new_questions
            and old_answers == new_answers
            and slide.image_query == new_query
        ):
            return

        self._push_history()
        slide.title = new_title
        slide.bullets = new_bullets
        slide.notes = new_notes
        slide.minutes = new_minutes
        slide.in_quiz = remap_quiz_flags(slide.questions, slide.in_quiz, new_questions)
        slide.questions = new_questions
        slide.answers = new_answers
        slide.image_query = new_query
        self._mark_dirty()
        self._update_filmstrip_item(self._index)
        self._refresh_preview()
        self._update_minutes_hint()
        self._update_history_buttons()

    def _on_deck_title(self, text: str) -> None:
        if self._loading:
            return
        title = text.strip() or "Névtelen diasor"
        if self.deck.title == title:
            return
        self._push_history()
        self.deck.title = title
        self._mark_dirty()
        self._update_window_title()
        self._refresh_preview()

    def _on_inline_title(self, text: str) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        title = text.strip() or "Cím nélküli dia"
        if slide.title == title:
            return
        self._push_history()
        slide.title = title
        self._mark_dirty()
        self._loading = True
        if not self.title_edit.hasFocus():
            self.title_edit.setText(title)
        self._loading = False
        self._update_filmstrip_item(self._index)
        self.preview.update()

    def _on_inline_bullets(self, text: str) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        bullets = parse_bullet_lines(text)
        if bullets == slide.bullets:
            return
        self._push_history()
        slide.bullets = bullets
        self._mark_dirty()
        self._update_filmstrip_item(self._index)
        self.preview.update()

    def _on_inline_finished(self) -> None:
        slide = self._slide
        if slide is None:
            return
        self._loading = True
        if self.title_edit.text() != slide.title:
            self.title_edit.setText(slide.title)
        bullets_text = "\n".join(slide.bullets)
        if self.bullets_edit.toPlainText() != bullets_text:
            self.bullets_edit.setPlainText(bullets_text)
        self._loading = False
        self._update_filmstrip_item(self._index)
        self.preview.set_slide(slide, self.deck, self._index)

    # ------------------------------------------------------------ történet

    def _push_history(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_snapshot < 1.2:
            self._last_snapshot = now
            return
        self.history.push(self.deck)
        self._last_snapshot = now
        self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.history.can_undo)
        self.redo_button.setEnabled(self.history.can_redo)

    def _undo(self) -> None:
        snapshot = self.history.undo(self.deck)
        if snapshot is None:
            return
        self.deck = Deck.from_stored(snapshot)
        self._last_snapshot = 0.0
        self._dirty = True
        self._refresh_all(min(self._index, len(self.deck.slides) - 1))
        self._update_history_buttons()
        self._update_window_title()
        self.status.setText("Visszavonva.")

    def _redo(self) -> None:
        snapshot = self.history.redo(self.deck)
        if snapshot is None:
            return
        self.deck = Deck.from_stored(snapshot)
        self._last_snapshot = 0.0
        self._dirty = True
        self._refresh_all(min(self._index, len(self.deck.slides) - 1))
        self._update_history_buttons()
        self._update_window_title()
        self.status.setText("Újra végrehajtva.")

    # ------------------------------------------------------------ diák

    def _step(self, delta: int) -> None:
        if not self.deck.slides:
            return
        target = max(0, min(self._index + delta, len(self.deck.slides) - 1))
        if target == self._index:
            return
        self._loading = True
        self.list.setCurrentRow(target)
        self._loading = False
        self._load_slide(target)

    def _add_slide(self) -> None:
        self._push_history(force=True)
        position = min(self._index + 1, len(self.deck.slides))
        self.deck.slides.insert(
            position, Slide(title="Új dia", bullets=[], layout=Layout.CONTENT)
        )
        self._mark_dirty()
        self._refresh_all(position)
        self._update_history_buttons()
        self.status.setText("Új dia beszúrva.")

    def _duplicate_slide(self, row: int) -> None:
        slide = self.deck.slide(row)
        if slide is None:
            return
        self._push_history(force=True)
        copy = Slide.from_stored(slide.model_dump())
        if len(copy.title) <= 100:
            copy.title = f"{copy.title} (másolat)"
        self.deck.slides.insert(row + 1, copy)
        self._mark_dirty()
        self._refresh_all(row + 1)
        self._update_history_buttons()
        self.status.setText("Dia duplikálva.")

    def _remove_slide(self, row: int | None = None) -> None:
        if row is None:
            row = self._index
        if len(self.deck.slides) <= 1:
            self.status.setText("Legalább egy diának maradnia kell.")
            return
        if not (0 <= row < len(self.deck.slides)):
            return
        self._push_history(force=True)
        del self.deck.slides[row]
        self._mark_dirty()
        self._refresh_all(min(row, len(self.deck.slides) - 1))
        self._update_history_buttons()
        self.status.setText("Dia törölve. Ctrl+Z visszahozza.")

    def _delete_shortcut(self) -> None:
        widget = QApplication.focusWidget()
        if isinstance(widget, (QLineEdit, QPlainTextEdit, QComboBox)):
            return
        self._remove_slide(self._index)

    def _on_item_pressed(self, _item: QListWidgetItem) -> None:
        self._pending_drag_snapshot = self.deck.model_dump(mode="json")

    def _on_rows_moved(self, _parent, start: int, _end: int, _dest, dest_row: int) -> None:
        if self._loading:
            return
        order: list[int] = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            value = item.data(Qt.ItemDataRole.UserRole)
            order.append(int(value) if value is not None else row)
        if sorted(order) != list(range(len(self.deck.slides))):
            self._refresh_all(self._index)
            return

        self.deck.slides = [self.deck.slides[index] for index in order]
        snapshot = self._pending_drag_snapshot
        self._pending_drag_snapshot = None
        if snapshot is not None:
            self.history.push_snapshot(snapshot)
        else:
            self.history.push(self.deck)
        self._last_snapshot = time.monotonic()

        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setData(Qt.ItemDataRole.UserRole, row)
            item.setText(f"{row + 1:02d}  {self.deck.slides[row].title}")
        self._index = max(0, self.list.currentRow())
        self._mark_dirty()
        self._update_filmstrip_counts()
        self._update_history_buttons()
        self._load_slide(self._index)
        self.status.setText("Diasorrend frissítve.")

    def _filmstrip_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None:
            return
        row = self.list.row(item)
        menu = QMenu(self)
        duplicate = menu.addAction("Duplikálás")
        menu.addSeparator()
        remove = menu.addAction("Törlés")
        chosen = menu.exec(self.list.mapToGlobal(position))
        if chosen is duplicate:
            self._duplicate_slide(row)
        elif chosen is remove:
            self._remove_slide(row)

    def _toggle_filmstrip(self, collapsed: bool) -> None:
        self.filmstrip.setVisible(not collapsed)
        self.rail.setVisible(collapsed)
        self._update_filmstrip_counts()

    # ------------------------------------------------------------ megjelenés

    def _on_layout_selected(self, layout) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        value = normalize_layout(layout)
        if slide.layout is value:
            return
        self._push_history(force=True)
        slide.layout = value
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self._update_minutes_hint()
        self._update_history_buttons()
        self.status.setText(f"Elrendezés: {_layout_name(value)}")

    def _on_color_changed(self, field: str, value: str) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        cleaned = clean_color(value)
        if getattr(slide, field) == cleaned:
            return
        self._push_history(force=True)
        setattr(slide, field, cleaned)
        getattr(self, f"{field}_field").set_value(cleaned)
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self._update_history_buttons()

    def _on_fit_changed(self, _index: int) -> None:
        if self._loading:
            return
        slide = self._slide
        if slide is None:
            return
        value = self.fit_combo.currentData()
        if not value or str(slide.image_fit) == value:
            return
        self._push_history(force=True)
        slide.image_fit = ImageFit(value)
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self._update_history_buttons()

    def _update_image_thumb(self, slide: Slide) -> None:
        path = slide.image_path
        pixmap = QPixmap(path) if path and Path(path).is_file() else QPixmap()
        if pixmap.isNull():
            self.image_thumb.setPixmap(QPixmap())
            self.image_thumb.setText("Nincs kép – keress kulcsszóval")
            self.credit_label.setText("")
        else:
            self.image_thumb.setText("")
            self.image_thumb.setPixmap(
                pixmap.scaled(
                    QSize(340, 84),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            if slide.image_author or slide.image_source:
                self.credit_label.setText(
                    attribution_html(
                        slide.image_author,
                        slide.image_source,
                        author_url=slide.image_author_url,
                        page_url=slide.image_page_url,
                    )
                )
            else:
                self.credit_label.setText(
                    slide.image_credit
                    or "Helyi illusztráció – a forrás a credits.json fájlban."
                )

    def _open_image_search(self) -> None:
        slide = self._slide
        if slide is None:
            return
        service = ImageService(self.settings)
        dialog = ImageSearchDialog(service, slide.image_query or slide.title, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.asset is None:
            return

        asset = dialog.asset
        self._push_history(force=True)
        slide.image_path = str(asset.path)
        if dialog.query:
            slide.image_query = dialog.query
        credit = provider_label(asset.source)
        if asset.author:
            credit = f"{asset.author} · {credit}"
        slide.image_credit = credit
        # A dia a szolgáltató CDN-jén lévő eredeti URL-t is megjegyzi (hotlink).
        slide.image_url = asset.url
        slide.image_source = asset.source
        slide.image_author = asset.author
        slide.image_author_url = asset.author_url
        slide.image_page_url = asset.page_url

        if slide.layout not in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
            slide.layout = Layout.IMAGE_RIGHT
            self.layout_picker.set_layout(slide.layout)

        self._loading = True
        self.image_edit.setText(slide.image_query)
        self._loading = False
        self._update_image_thumb(slide)
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self._update_history_buttons()
        self.status.setText("Kép beillesztve és helyben cache-elve.")

    def _remove_image(self) -> None:
        slide = self._slide
        if slide is None or not slide.image_path:
            return
        self._push_history(force=True)
        slide.image_path = ""
        slide.image_credit = ""
        slide.image_url = ""
        slide.image_source = ""
        slide.image_author = ""
        slide.image_author_url = ""
        slide.image_page_url = ""
        self._update_image_thumb(slide)
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self._update_history_buttons()
        self.status.setText("A dia képe eltávolítva.")

    # ------------------------------------------------------------ zoom

    def _set_zoom(self, zoom: float | None) -> None:
        self._zoom = zoom
        self.preview.set_zoom(zoom)
        key = "fit" if zoom is None else str(int(round(zoom * 100)))
        for button in self.zoom_buttons:
            button.setChecked(button.property("zoomKey") == key)
        if zoom is None:
            self.stage_scroll.setWidgetResizable(True)
            self.preview.setMinimumSize(280, 158)
            self.preview.setMaximumSize(16777215, 16777215)
        else:
            self.stage_scroll.setWidgetResizable(False)
            self.preview.setMinimumSize(0, 0)
            self.preview.setMaximumSize(16777215, 16777215)
            self._resize_preview_canvas()

    def _resize_preview_canvas(self) -> None:
        if self._zoom is None:
            return
        viewport = self.stage_scroll.viewport().size()
        width = max(int(1280 * self._zoom) + 28, viewport.width())
        height = max(int(720 * self._zoom) + 28, viewport.height())
        self.preview.resize(width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if (
            obj is self.stage_scroll.viewport()
            and event.type() == QEvent.Type.Resize
            and self._zoom is not None
        ):
            self._resize_preview_canvas()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------ előadás

    def _present(self) -> None:
        if not self.deck.slides:
            return
        window = PresenterWindow(self.deck, self._index, self.theme, self)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.destroyed.connect(lambda _obj=None: setattr(self, "_presenter", None))
        self._presenter = window
        window.showFullScreen()

    # ------------------------------------------------------------ AI

    def _start_slide_ai(self, action: str) -> None:
        if self._ai_worker is not None and self._ai_worker.isRunning():
            return
        slide = self._slide
        if slide is None:
            return
        request = SlideEditRequest(
            action=action,
            slide=slide.model_dump(mode="json"),
            deck_title=self.deck.title,
            index=self._index,
            total=len(self.deck.slides),
            language=self.settings.language,
        )
        label = dict(AI_ACTIONS).get(action, action)
        self.ai_button.setEnabled(False)
        self._set_busy(f"AI: {label} – az Ollama dolgozik…")

        self._ai_target = SlideTarget(self.deck, self._index, self._document_id)
        worker = SlideAIWorker(self.settings, request, self)
        worker.succeeded.connect(self._on_ai_success)
        worker.failed.connect(self._on_ai_failed)
        worker.finished.connect(self._on_ai_finished)
        worker.finished.connect(worker.deleteLater)
        self._ai_worker = worker
        worker.start()

    def _on_ai_success(self, result, action: str) -> None:
        target = self._ai_target
        index = target.find(self.deck, self._document_id) if target else None
        if target is None or index is None:
            self.status.setText(
                "Az AI-művelet elkészült, de a dia már nincs a diasorban, "
                "ezért nem írtam felül semmit."
            )
            return
        slide = self.deck.slides[index]
        if target.edited_since_start(slide, action) and not self._confirm_ai_overwrite(
            index
        ):
            self.status.setText("A kézi módosításod maradt, az AI-változatot elvetettem.")
            return
        self._push_history(force=True)
        if action == "notes":
            slide.notes = result.notes
        elif action == "questions":
            slide.questions = result.questions
            slide.answers = result.answers
        else:
            slide.title = result.title
            slide.bullets = result.bullets
            if result.image_query:
                slide.image_query = result.image_query
        self._mark_dirty()
        if index == self._index:
            self._load_slide(index)
        self._update_filmstrip_item(index)
        self._update_minutes_hint()
        self._update_history_buttons()
        label = dict(AI_ACTIONS).get(action, action)
        self.status.setText(f"AI: {label} kész – {index + 1}. dia.")

    def _confirm_ai_overwrite(self, index: int) -> bool:
        answer = QMessageBox.question(
            self,
            "A diát közben szerkesztetted",
            f"Amíg az AI dolgozott, kézzel módosítottad a(z) {index + 1}. diát.\n"
            "Lecseréljem a módosításodat az AI változatára?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _on_ai_failed(self, message: str) -> None:
        QMessageBox.warning(self, "AI-művelet sikertelen", message)
        self.status.setText("Az AI-művelet nem sikerült.")

    def _on_ai_finished(self) -> None:
        self._ai_worker = None
        self._ai_target = None
        self.ai_button.setEnabled(True)
        self._set_idle()

    # ------------------------------------------------------------ eszközök

    def _set_busy(self, text: str) -> None:
        self.status.setText(text)
        self.progress.setVisible(True)
        self.export_button.setEnabled(False)

    def _set_idle(self) -> None:
        self.progress.setVisible(False)
        self.export_button.setEnabled(True)

    def _set_status_dot(self, color: str, tooltip: str) -> None:
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 11pt;")
        self.status_dot.setToolTip(tooltip)

    def _check_ollama(self) -> None:
        if self._ollama_worker is not None and self._ollama_worker.isRunning():
            return
        self._set_status_dot(
            "#C79A2E", f"Ollama: kapcsolódás ({self.settings.ollama_url})…"
        )
        client = OllamaClient.from_settings(self.settings)
        worker = _OllamaCheckWorker(client)
        worker.result.connect(self._on_ollama_result)
        self._ollama_worker = worker
        worker.start()

    def _on_ollama_result(self, ok: bool, message: str) -> None:
        self._set_status_dot("#2E9E5B" if ok else "#C4453B", message)
        self._ollama_worker = None

    # ------------------------------------------------------------ projekt

    def _mark_dirty(self) -> None:
        self._dirty = True
        self._update_window_title()

    def _update_window_title(self) -> None:
        prefix = "• " if self._dirty else ""
        if self._project_path is not None:
            name = self._project_path.name
            if name.lower().endswith(PROJECT_SUFFIX):
                name = name[: -len(PROJECT_SUFFIX)]
        else:
            name = self.deck.title
        self.setWindowTitle(f"{prefix}{name} – DiaStudio")

    def _save_project(self, save_as: bool = False) -> bool:
        path = self._project_path
        if save_as or path is None:
            default = default_project_path(self.deck)
            chosen, _filter = QFileDialog.getSaveFileName(
                self,
                "Projekt mentése",
                str(default),
                "DiaStudio projekt (*.diastudio.json)",
            )
            if not chosen:
                return False
            path = with_project_suffix(chosen)
            # A fájlablak a kiterjesztés nélkül beírt névre nem kérdez rá.
            if path != Path(chosen) and path.exists() and not self._confirm_replace(path):
                return False
        try:
            saved = save_project(self.deck, self.settings, path)
        except (OSError, ProjectError) as exc:
            QMessageBox.warning(self, "Mentés sikertelen", str(exc))
            return False
        self._project_path = saved
        self._dirty = False
        self._clear_autosave()
        self._update_window_title()
        self.status.setText(f"Projekt mentve: {saved.name}")
        return True

    def _confirm_replace(self, path: Path) -> bool:
        answer = QMessageBox.question(
            self,
            "Létező projekt",
            f"Már van ilyen nevű projekt: {path.name}\nFelülírjam?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _open_project(self) -> None:
        if not self._confirm_discard():
            return
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            "Projekt megnyitása",
            str(PROJECTS_DIR),
            "DiaStudio projekt (*.diastudio.json *.json)",
        )
        if not chosen:
            return
        self._load_project_path(chosen)

    def _open_recent_projects(self) -> None:
        """Gyors váltás a korábbi projektek között, tantárgy/évfolyam szűréssel."""
        if not self._confirm_discard():
            return
        dialog = RecentProjectsDialog(PROJECTS_DIR, self._project_path, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = dialog.selected_path()
        if chosen is not None:
            self._load_project_path(chosen)

    def _load_project_path(self, chosen: str | Path) -> bool:
        """Egy konkrét projektfájl betöltése és a felület frissítése."""
        try:
            loaded = load_project(chosen)
        except ProjectError as exc:
            QMessageBox.warning(self, "Megnyitás sikertelen", str(exc))
            return False

        self.deck = loaded.deck
        self._document_id += 1
        self._project_path = Path(chosen)
        self.history.clear()
        self._dirty = False
        self._last_snapshot = 0.0

        meta = loaded.meta
        if meta.get("theme") in THEMES:
            self.settings.theme = str(meta["theme"])
            self.theme = get_theme(self.settings.theme)
            self.preview.set_theme(self.theme)
        if meta.get("ui_theme") in UI_THEMES:
            self.settings.ui_theme = str(meta["ui_theme"])
            self._apply_ui_palette(self.settings.ui_theme)
        if isinstance(meta.get("language"), str) and meta["language"]:
            self.settings.language = str(meta["language"])
        self._save_settings_quietly()

        self._refresh_all(0)
        self._update_history_buttons()
        self._update_window_title()
        message = f"Projekt megnyitva: {Path(chosen).name}"
        if loaded.warnings:
            message += " " + loaded.warnings[0]
        self.status.setText(message)
        return True

    def _new_project(self) -> None:
        if not self._confirm_discard():
            return
        self.deck = _starter_deck()
        self._document_id += 1
        self._project_path = None
        self._dirty = False
        self._last_snapshot = 0.0
        self.history.clear()
        self._clear_autosave()
        self._refresh_all(0)
        self._update_history_buttons()
        self._update_window_title()
        self.status.setText("Új, üres diasor.")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self,
            "Mentetlen változások",
            "A jelenlegi diasor nincs mentve. Mented bezárás előtt?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self._save_project()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        running = (
            self._ai_worker is not None and self._ai_worker.isRunning()
        ) or self._export_busy()
        if running:
            QMessageBox.information(
                self,
                "Folyamatban",
                "Előbb fejeződjön be a futó AI- vagy exportművelet.",
            )
            event.ignore()
            return
        if not self._confirm_discard():
            event.ignore()
            return
        # A futó háttér-mentést be kell fejezni, különben a szál a kilépéskor megszakadna.
        self._wait_for_autosave()
        event.accept()

    # ------------------------------------------------------------ generálás / export

    def _generate(self) -> None:
        if self._has_content():
            answer = QMessageBox.question(
                self,
                "Diasor lecserélése",
                "A generálás lecseréli a jelenlegi diasort (Ctrl+Z visszahozza).\n"
                "Folytassam?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        dialog = GenerateDialog(
            self.settings,
            self,
            initial_topic="" if self._is_starter_deck() else self.deck.title,
            initial_audience=self.deck.audience,
            initial_minutes=self.deck.lesson_minutes,
            initial_purpose=self.deck.purpose,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.deck is not None:
            self._push_history(force=True)
            self.deck = dialog.deck
            self._document_id += 1
            self._mark_dirty()
            self._refresh_all(0)
            self._update_history_buttons()
            self.status.setText(dialog.report or "Diasor elkészült.")

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.result_settings
        if settings is None:
            return
        self.settings = settings
        try:
            self.settings.save()
        except OSError as exc:
            QMessageBox.warning(
                self, "Beállítások", f"A beállítások mentése nem sikerült: {exc}"
            )
        self.theme = get_theme(self.settings.theme)
        self.preview.set_theme(self.theme)
        self._apply_ui_palette(self.settings.ui_theme)
        self._refresh_all(self._index)
        self._update_history_buttons()
        self._check_ollama()
        self.status.setText("Beállítások mentve.")

    def _export_busy(self) -> bool:
        return self._export_worker is not None and self._export_worker.isRunning()

    def _jump_to_slide(self, index: int) -> None:
        """Ugrás a megadott diára (export előtti hiányosság-listából)."""
        if not 0 <= index < len(self.deck.slides):
            return
        # A currentRowChanged jelzés már betölti a diát.
        self.list.setCurrentRow(index)
        self.status.setText(
            f"Ugrás: {index + 1}. dia – {self.deck.slides[index].title}"
        )

    def _confirm_export(self, action: str) -> bool:
        """Export előtti ellenőrzés: figyelmeztet, de nem tiltja le az exportot."""
        issues = check_deck(self.deck)
        if not issues:
            return True
        dialog = ExportCheckDialog(issues, action=action, parent=self)
        dialog.jump_requested.connect(self._jump_to_slide)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        fix = dialog.fix_requested
        dialog.deleteLater()
        if fix == "answers":
            self._fix_missing_answers()
            return False
        if fix == "time":
            self._focus_lesson_minutes()
            return False
        if not accepted:
            self.status.setText(
                f"Export elhalasztva – {len(issues)} hiányosság a listán."
            )
        return accepted

    def _fix_missing_answers(self) -> None:
        """A válasz nélküli kérdések pótlása a kérdésbank-választóban."""
        picker = QuizPickerDialog(self.deck, only_missing=True, parent=self)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_quiz_picker(picker.deck)
        self.status.setText("Válaszok pótolva – indítsd újra az exportot.")

    def _focus_lesson_minutes(self) -> None:
        """Az óra hossza mező előtérbe hozása az időkeret-figyelmeztetésből."""
        self.tabs.setCurrentIndex(0)
        self.lesson_minutes_spin.setFocus()
        self.lesson_minutes_spin.selectAll()
        self.status.setText(
            "Időkeret: állítsd be az óra hosszát a túllépés megszüntetéséhez."
        )

    def _export(self, kind: str) -> None:
        if self._export_busy():
            return
        if not self._confirm_export("diasor"):
            return
        extensions = {"pptx": ".pptx", "html": ".html", "pdf": ".pdf"}
        filters = {
            "pptx": "PowerPoint bemutató (*.pptx)",
            "html": "HTML diasor (*.html)",
            "pdf": "PDF dokumentum (*.pdf)",
        }
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        default_path = EXPORT_DIR / safe_filename(self.deck.title, extensions[kind])
        chosen, _selected = QFileDialog.getSaveFileName(
            self, "Exportálás", str(default_path), filters[kind]
        )
        if not chosen:
            return

        self._set_busy(f"{kind.upper()} exportálás…")
        self._start_export_worker(kind, chosen)

    def _on_export_success(self, results: list) -> None:
        paths = [str(result.path) for result in results]
        message = "Elkészült:\n" + "\n".join(paths)
        notes = [result.note for result in results if result.note]
        if notes:
            message += "\n\nMegjegyzés: " + " ".join(notes)
        QMessageBox.information(self, "Export kész", message)
        if len(paths) == 1:
            self.status.setText(f"Export kész – {Path(paths[0]).name}")
        else:
            self.status.setText(f"Tananyag-csomag kész – {len(paths)} fájl.")

    def _on_export_failed(self, message: str) -> None:
        QMessageBox.critical(self, "Sikertelen export", message)
        self.status.setText("Az export nem sikerült.")

    def _on_export_finished(self) -> None:
        self._export_worker = None
        self._set_idle()

    def _start_export_worker(self, kind: str, path: str) -> None:
        worker = _ExportWorker(
            kind,
            self.deck.model_copy_deep(),
            self.theme,
            path,
            self,
        )
        worker.succeeded.connect(self._on_export_success)
        worker.failed.connect(self._on_export_failed)
        worker.finished.connect(self._on_export_finished)
        worker.finished.connect(worker.deleteLater)
        self._export_worker = worker
        worker.start()

    def _export_handout(self, *, teacher: bool) -> None:
        if self._export_busy():
            return
        if not self._confirm_export(
            "tanári forgatókönyv" if teacher else "tanulói kivonat"
        ):
            return
        suffix = "tanari-jegyzet" if teacher else "tanulo-kivonat"
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stem = Path(safe_filename(self.deck.title, ".pdf")).stem
        chosen, _selected = QFileDialog.getSaveFileName(
            self,
            "Tanári forgatókönyv mentése" if teacher else "Tanulói kivonat mentése",
            str(EXPORT_DIR / f"{stem}-{suffix}.pdf"),
            "PDF (*.pdf);;Nyomtatható HTML (*.html)",
        )
        if not chosen:
            return
        self._set_busy("Tananyag exportálása…")
        self._start_export_worker("teacher" if teacher else "student", chosen)

    def _export_quiz(self, *, teacher: bool) -> None:
        """Kérdésbank/dolgozat export a diánkénti kérdésekből és válaszokból."""
        if self._export_busy():
            return
        if not question_count(self.deck):
            QMessageBox.information(
                self,
                "Nincs kérdés",
                "Ebben a diasorban nincsenek ellenőrző kérdések.\n"
                "A dia AI-menüjének „Ellenőrző kérdések” pontjával készíthetsz.",
            )
            return
        if not self._confirm_export("kérdésbank"):
            return
        picker = QuizPickerDialog(self.deck, teacher=teacher, parent=self)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_quiz_picker(picker.deck)
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        tanar_name, tanulo_name = quiz_filenames(self.deck)
        chosen, _selected = QFileDialog.getSaveFileName(
            self,
            "Kérdésbank mentése – tanári példány"
            if teacher
            else "Kérdésbank mentése – tanulói példány",
            str(EXPORT_DIR / f"{tanar_name if teacher else tanulo_name}.pdf"),
            "PDF (*.pdf);;Nyomtatható HTML (*.html)",
        )
        if not chosen:
            return
        self._set_busy("Kérdésbank exportálása…")
        self._start_export_worker("quiz-teacher" if teacher else "quiz-student", chosen)

    def _apply_quiz_picker(self, edited: Deck) -> None:
        """A kérdésbank-választóban szerkesztett kérdések átvétele a projektbe."""
        if len(edited.slides) != len(self.deck.slides):
            return
        changed = any(
            live.questions != new.questions
            or live.answers != new.answers
            or live.in_quiz != new.in_quiz
            for live, new in zip(self.deck.slides, edited.slides)
        )
        if not changed:
            return
        self._push_history(force=True)
        for live, new in zip(self.deck.slides, edited.slides):
            live.questions = list(new.questions)
            live.answers = list(new.answers)
            live.in_quiz = list(new.in_quiz)
        self._mark_dirty()
        slide = self._slide
        if slide is not None:
            self._loading = True
            self.questions_edit.setPlainText("\n".join(slide.questions))
            self.answers_edit.setPlainText("\n".join(slide.answers))
            self._loading = False
        self._refresh_preview()
        self._update_minutes_hint()
        self._update_history_buttons()

    def _export_package(self) -> None:
        if self._export_busy():
            return
        if not self._confirm_export("tananyag-csomag"):
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        folder = QFileDialog.getExistingDirectory(
            self, "Tananyag-csomag mappája", str(EXPORT_DIR)
        )
        if not folder:
            return
        self._set_busy("Tananyag-csomag készítése…")
        self._start_export_worker("package", folder)

    # ------------------------------------------------------------ automatikus mentés

    def _is_starter_deck(self) -> bool:
        if self._project_path is not None or self._dirty:
            return False
        if len(self.deck.slides) != 1:
            return False
        slide = self.deck.slides[0]
        return (
            self.deck.title.strip() in ("", "Új diasor")
            and not slide.bullets
            and not slide.notes
            and not slide.questions
        )

    def _has_content(self) -> bool:
        return not self._is_starter_deck()

    def _focus_topic(self) -> None:
        self.deck_title.setFocus()
        self.deck_title.selectAll()

    def _autosave(self) -> None:
        if not self._dirty or not self._has_content():
            return
        if self._autosave_worker is not None and self._autosave_worker.isRunning():
            return
        fingerprint = project_fingerprint(self.deck, self.settings)
        if fingerprint == self._autosave_fingerprint:
            # Semmi nem változott a legutóbbi mentés óta: nincs mit újraírni.
            return
        worker = _AutosaveWorker(
            self.deck.model_copy_deep(),
            self.settings.normalized(),
            AUTOSAVE_PATH,
            fingerprint,
            self,
        )
        worker.saved.connect(self._on_autosave_saved)
        worker.failed.connect(self._on_autosave_failed)
        worker.finished.connect(self._on_autosave_finished)
        worker.finished.connect(worker.deleteLater)
        self._autosave_worker = worker
        worker.start()

    def _on_autosave_saved(self, fingerprint: str) -> None:
        self._autosave_fingerprint = fingerprint

    def _on_autosave_failed(self, message: str) -> None:
        self.status.setText(f"Az automatikus mentés nem sikerült: {message}")

    def _on_autosave_finished(self) -> None:
        if self.sender() is self._autosave_worker:
            self._autosave_worker = None

    def _wait_for_autosave(self) -> None:
        worker = self._autosave_worker
        if worker is not None and worker.isRunning():
            worker.wait(5000)

    def _clear_autosave(self) -> None:
        self._wait_for_autosave()
        try:
            if AUTOSAVE_PATH.is_file():
                AUTOSAVE_PATH.unlink()
        except OSError:
            pass
        self._autosave_fingerprint = ""

    def _maybe_restore_autosave(self) -> None:
        if self._dirty or self._project_path is not None:
            return
        if not AUTOSAVE_PATH.is_file():
            return
        answer = QMessageBox.question(
            self,
            "Korábbi munka",
            "Találtam egy automatikusan mentett, be nem fejezett munkát.\n"
            "Visszaállítsam?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            loaded = load_project(AUTOSAVE_PATH)
        except (ProjectError, OSError) as exc:
            self.status.setText(f"A félbehagyott munka nem nyitható meg: {exc}")
            return
        self.deck = loaded.deck
        self._document_id += 1
        self.history.clear()
        self._dirty = True
        self._last_snapshot = 0.0
        self._autosave_fingerprint = project_fingerprint(self.deck, self.settings)
        self._refresh_all(0)
        self._update_window_title()
        self.status.setText("A korábbi, nem mentett munka visszaállítva.")


def _vline() -> QFrame:
    line = QFrame()
    line.setObjectName("VLine")
    line.setFixedWidth(1)
    line.setFixedHeight(22)
    return line


def _layout_name(layout: Layout) -> str:
    from .widgets import LAYOUT_TILES

    for value, label in LAYOUT_TILES:
        if value is layout:
            return label
    return str(layout)


def _starter_deck() -> Deck:
    return Deck(
        title="Új diasor",
        subtitle="",
        author="",
        slides=[Slide(title="Új diasor", bullets=[], layout=Layout.TITLE)],
    )


__all__ = ["MainWindow", "AI_ACTIONS"]
