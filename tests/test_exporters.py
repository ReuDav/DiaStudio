"""Füsttesztek mindhárom exportálóra."""

from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from slidestudio.exporters import (
    build_quiz,
    export_handout,
    export_html,
    export_package,
    export_pdf,
    export_pptx,
    export_quiz,
    question_count,
    quiz_filenames,
    selected_question_count,
    slide_minutes,
)
import slidestudio.exporters.handout_exporter as handout_exporter
import slidestudio.exporters.quiz_exporter as quiz_exporter
from slidestudio.credits import with_credits
from slidestudio.images import create_placeholder
from slidestudio.models import Deck, Layout, Slide
from slidestudio.quality import check_deck
from slidestudio.templates.themes import get_theme

THEME = get_theme("minimal-sand")


def _make_image(path: Path) -> str:
    asset = create_placeholder(path, THEME, label="classroom students")
    return str(asset.path)


@pytest.fixture()
def deck(tmp_path):
    image_path = _make_image(tmp_path / "kep.webp")
    return Deck(
        title="Minimalista <teszt>",
        subtitle="Export füstteszt",
        author="DiaStudio",
        slides=[
            Slide(title="Minimalista teszt", layout=Layout.TITLE, notes="Nyitó jegyzet"),
            Slide(
                title="Tartalom",
                bullets=["Első pont", "Második pont", "Harmadik pont"],
                layout=Layout.CONTENT,
                notes="Beszédfolyam",
            ),
            Slide(
                title="Képes dia",
                bullets=["Rövid pont"],
                layout=Layout.IMAGE_RIGHT,
                image_query="classroom",
                image_path=image_path,
            ),
            Slide(title="Köszönöm a figyelmet", layout=Layout.CLOSING),
        ],
    )


@pytest.fixture()
def html_export(monkeypatch):
    """WeasyPrint helyett HTML készül, így a tananyag-csomag tartalma olvasható."""

    def unavailable(document, destination):
        return "A weasyprint nincs telepítve (teszt)"

    monkeypatch.setattr(handout_exporter, "write_pdf", unavailable)
    monkeypatch.setattr(quiz_exporter, "write_pdf", unavailable)


def test_html_export_onallo_dokumentum(deck, tmp_path):
    result = export_html(deck, tmp_path / "diasor", THEME)

    assert result.path.suffix == ".html"
    text = result.path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in text
    assert "Minimalista &lt;teszt&gt;" in text
    assert text.count('class="slide ') == 4
    assert "data:image/webp;base64," in text
    assert "@media print" in text


def _internet_image(deck) -> Slide:
    slide = deck.slides[2]
    slide.set_image(
        slide.image_path,
        url="https://images.example.org/leaf.jpg",
        source="wikimedia",
        author="Fotós <Anna>",
        page_url="https://commons.wikimedia.org/?curid=1",
        title="Zöld levél",
        license="CC BY-SA 4.0",
        license_url="https://creativecommons.org/licenses/by-sa/4.0/",
    )
    return slide


def test_html_export_a_helyi_kepet_hasznalja_sosem_az_internetet(deck, tmp_path):
    slide = _internet_image(deck)
    text = export_html(deck, tmp_path / "a.html", THEME).path.read_text(encoding="utf-8")
    assert "images.example.org" not in text
    assert text.count('src="data:image/') == 1

    slide.image_path = ""
    text = export_html(deck, tmp_path / "b.html", THEME).path.read_text(encoding="utf-8")
    assert "<img" not in text


def test_forraslista_az_utolso_dian(deck, tmp_path):
    _internet_image(deck)
    count = len(deck.slides)

    text = export_html(deck, tmp_path / "a.html", THEME).path.read_text(encoding="utf-8")
    assert "Képek forrása" in text and "Fotós &lt;Anna&gt;" in text
    assert '<a href="https://commons.wikimedia.org/?curid=1">' in text

    slides = Presentation(str(export_pptx(deck, tmp_path / "a.pptx", THEME).path)).slides
    last = " ".join(s.text_frame.text for s in slides[count].shapes if s.has_text_frame)
    for part in ("3. dia", "Zöld levél", "Fotós <Anna>", "CC BY-SA 4.0", "curid=1"):
        assert part in last
    assert "licenses/by-sa/4.0" in slides[count].notes_slide.notes_text_frame.text

    export_pdf(deck, tmp_path / "a.pdf", THEME)
    assert len(deck.slides) == count, "az export nem módosíthatja a diasort"


