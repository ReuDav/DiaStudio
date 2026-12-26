"""AI-vezérlő: egy dia átalakítása és az Ollama állapota."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ...llm import OllamaClient, SlideEditRequest
from ...slide_target import SlideTarget
from ..settings_dialog import _OllamaCheckWorker
from ..slide_ai import SlideAIWorker
from .base import Controller

AI_ACTIONS: list[tuple[str, str]] = [
    ("shorten", "Tömörítés"),
    ("expand", "Bővítés"),
    ("rephrase", "Átfogalmazás"),
    ("notes", "Előadói jegyzet"),
    ("questions", "Ellenőrző kérdések"),
]


class AIController(Controller):
    def __init__(self, window, *, make_worker=SlideAIWorker) -> None:
        super().__init__(window)
        self._make_worker = make_worker
        self._ai_worker: SlideAIWorker | None = None
        # Melyik diára indult az AI-művelet (közben a tanár máshová léphet).
        self._ai_target: SlideTarget | None = None
        self._ollama_worker: _OllamaCheckWorker | None = None

    def busy(self) -> bool:
        return self._ai_worker is not None and self._ai_worker.isRunning()

    def start_slide_ai(self, action: str) -> None:
        if self.window.ai_busy():
            return
        slide = self.window._slide
        if slide is None:
            return
        request = SlideEditRequest(
            action=action,
            slide=slide.model_dump(mode="json"),
            deck_title=self.window.deck.title,
            index=self.window._index,
            total=len(self.window.deck.slides),
            language=self.window.settings.language,
        )
        label = dict(AI_ACTIONS).get(action, action)
        self.window.set_ai_buttons_enabled(False)
        self.window._set_busy(f"AI: {label} – dolgozom rajta…")

        self._ai_target = SlideTarget(self.window.deck, self.window._index, self.window._document_id)
        worker = self._make_worker(self.window.settings, request, self.window)
        worker.succeeded.connect(self._on_ai_success)
        worker.failed.connect(self._on_ai_failed)
        worker.finished.connect(self._on_ai_finished)
        worker.finished.connect(worker.deleteLater)
        self._ai_worker = worker
        worker.start()

    def _on_ai_success(self, result, action: str) -> None:
        target = self._ai_target
        index = target.find(self.window.deck, self.window._document_id) if target else None
        if target is None or index is None:
            self.window.status.setText(
                "Az AI-művelet elkészült, de a dia már nincs a diasorban, "
                "ezért nem írtam felül semmit."
            )
            return
        slide = self.window.deck.slides[index]
        if target.edited_since_start(slide, action) and not self._confirm_ai_overwrite(
            index
        ):
            self.window.status.setText("A kézi módosításod maradt, az AI-változatot elvetettem.")
            return
        self.window._push_history(force=True)
        by_ai = not slide.hand_edited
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
        slide.state = "" if slide.has_text else slide.state
        if by_ai:
            slide.ai_digest = slide.content_digest()
        self.window._mark_dirty()
        if index == self.window._index:
            self.window._load_slide(index)
        self.window._update_filmstrip_item(index)
        self.window._update_minutes_hint()
        self.window._update_history_buttons()
        label = dict(AI_ACTIONS).get(action, action)
        self.window.status.setText(f"AI: {label} kész – {index + 1}. dia.")

    def _confirm_ai_overwrite(self, index: int) -> bool:
        answer = QMessageBox.question(
            self.window,
            "A diát közben szerkesztetted",
            f"Amíg az AI dolgozott, kézzel módosítottad a(z) {index + 1}. diát.\n"
            "Lecseréljem a módosításodat az AI változatára?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _on_ai_failed(self, message: str) -> None:
        QMessageBox.warning(self.window, "AI-művelet sikertelen", message)
        self.window.status.setText("Az AI-művelet nem sikerült.")

    def _on_ai_finished(self) -> None:
        self._ai_worker = None
        self._ai_target = None
        self.window.set_ai_buttons_enabled(True)
        self.window._set_idle()

    def check_ollama(self) -> None:
        if self._ollama_worker is not None and self._ollama_worker.isRunning():
            return
        self.window._set_status_dot(
            "#C79A2E", "Megnézem, elérhető-e az AI…"
        )
        client = OllamaClient.from_settings(self.window.settings)
        worker = _OllamaCheckWorker(client)
        worker.result.connect(self._on_ollama_result)
        self._ollama_worker = worker
        worker.start()

    def _on_ollama_result(self, ok: bool, message: str) -> None:
        self.window.set_ai_state(ok, message)
        self._ollama_worker = None


__all__ = ["AI_ACTIONS", "AIController"]
