"""Az export előtti ellenőrzés szabályai."""

from slidestudio.models import Deck, Layout, Slide
from slidestudio.quality import check_deck, missing_answer_indexes, plan_summary


def _keys(deck: Deck) -> list[str]:
    return [issue.key for issue in check_deck(deck)]


def test_tiszta_diasor_hibatlan():
    deck = Deck(
        title="Fotoszintézis",
        lesson_minutes=45,
        slides=[
            Slide(title="Nyitó", layout=Layout.TITLE),
            Slide(
                title="Folyamat",
                bullets=["Fény", "Víz", "Cukor"],
                notes="Beszédfolyam a folyamatról.",
                questions=["Mi keletkezik?"],
                answers=["Cukor és oxigén."],
            ),
            Slide(title="Köszönöm", layout=Layout.CLOSING),
        ],
    )

    assert check_deck(deck) == []


def test_ures_dia_es_kep_nelkuli_kepelrendezes():
    deck = Deck(
        title="T",
        slides=[
            Slide(title="Nyitó", layout=Layout.TITLE),
            Slide(title="Képes dia", layout=Layout.IMAGE_RIGHT),
            Slide(title="Tartalom", bullets=["pont"], notes="jegyzet"),
        ],
    )

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["empty", "missing_image", "missing_notes"]
    assert [issue.slide_index for issue in issues] == [1, 1, 1]
    assert "üres" in issues[0].message
    assert "kép" in issues[1].message


def test_csak_interneten_levo_kep_hianyzonak_szamit():
    """Az export már nem tölt le semmit, ezért a puszta internetcím nem elég."""
    deck = Deck(
        title="T",
        slides=[
            Slide(
                title="Képes dia",
                layout=Layout.IMAGE_LEFT,
                bullets=["pont"],
                notes="jegyzet",
                image_url="https://images.unsplash.com/photo-1?w=1200",
            )
        ],
    )

    assert [issue.key for issue in check_deck(deck)] == ["missing_image"]


def test_valasz_nelkuli_kerdes():
    slide = Slide(
        title="Kérdések",
        bullets=["pont"],
        notes="jegyzet",
        questions=["Első?", "Második?", "Harmadik?"],
        answers=["Csak az első válasza.", "A második válasza."],
    )
    deck = Deck(title="T", slides=[slide])

    assert missing_answer_indexes(slide) == [2]
    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["missing_answer"]
    assert issues[0].slide_index == 0
    assert "3. kérdés" in issues[0].message

    # Ha egyáltalán nincs válaszlista, minden kérdés hiányos.
    bare = Slide(title="A", questions=["Egy?", "Kettő?"])
    assert missing_answer_indexes(bare) == [0, 1]


def test_jegyzet_nelkuli_dia():
    deck = Deck(
        title="T",
        slides=[
            Slide(title="Tartalom", bullets=["pont"]),
            Slide(title="Másik", bullets=["pont"], notes="   "),
        ],
    )

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["missing_notes", "missing_notes"]
    assert [issue.slide_index for issue in issues] == [0, 1]

    # A keret-diak (cím, zárás, fejezet) jegyzet nélkül is rendben vannak.
    frame_only = Deck(
        title="T",
        slides=[
            Slide(title="Nyitó", layout=Layout.TITLE),
            Slide(title="Fejezet", layout=Layout.SECTION),
            Slide(title="Zárás", layout=Layout.CLOSING),
        ],
    )
    assert check_deck(frame_only) == []


def test_idokeret_tullepese():
    deck = Deck(
        title="Hosszú anyag",
        lesson_minutes=5,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(8)
        ],
    )

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["over_time"]
    assert issues[0].slide_index == -1
    assert "8 perc" in issues[0].message
    assert "5 perc" in issues[0].message


def test_idokeret_tullepese_kezi_idokeretek_miatt():
    deck = Deck(
        title="Kézi időkeretek",
        lesson_minutes=20,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(4)
        ],
    )
    deck.slides[0].minutes = 25

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["over_time"]
    message = issues[0].message
    assert "kézi időkeretek (25 perc)" in message
    assert "a terv 25 perc" in message
    assert "5 perccel több" in message
    assert "20 perces órakeretnél" in message


def test_idokeret_tullepese_a_minimum_percek_miatt():
    # Nincs kézi időkeret: a szabad diák minimum 1 perce növeli a tervet.
    deck = Deck(
        title="Minimum percek",
        lesson_minutes=8,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(9)
        ],
    )

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["over_time"]
    message = issues[0].message
    assert "9 szabad dia minimum 1 perce" in message
    assert "a terv 9 perc" in message
    assert "1 perccel több" in message
    assert "8 perces órakeretnél" in message

    # Egy kézi érték mellett is a minimum percek a túllépés oka.
    deck.slides[0].minutes = 4
    message = check_deck(deck)[0].message
    assert "8 szabad dia minimum 1 perce" in message
    assert "a terv 12 perc" in message
    assert "4 perccel több" in message


def test_idokeret_hataron_nincs_figyelmeztetes():
    deck = Deck(
        title="Pontos",
        lesson_minutes=3,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(3)
        ],
    )

    assert check_deck(deck) == []


def test_ures_diasor_nem_hibazik():
    deck = Deck(title="Üres")
    assert check_deck(deck) == []


def test_idokeret_terv_felirat():
    deck = Deck(
        title="Terv",
        lesson_minutes=20,
        slides=[
            {"title": f"Dia {index}", "bullets": ["pont"], "notes": "jegyzet"}
            for index in range(4)
        ],
    )

    # Pontosan kitöltött óra: nincs jelzés.
    assert plan_summary(deck) == ("Terv: 20 / 20 perc", False)

    # A kézi időkeret túllépi az órát: a felirat és a jelző is követi.
    deck.slides[0].minutes = 25
    assert plan_summary(deck) == ("Terv: 25 / 20 perc – 5 perccel több", True)

    # Az órakeret emelése megszünteti a jelzést; a maradék a szabad diáké.
    deck.lesson_minutes = 30
    assert plan_summary(deck) == ("Terv: 30 / 30 perc", False)