def test_sajat_kephez_nem_keszul_forraslista(deck):
    assert with_credits(deck) is deck


def test_forraslista_tobb_diara_oszlik_es_osszevonja_az_azonos_kepet(deck):
    source = _internet_image(deck)
    copies = [source.model_copy(deep=True) for _ in range(9)]
    for number, slide in enumerate(copies):
        slide.image_author = f"Fotós {number // 2}"
    listed = with_credits(Deck(title="T", slides=copies)).slides[9:]
    assert [len(slide.bullets) for slide in listed] == [4, 1]
    assert listed[0].bullets[0].startswith("1., 2. dia: ")


def test_regi_projekt_kepenek_forrasa_megmarad(deck):
    slide = deck.slides[2]
    slide.set_image(slide.image_path, source="unsplash", author="Régi Fotós", url="https://x")
    assert "Régi Fotós, Unsplash" in with_credits(deck).slides[-1].bullets[0]
    slide.set_image(slide.image_path, credit="Fotós · Pixabay")
    assert "Fotós · Pixabay" in with_credits(deck).slides[-1].bullets[0]


def test_pptx_export_diakok_es_jegyzet(deck, tmp_path):
    result = export_pptx(deck, tmp_path / "diasor.pptx", THEME)

    presentation = Presentation(str(result.path))
    assert len(presentation.slides) == len(deck.slides)
    assert presentation.slides[1].notes_slide.notes_text_frame.text == "Beszédfolyam"
    assert any(
        shape.shape_type == MSO_SHAPE_TYPE.PICTURE
        for shape in presentation.slides[2].shapes
    )


def test_pdf_export_fejlec_es_meret(deck, tmp_path):
    result = export_pdf(deck, tmp_path / "diasor.pdf", THEME)

    data = result.path.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 2000
    assert result.engine in {"weasyprint", "pillow"}
    if result.engine == "pillow":
        assert "weasyprint" in result.note.lower() or "WeasyPrint" in result.note


def test_hianyzo_kep_nem_tori_el_az_exportot(deck, tmp_path):
    deck.slides[2].image_path = str(tmp_path / "nincs-ilyen.webp")

    export_html(deck, tmp_path / "hianyzo.html", THEME)
    export_pptx(deck, tmp_path / "hianyzo.pptx", THEME)
    export_pdf(deck, tmp_path / "hianyzo.pdf", THEME)

    assert (tmp_path / "hianyzo.html").stat().st_size > 1000
    assert (tmp_path / "hianyzo.pptx").stat().st_size > 1000
    assert (tmp_path / "hianyzo.pdf").stat().st_size > 1000


def test_ket_hasab_es_egyedi_szinek(tmp_path):
    deck = Deck(
        title="Színek",
        slides=[
            Slide(
                title="Két hasáb",
                bullets=["első", "második", "harmadik", "negyedik"],
                layout=Layout.TWO_COLUMN,
                accent="#A4512F",
                background="#101418",
            )
        ],
    )

    html = export_html(deck, tmp_path / "szinek.html", THEME)
    text = html.path.read_text(encoding="utf-8")
    assert 'class="columns"' in text
    assert "--bg:#101418" in text
    assert "--accent:#A4512F" in text
    assert text.count('class="slide ') == 1

    export_pptx(deck, tmp_path / "szinek.pptx", THEME)
    export_pdf(deck, tmp_path / "szinek.pdf", THEME)
    assert (tmp_path / "szinek.pptx").stat().st_size > 1000
    assert (tmp_path / "szinek.pdf").read_bytes().startswith(b"%PDF-")


def test_kep_befoglalas_illesztes(deck, tmp_path):
    deck.slides[2].image_fit = "contain"
    result = export_pptx(deck, tmp_path / "contain.pptx", THEME)
    presentation = Presentation(str(result.path))
    pictures = [
        shape
        for shape in presentation.slides[2].shapes
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE
    ]
    assert pictures
    picture = pictures[0]
    assert (picture.crop_left + picture.crop_right + picture.crop_top + picture.crop_bottom) == 0


