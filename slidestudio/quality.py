"""Export előtti ellenőrzés: hiányosságok gyűjtése a diasorról.

A lista szándékosan figyelmeztetés: nem tiltja le az exportot, csak segít
észrevenni a hiányokat a nyomtatás/mentés előtt. A szabályok a meglévő
adatokra épülnek (nincs új mező), így a projektformátum változatlan.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .exporters.common import slide_minutes
from .models import Deck, Layout, Slide

# Ezek a diák csak a diasor keretét adják (cím, zárás, fejezet-elválasztó),
# ezért nem számítanak „üresnek”, ha nincs rajtuk tartalom.
_FRAME_LAYOUTS = frozenset({Layout.TITLE, Layout.CLOSING, Layout.SECTION})
_CONTENT_LAYOUTS = frozenset({Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT})


@dataclass(frozen=True)
class Issue:
    """Egy hiányosság; ``slide_index`` -1, ha az egész diasorra vonatkozik."""

    key: str
    slide_index: int
    message: str


def _has_content(slide: Slide) -> bool:
    return bool(slide.bullets or slide.questions) or bool(slide.notes.strip())


def missing_answer_indexes(slide: Slide) -> list[int]:
    """Azok a kérdéssorszámok (0-tól), amelyekhez nincs kitöltött válasz."""
    return [
        index
        for index, _question in enumerate(slide.questions)
        if index >= len(slide.answers) or not slide.answers[index].strip()
    ]


def plan_summary(deck: Deck) -> tuple[str, bool]:
    """Az időkeret-terv rövid felirata, és hogy túllépi-e az órakeretet.

    A főablak élő összesítése és az export előtti ``over_time`` ugyanabból a
    ``slide_minutes`` számításból dolgozik, így a kettő nem csúszhat el.
    """
    planned = sum(slide_minutes(deck))
    total = deck.lesson_minutes
    if planned > total:
        return f"Terv: {planned} / {total} perc – {planned - total} perccel több", True
    return f"Terv: {planned} / {total} perc", False


def check_deck(deck: Deck) -> list[Issue]:
    """A diasor hiányosságai, diaszám szerinti sorrendben (az időkeret a végén)."""
    issues: list[Issue] = []
    for index, slide in enumerate(deck.slides):
        if slide.layout not in _FRAME_LAYOUTS and not _has_content(slide):
            issues.append(
                Issue(
                    "empty",
                    index,
                    "A dia üres – nincs vázlatpont, jegyzet vagy kérdés.",
                )
            )
        if (
            slide.layout in _CONTENT_LAYOUTS
            and not (slide.image_path and Path(slide.image_path).is_file())
        ):
            issues.append(
                Issue(
                    "missing_image",
                    index,
                    "Képes elrendezés, de a dián nincs kiválasztott kép.",
                )
            )
        for question_index in missing_answer_indexes(slide):
            issues.append(
                Issue(
                    "missing_answer",
                    index,
                    f"A(z) {question_index + 1}. kérdéshez nincs válasz.",
                )
            )
        if slide.layout not in _FRAME_LAYOUTS and not slide.notes.strip():
            issues.append(
                Issue("missing_notes", index, "Nincs előadói jegyzet a dián.")
            )

    planned = sum(slide_minutes(deck))
    lesson = deck.lesson_minutes
    if planned > lesson:
        over = planned - lesson
        fixed = sum(max(0, int(slide.minutes)) for slide in deck.slides)
        if fixed > lesson:
            # A kézi értékek önmagukban is kitöltik (vagy túllépik) az órát.
            reason = f"A kézi időkeretek ({fixed} perc) miatt"
        else:
            free = sum(1 for slide in deck.slides if max(0, int(slide.minutes)) == 0)
            reason = f"A {free} szabad dia minimum 1 perce miatt"
        issues.append(
            Issue(
                "over_time",
                -1,
                f"{reason} a terv {planned} perc, {over} perccel több a tervezett "
                f"{lesson} perces órakeretnél.",
            )
        )
    return issues


__all__ = ["Issue", "check_deck", "missing_answer_indexes", "plan_summary"]
