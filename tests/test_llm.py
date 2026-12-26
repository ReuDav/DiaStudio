"""LLM-válasz → Deck konverzió, diaszám-korrekció, prompt."""

import pytest

from slidestudio.llm import (
    GenerationRequest,
    SlideEditRequest,
    build_prompt,
    build_slide_prompt,
    ensure_slide_count,
    parse_deck,
)
from slidestudio.llm.generator import SLIDE_ACTIONS
from slidestudio.llm.parser import DeckParseError
from slidestudio.models import Layout


def test_parse_deck_markdown_valaszbol():
    raw = """```json
    {
      "title": "Űrkutatás",
      "subtitle": "Rövid áttekintés",
      "slides": [
        {"title": "Űrkutatás", "layout": "title", "notes": "Köszöntés"},
        {"title": "Történet", "bullets": ["1957 – Szputnyik", "1969 – Holdra szállás"],
         "layout": "content", "image_query": "space rocket"},
        {"title": "Köszönöm", "layout": "closing"}
      ]
    }
    ```"""
    deck = parse_deck(raw)
    assert len(deck.slides) == 3
    assert deck.slides[1].image_query == "space rocket"
    assert deck.slides[2].layout is Layout.CLOSING


def test_parse_deck_burkolas_es_hibas_slide():
    raw = '{"deck": {"title": "T", "slides": [{"title": "Egy", "bullets": "a; b"}]}}'
    deck = parse_deck(raw)
    assert deck.title == "T"
    assert deck.slides[0].bullets == ["a", "b"]


def test_parse_deck_elrendezes_kovetkeztetes():
    deck = parse_deck(
        {
            "title": "T",
            "slides": [
                {"title": "Nyitó"},
                {"title": "Fejezet", "bullets": []},
                {"title": "Köszönöm a figyelmet"},
            ],
        }
    )
    assert deck.slides[0].layout is Layout.TITLE
    assert deck.slides[1].layout is Layout.SECTION
    assert deck.slides[2].layout is Layout.CLOSING


def test_parse_deck_hiba():
    with pytest.raises(DeckParseError):
        parse_deck("ez nem json")


def test_diaszam_pontositasa():
    deck = parse_deck({"title": "T", "slides": [{"title": "Egy"}, {"title": "Kettő"}]})
    # A hiányt nem pótolja töltelékkel: a kevés dia a hívónál látható hiba.
    ensure_slide_count(deck, 4)
    assert [slide.title for slide in deck.slides] == ["Egy", "Kettő"]

    ensure_slide_count(deck, 1)
    assert len(deck.slides) == 1


def test_prompt_tartalmazza_a_diaszamot():
    prompt = build_prompt(
        GenerationRequest(topic="Klímaváltozás", outline="okok\nmegoldások", slide_count=7)
    )
    assert "Klímaváltozás" in prompt
    assert "Pontosan 7 dia" in prompt
    assert "image_query" in prompt


def test_prompt_tartalmazza_az_orakontextust():
    prompt = build_prompt(
        GenerationRequest(
            topic="Fotoszintézis",
            slide_count=6,
            audience="9. évfolyam, biológia",
            lesson_minutes=45,
            purpose="gyakorlas",
        )
    )
    assert "9. évfolyam, biológia" in prompt
    assert "45 perc" in prompt
    assert "perc diánként" in prompt
    assert "gyakorlás" in prompt


def test_ellenorzo_kerdes_muvelet():
    assert "questions" in SLIDE_ACTIONS
    prompt = build_slide_prompt(
        SlideEditRequest(action="questions", slide={"title": "A", "bullets": ["b"]})
    )
    assert "ellenőrző kérdést" in prompt
    assert '"questions"' in prompt
    assert '"answers"' in prompt
    assert "mintaválaszt" in prompt
