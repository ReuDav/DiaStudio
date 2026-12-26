"""Projekt mentése/betöltése beágyazott képekkel."""

import base64
import json
import os
from pathlib import Path

import pytest

from slidestudio.config import Settings
from slidestudio.images import create_placeholder
from slidestudio.models import Deck, Layout, Slide
from slidestudio.project import (
    PROJECT_SUFFIX,
    ProjectError,
    clear_image_cache,
    list_project_summaries,
    load_project,
    project_fingerprint,
    read_project_summary,
    save_project,
    split_audience,
)
from slidestudio.templates.themes import get_theme


def _deck(image_path: str) -> Deck:
    return Deck(
        title="Hordozható projekt",
        subtitle="Mentés teszt",
        slides=[
            Slide(title="Nyitó", layout=Layout.TITLE),
            Slide(
                title="Képes dia",
                bullets=["első", "második"],
                layout=Layout.IMAGE_RIGHT,
                image_query="classroom",
                image_path=image_path,
                accent="#A4512F",
                background="#111111",
                image_fit="contain",
                image_credit="Teszt Fotós · Pexels",
            ),
        ],
    )


def test_projekt_kor_es_kep_beagyazas(tmp_path):
    image = create_placeholder(
        tmp_path / "foto.webp", get_theme("minimal-light"), label="iskola"
    )
    deck = _deck(str(image.path))

    destination = save_project(deck, Settings(ui_theme="studio-dark"), tmp_path / "projekt")
    assert destination.name.endswith(PROJECT_SUFFIX)
    payload = json.loads(destination.read_text(encoding="utf-8"))

    assert payload["app"] == "DiaStudio"
    assert len(payload["images"]) == 1
    assert "data" in payload["images"][0]
    assert payload["settings"]["ui_theme"] == "studio-dark"
    assert "PEXELS" not in destination.read_text(encoding="utf-8")


def test_projekt_visszatoltes_kepet_kiirja(tmp_path):
    image = create_placeholder(
        tmp_path / "foto.webp", get_theme("minimal-sand"), label="iskola"
    )
    deck = _deck(str(image.path))
    destination = save_project(deck, Settings(), tmp_path / "projekt.diastudio.json")

    loaded = load_project(destination, images_root=tmp_path / "kimenet")

    assert loaded.deck.title == "Hordozható projekt"
    assert len(loaded.deck.slides) == 2
    assert loaded.deck.slides[1].accent == "#A4512F"
    assert loaded.deck.slides[1].image_fit == "contain"
    assert loaded.deck.slides[1].image_credit == "Teszt Fotós · Pexels"
    restored = Path(loaded.deck.slides[1].image_path)
    assert restored.is_file()
    assert restored.parent == tmp_path / "kimenet" / "projekt"
    assert restored.read_bytes() == image.path.read_bytes()


def test_hianyzo_kep_nem_tori_el_a_betoltelt(tmp_path):
    deck = _deck(str(tmp_path / "nincs-ilyen.webp"))
    destination = save_project(deck, Settings(), tmp_path / "ures.diastudio.json")

    loaded = load_project(destination, images_root=tmp_path / "kimenet")
    assert loaded.deck.slides[1].image_path == ""


def test_ismetelt_mentes_nem_olvassa_ujra_a_kepet(tmp_path, monkeypatch):
    """A kép base64-je gyorsítótárazódik, így a 30 mp-es mentés olcsó marad."""
    clear_image_cache()
    image = tmp_path / "foto.webp"
    image.write_bytes(b"kep-adat" * 300)
    deck = _deck(str(image))
    settings = Settings()

    reads: list[Path] = []
    original = Path.read_bytes

    def counting(self: Path) -> bytes:
        reads.append(self)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", counting)

    save_project(deck, settings, tmp_path / "elso.diastudio.json")
    save_project(deck, settings, tmp_path / "masodik.diastudio.json")

    assert reads.count(image) == 1
    payload = json.loads((tmp_path / "masodik.diastudio.json").read_text("utf-8"))
    assert len(payload["images"]) == 1
    assert payload["images"][0]["data"]


def test_projekt_ujjlenyomat_csak_valtozasra_valtozik(tmp_path):
    deck = _deck("")
    settings = Settings()
    first = project_fingerprint(deck, settings)

    same = _deck("")
    assert project_fingerprint(same, settings) == first

    deck.slides[0].title = "Más cím"
    assert project_fingerprint(deck, settings) != first

    assert project_fingerprint(same, Settings(theme="minimal-sand")) != first