def test_idokeret_eloszlas(deck):
    minutes = slide_minutes(deck)
    assert len(minutes) == len(deck.slides)
    assert sum(minutes) == deck.lesson_minutes
    assert all(value >= 1 for value in minutes)


def test_idokeret_ures_diasor():
    # A Deck mindig legalább egy diát validál, de a listát futás közben is
    # ki lehet üríteni (a szerkesztő törlés-védelme ellenére is legyen védve).
    deck = Deck(title="Üres", lesson_minutes=45, slides=[])
    deck.slides = []
    assert slide_minutes(deck) == []


def test_idokeret_kezi_felulirasa(deck):
    deck.lesson_minutes = 40
    deck.slides[1].minutes = 12

    minutes = slide_minutes(deck)
    assert minutes[1] == 12
    assert sum(minutes) == 40
    assert all(value >= 1 for value in minutes)

    # Több felülírt dia: a maradék a többi közt oszlik el.
    deck.slides[2].minutes = 6
    minutes = slide_minutes(deck)
    assert (minutes[1], minutes[2]) == (12, 6)
    assert minutes[0] >= 1 and minutes[3] >= 1
    assert sum(minutes) == 40


def test_idokeret_felulirasa_tobb_mint_az_ora(deck):
    deck.lesson_minutes = 10
    deck.slides[0].minutes = 8
    deck.slides[1].minutes = 8

    minutes = slide_minutes(deck)
    assert minutes[:2] == [8, 8]
    assert minutes[2] == 0 and minutes[3] == 0
    assert sum(minutes) == 16
    assert all(value >= 0 for value in minutes)


def test_idokeret_keves_maradek_minden_szabad_dia_egy_perc():
    # 8 perces óra, egy 4 perces kézi dia: 4 perc marad 5 szabad diára.
    # Ilyenkor a szabad diák nem kaphatnak 0 percet, mindegyik 1 percet kap,
    # így a terv 9 percre nő, és az export előtti ellenőrzés jelzi a túllépést.
    deck = Deck(
        title="Szűk órakeret",
        lesson_minutes=8,
        slides=[Slide(title=f"Dia {index}", bullets=["Pont"]) for index in range(6)],
    )
    deck.slides[0].minutes = 4

    minutes = slide_minutes(deck)
    assert minutes[0] == 4
    assert minutes[1:] == [1, 1, 1, 1, 1]
    assert sum(minutes) == 9


def test_idokeret_teljes_tullepes_kezi_ertekekkel(deck):
    # A kézi értékek együtt már túllépik az órát: a szabad diák 0 percet kapnak,
    # a kézi értékek változatlanul megmaradnak.
    deck.lesson_minutes = 10
    deck.slides[0].minutes = 10
    deck.slides[1].minutes = 5

    minutes = slide_minutes(deck)
    assert minutes == [10, 5, 0, 0]

    # Pontosan kitöltött óra: nem marad idő a szabad diákra sem.
    deck.slides[1].minutes = 0
    assert slide_minutes(deck) == [10, 0, 0, 0]


def test_idokeret_kezi_felulirasa_export_ellenorzest_jelez():
    # A kézi értékek együtt túllépik az órakeretet: az elosztás megtartja őket,
    # az export előtti ellenőrzés pedig ugyanerre az ``over_time``-ra figyelmeztet.
    deck = Deck(
        title="Túl hosszú óra",
        lesson_minutes=20,
        slides=[
            Slide(title="Nyitó", layout=Layout.TITLE),
            Slide(title="Első", bullets=["pont"], notes="jegyzet"),
            Slide(title="Második", bullets=["pont"], notes="jegyzet"),
            Slide(title="Köszönöm", layout=Layout.CLOSING),
        ],
    )
    deck.slides[1].minutes = 15
    deck.slides[2].minutes = 10

    minutes = slide_minutes(deck)
    assert minutes == [0, 15, 10, 0]
    assert sum(minutes) == 25

    issues = check_deck(deck)
    assert [issue.key for issue in issues] == ["over_time"]
    assert "25 perc" in issues[0].message
    assert "20 perc" in issues[0].message


