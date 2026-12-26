"""Regresszió: a javító réteg nem ronthatja el az érvényes választ."""

import json
from pathlib import Path

import pytest

from slidestudio.llm.json_repair import is_truncated, loads_lenient
from slidestudio.llm.parser import parse_deck

FIXTURES = sorted(
    path
    for path in (Path(__file__).parent / "fixtures" / "ollama").glob("*.json")
    if not path.name.startswith("_")
)


def test_magyar_idezojel_a_szovegben_ervenyes_marad():
    raw = '{"title": "T", "slides": [{"title": "A refrén", "bullets": ["„Van-e bárd?” – kérdi", "vége"]}]}'
    assert loads_lenient(raw)["slides"][0]["bullets"] == ["„Van-e bárd?” – kérdi", "vége"]


def test_idezojel_cserelese_csak_vegso_eset():
    # Ha a tipográfiai jel a JSON szerkezetéhez tartozik, továbbra is javítjuk.
    assert loads_lenient("{“title”: “Téma”, “n”: 1}") == {"title": "Téma", "n": 1}


@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_ervenyes_valasz_valtozatlanul_jon_at(path):
    """Mind az 52 rögzített válasz érvényes JSON – a walesi-bardok is."""
    raw = json.loads(path.read_text(encoding="utf-8"))["raw"]
    expected = json.loads(raw)
    assert loads_lenient(raw) == expected
    assert len(parse_deck(raw).slides) == len(expected["slides"])


def test_csonka_valasz_felismerese():
    assert is_truncated('{"slides": [{"title": "Egy", "bullets": ["a", "b')
    assert is_truncated('```json\n{"slides": [{"title": "„Egy”"')
    assert not is_truncated('{"slides": [{"title": "„Egy” [1]"}]}')
    assert not is_truncated('Íme: {"slides": []} – kész.')
