# Valódi Ollama-modelles generálás mérése

Mérés ideje: 2026-12-08 14:22 · eszköz: `tools/ollama_benchmark.py`

A mérés a valódi láncot futtatja: magyar prompt → helyi Ollama → javító réteg → Pydantic → diaszám/címdia-korrekció. A nyers válaszok a `tests/fixtures/ollama/` mappában, a regressziós ellenőrzés a `tests/test_ollama_fixtures.py` fájlban van.

## Modellek

| Modell | Digest |
| --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | `590af52ab4cd` |
| `llama3.1:8b` | `46e0c10c039e` |

## Esetenkénti eredmény

| Modell | Eset | Parse | Diák (kért) | Idő | Elrendezések | Pont/dia max | Szó/pont max | Leghosszabb dia | Jegyzet | Képkulcsszó |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | elsofoku-egyenlet | ok (1 próba) | 6 (6) | 218.5 s | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 4 | 63 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | forradalom-1848 | ok (1 próba) | 6 (6) | 197.5 s | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 4 | 56 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | fotoszintezis | ok (1 próba) | 8 (8) | 587.7 s | closing×1, content×3, image_right×1, quote×1, section×1, title×1 | 1 | 10 | 55 kar. | 100% | 100% |
| `llama3.1:8b` | elsofoku-egyenlet | ok (1 próba) | 6 (6) | 127.1 s | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 3 | 5 | 107 kar. | 100% | 100% |
| `llama3.1:8b` | forradalom-1848 | ok (1 próba) | 6 (6) | 165.0 s | content×5, title×1 | 3 | 6 | 119 kar. | 100% | 100% |
| `llama3.1:8b` | fotoszintezis | ok (1 próba) | 8 (8) | 216.3 s | closing×1, content×2, image_left×1, image_right×1, quote×1, section×1, title×1 | 3 | 10 | 100 kar. | 100% | 100% |

## Modellenkénti összesítés

| Modell | Futás | Parse-siker | Átlagidő | Átlag diák | Pont/dia átlag | Szó/pont átlag | Jegyzet | Képkulcsszó | Üres cím |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | 3 | 3/3 | 335 s | 6.7 | 0.96 | 3.4 | 100% | 100% | 0 |
| `llama3.1:8b` | 3 | 3/3 | 169 s | 6.7 | 2.10 | 3.6 | 100% | 100% | 0 |
