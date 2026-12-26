"""Regresszió: a nyitó, fejezet- és záró dia minden pontja megjelenik az exportban."""

import pytest
from pptx import Presentation

from slidestudio.exporters import export_html, export_pptx
from slidestudio.exporters import pdf_exporter
from slidestudio.models import Deck, Layout, Slide
from slidestudio.templates.themes import get_theme

POINTS = ["alma pont", "körte pont", "szilva pont", "barack pont", "dió pont", "meggy pont"]
THEME = get_theme("minimal-light")
FRAMES = [Layout.TITLE, Layout.SECTION, Layout.CLOSING]


def _deck(layout: Layout) -> Deck:
    return Deck(
        title="Diasor",
        subtitle="Alcím",
        author="Szerző",
        slides=[Slide(title="Dia címe", bullets=POINTS, layout=layout)],
    )


@pytest.mark.parametrize("layout", FRAMES)
def test_html_minden_pontot_kiir(layout, tmp_path):
    path = export_html(_deck(layout), tmp_path / "d.html", THEME).path
    text = path.read_text(encoding="utf-8")
    assert [point for point in POINTS if point not in text] == []


@pytest.mark.parametrize("layout", FRAMES)
def test_pptx_minden_pontot_kiir(layout, tmp_path):
    path = export_pptx(_deck(layout), tmp_path / "d.pptx", THEME).path
    slide = Presentation(str(path)).slides[0]
    text = "\n".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
    assert [point for point in POINTS if point not in text] == []


@pytest.mark.parametrize("layout", FRAMES)
def test_raszteres_pdf_minden_pontot_kirajzol(layout, monkeypatch):
    drawn: dict[str, int] = {}
    original = pdf_exporter._draw_paragraph

    def spy(draw, text, *args, **kwargs):
        drawn[text] = original(draw, text, *args, **kwargs)
        return drawn[text]

    monkeypatch.setattr(pdf_exporter, "_draw_paragraph", spy)
    deck = _deck(layout)
    pdf_exporter.render_slide_image(deck, deck.slides[0], 0, 1, THEME)

    assert [point for point in POINTS if point not in drawn] == []
    # A hat pont a dián belül, az oldalszám fölött végződik.
    assert max(drawn[point] for point in POINTS) < pdf_exporter.PAGE_H - 42
