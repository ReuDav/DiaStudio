"""Valódi Ollama-modelles diasor-generálás mérése és kimenet-rögzítése.

A beépített tanórai eseteken (modell × téma) végigfuttatja a valódi
generálási láncot (prompt → Ollama → javító réteg → Pydantic → diaszám- és
címdia-korrekció), méri az eredményt, és a nyers válaszokat a
`tests/fixtures/ollama/` mappába rögzíti. A rögzített kimenetekből a
`tests/test_ollama_fixtures.py` futtat regressziós ellenőrzést Ollama nélkül.

Használat (a repó gyökeréből):

    python tools/ollama_benchmark.py
    python tools/ollama_benchmark.py --models llama3.1:8b
    python tools/ollama_benchmark.py --only fotoszintezis
    python tools/ollama_benchmark.py --timeout 3600
    python tools/ollama_benchmark.py --resume
    python tools/ollama_benchmark.py --reevaluate

Esetenként alapból 2 futás készül (--runs), hogy a jelentés valódi
parse-arányt és időszórást mutasson. A --resume kihagyja a már rögzített
futásokat (azonos prompt és modell-digest mellett).

A --reevaluate nem hívja a modellt: a rögzített nyers válaszokat futtatja át újra
a jelenlegi feldolgozáson (pl. a javító réteg módosítása után).

A --timeout egy válasz várakozási ideje másodpercben (alapérték 1800 s).
Nagyobb modell CPU-n ennél is lassabb lehet: ilyenkor emeld meg.

Kilépési kód: 0, ha minden futás parse-olható diasort adott (a --report-only
mindig 0), különben 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from slidestudio.llm.generator import (  # noqa: E402
    DeckGenerator,
    GenerationRequest,
    IncompleteDeckError,
    build_prompt,
    finalize_deck,
)
from slidestudio.llm.ollama_client import OllamaClient, OllamaError  # noqa: E402
from slidestudio.llm.parser import DeckParseError, parse_deck  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures" / "ollama"
DEFAULT_REPORT = ROOT / "docs" / "ollama-meres.md"
DEFAULT_MODELS = (
    "llama3.1:8b",
    "jobautomation/OpenEuroLLM-Hungarian:latest",
    "qwen2.5:7b",
    "gemma3:12b",
)
# Egy válasz várakozási ideje. A 8B modellek CPU-n 10 percig is futnak, a 12B
# ennél lassabb, ezért az alapérték bőven a mért legnagyobb idő (731 s) felett van.
DEFAULT_TIMEOUT = 1800
# Esetenként ennyi futás készül: enélkül nem látszik a parse-arány és a szórás.
DEFAULT_RUNS = 2
# Idézőjeles, a feldolgozást jobban próbára tevő esetek: háromszor futnak.
FLAKY_CASES = frozenset({"walesi-bardok"})
FLAKY_RUNS = 3


def runs_for_case(case_id: str, runs: int | None = None) -> int:
    """Esetenkénti futásszám. Kézi `--runs` felülírja az alapértéket."""
    if runs is not None:
        return max(1, runs)
    return FLAKY_RUNS if case_id in FLAKY_CASES else DEFAULT_RUNS

# Valós tanórai esetek: tantárgy, évfolyam, óracél, időkeret, vázlat.
CASES: tuple[dict, ...] = (
    {
        "id": "fotoszintezis",
        "request": GenerationRequest(
            topic="A fotoszintézis folyamata",
            outline=(
                "A növények saját táplálékot állítanak elő fényből.\n"
                "A klorofill a fényt nyeli el a levél zöld szöveteiben.\n"
                "A folyamat két szakasza: világos és sötét (Calvin-ciklus).\n"
                "Világos szakasz: víz bontása, ATP és NADPH keletkezik.\n"
                "Sötét szakasz: szén-dioxidból cukor épül.\n"
                "A fotoszintézis egyenlete: 6 CO2 + 6 H2O → C6H12O6 + 6 O2.\n"
                "Hatásfok és a növényi tápláléklánc."
            ),
            slide_count=8,
            audience="9. évfolyam, biológia",
            lesson_minutes=45,
            purpose="bemutato",
        ),
    },
    {
        "id": "forradalom-1848",
        "request": GenerationRequest(
            topic="Az 1848–49-es forradalom okai és céljai",
            outline=(
                "A reformkor eredményei és a bécsi kormány ellenállása.\n"
                "Az 1848. márciusi események Pest-Budán.\n"
                "Az áprilisi törvények és a felelős kormány.\n"
                "A horvát és szerb felkelések, a polgárháború kialakulása.\n"
                "Az osztrák ellentámadás és a függetlenségi háború.\n"
                "Okok, célok, következmények összehasonlítása."
            ),
            slide_count=6,
            audience="7. évfolyam, történelem",
            lesson_minutes=45,
            purpose="ismetles",
        ),
    },
    {
        "id": "elsofoku-egyenlet",
        "request": GenerationRequest(
            topic="Elsőfokú egyenletek megoldása",
            outline=(
                "Mérlegelv: ugyanazt a műveletet mindkét oldalon.\n"
                "Kitüntetett esetek: nincs megoldás, végtelen sok megoldás.\n"
                "Zárójelfelbontás és törtes egyenletek.\n"
                "Ellenőrzés behelyettesítéssel."
            ),
            slide_count=6,
            audience="8. évfolyam, matematika",
            lesson_minutes=45,
            purpose="gyakorlas",
        ),
    },
    {
        "id": "lemeztektonika",
        "request": GenerationRequest(
            topic="A lemeztektonika és a földrengések",
            outline=(
                "A Föld belső szerkezete és a litoszféra.\n"
                "A lemezek mozgása: távolodás, közeledés, elcsúszás.\n"
                "A lemezhatárokhoz kapcsolódó jelenségek: hegységképződés, vulkánok.\n"
                "A földrengés keletkezése, a rengés erőssége (Richter-skála).\n"
                "Magyarország és a Kárpát-medence földrengés-veszélye.\n"
                "Viselkedés földrengés idején."
            ),
            slide_count=6,
            audience="7. évfolyam, földrajz",
            lesson_minutes=45,
            purpose="bemutato",
        ),
    },
    {
        "id": "walesi-bardok",
        "request": GenerationRequest(
            topic="Arany János: A walesi bárdok elemzése",
            outline=(
                "Keletkezés: 1857, a Bach-korszak bírálata.\n"
                "A keret: V. Edward walesi körútja.\n"
                "A három kérdés és az öt bárd válasza.\n"
                "A hangsúlyos refrén („Van-e most is Magyarországon bárd?”).\n"
                "A zárlat: a bárdok halála és a király félelme.\n"
                "Az allegória: Wales helyett Magyarország."
            ),
            slide_count=5,
            audience="10. évfolyam, magyar irodalom",
            lesson_minutes=45,
            purpose="ismetles",
        ),
    },
    {
        "id": "oldatok-kemia",
        "request": GenerationRequest(
            topic="Oldatok és tömegszázalék-számítás",
            outline=(
                "Oldat, oldószer, oldott anyag fogalma.\n"
                "A tömegszázalék képlete és jelentése.\n"
                "Számított példa: 20 g só 80 g vízben.\n"
                "Hígítás: vizet adunk az oldathoz, a tömeg nő, a tömegszázalék csökken.\n"
                "Gyakorló feladatok ellenőrzéssel."
            ),
            slide_count=5,
            audience="8. évfolyam, kémia",
            lesson_minutes=45,
            purpose="gyakorlas",
        ),
    },
)


@dataclass
class Run:
    model: str
    case_id: str
    ok: bool
    attempts: int = 0
    duration_s: float = 0.0
    error: str = ""
    metrics: dict | None = None
    raw: str = ""
    prompt_sha256: str = ""
    deck: dict | None = None


class RecordingClient:
    """Az Ollama-klienst becsomagolja, és eltárolja a nyers válaszokat."""

    def __init__(self, client: OllamaClient) -> None:
        self.client = client
        self.raws: list[str] = []

    def generate(self, prompt: str, system: str | None = None, **kwargs) -> str:
        raw = self.client.generate(prompt, system=system, **kwargs)
        self.raws.append(raw)
        return raw


def slug(name: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in name.lower()).strip("-")


def measure(deck, requested: int) -> dict:
    slides = deck.slides
    bullet_counts = [len(slide.bullets) for slide in slides]
    words = [len(bullet.split()) for slide in slides for bullet in slide.bullets]
    text_chars = [len(slide.title) + sum(len(b) for b in slide.bullets) for slide in slides]
    count = len(slides) or 1
    return {
        "slides": len(slides),
        "requested": requested,
        "layout_histogram": dict(Counter(slide.layout.value for slide in slides)),
        "max_bullets": max(bullet_counts, default=0),
        "avg_bullets": round(sum(bullet_counts) / count, 2),
        "max_bullet_words": max(words, default=0),
        "avg_bullet_words": round(sum(words) / len(words), 1) if words else 0.0,
        "max_slide_chars": max(text_chars, default=0),
        "notes_ratio": round(sum(1 for s in slides if s.notes.strip()) / count, 2),
        "image_query_ratio": round(sum(1 for s in slides if s.image_query.strip()) / count, 2),
        "empty_titles": sum(1 for s in slides if s.title in ("Cím nélküli dia", "")),
    }


def run_case(model: str, case: dict, base_url: str, timeout: int) -> Run:
    """Egy modell × eset lefuttatása. A sikertelen futást is rögzítjük, hogy a
    készlet megmutassa, melyik modell hol nem ad használható JSON-t."""
    request: GenerationRequest = case["request"]
    client = RecordingClient(OllamaClient(base_url, model, timeout))
    started = time.perf_counter()
    deck = None
    error = ""
    try:
        deck = DeckGenerator(client).generate(request)
    except (OllamaError, DeckParseError) as exc:
        error = f"{exc.__class__.__name__}: {exc}"
    return Run(
        model=model,
        case_id=case["id"],
        ok=deck is not None,
        attempts=len(client.raws),
        duration_s=round(time.perf_counter() - started, 1),
        error=error,
        metrics=measure(deck, request.slide_count) if deck else None,
        raw=client.raws[-1] if client.raws else "",
        prompt_sha256=hashlib.sha256(build_prompt(request).encode("utf-8")).hexdigest(),
        deck=deck.model_dump(mode="json") if deck else None,
    )


def fixture_path(model: str, case_id: str, run_index: int, fixture_dir: Path) -> Path:
    return fixture_dir / f"{slug(model)}__{case_id}__run{run_index}.json"


def write_fixture(
    run: Run, request: GenerationRequest, digest: str, fixture_dir: Path, run_index: int
) -> Path:
    path = fixture_path(run.model, run.case_id, run_index, fixture_dir)
    payload = {
        "case": run.case_id,
        "model": run.model,
        "run": run_index,
        "model_digest": digest,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request": asdict(request),
        "prompt_sha256": run.prompt_sha256,
        "attempts": run.attempts,
        "duration_s": run.duration_s,
        "ok": run.ok,
        "error": run.error,
        "metrics": run.metrics,
        "raw": run.raw,
        "deck": run.deck,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _short_error(message: str, limit: int) -> str:
    """A hibaüzenet első része, szóhatáron elvágva, hogy olvasható maradjon."""
    text = " ".join(message.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:–-") + "…"


ERROR_TIMEOUT = "időtúllépés"
ERROR_JSON = "JSON-hiba"
ERROR_INCOMPLETE = "hiányos válasz"
ERROR_CONNECTION = "kapcsolódási hiba"
ERROR_OTHER = "egyéb hiba"

# Mit kell tenni, ha ez a hiba jön elő. A jelentés ezt is kiírja.
ERROR_ADVICE = {
    ERROR_TIMEOUT: "a modell nem válaszolt a megadott időn belül – emeld a "
    "`--timeout` értékét, vagy használj gyorsabb/kevesebb paraméteres modellt",
    ERROR_JSON: "a modell válasza nem alakítható diákká – másik modell vagy "
    "egyszerűbb prompt/vázlat kell, a nyers válasz a fixture-ben megvan",
    ERROR_INCOMPLETE: "a modell a kértnél kevesebb diát adott, vagy a válasza "
    "félbeszakadt – futtasd újra, vagy kérj kevesebb diát",
    ERROR_CONNECTION: "az Ollama nem futott vagy a kapcsolat megszakadt – indítsd "
    "újra az Ollamát, majd futtasd újra a mérést `--resume` kapcsolóval",
    ERROR_OTHER: "nézd meg a hibaüzenetet és a nyers választ a fixture-ben",
}


def error_kind(message: str) -> str:
    """A hiba fajtája a hibaüzenet szövegéből, hogy látszódjon, mit kell javítani."""
    text = message.lower()
    if not text:
        return ERROR_OTHER
    if "nem válaszolt" in text or "timeout" in text or "timed out" in text:
        return ERROR_TIMEOUT
    if "félbeszakadt vagy hiányos" in text:
        return ERROR_INCOMPLETE
    if "json" in text or "feldolgozható" in text:
        return ERROR_JSON
    if "kapcsol" in text or "connection" in text:
        return ERROR_CONNECTION
    return ERROR_OTHER


def _error_label(message: str, limit: int) -> str:
    return f"**{error_kind(message)}:** {_short_error(message, limit)}"


def _spread(values: list[float]) -> str:
    """Átlag ± szórás (min–max), másodpercben."""
    if not values:
        return "–"
    if len(values) == 1:
        return f"{values[0]:.0f} s"
    return (
        f"{_mean(values):.0f} ± {statistics.pstdev(values):.0f} s "
        f"({min(values):.0f}–{max(values):.0f})"
    )


def write_report(runs: list[Run], models: dict[str, str], report_path: Path) -> None:
    lines = [
        "# Valódi Ollama-modelles generálás mérése",
        "",
        f"A jelentés készült: {datetime.now().strftime('%Y-%m-%d %H:%M')} · eszköz: "
        "`tools/ollama_benchmark.py`",
        "",
        "A mérés a valódi láncot futtatja: magyar prompt → helyi Ollama → javító réteg → "
        "Pydantic → diaszám/címdia-korrekció. A nyers válaszok a "
        "`tests/fixtures/ollama/` mappában, a regressziós ellenőrzés a "
        "`tests/test_ollama_fixtures.py` fájlban van.",
        "",
        "Minden eset többször fut. A **parse-arány** a sikeres futások aránya "
        "(pl. 2/2), az **idő** a futások átlaga ± szórása, zárójelben a legrövidebb "
        "és a leghosszabb futás. A diák/pont/jegyzet oszlopok a sikeres futások "
        "legrosszabb értékét mutatják. A sikertelen futásoknál a hiba fajtája is "
        "szerepel: **időtúllépés** (a modell nem válaszolt időben), **JSON-hiba** "
        "(a válasz nem alakítható diákká), **hiányos válasz** (kevesebb dia készült a "
        "kértnél), **kapcsolódási hiba** vagy **egyéb hiba**. "
        "A walesi-bardok eset a magyar idézőjelek miatt háromszor fut.",
        "",
        "A walesi-bardok régebbi futásainál az idő két próbát tartalmaz: a javító "
        "réteg akkor még a „ ” idézőjelek cseréjével elrontotta az érvényes választ, "
        "és emiatt feleslegesen kért másikat. A hiba javítása után a rögzített "
        "válaszokat a `--reevaluate` újraértékelte, a modellek nem futottak újra.",
        "",
        "## Modellek",
        "",
        "| Modell | Digest |",
        "| --- | --- |",
    ]
    lines += [f"| `{name}` | `{digest[:12]}` |" for name, digest in models.items()]

    groups: dict[tuple[str, str], list[Run]] = {}
    for run in runs:
        groups.setdefault((run.model, run.case_id), []).append(run)

    lines += [
        "",
        "## Esetenkénti eredmény",
        "",
        "| Modell | Eset | Parse | Diák (kért) | Idő | Elrendezések | Pont/dia max | "
        "Szó/pont max | Leghosszabb dia | Jegyzet | Képkulcsszó |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    failed_notes: list[str] = []
    for (model, case_id), group in sorted(groups.items()):
        ok_runs = [run for run in group if run.ok]
        parse = f"{len(ok_runs)}/{len(group)}"
        time_cell = _spread([run.duration_s for run in group])
        if not ok_runs:
            errors = "; ".join(
                sorted({_error_label(run.error, 60) for run in group if run.error})
            )
            failed_notes.append(
                f"- `{model}` / {case_id}: {len(group)}/{len(group)} futás hibás – {errors}"
            )
            lines.append(
                f"| `{model}` | {case_id} | **0/{len(group)}** | – | {time_cell} | "
                f"{errors} | – | – | – | – | – |"
            )
            continue
        if len(ok_runs) < len(group):
            errors = "; ".join(
                sorted({_error_label(run.error, 80) for run in group if run.error})
            )
            failed_notes.append(
                f"- `{model}` / {case_id}: {len(group) - len(ok_runs)}/{len(group)} futás "
                f"hibás – {errors}"
            )
        metrics = [run.metrics for run in ok_runs]
        slides = [m["slides"] for m in metrics]
        slide_cell = (
            f"{slides[0]} ({metrics[0]['requested']})"
            if min(slides) == max(slides)
            else f"{min(slides)}–{max(slides)} ({metrics[0]['requested']})"
        )
        layouts = metrics[0]["layout_histogram"]
        lines.append(
            f"| `{model}` | {case_id} | {parse} | {slide_cell} | {time_cell} | "
            f"{', '.join(f'{k}×{v}' for k, v in sorted(layouts.items()))} | "
            f"{max(m['max_bullets'] for m in metrics)} | "
            f"{max(m['max_bullet_words'] for m in metrics)} | "
            f"{max(m['max_slide_chars'] for m in metrics)} kar. | "
            f"{int(min(m['notes_ratio'] for m in metrics) * 100)}% | "
            f"{int(min(m['image_query_ratio'] for m in metrics) * 100)}% |"
        )

    if failed_notes:
        lines += ["", "Sikertelen futások:", "", *failed_notes]

        counts = Counter(error_kind(run.error) for run in runs if not run.ok)
        lines += ["", "Hibák fajtája:", ""]
        for kind in (
            ERROR_TIMEOUT,
            ERROR_JSON,
            ERROR_INCOMPLETE,
            ERROR_CONNECTION,
            ERROR_OTHER,
        ):
            if counts[kind]:
                lines.append(f"- **{kind}** ({counts[kind]} futás): {ERROR_ADVICE[kind]}")

    lines += [
        "",
        "## Modellenkénti összesítés",
        "",
        "| Modell | Futás | Parse-siker | Átlagidő | Szórás | Min–max | Átlag diák | "
        "Pont/dia átlag | Szó/pont átlag | Jegyzet | Képkulcsszó |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model, digest in models.items():
        model_runs = [run for run in runs if run.model == model]
        ok_runs = [run for run in model_runs if run.ok]
        if not model_runs:
            continue
        times = [run.duration_s for run in model_runs]
        parse_cell = (
            f"{len(ok_runs)}/{len(model_runs)} "
            f"({round(len(ok_runs) / len(model_runs) * 100)}%)"
        )
        time_cells = (
            f"{_mean(times):.0f} s | {statistics.pstdev(times):.0f} s | "
            f"{min(times):.0f}–{max(times):.0f} s"
        )
        if not ok_runs:
            lines.append(
                f"| `{model}` | {len(model_runs)} | {parse_cell} | – | – | – | "
                "– | – | – | – | – |"
            )
            continue

        def avg(key: str) -> float:
            return _mean([run.metrics[key] for run in ok_runs])

        lines.append(
            f"| `{model}` | {len(model_runs)} | {parse_cell} | {time_cells} | "
            f"{avg('slides'):.1f} | {avg('avg_bullets'):.2f} | "
            f"{avg('avg_bullet_words'):.1f} | "
            f"{int(avg('notes_ratio') * 100)}% | {int(avg('image_query_ratio') * 100)}% |"
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_from_fixture(data: dict) -> Run:
    return Run(
        model=data["model"],
        case_id=data["case"],
        ok=bool(data.get("ok", bool(data.get("metrics")))),
        attempts=int(data.get("attempts", 1)),
        duration_s=float(data.get("duration_s", 0.0)),
        error=str(data.get("error", "")),
        metrics=data.get("metrics"),
        raw=data.get("raw", ""),
        prompt_sha256=data.get("prompt_sha256", ""),
        deck=data.get("deck"),
    )


def reevaluate(fixture_dir: Path) -> list[str]:
    """A rögzített nyers válaszok újrafeldolgozása; a megváltozott fájlok nevei."""
    changed: list[str] = []
    for path in sorted(fixture_dir.glob("*.json")):
        if path.name.startswith("_"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        request = GenerationRequest(**data["request"])
        deck = None
        error = ""
        try:
            deck = finalize_deck(parse_deck(data["raw"]), request)
            if len(deck.slides) < request.slide_count:
                raise IncompleteDeckError(request.slide_count, deck)
        except (OllamaError, DeckParseError) as exc:
            deck = None
            error = f"{exc.__class__.__name__}: {exc}"
        updated = {
            "ok": deck is not None,
            "error": error,
            "metrics": measure(deck, request.slide_count) if deck else None,
            "deck": deck.model_dump(mode="json") if deck else None,
        }
        same = data.get("ok", True) == updated["ok"] and data["deck"] == updated["deck"]
        if same:
            continue
        data.update(updated)
        data["reevaluated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        changed.append(path.name)
    return changed


def recorded_run(
    model: str,
    case: dict,
    digest: str,
    run_index: int,
    fixture_dir: Path,
) -> Run | None:
    """A már rögzített futás, ha azonos modell-digest és prompt tartozik hozzá."""
    path = fixture_path(model, case["id"], run_index, fixture_dir)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    expected = hashlib.sha256(build_prompt(case["request"]).encode("utf-8")).hexdigest()
    if data.get("prompt_sha256") != expected or data.get("model_digest") != digest:
        return None
    return run_from_fixture(data)


def load_runs(fixture_dir: Path) -> tuple[list[Run], dict[str, str]]:
    """A rögzített kimenetekből összeállított futáslista (Ollama nélkül)."""
    runs: list[Run] = []
    digests: dict[str, str] = {}
    for path in sorted(fixture_dir.glob("*.json")):
        if path.name.startswith("_"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        digests.setdefault(data["model"], data.get("model_digest", ""))
        runs.append(run_from_fixture(data))
    return runs, digests


def write_manifest(fixture_dir: Path) -> Path:
    """A manifest mindig a mappában lévő rögzített kimeneteket írja le."""
    runs, digests = load_runs(fixture_dir)
    cases = sorted({run.case_id for run in runs})
    path = fixture_dir / "_manifest.json"
    path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "models": digests,
                "cases": cases,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def model_digests(base_url: str) -> dict[str, str]:
    import requests  # csak a méréshez kell

    payload = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=15).json()
    return {
        item["name"]: (item.get("digest") or "")[:12] for item in payload.get("models", [])
    }


def measure_models(
    models: list[str],
    cases: list[dict],
    base_url: str,
    timeout: int,
    fixture_dir: Path,
    runs_per_case: int | None = None,
    resume: bool = False,
) -> tuple[list[Run], dict[str, str], bool]:
    """Modell × eset × ismétlés futtatása és rögzítése. Harmadik érték: hiányzott-e modell.

    `runs_per_case=None` esetén a `runs_for_case` dönt: ingadozó esetnél több futás.
    """
    available = model_digests(base_url)
    fixture_dir.mkdir(parents=True, exist_ok=True)
    runs: list[Run] = []
    digests: dict[str, str] = {}
    missing = False
    for model in models:
        if model not in available:
            missing = True
            print(f"[HIBA] A(z) {model} modell nincs telepítve. Telepítés: ollama pull {model}")
            continue
        digests[model] = available[model]
        for case in cases:
            for run_index in range(1, runs_for_case(case["id"], runs_per_case) + 1):
                existing = (
                    recorded_run(model, case, available[model], run_index, fixture_dir)
                    if resume
                    else None
                )
                if existing:
                    runs.append(existing)
                    print(f"[{model}] {case['id']} (futás {run_index}) kihagyva, már rögzítve")
                    continue
                print(f"[{model}] {case['id']} (futás {run_index}) …", flush=True)
                run = run_case(model, case, base_url, timeout)
                runs.append(run)
                path = write_fixture(
                    run, case["request"], available[model], fixture_dir, run_index
                )
                outcome = (
                    f"OK  {run.metrics['slides']} dia, próbák: {run.attempts}"
                    if run.ok
                    else f"HIBA  {run.error[:200]}"
                )
                print(f"  {outcome}  {run.duration_s:.1f} s → {path.name}", flush=True)
    return runs, digests, missing


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", default=",".join(DEFAULT_MODELS))
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"egy válasz várakozási ideje másodpercben (alapérték {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--only", default="", help="csak a megadott eset(ek), vesszővel elválasztva"
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=None,
        help=(
            f"esetenként ennyi futás készül (alapból {DEFAULT_RUNS}, az ingadozó "
            f"eseteknél {FLAKY_RUNS})"
        ),
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="a már rögzített futások kihagyása (azonos prompt és modell-digest mellett)",
    )
    parser.add_argument("--fixtures", default=str(FIXTURE_DIR))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="csak a rögzített kimenetekből újraírja a jelentést (Ollama nélkül)",
    )
    parser.add_argument(
        "--reevaluate",
        action="store_true",
        help="a rögzített nyers válaszok újrafeldolgozása és új jelentés (Ollama nélkül)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    fixture_dir = Path(args.fixtures)

    if args.reevaluate:
        for name in reevaluate(fixture_dir):
            print(f"Újraértékelve: {name}")

    if args.report_only or args.reevaluate:
        runs, digests = load_runs(fixture_dir)
        if not runs:
            print("Nincs rögzített kimenet.", file=sys.stderr)
            return 2
        failed = False
    else:
        wanted = {part.strip() for part in args.only.split(",") if part.strip()}
        cases = [case for case in CASES if not wanted or case["id"] in wanted]
        if not cases:
            print(f"Nincs ilyen eset: {args.only}", file=sys.stderr)
            return 2
        models = [name.strip() for name in args.models.split(",") if name.strip()]
        runs, digests, missing = measure_models(
            models,
            cases,
            args.base_url,
            args.timeout,
            fixture_dir,
            runs_per_case=args.runs,
            resume=args.resume,
        )
        failed = missing or any(not run.ok for run in runs)

    write_manifest(fixture_dir)
    # A jelentés mindig a teljes készletből készül, akkor is, ha most csak egy
    # eset futott (`--only`), különben a többi eset kiesne a táblázatból.
    all_runs, all_digests = load_runs(fixture_dir)
    if not all_runs:
        all_runs, all_digests = runs, digests
    ordered = {name: all_digests[name] for name in DEFAULT_MODELS if name in all_digests}
    ordered.update({k: v for k, v in all_digests.items() if k not in ordered})
    write_report(all_runs, ordered, Path(args.report))
    print(f"Jelentés: {args.report} ({len(all_runs)} futás)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
