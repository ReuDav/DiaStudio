"""Regresszió: a mentés, visszavonás és export nem írhatja át a tanár szövegét."""

from pathlib import Path

import pytest

from slidestudio.config import Settings
from slidestudio.models import (
    Deck,
    Slide,
    clean_bullets,
    parse_answer_lines,
    parse_bullet_lines,
    remap_quiz_flags,
)
from slidestudio.project import load_project, save_project

BULLETS = [
    "19. század elején",
    "-5 °C alatt megfagy",
    "3.5 liter víz",
    "„Van-e most is bárd?”",
    "5. pont",
    "6. pont",
    "7. pont",
    "hosszú " * 60 + "vége",
]


def _typed_deck() -> Deck:
    """Úgy töltjük ki, ahogy a szerkesztő: mezőnkénti értékadással."""
    deck = Deck(title="T", slides=[Slide(title="A")])
    slide = deck.slides[0]
    slide.title = "-40 fok: hol egyezik a két skála?"
    slide.bullets = list(BULLETS)
    slide.questions = [f"Kérdés {i}?" for i in range(1, 7)]
    slide.answers = ["", "A második válasza"]
    slide.in_quiz = [True, False, True, True, True, True]
    return deck


def _assert_same(deck: Deck) -> None:
    slide = deck.slides[0]
    assert slide.title == "-40 fok: hol egyezik a két skála?"
    assert slide.bullets == BULLETS
    assert len(slide.questions) == 6
    assert slide.answers == ["", "A második válasza"]
    assert slide.in_quiz[:2] == [True, False]


def test_masolat_es_visszavonas_megorzi_a_szoveget():
    # A model_copy_deep az export, a háttér-mentés és a kérdésbank alapja is.
    _assert_same(_typed_deck().model_copy_deep())


def test_projekt_kor_megorzi_a_szoveget(tmp_path):
    path = save_project(_typed_deck(), Settings(), tmp_path / "p")
    _assert_same(load_project(path, images_root=tmp_path / "ki").deck)


def test_hatvannal_tobb_dia_sem_vesz_el(tmp_path):
    deck = Deck(title="T", slides=[Slide(title="A")])
    deck.slides = [Slide(title=f"Dia {i}") for i in range(70)]
    path = save_project(deck, Settings(), tmp_path / "p")
    assert len(load_project(path, images_root=tmp_path / "ki").deck.slides) == 70


def test_ai_valaszbol_csak_a_valodi_sorszam_tunik_el():
    assert clean_bullets(["19. század", "-5 °C", "3.5 liter"]) == [
        "19. század",
        "-5 °C",
        "3.5 liter",
    ]
    assert clean_bullets(["1. első", "2. második"]) == ["első", "második"]


@pytest.mark.parametrize("second", ["kep.webp", "KEP.webp"])
def test_ket_kulonbozo_kep_azonos_nevvel(tmp_path, second):
    paths = []
    for folder, name, data in (("a", "kep.webp", b"egy"), ("b", second, b"ketto")):
        path = tmp_path / folder / name
        path.parent.mkdir()
        path.write_bytes(data)
        paths.append(str(path))
    deck = Deck(title="T", slides=[Slide(title=p, image_path=p) for p in paths])

    saved = save_project(deck, Settings(), tmp_path / "p")
    loaded = load_project(saved, images_root=tmp_path / "ki").deck

    assert [Path(s.image_path).read_bytes() for s in loaded.slides] == [b"egy", b"ketto"]


def test_serult_kep_nem_mappara_mutat(tmp_path):
    image = tmp_path / "kep.webp"
    image.write_bytes(b"adat")
    deck = Deck(title="T", slides=[Slide(title="A", image_path=str(image))])
    saved = save_project(deck, Settings(), tmp_path / "p")
    saved.write_text(saved.read_text("utf-8").replace('"data": "', '"adat": "'), "utf-8")
    image.unlink()

    assert load_project(saved, images_root=tmp_path / "ki").deck.slides[0].image_path == ""


def test_megszakadt_mentes_nem_rontja_el_a_regit(tmp_path, monkeypatch):
    deck = _typed_deck()
    path = save_project(deck, Settings(), tmp_path / "p")
    before = path.read_bytes()
    original = Path.write_text

    def half_written(self, text, *args, **kwargs):
        original(self, text[:50], *args, **kwargs)
        raise OSError("megtelt a lemez")

    monkeypatch.setattr(Path, "write_text", half_written)
    with pytest.raises(OSError):
        save_project(deck, Settings(), path)

    assert path.read_bytes() == before
    assert list(tmp_path.glob("*.tmp")) == []


def test_szerkesztomezo_sorai():
    assert parse_bullet_lines("- egy\n• kettő\n\n-5 °C\n19. század") == [
        "egy",
        "kettő",
        "-5 °C",
        "19. század",
    ]
    assert len(parse_bullet_lines("\n".join(f"sor {i}" for i in range(12)))) == 12
    assert parse_answer_lines("\nmásodik\n\n", 3) == ["", "második"]


def test_dolgozat_jeloles_a_kerdest_koveti():
    assert remap_quiz_flags(["A?", "B?"], [True, False], ["B?"]) == [False]
    assert remap_quiz_flags(["A?", "B?"], [True, False], ["A?", "B2?"]) == [True, False]
