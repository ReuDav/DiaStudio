"""Háttérszál a diaszintű Ollama-műveletekhez."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QWidget

from ..config import Settings
from ..errors import friendly_error
from ..llm import OllamaClient
from ..llm.generator import SlideAssistant, SlideEditRequest


class SlideAIWorker(QThread):
    succeeded = Signal(object, str)
    failed = Signal(str)

    def __init__(
        self,
        settings: Settings,
        request: SlideEditRequest,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.request = request

    def run(self) -> None:  # pragma: no cover - hálózat/LLM
        try:
            client = OllamaClient.from_settings(self.settings)
            slide = SlideAssistant(client).edit(self.request)
        except Exception as exc:  # a felületnek minden hibát meg kell jelenítenie
            self.failed.emit(friendly_error(exc))
            return
        self.succeeded.emit(slide, self.request.action)


__all__ = ["SlideAIWorker"]
