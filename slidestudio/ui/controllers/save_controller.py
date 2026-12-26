"""Mentésvezérlő: kézi mentés, automatikus mentés és visszaállítás."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from ...config import PROJECTS_DIR, Settings
from ...errors import friendly_error
from ...models import Deck
from ...project import (
    ProjectError,
    default_project_path,
    load_project,
    project_fingerprint,
    save_project,
    with_project_suffix,
)
from ..steps import STEP_EDIT
from .base import Controller

AUTOSAVE_PATH = PROJECTS_DIR / "autosave.diastudio.json"


class AutosaveWorker(QThread):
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
            self.failed.emit(friendly_error(exc))
            return
        self.saved.emit(self.fingerprint)


class SaveController(Controller):
    def __init__(self, window) -> None:
        super().__init__(window)
        self._autosave_worker: AutosaveWorker | None = None
        # Az utoljára lemezre írt tartalom ujjlenyomata – változatlanul nem mentünk újra.
        self._autosave_fingerprint = ""

    def save(self, save_as: bool = False) -> bool:
        path = self.window._project_path
        if save_as or path is None:
            default = default_project_path(self.window.deck)
            chosen, _filter = QFileDialog.getSaveFileName(
                self.window,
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
            saved = save_project(self.window.deck, self.window.settings, path)
        except (OSError, ProjectError) as exc:
            QMessageBox.warning(
                self.window, "A projektet nem tudtam menteni", friendly_error(exc)
            )
            return False
        self.window._project_path = saved
        self.window._dirty = False
        self.clear_autosave()
        self.window._update_window_title()
        self.window.status.setText(f"Projekt mentve: {saved.name}")
        return True

    def _confirm_replace(self, path: Path) -> bool:
        answer = QMessageBox.question(
            self.window,
            "Létező projekt",
            f"Már van ilyen nevű projekt: {path.name}\nFelülírjam?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def confirm_discard(self) -> bool:
        if not self.window._dirty:
            return True
        answer = QMessageBox.question(
            self.window,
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
            return self.save()
        return True

    def autosave(self) -> None:
        if not self.window._dirty or not self.window._has_content():
            return
        if self._autosave_worker is not None and self._autosave_worker.isRunning():
            return
        fingerprint = project_fingerprint(self.window.deck, self.window.settings)
        if fingerprint == self._autosave_fingerprint:
            # Semmi nem változott a legutóbbi mentés óta: nincs mit újraírni.
            return
        worker = AutosaveWorker(
            self.window.deck.model_copy_deep(),
            self.window.settings.normalized(),
            AUTOSAVE_PATH,
            fingerprint,
            self.window,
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
        self.window.status.setText(f"Az automatikus mentés nem sikerült: {message}")

    def _on_autosave_finished(self) -> None:
        if self.sender() is self._autosave_worker:
            self._autosave_worker = None

    def wait_for_autosave(self) -> None:
        worker = self._autosave_worker
        if worker is not None and worker.isRunning():
            worker.wait(5000)

    def clear_autosave(self) -> None:
        self.wait_for_autosave()
        try:
            if AUTOSAVE_PATH.is_file():
                AUTOSAVE_PATH.unlink()
        except OSError:
            pass
        self._autosave_fingerprint = ""

    def maybe_restore_autosave(self) -> None:
        if self.window._dirty or self.window._project_path is not None:
            return
        if not AUTOSAVE_PATH.is_file():
            return
        answer = QMessageBox.question(
            self.window,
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
            self.window.status.setText(f"A félbehagyott munkát nem tudtam megnyitni. {friendly_error(exc)}")
            return
        self.window.deck = loaded.deck
        self.window.generation.cancel()
        self.window._document_id += 1
        self.window.history.clear()
        self.window._dirty = True
        self.window._last_snapshot = 0.0
        self._autosave_fingerprint = project_fingerprint(self.window.deck, self.window.settings)
        self.window._refresh_all(0)
        self.window.go_to_step(STEP_EDIT)
        self.window._update_window_title()
        self.window.status.setText("A korábbi, nem mentett munka visszaállítva.")


__all__ = ["AUTOSAVE_PATH", "AutosaveWorker", "SaveController"]
