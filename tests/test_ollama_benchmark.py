"""A mérőeszköz alapértékeinek és jelentésének ellenőrzése – Ollama nélkül."""

import importlib.util
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "ollama_benchmark.py"


def _load_tool():
    # A modul csak fájlból tölthető be (a tools nem csomag), ezért a dataclass
    # annotációkhoz előbb be kell jegyezni a sys.modules-ba.
    spec = importlib.util.spec_from_file_location("ollama_benchmark", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _metrics(slides: int = 5) -> dict:
    return {
        "slides": slides,
        "requested": 5,
        "layout_histogram": {"content": 4, "title": 1},
        "max_bullets": 3,
        "avg_bullets": 2.0,
        "max_bullet_words": 7,
        "avg_bullet_words": 4.0,
        "max_slide_chars": 120,
        "notes_ratio": 1.0,
        "image_query_ratio": 0.8,
        "empty_titles": 0,
    }


def _report(tmp_path: Path, runs: list) -> str:
    tool = _load_tool()
    path = tmp_path / "report.md"
    tool.write_report(runs, {runs[0].model: "abc123"}, path)
    return path.read_text(encoding="utf-8")


def test_default_timeout_is_long_enough_for_slow_cpu_models() -> None:
    # A 12B modell CPU-n a 8B-nél lassabb, ezért a régi 360 s nem elég.
    args = _load_tool().build_parser().parse_args([])
    assert args.timeout == 1800


def test_timeout_can_be_raised_from_the_command_line() -> None:
    args = _load_tool().build_parser().parse_args(["--timeout", "3600"])
    assert args.timeout == 3600


def test_each_case_runs_twice_by_default() -> None:
    tool = _load_tool()
    args = tool.build_parser().parse_args([])
    assert args.runs is None
    assert tool.runs_for_case("fotoszintezis") == 2
    assert tool.build_parser().parse_args(["--runs", "3"]).runs == 3


def test_flaky_case_runs_three_times() -> None:
    # A walesi-bardok esetnél a siker modelltől és próbától függ, ezért 3 futás
    # kell, hogy látszódjon a valódi arány (pl. 2/3).
    tool = _load_tool()
    assert "walesi-bardok" in tool.FLAKY_CASES
    assert tool.runs_for_case("walesi-bardok") == 3
    # A kézi --runs minden esetre érvényes, az ingadozóra is.
    assert tool.runs_for_case("walesi-bardok", 2) == 2
    assert tool.build_parser().parse_args(["--runs", "4"]).runs == 4


def test_report_shows_two_of_three_when_one_run_fails(tmp_path: Path) -> None:
    tool = _load_tool()
    runs = [
        tool.Run(model="m", case_id="c", ok=True, duration_s=100.0, metrics=_metrics()),
        tool.Run(model="m", case_id="c", ok=True, duration_s=120.0, metrics=_metrics()),
        tool.Run(
            model="m",
            case_id="c",
            ok=False,
            duration_s=140.0,
            error="OllamaError: Az LLM válasza nem dolgozható fel diává. Részlet: JSON hiba.",
        ),
    ]
    report = _report(tmp_path, runs)
    assert "| `m` | c | 2/3 |" in report
    assert "2/3 (67%)" in report


def test_fixture_names_carry_the_run_index(tmp_path: Path) -> None:
    tool = _load_tool()
    path = tool.fixture_path("llama3.1:8b", "fotoszintezis", 2, tmp_path)
    assert path.name == "llama3-1-8b__fotoszintezis__run2.json"


def test_report_shows_parse_rate_and_time_spread(tmp_path: Path) -> None:
    tool = _load_tool()
    runs = [
        tool.Run(model="m", case_id="c", ok=True, duration_s=100.0, metrics=_metrics()),
        tool.Run(model="m", case_id="c", ok=True, duration_s=140.0, metrics=_metrics()),
    ]
    report = _report(tmp_path, runs)
    # 2 sikeres futás, 120 s átlag, 20 s szórás.
    assert "| `m` | c | 2/2 |" in report
    assert "120 ± 20 s (100–140)" in report
    assert "| `m` | 2 | 2/2 (100%) | 120 s | 20 s | 100–140 s |" in report


def test_report_counts_failed_runs_in_the_rate(tmp_path: Path) -> None:
    tool = _load_tool()
    runs = [
        tool.Run(model="m", case_id="c", ok=True, duration_s=100.0, metrics=_metrics()),
        tool.Run(
            model="m", case_id="c", ok=False, duration_s=300.0, error="OllamaError: JSON hiba"
        ),
    ]
    report = _report(tmp_path, runs)
    assert "1/2" in report
    assert "200 ± 100 s (100–300)" in report
    assert "JSON hiba" in report


def test_error_kind_separates_timeout_from_json_errors() -> None:
    tool = _load_tool()
    timeout = "OllamaError: Az Ollama nem válaszolt 1800 másodpercen belül. Próbáld újra."
    json_error = (
        "OllamaError: Az LLM válasza nem dolgozható fel diává. Részlet: A válasz nem "
        "alakítható JSON-ná: Expecting ',' delimiter."
    )
    assert tool.error_kind(timeout) == "időtúllépés"
    assert tool.error_kind(json_error) == "JSON-hiba"
    assert tool.error_kind("OllamaError: A kapcsolat megszakadt.") == "kapcsolódási hiba"
    assert tool.error_kind("valami más") == "egyéb hiba"
    assert tool.error_kind("") == "egyéb hiba"


def test_report_names_the_error_kind_and_the_fix(tmp_path: Path) -> None:
    tool = _load_tool()
    runs = [
        tool.Run(model="m", case_id="c", ok=True, duration_s=100.0, metrics=_metrics()),
        tool.Run(
            model="m",
            case_id="c",
            ok=False,
            duration_s=300.0,
            error="OllamaError: Az LLM válasza nem dolgozható fel diává. Részlet: JSON hiba.",
        ),
        tool.Run(
            model="m",
            case_id="d",
            ok=False,
            duration_s=1800.0,
            error="OllamaError: Az Ollama nem válaszolt 1800 másodpercen belül.",
        ),
    ]
    report = _report(tmp_path, runs)
    # A hiba fajtája a táblában és a listában is látszik.
    assert "**JSON-hiba:**" in report
    assert "**időtúllépés:**" in report
    # A jelentés megmondja, mit kell javítani.
    assert report.count("Hibák fajtája:") == 1
    assert "emeld a `--timeout` értékét" in report
    assert "másik modell vagy egyszerűbb prompt" in report
    assert "**időtúllépés** (1 futás)" in report
    assert "**JSON-hiba** (1 futás)" in report


def test_error_text_is_cut_at_a_word_boundary() -> None:
    # A jelentésben a hibaüzenet nem szakadhat félbe egy szó közepén.
    short = _load_tool()._short_error("OllamaError: " + "szó " * 40, 40)
    assert len(short) <= 41
    assert short.endswith("…")
    # Az elvágott rész szóhatáron végződik, tehát az utolsó szó teljes.
    assert short[:-1].split()[-1] == "szó"
    assert ("OllamaError: " + "szó " * 40).startswith(short[:-1])
    assert _load_tool()._short_error("rövid hiba", 40) == "rövid hiba"
