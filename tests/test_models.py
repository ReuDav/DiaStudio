"""Pydantic modellek: aliasok, tisztítás, határok."""

from slidestudio.models import Deck, Layout, Slide, clean_bullets


def test_slide_aliasok_es_bullet_tisztitas():
    slide = Slide.model_validate(
        {
            "cim": "  # Történelem óra  ",
            "points": "• első pont\n- második pont\n3. harmadik pont",
            "image": "  history classroom ",
            "speaker_notes": "  Jegyzet  ",
            "elrendezes": "kép balra",
        }
    )

    assert slide.title == "Történelem óra"
    assert slide.bullets == ["első pont", "második pont", "harmadik pont"]
    assert slide.image_query == "history classroom"
    assert slide.notes == "Jegyzet"
    assert slide.layout is Layout.IMAGE_LEFT


def test_layout_aliasok():
    assert Slide(title="A", layout="image-left").layout is Layout.IMAGE_LEFT
    assert Slide(title="A", layout="Kép jobbra").layout is Layout.IMAGE_RIGHT
    assert Slide(title="A", layout="fejezet").layout is Layout.SECTION
    assert Slide(title="A", layout="ismeretlen dolog").layout is Layout.CONTENT


def test_bullet_hatarok_es_csonkitas():
    many = [f"pont {i}" for i in range(10)]
    slide = Slide(title="A", bullets=many)
    assert len(slide.bullets) == 6

    long_text = "szó " * 200
    slide = Slide(title="A", bullets=[long_text])
    assert len(slide.bullets[0]) <= 240
    assert slide.bullets[0].endswith("…")


def test_bullet_string_es_ures_elemek():
    assert clean_bullets("egy; kettő\n\n • három ") == ["egy", "kettő", "három"]
    assert clean_bullets([]) == []
    assert clean_bullets(None) == []
    assert clean_bullets(123) == []


def test_deck_aliasok_es_ures_deck():
    deck = Deck.model_validate(
        {
            "cim": "Fenntarthatóság",
            "alcim": "Rövid áttekintés",
            "diak": [
                {"cim": "Nyitó", "layout": "title"},
                {"title": "Miért fontos?", "content": ["kevesebb hulladék", "több újrahasznosítás"]},
            ],
        }
    )

    assert deck.title == "Fenntarthatóság"
    assert deck.subtitle == "Rövid áttekintés"
    assert len(deck.slides) == 2
    assert deck.slides[0].layout is Layout.TITLE
    assert deck.slides[1].bullets == ["kevesebb hulladék", "több újrahasznosítás"]

    empty = Deck.model_validate({"title": "Üres", "slides": []})
    assert len(empty.slides) == 1


def test_deck_elfogad_listat_es_string_diat():
    deck = Deck.model_validate(["Első dia", {"title": "Második"}])
    assert len(deck.slides) == 2
    assert deck.slides[0].title == "Első dia"


def test_ures_cim_helyettesitese():
    slide = Slide.model_validate({"title": "   ", "bullets": []})
    assert slide.title == "Cím nélküli dia"

    # Nem string cím sem töri el a modellt – szöveggé alakul.
    assert Slide(title=123, bullets=["ok"], layout="title").title == "123"


def test_image_path_megorzese():
    slide = Slide(title="Kép", image_path="assets/images/kep.webp", image_query="school")
    assert slide.image_path == "assets/images/kep.webp"


def test_notes_multiline_megorzese():
    slide = Slide(title="A", notes="első sor\nmásodik sor")
    assert slide.notes == "első sor\nmásodik sor"


def test_dia_szinek_es_kepillesztes():
    slide = Slide.model_validate(
        {
            "title": "Színes dia",
            "accent": "a4512f",
            "background": "#111",
            "image_fit": "befoglalás",
            "image_credit": "Fotós · Pexels",
        }
    )
    assert slide.accent == "#A4512F"
    assert slide.background == "#111111"
    assert str(slide.image_fit) == "contain"
    assert slide.image_credit == "Fotós · Pexels"


def test_ervenytelen_szin_alap_ertekesre_esik():
    slide = Slide(title="A", accent="not-a-color", background="piros")
    assert slide.accent == ""
    assert slide.background == ""
    assert str(Slide(title="A", image_fit="xyz").image_fit) == "cover"


