"""Az exportellenőrzésből indított válaszpótlás (offscreen Qt)."""

import pytest
from PySide6.QtWidgets import QDialog

from slidestudio.config import Settings
from slidestudio.models import Deck, Slide
from slidestudio.quality import Issue
from slidestudio.ui.export_check import ExportCheckDialog
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.quiz_picker import QuizPickerDialog


def _missing_answer_issue() -> Issue:
    return Issue("missing_answer", 0, "A(z) 1. kérdéshez nincs válasz.")


def test_export_ellenorzes_valaszpotlast_indit(qapp):
    dialog = ExportCheckDialog([_missing_answer_issue()], action="kérdésbank")

    assert dialog.fix_answers_button.isEnabled()
    dialog.fix_answers_button.click()

    assert dialog.fix_requested == "answers"
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_export_ellenorzes_mas_hibanal_nincs_valaszpotlas(qapp):
    dialog = ExportCheckDialog([Issue("empty", 0, "A dia üres.")], action="diasor")

    assert not dialog.fix_answers_button.isEnabled()


def _picker_deck() -> Deck:
    return Deck(
        title="Kérdések",
        slides=[
            Slide(
                title="Dia",
                questions=["Kész válasz?", "Hiányzó válasz?"],
                answers=["Megvan.", ""],
            )
        ],
    )


def test_kerdesbank_valasz_nelkuli_szures(qapp):
    picker = QuizPickerDialog(_picker_deck(), only_missing=True)

    assert picker.only_missing.isChecked()
    rows = {item.text(0): item for item, _s, _q in picker._rows}
    assert rows["Kész válasz?"].isHidden()
    assert not rows["Hiányzó válasz?"].isHidden()

    # Írás közben a sor nem tűnik el, csak a szűrő kikapcsolásakor frissül.
    rows["Hiányzó válasz?"].setText(1, "Pótolt válasz.")
    assert not rows["Hiányzó válasz?"].isHidden()

    picker.only_missing.setChecked(False)
    assert not rows["Kész válasz?"].isHidden()


def test_export_ellenorzesbol_valaszpotlas_a_foablakban(qapp, monkeypatch):
    window = MainWindow(Settings())
    window._autosave_timer.stop()
    window.deck = _picker_deck()
    window._refresh_all(0)

    class _Signal:
        def connect(self, *_args):
            pass

    class _FakeCheck:
        def __init__(self, issues, **_kwargs):
            self.fix_requested = "answers"
            self.jump_requested = _Signal()

        def exec(self):
            return QDialog.DialogCode.Rejected

        def deleteLater(self):
            pass

    class _FakePicker:
        def __init__(self, deck, **_kwargs):
            self.deck = deck.model_copy_deep()
            self.deck.slides[0].answers = ["Megvan.", "Pótolt válasz."]

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        "slidestudio.ui.main_window.ExportCheckDialog", _FakeCheck
    )
    monkeypatch.setattr("slidestudio.ui.main_window.QuizPickerDialog", _FakePicker)

    assert window._confirm_export("tananyag-csomag") is False
    assert window.deck.slides[0].answers == ["Megvan.", "Pótolt válasz."]
    assert "pótolva" in window.status.text()
