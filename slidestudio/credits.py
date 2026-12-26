"""A diasor internetes képeinek forráslistája, az exportok utolsó diájára.

A CC BY és a CC BY-SA licenc megköveteli a cím, a szerző, a forrás és a licenc
feltüntetését. A közkincs képek forrását is kiírjuk: egy iskolai anyagban ez a rendes.
"""

from __future__ import annotations

from pathlib import Path

from .images.providers import provider_label, web_link
from .models import Deck, Layout, Slide

CREDITS_TITLE = "Képek forrása"
_PER_SLIDE = 4
_MAX_TITLE = 48


def image_credit_text(slide: Slide) -> str:
    """„Cím” – szerző, licenc, link. Üres, ha a dián nincs kép vagy saját kép van."""
    if not slide.image_path or not Path(slide.image_path).is_file():
        return ""
    if not (slide.image_author or slide.image_source or slide.image_page_url):
        # Régi projektben a forrás egyetlen szövegként is szerepelhet.
        return slide.image_credit
    title = slide.image_title.strip()
    if len(title) > _MAX_TITLE:
        title = title[: _MAX_TITLE - 1].rstrip() + "…"
    who = [
        slide.image_author or "ismeretlen szerző",
        provider_label(slide.image_source) if slide.image_source else "",
        slide.image_license,
        web_link(slide.image_page_url),
    ]
    text = ", ".join(part for part in who if part)
    return f"„{title}” – {text}" if title else text


def with_credits(deck: Deck) -> Deck:
    """A diasor másolata a végén a forrásokkal; internetes kép nélkül maga a diasor."""
    lines: dict[str, list[int]] = {}
    licenses: list[str] = []
    for number, slide in enumerate(deck.slides, start=1):
        # Csak az látszik a kész anyagban, ami képes elrendezésen van.
        if slide.layout not in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
            continue
        text = image_credit_text(slide)
        if not text:
            continue
        lines.setdefault(text, []).append(number)
        used = f"{slide.image_license}: {slide.image_license_url}"
        if slide.image_license_url and used not in licenses:
            licenses.append(used)
    if not lines:
        return deck
    rows = [
        f"{', '.join(f'{number}.' for number in numbers)} dia: {text}"
        for text, numbers in lines.items()
    ]
    notes = "\n".join([*rows, "", "A licencek szövege:", *licenses] if licenses else rows)
    result = deck.model_copy_deep()
    for start in range(0, len(rows), _PER_SLIDE):
        slide = Slide(title=CREDITS_TITLE, layout=Layout.CONTENT, notes=notes)
        # Közvetlenül, hogy a pontok tisztítása ne vágja le a hosszú hivatkozást.
        slide.bullets = rows[start : start + _PER_SLIDE]
        result.slides.append(slide)
    return result


__all__ = ["CREDITS_TITLE", "image_credit_text", "with_credits"]
