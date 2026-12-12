"""A mérőeszköz alapértékeinek ellenőrzése – Ollama nélkül."""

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


def test_default_timeout_is_long_enough_for_slow_cpu_models() -> None:
    # A 12B modell CPU-n a 8B-nél lassabb, ezért a régi 360 s nem elég.
    args = _load_tool().build_parser().parse_args([])
    assert args.timeout == 1800


def test_timeout_can_be_raised_from_the_command_line() -> None:
    args = _load_tool().build_parser().parse_args(["--timeout", "3600"])
    assert args.timeout == 3600
