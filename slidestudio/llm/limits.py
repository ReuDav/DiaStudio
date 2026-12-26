"""A generálás időkerete és válaszhossza – a diák számához igazítva.

Az együtthatók a `tests/fixtures/ollama/` mappában rögzített futásokból jönnek:
egy dia legfeljebb kb. 570 karakter JSON, CPU-n pedig legfeljebb kb. 90 másodperc.
A keretek ennél bőven nagyobbak, hogy a lassabb gép se fusson bele.
"""

from __future__ import annotations

import math

_TOKENS_BASE = 700
_TOKENS_PER_SLIDE = 350
_SECONDS_BASE = 300
_SECONDS_PER_SLIDE = 180
_MIN_CONTEXT = 4096

# Mért másodperc / dia (leggyorsabb, leglassabb futás) – csak tájékoztatáshoz.
_MEASURED_PACE: tuple[tuple[str, int, int], ...] = (
    ("gemma3:12b", 44, 83),
    ("llama3.1", 21, 58),
    ("qwen2.5", 24, 43),
    ("openeurollm", 33, 90),
)


def token_budget(slide_count: int) -> int:
    """Ennyi tokenből biztosan kifér a kért számú dia JSON-ja."""
    return _TOKENS_BASE + _TOKENS_PER_SLIDE * max(1, int(slide_count))


def timeout_seconds(slide_count: int) -> int:
    """Egy válasz legnagyobb várakozási ideje másodpercben."""
    return _SECONDS_BASE + _SECONDS_PER_SLIDE * max(1, int(slide_count))


def context_size(prompt: str, output_tokens: int) -> int:
    """A kérés és a válasz együttes helyigénye, 1024-es lépésekre kerekítve.

    Enélkül az Ollama az alapértelmezett ablakkal dolgozik, és hosszabb
    diasornál a válasz akkor is félbeszakad, ha a tokenkeret elég volna.
    """
    needed = math.ceil(len(prompt) / 2) + int(output_tokens)
    return max(_MIN_CONTEXT, math.ceil(needed / 1024) * 1024)


def expected_duration_text(model: str, slide_count: int) -> str:
    """Tájékoztató a generálás előtt, hogy a várakozás ne tűnjön lefagyásnak."""
    count = max(1, int(slide_count))
    name = (model or "").lower()
    for marker, fast, slow in _MEASURED_PACE:
        if marker in name:
            low = max(1, round(fast * count / 60))
            high = max(low + 1, math.ceil(slow * count / 60))
            return f"Várható idő: kb. {low}–{high} perc, a gép sebességétől függően."
    return "Várható idő: ez több percig is eltarthat, a gép sebességétől függően."


__all__ = ["context_size", "expected_duration_text", "timeout_seconds", "token_budget"]
