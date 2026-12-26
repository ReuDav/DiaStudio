"""Rögzített valódi Ollama-kimenetek regressziós ellenőrzése – Ollama nélkül.

A kimeneteket a `tools/ollama_benchmark.py` rögzíti (valódi modellel).
Ezek a tesztek azt ellenőrzik, hogy a prompt nem csúszott el, a rögzített
nyers válasz továbbra is ugyanarra a diasorra vezet, és a végeredmény kielégíti
a tanórai használat alapkövetelményeit.
"""

import hashlib
import json
from pathlib import Path

import pytest

from slidestudio.llm.generator import GenerationRequest, build_prompt, finalize_deck
from slidestudio.llm.parser import parse_deck
from slidestudio.models import Deck, Layout

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ollama"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


FIXTURES = sorted(path for path in FIXTURE_DIR.glob("*.json") if not path.name.startswith("_"))
RECORDED = {path: _load(path) for path in FIXTURES}
# Sikertelen futásnál nincs diasor: ott csak a rögzített hiba ellenőrizhető.
OK_FIXTURES = [path for path, data in RECORDED.items() if data.get("ok", True)]
FAILED_FIXTURES = [path for path, data in RECORDED.items() if not data.get("ok", True)]

needs_fixtures = pytest.mark.skipif(
    not FIXTURES,
    reason="nincs rögzített Ollama-kimenet (python tools/ollama_benchmark.py)",
)


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_recorded_raw_answer_is_present(path: Path) -> None:
    data = RECORDED[path]
    assert data["raw"].strip(), "a rögzített válasz üres"
    assert len(data["prompt_sha256"]) == 64
    assert data["model"] and data["case"]


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_prompt_has_not_drifted(path: Path) -> None:
    data = RECORDED[path]
    request = GenerationRequest(**data["request"])
    digest = hashlib.sha256(build_prompt(request).encode("utf-8")).hexdigest()
    assert digest == data["prompt_sha256"], (
        "a generálási prompt megváltozott – a rögzített kimenet már nem ehhez a prompt-hoz tartozik"
    )


@needs_fixtures
@pytest.mark.parametrize("path", OK_FIXTURES, ids=lambda path: path.stem)
def test_recorded_answer_still_parses_to_the_same_deck(path: Path) -> None:
    data = RECORDED[path]
    deck = finalize_deck(parse_deck(data["raw"]), GenerationRequest(**data["request"]))
    # A felvétel óta a modell új, alapértékű mezőkkel bővülhetett.
    assert deck == Deck.from_stored(data["deck"])


@needs_fixtures
@pytest.mark.parametrize("path", OK_FIXTURES, ids=lambda path: path.stem)
def test_recorded_deck_is_classroom_ready(path: Path) -> None:
    data = RECORDED[path]
    request = GenerationRequest(**data["request"])
    deck = finalize_deck(parse_deck(data["raw"]), request)

    assert len(deck.slides) == request.slide_count
    assert deck.slides[0].layout is Layout.TITLE
    assert all(slide.title.strip() for slide in deck.slides)
    assert all(len(slide.bullets) <= 6 for slide in deck.slides)

    metrics = data["metrics"]
    assert metrics["slides"] == request.slide_count
    assert metrics["max_bullets"] <= 6
    assert metrics["max_bullet_words"] <= 20
    # A jegyzet és a képkulcsszó a tanórai használat alapja: ne legyen üres a diasor.
    assert metrics["notes_ratio"] >= 0.5
    assert metrics["image_query_ratio"] >= 0.5


@needs_fixtures
@pytest.mark.parametrize("path", FAILED_FIXTURES, ids=lambda path: path.stem)
def test_failed_run_records_the_reason(path: Path) -> None:
    data = RECORDED[path]
    assert data["error"].strip(), "a sikertelen futásnál nincs hibaüzenet"
    assert data["deck"] is None and data["metrics"] is None


def _manifest() -> dict:
    path = FIXTURE_DIR / "_manifest.json"
    if not path.is_file():
        pytest.skip("nincs rögzített manifest")
    return _load(path)


def test_manifest_matches_the_recordings() -> None:
    """A manifest pontosan a rögzített modelleket és eseteket sorolja fel."""
    manifest = _manifest()
    recorded = {(data["model"], data["case"]) for data in RECORDED.values()}
    expected = {
        (model, case)
        for model in manifest.get("models", {})
        for case in manifest.get("cases", [])
    }
    assert recorded == expected
