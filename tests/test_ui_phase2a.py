"""A 2a fázis felületi regressziói (offscreen Qt)."""

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QMessageBox

from slidestudio.config import Settings
from slidestudio.models import Deck, Layout, Slide
from slidestudio.templates.themes import get_theme
from slidestudio.ui import main_window as module
from slidestudio.ui import preview
from slidestudio.ui.generate_dialog import GenerateDialog


class _Signal:
    def __init__(self) -> None:
        self.slots = []

    def connect(self, slot) -> None:
        self.slots.append(slot)

    def emit(self, *args) -> None:
        for slot in list(self.slots):
            slot(*args)


class _FakeWorker:
    """Az AI-szál helyett: a teszt dönti el, mikor készül el a válasz."""

    last = None

    def __init__(self, _settings, request, _parent=None) -> None:
        self.request = request
        self.succeeded, self.failed, self.finished = _Signal(), _Signal(), _Signal()
        _FakeWorker.last = self

    def start(self) -> None:
        pass

    def isRunning(self) -> bool:  # noqa: N802 - Qt API
        return False

    def deleteLater(self) -> None:  # noqa: N802 - Qt API
        pass


@pytest.fixture()
def window(qapp, monkeypatch):
    monkeypatch.setattr(module, "SlideAIWorker", _FakeWorker)
    main = module.MainWindow(Settings())
    main._autosave_timer.stop()
    main.deck = Deck(
        title="T", slides=[Slide(title=t, bullets=[f"{t} pont"]) for t in ("A", "B", "C")]
    )
    main._refresh_all(0)
    yield main


def _finish(title: str = "AI") -> None:
    _FakeWorker.last.succeeded.emit(Slide(title=title, bullets=["új"]), "rephrase")
    _FakeWorker.last.finished.emit()


def test_ai_eredmeny_nem_kerul_masik_diara(window):
    window._start_slide_ai("rephrase")
    window._step(1)
    _finish()

    assert [slide.title for slide in window.deck.slides] == ["AI", "B", "C"]
    assert window.title_edit.text() == "B"


def test_ai_nem_irja_felul_a_kozbeni_kezi_szerkesztest(window, monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question", lambda *_a, **_k: QMessageBox.StandardButton.No
    )
    window._start_slide_ai("rephrase")
    window.title_edit.setText("Kézi cím")
    window._apply_fields()
    _finish()
    assert window.deck.slides[0].title == "Kézi cím"


def test_szerkeszto_nem_vag_es_nem_csusztat(window):
    lines = [f"{n}. század" for n in range(11, 21)]
    window.bullets_edit.setPlainText("\n".join(lines))
    window.questions_edit.setPlainText("Első?\nMásodik?")
    window.answers_edit.setPlainText("\nMásodik válasza")
    window._step(1)
    window._undo()
    window._redo()

    slide = window.deck.slides[0]
    assert slide.bullets == lines
    assert slide.answers == ["", "Második válasza"]


@pytest.mark.parametrize("layout", [Layout.TITLE, Layout.SECTION, Layout.CLOSING])
def test_elonezet_minden_pontot_kirajzol(qapp, monkeypatch, layout):
    drawn = []
    original = preview._draw_text

    def spy(painter, value, *args, **kwargs):
        drawn.append(value)
        return original(painter, value, *args, **kwargs)

    monkeypatch.setattr(preview, "_draw_text", spy)
    points = [f"pont {n}" for n in range(6)]
    slide = Slide(title="Cím", bullets=points, layout=layout)
    image = QImage(1280, 720, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    _title, body = preview.paint_slide(
        painter,
        QRectF(0, 0, 1280, 720),
        slide,
        Deck(title="D", subtitle="Alcím", author="Szerző", slides=[slide]),
        0,
        get_theme("minimal-light"),
    )
    painter.end()

    assert [point for point in points if point not in drawn] == []
    assert body is not None and body.bottom() < 676


def test_generalo_ablak_varhato_idot_es_ujraprobalast_mutat(qapp):
    dialog = GenerateDialog(Settings())
    assert "perc" in dialog.duration_hint.text()

    partial = Deck(title="T", slides=[Slide(title="A"), Slide(title="B")])
    dialog._on_incomplete("Hiányos válasz.", partial)
    assert dialog.generate_button.text() == "Újrapróbálás"
    assert dialog.generate_button.isEnabled()
    assert "2 dia" in dialog.keep_button.text()

    dialog.keep_button.click()
    assert dialog.deck is partial
