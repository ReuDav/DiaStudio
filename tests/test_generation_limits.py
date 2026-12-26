"""Regresszió: diaszámhoz igazodó keretek, látható hiba a hiányos válasznál."""

import json

import pytest

from slidestudio.llm import (
    DeckGenerator,
    GenerationRequest,
    IncompleteDeckError,
    OllamaClient,
    OllamaError,
    SlideAssistant,
    SlideEditError,
    SlideEditRequest,
    expected_duration_text,
)
from slidestudio.llm import ollama_client


def _answer(count: int) -> str:
    slides = [
        {"title": f"Dia {i}", "bullets": [f"pont {i}"], "notes": "n", "layout": "content"}
        for i in range(1, count + 1)
    ]
    return json.dumps({"title": "T", "slides": slides}, ensure_ascii=False)


class _Client:
    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[dict] = []

    def generate(self, prompt, system=None, **kwargs):
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _request(count: int) -> GenerationRequest:
    return GenerationRequest(topic="Téma", outline="Első\nMásodik\nHarmadik", slide_count=count)


def test_keretek_a_diaszamhoz_igazodnak():
    small, large = _Client(_answer(5)), _Client(_answer(30))
    DeckGenerator(small).generate(_request(5))
    DeckGenerator(large).generate(_request(30))

    for key in ("num_predict", "timeout", "num_ctx"):
        assert large.calls[0][key] > small.calls[0][key]
    # A legbőbeszédűbb rögzített válasz 570 karakter/dia, magyarul kb. 2,2 karakter/token.
    assert large.calls[0]["num_predict"] >= 30 * 570 / 2.2
    # A leglassabb mért futás 90 másodperc/dia volt.
    assert small.calls[0]["timeout"] >= 5 * 90
    assert large.calls[0]["num_ctx"] > large.calls[0]["num_predict"]


def test_hianyos_valasz_hiba_es_nem_toltelek():
    client = _Client(_answer(3), _answer(3))
    with pytest.raises(IncompleteDeckError) as caught:
        DeckGenerator(client).generate(_request(6))

    assert "6 diából 3" in str(caught.value)
    titles = [slide.title for slide in caught.value.partial.slides]
    assert titles == ["Dia 1", "Dia 2", "Dia 3"]


def test_csonka_valasz_utan_ujraprobal_nagyobb_kerettel():
    cut = _answer(4)[:-40]
    client = _Client(ollama_client.OllamaTruncatedError("félbeszakadt", cut), _answer(4))
    deck = DeckGenerator(client).generate(_request(4))

    assert len(deck.slides) == 4
    assert client.calls[1]["num_predict"] > client.calls[0]["num_predict"]


def test_lezaratlan_json_sem_csuszik_at():
    cut = _answer(4)[:-12]
    with pytest.raises(IncompleteDeckError) as caught:
        DeckGenerator(_Client(cut, cut)).generate(_request(4))
    # A félbeszakadt utolsó dia nem számít késznek.
    assert len(caught.value.partial.slides) == 3


def test_tuliras_csonka_vege_nem_dobja_el_a_kesz_diasort():
    # A modell 7 diát kezdett 5 helyett: csak a felesleges rész szakadt félbe.
    client = _Client(_answer(7)[:-12])
    deck = DeckGenerator(client).generate(_request(5))

    assert [slide.title for slide in deck.slides] == [f"Dia {i}" for i in range(1, 6)]
    assert len(client.calls) == 1


def test_kapcsolati_hiba_nem_indit_masodik_varakozast():
    client = _Client(OllamaError("Nem sikerült kapcsolódni"), _answer(3))
    with pytest.raises(OllamaError):
        DeckGenerator(client).generate(_request(3))
    assert len(client.calls) == 1


def test_kesz_diak_nem_vesznek_el_kapcsolati_hibanal():
    client = _Client(_answer(3), OllamaError("Nem sikerült kapcsolódni"))
    with pytest.raises(IncompleteDeckError) as caught:
        DeckGenerator(client).generate(_request(6))
    assert len(caught.value.partial.slides) == 3


def test_csonka_diaszintu_valasz_hibat_ad():
    with pytest.raises(SlideEditError, match="félbeszakadt"):
        SlideAssistant(_Client('{"title": "Új", "bullets": ["a", "b')).edit(
            SlideEditRequest(action="rephrase", slide={"title": "Régi"})
        )


def test_kliens_atadja_a_kereteket_es_jelzi_a_csonka_valaszt(monkeypatch):
    seen: dict = {}

    class _Response:
        status_code = 200

        def json(self):
            return {"response": '{"slides": [', "done_reason": "length"}

    def fake_post(url, json, timeout):
        seen.update(json["options"], timeout=timeout)
        return _Response()

    monkeypatch.setattr(ollama_client.requests, "post", fake_post)
    client = OllamaClient(timeout=180)
    with pytest.raises(ollama_client.OllamaTruncatedError) as caught:
        client.generate("x", num_predict=9000, num_ctx=12288, timeout=1500)

    assert caught.value.text == '{"slides": ['
    assert (seen["num_predict"], seen["num_ctx"], seen["timeout"]) == (9000, 12288, 1500)


def test_varhato_ido_szovege():
    assert OllamaClient().model == "gemma3:12b"
    assert "13–27 perc" in expected_duration_text("gemma3:12b", 8)
    assert "több percig" in expected_duration_text("ismeretlen", 8)
