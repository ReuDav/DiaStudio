"""Regresszió: az AI-művelet eredménye csak a saját diájára kerülhet."""

from slidestudio.models import Deck, Slide
from slidestudio.slide_target import SlideTarget


def _deck() -> Deck:
    return Deck(title="T", slides=[Slide(title=t, bullets=[t]) for t in ("A", "B", "C")])


def test_atrendezes_es_torles_utan_is_a_sajat_diat_talalja():
    deck = _deck()
    target = SlideTarget(deck, 1)
    deck.slides.reverse()
    deck.slides.insert(0, Slide(title="Új"))
    assert target.find(deck) == 2
    del deck.slides[2]
    assert target.find(deck) is None


def test_visszavonas_utan_tartalom_szerint_talalja():
    deck = _deck()
    target = SlideTarget(deck, 1)
    assert target.find(deck.model_copy_deep()) == 1


def test_ket_egyforma_dianal_nem_talalgat():
    deck = Deck(title="T", slides=[Slide(title="A"), Slide(title="A")])
    assert SlideTarget(deck, 0).find(deck.model_copy_deep()) is None


def test_masik_projektbe_nem_ir():
    deck = _deck()
    assert SlideTarget(deck, 1, document=1).find(deck.model_copy_deep(), document=2) is None


def test_kozbeni_kezi_szerkesztes_felismerese():
    deck = _deck()
    target = SlideTarget(deck, 0)
    deck.slides[0].notes = "saját jegyzet"
    assert target.edited_since_start(deck.slides[0], "notes")
    assert not target.edited_since_start(deck.slides[0], "rephrase")
