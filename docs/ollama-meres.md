# Valódi Ollama-modelles generálás mérése

A jelentés készült: 2026-12-26 23:29 · eszköz: `tools/ollama_benchmark.py`

A mérés a valódi láncot futtatja: magyar prompt → helyi Ollama → javító réteg → Pydantic → diaszám/címdia-korrekció. A nyers válaszok a `tests/fixtures/ollama/` mappában, a regressziós ellenőrzés a `tests/test_ollama_fixtures.py` fájlban van.

Minden eset többször fut. A **parse-arány** a sikeres futások aránya (pl. 2/2), az **idő** a futások átlaga ± szórása, zárójelben a legrövidebb és a leghosszabb futás. A diák/pont/jegyzet oszlopok a sikeres futások legrosszabb értékét mutatják. A sikertelen futásoknál a hiba fajtája is szerepel: **időtúllépés** (a modell nem válaszolt időben), **JSON-hiba** (a válasz nem alakítható diákká), **hiányos válasz** (kevesebb dia készült a kértnél), **kapcsolódási hiba** vagy **egyéb hiba**. A walesi-bardok eset a magyar idézőjelek miatt háromszor fut.

A walesi-bardok régebbi futásainál az idő két próbát tartalmaz: a javító réteg akkor még a „ ” idézőjelek cseréjével elrontotta az érvényes választ, és emiatt feleslegesen kért másikat. A hiba javítása után a rögzített válaszokat a `--reevaluate` újraértékelte, a modellek nem futottak újra.

## Modellek

| Modell | Digest |
| --- | --- |
| `llama3.1:8b` | `46e0c10c039e` |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | `590af52ab4cd` |
| `qwen2.5:7b` | `845dbda0ea48` |
| `gemma3:12b` | `b92b218582c5` |

## Esetenkénti eredmény

