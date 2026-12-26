"""Képkeresés több forrásból, tartalékkal; a választott kép helyi mentése."""

from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from pathlib import Path

import requests

from ..config import IMAGES_DIR, PLACEHOLDERS_DIR, Settings
from ..models import Deck, Layout
from ..templates.themes import Theme
from ..utils import slugify
from .optimizer import ImageAsset, ImageProcessingError, optimize_image, suffix_for
from .placeholder import create_placeholder
from .providers import (
    USER_AGENT,
    ImageProvider,
    ImageResult,
    ProviderError,
    build_providers,
)

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 60 * 1024 * 1024
DOWNLOAD_TIMEOUT = 25

# Egy keresés legfeljebb ennyi kulcsszó-változatot próbál szolgáltatónként.
# Az Openverse kulcs nélkül naponta csak néhány keresést enged, ezért kímélni kell.
MAX_SEARCH_REQUESTS = 2
SEARCH_CACHE_TTL = 1800.0

# Egyszerű magyar → angol kifejezés-fallback a képkereséshez.
HU_EN = {
    "iskola": "school",
    "tanulás": "learning",
    "tanulas": "learning",
    "diák": "student",
    "diak": "student",
    "tanár": "teacher",
    "tanar": "teacher",
    "osztály": "classroom",
    "osztaly": "classroom",
    "könyv": "book",
    "konyv": "book",
    "tudomány": "science",
    "tudomany": "science",
    "technológia": "technology",
    "technologia": "technology",
    "számítógép": "computer",
    "szamitogep": "computer",
    "gép": "machine",
    "történelem": "history",
    "tortenelem": "history",
    "múlt": "past",
    "jövő": "future",
    "jovo": "future",
    "természet": "nature",
    "termeszet": "nature",
    "környezet": "environment",
    "kornyezet": "environment",
    "város": "city",
    "varos": "city",
    "ember": "people",
    "emberek": "people",
    "csapat": "team",
    "csapatmunka": "teamwork",
    "munka": "work",
    "iroda": "office",
    "tárgyalás": "meeting",
    "targyalas": "meeting",
    "adat": "data",
    "adatok": "data",
    "grafikon": "chart",
    "növekedés": "growth",
    "novekedes": "growth",
    "siker": "success",
    "ötlet": "idea",
    "otlet": "idea",
    "kreativitás": "creativity",
    "kreativitas": "creativity",
    "gondolkodás": "thinking",
    "gondolkodas": "thinking",
    "egészség": "health",
    "egeszseg": "health",
    "táplálkozás": "nutrition",
    "taplalkozas": "nutrition",
    "sport": "sport",
    "zene": "music",
    "művészet": "art",
    "muveszet": "art",
    "építészet": "architecture",
    "epiteszet": "architecture",
    "utazás": "travel",
    "utazas": "travel",
    "tenger": "sea",
    "hegy": "mountain",
    "erdő": "forest",
    "erdo": "forest",
    "állat": "animal",
    "allat": "animal",
    "növény": "plant",
    "noveny": "plant",
    "űr": "space",
    "ur": "space",
    "világ": "world",
    "vilag": "world",
    "gazdaság": "economy",
    "gazdasag": "economy",
    "pénz": "money",
    "penz": "money",
    "piac": "market",
    "jog": "law",
    "társadalom": "society",
    "tarsadalom": "society",
    "kommunikáció": "communication",
    "kommunikacio": "communication",
    "nyelv": "language",
    "matematika": "mathematics",
    "fizika": "physics",
    "kémia": "chemistry",
    "kemia": "chemistry",
    "biológia": "biology",
    "biologia": "biology",
    "földrajz": "geography",
    "foldrajz": "geography",
    "irodalom": "literature",
    "zöld": "green",
    "zold": "green",
    "fenntartható": "sustainable",
    "fenntarthato": "sustainable",
    "energia": "energy",
    "víz": "water",
    "viz": "water",
}

_STOPWORDS = {
    "a", "az", "egy", "és", "es", "vagy", "de", "hogy", "mint", "már", "mar",
    "van", "vannak", "lesz", "kell", "lehet", "ez", "azt", "ezt", "nem", "is",
    "the", "and", "of", "for", "with", "about", "into", "from", "that", "this",
}


