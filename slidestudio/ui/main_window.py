"""DiaStudio főablak: négy lépés – téma, vázlat, diák szerkesztése, export."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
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
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..exporters import (
    slide_minutes,
)
from ..errors import friendly_error
from ..history import DeckHistory
from ..images import (
    ImageService,
    attribution_html,
)
from ..llm import expected_duration_text
from ..models import (
    FAILED,
    PLANNED,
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
)
from ..quality import check_deck, plan_summary
from ..templates.themes import get_theme
from .controllers import (
    AI_ACTIONS,
    AIController,
    ExportController,
    GenerationController,
    ProjectController,
    SaveController,
)
from .controllers.project_controller import starter_deck
from .image_dialog import ImageSearchDialog
from .presenter import PresenterWindow
from .preview import SlidePreview, slide_pixmap
from .ai_help import AIHelpDialog
from .export_check import ExportCheckDialog
from .export_page import ExportPage
from .outline_page import OutlinePage
from .quiz_picker import QuizPickerDialog
from .settings_dialog import SettingsDialog
from .slide_ai import SlideAIWorker
from .steps import (
    STEP_EDIT,
    STEP_EXPORT,
    STEP_OUTLINE,
    STEP_TOPIC,
    STEPS,
    EmptyState,
    StepBar,
)
from .topic_page import STARTER_TITLE, TopicPage
from .uithemes import build_stylesheet, get_ui_palette, ui_theme_choices
from .widgets import ColorField, LayoutPicker, hint_label, section_label

_AUTOSAVE_INTERVAL_MS = 30_000


_NO_IMAGE = "Még nincs kép. Keress egyet, vagy húzz ide egy képfájlt."
_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")


def _dropped_image(mime) -> str:
    """Az ablakba húzott első képfájl útvonala, vagy üres szöveg."""
    paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
    return next((path for path in paths if path.lower().endswith(_IMAGE_SUFFIXES)), "")


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings.normalized()
        self.theme = get_theme(self.settings.theme)
        self.deck: Deck = starter_deck()
        self.history = DeckHistory()
        self._index = 0
        self._loading = False
        self._dirty = False
        self._project_path: Path | None = None
        self._last_snapshot = 0.0
        self._zoom: float | None = None
        self._pending_drag_snapshot: dict | None = None
        # Diasorcserénél nő: régi művelet eredménye ne kerülhessen az új diasorba.
        self._document_id = 0
        self._presenter: PresenterWindow | None = None
        self._step_index = STEP_TOPIC
        # Igaz, ha a tanár üres diával kezdett: ilyenkor nem kell az útbaigazítás.
        self._started_blank = False

        # A párbeszédek és a szál osztálya itt, híváskor oldódik fel: így egy helyen
        # cserélhető (a tesztek is ezt használják).
        self.project = ProjectController(self)
        self.saving = SaveController(self)
        self.ai = AIController(self, make_worker=lambda *a, **k: SlideAIWorker(*a, **k))
        self.generation = GenerationController(self)
        self._image_service: ImageService | None = None
        self.setAcceptDrops(True)
        self.export = ExportController(
            self,
            make_check=lambda *a, **k: ExportCheckDialog(*a, **k),
            make_picker=lambda *a, **k: QuizPickerDialog(*a, **k),
        )

        self.setMinimumSize(1120, 680)
        self.resize(1400, 880)
        self._build_ui()
        self._apply_ui_palette(self.settings.ui_theme, persist=False)
        self._refresh_all(0)
        self._update_history_buttons()
        self._update_window_title()
        self._update_duration_hint()
        self.status.setText("Írd be a témát, vagy nyisd meg egy korábbi munkádat.")
        QTimer.singleShot(350, self.ai.check_ollama)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(_AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self.saving.autosave)
        self._autosave_timer.start()
        QTimer.singleShot(600, self.saving.maybe_restore_autosave)
        self.go_to_step(STEP_TOPIC)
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
        self.step_bar = StepBar()
        self.step_bar.step_selected.connect(self.go_to_step)
        outer.addWidget(self.step_bar)

        self.pages = QStackedWidget()
        self.topic_page = self._build_topic_page()
        self.outline_page = self._build_outline_page()
        self.editor_page = self._build_editor_page()
        self.export_page = self._build_export_page()
        self.empty_page = EmptyState()
        self.empty_page.go_first.connect(lambda: self.go_to_step(STEP_TOPIC))
        self.empty_page.start_blank.connect(self._start_blank)
        for page in (
            self.topic_page,
            self.outline_page,
            self.editor_page,
            self.export_page,
            self.empty_page,
        ):
            self.pages.addWidget(page)
        outer.addWidget(self.pages, 1)
        outer.addWidget(self._build_statusbar())

        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._redo)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self.saving.save())
        QShortcut(
            QKeySequence("Ctrl+Shift+S"),
            self,
            activated=lambda: self.saving.save(save_as=True),
        )
        QShortcut(QKeySequence("Ctrl+Shift+O"), self, activated=self.project.open_recent)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.project.open_dialog)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=lambda: self._add_slide())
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

        self.undo_button = QPushButton("↶ Visszavonás")
        self.undo_button.setObjectName("Ghost")
        self.undo_button.setToolTip("Az utolsó módosítás visszavonása (Ctrl+Z)")
        self.undo_button.clicked.connect(self._undo)
        row.addWidget(self.undo_button)

        self.redo_button = QPushButton("↷ Újra")
        self.redo_button.setObjectName("Ghost")
        self.redo_button.setToolTip("A visszavont módosítás ismét érvényes lesz (Ctrl+Y)")
        self.redo_button.clicked.connect(self._redo)
        row.addWidget(self.redo_button)

        row.addWidget(_vline())

        self.ui_theme_combo = QComboBox()
        self.ui_theme_combo.setObjectName("TopCombo")
        self.ui_theme_combo.setToolTip("A program színei (a diákat nem változtatja meg)")
        for key, name in ui_theme_choices():
            self.ui_theme_combo.addItem(name, key)
        self.ui_theme_combo.currentIndexChanged.connect(self._on_ui_theme_changed)
        row.addWidget(self.ui_theme_combo)

        settings_button = QPushButton("Beállítások")
        settings_button.setObjectName("Ghost")
        settings_button.setToolTip("AI, képkeresés, képek mérete, megjelenés")
        settings_button.clicked.connect(self._open_settings)
        row.addWidget(settings_button)

        self.present_button = QPushButton("▶ Vetítés")
        self.present_button.setToolTip("Teljes képernyős előadói nézet (Ctrl+Shift+P)")
        self.present_button.clicked.connect(self._present)
        row.addWidget(self.present_button)

        save_button = QPushButton("Mentés")
        save_button.setToolTip("A munkád mentése, hogy később folytathasd (Ctrl+S)")
        save_button.clicked.connect(lambda: self.saving.save())
        row.addWidget(save_button)

        self.project_button = QPushButton("Projekt")
        menu = QMenu(self.project_button)
        menu.addAction("Új projekt", self.project.new_project)
        menu.addAction("Megnyitás…", self.project.open_dialog)
        menu.addAction("Legutóbbi projektek…\tCtrl+Shift+O", self.project.open_recent)
        menu.addSeparator()
        menu.addAction("Mentés", lambda: self.saving.save())
        menu.addAction("Mentés másként…", lambda: self.saving.save(save_as=True))
        self.project_button.setMenu(menu)
        row.addWidget(self.project_button)
        return bar

    # ------------------------------------------------------------ lépések

    def _build_topic_page(self) -> TopicPage:
        page = TopicPage()
        page.field_changed.connect(self._on_deck_field)
        page.blank_requested.connect(self._start_blank)
        page.open_requested.connect(self.project.open_recent)
        page.minutes_spin.valueChanged.connect(self._apply_lesson_minutes)
        page.minutes_spin.setToolTip("Ehhez igazodik a diákra jutó idő")
        page.theme_combo.currentIndexChanged.connect(self._on_deck_theme_changed)
        page.count_changed.connect(self._update_duration_hint)
        self.lesson_minutes_spin = page.minutes_spin
        self.deck_theme_combo = page.theme_combo

        help_row = QHBoxLayout()
        self.ai_help_button = QPushButton("Hogyan állítsam be az AI-t?")
        self.ai_help_button.clicked.connect(self._show_ai_help)
        self.ai_retry_button = QPushButton("Újra ellenőrzöm")
        self.ai_retry_button.clicked.connect(self.ai.check_ollama)
        for button in (self.ai_help_button, self.ai_retry_button):
            button.setVisible(False)
            help_row.addWidget(button)
        help_row.addStretch(1)
        page.add_notice_actions(help_row)
        return page

    def _build_outline_page(self) -> OutlinePage:
        page = OutlinePage()
        page.title_changed.connect(self._on_outline_title)
        page.focus_changed.connect(self._on_outline_focus)
        page.ai_add_requested.connect(self.generation.insert_after)
        page.layout_changed.connect(self._set_slide_layout)
        page.add_requested.connect(self._add_slide)
        page.remove_requested.connect(self._remove_slide)
        page.move_requested.connect(self._move_slide)
        return page

    def _build_editor_page(self) -> QWidget:
        page = QWidget()
        body = QHBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.filmstrip = self._build_filmstrip()
        self.editor_panel = self._build_editor()
        self.stage = self._build_stage()
        body.addWidget(self.filmstrip)
        body.addWidget(self.stage, 1)
        body.addWidget(self.editor_panel)
        return page

    def _build_export_page(self) -> ExportPage:
        page = ExportPage()
        page.export_requested.connect(self.export.run)
        page.present_requested.connect(self._present)
        page.save_requested.connect(lambda: self.saving.save())
        page.check_requested.connect(self.export.show_issues)
        return page

    def go_to_step(self, index: int) -> None:
        """Lépésváltás; üres diasornál a 2–4. lépés az elsőhöz irányít."""
        if self.preview.is_editing:
            self.setFocus()
        self._step_index = max(STEP_TOPIC, min(index, STEP_EXPORT))
        if self._step_index == STEP_OUTLINE:
            self.outline_page.load(self.deck, self._index)
        # A futó generálás haladása lépésváltáskor is látszódjon.
        if not self.generation.busy():
            self.status.setText("")
        self._update_steps()

    def _update_steps(self) -> None:
        index = self._step_index
        blank = self._is_blank()
        done = set()
        if not blank:
            done.add(STEP_TOPIC)
            if len(self.deck.slides) > 1:
                done.add(STEP_OUTLINE)
                if not any(slide.state for slide in self.deck.slides):
                    done.add(STEP_EDIT)
        self.step_bar.set_state(index, frozenset(done))
        empty = blank and index != STEP_TOPIC
        self.pages.setCurrentIndex(len(STEPS) if empty else index)
        self.back_button.setVisible(index > STEP_TOPIC)
        # Generálás közben a szélesség a haladásé; lépni a fenti lépéssávval is lehet.
        running = self.generation.busy()
        self.next_button_step.setVisible(
            index < STEP_EXPORT and not blank and not running
        )
        states = [slide.state for slide in self.deck.slides]
        waiting = not blank and any(states) and index in (STEP_OUTLINE, STEP_EDIT)
        self.generate_button.setVisible(index == STEP_TOPIC and not running)
        self.generate_all_button.setVisible(waiting and not running)
        self.generate_all_button.setText(
            "Összes dia elkészítése AI-val"
            if all(states)
            else f"A hiányzó {sum(map(bool, states))} dia elkészítése AI-val"
        )
        # Lépésenként egyetlen gomb legyen kiemelve: a következő teendő.
        next_is_main = index != STEP_TOPIC and not waiting
        _set_style_name(self.next_button_step, "Primary" if next_is_main else "")
        if index > STEP_TOPIC:
            self.back_button.setText(f"‹ Vissza: {STEPS[index - 1].title}")
        if index < STEP_EXPORT:
            self.next_button_step.setText(f"Tovább: {STEPS[index + 1].title} ›")
        if index == STEP_EXPORT:
            self.export_page.set_issue_count(len(check_deck(self.deck)))

    def _start_blank(self) -> None:
        self._started_blank = True
        slide = self.deck.slides[0]
        if not slide.has_text:
            slide.state = PLANNED
        if slide.title == STARTER_TITLE and self.deck.title != STARTER_TITLE:
            slide.title = self.deck.title
        self._refresh_all(self._index)
        self.go_to_step(STEP_OUTLINE)
        self.status.setText("Írd be a címdia címét, majd adj hozzá új diákat.")

    def _is_blank(self) -> bool:
        """Csak a kezdő dia van meg, tartalom nélkül."""
        if self._started_blank or self._project_path is not None:
            return False
        if len(self.deck.slides) != 1:
            return False
        slide = self.deck.slides[0]
        return slide.title == STARTER_TITLE and not (
            slide.bullets or slide.notes or slide.questions or slide.image_path
        )

    def _on_deck_field(self, name: str, value) -> None:
        """Az 1. lépés egyik mezője változott."""
        if self._loading or getattr(self.deck, name) == value:
            return
        self._push_history()
        setattr(self.deck, name, value)
        if name == "title":
            self.deck_title.setText(value)
        self._mark_dirty()
        self._refresh_preview()
        self._update_history_buttons()

    def _on_outline_title(self, row: int, text: str) -> None:
        slide = self.deck.slide(row)
        title = text.strip() or "Cím nélküli dia"
        if slide is None or slide.title == title:
            return
        self._push_history(force=True)
        slide.title = title
        self._mark_dirty()
        self._update_filmstrip_item(row)
        self.outline_page.update_row(row, slide)
        if row == self._index:
            self._load_slide(row)

    def _on_outline_focus(self, row: int, text: str) -> None:
        slide = self.deck.slide(row)
        if slide is None or slide.focus == text.strip():
            return
        self._push_history(force=True)
        slide.focus = text.strip()
        self._mark_dirty()
        self._update_history_buttons()

    def _update_duration_hint(self, *_args) -> None:
        self.topic_page.duration_hint.setText(
            expected_duration_text(
                self.settings.ollama_model, self.topic_page.count_spin.value()
            )
        )

    def _show_ai_help(self) -> None:
        AIHelpDialog(self.settings.ollama_model, self).exec()

    def set_ai_state(self, ok: bool, message: str) -> None:
        """Az AI elérhetősége: állapotjelző, és hiba esetén útbaigazítás."""
        self._set_status_dot("#2E9E5B" if ok else "#C4453B", message)
        self.ai_state_label.setText("AI: működik" if ok else "AI: nem érhető el")
        self.topic_page.show_ai_notice("" if ok else message)
        self.ai_help_button.setVisible(not ok)
        self.ai_retry_button.setVisible(not ok)

    def _build_filmstrip(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("Filmstrip")
        frame.setFixedWidth(252)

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
        collapse = QPushButton("Elrejtés")
        collapse.setObjectName("Ghost")
        collapse.setToolTip("A dialista elrejtése, hogy nagyobb legyen az előnézet")
        collapse.clicked.connect(lambda: self._toggle_filmstrip(True))
        head.addWidget(collapse)
        layout.addLayout(head)

        self.list = QListWidget()
        self.list.setObjectName("FilmstripList")
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setIconSize(QSize(112, 63))
        self.list.setWordWrap(True)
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

        add_button = QPushButton("＋ Új dia")
        add_button.setToolTip("Új dia beszúrása (Ctrl+N)")
        add_button.clicked.connect(lambda: self._add_slide())
        layout.addWidget(add_button)
        add_ai_button = QPushButton("＋ Új dia AI-val")
        add_ai_button.setToolTip("Az AI a szomszédos diákhoz illő diát ír ide")
        add_ai_button.clicked.connect(
            lambda: self.generation.insert_after(self._index)
        )
        layout.addWidget(add_ai_button)

        row = QHBoxLayout()
        row.setSpacing(6)
        duplicate = QPushButton("Másolat")
        duplicate.setToolTip("Az aktuális dia másolata")
        duplicate.setObjectName("Mini")
        duplicate.clicked.connect(lambda: self._duplicate_slide(self._index))
        remove = QPushButton("Törlés")
        remove.setObjectName("Mini")
        remove.clicked.connect(lambda: self._remove_slide(self._index))
        row.addWidget(duplicate)
        row.addWidget(remove)
        layout.addLayout(row)
        order = QHBoxLayout()
        order.setSpacing(6)
        for text, delta in (("▲ Feljebb", -1), ("▼ Lejjebb", 1)):
            button = QPushButton(text)
            button.setObjectName("Mini")
            button.setToolTip("A dia áthelyezése – húzással is megy")
            button.clicked.connect(lambda _=False, d=delta: self._move_slide(self._index, d))
            order.addWidget(button)
        layout.addLayout(order)
        return frame

    def _build_editor(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setFixedWidth(384)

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

        self.ai_button = QPushButton("AI-segítség")
        self.ai_button.setToolTip("Az aktuális dia átírása vagy kiegészítése AI-val")
        ai_menu = QMenu(self.ai_button)
        for action, label in AI_ACTIONS:
            ai_menu.addAction(
                label, lambda checked=False, value=action: self.ai.start_slide_ai(value)
            )
        self.ai_button.setMenu(ai_menu)
        head.addWidget(self.ai_button)
        outer.addLayout(head)
        self.regenerate_button = QPushButton("Újragenerálás – csak ez a dia")
        self.regenerate_button.setToolTip(
            "Az AI újraírja ennek a diának a szövegét a vázlat alapján"
        )
        self.regenerate_button.clicked.connect(
            lambda: self.generation.regenerate(self._index)
        )
        outer.addWidget(self.regenerate_button)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.addTab(_scrolled(self._build_content_tab()), "Szöveg")
        self.tabs.addTab(_scrolled(self._build_appearance_tab()), "Kép és szín")
        self.tabs.addTab(_scrolled(self._build_notes_tab()), "Jegyzet")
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
        self.bullets_ai_button = QPushButton("Új vázlatpontok AI-val")
        self.bullets_ai_button.setObjectName("Mini")
        self.bullets_ai_button.setToolTip("Csak a pontokat cseréli, a cím és a jegyzet marad")
        self.bullets_ai_button.clicked.connect(
            lambda: self.generation.regenerate_bullets(self._index)
        )
        layout.addWidget(self.bullets_ai_button)

        layout.addWidget(section_label("A dia típusa"))
        self.layout_picker = LayoutPicker()
        self.layout_picker.layout_selected.connect(self._on_layout_selected)
        layout.addWidget(self.layout_picker)

        layout.addWidget(section_label("Idő erre a diára"))
        minutes_row = QHBoxLayout()
        minutes_row.setSpacing(8)
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(0, 120)
        self.minutes_spin.setSpecialValueText("automatikus")
        self.minutes_spin.setSuffix(" perc")
        self.minutes_spin.setToolTip(
            "Automatikus esetben a program osztja el az óra idejét a diák között"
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
        minutes_row.addStretch(1)
        layout.addLayout(minutes_row)
        self.plan_hint = QLabel("")
        self.plan_hint.setObjectName("Muted")
        self.plan_hint.setToolTip("A diákra osztott idő összege az óra hosszához képest")
        layout.addWidget(self.plan_hint)

        layout.addWidget(
            hint_label(
                "Az előnézeten a szövegre duplán kattintva is átírhatod."
            )
        )
        return page

    def _build_appearance_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(section_label("Mit ábrázoljon a kép?"))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.image_edit = QLineEdit()
        self.image_edit.setPlaceholderText("angolul, például: green leaf")
        self.image_edit.textEdited.connect(self._apply_fields)
        layout.addWidget(self.image_edit)
        self.image_search_button = QPushButton("Kép keresése…")
        self.image_search_button.clicked.connect(self._open_image_search)
        row.addWidget(self.image_search_button)
        self.image_file_button = QPushButton("Saját kép…")
        self.image_file_button.setToolTip(
            "Kép a gépedről. Be is húzhatod a képfájlt az ablakba."
        )
        self.image_file_button.clicked.connect(self._choose_image_file)
        row.addWidget(self.image_file_button)
        self.image_clear_button = QPushButton("Kép nélkül")
        self.image_clear_button.setToolTip(
            "Leveszi a képet, és a szöveg a teljes diát megkapja"
        )
        self.image_clear_button.clicked.connect(self._remove_image)
        row.addWidget(self.image_clear_button)
        layout.addLayout(row)
        layout.addWidget(section_label("Kép illesztése"))
        self.fit_combo = QComboBox()
        self.fit_combo.addItem("Kitölti a helyét (a széle lemaradhat)", ImageFit.COVER.value)
        self.fit_combo.addItem("A teljes kép látszik (keret maradhat)", ImageFit.CONTAIN.value)
        self.fit_combo.currentIndexChanged.connect(self._on_fit_changed)
        layout.addWidget(self.fit_combo)

        self.image_thumb = QLabel(_NO_IMAGE)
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
        layout.addWidget(section_label("Csak ennek a diának a színei"))
        colors = QVBoxLayout()
        colors.setSpacing(8)
        self.accent_field = ColorField("Kiemelő szín")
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
            "Csak te látod vetítés közben – a dián nem jelenik meg."
        )
        self.notes_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.notes_edit, 1)

        layout.addWidget(section_label("Ellenőrző kérdések"))
        self.questions_edit = QPlainTextEdit()
        self.questions_edit.setPlaceholderText(
            "Soronként egy kérdés. Ezekből készül a dolgozat."
        )
        self.questions_edit.setFixedHeight(92)
        self.questions_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.questions_edit)

        layout.addWidget(section_label("Válaszok (a kérdések sorrendjében)"))
        self.answers_edit = QPlainTextEdit()
        self.answers_edit.setPlaceholderText(
            "Soronként egy válasz. Csak a tanári példányba kerül."
        )
        self.answers_edit.setFixedHeight(76)
        self.answers_edit.textChanged.connect(self._apply_fields)
        layout.addWidget(self.answers_edit)

        ai_row = QHBoxLayout()
        ai_row.setSpacing(6)
        suggest = QPushButton("Jegyzet AI-val")
        suggest.setObjectName("Mini")
        suggest.clicked.connect(lambda: self.ai.start_slide_ai("notes"))
        ask = QPushButton("Kérdések AI-val")
        ask.setObjectName("Mini")
        ask.setToolTip("Két ellenőrző kérdés és a hozzájuk tartozó válasz készítése")
        ask.clicked.connect(lambda: self.ai.start_slide_ai("questions"))
        self.notes_ai_button, self.questions_ai_button = suggest, ask
        ai_row.addWidget(suggest)
        ai_row.addWidget(ask)
        layout.addLayout(ai_row)
        return page

    def _build_stage(self) -> QFrame:
        stage = QFrame()
        stage.setObjectName("Stage")

        layout = QVBoxLayout(stage)
        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.show_list_button = QPushButton("Dialista")
        self.show_list_button.setToolTip("Az elrejtett dialista megjelenítése")
        self.show_list_button.clicked.connect(lambda: self._toggle_filmstrip(False))
        self.show_list_button.setVisible(False)
        bar.addWidget(self.show_list_button)

        self.prev_button = QPushButton("‹ Előző")
        self.prev_button.clicked.connect(lambda: self._step(-1))
        bar.addWidget(self.prev_button)

        self.nav_label = QLabel("1 / 1")
        self.nav_label.setObjectName("Muted")
        self.nav_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nav_label.setMinimumWidth(54)
        bar.addWidget(self.nav_label)

        self.next_button = QPushButton("Következő ›")
        self.next_button.clicked.connect(lambda: self._step(1))
        bar.addWidget(self.next_button)
        bar.addStretch(1)

        self.zoom_combo = QComboBox()
        self.zoom_combo.setToolTip("Az előnézet nagysága")
        for label, zoom in (
            ("Ablakhoz igazítva", None),
            ("50%-os méret", 0.5),
            ("75%-os méret", 0.75),
            ("100%-os méret", 1.0),
        ):
            self.zoom_combo.addItem(label, zoom)
        self.zoom_combo.currentIndexChanged.connect(
            lambda _i: self._set_zoom(self.zoom_combo.currentData())
        )
        bar.addWidget(self.zoom_combo)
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
        bar.setFixedHeight(62)
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(8)

        self.back_button = QPushButton("‹ Vissza")
        self.back_button.clicked.connect(lambda: self.go_to_step(self._step_index - 1))
        row.addWidget(self.back_button)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #9AA4AE; font-size: 11pt;")
        row.addWidget(self.status_dot)
        self.ai_state_label = QLabel("AI: ellenőrzés…")
        self.ai_state_label.setObjectName("Muted")
        row.addWidget(self.ai_state_label)
        row.addWidget(_vline())

        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setMinimumWidth(80)
        row.addWidget(self.status, 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(110)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        row.addWidget(self.progress)
        self.cancel_button = QPushButton("Megszakítás")
        self.cancel_button.clicked.connect(self.generation.cancel)
        self.cancel_button.setVisible(False)
        row.addWidget(self.cancel_button)

        self.next_button_step = QPushButton("Tovább ›")
        self.next_button_step.setObjectName("Primary")
        self.next_button_step.clicked.connect(
            lambda: self.go_to_step(self._step_index + 1)
        )
        row.addWidget(self.next_button_step)

        self.generate_button = QPushButton("Vázlat készítése AI-val")
        self.generate_button.setObjectName("Primary")
        self.generate_button.clicked.connect(self.generation.make_outline)
        row.addWidget(self.generate_button)

        self.generate_all_button = QPushButton("Összes dia elkészítése AI-val")
        self.generate_all_button.setObjectName("Primary")
        self.generate_all_button.clicked.connect(self.generation.generate_all)
        row.addWidget(self.generate_all_button)
        return bar

    # ------------------------------------------------------------ téma

    def _apply_ui_palette(self, key: str, *, persist: bool = False) -> None:
        palette = get_ui_palette(key)
        app = QApplication.instance()
        if app is not None:
            # A hivatkozások színét a stíluslap nem állítja, csak a paletta.
            colors = app.palette()
            colors.setColor(QPalette.ColorRole.Link, QColor(palette.accent))
            app.setPalette(colors)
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
        self.status.setText(f"A diák színvilága: {self.theme.name}")

    def _save_settings_quietly(self) -> None:
        try:
            self.settings.save()
        except OSError as exc:
            self.status.setText(f"A beállításokat nem tudtam menteni. {friendly_error(exc)}")

    # ------------------------------------------------------------ állapot

    @property
    def _slide(self) -> Slide | None:
        return self.deck.slide(self._index)

    def _refresh_all(self, select: int | None = None) -> None:
        self._loading = True
        self.list.clear()
        for index, slide in enumerate(self.deck.slides):
            item = QListWidgetItem(self._slide_label(slide, index))
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setIcon(self._thumbnail(slide, index))
            item.setSizeHint(QSize(0, 80))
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
        self.outline_page.load(self.deck, target)
        self._update_steps()

    def _thumbnail(self, slide: Slide, index: int) -> QIcon:
        """Keretes bélyegkép: a fehér dia a fehér listán is elkülönüljön."""
        pixmap = slide_pixmap(slide, self.deck, index, self.theme, 224)
        painter = QPainter(pixmap)
        painter.setPen(QPen(QColor(128, 138, 150, 150), 2))
        size = pixmap.deviceIndependentSize()
        painter.drawRect(QRectF(1, 1, size.width() - 2, size.height() - 2))
        painter.end()
        icon = QIcon(pixmap)
        # A kijelölt sor bélyegképét a Qt ne színezze át.
        icon.addPixmap(pixmap, QIcon.Mode.Selected)
        return icon

    def _update_filmstrip_counts(self) -> None:
        total = len(self.deck.slides)
        self.slide_count_label.setText(f"{total} dia")
        self.nav_label.setText(f"{self._index + 1} / {total}")
        self.slide_index_label.setText(f"{self._index + 1} / {total}")

    def _refresh_filmstrip_icons(self) -> None:
        for index, slide in enumerate(self.deck.slides):
            item = self.list.item(index)
            if item is not None:
                item.setIcon(
                    self._thumbnail(slide, index)
                )

    def _update_filmstrip_item(self, index: int) -> None:
        item = self.list.item(index)
        slide = self.deck.slide(index)
        if item is None or slide is None:
            return
        item.setText(self._slide_label(slide, index))
        item.setToolTip(f"{index + 1}. dia · {slide.title}")
        item.setIcon(self._thumbnail(slide, index))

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
        self.topic_page.load(self.deck)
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
        self._text_written(slide)
        self._mark_dirty()
        self._update_filmstrip_item(self._index)
        self._refresh_preview()
        self._update_minutes_hint()
        self._update_history_buttons()

    def _text_written(self, slide: Slide) -> None:
        """Amire a tanár maga írt szöveget, azt az AI már ne tekintse üresnek."""
        if slide.state and slide.has_text:
            slide.state = ""
            self._update_steps()

    def _on_deck_title(self, text: str) -> None:
        if self._loading:
            return
        title = text.strip() or "Névtelen diasor"
        if self.deck.title == title:
            return
        self._push_history()
        self.deck.title = title
        self.topic_page.load(self.deck)
        self._mark_dirty()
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
        self._text_written(slide)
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

    def _add_slide(self, after: int | None = None, *, focus: str = "") -> None:
        self._push_history(force=True)
        row = self._index if after is None else after
        position = min(row + 1, len(self.deck.slides))
        self.deck.slides.insert(
            position,
            Slide(title="Új dia", layout=Layout.CONTENT, focus=focus, state=PLANNED),
        )
        self._mark_dirty()
        self._refresh_all(position)
        self._update_history_buttons()
        self.status.setText("Új dia beszúrva.")

    def _move_slide(self, row: int, delta: int) -> None:
        target = row + delta
        if not (0 <= row < len(self.deck.slides) and 0 <= target < len(self.deck.slides)):
            return
        self._push_history(force=True)
        slides = self.deck.slides
        slides[row], slides[target] = slides[target], slides[row]
        self._mark_dirty()
        self._refresh_all(target)
        self._update_history_buttons()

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
        self.status.setText("A dia másolata elkészült.")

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
            item.setText(self._slide_label(self.deck.slides[row], row))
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
        duplicate = menu.addAction("Másolat készítése")
        menu.addSeparator()
        remove = menu.addAction("Törlés")
        chosen = menu.exec(self.list.mapToGlobal(position))
        if chosen is duplicate:
            self._duplicate_slide(row)
        elif chosen is remove:
            self._remove_slide(row)

    def _toggle_filmstrip(self, collapsed: bool) -> None:
        self.filmstrip.setVisible(not collapsed)
        self.show_list_button.setVisible(collapsed)
        self._update_filmstrip_counts()

    # ------------------------------------------------------------ megjelenés

    def _on_layout_selected(self, layout) -> None:
        if not self._loading:
            self._set_slide_layout(self._index, layout)

    def _set_slide_layout(self, row: int, layout) -> None:
        slide = self.deck.slide(row)
        value = normalize_layout(layout)
        if slide is None or slide.layout is value:
            return
        self._push_history(force=True)
        slide.layout = value
        self._mark_dirty()
        self._update_filmstrip_item(row)
        if row == self._index:
            self.layout_picker.set_layout(value)
            self._refresh_preview()
            self._update_minutes_hint()
        self._update_history_buttons()
        self.status.setText(f"A(z) {row + 1}. dia típusa: {_layout_name(value)}")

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
            self.image_thumb.setText(_NO_IMAGE)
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
                        license_name=slide.image_license,
                        license_url=slide.image_license_url,
                    )
                )
            else:
                self.credit_label.setText(
                    slide.image_credit
                    or "Saját kép"
                )

    def _open_image_search(self) -> None:
        slide = self._slide
        if slide is None:
            return
        # Egy példány él végig, hogy ugyanaz a keresés ne fogyassza újra a keretet.
        if self._image_service is None:
            self._image_service = ImageService(self.settings)
        dialog = ImageSearchDialog(
            self._image_service, slide.image_query or slide.title, self
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        asset, chosen, query = dialog.asset, dialog.chosen, dialog.query
        dialog.deleteLater()
        if not accepted or asset is None or chosen is None:
            return
        self._push_history(force=True)
        slide.image_query = query or slide.image_query
        self._put_image(
            slide,
            str(asset.path),
            url=chosen.download_url,
            source=chosen.source,
            author=chosen.author,
            author_url=chosen.author_url,
            page_url=chosen.page_url,
            title=chosen.title,
            license=chosen.license,
            license_url=chosen.license_url,
        )
        self.status.setText("A kép bekerült a diára, és a gépedre is mentettem.")

    def _choose_image_file(self) -> None:
        chosen, _selected = QFileDialog.getOpenFileName(
            self,
            "Saját kép kiválasztása",
            "",
            f"Képek ({' '.join(f'*{suffix}' for suffix in _IMAGE_SUFFIXES)})",
        )
        if chosen:
            self._use_image_file(chosen)

    def _use_image_file(self, path: str) -> None:
        slide = self._slide
        if slide is None:
            return
        try:
            asset = ImageService(self.settings, providers=[]).import_file(path)
        except Exception as exc:  # sérült vagy elérhetetlen fájl
            QMessageBox.warning(self, "A képet nem tudtam betenni", friendly_error(exc))
            return
        self._push_history(force=True)
        self._put_image(slide, str(asset.path))
        self.status.setText("A saját képed bekerült a diára.")

    def _put_image(self, slide: Slide, path: str, **source: str) -> None:
        slide.set_image(path, **source)
        if slide.layout not in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
            slide.layout = Layout.IMAGE_RIGHT
        self._image_changed(slide)

    def _remove_image(self) -> None:
        """Kép nélkül: a képes típus is megszűnik, így nem marad üres keret a dián."""
        slide = self._slide
        framed = slide is not None and slide.layout in (
            Layout.IMAGE_LEFT,
            Layout.IMAGE_RIGHT,
        )
        if slide is None or not (slide.image_path or slide.image_url or framed):
            return
        self._push_history(force=True)
        slide.set_image()
        if framed:
            slide.layout = Layout.CONTENT
        self._image_changed(slide)
        self.status.setText("Ez a dia kép nélkül marad.")

    def _image_changed(self, slide: Slide) -> None:
        self.layout_picker.set_layout(slide.layout)
        self._loading = True
        self.image_edit.setText(slide.image_query)
        self._loading = False
        self._update_image_thumb(slide)
        self._mark_dirty()
        self._refresh_preview()
        self._update_filmstrip_item(self._index)
        self.outline_page.update_row(self._index, slide)
        self._update_history_buttons()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._step_index == STEP_EDIT and _dropped_image(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        path = _dropped_image(event.mimeData())
        if path and self._step_index == STEP_EDIT:
            event.acceptProposedAction()
            self._use_image_file(path)

    # ------------------------------------------------------------ zoom

    def _set_zoom(self, zoom: float | None) -> None:
        self._zoom = zoom
        self.preview.set_zoom(zoom)
        index = self.zoom_combo.findData(zoom)
        self.zoom_combo.blockSignals(True)
        self.zoom_combo.setCurrentIndex(max(0, index))
        self.zoom_combo.blockSignals(False)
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

    # ------------------------------------------------------------ vezérlők

    def _start_slide_ai(self, action: str) -> None:
        self.ai.start_slide_ai(action)

    def _confirm_export(self, action: str) -> bool:
        return self.export.confirm_export(action)

    # ------------------------------------------------------------ AI-állapot

    def ai_busy(self) -> bool:
        return self.ai.busy() or self.generation.busy()

    def set_ai_buttons_enabled(self, enabled: bool) -> None:
        for button in (
            self.ai_button,
            self.regenerate_button,
            self.bullets_ai_button,
            self.notes_ai_button,
            self.questions_ai_button,
            self.generate_button,
            self.generate_all_button,
        ):
            button.setEnabled(enabled)

    def set_generating(self, running: bool) -> None:
        self.set_ai_buttons_enabled(not running)
        self.cancel_button.setVisible(running)
        self.progress.setVisible(running)
        self.progress.setRange(0, 0)
        self._refresh_states()
        self._update_steps()

    def show_generation(self, text: str, progress: tuple[int, int]) -> None:
        """Futó generálás: szöveg és „kész / összes” (0 összesnél határozatlan sáv)."""
        self.status.setText(text)
        self.status.setToolTip(text)
        ready, total = progress
        self.progress.setRange(0, total)
        self.progress.setValue(ready)

    def _refresh_states(self) -> None:
        for index, slide in enumerate(self.deck.slides):
            running = self.generation.is_running_on(slide)
            self.outline_page.update_row(index, slide, running=running)
            item = self.list.item(index)
            if item is not None:
                item.setText(self._slide_label(slide, index, running=running))

    @staticmethod
    def _slide_label(slide: Slide, index: int, *, running: bool = False) -> str:
        """A listában kevés a hely, ezért az állapot rövid, és a sorszám mellé kerül."""
        state = "készül…" if running else {PLANNED: "üres", FAILED: "hibás"}.get(slide.state)
        number = f"{index + 1:02d}"
        return f"{number}  ({state})\n{slide.title}" if state else f"{number}  {slide.title}"

    # ------------------------------------------------------------ eszközök

    def _set_busy(self, text: str) -> None:
        self.status.setText(text)
        self.progress.setVisible(True)
        self.export_page.set_busy(True)

    def _set_idle(self) -> None:
        self.progress.setVisible(False)
        self.export_page.set_busy(False)

    def _set_status_dot(self, color: str, tooltip: str) -> None:
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 11pt;")
        self.status_dot.setToolTip(tooltip)

    # ------------------------------------------------------------ dokumentum állapota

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

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.ai.busy() or self.export.busy():
            QMessageBox.information(
                self,
                "Folyamatban",
                "Még dolgozom. Várj, amíg az AI vagy az exportálás befejeződik.",
            )
            event.ignore()
            return
        if not self.saving.confirm_discard():
            event.ignore()
            return
        # A diánkénti generálás bármikor abbahagyható: a vázlat a projektben marad.
        self.generation.cancel()
        # A futó háttér-mentést be kell fejezni, különben a szál a kilépéskor megszakadna.
        self.saving.wait_for_autosave()
        event.accept()

    # ------------------------------------------------------------ beállítások, ugrás

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings = dialog.result_settings
        if settings is None:
            return
        self.settings = settings
        self._image_service = None
        try:
            self.settings.save()
        except OSError as exc:
            QMessageBox.warning(
                self, "A beállításokat nem tudtam menteni", friendly_error(exc)
            )
        self.theme = get_theme(self.settings.theme)
        self.preview.set_theme(self.theme)
        self._apply_ui_palette(self.settings.ui_theme)
        self._update_duration_hint()
        self._refresh_all(self._index)
        self._update_history_buttons()
        self.ai.check_ollama()
        self.status.setText("Beállítások mentve.")

    def _jump_to_slide(self, index: int) -> None:
        """Ugrás a megadott diára (export előtti hiányosság-listából)."""
        if not 0 <= index < len(self.deck.slides):
            return
        self.go_to_step(STEP_EDIT)
        # A currentRowChanged jelzés már betölti a diát.
        self.list.setCurrentRow(index)
        self.status.setText(
            f"Ugrás: {index + 1}. dia – {self.deck.slides[index].title}"
        )

    def _focus_lesson_minutes(self) -> None:
        """Az óra hossza mező előtérbe hozása az időkeret-figyelmeztetésből."""
        self.go_to_step(STEP_TOPIC)
        self.lesson_minutes_spin.setFocus()
        self.lesson_minutes_spin.selectAll()
        self.status.setText(
            "Állítsd be az óra hosszát, hogy beleférjenek a diák."
        )

    def _is_starter_deck(self) -> bool:
        if self._project_path is not None or self._dirty:
            return False
        if len(self.deck.slides) != 1:
            return False
        slide = self.deck.slides[0]
        return (
            self.deck.title.strip() in ("", STARTER_TITLE)
            and not slide.bullets
            and not slide.notes
            and not slide.questions
        )

    def _has_content(self) -> bool:
        return not self._is_starter_deck()

    def _focus_topic(self) -> None:
        self.topic_page.topic_edit.setFocus()


def _scrolled(page: QWidget) -> QScrollArea:
    """Kis képernyőn a mezők görgethetők, nem nyomódnak össze."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    return area


def _set_style_name(widget: QWidget, name: str) -> None:
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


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


__all__ = ["MainWindow", "AI_ACTIONS"]
