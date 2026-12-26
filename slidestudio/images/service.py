"""Képkeresés több forrásból, nyelvi fallbackkel, gyorsítótárral és placeholderrel."""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import requests

from ..config import IMAGES_DIR, PLACEHOLDERS_DIR, Settings
from ..models import Deck, Layout
from ..templates.themes import Theme
from ..utils import slugify
from .optimizer import ImageAsset, ImageProcessingError, optimize_image, suffix_for
from .placeholder import create_placeholder
from .providers import (
    ImageProvider,
    ImageResult,
    ProviderError,
    attributed_url,
    build_providers,
    provider_label,
)

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
DOWNLOAD_TIMEOUT = 25

# Egy keresés legfeljebb ennyi kulcsszó-változatot próbál szolgáltatónként.
# Az Unsplash fejlesztői kulcsa óránként 50 kérést enged, ezért kímélni kell.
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
_GENERIC_QUERIES = ("minimal abstract texture", "calm neutral background")


@dataclass
class ImageReport:
    downloaded: int = 0
    placeholders: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        parts = [f"{self.downloaded} letöltött kép"]
        if self.placeholders:
            parts.append(f"{self.placeholders} placeholder")
        if self.errors:
            parts.append(f"{len(self.errors)} kihagyott forrás")
        return ", ".join(parts)


