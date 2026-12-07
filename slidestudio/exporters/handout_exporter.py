"""Tananyag-export: tanári forgatókönyv és tanulói kivonat.

A kimenet önálló, nyomtatásra kész A4-es HTML (nincs külső CSS vagy kép),
így böngészőből Ctrl+P-vel azonnal PDF is készíthető. Ha a WeasyPrint
telepítve van, `.pdf` kiterjesztésnél közvetlenül PDF íródik; ha nem, a
program a `pdf_exporter` mintájára HTML-t ír mellé, világos megjegyzéssel.
"""

from __future__ import annotations

from pathlib import Path

from ..models import Deck, Layout
from ..templates.themes import Theme
from .common import ExportResult, escape, safe_filename, slide_minutes
from .pptx_exporter import export_pptx
from .quiz_exporter import export_quiz, quiz_filenames

_KICKER = {True: "Tanári forgatókönyv", False: "Tanulói kivonat"}

_HINT = {
    True: "A diákhoz tartozó előadói jegyzet, időkeret és ellenőrző kérdések a válaszokkal.",
    False: "A diák rövid kivonata jegyzeteléshez – az előadói jegyzet szándékosan nincs benne.",
}

_LAYOUT_LABEL = {
    Layout.TITLE: "nyitó dia",
    Layout.SECTION: "fejezet",
    Layout.CONTENT: "tartalom",
    Layout.TWO_COLUMN: "két hasáb",
    Layout.IMAGE_LEFT: "kép balra",
    Layout.IMAGE_RIGHT: "kép jobbra",
    Layout.QUOTE: "idézet",
    Layout.CLOSING: "záró dia",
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
.head { border-bottom: 1.5px solid #1A1D21; padding-bottom: 10px; margin-bottom: 16px; }
.kicker { margin: 0 0 4px; font-size: 8pt; letter-spacing: .14em; text-transform: uppercase; color: #6A727B; }
h1 { margin: 0 0 4px; font-size: 21pt; line-height: 1.15; }
.meta { margin: 0; font-size: 9pt; color: #5A626B; }
.summary { margin: 6px 0 0; font-size: 9pt; color: #5A626B; }
.slide { padding: 10px 0 12px; border-bottom: 1px solid #DDE1E6; break-inside: avoid; }
.slide:last-child { border-bottom: none; }
.slide-head { display: flex; align-items: baseline; gap: 8px; margin-bottom: 6px; }
.no { font-size: 9pt; font-weight: 600; color: #8A929B; min-width: 22px; }
h2 { margin: 0; font-size: 13pt; line-height: 1.25; flex: 1; }
.time { font-size: 8.5pt; color: #6A727B; white-space: nowrap; }
.layout { font-size: 8pt; color: #8A929B; text-transform: uppercase; letter-spacing: .08em; margin: 0 0 4px 30px; }
ul { margin: 0 0 6px 30px; padding-left: 14px; }
li { margin: 2px 0; }
h3 { margin: 8px 0 3px; font-size: 8.5pt; letter-spacing: .1em; text-transform: uppercase; color: #6A727B; }
.notes { margin-left: 30px; }
.notes p { margin: 0; white-space: pre-wrap; }
.questions { margin-left: 30px; }
ol { margin: 0; padding-left: 18px; }
.answer { display: block; border-bottom: 1px dotted #A9B1BA; height: 16px; margin: 3px 0 6px; }
.ans { display: block; margin: 2px 0 6px; color: #3F4750; }
.ans b { font-weight: 600; }
.ans-missing { display: block; margin: 2px 0 6px; color: #8A929B; font-style: italic; }
.empty { margin-left: 30px; font-size: 9pt; color: #8A929B; font-style: italic; }
.foot { margin-top: 14px; font-size: 8pt; color: #8A929B; text-align: center; }
"""


def build_handout(deck: Deck, *, teacher: bool) -> str:
    """A4-es, önálló HTML dokumentum a teljes diasorról."""
    minutes = slide_minutes(deck)
    total = sum(minutes)
    meta_bits = [bit for bit in (deck.subtitle, deck.author, deck.audience) if bit.strip()]
    meta = " · ".join(bit.strip() for bit in meta_bits)
    summary = f"{len(deck.slides)} dia"
    if total:
        summary += f" · {total} perc"

    blocks = "\n".join(
        _render_slide(slide, index, minutes[index] if index < len(minutes) else 0, teacher)
        for index, slide in enumerate(deck.slides)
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
<main>
{blocks}
</main>
<p class="foot">DiaStudio – {escape(deck.title)}</p>
</body>
</html>
"""


def _render_question(question: str, answer: str, teacher: bool) -> str:
    """Tanárinál a válasz is látszik, a tanulóinál csak egy kitöltendő vonal."""
    if not teacher:
        return f'<li>{escape(question)}<span class="answer"></span></li>'
    if answer.strip():
        return f'<li>{escape(question)}<span class="ans"><b>Válasz:</b> {escape(answer)}</span></li>'
    return f'<li>{escape(question)}<span class="ans-missing">Válasz nincs megadva.</span></li>'


def _render_slide(slide, index: int, minutes: int, teacher: bool) -> str:
    bullets = "".join(f"<li>{escape(bullet)}</li>" for bullet in slide.bullets)
    bullets_html = f"<ul>{bullets}</ul>" if bullets else ""
    layout = _LAYOUT_LABEL.get(slide.layout, "")
    layout_html = f'<p class="layout">{escape(layout)}</p>' if layout else ""
    time_html = f'<span class="time">~{minutes} perc</span>' if minutes else ""

    questions_html = ""
    if slide.questions:
        items = "".join(
            _render_question(question, slide.answers[index] if index < len(slide.answers) else "", teacher)
            for index, question in enumerate(slide.questions)
        )
        questions_html = (
            '<div class="questions"><h3>Ellenőrző kérdések</h3>'
            f"<ol>{items}</ol></div>"
        )

    notes_html = ""
    if teacher and slide.notes.strip():
        notes_html = (
            '<div class="notes"><h3>Előadói jegyzet</h3>'
            f"<p>{escape(slide.notes)}</p></div>"
        )

    body = bullets_html + questions_html + notes_html
    if not body.strip():
        body = '<p class="empty">Nincs tartalom ezen a dián.</p>'

    return f"""<section class="slide">
  <div class="slide-head"><span class="no">{index + 1:02d}</span><h2>{escape(slide.title)}</h2>{time_html}</div>
  {layout_html}
  {body}
</section>"""


def export_handout(
    deck: Deck,
    destination: str | Path,
    *,
    teacher: bool = True,
) -> ExportResult:
    """Tananyag mentése: tanári forgatókönyv (jegyzettel) vagy tanulói kivonat."""
    destination = Path(destination)
    if destination.suffix.lower() not in (".pdf", ".html", ".htm"):
        destination = destination.with_suffix(".html")
    destination.parent.mkdir(parents=True, exist_ok=True)

    document = build_handout(deck, teacher=teacher)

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


def export_package(deck: Deck, folder: str | Path, theme: Theme) -> list[ExportResult]:
    """A teljes tananyag egy mappába: diasor, tanári/tanulói anyag és kérdésbank."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(safe_filename(deck.title, ".pptx")).stem
    quiz_teacher, quiz_student = quiz_filenames(deck)
    return [
        export_pptx(deck, folder / f"{stem}.pptx", theme),
        export_handout(deck, folder / f"{stem}-tanari-jegyzet.pdf", teacher=True),
        export_handout(deck, folder / f"{stem}-tanulo-kivonat.pdf", teacher=False),
        export_quiz(deck, folder / f"{quiz_teacher}.pdf", teacher=True),
        export_quiz(deck, folder / f"{quiz_student}.pdf", teacher=False),
    ]


__all__ = ["build_handout", "export_handout", "export_package"]
