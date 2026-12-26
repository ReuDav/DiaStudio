"""Kép a dián: keresés, saját fájl, behúzás, kép nélkül (offscreen Qt)."""

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QDialog, QMessageBox

from slidestudio.config import Settings
from slidestudio.images import ImageAsset, ImageResult, ImageService
from slidestudio.models import Deck, Layout, Slide
from slidestudio.project import load_project, save_project
from slidestudio.ui import main_window
from slidestudio.ui.image_dialog import ImageSearchDialog
from slidestudio.ui.steps import STEP_EDIT

FOUND = ImageResult(
    "https://a/1.jpg", "wikimedia", title="Levél", author="Anna",
    page_url="https://a/1", license="CC BY 4.0", license_url="https://cc/by",
)


@pytest.fixture()
def window(qapp, tmp_path, monkeypatch):
    real = ImageService

    def service(settings, **kwargs):
        return real(settings, images_dir=tmp_path / "images", **kwargs)

    monkeypatch.setattr(main_window, "ImageService", service)
    main = main_window.MainWindow(Settings())
    main._autosave_timer.stop()
    main.deck = Deck(title="T", slides=[Slide(title="A", bullets=["x"], notes="j")])
    main._refresh_all(0)
    main.go_to_step(STEP_EDIT)
    return main


@pytest.fixture()
def photo(tmp_path):
    path = tmp_path / "Saját kép.png"
    Image.effect_noise((640, 480), 40).convert("RGB").save(path)
    return path


def test_talalatok_kozul_a_tanar_valaszt(qapp, tmp_path):
    dialog = ImageSearchDialog(ImageService(Settings(), images_dir=tmp_path, providers=[]), "")
    dialog._load_thumbnails = lambda _results: None
    dialog._on_results([FOUND, FOUND])
    assert dialog.results.currentItem() is None
    assert not dialog.insert_button.isEnabled()
    dialog.results.setCurrentRow(1)
    assert dialog.insert_button.isEnabled()
    assert "CC BY 4.0" in dialog.credit.text()


def test_nincs_talalat_uzenet_segit(qapp, tmp_path):
    dialog = ImageSearchDialog(ImageService(Settings(), images_dir=tmp_path, providers=[]), "")
    dialog._on_results([])
    assert "saját képet" in dialog.status.text()


def test_valasztott_kep_forrasa_a_projektben_marad(window, photo, tmp_path, monkeypatch):
    class _Dialog:
        asset, chosen, query = ImageAsset(photo, 1, 1), FOUND, "leaf"

        def __init__(self, *_args):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def deleteLater(self):
            pass

    monkeypatch.setattr(main_window, "ImageSearchDialog", _Dialog)
    window._open_image_search()
    path = save_project(window.deck, Settings(), tmp_path / "p")
    photo.unlink()
    slide = load_project(path, images_root=tmp_path / "masik").deck.slides[0]
    assert (slide.image_author, slide.image_license, slide.image_title) == (
        "Anna", "CC BY 4.0", "Levél",
    )
    assert slide.layout is Layout.IMAGE_RIGHT
    assert (tmp_path / "masik" / "p").is_dir() and slide.image_path.startswith(str(tmp_path / "masik"))


def test_sajat_kep_behuzassal_es_kep_nelkul(window, photo):
    window.deck.slides[0].set_image("", source="pexels", author="Régi")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(photo))])
    assert main_window._dropped_image(mime) == QUrl.fromLocalFile(str(photo)).toLocalFile()
    window._use_image_file(main_window._dropped_image(mime))
    slide = window.deck.slides[0]
    assert slide.image_path and slide.layout is Layout.IMAGE_RIGHT
    assert not slide.image_author and not slide.image_source

    window.image_clear_button.click()
    assert not slide.image_path and slide.layout is Layout.CONTENT
    window._undo()
    assert window.deck.slides[0].image_path


def test_nem_kepfajl_nem_huzhato_be(qapp):
    mime = QMimeData()
    mime.setUrls([QUrl("https://a/1.jpg"), QUrl.fromLocalFile("C:/x/jegyzet.docx")])
    assert main_window._dropped_image(mime) == ""


def test_serult_sajat_kep_nem_valtoztat(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, title, text: shown.append(text))
    bad = tmp_path / "rossz.png"
    bad.write_bytes(b"x" * 500)
    before = window.deck.model_dump()
    window._use_image_file(str(bad))
    assert shown and window.deck.model_dump() == before
