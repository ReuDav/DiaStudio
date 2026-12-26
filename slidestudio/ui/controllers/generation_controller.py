"""Generálásvezérlő: vázlat, összes dia egymás után, egy dia vagy csak a pontjai.

Egyszerre egy kérés fut, háttérszálon. Az „összes dia” is diánkénti kérések sora:
minden kör a diasor pillanatnyi állapotából indul, ezért közben szabadon lehet
szerkeszteni, átrendezni vagy törölni.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ...errors import friendly_error
from ...llm import OllamaClient
from ...llm.ollama_client import OllamaCancelled, OllamaUnavailableError
from ...llm.stepwise import DEFAULT_TITLES, SlideDraft, StepwiseGenerator, readable_tail
from ...models import FAILED, PLANNED, Deck, Slide
from ...slide_target import SlideTarget
from ..steps import STEP_EDIT, STEP_OUTLINE
from .base import Controller


class GenerationJob(QObject):
    """Egy AI-kérés daemon szálon, hogy a program bármikor bezárható legyen."""

    progress = Signal(str)
    succeeded = Signal(object)
    # (üzenet, végzetes): végzetes hibánál a többi kérést sem érdemes elindítani.
    failed = Signal(str, bool)

    def __init__(self, work: Callable[..., Any]) -> None:
        super().__init__()
        self._work = work
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self.run, daemon=True).start()

    def cancel(self) -> None:
        self._stop.set()

    def run(self) -> None:
        try:
            result = self._work(
                on_text=lambda text: self.progress.emit(readable_tail(text)),
                should_stop=self._stop.is_set,
            )
        except OllamaCancelled:
            return
        except Exception as exc:  # a felületnek minden hibát meg kell jelenítenie
            if not self._stop.is_set():
                self.failed.emit(
                    friendly_error(exc), isinstance(exc, OllamaUnavailableError)
                )
            return
        if not self._stop.is_set():
            self.succeeded.emit(result)


class GenerationController(Controller):
    def __init__(self, window, *, make_generator=None, make_job=GenerationJob) -> None:
        super().__init__(window)
        self._make_generator = make_generator or (
            lambda settings: StepwiseGenerator(
                OllamaClient.from_settings(settings), settings.language
            )
        )
        self._make_job = make_job
        self._job: GenerationJob | None = None
        self._target: SlideTarget | None = None
        self._current: Slide | None = None
        self._title = ""
        # „Összes dia”: hány dia volt hátra az induláskor, és mennyi lett kész.
        self._batch = False
        self._total = self._ready = 0
        self._batch_start = 0.0
        self._tried: list[Slide] = []

    # ------------------------------------------------------------ indítás

    def busy(self) -> bool:
        return self._job is not None

    def is_running_on(self, slide: Slide) -> bool:
        return self._job is not None and slide is self._current

    def make_outline(self) -> None:
        window = self.window
        if window.ai_busy():
            return
        if not window.topic_page.topic_edit.text().strip():
            window.status.setText("Először írd be a témát.")
            window._focus_topic()
            return
        if any(slide.has_text for slide in window.deck.slides) and not self._ask(
            "Új vázlat készítése",
            "Az új vázlat lecseréli a mostani diákat. (A Visszavonás gomb visszahozza "
            "őket.)\nKészítsem el?",
        ):
            return
        deck = window.deck.model_copy_deep()
        count = window.topic_page.count_spin.value()
        document = window._document_id
        generator = self._make_generator(window.settings)
        self._title = "Készül a vázlat"
        self._start(
            lambda **stream: generator.outline(deck, count, **stream),
            lambda slides: self._on_outline(slides, document),
        )

    def generate_all(self) -> None:
        """Minden hiányzó vagy hibás dia elkészítése, sorban."""
        if self.window.ai_busy():
            return
        missing = [slide for slide in self.window.deck.slides if slide.state]
        if not missing:
            self.window.status.setText(
                "Minden dia kész. Egy diát a 3. lépésben tudsz újra elkészíteni."
            )
            return
        for slide in missing:
            slide.state = PLANNED
        self._batch, self._total, self._ready = True, len(missing), 0
        self._tried = []
        self._batch_start = time.monotonic()
        self._next_in_batch()

    def regenerate(self, index: int) -> None:
        slide = self.window.deck.slide(index)
        if slide is None or self.window.ai_busy():
            return
        if slide.hand_edited and not self._ask(
            "Kézzel szerkesztett dia",
            f"A(z) {index + 1}. dia szövegét te írtad vagy javítottad.\n"
            "Lecseréljem az AI új változatára?",
        ):
            return
        self._start_slide(index)

    def regenerate_bullets(self, index: int) -> None:
        slide = self.window.deck.slide(index)
        if slide is None or self.window.ai_busy():
            return
        if slide.bullets and slide.hand_edited and not self._ask(
            "Kézzel szerkesztett dia",
            "Ezt a diát kézzel is szerkesztetted.\n"
            "Lecseréljem a vázlatpontokat? A cím és a jegyzet megmarad.",
        ):
            return
        deck, generator = self._prepare(index)
        self._title = f"Új vázlatpontok a(z) {index + 1}. diára"
        self._start(
            lambda **stream: generator.bullets(deck, index, **stream), self._on_bullets
        )

    def insert_after(self, index: int) -> None:
        """Új dia AI-val, a szomszédos diákhoz illesztve."""
        if self.window.ai_busy():
            return
        wish, accepted = QInputDialog.getText(
            self.window,
            "Új dia AI-val",
            "Miről szóljon az új dia?\n(Üresen hagyva az AI választ a szomszédos diákhoz.)",
        )
        if not accepted:
            return
        self.window._add_slide(index, focus=wish.strip())
        self._start_slide(self.window._index)

    def cancel(self) -> None:
        """Azonnal megáll; a már kész diák megmaradnak, a többi a vázlatban vár."""
        if self._job is None:
            return
        self._job.cancel()
        ready, total, batch = self._ready, self._total, self._batch
        self._finish()
        self.window.status.setText(
            f"Megszakítva: {ready}/{total} dia kész. Bármikor folytathatod."
            if batch
            else "Megszakítva."
        )

    # ------------------------------------------------------------ futás

    def _ask(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(
            self.window,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _prepare(self, index: int) -> tuple[Deck, StepwiseGenerator]:
        window = self.window
        self._current = window.deck.slides[index]
        self._target = SlideTarget(window.deck, index, window._document_id)
        return window.deck.model_copy_deep(), self._make_generator(window.settings)

    def _start_slide(self, index: int) -> None:
        deck, generator = self._prepare(index)
        self._title = f"Készül a(z) {index + 1}. dia: {self._current.title}"
        self._start(lambda **stream: generator.slide(deck, index, **stream), self._on_slide)

    def _start(self, work: Callable[..., Any], on_success: Callable[[Any], None]) -> None:
        job = self._make_job(work)
        # A megszakított kérés késői jelzései már senkit sem érdekelnek.
        job.progress.connect(lambda text, j=job: j is self._job and self._show(text))
        job.succeeded.connect(lambda result, j=job: j is self._job and on_success(result))
        job.failed.connect(
            lambda text, fatal, j=job: j is self._job and self._on_failed(text, fatal)
        )
        self._job = job
        self.window.set_generating(True)
        self._show("")
        job.start()

    def _show(self, tail: str) -> None:
        text = ""
        if self._batch:
            text = f"{self._ready}/{self._total} dia kész{self._time_left()} · "
        text += self._title
        self.window.show_generation(
            f"{text} – {tail}"
            if tail
            else f"{text}… Az első szavakra 1–2 percet is várhatsz.",
            (self._ready, self._total) if self._batch else (0, 0),
        )

    def _time_left(self) -> str:
        """Becslés az eddig elkészült diák tempójából, ezen a gépen."""
        if not self._ready:
            return ""
        pace = (time.monotonic() - self._batch_start) / self._ready
        minutes = max(1, round(pace * (self._total - self._ready) / 60))
        return f", még kb. {minutes} perc"

    def _next_in_batch(self) -> None:
        for index, slide in enumerate(self.window.deck.slides):
            if slide.state == PLANNED and not any(slide is done for done in self._tried):
                self._tried.append(slide)
                self._start_slide(index)
                return
        failed = sum(slide.state == FAILED for slide in self.window.deck.slides)
        ready, total = self._ready, self._total
        self._finish()
        if failed:
            self.window.status.setText(
                f"{ready}/{total} dia kész. {failed} dia nem sikerült: pirossal "
                "jelöltem, és újra megpróbálhatod."
            )
            return
        if self.window._step_index == STEP_OUTLINE:
            self.window.go_to_step(STEP_EDIT)
        self.window.status.setText(
            f"Mind a(z) {total} dia elkészült. Olvasd át, és ellenőrizd a tényeket!"
        )

    def _finish(self) -> None:
        self._job = None
        self._target = self._current = None
        self._batch = False
        self._tried = []
        self.window.set_generating(False)

    # ------------------------------------------------------------ eredmény

    def _on_outline(self, slides: list[Slide], document: int) -> None:
        window = self.window
        self._finish()
        if document != window._document_id:
            return
        window._push_history(force=True)
        # Az első dia címe a téma; az AI címe csak akkor kell, ha a tanáré üres.
        slides[0].title = window.deck.title
        window.deck.slides = slides
        window._mark_dirty()
        window._refresh_all(0)
        window._update_history_buttons()
        window.go_to_step(STEP_OUTLINE)
        window.status.setText("Kész a vázlat. Írd át, ami nem tetszik, majd jöhetnek a diák.")

    def _live_index(self) -> int | None:
        window = self.window
        return self._target.find(window.deck, window._document_id) if self._target else None

    def _on_slide(self, draft: SlideDraft) -> None:
        index = self._live_index()
        slide = self.window.deck.slide(index) if index is not None else None
        if slide is None:
            self._end_single("Az új tartalom elkészült, de a dia már nincs a diasorban.")
            return
        if self._target.edited_since_start(slide, "content") and slide.has_text:
            # Futás közben a tanár írt a diára: a sorozatot nem állítjuk meg kérdéssel.
            if self._batch or not self.window.ai._confirm_ai_overwrite(index):
                slide.state = ""
                self._ready += 1
                self._applied(index)
                self._end_single("A kézi módosításod maradt.")
                return
        self.window._push_history(force=True)
        if slide.title.strip() in DEFAULT_TITLES:
            slide.title = draft.title
            slide.layout = draft.layout or slide.layout
        slide.bullets = draft.bullets
        slide.notes = draft.notes
        if draft.image_query and not slide.image_path:
            slide.image_query = draft.image_query
        slide.state = ""
        slide.ai_digest = slide.content_digest()
        self._ready += 1
        self._applied(index)
        self._end_single(f"A(z) {index + 1}. dia elkészült.")

    def _on_bullets(self, bullets: list[str]) -> None:
        index = self._live_index()
        slide = self.window.deck.slide(index) if index is not None else None
        if slide is None:
            self._end_single("A pontok elkészültek, de a dia már nincs a diasorban.")
            return
        if self._target.edited_since_start(
            slide, "content"
        ) and not self.window.ai._confirm_ai_overwrite(index):
            self._end_single("A kézi módosításod maradt.")
            return
        self.window._push_history(force=True)
        # Ha a cím vagy a jegyzet kézi, a dia ezután is kézinek számít.
        by_ai = not slide.hand_edited
        slide.bullets = bullets
        slide.state = ""
        if by_ai:
            slide.ai_digest = slide.content_digest()
        self._applied(index)
        self._end_single(f"Új vázlatpontok a(z) {index + 1}. dián.")

    def _applied(self, index: int) -> None:
        window = self.window
        window._mark_dirty()
        window._update_filmstrip_item(index)
        window.outline_page.update_row(index, window.deck.slides[index])
        if index == window._index:
            window._load_slide(index)
        window._update_minutes_hint()
        window._update_history_buttons()

    def _end_single(self, message: str) -> None:
        if self._batch:
            self._next_in_batch()
            return
        self._finish()
        self.window.status.setText(message)

    def _on_failed(self, message: str, fatal: bool) -> None:
        index = self._live_index()
        slide = self.window.deck.slide(index) if index is not None else None
        # Végzetes hibánál nem a dia a hibás: marad „hátravan”, nem jelöljük pirossal.
        if slide is not None and slide.state and not fatal:
            slide.state = FAILED
            self._applied(index)
        if self._batch and not fatal:
            self._next_in_batch()
            return
        ready, total, batch = self._ready, self._total, self._batch
        self._finish()
        QMessageBox.warning(self.window, "Az AI nem tudta elkészíteni", message)
        self.window.status.setText(
            f"{ready}/{total} dia kész, a többi a vázlatban vár." if batch else ""
        )


__all__ = ["GenerationController", "GenerationJob"]
