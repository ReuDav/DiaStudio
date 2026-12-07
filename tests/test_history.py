"""Visszavonás/újra verem."""

from slidestudio.history import DeckHistory
from slidestudio.models import Deck, Layout, Slide


def _deck(title: str = "Első") -> Deck:
    return Deck(title="Teszt", slides=[Slide(title=title, layout=Layout.TITLE)])


def test_undo_es_redo_visszaallitja_a_diasort():
    history = DeckHistory()
    deck = _deck("Első")
    history.push(deck)

    deck.slides[0].title = "Módosított"
    snapshot = history.undo(deck)
    assert snapshot is not None
    restored = Deck.model_validate(snapshot)
    assert restored.slides[0].title == "Első"

    again = history.redo(restored)
    assert again is not None
    assert Deck.model_validate(again).slides[0].title == "Módosított"


def test_uj_muvelet_torli_a_redot():
    history = DeckHistory()
    deck = _deck()
    history.push(deck)
    assert history.undo(deck) is not None
    assert history.can_redo

    history.push(deck)
    assert not history.can_redo


def test_ures_verem_nem_dob_hibat():
    history = DeckHistory()
    deck = _deck()
    assert history.undo(deck) is None
    assert history.redo(deck) is None
    assert not history.can_undo


def test_hatar_limit():
    history = DeckHistory(limit=3)
    deck = _deck()
    for index in range(6):
        deck.slides[0].title = f"Dia {index}"
        history.push(deck)
    assert history.depth == 3
