"""Exportvezérlő: ellenőrzés, fájlválasztás és exportálás a háttérben."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QWidget

from ...config import EXPORT_DIR
from ...errors import friendly_error
from ...exporters import (
    export_handout,
    export_html,
    export_package,
    export_pdf,
    export_pptx,
    export_quiz,
    question_count,
    quiz_filenames,
    safe_filename,
)
from ...images import ensure_placeholders
from ...models import Deck
from ...quality import check_deck
from ..export_check import ExportCheckDialog
from ..quiz_picker import QuizPickerDialog
from .base import Controller


class ExportWorker(QThread):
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
            self.failed.emit(friendly_error(exc))
            return
        self.succeeded.emit(results)


class ExportController(Controller):
    def __init__(
        self, window, *, make_check=ExportCheckDialog, make_picker=QuizPickerDialog
    ) -> None:
        super().__init__(window)
        self._make_check = make_check
        self._make_picker = make_picker
        self._export_worker: ExportWorker | None = None

    def busy(self) -> bool:
        return self._export_worker is not None and self._export_worker.isRunning()

    def run(self, kind: str) -> None:
        """Az Export lépés egyik gombja."""
        if kind in ("teacher", "student"):
            self.export_handout(teacher=kind == "teacher")
        elif kind in ("quiz-teacher", "quiz-student"):
            self.export_quiz(teacher=kind == "quiz-teacher")
        elif kind == "package":
            self.export_package()
        else:
            self.export_deck(kind)

    def show_issues(self) -> None:
        """A hiányosságok listája exportálás nélkül."""
        self.confirm_export("", only_look=True)
        self.window._update_steps()

    def confirm_export(self, action: str, *, only_look: bool = False) -> bool:
        """Export előtti ellenőrzés: figyelmeztet, de nem tiltja le az exportot."""
        issues = check_deck(self.window.deck)
        if not issues:
            return True
        dialog = self._make_check(issues, action=action, parent=self.window)
        dialog.jump_requested.connect(self.window._jump_to_slide)
        if only_look:
            dialog.export_button.hide()
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        fix = dialog.fix_requested
        dialog.deleteLater()
        if fix == "answers":
            self._fix_missing_answers()
            return False
        if fix == "time":
            self.window._focus_lesson_minutes()
            return False
        if not accepted and not only_look:
            self.window.status.setText(
                f"Export elhalasztva – {len(issues)} hiányosság a listán."
            )
        return accepted

    def _fix_missing_answers(self) -> None:
        """A válasz nélküli kérdések pótlása a kérdésbank-választóban."""
        picker = self._make_picker(self.window.deck, only_missing=True, parent=self.window)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_quiz_picker(picker.deck)
        self.window.status.setText("Válaszok pótolva – indítsd újra az exportot.")

    def export_deck(self, kind: str) -> None:
        if self.busy():
            return
        if not self.confirm_export("diasor"):
            return
        extensions = {"pptx": ".pptx", "html": ".html", "pdf": ".pdf"}
        filters = {
            "pptx": "PowerPoint bemutató (*.pptx)",
            "html": "HTML diasor (*.html)",
            "pdf": "PDF dokumentum (*.pdf)",
        }
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        default_path = EXPORT_DIR / safe_filename(self.window.deck.title, extensions[kind])
        chosen, _selected = QFileDialog.getSaveFileName(
            self.window, "Exportálás", str(default_path), filters[kind]
        )
        if not chosen:
            return

        self.window._set_busy("Exportálás…")
        self._start_export_worker(kind, chosen)

    def _on_export_success(self, results: list) -> None:
        paths = [str(result.path) for result in results]
        message = "Elkészült:\n" + "\n".join(paths)
        notes = [result.note for result in results if result.note]
        if notes:
            message += "\n\nMegjegyzés: " + " ".join(notes)
        QMessageBox.information(self.window, "Export kész", message)
        if len(paths) == 1:
            self.window.status.setText(f"Export kész – {Path(paths[0]).name}")
        else:
            self.window.status.setText(f"Kész: {len(paths)} fájl került a mappába.")

    def _on_export_failed(self, message: str) -> None:
        QMessageBox.warning(self.window, "Az exportálás nem sikerült", message)
        self.window.status.setText("Az export nem sikerült.")

    def _on_export_finished(self) -> None:
        self._export_worker = None
        self.window._set_idle()

    def _start_export_worker(self, kind: str, path: str) -> None:
        worker = ExportWorker(
            kind,
            self.window.deck.model_copy_deep(),
            self.window.theme,
            path,
            self.window,
        )
        worker.succeeded.connect(self._on_export_success)
        worker.failed.connect(self._on_export_failed)
        worker.finished.connect(self._on_export_finished)
        worker.finished.connect(worker.deleteLater)
        self._export_worker = worker
        worker.start()

    def export_handout(self, *, teacher: bool) -> None:
        if self.busy():
            return
        if not self.confirm_export(
            "tanári forgatókönyv" if teacher else "tanulói kivonat"
        ):
            return
        suffix = "tanari-jegyzet" if teacher else "tanulo-kivonat"
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stem = Path(safe_filename(self.window.deck.title, ".pdf")).stem
        chosen, _selected = QFileDialog.getSaveFileName(
            self.window,
            "Tanári forgatókönyv mentése" if teacher else "Tanulói kivonat mentése",
            str(EXPORT_DIR / f"{stem}-{suffix}.pdf"),
            "PDF (*.pdf);;Nyomtatható HTML (*.html)",
        )
        if not chosen:
            return
        self.window._set_busy("Tananyag exportálása…")
        self._start_export_worker("teacher" if teacher else "student", chosen)

    def export_quiz(self, *, teacher: bool) -> None:
        """Kérdésbank/dolgozat export a diánkénti kérdésekből és válaszokból."""
        if self.busy():
            return
        if not question_count(self.window.deck):
            QMessageBox.information(
                self.window,
                "Nincs kérdés",
                "Ebben a diasorban nincsenek ellenőrző kérdések.\n"
                "A 3. lépésben a „Jegyzet” fülön írhatsz, vagy AI-val is készíthetsz kérdéseket.",
            )
            return
        if not self.confirm_export("kérdésbank"):
            return
        picker = self._make_picker(self.window.deck, teacher=teacher, parent=self.window)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        self._apply_quiz_picker(picker.deck)
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        tanar_name, tanulo_name = quiz_filenames(self.window.deck)
        chosen, _selected = QFileDialog.getSaveFileName(
            self.window,
            "Kérdésbank mentése – tanári példány"
            if teacher
            else "Kérdésbank mentése – tanulói példány",
            str(EXPORT_DIR / f"{tanar_name if teacher else tanulo_name}.pdf"),
            "PDF (*.pdf);;Nyomtatható HTML (*.html)",
        )
        if not chosen:
            return
        self.window._set_busy("Kérdésbank exportálása…")
        self._start_export_worker("quiz-teacher" if teacher else "quiz-student", chosen)

    def _apply_quiz_picker(self, edited: Deck) -> None:
        """A kérdésbank-választóban szerkesztett kérdések átvétele a projektbe."""
        if len(edited.slides) != len(self.window.deck.slides):
            return
        changed = any(
            live.questions != new.questions
            or live.answers != new.answers
            or live.in_quiz != new.in_quiz
            for live, new in zip(self.window.deck.slides, edited.slides)
        )
        if not changed:
            return
        self.window._push_history(force=True)
        for live, new in zip(self.window.deck.slides, edited.slides):
            live.questions = list(new.questions)
            live.answers = list(new.answers)
            live.in_quiz = list(new.in_quiz)
        self.window._mark_dirty()
        slide = self.window._slide
        if slide is not None:
            self.window._loading = True
            self.window.questions_edit.setPlainText("\n".join(slide.questions))
            self.window.answers_edit.setPlainText("\n".join(slide.answers))
            self.window._loading = False
        self.window._refresh_preview()
        self.window._update_minutes_hint()
        self.window._update_history_buttons()

    def export_package(self) -> None:
        if self.busy():
            return
        if not self.confirm_export("tananyag-csomag"):
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        folder = QFileDialog.getExistingDirectory(
            self.window, "Melyik mappába mentsem?", str(EXPORT_DIR)
        )
        if not folder:
            return
        self.window._set_busy("Tananyag-csomag készítése…")
        self._start_export_worker("package", folder)


__all__ = ["ExportController", "ExportWorker"]
