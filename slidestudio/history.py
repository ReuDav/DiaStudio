"""Visszavonás/újra verem a diasorhoz – Qt-tól független, tesztelhető."""

from __future__ import annotations

from typing import Any

from .models import Deck


class DeckHistory:
    """Diasor-pillanatképek verme (JSON-dictként, hogy a memória kicsi maradjon)."""

    def __init__(self, limit: int = 100) -> None:
        self.limit = max(2, int(limit))
        self._undo: list[dict[str, Any]] = []
        self._redo: list[dict[str, Any]] = []

    # ---------- állapot ----------

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def depth(self) -> int:
        return len(self._undo)

    # ---------- műveletek ----------

    def push(self, deck: Deck) -> None:
        self.push_snapshot(deck.model_dump(mode="json"))

    def push_snapshot(self, snapshot: dict[str, Any]) -> None:
        self._undo.append(snapshot)
        if len(self._undo) > self.limit:
            del self._undo[: len(self._undo) - self.limit]
        self._redo.clear()

    def undo(self, deck: Deck) -> dict[str, Any] | None:
        if not self._undo:
            return None
        self._redo.append(deck.model_dump(mode="json"))
        return self._undo.pop()

    def redo(self, deck: Deck) -> dict[str, Any] | None:
        if not self._redo:
            return None
        self._undo.append(deck.model_dump(mode="json"))
        return self._redo.pop()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()


__all__ = ["DeckHistory"]