def test_ervenytelen_fajl_hibat_dob(tmp_path):
    bad = tmp_path / "rossz.diastudio.json"
    bad.write_text("{ez nem json", encoding="utf-8")
    with pytest.raises(ProjectError):
        load_project(bad)

    other = tmp_path / "mas.json"
    other.write_text('{"title": "x"}', encoding="utf-8")
    with pytest.raises(ProjectError):
        load_project(other)


def test_kozonseg_szetvalasztasa():
    assert split_audience("9. évfolyam, biológia") == ("9. évfolyam", ("biológia",))
    assert split_audience("biológia, 10. osztály") == ("10. osztály", ("biológia",))
    assert split_audience("11.") == ("11.", ())
    assert split_audience("matematika; fizika") == ("", ("matematika", "fizika"))
    assert split_audience("") == ("", ())


def test_legutobbi_projektek_listaja_szurheto_adatokkal(tmp_path):
    cells = Deck(
        title="Sejtek",
        audience="9. évfolyam, biológia",
        slides=[{"title": "A"}, {"title": "B"}],
    )
    functions = Deck(
        title="Függvények",
        audience="10. osztály, matematika",
        slides=[{"title": "A"}],
    )
    first = save_project(cells, Settings(), tmp_path / "sejtek.diastudio.json")
    second = save_project(functions, Settings(), tmp_path / "fuggvenyek.diastudio.json")
    save_project(
        Deck(title="Autosave", slides=[{"title": "A"}]),
        Settings(),
        tmp_path / "autosave.diastudio.json",
    )
    os.utime(first, (1_600_000_000, 1_600_000_000))
    os.utime(second, (1_700_000_000, 1_700_000_000))

    summaries = list_project_summaries(tmp_path)
    assert [summary.title for summary in summaries] == ["Függvények", "Sejtek"]
    assert summaries[1].audience == "9. évfolyam, biológia"
    assert (summaries[1].grade, summaries[1].subjects) == ("9. évfolyam", ("biológia",))
    assert summaries[1].slide_count == 2
    assert summaries[1].modified == 1_600_000_000

    assert read_project_summary(first) is not None
    bad = tmp_path / "rossz.diastudio.json"
    bad.write_text("{ez nem json", encoding="utf-8")
    assert read_project_summary(bad) is None
    assert list_project_summaries(tmp_path) == summaries


def test_kerdesbank_kijeloles_tulel_a_mentest(tmp_path):
    deck = _deck("")
    deck.slides[0].questions = ["Első kérdés?", "Második kérdés?"]
    deck.slides[0].answers = ["Első válasz.", "Második válasz."]
    deck.slides[0].in_quiz = [False, True]
    destination = save_project(deck, Settings(), tmp_path / "kijeloles.diastudio.json")

    loaded = load_project(destination, images_root=tmp_path / "kimenet")
    slide = loaded.deck.slides[0]

    assert slide.questions == ["Első kérdés?", "Második kérdés?"]
    assert slide.answers == ["Első válasz.", "Második válasz."]
    assert slide.in_quiz == [False, True]
    assert slide.is_in_quiz(0) is False


def test_elozo_formatumu_projekt_kepe_es_forrasa_megmarad(tmp_path):
    """Az 1-es formátum Unsplash-képpel: a szolgáltató megszűnt, az adat nem veszhet el."""
    image = b"RIFF" + bytes(200)
    source = tmp_path / "regi.diastudio.json"
    slide = {
        "title": "Régi dia",
        "bullets": ["egy"],
        "layout": "image_right",
        "image_path": "C:/masik/gep/kep.webp",
        "image_ref": 0,
        "image_url": "https://images.unsplash.com/photo-1",
        "image_source": "unsplash",
        "image_author": "Régi Fotós",
        "image_page_url": "https://unsplash.com/photos/1",
    }
    payload = {
        "app": "DiaStudio",
        "version": 1,
        "deck": {"title": "Régi", "slides": [slide]},
        "images": [{"name": "kep.webp", "data": base64.b64encode(image).decode()}],
    }
    source.write_text(json.dumps(payload), encoding="utf-8")

    first = load_project(source, images_root=tmp_path / "a")
    assert first.warnings == []
    again = load_project(
        save_project(first.deck, Settings(), tmp_path / "uj"), images_root=tmp_path / "b"
    )
    for loaded in (first.deck.slides[0], again.deck.slides[0]):
        assert Path(loaded.image_path).read_bytes() == image
        assert loaded.image_author == "Régi Fotós" and loaded.image_source == "unsplash"
        assert loaded.image_url == slide["image_url"]
        assert loaded.state == "", "a régi dia kész, nem vázlat"
