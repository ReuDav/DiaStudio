"""A vektoros PDF-hez (WeasyPrint) szükséges Windows DLL-készlet rögzítése.

A build nem a build gép pillanatnyi MSYS2-állapotát csomagolja be csendben:
a `gtk_dlls.txt` rögzített lista (fájlnév és méret) dönti el, mi kerül az
exe-be. Ha a gép GTK-mappája eltér (hiányzó vagy ismeretlen DLL, más méret),
a build egyértelmű magyar hibával leáll, így minden gépen ugyanaz a termék
készül.

Ellenőrzés önmagában:

    python gtk_bundle.py

A rögzített lista tudatos frissítése (MSYS2-frissítés után):

    python gtk_bundle.py --write-manifest

A GTK-mappa alapból `C:/msys64/ucrt64`, a `DIASTUDIO_GTK_DIR` változóval
felülírható.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

DEFAULT_GTK_DIR = Path(r"C:\msys64\ucrt64")
MANIFEST_PATH = Path(__file__).with_name("gtk_dlls.txt")

# A WeasyPrint ezeket tölti be ctypes-szal; a többi függőséget a lezárás adja.
ROOT_DLLS = (
    "libgobject-2.0-0.dll",
    "libpango-1.0-0.dll",
    "libpangoft2-1.0-0.dll",
    "libpangocairo-1.0-0.dll",
    "libfontconfig-1.dll",
    "libfreetype-6.dll",
    "libharfbuzz-0.dll",
    "libcairo-2.dll",
    "libcairo-gobject-2.dll",
)

MANIFEST_HEADER = """\
# A DiaStudio exe-be csomagolt Pango/cairo DLL-ek rögzített készlete.
# Formátum: fájlnév méret-bájtban
# Frissítés csak tudatosan, MSYS2-frissítés után:
#   python gtk_bundle.py --write-manifest
"""


class GtkBundleError(RuntimeError):
    """A GTK-készlet hiányos vagy eltér a rögzített listától."""


def default_gtk_dir() -> Path:
    return Path(os.environ.get("DIASTUDIO_GTK_DIR") or DEFAULT_GTK_DIR)


def load_manifest(path: str | Path = MANIFEST_PATH) -> dict[str, int]:
    """A rögzített lista: kisbetűs DLL-név → méret bájtban."""
    entries: dict[str, int] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, size = line.partition(" ")
        if not size.strip():
            raise GtkBundleError(f"Hibás sor a {path} fájlban: {line!r}")
        entries[name.lower()] = int(size)
    return entries


def write_manifest(path: str | Path = MANIFEST_PATH, gtk_dir: str | Path | None = None) -> Path:
    """A gép készletéből újraírja a rögzített listát."""
    path = Path(path)
    resolved = resolve(default_gtk_dir() if gtk_dir is None else gtk_dir)
    lines = [
        f"{resolved[name].name} {resolved[name].stat().st_size}"
        for name in sorted(resolved)
    ]
    path.write_text(MANIFEST_HEADER + "\n".join(lines) + "\n", encoding="utf-8")
    return path


def compare(expected: dict[str, int], actual: dict[str, int]) -> list[str]:
    """Eltérések magyar leírással: hiányzó, ismeretlen, más méretű DLL-ek."""
    problems: list[str] = []
    for name in sorted(expected):
        if name not in actual:
            problems.append(f"hiányzik: {name}")
        elif actual[name] != expected[name]:
            problems.append(
                f"más méret: {name} ({actual[name]} B, a rögzített {expected[name]} B)"
            )
    for name in sorted(set(actual) - set(expected)):
        problems.append(f"nincs a rögzített listában: {name}")
    return problems


def resolve(gtk_dir: str | Path) -> dict[str, Path]:
    """A GTK-mappából kiinduló import-lezárás: kisbetűs név → útvonal."""
    bin_dir = Path(gtk_dir) / "bin"
    if not bin_dir.is_dir():
        raise GtkBundleError(
            f"Nincs GTK-mappa: {bin_dir}. A vektoros PDF Pango/cairo DLL-eket igényel "
            "(MSYS2 UCRT64: pacman -S mingw-w64-ucrt-x86_64-pango), vagy állítsd be a "
            "DIASTUDIO_GTK_DIR változót."
        )
    from PyInstaller.depend.bindepend import get_imports

    found: dict[str, Path] = {}
    # A hiányzó gyökér-DLL-eket a compare() jelzi a rögzített lista alapján.
    queue = [bin_dir / name for name in ROOT_DLLS if (bin_dir / name).is_file()]
    while queue:
        path = queue.pop()
        if path.name.lower() in found:
            continue
        found[path.name.lower()] = path
        for _name, dep_path in get_imports(str(path)):
            if not dep_path:
                continue
            dep = Path(dep_path)
            # Windows rendszer-DLL-eket nem csomagolunk.
            if dep.parent.name.lower() != "bin" or not dep.name.lower().startswith("lib"):
                continue
            if dep.name.lower() not in found:
                queue.append(dep)
    return found


def bundle(gtk_dir: str | Path | None = None) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """A PyInstaller `binaries` és `datas` listája a rögzített készletből."""
    directory = default_gtk_dir() if gtk_dir is None else Path(gtk_dir)
    resolved = resolve(directory)
    problems = compare(load_manifest(), {name: path.stat().st_size for name, path in resolved.items()})
    if problems:
        raise GtkBundleError(
            "A GTK-készlet eltér a rögzített listától:\n  "
            + "\n  ".join(problems)
            + "\nSzándékos eltérésnél írd újra a listát: python gtk_bundle.py --write-manifest"
        )
    fonts = directory / "etc" / "fonts"
    if not (fonts / "fonts.conf").is_file():
        raise GtkBundleError(f"Hiányzik a fontconfig beállítás: {fonts / 'fonts.conf'}")
    binaries = [(str(resolved[name]), ".") for name in sorted(resolved)]
    datas = [(str(fonts), "etc/fonts")]
    return binaries, datas


def build_lists() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """A ``DiaStudio.spec`` belépője: hiba esetén leáll.

    Kivétel a szándékos, vektoros PDF nélküli build: ilyenkor
    ``DIASTUDIO_ALLOW_RASTER_BUILD=1`` mellett üres listákkal tér vissza.
    """
    try:
        return bundle()
    except GtkBundleError as exc:
        if os.environ.get("DIASTUDIO_ALLOW_RASTER_BUILD") != "1":
            raise SystemExit(
                f"A build leállt: {exc}\n"
                "Vektoros PDF nélküli exe-hez indítsd így: "
                "DIASTUDIO_ALLOW_RASTER_BUILD=1 python -m PyInstaller DiaStudio.spec"
            ) from exc
        print(f"[FIGYELEM] {exc}")
        print("[FIGYELEM] Az exe raszteres PDF-fallbackkel készül (nincs vektoros PDF).")
        return [], []


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if "--write-manifest" in args:
            path = write_manifest()
            print(f"Rögzített lista újraírva: {path}")
            return 0
        binaries, _datas = bundle()
    except GtkBundleError as exc:
        print(f"HIBA: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {len(binaries)} DLL a rögzített készletből ({default_gtk_dir()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