def test_idokeret_kezi_ertek_a_tananyag_exportban(deck, tmp_path):
    deck.slides[1].minutes = 9
    result = export_handout(deck, tmp_path / "ora.html", teacher=True)

    text = result.path.read_text(encoding="utf-8")
    assert "~9 perc" in text


def test_tananyag_export_tanar_es_diak(deck, tmp_path):
    deck.slides[1].questions = ["Mi az első pont?", "Miért fontos?"]
    deck.slides[1].answers = ["Az első pont a bevezetés.", "Mert erre épül a többi."]

    teacher = export_handout(deck, tmp_path / "tanar.html", teacher=True)
    student = export_handout(deck, tmp_path / "diak.html", teacher=False)

    assert teacher.path.suffix == ".html"
    teacher_text = teacher.path.read_text(encoding="utf-8")
    student_text = student.path.read_text(encoding="utf-8")

    assert "Tanári forgatókönyv" in teacher_text
    assert "Beszédfolyam" in teacher_text
    assert "Beszédfolyam" not in student_text
    assert "Tanulói kivonat" in student_text
    assert "Mi az első pont?" in student_text
    # A válaszok csak a tanári forgatókönyvben jelennek meg.
    assert "Az első pont a bevezetés." in teacher_text
    assert "Válasz:" in teacher_text
    assert "Az első pont a bevezetés." not in student_text
    assert 'class="answer"' in student_text
    assert 'class="ans"' not in student_text
    assert "Minimalista &lt;teszt&gt;" in teacher_text
    assert "@page" in student_text


def test_tananyag_csomag_egy_mappaba(deck, tmp_path, html_export):
    deck.slides[1].questions = ["Mi az első pont?"]
    deck.slides[1].answers = ["Az első pont a bevezetés."]

    results = export_package(deck, tmp_path / "csomag", THEME)

    assert len(results) == 5
    assert all(result.path.is_file() for result in results)
    names = [result.path.name for result in results]
    assert any(name.endswith(".pptx") for name in names)
    assert any("tanari-jegyzet" in name for name in names)
    assert any("tanulo-kivonat" in name for name in names)

    quiz = next(result for result in results if "kerdesbank-tanar" in result.path.name)
    text = quiz.path.read_text(encoding="utf-8")
    assert "Mi az első pont?" in text
    assert "Az első pont a bevezetés." in text

    student = next(result for result in results if "kerdesbank-tanulo" in result.path.name)
    student_text = student.path.read_text(encoding="utf-8")
    assert "Mi az első pont?" in student_text
    assert "Az első pont a bevezetés." not in student_text


def _quiz_deck() -> Deck:
    return Deck(
        title="Sejtek <dolgozat>",
        subtitle="Biológia",
        audience="9. évfolyam, biológia",
        slides=[
            Slide(
                title="Bevezetés",
                questions=["Mi a sejt?", "Mi a sejtmembrán?"],
                answers=["A legkisebb élő egység.", "Határoló hártya."],
            ),
            Slide(
                title="Sejtszervecskék",
                questions=["Melyik termel energiát?"],
                answers=["A mitokondrium."],
            ),
            Slide(title="Nincs kérdés"),
        ],
    )


def test_kerdesbank_tanari_es_tanuloi_peldany():
    deck = _quiz_deck()
    assert question_count(deck) == 3

    teacher = build_quiz(deck, teacher=True)
    student = build_quiz(deck, teacher=False)

    assert "Sejtek &lt;dolgozat&gt;" in teacher
    assert "Mi a sejt?" in teacher
    assert "A legkisebb élő egység." in teacher
    assert "A mitokondrium." in teacher
    assert teacher.count("Válasz:") == 3
    assert 'class="lines"' not in teacher
    assert 'class="fields"' not in teacher
    assert "Kérdésbank · tanári példány" in teacher

    assert "Mi a sejt?" in student
    assert "Melyik termel energiát?" in student
    assert "A legkisebb élő egység." not in student
    assert "A mitokondrium." not in student
    assert "Válasz:" not in student
    assert 'class="lines"' in student
    assert 'class="fields"' in student
    assert "Kérdésbank · tanulói példány" in student
    # A diák között folyamatos a kérdések számozása.
    assert 'value="3"' in student
    # A harmadik, kérdés nélküli dia nem kap szakaszt.
    assert teacher.count('<section class="slide">') == 2


