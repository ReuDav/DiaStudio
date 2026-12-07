"""LLM JSON: markdown keret, extra szöveg, csonka és laza szintaxis."""

import pytest

from slidestudio.llm.json_repair import (
    JSONRepairError,
    extract_json_fragment,
    loads_lenient,
    strip_code_fences,
)


def test_markdown_code_block_es_kornyezo_szoveg():
    raw = """Íme a diasor:
```json
{"title": "Teszt", "slides": [{"title": "Első"}]}
```
Remélem megfelel."""
    data = loads_lenient(raw)
    assert data["title"] == "Teszt"
    assert data["slides"][0]["title"] == "Első"


def test_extra_szoveg_es_tobb_zarojel():
    raw = 'A válasz: {"title": "A", "slides": []} – kész.'
    assert loads_lenient(raw)["title"] == "A"
    fragment = extract_json_fragment(raw)
    assert fragment == '{"title": "A", "slides": []}'


def test_trailing_comma_es_aposztrof():
    raw = "{'title': 'Téma', 'slides': [{'title': 'Egy', 'bullets': ['a', 'b'],},],}"
    data = loads_lenient(raw)
    assert data["title"] == "Téma"
    assert data["slides"][0]["bullets"] == ["a", "b"]


def test_csonka_json_lezarasa():
    raw = '{"title":"T","slides":[{"title":"Egy","bullets":["a","b"'
    data = loads_lenient(raw)
    assert data["slides"][0]["bullets"] == ["a", "b"]


def test_python_literálok_es_unquoted_kulcsok():
    raw = "{title: 'X', slides: [{title: 'Y', notes: None, hidden: True}]}"
    data = loads_lenient(raw)
    assert data["slides"][0]["notes"] is None


def test_kodblokk_eltavolitas():
    assert strip_code_fences('```\n{"a": 1}\n```') == '{"a": 1}'


def test_hibas_valasz_hibat_dob():
    with pytest.raises(JSONRepairError):
        loads_lenient("Sajnos nem tudok JSON-t adni.")
    with pytest.raises(JSONRepairError):
        loads_lenient("")
