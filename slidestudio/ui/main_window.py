"""DiaStudio főablak: filmstrip, füles szerkesztő, zoomolható előnézet, exportok."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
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

from ..config import Settings
from ..exporters import (
    slide_minutes,
)
from ..history import DeckHistory
from ..images import (
    ImageService,
    attribution_html,
    provider_label,
)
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
)
from ..templates.themes import get_theme, theme_choices
from .controllers import (
    AI_ACTIONS,
    AIController,
    ExportController,
    ProjectController,
    SaveController,
)
from .controllers.project_controller import starter_deck
from .image_dialog import ImageSearchDialog
from .presenter import PresenterWindow
from .preview import SlidePreview, slide_pixmap
from ..quality import plan_summary
from .export_check import ExportCheckDialog
from .quiz_picker import QuizPickerDialog
from .settings_dialog import SettingsDialog
from .slide_ai import SlideAIWorker
from .uithemes import build_stylesheet, get_ui_palette, ui_theme_choices
from .widgets import ColorField, LayoutPicker, hint_label, section_label

_AUTOSAVE_INTERVAL_MS = 30_000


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

        # A párbeszédek és a szál osztálya itt, híváskor oldódik fel: így egy helyen
        # cserélhető (a tesztek is ezt használják).
        self.project = ProjectController(self)
        self.saving = SaveController(self)
        self.ai = AIController(self, make_worker=lambda *a, **k: SlideAIWorker(*a, **k))
        self.export = ExportController(
            self,
            make_check=lambda *a, **k: ExportCheckDialog(*a, **k),
            make_picker=lambda *a, **k: QuizPickerDialog(*a, **k),
        )

        self.setMinimumSize(1120, 720)
        self.resize(1400, 880)
        self._build_ui()
        self._apply_ui_palette(self.settings.ui_theme, persist=False)
        self._refresh_all(0)
        self._update_history_buttons()
        self._update_window_title()
        self.status.setText("Kész. Generálj diasort az Ollamával, vagy szerkeszd a diát.")
        QTimer.singleShot(350, self.ai.check_ollama)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(_AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self.saving.autosave)
        self._autosave_timer.start()
        QTimer.singleShot(600, self.saving.maybe_restore_autosave)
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
        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self.saving.save())
        QShortcut(
            QKeySequence("Ctrl+Shift+S"),
            self,
            activated=lambda: self.saving.save(save_as=True),
        )
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.project.open_dialog)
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
        menu.addAction("Új projekt", self.project.new_project)
        menu.addAction("Megnyitás…", self.project.open_dialog)
        recent = menu.addAction("Legutóbbi projektek…", self.project.open_recent)
        recent.setShortcut(QKeySequence("Ctrl+Shift+O"))
        menu.addSeparator()
        menu.addAction("Mentés", lambda: self.saving.save())
        menu.addAction("Mentés másként…", lambda: self.saving.save(save_as=True))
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
                label, lambda checked=False, value=action: self.ai.start_slide_ai(value)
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
        suggest.clicked.connect(lambda: self.ai.start_slide_ai("notes"))
        ask = QPushButton("Kérdések (AI)")
        ask.setObjectName("Mini")
        ask.setToolTip("Két ellenőrző kérdés és a hozzájuk tartozó válasz készítése")
        ask.clicked.connect(lambda: self.ai.start_slide_ai("questions"))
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
        generate.clicked.connect(self.ai.generate_deck)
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
        export_menu.addAction("Diasor – PPTX", lambda: self.export.export_deck("pptx"))
        export_menu.addAction("Diasor – PDF", lambda: self.export.export_deck("pdf"))
        export_menu.addAction("Diasor – HTML", lambda: self.export.export_deck("html"))
        export_menu.addSeparator()
        export_menu.addAction(
            "Tanári forgatókönyv…", lambda: self.export.export_handout(teacher=True)
        )
        export_menu.addAction(
            "Tanulói kivonat…", lambda: self.export.export_handout(teacher=False)
        )
        export_menu.addSeparator()
        export_menu.addAction(
            "Kérdésbank – tanári példány…", lambda: self.export.export_quiz(teacher=True)
        )
        export_menu.addAction(
            "Kérdésbank – tanulói példány…", lambda: self.export.export_quiz(teacher=False)
        )
        export_menu.addSeparator()
        export_menu.addAction("Tananyag-csomag…", self.export.export_package)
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

    # ------------------------------------------------------------ vezérlők

    def _start_slide_ai(self, action: str) -> None:
        self.ai.start_slide_ai(action)

    def _confirm_export(self, action: str) -> bool:
        return self.export.confirm_export(action)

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
                "Előbb fejeződjön be a futó AI- vagy exportművelet.",
            )
            event.ignore()
            return
        if not self.saving.confirm_discard():
            event.ignore()
            return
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
        self.ai.check_ollama()
        self.status.setText("Beállítások mentve.")

    def _jump_to_slide(self, index: int) -> None:
        """Ugrás a megadott diára (export előtti hiányosság-listából)."""
        if not 0 <= index < len(self.deck.slides):
            return
        # A currentRowChanged jelzés már betölti a diát.
        self.list.setCurrentRow(index)
        self.status.setText(
            f"Ugrás: {index + 1}. dia – {self.deck.slides[index].title}"
        )

    def _focus_lesson_minutes(self) -> None:
        """Az óra hossza mező előtérbe hozása az időkeret-figyelmeztetésből."""
        self.tabs.setCurrentIndex(0)
        self.lesson_minutes_spin.setFocus()
        self.lesson_minutes_spin.selectAll()
        self.status.setText(
            "Időkeret: állítsd be az óra hosszát a túllépés megszüntetéséhez."
        )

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