class ImageService:
    """Egy programfutás alatt egy példány él, hogy a keresések ne ismétlődjenek."""

    def __init__(
        self,
        settings: Settings,
        images_dir: Path | str = IMAGES_DIR,
        providers: list[ImageProvider] | None = None,
        *,
        clock=time.time,
        cache_ttl: float = SEARCH_CACHE_TTL,
    ) -> None:
        self.settings = settings
        self.images_dir = Path(images_dir)
        self.providers = providers if providers is not None else build_providers(settings)
        # Az utolsó keresés hibái forrásonként; találat mellett is lehet.
        self.errors: list[str] = []
        self._clock = clock
        self._cache_ttl = cache_ttl
        self._cache: dict[tuple, tuple[float, list[ImageResult]]] = {}

    @property
    def provider_labels(self) -> list[str]:
        return [provider.label for provider in self.providers]

    def search(
        self, query: str, orientation: str = "any", per_page: int = 12
    ) -> list[ImageResult]:
        """Találatok sorban a forrásokból; a következő csak akkor kell, ha kevés a kép.

        Ha egyik forrás sem válaszolt, `ProviderError`; ha csak nincs találat, üres lista.
        """
        self.errors = []
        answered = False
        results: dict[str, ImageResult] = {}
        for variant in self.build_query_variants(query)[:MAX_SEARCH_REQUESTS]:
            for provider in self.providers:
                try:
                    batch = self._provider_search(provider, variant, per_page, orientation)
                except ProviderError as exc:
                    if str(exc) not in self.errors:
                        self.errors.append(str(exc))
                    continue
                answered = True
                for result in batch:
                    results.setdefault(result.download_url, result)
                if len(results) >= per_page // 2:
                    return list(results.values())[:per_page]
        if not answered and self.errors:
            raise ProviderError(" ".join(self.errors))
        return list(results.values())

    def _provider_search(
        self, provider: ImageProvider, variant: str, per_page: int, orientation: str
    ) -> list[ImageResult]:
        """Gyorsítótárazott keresés (a találatok 30 percig élnek)."""
        key = (provider.name, variant.strip().lower(), per_page, orientation)
        now = self._clock()
        cached = self._cache.get(key)
        if cached is not None and cached[0] > now:
            return cached[1]
        batch = provider.search(variant, per_page=per_page, orientation=orientation)
        self._cache[key] = (now + self._cache_ttl, batch)
        return batch

    def import_result(self, result: ImageResult, query: str) -> ImageAsset:
        """A kiválasztott kép letöltése és mentése; utána internet nélkül is megvan."""
        digest = hashlib.sha1(result.download_url.encode("utf-8")).hexdigest()[:10]
        return self._save(self._download(result.download_url), query or result.source, digest)

    def import_file(self, path: Path | str) -> ImageAsset:
        """Saját kép a gépről: átméretezett másolat, az eredeti fájl érintetlen marad."""
        path = Path(path)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ImageProcessingError("Ez a képfájl túl nagy. Válassz 60 MB-nál kisebbet.")
        data = path.read_bytes()
        return self._save(data, path.stem, hashlib.sha1(data).hexdigest()[:10])

    @staticmethod
    def build_query_variants(query: str) -> list[str]:
        """A beírt kifejezés, majd angolra fordítva vagy egyszerűsítve."""
        base = re.sub(r"[\s_,;]+", " ", query or "").strip()
        tokens = [token for token in re.split(r"[\s,;:/]+", base) if token]
        meaningful = [token for token in tokens if _fold(token) not in _STOPWORDS] or tokens
        translated = [HU_EN.get(token.lower()) or HU_EN.get(_fold(token)) for token in meaningful]
        candidates = [base, " ".join(meaningful[:3])]
        if any(translated):
            # Magyar szóra az angol megfelelő ad találatot, ezért az megy előre.
            words = [new or old for new, old in zip(translated, meaningful)]
            candidates.insert(0, " ".join(words[:4]))
        variants: list[str] = []
        for candidate in candidates:
            if candidate and candidate.lower() not in (known.lower() for known in variants):
                variants.append(candidate)
        return variants

    # ---------- belső ----------

    def _save(self, data: bytes, name: str, digest: str) -> ImageAsset:
        stem = slugify(name, fallback="kep", max_length=48)
        suffix = suffix_for(self.settings.image_format)
        return optimize_image(
            data,
            self.images_dir / f"{stem}-{digest}{suffix}",
            max_width=self.settings.image_max_width,
            max_height=self.settings.image_max_height,
            quality=self.settings.image_quality,
            image_format=self.settings.image_format,
        )

    @staticmethod
    def _download(url: str) -> bytes:
        failed = "A kiválasztott képet nem sikerült letölteni. Válassz másikat."
        try:
            with requests.get(
                url,
                timeout=DOWNLOAD_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
                stream=True,
            ) as response:
                kind = response.headers.get("Content-Type", "image/")
                if response.status_code >= 400 or not kind.startswith("image/"):
                    raise ProviderError(failed)
                data = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    data += chunk
                    if len(data) > MAX_DOWNLOAD_BYTES:
                        raise ProviderError("Ez a kép túl nagy. Válassz másikat.")
                return bytes(data)
        except requests.RequestException as exc:
            raise ProviderError(
                "A kép letöltése megszakadt. Ellenőrizd az internetkapcsolatot, "
                "és próbáld újra."
            ) from exc


def _placeholder_name(label: str, theme: Theme) -> str:
    """Címenként és témánként egyedi fájlnév, hogy két dia képe ne ütközzön."""
    digest = hashlib.sha1(f"{label.strip()}|{theme.key}".encode("utf-8")).hexdigest()[:10]
    return f"{slugify(label, fallback='dia')}-{digest}.webp"


def _fold(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch)
    )


def ensure_placeholders(
    deck: Deck,
    theme: Theme,
    placeholders_dir: Path | str = PLACEHOLDERS_DIR,
    *,
    force: bool = False,
) -> int:
    """Minden képhelyes, de kép nélküli dia kap helyi illusztrációt export előtt."""
    directory = Path(placeholders_dir)
    created = 0
    for slide in deck.slides:
        if slide.layout not in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT):
            continue
        if slide.image_path and Path(slide.image_path).is_file() and not force:
            continue
        destination = directory / _placeholder_name(slide.title, theme)
        try:
            asset = create_placeholder(
                destination, theme, label=slide.title
            )
        except OSError:
            continue
        slide.image_path = str(asset.path)
        created += 1
    return created


__all__ = ["HU_EN", "ImageService", "ensure_placeholders"]
