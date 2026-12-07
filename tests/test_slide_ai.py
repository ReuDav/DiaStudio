"""Diaszintű AI-műveletek (hálózat nélkül, hamis klienssel)."""

import pytest

from slidestudio.llm import SlideEditRequest
from slidestudio.llm.generator import (
    SlideAssistant,
    SlideEditError,
    build_slide_prompt,
)


class _FakeClient:
    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def generate(self, prompt, system=None, **kwargs):
        self.prompts.append(prompt)
        return self.answer


def _request(action: str = "shorten") -> SlideEditRequest:
    return SlideEditRequest(
        action=action,
        slide={
            "title": "Régi cím",
            "bullets": ["első pont", "második pont"],
            "notes": "régi jegyzet",
            "layout": "content",
        },
        deck_title="Teszt diasor",
        index=1,
        total=5,
    )


def test_prompt_tartalmazza_a_műveletet_es_a_diát():
    prompt = build_slide_prompt(_request("expand"))
    assert "Bővítsd" in prompt
    assert "Régi cím" in prompt
    assert "2 / 5" in prompt
    assert "image_query" in prompt


def test_assistant_atveszi_az_uj_diat():
    client = _FakeClient(
        '{"title": "Új cím", "bullets": ["rövid"], "notes": "új jegyzet", "image_query": "classroom"}'
    )
    slide = SlideAssistant(client).edit(_request("rephrase"))

    assert slide.title == "Új cím"
    assert slide.bullets == ["rövid"]
    assert slide.notes == "új jegyzet"
    assert slide.image_query == "classroom"


def test_jegyzet_muvelet_megtartja_a_cimet():
    client = _FakeClient('{"notes": "Friss előadói jegyzet."}')
    slide = SlideAssistant(client).edit(_request("notes"))

    assert slide.notes == "Friss előadói jegyzet."
    assert slide.title == "Régi cím"
    assert slide.bullets == ["első pont", "második pont"]


def test_hibas_valasz_hibat_dob():
    with pytest.raises(SlideEditError):
        SlideAssistant(_FakeClient("ez nem json")).edit(_request())

    with pytest.raises(SlideEditError):
        SlideAssistant(_FakeClient('{"title": "Új cím"}')).edit(
            SlideEditRequest(
                action="shorten",
                slide={"title": "Régi", "layout": "content"},
            )
        )
