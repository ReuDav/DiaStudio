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

A --timeout egy válasz várakozási ideje másodpercben (alapérték 1800 s).
Nagyobb modell CPU-n ennél is lassabb lehet: ilyenkor emeld meg.

Kilépési kód: 0, ha minden futás parse-olható diasort adott (a --report-only
mindig 0), különben 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
    build_prompt,
)
from slidestudio.llm.ollama_client import OllamaClient, OllamaError  # noqa: E402
from slidestudio.llm.parser import DeckParseError  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures" / "ollama"
DEFAULT_REPORT = ROOT / "docs" / "ollama-meres.md"
DEFAULT_MODELS = (
    "llama3.1:8b",
    "jobautomation/OpenEuroLLM-Hungarian:latest",
    "qwen2.5:7b",
)
# Egy válasz várakozási ideje. A 8B modellek CPU-n 10 percig is futnak, a 12B
# ennél lassabb, ezért az alapérték bőven a mért legnagyobb idő (588 s) felett van.
DEFAULT_TIMEOUT = 1800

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


def write_fixture(run: Run, request: GenerationRequest, digest: str, fixture_dir: Path) -> Path:
    path = fixture_dir / f"{slug(run.model)}__{run.case_id}.json"
    payload = {
        "case": run.case_id,
        "model": run.model,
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


def write_report(runs: list[Run], models: dict[str, str], report_path: Path) -> None:
    lines = [
        "# Valódi Ollama-modelles generálás mérése",
        "",
        f"Mérés ideje: {datetime.now().strftime('%Y-%m-%d %H:%M')} · eszköz: "
        "`tools/ollama_benchmark.py`",
        "",
        "A mérés a valódi láncot futtatja: magyar prompt → helyi Ollama → javító réteg → "
        "Pydantic → diaszám/címdia-korrekció. A nyers válaszok a "
        "`tests/fixtures/ollama/` mappában, a regressziós ellenőrzés a "
        "`tests/test_ollama_fixtures.py` fájlban van.",
        "",
        "## Modellek",
        "",
        "| Modell | Digest |",
        "| --- | --- |",
    ]
    lines += [f"| `{name}` | `{digest[:12]}` |" for name, digest in models.items()]
    lines += [
        "",
        "## Esetenkénti eredmény",
        "",
        "| Modell | Eset | Parse | Diák (kért) | Idő | Elrendezések | Pont/dia max | Szó/pont max | "
        "Leghosszabb dia | Jegyzet | Képkulcsszó |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for run in runs:
        if not run.ok:
            lines.append(
                f"| `{run.model}` | {run.case_id} | **hiba** | – | {run.duration_s:.1f} s | "
                f"`{run.error[:80]}` | – | – | – | – | – |"
            )
            continue
        m = run.metrics
        lines.append(
            f"| `{run.model}` | {run.case_id} | ok ({run.attempts} próba) | "
            f"{m['slides']} ({m['requested']}) | {run.duration_s:.1f} s | "
            f"{', '.join(f'{k}×{v}' for k, v in sorted(m['layout_histogram'].items()))} | "
            f"{m['max_bullets']} | {m['max_bullet_words']} | {m['max_slide_chars']} kar. | "
            f"{int(m['notes_ratio'] * 100)}% | {int(m['image_query_ratio'] * 100)}% |"
        )

    lines += [
        "",
        "## Modellenkénti összesítés",
        "",
        "| Modell | Futás | Parse-siker | Átlagidő | Átlag diák | Pont/dia átlag | Szó/pont átlag | "
        "Jegyzet | Képkulcsszó | Üres cím |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model in models:
        model_runs = [r for r in runs if r.model == model]
        ok_runs = [r for r in model_runs if r.ok]
        if not ok_runs:
            lines.append(f"| `{model}` | {len(model_runs)} | 0% | – | – | – | – | – | – | – |")
            continue

        def avg(key: str) -> float:
            return sum(r.metrics[key] for r in ok_runs) / len(ok_runs)

        avg_time = sum(r.duration_s for r in ok_runs) / len(ok_runs)
        lines.append(
            f"| `{model}` | {len(model_runs)} | {len(ok_runs)}/{len(model_runs)} | "
            f"{avg_time:.0f} s | {avg('slides'):.1f} | {avg('avg_bullets'):.2f} | "
            f"{avg('avg_bullet_words'):.1f} | "
            f"{int(avg('notes_ratio') * 100)}% | {int(avg('image_query_ratio') * 100)}% | "
            f"{int(sum(r.metrics['empty_titles'] for r in ok_runs))} |"
        )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_runs(fixture_dir: Path) -> tuple[list[Run], dict[str, str]]:
    """A rögzített kimenetekből összeállított futáslista (Ollama nélkül)."""
    runs: list[Run] = []
    digests: dict[str, str] = {}
    for path in sorted(fixture_dir.glob("*.json")):
        if path.name.startswith("_"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        digests.setdefault(data["model"], data.get("model_digest", ""))
        runs.append(
            Run(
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
        )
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
    models: list[str], cases: list[dict], base_url: str, timeout: int, fixture_dir: Path
) -> tuple[list[Run], dict[str, str], bool]:
    """Modell × eset futtatása és rögzítése. Harmadik érték: hiányzott-e modell."""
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
            print(f"[{model}] {case['id']} …", flush=True)
            run = run_case(model, case, base_url, timeout)
            runs.append(run)
            path = write_fixture(run, case["request"], available[model], fixture_dir)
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
    parser.add_argument("--fixtures", default=str(FIXTURE_DIR))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="csak a rögzített kimenetekből újraírja a jelentést (Ollama nélkül)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    fixture_dir = Path(args.fixtures)

    if args.report_only:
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
            models, cases, args.base_url, args.timeout, fixture_dir
        )
        failed = missing or any(not run.ok for run in runs)

    write_manifest(fixture_dir)
    write_report(runs, digests, Path(args.report))
    print(f"Jelentés: {args.report} ({len(runs)} futás)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
