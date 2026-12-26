"""Alkalmazás-beállítások: .env + környezeti változók, perzisztálás .env-be."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, fields
from pathlib import Path

from dotenv import load_dotenv


def _project_root() -> Path:
    """Az adatok helye: fagyasztott (PyInstaller) buildnél az exe mappája.

    Az egyfájlos exe kicsomagolt moduljai ideiglenes mappában futnak, ezért a
    ``__file__`` alapú gyökér oda mutatna: a .env, a projektek és az exportok
    az exe bezárásakor elvesznének.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


PROJECT_ROOT = _project_root()
ENV_PATH = PROJECT_ROOT / ".env"

ASSETS_DIR = PROJECT_ROOT / "assets"
IMAGES_DIR = ASSETS_DIR / "images"
PLACEHOLDERS_DIR = ASSETS_DIR / "placeholders"
PROJECTS_DIR = PROJECT_ROOT / "projects"
EXPORT_DIR = PROJECT_ROOT / "exports"

# A rögzített mérésekben ez adta a legtartalmasabb magyar diákat.
DEFAULT_MODEL = "gemma3:12b"

VALID_IMAGE_FORMATS = ("webp", "jpeg", "png")
VALID_UI_THEMES = ("studio-light", "studio-dark", "studio-editorial")

# dataclass mező -> .env kulcs
ENV_KEYS: dict[str, str] = {
    "ollama_url": "OLLAMA_URL",
    "ollama_model": "OLLAMA_MODEL",
    "ollama_timeout": "OLLAMA_TIMEOUT",
    "pexels_api_key": "PEXELS_API_KEY",
    "unsplash_access_key": "UNSPLASH_ACCESS_KEY",
    "pixabay_api_key": "PIXABAY_API_KEY",
    "unsplash_hourly_limit": "UNSPLASH_HOURLY_LIMIT",
    "image_provider_order": "IMAGE_PROVIDER_ORDER",
    "image_max_width": "IMAGE_MAX_WIDTH",
    "image_max_height": "IMAGE_MAX_HEIGHT",
    "image_quality": "IMAGE_QUALITY",
    "image_format": "IMAGE_FORMAT",
    "theme": "THEME",
    "ui_theme": "UI_THEME",
    "language": "LANGUAGE",
}

_INT_FIELDS = {
    "ollama_timeout",
    "image_max_width",
    "image_max_height",
    "image_quality",
    "unsplash_hourly_limit",
}


@dataclass
class Settings:
    """A felület Beállítások ablaka és a mag-modulok közös konfigurációja."""

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = DEFAULT_MODEL
    ollama_timeout: int = 180
    pexels_api_key: str = ""
    unsplash_access_key: str = ""
    pixabay_api_key: str = ""
    # Felső korlát; az érvényes értéket az Unsplash válaszfejlécéből
    # (X-Ratelimit-Limit) veszi át a program: demo kulcsnál 50, jóváhagyás után 1000.
    unsplash_hourly_limit: int = 1000
    image_provider_order: str = "pexels,unsplash,pixabay"
    image_max_width: int = 1600
    image_max_height: int = 900
    image_quality: int = 82
    image_format: str = "webp"
    theme: str = "minimal-light"
    ui_theme: str = "studio-light"
    language: str = "hu"

    # ---------- betöltés / mentés ----------

    @classmethod
    def from_env(cls, env_path: Path | str = ENV_PATH) -> "Settings":
        env_path = Path(env_path)
        if env_path.is_file():
            # A már beállított környezeti változókat nem írjuk felül.
            load_dotenv(env_path, override=False)

        kwargs: dict[str, object] = {}
        for name, key in ENV_KEYS.items():
            raw = os.environ.get(key)
            if raw is None:
                continue
            raw = raw.strip()
            if raw == "":
                continue
            kwargs[name] = _coerce(name, raw)
        return cls(**kwargs)

    def save(self, env_path: Path | str = ENV_PATH) -> Path:
        """Beállítások kiírása .env-be, a többi sort érintetlenül hagyva."""
        env_path = Path(env_path)
        lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
        wanted = {ENV_KEYS[f.name]: f.name for f in fields(self)}
        handled: set[str] = set()
        out: list[str] = []

        for line in lines:
            stripped = line.strip()
            key = stripped.split("=", 1)[0].strip() if "=" in stripped else ""
            if stripped and not stripped.startswith("#") and key in wanted:
                if key in handled:  # duplikált kulcs kihagyása
                    continue
                handled.add(key)
                out.append(f"{key}={_stringify(getattr(self, wanted[key]))}")
            else:
                out.append(line)

        missing = [k for k in wanted if k not in handled]
        if missing and out and out[-1].strip():
            out.append("")
        for key in missing:
            out.append(f"{key}={_stringify(getattr(self, wanted[key]))}")

        env_path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(out).rstrip("\n") + "\n"
        env_path.write_text(text, encoding="utf-8")
        return env_path

    # ---------- normalizálás ----------

    def normalized(self) -> "Settings":
        """Ésszerű határok közé szorított másolat (a felület is ezt használja)."""
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data["ollama_url"] = (self.ollama_url or "http://127.0.0.1:11434").rstrip("/")
        data["ollama_model"] = self.ollama_model.strip() or DEFAULT_MODEL
        data["ollama_timeout"] = _clamp(self.ollama_timeout, 10, 900)
        data["image_max_width"] = _clamp(self.image_max_width, 320, 3840)
        data["image_max_height"] = _clamp(self.image_max_height, 180, 2160)
        data["image_quality"] = _clamp(self.image_quality, 40, 95)
        data["unsplash_hourly_limit"] = _clamp(self.unsplash_hourly_limit, 1, 5000)
        data["image_format"] = (
            self.image_format.lower()
            if self.image_format.lower() in VALID_IMAGE_FORMATS
            else "webp"
        )
        order = [p.strip().lower() for p in (self.image_provider_order or "").split(",") if p.strip()]
        data["image_provider_order"] = ",".join(order) or "pexels,unsplash,pixabay"
        data["theme"] = self.theme or "minimal-light"
        data["ui_theme"] = (
            self.ui_theme if self.ui_theme in VALID_UI_THEMES else "studio-light"
        )
        data["language"] = self.language or "hu"
        for key in ("pexels_api_key", "unsplash_access_key", "pixabay_api_key"):
            data[key] = (getattr(self, key) or "").strip()
        return Settings(**data)


def _coerce(name: str, raw: str):
    if name in _INT_FIELDS:
        try:
            return int(float(raw))
        except ValueError:
            raise ValueError(f"A(z) {ENV_KEYS[name]} értéke nem szám: {raw!r}") from None
    return raw


def _stringify(value: object) -> str:
    text = "" if value is None else str(value)
    if any(ch in text for ch in ' "\n#'):
        text = '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def load_settings(env_path: Path | str = ENV_PATH) -> Settings:
    try:
        return Settings.from_env(env_path).normalized()
    except ValueError:
        # Hibás .env érték ne akassza meg az indítást.
        return Settings().normalized()


def ensure_directories() -> None:
    for directory in (ASSETS_DIR, IMAGES_DIR, PLACEHOLDERS_DIR, PROJECTS_DIR, EXPORT_DIR):
        directory.mkdir(parents=True, exist_ok=True)
