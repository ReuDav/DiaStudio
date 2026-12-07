"""Kérdésbank / dolgozat export a diánkénti ellenőrző kérdésekből.

A tanári példányban a kérdések alatt a válaszok állnak, a tanulói példány
válaszkulcs nélkül, kitöltendő vonalakkal készül. A kimenet a többi
tananyag-exporthoz hasonlóan önálló, nyomtatásra kész A4-es HTML; `.pdf`
kiterjesztésnél WeasyPrint-tel PDF lesz, egyébként nyomtatható HTML fallback.
"""

from __future__ import annotations

from pathlib import Path

from ..models import Deck
from .common import ExportResult, escape, safe_filename

_KICKER = {True: "Kérdésbank · tanári példány", False: "Kérdésbank · tanulói példány"}

_HINT = {
    True: "Minden dia ellenőrző kérdései a válaszokkal, egy dolgozat tanári példányaként.",
    False: "Minden dia ellenőrző kérdése válaszkulcs nélkül, kitöltendő vonalakkal.",
}

_CSS = """
@page { size: A4; margin: 17mm 16mm; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", "DejaVu Sans", Arial, sans-serif;
  font-size: 10.5pt;
  line-height: 1.45;
  color: #1A1D21;
}
.head { border-bottom: 1.5px solid #1A1D21; padding-bottom: 10px; margin-bottom: 14px; }
.kicker { margin: 0 0 4px; font-size: 8pt; letter-spacing: .14em; text-transform: uppercase; color: #6A727B; }
h1 { margin: 0 0 4px; font-size: 21pt; line-height: 1.15; }
.meta { margin: 0; font-size: 9pt; color: #5A626B; }
.summary { margin: 6px 0 0; font-size: 9pt; color: #5A626B; }
.fields { display: flex; gap: 18px; margin: 0 0 16px; font-size: 9pt; color: #5A626B; }
.fields span { flex: 1; border-bottom: 1px solid #A9B1BA; padding-bottom: 3px; }
.slide { padding: 8px 0 12px; border-bottom: 1px solid #DDE1E6; break-inside: avoid; }
.slide:last-of-type { border-bottom: none; }
h2 { margin: 0 0 6px; font-size: 12.5pt; line-height: 1.25; }
.no { font-size: 9pt; font-weight: 600; color: #8A929B; margin-right: 6px; }
ol { margin: 0; padding-left: 22px; }
li { margin: 4px 0 8px; }
.lines { margin: 2px 0 4px; }
.lines span { display: block; border-bottom: 1px dotted #A9B1BA; height: 22px; }
.ans { display: block; margin: 3px 0 0; color: #3F4750; }
.ans b { font-weight: 600; }
.ans-missing { display: block; margin: 3px 0 0; color: #8A929B; font-style: italic; }
.empty { margin: 18px 0; font-size: 10pt; color: #8A929B; font-style: italic; }
.foot { margin-top: 14px; font-size: 8pt; color: #8A929B; text-align: center; }
"""


def question_count(deck: Deck) -> int:
    """A diasor összes ellenőrző kérdése."""
    return sum(len(slide.questions) for slide in deck.slides)


def selected_question_count(deck: Deck) -> int:
    """A dolgozatba ténylegesen bekerülő (bejelölt) kérdések száma."""
    return sum(
        1
        for slide in deck.slides
        for index in range(len(slide.questions))
        if slide.is_in_quiz(index)
    )


def _answer(slide, index: int) -> str:
    if index < len(slide.answers):
        return slide.answers[index].strip()
    return ""


def _render_question(number: int, question: str, answer: str, teacher: bool) -> str:
    if not teacher:
        return (
            f'<li value="{number}">{escape(question)}'
            '<span class="lines"><span></span><span></span></span></li>'
        )
    if answer:
        return (
            f'<li value="{number}">{escape(question)}'
            f'<span class="ans"><b>Válasz:</b> {escape(answer)}</span></li>'
        )
    return (
        f'<li value="{number}">{escape(question)}'
        '<span class="ans-missing">Válasz nincs megadva.</span></li>'
    )


