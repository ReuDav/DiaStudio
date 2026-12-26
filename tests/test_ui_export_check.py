"""Az exportellenőrző lista viselkedése (offscreen Qt)."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from slidestudio.config import Settings
from slidestudio.models import Deck
from slidestudio.quality import Issue
from slidestudio.ui.export_check import ExportCheckDialog
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.steps import STEP_EXPORT


@pytest.fixture()
def window(qapp):
    main = MainWindow(Settings())
    main._autosave_timer.stop()
    return main


class _Signal:
    def connect(self, *_args):
        pass


def _issues() -> list[Issue]:
    return [
        Issue("empty", 0, "A dia üres."),
        Issue("empty", 1, "A dia üres."),
        Issue("missing_image", 2, "Nincs kép."),
        Issue("missing_notes", 3, "Nincs jegyzet."),
        Issue("missing_answer", 4, "Nincs válasz."),
        Issue("missing_answer", 5, "Nincs válasz."),
        Issue("over_time", -1, "Túllépés."),
    ]


def test_export_ellenorzes_csoportosit_es_osszegez(qapp):
    dialog = ExportCheckDialog(_issues(), action="diasor")

    groups = [
        dialog.tree.topLevelItem(index).text(0)
        for index in range(dialog.tree.topLevelItemCount())
    ]
    assert groups == [
        "Üres dia (2)",
        "Kép nélküli dia (1)",
        "Jegyzet nélküli dia (1)",
        "Válasz nélküli kérdés (2)",
        "Időkeret-túllépés (1)",
    ]
    assert dialog.summary_label.text() == (
        "Összesen 2 üres dia · 1 kép nélküli dia · 1 jegyzet nélküli dia · "
        "2 válasz nélküli kérdés · 1 időkeret-túllépés"
    )

    # A csoport fejléc nem választható, a gyerekek a konkrét hiányosságok.
    first = dialog.tree.topLevelItem(0)
    assert not (first.flags() & Qt.ItemFlag.ItemIsSelectable)
    assert first.childCount() == 2
    assert dialog.current_issue() == _issues()[0]
    assert dialog.jump_button.isEnabled()


def test_idokeret_sor_kattintasra_jelzest_ad(qapp):
    dialog = ExportCheckDialog(
        [Issue("over_time", -1, "Túllépés.")], action="diasor"
    )

    dialog._on_activated(dialog.tree.topLevelItem(0).child(0))

    assert dialog.fix_requested == "time"
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_idokeret_hianybol_ora_mezo_kerul_eloterbe(window, monkeypatch):
    window.deck = Deck(
        title="Hosszú anyag",
        lesson_minutes=8,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(9)
        ],
    )
    window._refresh_all(0)
    focused: list[bool] = []
    monkeypatch.setattr(
        window, "_focus_lesson_minutes", lambda: focused.append(True)
    )

    class _FakeCheck:
        def __init__(self, issues, **_kwargs):
            self.fix_requested = "time"
            self.jump_requested = _Signal()

        def exec(self):
            return QDialog.DialogCode.Rejected

        def deleteLater(self):
            pass

    monkeypatch.setattr("slidestudio.ui.main_window.ExportCheckDialog", _FakeCheck)

    assert window._confirm_export("diasor") is False
    assert focused == [True]


def test_ora_mezo_fokusz_es_kijeloles(window, monkeypatch):
    # Az óra hossza a 3. fázistól az 1. lépésben van, nem a dia mezői között.
    window.go_to_step(STEP_EXPORT)
    calls: list[str] = []
    monkeypatch.setattr(
        window.lesson_minutes_spin, "setFocus", lambda *a: calls.append("focus")
    )
    monkeypatch.setattr(
        window.lesson_minutes_spin, "selectAll", lambda *a: calls.append("select")
    )

    window._focus_lesson_minutes()

    assert window.pages.currentWidget() is window.topic_page
    assert calls == ["focus", "select"]
