"""A közös diaterv: minden megjelenítő ugyanazt a tartalmat kapja."""

import pytest

from slidestudio import slide_plan as sp
from slidestudio.exporters import html_exporter, pdf_exporter, pptx_exporter
from slidestudio.models import Deck, Layout, Slide
from slidestudio.ui import preview

COUNTS = (0, 1, 2, 5)


def _plan(layout: Layout, count: int, *, notes: str = ""):
    slide = Slide(title="Cím", layout=layout, notes=notes)
    slide.bullets = [f"pont {n}" for n in range(count)]
    deck = Deck(title="Diasor", subtitle="Alcím", author="Szerző", slides=[slide])
    return sp.plan_slide(slide, deck, 0)


def _texts(plan) -> str:
    parts: list[str] = []
    for block in plan.blocks:
        parts += [block.text, *block.items, *block.columns[0], *block.columns[1]]
    return "\n".join(parts)


@pytest.mark.parametrize("layout", list(Layout))
@pytest.mark.parametrize("count", COUNTS)
def test_minden_pont_es_cim_szerepel_a_tervben(layout, count):
    text = _texts(_plan(layout, count))
    assert "Cím" in text
    assert all(f"pont {n}" in text for n in range(count))


@pytest.mark.parametrize("layout", list(Layout))
@pytest.mark.parametrize("count", COUNTS)
def test_minden_megjelenito_ismeri_a_terv_elemeit(layout, count):
    """Új elem felvételekor egyik formátum sem hagyhatja ki némán."""
    plan = _plan(layout, count)
    for block in plan.blocks:
        assert block.role in preview._STYLES[layout].steps
        assert block.role in pdf_exporter._STYLES[layout].steps
        if block.role != sp.IMAGE:
            assert block.role in pptx_exporter._FRAMES[layout].boxes
            html_exporter._fragment(block, layout)


def test_ures_idezet_a_jegyzetet_majd_a_cimet_mutatja():
    assert _plan(Layout.QUOTE, 0, notes="Jegyzet").get(sp.QUOTE).text == "Jegyzet"
    assert _plan(Layout.QUOTE, 0).get(sp.QUOTE).text == "Cím"
