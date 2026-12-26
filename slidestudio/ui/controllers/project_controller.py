"""Projektvezérlő: új, megnyitott és legutóbbi projektek."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from ...config import PROJECTS_DIR
from ...errors import friendly_error
from ...models import Deck, Layout, Slide
from ...project import ProjectError, load_project
from ...templates.themes import THEMES, get_theme
from ..recent_projects import RecentProjectsDialog
from ..uithemes import UI_THEMES
from ..steps import STEP_EDIT, STEP_TOPIC
from .base import Controller


def starter_deck() -> Deck:
    """Az üres kezdő diasor."""
    return Deck(
        title="Új diasor",
        subtitle="",
        author="",
        slides=[Slide(title="Új diasor", bullets=[], layout=Layout.TITLE)],
    )


class ProjectController(Controller):
    def open_dialog(self) -> None:
        if not self.window.saving.confirm_discard():
            return
        chosen, _filter = QFileDialog.getOpenFileName(
            self.window,
            "Projekt megnyitása",
            str(PROJECTS_DIR),
            "DiaStudio projekt (*.diastudio.json *.json)",
        )
        if not chosen:
            return
        self.load_path(chosen)

    def open_recent(self) -> None:
        """Gyors váltás a korábbi projektek között, tantárgy/évfolyam szűréssel."""
        if not self.window.saving.confirm_discard():
            return
        dialog = RecentProjectsDialog(PROJECTS_DIR, self.window._project_path, self.window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = dialog.selected_path()
        if chosen is not None:
            self.load_path(chosen)

    def load_path(self, chosen: str | Path) -> bool:
        """Egy konkrét projektfájl betöltése és a felület frissítése."""
        try:
            loaded = load_project(chosen)
        except ProjectError as exc:
            QMessageBox.warning(
                self.window, "A projektet nem tudtam megnyitni", friendly_error(exc)
            )
            return False

        self.window.deck = loaded.deck
        self.window.generation.cancel()
        self.window._document_id += 1
        self.window._project_path = Path(chosen)
        self.window.history.clear()
        self.window._dirty = False
        self.window._last_snapshot = 0.0

        meta = loaded.meta
        if meta.get("theme") in THEMES:
            self.window.settings.theme = str(meta["theme"])
            self.window.theme = get_theme(self.window.settings.theme)
            self.window.preview.set_theme(self.window.theme)
        if meta.get("ui_theme") in UI_THEMES:
            self.window.settings.ui_theme = str(meta["ui_theme"])
            self.window._apply_ui_palette(self.window.settings.ui_theme)
        if isinstance(meta.get("language"), str) and meta["language"]:
            self.window.settings.language = str(meta["language"])
        self.window._save_settings_quietly()

        self.window._refresh_all(0)
        self.window.go_to_step(STEP_EDIT)
        self.window._update_history_buttons()
        self.window._update_window_title()
        message = f"Projekt megnyitva: {Path(chosen).name}"
        if loaded.warnings:
            message += " " + loaded.warnings[0]
        self.window.status.setText(message)
        return True

    def new_project(self) -> None:
        if not self.window.saving.confirm_discard():
            return
        self.window.deck = starter_deck()
        self.window._started_blank = False
        self.window.generation.cancel()
        self.window._document_id += 1
        self.window._project_path = None
        self.window._dirty = False
        self.window._last_snapshot = 0.0
        self.window.history.clear()
        self.window.saving.clear_autosave()
        self.window._refresh_all(0)
        self.window._update_history_buttons()
        self.window._update_window_title()
        self.window.go_to_step(STEP_TOPIC)
        self.window._focus_topic()
        self.window.status.setText("Új, üres diasor.")


__all__ = ["ProjectController", "starter_deck"]