def test_ket_hasab_elrendezes_aliasai():
    assert Slide(title="A", layout="két hasáb").layout is Layout.TWO_COLUMN
    assert Slide(title="A", layout="columns").layout is Layout.TWO_COLUMN


def test_deck_orakontextus_es_ellenorzo_kerdesek():
    deck = Deck.model_validate(
        {
            "title": "Fotoszintézis",
            "audience": "  9. évfolyam, biológia ",
            "lesson_minutes": "60",
            "purpose": "gyakorlás",
            "slides": [
                {
                    "title": "Bevezetés",
                    "questions": "Mi a fotoszintézis?\nHol történik?",
                }
            ],
        }
    )

    assert deck.audience == "9. évfolyam, biológia"
    assert deck.lesson_minutes == 60
    assert deck.purpose == "gyakorlas"
    assert deck.slides[0].questions == ["Mi a fotoszintézis?", "Hol történik?"]


def test_orakontextus_alapErtek_es_kerdes_hatar():
    deck = Deck(title="T", slides=[{"title": "A"}])
    assert deck.audience == ""
    assert deck.lesson_minutes == 45
    assert deck.purpose == "bemutato"

    assert Deck(title="T", slides=[{"title": "A"}], lesson_minutes=0).lesson_minutes == 45
    assert Deck(title="T", slides=[{"title": "A"}], purpose="ismeretlen").purpose == "bemutato"
    assert Deck(title="T", slides=[{"title": "A"}], purpose="ismétlés").purpose == "ismetles"

    many = Slide(title="A", questions=[f"kérdés {i}" for i in range(9)])
    assert len(many.questions) == 4


def test_kerdesek_valaszai():
    slide = Slide.model_validate(
        {
            "title": "Fotoszintézis",
            "questions": "Mi a fotoszintézis?\nHol történik?",
            "valaszok": "A növények cukortermelése.\nA kloroplasztiszban.",
        }
    )

    assert slide.answers == [
        "A növények cukortermelése.",
        "A kloroplasztiszban.",
    ]

    # Válasz nem maradhat kérdés nélkül, és legfeljebb annyi lehet, ahány kérdés.
    alone = Slide(title="A", answers=["magában álló válasz"])
    assert alone.answers == []

    extra = Slide(
        title="A",
        questions=["Egy?", "Kettő?"],
        answers=[f"válasz {i}" for i in range(6)],
    )
    assert extra.answers == ["válasz 0", "válasz 1"]


def test_dia_kezi_idokere_erteke():
    assert Slide(title="A").minutes == 0
    assert Slide(title="A", minutes="7").minutes == 7
    assert Slide(title="A", idokeret=12).minutes == 12
    assert Slide(title="A", minutes=-5).minutes == 0
    assert Slide(title="A", minutes="nem szam").minutes == 0
    assert Slide(title="A", minutes=500).minutes == 120


def test_kerdesbank_kijeloles_alapbol_minden():
    slide = Slide(title="A", questions=["Egy?", "Kettő?"], answers=["egy", "kettő"])
    assert slide.in_quiz == [True, True]
    assert slide.is_in_quiz(0) is True
    # Hiányzó jelölés = a kérdés a dolgozatba kerül.
    assert slide.is_in_quiz(5) is True

    selected = Slide(
        title="A",
        questions=["Egy?", "Kettő?"],
        in_quiz=[False, True],
    )
    assert selected.in_quiz == [False, True]
    assert selected.is_in_quiz(0) is False
    assert selected.is_in_quiz(1) is True

    # A jelölés-lista a kérdések számához igazodik.
    assert Slide(title="A", questions=["Egy?", "Kettő?"], in_quiz=[False]).in_quiz == [
        False,
        True,
    ]
    assert Slide(title="A", questions=["Egy?"], in_quiz=[False, True, True]).in_quiz == [
        False
    ]
    # Szöveges jelölés (pl. kézzel írt projekt) is elfogadott.
    assert Slide(title="A", questions=["Egy?", "Kettő?"], in_quiz="1, 0").in_quiz == [
        True,
        False,
    ]
    # Kérdés nélkül nincs értelmes jelölés.
    assert Slide(title="A", in_quiz=[True, False]).in_quiz == []
