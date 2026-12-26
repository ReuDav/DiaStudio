"""Diasor-generáló ablak – háttérszálon hívja az Ollamát és a képkeresést."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..errors import friendly_error
from ..images import ImageService
from ..llm import (
    DeckGenerator,
    GenerationRequest,
    IncompleteDeckError,
    OllamaClient,
    expected_duration_text,
)
from ..models import Deck
from ..templates.themes import get_theme

PURPOSE_CHOICES: list[tuple[str, str]] = [
    ("bemutato", "Új anyag bemutatása"),
    ("gyakorlas", "Gyakorlás / feladatok"),
    ("ismetles", "Ismétlés / összefoglalás"),
]


class GenerationWorker(QThread):
    succeeded = Signal(object, str)
    failed = Signal(str)
    # Hiányos válasz: hibaüzenet és az elkészült diák (vagy None).
    incomplete = Signal(str, object)

    def __init__(self, settings: Settings, request: GenerationRequest, with_images: bool) -> None:
        super().__init__()
        self.settings = settings
        self.request = request
        self.with_images = with_images

    def run(self) -> None:  # pragma: no cover - hálózat/LLM
        try:
            client = OllamaClient.from_settings(self.settings)
            deck = DeckGenerator(client).generate(self.request)
            report = "Diasor elkészült."
            if self.with_images:
                service = ImageService(self.settings)
                deck = service.attach_images(deck, get_theme(self.settings.theme))
                report += " " + service.report.summary + "."
            self.succeeded.emit(deck, report)
        except IncompleteDeckError as exc:
            self.incomplete.emit(str(exc), exc.partial)
        except Exception as exc:  # a felületnek minden hibát meg kell jelenítenie
            self.failed.emit(friendly_error(exc))


class GenerateDialog(QDialog):
    def __init__(
        self,
        settings: Settings,
        parent: QWidget | None = None,
        *,
        initial_topic: str = "",
        initial_audience: str = "",
        initial_minutes: int = 45,
        initial_purpose: str = "bemutato",
        initial_outline: str = "",
        initial_count: int = 8,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.deck: Deck | None = None
        self.report = ""
        self._worker: GenerationWorker | None = None
        self._partial: Deck | None = None
        self._started = 0.0
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._update_elapsed)

        self.setWindowTitle("Diasor generálása")
        self.setModal(True)
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(8)

        heading = QLabel("Diasor generálása")
        heading.setObjectName("H1")
        hint = QLabel(
            "Az AI tömör, jól olvasható diákat készít a témából."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(heading)
        root.addWidget(hint)
        root.addSpacing(8)

        topic_label = QLabel("Téma")
        topic_label.setObjectName("Section")
        self.topic_edit = QLineEdit(initial_topic)
        self.topic_edit.setPlaceholderText("pl. Fenntartható energiagazdálkodás")
        root.addWidget(topic_label)
        root.addWidget(self.topic_edit)

        outline_label = QLabel("Vázlat (nem kötelező)")
        outline_label.setObjectName("Section")
        self.outline_edit = QPlainTextEdit(initial_outline)
        self.outline_edit.setPlaceholderText("Soronként egy gondolat…")
        self.outline_edit.setFixedHeight(112)
        root.addWidget(outline_label)
        root.addWidget(self.outline_edit)

        context_label = QLabel("Kinek és mennyi időre készül?")
        context_label.setObjectName("Section")
        root.addWidget(context_label)
        self.audience_edit = QLineEdit(initial_audience)
        self.audience_edit.setPlaceholderText(
            "pl. 9. évfolyam, biológia – vagy kezdő kollégák"
        )
        self.audience_edit.setToolTip(
            "Az AI ehhez igazítja a nyelvezetet, a példákat és a jegyzet mélységét."
        )
        root.addWidget(self.audience_edit)

        row = QHBoxLayout()
        row.setSpacing(16)

        minutes_box = QVBoxLayout()
        minutes_box.setSpacing(4)
        minutes_label = QLabel("Óra hossza (perc)")
        minutes_label.setObjectName("Section")
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(5, 300)
        self.minutes_spin.setSingleStep(5)
        self.minutes_spin.setValue(initial_minutes or 45)  # a tartomány 5–300 közé vágja
        self.minutes_spin.setToolTip(
            "Az exportált tananyagban diánkénti időkeretként jelenik meg."
        )
        minutes_box.addWidget(minutes_label)
        minutes_box.addWidget(self.minutes_spin)
        row.addLayout(minutes_box, 1)

        purpose_box = QVBoxLayout()
        purpose_box.setSpacing(4)
        purpose_label = QLabel("Cél")
        purpose_label.setObjectName("Section")
        self.purpose_combo = QComboBox()
        for key, label in PURPOSE_CHOICES:
            self.purpose_combo.addItem(label, key)
        index = self.purpose_combo.findData(initial_purpose)
        self.purpose_combo.setCurrentIndex(max(0, index))
        purpose_box.addWidget(purpose_label)
        purpose_box.addWidget(self.purpose_combo)
        row.addLayout(purpose_box, 1)
        root.addLayout(row)

        row = QHBoxLayout()
        row.setSpacing(16)
        count_box = QVBoxLayout()
        count_box.setSpacing(4)
        count_label = QLabel("Diák száma")
        count_label.setObjectName("Section")
        self.count_spin = QSpinBox()
        self.count_spin.setRange(3, 30)
        self.count_spin.setValue(initial_count)
        count_box.addWidget(count_label)
        count_box.addWidget(self.count_spin)
        row.addLayout(count_box, 1)

        self.images_check = QCheckBox("Képek keresése")
        self.images_check.setChecked(True)
        self.images_check.setToolTip("Az AI minden képes diához keres egy képet.")
        row.addWidget(self.images_check, 2, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(row)

        self.duration_hint = QLabel("")
        self.duration_hint.setObjectName("Muted")
        self.duration_hint.setWordWrap(True)
        root.addWidget(self.duration_hint)
        self.count_spin.valueChanged.connect(self._update_duration_hint)
        self._update_duration_hint()

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        root.addWidget(self.progress)
        root.addWidget(self.status)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
        )
        self.generate_button = QPushButton("Generálás")
        self.generate_button.setObjectName("Primary")
        self.buttons.addButton(self.generate_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self.keep_button = QPushButton("")
        self.keep_button.setObjectName("Ghost")
        self.keep_button.setVisible(False)
        self.keep_button.clicked.connect(self._keep_partial)
        self.buttons.addButton(self.keep_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        self.buttons.rejected.connect(self.reject)
        self.generate_button.clicked.connect(self._start)
        root.addSpacing(8)
        root.addWidget(self.buttons)

    # ------------------------------------------------------------ állapot

    def _update_duration_hint(self, *_args) -> None:
        self.duration_hint.setText(
            expected_duration_text(self.settings.ollama_model, self.count_spin.value())
        )

    def _update_elapsed(self) -> None:
        minutes, seconds = divmod(int(time.monotonic() - self._started), 60)
        self.status.setText(
            f"Generálás folyamatban… eltelt idő: {minutes}:{seconds:02d}. "
            "Az alkalmazás dolgozik, nem fagyott le."
        )

    def _input_widgets(self) -> list[QWidget]:
        return [
            self.topic_edit,
            self.outline_edit,
            self.audience_edit,
            self.minutes_spin,
            self.purpose_combo,
            self.count_spin,
            self.images_check,
        ]

    def _set_inputs_enabled(self, enabled: bool) -> None:
        for widget in self._input_widgets():
            widget.setEnabled(enabled)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setEnabled(enabled)

    def _start(self) -> None:
        topic = self.topic_edit.text().strip()
        if not topic:
            self.status.setStyleSheet("color: #B42318;")
            self.status.setText("Adj meg egy témát.")
            self.topic_edit.setFocus()
            return

        self.status.setStyleSheet("")
        self._partial = None
        self.keep_button.setVisible(False)
        self._started = time.monotonic()
        self._update_elapsed()
        self._clock.start()
        self.progress.setVisible(True)
        self.generate_button.setEnabled(False)
        self._set_inputs_enabled(False)

        request = GenerationRequest(
            topic=topic,
            outline=self.outline_edit.toPlainText(),
            slide_count=self.count_spin.value(),
            language=self.settings.language,
            audience=self.audience_edit.text().strip(),
            lesson_minutes=self.minutes_spin.value(),
            purpose=str(self.purpose_combo.currentData() or "bemutato"),
        )
        self._worker = GenerationWorker(self.settings, request, self.images_check.isChecked())
        self._worker.succeeded.connect(self._on_success)
        self._worker.failed.connect(self._on_failure)
        self._worker.incomplete.connect(self._on_incomplete)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_success(self, deck: Deck, report: str) -> None:
        self._clock.stop()
        if self._worker is not None:
            self._worker.wait(2000)
        self.deck = deck
        self.report = report
        self.accept()

    def _on_worker_finished(self) -> None:
        # A törölt szálra hivatkozva a „Mégse” hibára futna egy sikertelen kör után.
        self._worker = None

    def _on_incomplete(self, message: str, partial: Deck | None) -> None:
        """Hiányos válasz: újrapróbálható, a kész diák pedig megtarthatók."""
        self._on_failure(message)
        self._partial = partial
        if partial is not None:
            self.keep_button.setText(f"Az elkészült {len(partial.slides)} dia megtartása")
            self.keep_button.setVisible(True)

    def _keep_partial(self) -> None:
        if self._partial is None:
            return
        self.deck = self._partial
        self.report = (
            f"Hiányos diasor: {len(self._partial.slides)} dia készült el, "
            "a többit kézzel vagy új generálással pótolhatod."
        )
        self.accept()

    def _on_failure(self, message: str) -> None:
        self._clock.stop()
        self.generate_button.setText("Újrapróbálás")
        self.progress.setVisible(False)
        self.status.setStyleSheet("color: #B42318;")
        self.status.setText(message)
        self.generate_button.setEnabled(True)
        self._set_inputs_enabled(True)

    def reject(self) -> None:  # noqa: D401 - Qt felülírás
        if self._worker and self._worker.isRunning():
            self.status.setText("Amíg fut a generálás, az ablak nem zárható be.")
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._worker and self._worker.isRunning():
            event.ignore()
            self.status.setText("Amíg fut a generálás, az ablak nem zárható be.")
            return
        super().closeEvent(event)


__all__ = ["GenerateDialog", "GenerationWorker", "PURPOSE_CHOICES"]