def test_kerdesbank_kijeloles_szuri_a_dolgozatot():
    deck = _quiz_deck()
    deck.slides[0].in_quiz = [False, True]

    assert question_count(deck) == 3
    assert selected_question_count(deck) == 2

    teacher = build_quiz(deck, teacher=True)
    student = build_quiz(deck, teacher=False)

    # A kikapcsolt kérdés – és a válasza – egyik példányban sem szerepel.
    assert "Mi a sejt?" not in teacher
    assert "Mi a sejt?" not in student
    assert "A legkisebb élő egység." not in teacher
    assert "Mi a sejtmembrán?" in teacher
    assert "Mi a sejtmembrán?" in student
    assert teacher.count("Válasz:") == 2
    # A megmaradó kérdések folyamatosan számozódnak.
    assert 'value="1"' in teacher
    assert 'value="2"' in teacher
    assert 'value="3"' not in teacher
    assert "1 kihagyva" in teacher


def test_kerdesbank_minden_kikapcsolva():
    deck = _quiz_deck()
    for slide in deck.slides:
        slide.in_quiz = [False] * len(slide.questions)

    assert question_count(deck) == 3
    assert selected_question_count(deck) == 0
    document = build_quiz(deck, teacher=False)
    assert "nincs bejelölt kérdés" in document
    assert '<section class="slide">' not in document


def test_tananyag_csomag_a_valogatast_hasznalja(deck, tmp_path, html_export):
    deck.slides[1].questions = ["Mi az első pont?", "Mi a második?"]
    deck.slides[1].answers = ["Az első pont a bevezetés.", "A második pont a folytatás."]
    deck.slides[1].in_quiz = [False, True]

    results = export_package(deck, tmp_path / "csomag", THEME)
    quiz = next(result for result in results if "kerdesbank-tanar" in result.path.name)
    text = quiz.path.read_text(encoding="utf-8")

    assert "Mi az első pont?" not in text
    assert "Az első pont a bevezetés." not in text
    assert "Mi a második?" in text
    assert "A második pont a folytatás." in text


def test_kerdesbank_ures_diasor():
    deck = Deck(title="Üres")
    assert question_count(deck) == 0
    for teacher in (True, False):
        document = build_quiz(deck, teacher=teacher)
        assert "még nincsenek ellenőrző kérdések" in document
        assert '<section class="slide">' not in document


def test_kerdesbank_export_fajlba(tmp_path):
    deck = _quiz_deck()
    teacher_pdf = export_quiz(deck, tmp_path / "dolgozat.pdf", teacher=True)
    student_html = export_quiz(deck, tmp_path / "dolgozat-tanulo.html", teacher=False)

    assert teacher_pdf.path.suffix in {".pdf", ".html"}
    if teacher_pdf.path.suffix == ".html":
        assert "weasyprint" in teacher_pdf.note.lower()
    assert teacher_pdf.path.stat().st_size > 0

    text = student_html.path.read_text(encoding="utf-8")
    assert "Mi a sejt?" in text
    assert "A legkisebb élő egység." not in text
    assert "@page" in text

    tanar_name, tanulo_name = quiz_filenames(deck)
    assert tanar_name.endswith("-kerdesbank-tanar")
    assert tanulo_name.endswith("-kerdesbank-tanulo")


def test_kep_arany_kitoltes(deck, tmp_path):
    """A PPTX képnek ki kell töltenie a keretet (crop), nem torzulhat."""
    result = export_pptx(deck, tmp_path / "crop.pptx", THEME)
    presentation = Presentation(str(result.path))
    pictures = [
        shape
        for shape in presentation.slides[2].shapes
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE
    ]
    assert pictures
    picture = pictures[0]
    # 1280x800-as placeholder 16:9 keretben: oldalirányú kivágás történik.
    assert (picture.crop_left + picture.crop_right) > 0
    assert (picture.crop_top + picture.crop_bottom) == 0
