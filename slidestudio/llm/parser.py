"""LLM → Pydantic diasor konverzió, elrendezés-következtetéssel."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ..models import Deck, Layout, Slide
from .json_repair import JSONRepairError, loads_lenient


class DeckParseError(ValueError):
    """Az LLM válaszából nem lett érvényes diasor."""


def parse_deck(text_or_data: str | dict[str, Any] | list[Any]) -> Deck:
    if isinstance(text_or_data, str):
        try:
            payload = loads_lenient(text_or_data)
        except JSONRepairError as exc:
            raise DeckParseError(str(exc)) from exc
    else:
        payload = text_or_data

    payload = _unwrap(payload)

    try:
        deck = Deck.model_validate(payload)
    except ValidationError as exc:
        raise DeckParseError(_format_validation_error(exc)) from exc

    _infer_layouts(deck)
    return deck


def _unwrap(payload: Any) -> Any:
    """Gyakori burkolások kibontása ({"deck": {...}}, {"slides": ...})."""
    if isinstance(payload, list):
        return {"slides": payload}
    if not isinstance(payload, dict):
        return {"slides": [{"title": str(payload)}]}

    for key in ("deck", "presentation", "diasor", "dia_sor", "result", "data"):
        inner = payload.get(key)
        if isinstance(inner, dict) and any(k in inner for k in ("slides", "dia", "diak")):
            merged = dict(inner)
            for meta in ("title", "subtitle", "author"):
                if meta not in merged and payload.get(meta):
                    merged[meta] = payload[meta]
            return merged
        if isinstance(inner, list):
            return {"title": payload.get("title", ""), "slides": inner}
    return payload


def _infer_layouts(deck: Deck) -> None:
    """Hiányzó/„content” elrendezések finomítása a tartalom alapján."""
    total = len(deck.slides)
    for index, slide in enumerate(deck.slides):
        if slide.layout is Layout.TITLE:
            continue
        if index == 0 and not slide.bullets:
            slide.layout = Layout.TITLE
        elif index == total - 1 and _looks_like_closing(slide):
            slide.layout = Layout.CLOSING
        elif slide.layout is Layout.CONTENT and not slide.bullets:
            slide.layout = Layout.SECTION
        elif slide.layout is Layout.IMAGE_LEFT and not slide.image_query:
            slide.layout = Layout.CONTENT
        elif slide.layout is Layout.IMAGE_RIGHT and not slide.image_query:
            slide.layout = Layout.CONTENT


def _looks_like_closing(slide: Slide) -> bool:
    text = (slide.title + " " + " ".join(slide.bullets)).lower()
    return any(word in text for word in ("köszön", "koszon", "thank", "kérdés", "kerdes", "q&a"))


def ensure_slide_count(deck: Deck, count: int, outline_lines: list[str] | None = None) -> Deck:
    """Pontos diaszám: a felesleget levágja, a hiányt vázlatpontokból pótolja."""
    count = max(1, min(60, int(count)))
    slides = deck.slides[:count]

    pool = [line for line in (outline_lines or []) if line.strip()]
    while len(slides) < count:
        if pool:
            title = pool.pop(0)
            slides.append(Slide(title=title[:120], bullets=[], layout=Layout.CONTENT))
        else:
            slides.append(
                Slide(
                    title=f"Kiegészítő dia {len(slides) + 1}",
                    bullets=["Egészítsd ki saját tartalommal."],
                    layout=Layout.CONTENT,
                )
            )

    if slides and slides[0].layout is not Layout.TITLE and not slides[0].bullets:
        slides[0].layout = Layout.TITLE

    deck.slides = slides
    _infer_layouts(deck)
    return deck


def _format_validation_error(exc: ValidationError) -> str:
    messages = []
    for error in exc.errors()[:4]:
        location = ".".join(str(part) for part in error.get("loc", ())) or "gyökér"
        messages.append(f"{location}: {error.get('msg', 'érvénytelen érték')}")
    return "A modell válasza nem felelt meg a sémának – " + "; ".join(messages)


__all__ = ["DeckParseError", "parse_deck", "ensure_slide_count"]
