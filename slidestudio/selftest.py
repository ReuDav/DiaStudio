"""Export-önellenőrzés a csomagolt (fagyasztott) buildhez.

A ``DiaStudio.exe --export-selftest [mappa]`` hívásra ablak nélkül exportál egy
kis mintadiasort PPTX, PDF és HTML formátumba, majd visszaolvassa őket. Így
kiderül, ha a PyInstaller-buildből hiányzik egy rejtett import (python-pptx,
Pillow WebP-támogatás) vagy adatfájl.

A windowed exe-nek nincs konzolja, ezért az eredmény a mappába írt
``selftest.txt`` jelentésben és a kilépési kódban (0 = minden rendben) is
megjelenik.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PIL import Image

from .exporters import export_html, export_pdf, export_pptx
from .models import Deck, Layout, Slide
from .templates.themes import get_theme

REPORT_NAME = "selftest.txt"

# Mindhárom exportáló aláírása azonos: (deck, útvonal, téma).
EXPORTS = (("PPTX", export_pptx), ("PDF", export_pdf), ("HTML", export_html))


def run_export_selftest(destination: str | Path) -> int:
    """Végigfuttatja az exportokat, jelentést ír; 0, ha mind sikerült."""
    out_dir = Path(destination)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    failed = False

    image_path = out_dir / "minta.webp"
    deck = _sample_deck(image_path)
    theme = get_theme("minimal-light")

    try:
        # WebP: a PPTX exportnak JPEG-gé kell alakítania (Pillow plugin).
        Image.new("RGB", (640, 400), "#DCE6F2").save(image_path, "WEBP", quality=80)
    except Exception:
        failed = True
        lines.append(f"[HIBA] minta WebP: {traceback.format_exc(limit=3)}")

    for label, export in EXPORTS:
        try:
            result = export(deck, out_dir / f"proba.{label.lower()}", theme)
            engine = f" ({result.engine})" if result.engine else ""
            note = f" – {result.note}" if result.note else ""
            size = result.path.stat().st_size
            lines.append(f"[OK] {label}: {result.path.name}, {size} bájt{engine}{note}")
        except Exception:
            failed = True
            lines.append(f"[HIBA] {label}: {traceback.format_exc(limit=4)}")

    if not failed and not _verify(out_dir, deck, lines):
        failed = True

    report = "\n".join([("HIBA" if failed else "OK"), *lines]) + "\n"
    (out_dir / REPORT_NAME).write_text(report, encoding="utf-8")
    if sys.stdout is not None:
        print(report, end="")
    return 1 if failed else 0


def _sample_deck(image_path: Path) -> Deck:
    return Deck(
        title="DiaStudio exportpróba",
        subtitle="Csomagolt build ellenőrzése",
        author="DiaStudio",
        slides=[
            Slide(title="Exportpróba", layout=Layout.TITLE, notes="Nyitó jegyzet"),
            Slide(
                title="Tartalom",
                bullets=["Első pont", "Második pont", "Harmadik pont"],
                layout=Layout.CONTENT,
            ),
            Slide(
                title="Képes dia",
                bullets=["Rövid pont"],
                layout=Layout.IMAGE_RIGHT,
                image_query="osztályterem",
                image_path=str(image_path),
            ),
            Slide(title="Köszönöm a figyelmet", layout=Layout.CLOSING),
        ],
    )


def _verify(out_dir: Path, deck: Deck, lines: list[str]) -> bool:
    """Tartalmi ellenőrzés a fájlméret helyett: visszaolvasás, fejléc, kép."""
    from pptx import Presentation

    try:
        count = len(Presentation(str(out_dir / "proba.pptx")).slides)
        if count != len(deck.slides):
            raise RuntimeError(f"{len(deck.slides)} dia helyett {count} van")
        lines.append(f"[OK] PPTX: {count} dia visszaolvasva")
    except Exception:
        lines.append(f"[HIBA] PPTX visszaolvasás: {traceback.format_exc(limit=3)}")
        return False

    try:
        if not (out_dir / "proba.pdf").read_bytes().startswith(b"%PDF-"):
            raise RuntimeError("nem PDF fejléccel kezdődik")
        lines.append("[OK] PDF: fejléc rendben")
    except Exception:
        lines.append(f"[HIBA] PDF: {traceback.format_exc(limit=3)}")
        return False

    try:
        text = (out_dir / "proba.html").read_text(encoding="utf-8")
        if "<!DOCTYPE html>" not in text or "data:image/webp;base64," not in text:
            raise RuntimeError("hiányzik a fejléc vagy a beágyazott kép")
        lines.append("[OK] HTML: fejléc és beágyazott kép rendben")
    except Exception:
        lines.append(f"[HIBA] HTML: {traceback.format_exc(limit=3)}")
        return False
    return True


__all__ = ["REPORT_NAME", "run_export_selftest"]
