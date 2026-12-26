"""A főablak vezérlőinek közös alapja."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

if TYPE_CHECKING:  # pragma: no cover
    from ..main_window import MainWindow


class Controller(QObject):
    """Egy feladatkör a főablak mellett.

    A diasor és a mezők a főablaknál maradnak (`self.window`), a vezérlő csak a
    saját háttérszálait tartja. QObject, mert a szálak jelzéseinek a fő szálon
    kell megérkezniük.
    """

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.window = window


__all__ = ["Controller"]
