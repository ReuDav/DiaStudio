"""A diánkénti generálás a felületen (offscreen Qt, AI nélkül)."""

import threading
import time

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from slidestudio.config import Settings
from slidestudio.llm.ollama_client import (
    OllamaBadAnswerError,
    OllamaCancelled,
    OllamaUnavailableError,
)
from slidestudio.llm.stepwise import SlideDraft
from slidestudio.models import FAILED, PLANNED, Deck, Layout, Slide
from slidestudio.project import load_project, save_project
from slidestudio.ui.controllers.generation_controller import GenerationJob
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.steps import STEP_EDIT, STEP_OUTLINE


class _Job(GenerationJob):
    """Szál nélkül: a teszt mondja meg, mikor fusson le a kérés."""

    waiting: list["_Job"] = []

    def start(self) -> None:
        _Job.waiting.append(self)


def _run_next() -> None:
    _Job.waiting.pop(0).run()


def _run_all() -> None:
    while _Job.waiting:
        _run_next()


class _Generator:
    def __init__(self) -> None:
        self.errors: dict[str, Exception] = {}
        self.asked: list[str] = []

    def outline(self, deck, count, **_stream):
        return [
            Slide(title=f"D{n}", layout=Layout.CONTENT, focus=f"f{n}", state=PLANNED)
            for n in range(count)
        ]

    def slide(self, deck, index, **_stream):
        title = deck.slides[index].title
        self.asked.append(title)
        if title in self.errors:
            raise self.errors[title]
        return SlideDraft("AI cím", Layout.IMAGE_RIGHT, [f"{title} pont"], "jegyzet", "leaf")

    def bullets(self, deck, index, **_stream):
        return ["új pont"]


@pytest.fixture()
def questions(monkeypatch):
    asked: list[str] = []
    answers = {"value": QMessageBox.StandardButton.No}

    def question(_parent, title, *_a, **_k):
        asked.append(title)
        return answers["value"]

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, title, *_a: asked.append(title))
    return asked, answers


@pytest.fixture()
def window(qapp, questions):
    _Job.waiting = []
    main = MainWindow(Settings())
    main._autosave_timer.stop()
    main.fake = _Generator()
    main.generation._make_generator = lambda _settings: main.fake
    main.generation._make_job = _Job
    return main


def _planned(window, *titles: str) -> None:
    window.deck = Deck(title="T", slides=[Slide(title=t, state=PLANNED) for t in titles])
    window._refresh_all(0)
    window.go_to_step(STEP_OUTLINE)


def test_vazlat_jovahagyas_utan_keszulnek_a_diak(window):
    window.topic_page.topic_edit.setText("Növények")
    window.topic_page.topic_edit.textEdited.emit("Növények")
    window.topic_page.count_spin.setValue(4)
    window.generate_button.click()
    _run_next()

    assert window.pages.currentWidget() is window.outline_page
    assert [s.title for s in window.deck.slides] == ["Növények", "D1", "D2", "D3"]
    assert not any(s.has_text for s in window.deck.slides)
    assert not _Job.waiting, "jóváhagyás nélkül nem készülhet tartalom"

    window.outline_page.table.item(1, 0).setText("Átírt cím")
    window.generate_all_button.click()
    _run_next()
    assert "1/4 dia kész, még kb. 1 perc" in window.status.text()
    _run_all()

    assert [s.title for s in window.deck.slides][1] == "Átírt cím"
    assert all(s.has_text and not s.state for s in window.deck.slides)
    assert window.pages.currentWidget() is window.editor_page
    assert not window.generation.busy()


def test_tema_nelkul_nem_indul(window):
    window.generation.make_outline()
    assert not _Job.waiting and "témát" in window.status.text()


def test_egy_hibas_dia_nem_allitja_le_a_tobbit_es_ujraprobalhato(window):
    _planned(window, "A", "B", "C")
    window.fake.errors["B"] = OllamaBadAnswerError("rossz")
    window.generation.generate_all()
    _run_all()

    assert [s.state for s in window.deck.slides] == ["", FAILED, ""]
    assert "hibás" in window.list.item(1).text()
    assert window.outline_page.table.item(1, 3).text() == "Nem sikerült"
    assert "2/3" in window.status.text()

    window.fake.errors.clear()
    window.fake.asked.clear()
    window.generate_all_button.click()
    _run_all()
    assert window.fake.asked == ["B"]
    assert not window.deck.slides[1].state


def test_elerhetetlen_ai_megallitja_a_sort_es_nem_jelol_hibasnak(window, questions):
    _planned(window, "A", "B")
    window.fake.errors["A"] = OllamaUnavailableError("nem fut")
    window.generation.generate_all()
    _run_all()
    assert window.fake.asked == ["A"]
    assert [s.state for s in window.deck.slides] == [PLANNED, PLANNED]
    assert questions[0] == ["Az AI nem tudta elkészíteni"]