def build_quiz(deck: Deck, *, teacher: bool) -> str:
    """A bejelölt kérdésekből álló dolgozat egyetlen önálló HTML dokumentumként."""
    total = question_count(deck)
    selected = selected_question_count(deck)
    meta_bits = [bit for bit in (deck.subtitle, deck.author, deck.audience) if bit.strip()]
    meta = " · ".join(bit.strip() for bit in meta_bits)

    sections: list[str] = []
    number = 0
    for slide_index, slide in enumerate(deck.slides):
        items = []
        for question_index, question in enumerate(slide.questions):
            if not slide.is_in_quiz(question_index):
                continue
            number += 1
            items.append(
                _render_question(number, question, _answer(slide, question_index), teacher)
            )
        if not items:
            continue
        sections.append(
            '<section class="slide">'
            f'<h2><span class="no">{slide_index + 1:02d}</span>{escape(slide.title)}</h2>'
            f'<ol>{"".join(items)}</ol>'
            "</section>"
        )

    if sections:
        body = "\n".join(sections)
    elif total:
        body = (
            '<p class="empty">A dolgozatba most nincs bejelölt kérdés. '
            "Az „Export ▾ → Kérdésbank…” választóban jelölheted be őket.</p>"
        )
    else:
        body = (
            '<p class="empty">Ebben a diasorban még nincsenek ellenőrző kérdések. '
            "Az AI menü „Ellenőrző kérdések” pontjával készíthetsz.</p>"
        )

    summary = f"{selected} kérdés"
    if selected:
        summary += f" · {len(sections)} dia"
    if total and selected != total:
        summary += f" · {total - selected} kihagyva"
    fields = (
        '<div class="fields"><span>Név</span><span>Osztály</span><span>Dátum</span></div>'
        if not teacher
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="hu">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(deck.title)} – {_KICKER[teacher]}</title>
<style>{_CSS}</style>
</head>
<body>
<header class="head">
  <p class="kicker">DiaStudio · {_KICKER[teacher]}</p>
  <h1>{escape(deck.title)}</h1>
  {f'<p class="meta">{escape(meta)}</p>' if meta else ''}
  <p class="summary">{summary}</p>
  <p class="summary">{escape(_HINT[teacher])}</p>
</header>
{fields}
<main>
{body}
</main>
<p class="foot">DiaStudio – {escape(deck.title)}</p>
</body>
</html>
"""


def export_quiz(
    deck: Deck,
    destination: str | Path,
    *,
    teacher: bool = True,
) -> ExportResult:
    """Kérdésbank mentése tanári (válaszokkal) vagy tanulói példányban."""
    destination = Path(destination)
    if destination.suffix.lower() not in (".pdf", ".html", ".htm"):
        destination = destination.with_suffix(".html")
    destination.parent.mkdir(parents=True, exist_ok=True)

    document = build_quiz(deck, teacher=teacher)

    if destination.suffix.lower() == ".pdf":
        reason = "A WeasyPrint nem használható"
        try:
            from weasyprint import HTML  # type: ignore[import-not-found]

            HTML(string=document, base_url=str(destination.parent)).write_pdf(
                str(destination)
            )
            if destination.is_file() and destination.stat().st_size > 0:
                return ExportResult(path=destination, engine="weasyprint")
            reason = "A WeasyPrint üres fájlt adott"
        except ImportError:
            reason = "A weasyprint nincs telepítve"
        except Exception as exc:  # GTK hiány, betűtípus-hiba, stb.
            reason = f"A WeasyPrint nem használható ({exc.__class__.__name__})"

        fallback = destination.with_suffix(".html")
        fallback.write_text(document, encoding="utf-8")
        return ExportResult(
            path=fallback,
            engine="html",
            note=(
                f"{reason}, ezért nyomtatható HTML készült ({fallback.name}). "
                "Böngészőből Ctrl+P-vel PDF-be nyomtatható."
            ),
        )

    destination.write_text(document, encoding="utf-8")
    return ExportResult(path=destination, engine="html")


def quiz_filenames(deck: Deck) -> tuple[str, str]:
    """A tanári és a tanulói példány javasolt fájlneve (kiterjesztés nélkül)."""
    stem = Path(safe_filename(deck.title, ".pdf")).stem
    return f"{stem}-kerdesbank-tanar", f"{stem}-kerdesbank-tanulo"


__all__ = [
    "build_quiz",
    "export_quiz",
    "question_count",
    "quiz_filenames",
    "selected_question_count",
]
