"""Egy háttérben futó diaművelet céldiájának követése (Qt nélkül, tesztelhető).

Az AI-művelet percekig is futhat, közben a tanár másik diára léphet, átrendezheti
vagy törölheti a diákat, sőt másik projektet is nyithat. Az eredmény csak arra a
diára kerülhet, amelyikre a műveletet elindították.
"""

from __future__ import annotations

from .models import Deck, Slide

_TEXT_FIELDS = ("title", "bullets", "image_query")
_FIELDS_BY_ACTION: dict[str, tuple[str, ...]] = {
    "content": ("title", "bullets", "notes"),
    "notes": ("notes",),
    "questions": ("questions", "answers", "in_quiz"),
}


class SlideTarget:
    def __init__(self, deck: Deck, index: int, document: int = 0) -> None:
        self._slide = deck.slides[index]
        self._before = self._slide.model_dump(mode="json")
        self._document = document

    def find(self, deck: Deck, document: int = 0) -> int | None:
        """A céldia jelenlegi helye, vagy None, ha már nincs a diasorban."""
        if document != self._document:
            return None
        for index, slide in enumerate(deck.slides):
            if slide is self._slide:
                return index
        # Visszavonás után új objektumok vannak: csak az egyértelmű egyezés jó.
        matches = [
            index
            for index, slide in enumerate(deck.slides)
            if slide.model_dump(mode="json") == self._before
        ]
        return matches[0] if len(matches) == 1 else None

    def edited_since_start(self, slide: Slide, action: str) -> bool:
        """Átírta-e a tanár azt a részt, amelyet az eredmény lecserélne?"""
        now = slide.model_dump(mode="json")
        fields = _FIELDS_BY_ACTION.get(action, _TEXT_FIELDS)
        return any(now[name] != self._before[name] for name in fields)


__all__ = ["SlideTarget"]
