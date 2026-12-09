"""Rögzített valódi Ollama-kimenetek regressziós ellenőrzése – Ollama nélkül.

A kimeneteket a `tools/ollama_benchmark.py` rögzíti (valódi modellel).
Ezek a tesztek azt ellenőrzik, hogy a prompt nem csúszott el, a rögzített
nyers válasz továbbra is ugyanarra a diára vezet, és a végeredmény kielégíti
a tanórai használat alapkövetelményeit.
"""

import hashlib
import json
from pathlib import Path

import pytest

from slidestudio.llm.generator import GenerationRequest, build_prompt, finalize_deck
from slidestudio.llm.parser import parse_deck
from slidestudio.models import Layout

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ollama"
FIXTURES = sorted(path for path in FIXTURE_DIR.glob("*.json") if not path.name.startswith("_"))
IDS = [path.stem for path in FIXTURES]

needs_fixtures = pytest.mark.skipif(
    not FIXTURES,
    reason="nincs rögzített Ollama-kimenet (python tools/ollama_benchmark.py)",
)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=IDS)
def test_recorded_raw_answer_is_present(path: Path) -> None:
    data = _load(path)
    assert data["raw"].strip(), "a rögzített válasz üres"
    assert len(data["prompt_sha256"]) == 64
    assert data["model"] and data["case"]


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=IDS)
def test_prompt_has_not_drifted(path: Path) -> None:
    data = _load(path)
    request = GenerationRequest(**data["request"])
    digest = hashlib.sha256(build_prompt(request).encode("utf-8")).hexdigest()
    assert digest == data["prompt_sha256"], (
        "a generálási prompt megváltozott – a rögzített kimenet már nem ehhez a prompt-hoz tartozik"
    )


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=IDS)
def test_recorded_answer_still_parses_to_the_same_deck(path: Path) -> None:
    data = _load(path)
    request = GenerationRequest(**data["request"])
    deck = finalize_deck(parse_deck(data["raw"]), request)
    assert deck.model_dump(mode="json") == data["deck"]


@needs_fixtures
@pytest.mark.parametrize("path", FIXTURES, ids=IDS)
def test_recorded_deck_is_classroom_ready(path: Path) -> None:
    data = _load(path)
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


def test_manifest_lists_the_recorded_models() -> None:
    manifest_path = FIXTURE_DIR / "_manifest.json"
    if not manifest_path.is_file():
        pytest.skip("nincs rögzített manifest")
    manifest = _load(manifest_path)
    models = set(manifest.get("models", {}))
    for path in FIXTURES:
        assert _load(path)["model"] in models
