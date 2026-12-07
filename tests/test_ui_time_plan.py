"""A főablak időkeret-mezőjének viselkedése (offscreen Qt)."""

import pytest

from slidestudio.config import Settings
from slidestudio.ui.main_window import MainWindow


@pytest.fixture()
def window(qapp):
    main = MainWindow(Settings())
    # A teszt nem futtat eseményciklust, de a háttér-mentés ne induljon el.
    main._autosave_timer.stop()
    yield main


def test_ora_hossza_szerkesztheto_es_visszavonhato(window):
    assert window.lesson_minutes_spin.value() == window.deck.lesson_minutes

    window.lesson_minutes_spin.setValue(60)
    assert window.deck.lesson_minutes == 60
    assert "Terv:" in window.plan_hint.text()

    window._undo()
    assert window.deck.lesson_minutes != 60
    assert window.lesson_minutes_spin.value() == window.deck.lesson_minutes


def test_terv_osszesites_tullepest_jelez(window):
    window.lesson_minutes_spin.setValue(10)
    window.minutes_spin.setValue(20)

    assert window.deck.slides[0].minutes == 20
    assert window.plan_hint.text() == "Terv: 20 / 10 perc – 10 perccel több"
    assert window.plan_hint.styleSheet()

    # Automatikusra állítva a dia visszailleszkedik az órakeretbe.
    window.minutes_spin.setValue(0)
    assert "több" not in window.plan_hint.text()
    assert "Terv: 10 / 10 perc" == window.plan_hint.text()
    assert window.plan_hint.styleSheet() == ""
