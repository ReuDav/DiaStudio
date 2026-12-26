"""Beállítások ablak: API-kulcsok, képméretek, Ollama – külön a főképernyőtől."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import DEFAULT_MODEL, Settings
from ..llm.ollama_client import OllamaClient
from ..templates.themes import theme_choices
from .uithemes import ui_theme_choices


class _OllamaCheckWorker(QObject):
    """Kapcsolatpróba daemon szálon, hogy az ablak bezárása ne akadjon be.

    Nem QThread: a szál a hívó életciklusától függetlenül lefuthat, a jel pedig
    a fő szál eseményhurkába kerül. Így a párbeszéd vagy az ablak bármikor
    bezárható anélkül, hogy egy futó QThread megsemmisülne.
    """

    result = Signal(bool, str)

    def __init__(self, client: OllamaClient) -> None:
        super().__init__()
        self.client = client
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:  # pragma: no cover - hálózat
        ok, message = self.client.check()
        self.result.emit(ok, message)

    def isRunning(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Beállítások")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.resize(560, 680)
        self.setMinimumHeight(460)
        self._settings = settings.normalized()
        self._result: Settings | None = None
        self._worker: _OllamaCheckWorker | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(8)

        heading = QLabel("Beállítások")
        heading.setObjectName("H1")
        hint = QLabel("Ezeket általában elég egyszer beállítani.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(heading)
        root.addWidget(hint)
        root.addSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        form_root = QVBoxLayout(inner)
        form_root.setContentsMargins(0, 0, 8, 0)
        form_root.setSpacing(8)
        form_root.addWidget(self._ollama_group())
        form_root.addWidget(self._keys_group())
        form_root.addWidget(self._image_group())
        form_root.addWidget(self._look_group())
        form_root.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText("Mentés")
        save_button.setObjectName("Primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addSpacing(8)
        root.addWidget(buttons)

    # ---------- csoportok ----------

    def _ollama_group(self) -> QGroupBox:
        group = QGroupBox("AI (Ollama)")
        form = QFormLayout(group)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.url_edit = QLineEdit(self._settings.ollama_url)
        self.url_edit.setPlaceholderText("http://127.0.0.1:11434")
        self.model_edit = QLineEdit(self._settings.ollama_model)
        self.model_edit.setPlaceholderText(DEFAULT_MODEL)
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(10, 900)
        self.timeout_spin.setSuffix(" másodperc")
        self.timeout_spin.setValue(self._settings.ollama_timeout)
        self.timeout_spin.setToolTip(
            "Legalább ennyit vár a program. Több diánál magától tovább vár."
        )

        self.check_button = QPushButton("Kapcsolat ellenőrzése")
        self.check_button.setObjectName("Ghost")
        self.check_button.clicked.connect(self._check_ollama)
        self.check_status = QLabel("")
        self.check_status.setObjectName("Muted")
        self.check_status.setWordWrap(True)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.check_button)
        row.addWidget(self.check_status, 1)

        form.addRow("Az Ollama címe", self.url_edit)
        form.addRow("AI-modell", self.model_edit)
        form.addRow("Várakozás legalább", self.timeout_spin)
        form.addRow("", row)
        return group

    def _keys_group(self) -> QGroupBox:
        group = QGroupBox("Képszolgáltatások")
        form = QFormLayout(group)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.pexels_edit = self._secret_edit(self._settings.pexels_api_key, "Pexels API-kulcs")
        self.unsplash_edit = self._secret_edit(
            self._settings.unsplash_access_key, "Unsplash Access Key"
        )
        self.pixabay_edit = self._secret_edit(self._settings.pixabay_api_key, "Pixabay API-kulcs")

        hint = QLabel("Bármelyik kulcs elég; a sorrend Pexels → Unsplash → Pixabay.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)

        form.addRow("Pexels", self.pexels_edit)
        form.addRow("Unsplash", self.unsplash_edit)
        form.addRow("Pixabay", self.pixabay_edit)
        form.addRow("", hint)
        return group

    def _image_group(self) -> QGroupBox:
        group = QGroupBox("Képbeállítások")
        form = QFormLayout(group)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.width_spin = QSpinBox()
        self.width_spin.setRange(320, 3840)
        self.width_spin.setSingleStep(80)
        self.width_spin.setSuffix(" képpont")
        self.width_spin.setValue(self._settings.image_max_width)

        self.height_spin = QSpinBox()
        self.height_spin.setRange(180, 2160)
        self.height_spin.setSingleStep(80)
        self.height_spin.setSuffix(" képpont")
        self.height_spin.setValue(self._settings.image_max_height)

        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(40, 95)
        self.quality_slider.setValue(self._settings.image_quality)
        self.quality_label = QLabel(f"{self._settings.image_quality}")
        self.quality_label.setObjectName("Muted")
        self.quality_slider.valueChanged.connect(
            lambda value: self.quality_label.setText(str(value))
        )
        quality_row = QHBoxLayout()
        quality_row.setSpacing(8)
        quality_row.addWidget(self.quality_slider, 1)
        quality_row.addWidget(self.quality_label)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["webp", "jpeg", "png"])
        self.format_combo.setCurrentText(self._settings.image_format)

        form.addRow("Legnagyobb szélesség", self.width_spin)
        form.addRow("Legnagyobb magasság", self.height_spin)
        form.addRow("Minőség", quality_row)
        form.addRow("Formátum", self.format_combo)
        return group

    def _look_group(self) -> QGroupBox:
        group = QGroupBox("Megjelenés")
        form = QFormLayout(group)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.theme_combo = QComboBox()
        for key, name in theme_choices():
            self.theme_combo.addItem(name, key)
        index = self.theme_combo.findData(self._settings.theme)
        self.theme_combo.setCurrentIndex(max(0, index))

        self.language_combo = QComboBox()
        self.language_combo.addItem("Magyar", "hu")
        self.language_combo.addItem("English", "en")
        lang_index = self.language_combo.findData(self._settings.language)
        self.language_combo.setCurrentIndex(max(0, lang_index))

        self.ui_theme_combo = QComboBox()
        for key, name in ui_theme_choices():
            self.ui_theme_combo.addItem(name, key)
        ui_index = self.ui_theme_combo.findData(self._settings.ui_theme)
        self.ui_theme_combo.setCurrentIndex(max(0, ui_index))

        self.remove_metadata = QCheckBox("Rejtett adatok (például hely) törlése a képekből")
        self.remove_metadata.setChecked(True)
        self.remove_metadata.setEnabled(False)
        self.remove_metadata.setToolTip("Ezt a program mindig elvégzi.")

        form.addRow("A diák színvilága", self.theme_combo)
        form.addRow("A program színei", self.ui_theme_combo)
        form.addRow("A diák nyelve", self.language_combo)
        form.addRow("", self.remove_metadata)
        return group

    # ---------- műveletek ----------

    @staticmethod
    def _secret_edit(value: str, placeholder: str) -> QLineEdit:
        edit = QLineEdit(value)
        edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.setPlaceholderText(placeholder)
        return edit

    def _check_ollama(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.check_button.setEnabled(False)
        self.check_status.setObjectName("Muted")
        self.check_status.setStyleSheet("")
        self.check_status.setText("Ellenőrzés…")
        client = OllamaClient(
            self.url_edit.text().strip(),
            self.model_edit.text().strip(),
            self.timeout_spin.value(),
        )
        self._worker = _OllamaCheckWorker(client)
        self._worker.result.connect(self._on_check_finished)
        self._worker.start()

    def _on_check_finished(self, ok: bool, message: str) -> None:
        self.check_button.setEnabled(True)
        self.check_status.setText(message)
        self.check_status.setStyleSheet("" if ok else "color: #B42318;")

    def values(self) -> Settings:
        return Settings(
            ollama_url=self.url_edit.text().strip(),
            ollama_model=self.model_edit.text().strip(),
            ollama_timeout=self.timeout_spin.value(),
            pexels_api_key=self.pexels_edit.text().strip(),
            unsplash_access_key=self.unsplash_edit.text().strip(),
            pixabay_api_key=self.pixabay_edit.text().strip(),
            unsplash_hourly_limit=self._settings.unsplash_hourly_limit,
            image_provider_order=self._settings.image_provider_order,
            image_max_width=self.width_spin.value(),
            image_max_height=self.height_spin.value(),
            image_quality=self.quality_slider.value(),
            image_format=self.format_combo.currentText(),
            theme=self.theme_combo.currentData(),
            ui_theme=self.ui_theme_combo.currentData(),
            language=self.language_combo.currentData(),
        ).normalized()

    def accept(self) -> None:  # noqa: D401 - Qt felülírás
        self._result = self.values()
        super().accept()

    @property
    def result_settings(self) -> Settings | None:
        return self._result


__all__ = ["SettingsDialog"]
