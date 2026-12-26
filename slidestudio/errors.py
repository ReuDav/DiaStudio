"""Hibák közérthető, magyar szövege megoldási javaslattal.

A felületre soha nem kerülhet nyers kivétel: a saját hibaosztályok üzenete már
magyar, minden mást itt fordítunk le, a technikai részlet pedig a naplóba megy.
"""

from __future__ import annotations

import errno
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import PROJECT_ROOT

LOG_PATH = PROJECT_ROOT / "logs" / "diastudio.log"
_log = logging.getLogger("diastudio")


class UserError(RuntimeError):
    """Olyan hiba, amelynek a szövege változtatás nélkül megmutatható."""


def setup_logging(path: Path = LOG_PATH) -> None:
    """Naplófájl a technikai részleteknek; ha nem írható, a program attól még fut."""
    if _log.handlers:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=512_000, backupCount=2, encoding="utf-8", delay=True
        )
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _log.addHandler(handler)
    _log.setLevel(logging.INFO)


def _known_messages() -> tuple[type[BaseException], ...]:
    """Azok a hibaosztályok, amelyek szövege eleve a felhasználónak készült."""
    # Itt töltjük be őket, mert maguk is használják ezt a modult.
    from .exporters.pdf_exporter import PdfExportError
    from .exporters.pptx_exporter import PptxExportError
    from .images.optimizer import ImageProcessingError
    from .images.providers import ProviderError
    from .llm.generator import SlideEditError
    from .llm.ollama_client import OllamaError
    from .project import ProjectError

    return (
        UserError,
        ImageProcessingError,
        OllamaError,
        PdfExportError,
        PptxExportError,
        ProjectError,
        ProviderError,
        SlideEditError,
    )


def _os_message(exc: OSError) -> str:
    name = Path(str(exc.filename)).name if exc.filename else ""
    target = f"A(z) „{name}” fájl" if name else "A fájl"
    if isinstance(exc, PermissionError):
        return (
            f"{target} nem írható vagy nem olvasható. Lehet, hogy éppen meg van nyitva "
            "egy másik programban (például a PowerPointban). Zárd be ott, vagy válassz "
            "másik nevet vagy mappát, és próbáld újra."
        )
    if isinstance(exc, FileNotFoundError):
        return (
            f"{target} vagy a mappája nem található. Lehet, hogy átnevezték, "
            "áthelyezték, vagy kihúzták a pendrive-ot. Válassz másik helyet."
        )
    if exc.errno == errno.ENOSPC:
        return "Betelt a lemez. Szabadíts fel helyet, vagy válassz másik meghajtót."
    return (
        f"{target} mentése vagy megnyitása nem sikerült. Próbáld újra, "
        "vagy válassz másik mappát."
    )


def friendly_error(exc: BaseException) -> str:
    """Megmutatható magyar hibaszöveg; a technikai részlet a naplóba kerül."""
    if isinstance(exc, _known_messages()):
        return str(exc)
    _log.error("Hiba", exc_info=(type(exc), exc, exc.__traceback__))
    if isinstance(exc, OSError):
        return _os_message(exc)
    return (
        "Váratlan hiba történt, a művelet nem fejeződött be. A diasorod megmaradt. "
        "Próbáld újra; ha megint előjön, mentsd el a projektet, és indítsd újra a "
        "programot."
    )


__all__ = ["LOG_PATH", "UserError", "friendly_error", "setup_logging"]
