"""A négylépéses felület (offscreen Qt)."""

import re

import pytest
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QWidget

from slidestudio.config import Settings
from slidestudio.models import Deck, Layout, Slide
from slidestudio.ui.ai_help import AIHelpDialog
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.settings_dialog import SettingsDialog
from slidestudio.ui.steps import STEP_EDIT, STEP_EXPORT, STEP_OUTLINE, STEP_TOPIC
from slidestudio.ui.uithemes import UI_THEMES, build_stylesheet

JARGON = re.compile(
    r"\b(fit|cover|contain|cdn|hotlink|cache|placeholder|json|url|llm|pull|serve)\b", re.I
)


@pytest.fixture()
def window(qapp):
    main = MainWindow(Settings())
    main._autosave_timer.stop()
    return main


def _load(window) -> None:
    window.deck = Deck(
        title="Téma",
        slides=[Slide(title=t, bullets=[f"{t} pont"], notes="j") for t in ("A", "B", "C")],
    )
    window._refresh_all(0)


def _texts(root: QWidget):
    for widget in [root, *root.findChildren(QWidget)]:
        yield widget.toolTip()
        if isinstance(widget, (QAbstractButton, QLabel)):
            yield widget.text()
        if isinstance(widget, QComboBox):
            yield from (widget.itemText(i) for i in range(widget.count()))


def test_ures_diasornal_minden_lepes_az_elso_teendot_mutatja(window):
    for step in (STEP_OUTLINE, STEP_EDIT, STEP_EXPORT):
        window.go_to_step(step)
        assert window.pages.currentWidget() is window.empty_page
    window.empty_page.first_button.click()
    assert window.pages.currentWidget() is window.topic_page


def test_ures_diaval_kezdes_a_vazlathoz_visz(window):
    window.topic_page.topic_edit.textEdited.emit("Fotoszintézis")
    window.go_to_step(STEP_EDIT)
    window.empty_page.blank_button.click()
    assert window.pages.currentWidget() is window.outline_page
    assert window.deck.slides[0].title == "Fotoszintézis"


def test_lepessav_es_tovabb_gomb_vegigvezet(window):
    _load(window)
    window.go_to_step(STEP_TOPIC)
    pages = [window.outline_page, window.editor_page, window.export_page]
    for page in pages:
        window.next_button_step.click()
        assert window.pages.currentWidget() is page
    assert window.next_button_step.isHidden()
    assert window.step_bar.buttons[STEP_EXPORT].isChecked()
    assert window.step_bar.buttons[STEP_TOPIC].text().startswith("✓")
    window.back_button.click()
    assert window.pages.currentWidget() is window.editor_page


def test_vazlat_szerkesztese_visszavonhato(window):
    _load(window)
    window.go_to_step(STEP_OUTLINE)
    page = window.outline_page
    page.table.item(1, 0).setText("Új cím")
    page.table.cellWidget(1, 1).setCurrentIndex(
        page.table.cellWidget(1, 1).findData(str(Layout.QUOTE))
    )
    page.table.setCurrentCell(1, 0)
    page.move_requested.emit(1, 1)

    assert [s.title for s in window.deck.slides] == ["A", "C", "Új cím"]
    assert window.deck.slides[2].layout is Layout.QUOTE
    assert page.table.item(2, 0).text() == "Új cím"
    for _ in range(3):
        window._undo()
    assert [s.title for s in window.deck.slides] == ["A", "B", "C"]


def test_tema_oldal_a_diasorba_ir_es_visszavonasra_frissul(window):
    _load(window)
    page = window.topic_page
    page.audience_edit.textEdited.emit("7. évfolyam")
    page.brief_edit.setPlainText("saját\njegyzet")
    assert (window.deck.audience, window.deck.brief) == ("7. évfolyam", "saját\njegyzet")
    assert window.deck.model_copy_deep().brief == "saját\njegyzet"
    window._undo()
    assert page.brief_edit.toPlainText() == window.deck.brief


def test_minden_gombnak_van_felirata_es_nincs_szakzsargon(window):
    help_dialog = AIHelpDialog("modell")
    for root in (window, SettingsDialog(Settings()), help_dialog):
        for button in root.findChildren(QAbstractButton):
            # A Qt belső gombjai (fülgörgető, táblázatsarok) nem a mieink.
            if button.objectName().startswith("Scroll") or not button.isEnabled():
                continue
            if type(button).__module__.startswith("PySide6") and button.metaObject().className() in (
                "QTableCornerButton",
            ):
                continue
            assert re.search(r"\w{2}", button.text()), button
        found = [text for text in _texts(root) if JARGON.search(re.sub("<[^>]+>", "", text))]
        assert found == []


def test_ai_hiba_utmutatast_ad(window):
    window.set_ai_state(False, "Az AI most nem érhető el.")
    assert not window.ai_help_button.isHidden()
    assert "nem érhető el" in window.topic_page.ai_notice.text()
    window.set_ai_state(True, "ok")
    assert window.ai_help_button.isHidden()


def test_mindharom_tema_stiluslapja_teljes():
    for palette in UI_THEMES.values():
        assert not re.search(r"@[A-Z]", build_stylesheet(palette))
