"""Projekt mentése és betöltése – önálló, hordozható `.diastudio.json`.

A fájl a diasort, a megjelenítési beállításokat és a felhasznált képeket is
tartalmazza (base64-ként), így a projekt egyetlen fájlként átvihető egy másik
gépre. API-kulcsok soha nem kerülnek a projektbe.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import PROJECTS_DIR, Settings
from .errors import friendly_error
from .models import Deck
from .utils import slugify

PROJECT_SUFFIX = ".diastudio.json"
# 2: a diák vázlat-állapota, képlicenc. Az 1-es fájlok változtatás nélkül megnyílnak.
PROJECT_VERSION = 2
MAX_IMAGE_BYTES = 16 * 1024 * 1024

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")

# A beágyazott képek base64-je fájl + módosítási idő szerint gyorsítótárazva:
# ismételt mentésnél nem olvassuk és kódoljuk újra ugyanazokat a képeket.
_IMAGE_CACHE: dict[tuple[str, int, int], str] = {}
_IMAGE_CACHE_LOCK = threading.Lock()
_MAX_CACHED_IMAGES = 256


class ProjectError(RuntimeError):
    """A projektfájl nem olvasható vagy nem DiaStudio projekt."""


@dataclass
class LoadedProject:
    deck: Deck
    meta: dict[str, Any] = field(default_factory=dict)
    images_dir: Path | None = None
    warnings: list[str] = field(default_factory=list)


def clear_image_cache() -> None:
    """A kép-gyorsítótár ürítése (memóriafelszabadítás, tesztizálás)."""
    with _IMAGE_CACHE_LOCK:
        _IMAGE_CACHE.clear()


def _embed_image(path: Path) -> str | None:
    """A kép base64-je, vagy None, ha nem olvasható / túl nagy."""
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    with _IMAGE_CACHE_LOCK:
        cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_IMAGE_BYTES:
        return None
    encoded = base64.b64encode(data).decode("ascii")
    with _IMAGE_CACHE_LOCK:
        if len(_IMAGE_CACHE) >= _MAX_CACHED_IMAGES:
            _IMAGE_CACHE.clear()
        _IMAGE_CACHE[key] = encoded
    return encoded


def _settings_meta(settings: Settings) -> dict[str, Any]:
    return {
        "theme": settings.theme,
        "ui_theme": settings.ui_theme,
        "language": settings.language,
        "image_format": settings.image_format,
        "image_quality": settings.image_quality,
        "image_max_width": settings.image_max_width,
        "image_max_height": settings.image_max_height,
    }


def project_fingerprint(deck: Deck, settings: Settings) -> str:
    """A projekt tartalmának olcsó ujjlenyomata (képek nélkül).

    Változatlan tartalomnál a háttér-mentés kihagyható vele.
    """
    digest = hashlib.blake2b(digest_size=16)
    digest.update(
        json.dumps(
            deck.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
        ).encode("utf-8")
    )
    digest.update(b"\0")
    digest.update(
        json.dumps(_settings_meta(settings), ensure_ascii=False, sort_keys=True).encode(
            "utf-8"
        )
    )
    return digest.hexdigest()


def save_project(
    deck: Deck,
    settings: Settings,
    destination: str | Path,
) -> Path:
    """Diasor + képek + megjelenési beállítások mentése egyetlen fájlba."""
    destination = with_project_suffix(destination)
    payload = {
        "app": "DiaStudio",
        "version": PROJECT_VERSION,
        "deck": deck.model_dump(mode="json"),
        "settings": _settings_meta(settings),
        "images": [],
    }

    entries: list[dict[str, str]] = payload["images"]  # type: ignore[assignment]
    index_by_path: dict[str, int] = {}
    for slide_data, slide in zip(payload["deck"]["slides"], deck.slides):
        if not slide.image_path:
            continue
        path = Path(slide.image_path)
        if not path.is_file():
            continue
        key = str(path.resolve())
        if key not in index_by_path:
            encoded = _embed_image(path)
            if encoded is None:
                continue
            entries.append({"name": _safe_image_name(path.name), "data": encoded})
            index_by_path[key] = len(entries) - 1
        slide_data["image_ref"] = index_by_path[key]

    destination.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(destination, json.dumps(payload, ensure_ascii=False, indent=1))
    return destination


def _write_atomic(destination: Path, text: str) -> None:
    """Előbb melléírja, majd kicseréli: megszakadt mentés nem rontja el a régit."""
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def load_project(source: str | Path, *, images_root: Path | str = PROJECTS_DIR) -> LoadedProject:
    """Projekt betöltése; a beágyazott képek a projekt mappájába íródnak ki."""
    source = Path(source)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectError(friendly_error(exc)) from exc

    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise ProjectError("A projektfájl sérült, ezért nem nyitható meg. Ha van róla másolatod, próbáld azt.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("deck"), dict):
        raise ProjectError("Ez a fájl nem DiaStudio projekt. A projektek neve „.diastudio.json” végű.")

    warnings: list[str] = []
    version = payload.get("version")
    if isinstance(version, int) and version > PROJECT_VERSION:
        warnings.append(
            "A projekt újabb DiaStudio-verzióval készült; néhány elem elhagyható."
        )

    try:
        deck = Deck.from_stored(payload["deck"])
    except Exception as exc:  # pydantic ValidationError
        raise ProjectError("A projekt diái sérültek, ezért nem nyithatók meg. Próbálj egy korábbi mentést.") from exc

    images_dir = Path(images_root) / _project_folder(source)
    names = _extract_images(payload.get("images"), images_dir, warnings)

    slides_data = payload["deck"].get("slides")
    for index, slide in enumerate(deck.slides):
        ref = None
        if isinstance(slides_data, list) and index < len(slides_data):
            entry = slides_data[index]
            if isinstance(entry, dict):
                ref = entry.get("image_ref")
        if isinstance(ref, int) and 0 <= ref < len(names) and names[ref]:
            slide.image_path = str(images_dir / names[ref])
        elif slide.image_path and not Path(slide.image_path).is_file():
            slide.image_path = ""

    meta = payload.get("settings")
    return LoadedProject(
        deck=deck,
        meta=meta if isinstance(meta, dict) else {},
        images_dir=images_dir if names else None,
        warnings=warnings,
    )


# ------------------------------------------------------------ legutóbbi projektek

_AUDIENCE_SPLIT = re.compile(r"[,;\n]+")
_GRADE_WORDS = ("évfolyam", "osztály", "osztaly")
_GRADE_NUMBER = re.compile(r"^\d{1,2}\s*\.$")
_SKIPPED_NAMES = ("autosave",)


@dataclass(frozen=True)
class ProjectSummary:
    """Egy projekt gyors áttekintése a legutóbbi projektek listájához.

    Csak a projekt metaadatait tartalmazza; a beágyazott képek base64-je
    be sem töltődik, ezért a lista olvasása gyors marad.
    """

    path: Path
    title: str
    audience: str
    grade: str
    subjects: tuple[str, ...]
    slide_count: int
    modified: float


def split_audience(audience: str) -> tuple[str, tuple[str, ...]]:
    """A szabad szöveges közönség mezőből évfolyam és tantárgy(ak).

    A tanár az évfolyamot és a tantárgyat egy mezőbe írja (pl.
    ``9. évfolyam, biológia``); itt választjuk szét a szűréshez.
    """
    grade_parts: list[str] = []
    subjects: list[str] = []
    for part in _AUDIENCE_SPLIT.split(audience or ""):
        part = re.sub(r"\s+", " ", part).strip(" ·\t")
        if not part.strip(". "):
            continue
        lowered = part.lower()
        is_grade = any(word in lowered for word in _GRADE_WORDS) or bool(
            _GRADE_NUMBER.match(part)
        )
        if is_grade:
            if part not in grade_parts:
                grade_parts.append(part)
        else:
            subject = part.rstrip(". ").strip()
            if subject and subject not in subjects:
                subjects.append(subject)
    return ", ".join(grade_parts), tuple(subjects)


def _read_deck_object(path: Path, max_bytes: int = 2 * 1024 * 1024) -> dict[str, Any] | None:
    """A fájl elején álló ``deck`` objektum beolvasása a képek nélkül.

    A mentés a diasort írja előre, a képek base64-je utána következik, ezért
    elég a fájl első szeletét olvasni; nagy projektnél sem töltjük be a képeket.
    """
    decoder = json.JSONDecoder()
    buffer = ""
    try:
        with path.open("r", encoding="utf-8") as handle:
            while True:
                chunk = handle.read(65536)
                buffer += chunk
                marker = buffer.find('"deck"')
                if marker >= 0:
                    start = buffer.find("{", marker + 6)
                    if start >= 0:
                        try:
                            value, _end = decoder.raw_decode(buffer, start)
                        except ValueError:
                            value = None
                        if isinstance(value, dict):
                            return value
                if not chunk or len(buffer) >= max_bytes:
                    return None
    except (OSError, UnicodeDecodeError):
        return None


def read_project_summary(source: str | Path) -> ProjectSummary | None:
    """Egy projekt összefoglalója, vagy None, ha nem DiaStudio projekt."""
    path = Path(source)
    try:
        modified = path.stat().st_mtime
    except OSError:
        return None
    deck = _read_deck_object(path)
    if deck is None:
        return None
    title = str(deck.get("title") or "").strip()
    if not title:
        title = path.name[: -len(PROJECT_SUFFIX)] if path.name.lower().endswith(
            PROJECT_SUFFIX
        ) else path.stem
    audience = re.sub(r"\s+", " ", str(deck.get("audience") or "")).strip()
    grade, subjects = split_audience(audience)
    slides = deck.get("slides")
    return ProjectSummary(
        path=path,
        title=title,
        audience=audience,
        grade=grade,
        subjects=subjects,
        slide_count=len(slides) if isinstance(slides, list) else 0,
        modified=modified,
    )


def list_project_summaries(
    folder: str | Path = PROJECTS_DIR, *, limit: int = 50
) -> list[ProjectSummary]:
    """A mappa projektjei, a legutóbb módosított elöl."""
    folder = Path(folder)
    try:
        files = [path for path in folder.glob(f"*{PROJECT_SUFFIX}") if path.is_file()]
    except OSError:
        return []

    def _modified(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    files = [
        path
        for path in files
        if not path.name.lower().startswith(_SKIPPED_NAMES)
    ]
    files.sort(key=_modified, reverse=True)

    summaries: list[ProjectSummary] = []
    for path in files:
        if len(summaries) >= max(1, limit):
            break
        summary = read_project_summary(path)
        if summary is not None:
            summaries.append(summary)
    return summaries


def default_project_path(deck: Deck) -> Path:
    return PROJECTS_DIR / f"{slugify(deck.title, fallback='diasor', max_length=60)}{PROJECT_SUFFIX}"


def with_project_suffix(destination: str | Path) -> Path:
    destination = Path(destination)
    if not destination.name.lower().endswith(PROJECT_SUFFIX):
        destination = destination.with_name(destination.name + PROJECT_SUFFIX)
    return destination


def _project_folder(source: Path) -> str:
    stem = source.name
    if stem.lower().endswith(PROJECT_SUFFIX):
        stem = stem[: -len(PROJECT_SUFFIX)]
    elif stem.lower().endswith(".json"):
        stem = stem[:-5]
    return slugify(stem, fallback="projekt", max_length=48)


def _safe_image_name(name: str) -> str:
    candidate = Path(str(name or "")).name
    cleaned = _SAFE_NAME.sub("-", candidate).strip("-")
    if not cleaned or cleaned.startswith("."):
        return "kep.webp"
    return cleaned[:96]


def _unique_name(name: str, used: set[str]) -> str:
    """Még nem használt fájlnév (Windowson a kis- és nagybetű azonos)."""
    path = Path(name)
    candidate = name
    number = 2
    while candidate.lower() in used:
        candidate = f"{path.stem}-{number}{path.suffix}"
        number += 1
    used.add(candidate.lower())
    return candidate


def _extract_images(entries: Any, target: Path, warnings: list[str]) -> list[str]:
    names: list[str] = []
    used: set[str] = set()
    if not isinstance(entries, list) or not entries:
        return names
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        warnings.append("A képek mappája nem hozható létre; a képek nélkül nyílt meg a projekt.")
        return names

    for entry in entries:
        if not isinstance(entry, dict):
            names.append("")
            continue
        # Két különböző kép viselheti ugyanazt a nevet: ne írják felül egymást.
        name = _unique_name(_safe_image_name(entry.get("name", "kep.webp")), used)
        data = entry.get("data")
        if not isinstance(data, str):
            names.append("")
            continue
        try:
            raw = base64.b64decode(data, validate=False)
        except (ValueError, TypeError):
            warnings.append(f"A(z) {name} kép adata sérült, kihagytam.")
            names.append("")
            continue
        try:
            (target / name).write_bytes(raw)
        except OSError:
            warnings.append(f"A(z) {name} kép nem írható ki, kihagytam.")
            names.append("")
            continue
        names.append(name)
    return names


__all__ = [
    "LoadedProject",
    "PROJECT_SUFFIX",
    "PROJECT_VERSION",
    "ProjectError",
    "clear_image_cache",
    "default_project_path",
    "load_project",
    "list_project_summaries",
    "project_fingerprint",
    "read_project_summary",
    "save_project",
    "split_audience",
    "with_project_suffix",
    "ProjectSummary",
]
