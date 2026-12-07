"""Az előadói nézet tervhez viszonyított csúszása."""

from slidestudio.models import Deck
from slidestudio.templates.themes import get_theme
from slidestudio.ui.presenter import (
    PresenterWindow,
    format_drift,
    plan_drift,
    remaining_text,
)


def test_csuszas_szamitas_lezárt_és_futó_diakkal():
    planned = [300, 180, 240]
    # Az első dián 6 perc telt el 5 helyett, a másodikon még nincs eltérés.
    spent = [360.0, 180.0, 0.0]
    assert plan_drift(planned, spent, 0) == 60.0
    assert plan_drift(planned, spent, 1) == 60.0
    assert plan_drift(planned, spent, 2) == 60.0

    # A futó dia terv feletti ideje azonnal megjelenik, a terv alatti nem.
    assert plan_drift(planned, [300.0, 240.0, 0.0], 1) == 60.0
    assert plan_drift(planned, [240.0, 0.0, 0.0], 1) == -60.0

    # Tervezetlen (0 perces) dián minden eltöltött idő csúszás.
    assert plan_drift([300, 0], [300.0, 45.0], 1) == 45.0

    # Érvénytelen index nem hibázik.
    assert plan_drift(planned, spent, 7) == 0.0


def test_csuszas_felirat():
    assert format_drift(0) == ("TERV SZERINT", False)
    assert format_drift(20) == ("TERV SZERINT", False)
    assert format_drift(180) == ("CSÚSZÁS +3 perc", True)
    assert format_drift(-120) == ("CSÚSZÁS -2 perc", False)


def test_hatralevo_ido_felirat():
    assert remaining_text("DIA", 125.2) == ("DIA 02:06", False)
    assert remaining_text("HÁTRA", 90) == ("HÁTRA 01:30", False)
    assert remaining_text("DIA", -45) == ("TÚLLÉPÉS +00:45", True)
    assert remaining_text("HÁTRA", 0) == ("HÁTRA 00:00", False)


def test_eloado_csuszas_cimke(qapp):
    deck = Deck(
        title="Óra",
        lesson_minutes=10,
        slides=[
            {"title": "Első", "bullets": ["pont"], "notes": "jegyzet"},
            {"title": "Második", "bullets": ["pont"], "notes": "jegyzet"},
        ],
    )
    window = PresenterWindow(deck, 1, get_theme("minimal-sand"))

    assert window._minutes == [5, 5]
    # Az első dia 6 percig tartott, a másodikra 1 perces csúszással érkezünk.
    window._spent[0] = 360.0
    window._started_at = None
    window._update_clock()

    assert window.drift_label.text() == "CSÚSZÁS +1 perc"
    assert window.drift_label.objectName() == "PresenterTotalOver"
    assert window.slide_clock.text().startswith("DIA ")
