"""Vázlat és diánkénti generálás sémával, streameléssel (hálózat nélkül)."""

import json
import os

import pytest

from slidestudio.llm import OllamaClient, OllamaError, ollama_client
from slidestudio.llm.ollama_client import (
    OllamaBadAnswerError,
    OllamaCancelled,
    OllamaTruncatedError,
    OllamaUnavailableError,
)
from slidestudio.llm.stepwise import (
    StepwiseGenerator,
    build_slide_prompt,
    outline_schema,
    readable_tail,
    slide_schema,
)
from slidestudio.models import PLANNED, Deck, Layout, Slide


class _Client:
    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    def generate(self, prompt, **kwargs):
        self.calls.append({"prompt": prompt, **kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


def _row(title: str, **extra) -> dict:
    return {"title": title, "focus": f"{title} leírása", **extra}


def _outline(*kinds: str) -> dict:
    return {
        "opening": _row("Nyitó"),
        "slides": [_row(f"Cím {n}", type=kind) for n, kind in enumerate(kinds)],
        "check": _row("Mit tudsz már"),
        "closing": _row("Záró"),
    }


def _deck(**fields) -> Deck:
    slide = Slide(title="A levél", layout="content", focus="A levél részei", **fields)
    return Deck(title="Növények", audience="6. évfolyam", slides=[Slide(title="Növények", layout="title"), slide])


GOOD = {"title": "Más cím", "type": "quote", "bullets": ["egy", "kettő"], "notes": "j", "image_keyword": "green leaf"}


def test_vazlat_nyito_kerdes_es_zaro_diaval():
    client = _Client(_outline("image_right", "two_column"))
    slides = StepwiseGenerator(client).outline(_deck(), 5)
    assert [s.layout for s in slides] == ["title", "image_right", "two_column", "content", "closing"]
    assert all(s.state == PLANNED and s.focus and not s.has_text for s in slides)
    assert "kérdés" in slides[3].focus
    assert client.calls[0]["schema"] == outline_schema(5)


@pytest.mark.parametrize("count", [3, 4, 5, 12])
def test_vazlat_semaja_pontosan_a_kert_diaszamot_kenyszeriti(count):
    properties = outline_schema(count)["properties"]
    middle = properties["slides"]
    assert middle["minItems"] == middle["maxItems"]
    assert len(properties) - 1 + middle["minItems"] == count
    assert ("check" in properties) is (count >= 5)


def test_rovid_vazlat_hiba_es_nem_toltelek():
    client = _Client(_outline("content"), _outline("content"))
    with pytest.raises(OllamaBadAnswerError, match="6 diás"):
        StepwiseGenerator(client).outline(_deck(), 6)


def test_egymast_koveto_diak_kerese_azonosan_kezdodik():
    """Az Ollama a közös elejét nem dolgozza fel újra: ettől gyorsabb a sorozat."""
    deck = _deck()
    deck.slides.append(Slide(title="A virág", focus="részei", state=PLANNED))
    first = build_slide_prompt(deck, 1)
    deck.slides[1].bullets = ["egy", "kettő"]
    second = build_slide_prompt(deck, 2)
    assert len(os.path.commonprefix([first, second])) > len(first) * 0.6


def test_dia_a_jovahagyott_tipust_keri_es_a_vazlatot_is_latja():
    client = _Client(GOOD)
    draft = StepwiseGenerator(client).slide(_deck(), 1)
    call = client.calls[0]
    assert draft.layout is Layout.CONTENT
    assert (draft.bullets, draft.image_query) == (["egy", "kettő"], "green leaf")
    assert call["schema"]["properties"]["type"]["enum"] == ["content"]
    for part in ("6. évfolyam", "A levél részei", "1. Növények", "legfeljebb 12 szó"):
        assert part in call["prompt"]


def test_beszurt_dia_a_szomszedok_pontjait_is_megkapja():
    deck = _deck(bullets=["gyökér és szár"])
    deck.slides.append(Slide(title="Új dia", state=PLANNED))
    deck.slides.append(Slide(title="A virág", bullets=["szirom és porzó"]))
    prompt = build_slide_prompt(deck, 2)
    assert "gyökér és szár" in prompt and "szirom és porzó" in prompt
    draft = StepwiseGenerator(_Client(GOOD)).slide(deck, 2)
    assert (draft.title, draft.layout) == ("Más cím", Layout.QUOTE)


@pytest.mark.parametrize("layout", list(Layout))
def test_sema_legfeljebb_ot_pontot_enged(layout):
    bullets = slide_schema(layout)["properties"]["bullets"]
    assert bullets["minItems"] <= bullets["maxItems"] <= 5


def test_csonka_valasz_utan_nagyobb_kerettel_ujraprobal():
    client = _Client(OllamaTruncatedError("csonka", "{"), GOOD)
    assert StepwiseGenerator(client).slide(_deck(), 1).bullets
    assert client.calls[1]["num_predict"] > client.calls[0]["num_predict"]

    with pytest.raises(OllamaBadAnswerError):
        StepwiseGenerator(_Client("nem json", "nem json")).slide(_deck(), 1)


class _Stream:
    status_code = 200

    def __init__(self, *lines) -> None:
        self.lines = [json.dumps(line).encode() for line in lines]
        self.closed = False

    def iter_lines(self):
        yield from self.lines

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True


def _streaming(monkeypatch, *lines) -> _Stream:
    stream = _Stream(*lines)
    monkeypatch.setattr(ollama_client.requests, "post", lambda *_a, **_k: stream)
    return stream


def test_streameles_kozben_latszik_a_szoveg(monkeypatch):
    _streaming(
        monkeypatch, {"response": '{"a": '}, {"response": "1}"}, {"done": True, "done_reason": "stop"}
    )
    seen: list[str] = []
    assert OllamaClient().generate("x", on_text=seen.append) == '{"a": 1}'
    assert seen[:2] == ['{"a": ', '{"a": 1}']


def test_streameles_megszakithato_es_bontja_a_kapcsolatot(monkeypatch):
    stream = _streaming(monkeypatch, {"response": "a"}, {"response": "b"})
    seen: list[str] = []
    with pytest.raises(OllamaCancelled):
        OllamaClient().generate("x", on_text=seen.append, should_stop=lambda: bool(seen))
    assert seen == ["a"] and stream.closed


def test_idő_elott_veget_ero_stream_csonka(monkeypatch):
    _streaming(monkeypatch, {"response": '{"a": '})
    with pytest.raises(OllamaTruncatedError):
        OllamaClient().generate("x", on_text=lambda _t: None)


def test_hibas_stream_sor_magyar_uzenet(monkeypatch):
    _streaming(monkeypatch, {"error": "llama runner process has terminated"})
    with pytest.raises(OllamaError) as info:
        OllamaClient().generate("x", on_text=lambda _t: None)
    assert "runner" not in str(info.value)


def test_hianyzo_modell_vegzetes(monkeypatch):
    class _Missing:
        status_code = 404

    monkeypatch.setattr(ollama_client.requests, "post", lambda *_a, **_k: _Missing())
    with pytest.raises(OllamaUnavailableError):
        OllamaClient().generate("x", on_text=lambda _t: None)


def test_olvashato_reszlet_a_keszulo_valaszbol():
    assert readable_tail('{"title": "A levél", "notes": "A klorofill elnyeli a fé') == "A klorofill elnyeli a fé"
    assert readable_tail("{") == ""


def test_kezi_szerkesztes_felismerese():
    slide = Slide(title="A", bullets=["x"])
    assert slide.hand_edited
    slide.ai_digest = slide.content_digest()
    assert not Slide.from_stored(slide.model_dump()).hand_edited
    slide.bullets.append("tanári pont")
    assert slide.hand_edited
    assert not Slide(title="B", state=PLANNED).hand_edited