def test_megszakitas_megtartja_a_kesz_diakat_es_folytathato(window):
    _planned(window, "A", "B", "C")
    window.generation.generate_all()
    _run_next()
    late = _Job.waiting[0]
    window.cancel_button.click()
    late.run()

    assert [bool(s.has_text) for s in window.deck.slides] == [True, False, False]
    assert not window.generation.busy() and window.cancel_button.isHidden()
    assert window.generate_all_button.isEnabled()
    _Job.waiting.clear()
    window.fake.asked.clear()
    window.generation.generate_all()
    _run_all()
    assert window.fake.asked == ["B", "C"]


def test_lepesvaltas_nem_torli_a_haladast(window):
    _planned(window, "A", "B")
    window.generation.generate_all()
    window.go_to_step(STEP_EDIT)
    assert "0/2 dia kész" in window.status.text()


def test_generalas_kozben_szabadon_szerkesztheto(window):
    _planned(window, "A", "B", "C")
    window.generation.generate_all()
    window._move_slide(0, 1)  # A és B helyet cserél, közben A készül
    window._jump_to_slide(2)
    window.bullets_edit.setPlainText("tanári pont")
    _run_all()
    by_title = {s.title: s.bullets for s in window.deck.slides}
    assert by_title == {"A": ["A pont"], "B": ["B pont"], "C": ["tanári pont"]}


def test_ujrageneralas_kezi_szerkesztesnel_rakerdez(window, questions):
    asked, answers = questions
    _planned(window, "A", "B")
    window.generation.generate_all()
    _run_all()

    window.generation.regenerate(0)
    assert asked == [], "az AI saját szövegére nem kell rákérdezni"
    _run_all()

    window._load_slide(0)
    window.bullets_edit.setPlainText("kézi")
    window.regenerate_button.click()
    assert asked and not _Job.waiting
    assert window.deck.slides[0].bullets == ["kézi"]

    answers["value"] = QMessageBox.StandardButton.Yes
    window.regenerate_button.click()
    _run_all()
    assert window.deck.slides[0].bullets == ["A pont"]
    assert window.deck.slides[1].bullets == ["B pont"]
    window._undo()
    assert window.deck.slides[0].bullets == ["kézi"]


def test_csak_a_pontok_ujrageneralasa(window):
    slide = Slide(title="A", bullets=["régi"], notes="fontos jegyzet")
    slide.ai_digest = slide.content_digest()
    window.deck = Deck(title="T", slides=[slide])
    window._refresh_all(0)
    window.bullets_ai_button.click()
    _run_all()
    result = window.deck.slides[0]
    assert (result.title, result.bullets, result.notes) == ("A", ["új pont"], "fontos jegyzet")


def test_uj_dia_ai_val_a_kijelolt_ala(window, monkeypatch):
    _planned(window, "A", "B")
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("a levél", True))
    window.generation.insert_after(0)
    assert window.deck.slides[1].focus == "a levél"
    _run_all()
    assert [s.title for s in window.deck.slides] == ["A", "AI cím", "B"]
    assert window.deck.slides[1].layout is Layout.IMAGE_RIGHT


def test_masik_projekt_megnyitasa_leallitja_a_generalast(window, tmp_path, monkeypatch):
    monkeypatch.setattr(window, "_save_settings_quietly", lambda: None)
    path = save_project(Deck(title="Másik", slides=[Slide(title="M")]), Settings(), tmp_path / "m")
    _planned(window, "A")
    window.generation.generate_all()
    window.project.load_path(path)
    _run_all()
    assert [s.title for s in window.deck.slides] == ["M"]
    assert not window.deck.slides[0].has_text


def test_felbehagyott_vazlat_a_projektben_megmarad(tmp_path):
    deck = Deck(
        title="T",
        brief="sor1\nsor2",
        slides=[Slide(title="A", focus="miről", state=PLANNED), Slide(title="B", state=FAILED)],
    )
    loaded = load_project(save_project(deck, Settings(), tmp_path / "p"), images_root=tmp_path)
    assert loaded.deck == deck


def test_valodi_hatterszalon_is_vegigfut_es_bezarhato(window, qapp):
    window.generation._make_job = GenerationJob
    _planned(window, "A", "B")
    window.generation.generate_all()
    deadline = time.monotonic() + 10
    while window.generation.busy() and time.monotonic() < deadline:
        qapp.processEvents()
    assert [s.bullets for s in window.deck.slides] == [["A pont"], ["B pont"]]

    started = threading.Event()
    window.fake.slide = lambda *_a, should_stop, **_k: (started.set(), _wait(should_stop))
    window._dirty = False
    window.generation.regenerate(0)
    assert started.wait(5)
    window.close()
    assert not window.generation.busy()


def _wait(should_stop) -> None:
    while not should_stop():
        time.sleep(0.01)
    raise OllamaCancelled
