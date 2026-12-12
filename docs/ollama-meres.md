# Valódi Ollama-modelles generálás mérése

Mérés ideje: 2026-12-11 00:45 · eszköz: `tools/ollama_benchmark.py`

A mérés a valódi láncot futtatja: magyar prompt → helyi Ollama → javító réteg → Pydantic → diaszám/címdia-korrekció. A nyers válaszok a `tests/fixtures/ollama/` mappában, a regressziós ellenőrzés a `tests/test_ollama_fixtures.py` fájlban van.

## Modellek

| Modell | Digest |
| --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | `590af52ab4cd` |
| `llama3.1:8b` | `46e0c10c039e` |
| `qwen2.5:7b` | `845dbda0ea48` |

## Esetenkénti eredmény

| Modell | Eset | Parse | Diák (kért) | Idő | Elrendezések | Pont/dia max | Szó/pont max | Leghosszabb dia | Jegyzet | Képkulcsszó |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | elsofoku-egyenlet | ok (1 próba) | 6 (6) | 218.5 s | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 4 | 63 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | forradalom-1848 | ok (1 próba) | 6 (6) | 197.5 s | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 4 | 56 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | fotoszintezis | ok (1 próba) | 8 (8) | 587.7 s | closing×1, content×3, image_right×1, quote×1, section×1, title×1 | 1 | 10 | 55 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | lemeztektonika | ok (1 próba) | 6 (6) | 541.7 s | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 1 | 4 | 49 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | oldatok-kemia | ok (1 próba) | 5 (5) | 208.0 s | closing×1, content×1, image_right×1, section×1, title×1 | 1 | 10 | 81 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | walesi-bardok | **hiba** | – | 461.5 s | `OllamaError: Az LLM válasza nem dolgozható fel diává. Részlet: A válasz nem alak` | – | – | – | – | – |
| `llama3.1:8b` | elsofoku-egyenlet | ok (1 próba) | 6 (6) | 127.1 s | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 3 | 5 | 107 kar. | 100% | 100% |
| `llama3.1:8b` | forradalom-1848 | ok (1 próba) | 6 (6) | 165.0 s | content×5, title×1 | 3 | 6 | 119 kar. | 100% | 100% |
| `llama3.1:8b` | fotoszintezis | ok (1 próba) | 8 (8) | 216.3 s | closing×1, content×2, image_left×1, image_right×1, quote×1, section×1, title×1 | 3 | 10 | 100 kar. | 100% | 100% |
| `llama3.1:8b` | lemeztektonika | ok (1 próba) | 6 (6) | 348.5 s | closing×1, content×1, image_left×1, section×2, title×1 | 3 | 10 | 171 kar. | 100% | 100% |
| `llama3.1:8b` | oldatok-kemia | ok (1 próba) | 5 (5) | 126.0 s | content×3, section×1, title×1 | 3 | 11 | 174 kar. | 80% | 80% |
| `llama3.1:8b` | walesi-bardok | ok (2 próba) | 5 (5) | 252.0 s | closing×1, content×3, title×1 | 5 | 5 | 132 kar. | 100% | 100% |
| `qwen2.5:7b` | elsofoku-egyenlet | ok (1 próba) | 6 (6) | 215.6 s | content×5, title×1 | 5 | 9 | 179 kar. | 100% | 100% |
| `qwen2.5:7b` | forradalom-1848 | ok (1 próba) | 6 (6) | 234.3 s | content×5, title×1 | 4 | 3 | 128 kar. | 100% | 100% |
| `qwen2.5:7b` | fotoszintezis | ok (1 próba) | 8 (8) | 279.9 s | content×6, section×1, title×1 | 3 | 11 | 156 kar. | 100% | 100% |
| `qwen2.5:7b` | lemeztektonika | ok (1 próba) | 6 (6) | 256.8 s | content×5, title×1 | 6 | 6 | 247 kar. | 100% | 100% |
| `qwen2.5:7b` | oldatok-kemia | ok (1 próba) | 5 (5) | 165.2 s | content×4, title×1 | 3 | 6 | 78 kar. | 100% | 100% |
| `qwen2.5:7b` | walesi-bardok | ok (2 próba) | 5 (5) | 364.5 s | content×4, title×1 | 3 | 6 | 135 kar. | 100% | 100% |

## Modellenkénti összesítés

| Modell | Futás | Parse-siker | Átlagidő | Átlag diák | Pont/dia átlag | Szó/pont átlag | Jegyzet | Képkulcsszó | Üres cím |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | 6 | 5/6 | 351 s | 6.2 | 0.98 | 3.9 | 100% | 100% | 0 |
| `llama3.1:8b` | 6 | 6/6 | 206 s | 6.0 | 2.38 | 4.7 | 96% | 96% | 0 |
| `qwen2.5:7b` | 6 | 6/6 | 253 s | 6.0 | 3.25 | 3.9 | 100% | 100% | 0 |