class ImageService:
    def __init__(
        self,
        settings: Settings,
        images_dir: Path | str = IMAGES_DIR,
        placeholders_dir: Path | str = PLACEHOLDERS_DIR,
        providers: list[ImageProvider] | None = None,
        *,
        clock=time.time,
        cache_ttl: float = SEARCH_CACHE_TTL,
    ) -> None:
        self.settings = settings
        self.images_dir = Path(images_dir)
        self.placeholders_dir = Path(placeholders_dir)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.placeholders_dir.mkdir(parents=True, exist_ok=True)
        self.providers = providers if providers is not None else build_providers(settings)
        self.report = ImageReport()
        self.max_search_requests = MAX_SEARCH_REQUESTS
        self._clock = clock
        self._cache_ttl = cache_ttl
        self._cache: dict[tuple, tuple[float, list[ImageResult]]] = {}
        self._api_calls = 0

    # ---------- nyilvános API ----------

    def attach_images(self, deck: Deck, theme: Theme, only_missing: bool = True) -> Deck:
        for slide in deck.slides:
            needs_image = slide.layout in (Layout.IMAGE_LEFT, Layout.IMAGE_RIGHT)
            if not (needs_image or slide.image_query):
                continue
            if only_missing and slide.image_path and Path(slide.image_path).is_file():
                continue
            query = slide.image_query or slide.title
            asset = self.find_image(query, theme)
            slide.image_path = str(asset.path)
            if not slide.image_query:
                slide.image_query = query
        return deck

    def find_image(self, query: str, theme: Theme) -> ImageAsset:
        """Egy kép a diára: legfeljebb 2 API-kérés, utána helyi placeholder."""
        query = (query or "").strip()
        cache_path = self._cache_path(query, theme)
        if cache_path.is_file():
            return ImageAsset(path=cache_path, width=0, height=0, source="cache")

        if not self.providers:
            asset = self._placeholder(query, theme)
            self.report.placeholders += 1
            self.report.errors.append(
                "Nincs beállított kép API-kulcs – helyi placeholder készült."
            )
            return asset

        for variant in self.planned_variants(query, self.max_search_requests):
            for provider in self.providers:
                try:
                    results = self._provider_search(provider, variant, 6, "landscape")
                except ProviderError as exc:
                    if str(exc) not in self.report.errors:
                        self.report.errors.append(str(exc))
                    continue
                for result in results:
                    asset = self._try_download(result, cache_path)
                    if asset:
                        self.report.downloaded += 1
                        self.record_credit(asset, query, variant)
                        provider.notify_download(result)
                        return asset

        asset = self._placeholder(query, theme)
        self.report.placeholders += 1
        return asset

    # ---------- kereső (stock kép tallózó) ----------

    @property
    def has_providers(self) -> bool:
        return bool(self.providers)

    @property
    def provider_labels(self) -> list[str]:
        return [provider.label for provider in self.providers]

    @property
    def remaining_requests(self) -> int | None:
        """A legszűkebb óránkénti kéréskeret maradéka (pl. Unsplash: 50)."""
        values = [
            value
            for value in (getattr(p, "remaining", None) for p in self.providers)
            if isinstance(value, int)
        ]
        return min(values) if values else None

    def quota_label(self) -> str:
        remaining = self.remaining_requests
        if remaining is None:
            return ""
        return f"{remaining} kérés maradt ebben az órában"

    def planned_variants(self, query: str, limit: int | None = None) -> list[str]:
        """A kereséshez ténylegesen elküldött kulcsszó-változatok (generikus nélkül)."""
        limit = self.max_search_requests if limit is None else max(1, int(limit))
        variants: list[str] = []
        for variant in self.build_query_variants(query):
            if variant in _GENERIC_QUERIES:
                continue
            if any(variant.lower() == known.lower() for known in variants):
                continue
            variants.append(variant)
            if len(variants) >= limit:
                break
        return variants

    def _provider_search(
        self, provider: ImageProvider, variant: str, per_page: int, orientation: str
    ) -> list[ImageResult]:
        """Gyorsítótárazott szolgáltatói keresés (a találatok 30 percig élnek)."""
        key = (
            provider.name,
            variant.strip().lower(),
            int(per_page),
            (orientation or "any").lower(),
        )
        now = self._clock()
        cached = self._cache.get(key)
        if cached is not None and cached[0] > now:
            return cached[1]
        batch = provider.search(variant, per_page=per_page, orientation=orientation)
        self._api_calls += 1
        self._cache[key] = (now + self._cache_ttl, batch)
        return batch

    def search(
        self, query: str, orientation: str = "any", per_page: int = 12
    ) -> list[ImageResult]:
        """Vízjelmentes találatok több forrásból, kulcsszó-változatokkal.

        Találatok híján üres listát ad vissza; a szolgáltatói hibák a
        `report.errors` listában olvashatók.
        """
        if not self.providers:
            raise ProviderError(
                "Nincs beállított kép API-kulcs. Add meg a Pexels, Unsplash "
                "vagy Pixabay kulcsot a Beállításokban."
            )
        self.report = ImageReport()
        self._api_calls = 0
        per_page = max(4, min(30, int(per_page)))
        budget = self.max_search_requests * max(1, len(self.providers))
        results: list[ImageResult] = []
        seen: set[str] = set()
        for variant in self.planned_variants(query, self.max_search_requests):
            if self._api_calls >= budget:
                break
            for provider in self.providers:
                if self._api_calls >= budget:
                    break
                try:
                    batch = self._provider_search(
                        provider, variant, per_page, orientation
                    )
                except ProviderError as exc:
                    message = str(exc)
                    if message not in self.report.errors:
                        self.report.errors.append(message)
                    continue
                for result in batch:
                    if result.download_url in seen:
                        continue
                    seen.add(result.download_url)
                    results.append(result)
            # Ha az első változat már elég találatot adott, nem költünk több kérést.
            if len(results) >= per_page // 2:
                break
        return results

    def import_result(self, result: ImageResult, query: str) -> ImageAsset:
        """Kiválasztott találat letöltése, optimalizálása és helyi cache-elése."""
        destination = self._stock_path(result, query)
        asset = self._try_download(result, destination)
        if asset is None:
            raise ProviderError(
                "A kiválasztott kép letöltése nem sikerült. Próbálj másikat."
            )
        self.report.downloaded += 1
        self.record_credit(asset, query, query)
        provider = next(
            (p for p in self.providers if p.name == result.source), None
        )
        if provider is not None:
            provider.notify_download(result)
        return asset

    def _stock_path(self, result: ImageResult, query: str) -> Path:
        digest = hashlib.sha1(result.download_url.encode("utf-8")).hexdigest()[:10]
        name = slugify(query or result.source) or "stock"
        return self.images_dir / (
            f"stock-{name}-{digest}{suffix_for(self.settings.image_format)}"
        )

    @staticmethod
    def build_query_variants(query: str) -> list[str]:
        """Eredeti → egyszerűsített → angol → általános kifejezés."""
        base = re.sub(r"\s+", " ", (query or "").strip())
        if not base:
            return list(_GENERIC_QUERIES)

        tokens = [t for t in re.split(r"[\s,;:/]+", base) if t]
        meaningful = [t for t in tokens if _fold(t) not in _STOPWORDS] or tokens
        simplified = " ".join(meaningful[:3])

        translated_tokens: list[str] = []
        for token in meaningful[:4]:
            key = _fold(token)
            translated_tokens.append(HU_EN.get(key, token))
        translated = " ".join(translated_tokens[:4])

        variants: list[str] = []
        for candidate in (base, simplified, translated, _ascii(simplified), _ascii(translated)):
            candidate = candidate.strip()
            if candidate and candidate.lower() not in (v.lower() for v in variants):
                variants.append(candidate)
        variants.extend(_GENERIC_QUERIES)
        return variants

    # ---------- belső ----------

    def _cache_path(self, query: str, theme: Theme) -> Path:
        digest = hashlib.sha1(
            f"{query.strip().lower()}|{theme.key}|{self.settings.image_max_width}"
            f"x{self.settings.image_max_height}|{self.settings.image_format}".encode("utf-8")
        ).hexdigest()[:16]
        name = slugify(query) or "kep"
        return self.images_dir / f"{name}-{digest}{suffix_for(self.settings.image_format)}"

    def _try_download(self, result: ImageResult, destination: Path) -> ImageAsset | None:
        response: requests.Response | None = None
        try:
            response = requests.get(
                result.download_url,
                timeout=DOWNLOAD_TIMEOUT,
                headers={"User-Agent": "DiaStudio/1.0"},
                stream=True,
            )
            if response.status_code >= 400:
                self.report.errors.append(f"{result.source}: HTTP {response.status_code}")
                return None
            content_type = response.headers.get("Content-Type", "")
            if content_type and not content_type.startswith("image/"):
                self.report.errors.append(f"{result.source}: nem kép tartalom ({content_type})")
                return None

            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_content(64 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > MAX_DOWNLOAD_BYTES:
                    self.report.errors.append(f"{result.source}: a kép túl nagy")
                    return None
                chunks.append(chunk)
            if size < 1024:
                return None
            data = b"".join(chunks)
        except requests.RequestException as exc:
            self.report.errors.append(f"{result.source}: letöltési hiba ({exc.__class__.__name__})")
            return None
        finally:
            if response is not None:
                response.close()

        try:
            asset = optimize_image(
                data,
                destination,
                max_width=self.settings.image_max_width,
                max_height=self.settings.image_max_height,
                quality=self.settings.image_quality,
                image_format=self.settings.image_format,
            )
        except ImageProcessingError as exc:
            self.report.errors.append(str(exc))
            return None

        asset.source = result.source
        asset.author = result.author
        asset.page_url = result.page_url
        asset.url = result.download_url
        asset.author_url = result.author_url
        return asset

    def _placeholder(self, query: str, theme: Theme) -> ImageAsset:
        destination = self.placeholders_dir / _placeholder_name(query, theme)
        return create_placeholder(
            destination,
            theme,
            label=query or "Dia illusztráció",
            width=min(1600, self.settings.image_max_width * 2),
            height=min(900, self.settings.image_max_height * 2),
        )

    def record_credit(self, asset: ImageAsset, query: str, variant: str) -> None:
        credits_path = self.images_dir / "credits.json"
        entries: list[dict] = []
        if credits_path.is_file():
            try:
                entries = json.loads(credits_path.read_text(encoding="utf-8"))
                if not isinstance(entries, list):
                    entries = []
            except (ValueError, OSError):
                entries = []
        entries.append(
            {
                "file": asset.path.name,
                "query": query,
                "search_term": variant,
                "source": asset.source,
                "author": asset.author,
                "page": asset.page_url,
                "hotlink": asset.url,
                "photographer_url": attributed_url(asset.author_url),
            }
        )
        try:
            credits_path.write_text(
                json.dumps(entries[-500:], ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass


def _placeholder_name(label: str, theme: Theme) -> str:
    """Címenként és témánként egyedi fájlnév, hogy két dia képe ne ütközzön."""
    digest = hashlib.sha1(f"{label.strip()}|{theme.key}".encode("utf-8")).hexdigest()[:10]
    return f"{slugify(label, fallback='dia')}-{digest}.webp"


def _fold(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch)
    )


def _ascii(text: str) -> str:
    folded = _fold(text)
    return re.sub(r"[^a-z0-9 ]+", " ", folded).strip()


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
        destination = directory / _placeholder_name(slide.image_query or slide.title, theme)
        try:
            asset = create_placeholder(
                destination, theme, label=slide.image_query or slide.title
            )
        except OSError:
            continue
        slide.image_path = str(asset.path)
        created += 1
    return created


__all__ = ["HU_EN", "ImageReport", "ImageService", "ensure_placeholders", "provider_label"]