| Modell | Eset | Parse | Diák (kért) | Idő | Elrendezések | Pont/dia max | Szó/pont max | Leghosszabb dia | Jegyzet | Képkulcsszó |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemma3:12b` | elsofoku-egyenlet | 2/2 | 6 (6) | 394 ± 104 s (290–498) | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 4 | 12 | 159 kar. | 100% | 100% |
| `gemma3:12b` | forradalom-1848 | 2/2 | 6 (6) | 345 ± 19 s (326–364) | closing×1, image_left×1, image_right×1, quote×1, section×1, title×1 | 4 | 6 | 190 kar. | 100% | 100% |
| `gemma3:12b` | fotoszintezis | 2/2 | 8 (8) | 418 ± 18 s (400–436) | closing×1, content×2, image_left×1, image_right×1, quote×1, section×1, title×1 | 4 | 10 | 164 kar. | 100% | 100% |
| `gemma3:12b` | lemeztektonika | 2/2 | 6 (6) | 344 ± 80 s (264–424) | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 4 | 7 | 183 kar. | 100% | 100% |
| `gemma3:12b` | oldatok-kemia | 2/2 | 5 (5) | 319 ± 35 s (284–354) | closing×1, content×1, image_right×1, section×1, title×1 | 4 | 11 | 197 kar. | 100% | 100% |
| `gemma3:12b` | walesi-bardok | 3/3 | 5 (5) | 658 ± 56 s (593–731) | closing×1, content×1, image_right×1, quote×1, title×1 | 4 | 8 | 211 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | elsofoku-egyenlet | 2/2 | 6 (6) | 213 ± 6 s (208–218) | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 4 | 63 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | forradalom-1848 | 2/2 | 6 (6) | 208 ± 10 s (198–218) | closing×1, content×1, image_right×1, quote×1, section×1, title×1 | 1 | 6 | 86 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | fotoszintezis | 2/2 | 8 (8) | 576 ± 11 s (565–588) | closing×1, content×3, image_right×1, quote×1, section×1, title×1 | 1 | 10 | 62 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | lemeztektonika | 2/2 | 6 (6) | 424 ± 117 s (307–542) | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 3 | 7 | 161 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | oldatok-kemia | 2/2 | 5 (5) | 202 ± 6 s (196–208) | closing×1, content×1, image_right×1, section×1, title×1 | 1 | 10 | 81 kar. | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | walesi-bardok | 3/3 | 5 (5) | 566 ± 74 s (462–623) | closing×1, image_right×1, quote×1, section×1, title×1 | 4 | 9 | 211 kar. | 100% | 100% |
| `llama3.1:8b` | elsofoku-egyenlet | 2/2 | 6 (6) | 131 ± 4 s (127–136) | closing×1, content×1, image_left×1, image_right×1, quote×1, title×1 | 3 | 5 | 107 kar. | 100% | 100% |
| `llama3.1:8b` | forradalom-1848 | 2/2 | 6 (6) | 190 ± 25 s (165–215) | content×5, title×1 | 3 | 7 | 171 kar. | 100% | 100% |
| `llama3.1:8b` | fotoszintezis | 2/2 | 8 (8) | 223 ± 6 s (216–229) | closing×1, content×2, image_left×1, image_right×1, quote×1, section×1, title×1 | 3 | 10 | 155 kar. | 100% | 100% |
| `llama3.1:8b` | lemeztektonika | 2/2 | 6 (6) | 264 ± 84 s (180–348) | closing×1, content×1, image_left×1, section×2, title×1 | 3 | 10 | 195 kar. | 100% | 100% |
| `llama3.1:8b` | oldatok-kemia | 1/2 | 5 (5) | 124 ± 2 s (122–126) | closing×1, content×3, title×1 | 3 | 11 | 195 kar. | 100% | 100% |
| `llama3.1:8b` | walesi-bardok | 3/3 | 5 (5) | 246 ± 9 s (233–253) | closing×1, content×3, title×1 | 5 | 9 | 146 kar. | 100% | 100% |
| `qwen2.5:7b` | elsofoku-egyenlet | 2/2 | 6 (6) | 210 ± 6 s (204–216) | content×5, title×1 | 5 | 9 | 179 kar. | 100% | 100% |
| `qwen2.5:7b` | forradalom-1848 | 2/2 | 6 (6) | 196 ± 38 s (158–234) | content×5, title×1 | 4 | 4 | 128 kar. | 100% | 100% |
| `qwen2.5:7b` | fotoszintezis | 2/2 | 8 (8) | 299 ± 19 s (280–318) | content×6, section×1, title×1 | 3 | 11 | 156 kar. | 100% | 100% |
| `qwen2.5:7b` | lemeztektonika | 2/2 | 6 (6) | 227 ± 30 s (197–257) | content×5, title×1 | 6 | 6 | 247 kar. | 100% | 100% |
| `qwen2.5:7b` | oldatok-kemia | 2/2 | 5 (5) | 142 ± 24 s (118–165) | content×4, title×1 | 3 | 10 | 115 kar. | 100% | 100% |
| `qwen2.5:7b` | walesi-bardok | 3/3 | 5 (5) | 314 ± 45 s (255–364) | content×4, title×1 | 3 | 7 | 135 kar. | 100% | 100% |

Sikertelen futások:

- `llama3.1:8b` / oldatok-kemia: 1/2 futás hibás – **hiányos válasz:** IncompleteDeckError: A válasz félbeszakadt vagy hiányos: a kért 5 diából 4…

Hibák fajtája:

- **hiányos válasz** (1 futás): a modell a kértnél kevesebb diát adott, vagy a válasza félbeszakadt – futtasd újra, vagy kérj kevesebb diát

## Modellenkénti összesítés

| Modell | Futás | Parse-siker | Átlagidő | Szórás | Min–max | Átlag diák | Pont/dia átlag | Szó/pont átlag | Jegyzet | Képkulcsszó |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `llama3.1:8b` | 13 | 12/13 (92%) | 200 s | 64 s | 122–348 s | 6.0 | 2.53 | 4.7 | 100% | 100% |
| `jobautomation/OpenEuroLLM-Hungarian:latest` | 13 | 13/13 (100%) | 380 s | 177 s | 196–623 s | 5.9 | 1.83 | 4.5 | 100% | 100% |
| `qwen2.5:7b` | 13 | 13/13 (100%) | 238 s | 69 s | 118–364 s | 5.9 | 2.96 | 3.8 | 100% | 100% |
| `gemma3:12b` | 13 | 13/13 (100%) | 432 s | 142 s | 264–731 s | 5.9 | 3.66 | 4.9 | 100% | 100% |
