"""Vízjelmentes stock képforrások: Pexels, Unsplash, Pixabay.

Mindhárom szolgáltató hivatalos API-t ad, és a letöltött kép a licenc szerint
attribúcióval használható. A Wikimedia Commons nem szerepel a listán, mert
nem ad egységes, ellenőrizhető képminőséget; a három API viszont kizárólag
vízjel nélküli, nagy felbontású fotókat szolgáltat.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from ..config import ASSETS_DIR, Settings

USER_AGENT = "DiaStudio/1.0 (minimal slide deck builder)"
TIMEOUT = 20
RATE_WINDOW = 3600.0
USAGE_PATH = ASSETS_DIR / "images" / "api_usage.json"

ORIENTATIONS = ("any", "landscape", "portrait", "square")

PROVIDER_LABELS = {
    "pexels": "Pexels",
    "unsplash": "Unsplash",
    "pixabay": "Pixabay",
}

# Az Unsplash API-előírás szerint minden Unsplash-re mutató linkre kell utm.
UTM_SOURCE = "dia_studio"
UTM_MEDIUM = "referral"
UNSPLASH_HOME = "https://unsplash.com/"


def attributed_url(url: str) -> str:
    """Unsplash-link utm paraméterekkel (?utm_source=dia_studio&utm_medium=referral)."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return url.strip()
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["utm_source"] = UTM_SOURCE
    query["utm_medium"] = UTM_MEDIUM
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


def unsplash_link() -> str:
    """Az Unsplash főoldal ugyanezekkel az utm paraméterekkel."""
    return attributed_url(UNSPLASH_HOME)


def attribution_html(
    author: str = "",
    source: str = "",
    *,
    author_url: str = "",
    page_url: str = "",
    suffix: str = "",
) -> str:
    """Linkelt fotó-attribúció a felülethez: a fotós neve és a forrás is kattintható."""
    label = provider_label(source) if source else ""
    name = escape((author or "").strip()) or "ismeretlen szerző"
    profile = attributed_url(author_url)
    author_html = (
        f'<a href="{escape(profile, quote=True)}">{name}</a>' if profile else name
    )
    if label and (source or "").lower() == "unsplash":
        home = escape(unsplash_link(), quote=True)
        label_html = f'<a href="{home}">{escape(label)}</a>'
    elif label and page_url:
        label_html = f'<a href="{escape(page_url, quote=True)}">{escape(label)}</a>'
    else:
        label_html = escape(label)
    text = f"Fotó: {author_html}" + (f" · {label_html}" if label_html else "")
    if suffix:
        text += f" · {escape(suffix)}"
    return text


class ProviderError(RuntimeError):
    """Egy szolgáltató hívása sikertelen (a többi még próbálkozhat)."""


class RequestBudget:
    """Csúszóablakos óránkénti kéréskeret, tartósan a lemezen is számlálva.

    Az Unsplash fejlesztői kulcsa óránként 50 kérést enged, ezért a keretet
    nem elég memóriában tartani: újraindítás után sem szabad túllépni.
    """

    def __init__(
        self,
        limit: int = 50,
        *, provider: str = "unsplash",
        state_path: Path | str | None = USAGE_PATH,
        window: float = RATE_WINDOW,
        clock=time.time,
    ) -> None:
        self.limit = max(1, int(limit))
        self.provider = provider
        self.state_path = Path(state_path) if state_path else None
        self.window = float(window)
        self._clock = clock
        self._stamps: list[float] | None = None

    # ---------- számlálás ----------

    def _load(self) -> list[float]:
        if self._stamps is not None:
            return self._stamps
        stamps: list[float] = []
        if self.state_path is not None and self.state_path.is_file():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                data = {}
            raw = data.get(self.provider) if isinstance(data, dict) else None
            if isinstance(raw, list):
                stamps = [float(v) for v in raw if isinstance(v, (int, float))]
        self._stamps = stamps
        return stamps

    def _prune(self, now: float) -> list[float]:
        cutoff = now - self.window
        stamps = [s for s in self._load() if s > cutoff]
        self._stamps = stamps
        return stamps

    def remaining(self) -> int:
        return max(0, self.limit - len(self._prune(self._clock())))

    def exhausted(self) -> bool:
        return self.remaining() <= 0

    def try_consume(self, count: int = 1) -> bool:
        """Kér egy helyet a keretből; False, ha nincs már rá lehetőség."""
        now = self._clock()
        stamps = self._prune(now)
        if len(stamps) + count > self.limit:
            return False
        stamps.extend([now] * max(1, count))
        self._save()
        return True

    def set_limit(self, limit: int) -> None:
        """A szerver által közölt óránkénti keret átvétele (pl. 50 → 1000)."""
        self.limit = max(1, int(limit))

    def freeze(self) -> None:
        """Túllépés (HTTP 429) után a keret a mostani felhasználásnál megáll."""
        self.limit = len(self._prune(self._clock()))

    def _save(self) -> None:
        if self.state_path is None:
            return
        data: dict = {}
        if self.state_path.is_file():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (ValueError, OSError):
                data = {}
        data[self.provider] = list(self._stamps or [])
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            # A számlálás memóriában akkor is működik tovább.
            pass


@dataclass(frozen=True)
class ImageResult:
    download_url: str
    source: str
    author: str = ""
    page_url: str = ""
    author_url: str = ""
    width: int = 0
    height: int = 0
    preview_url: str = ""
    label: str = ""
    download_location: str = ""

    @property
    def orientation(self) -> str:
        if not self.width or not self.height:
            return "ismeretlen"
        ratio = self.width / self.height
        if ratio > 1.12:
            return "fekvő"
        if ratio < 0.89:
            return "álló"
        return "négyzet"


def provider_label(name: str) -> str:
    return PROVIDER_LABELS.get((name or "").lower(), (name or "").title())


class ImageProvider:
    name: str = "provider"
    label: str = ""

    def __init__(self, api_key: str = "") -> None:
        self.api_key = (api_key or "").strip()

    def available(self) -> bool:
        return bool(self.api_key)

    def search(
        self, query: str, per_page: int = 8, orientation: str = "landscape"
    ) -> list[ImageResult]:  # pragma: no cover - hálózat
        raise NotImplementedError

    def notify_download(self, result: ImageResult) -> bool:
        """Jelzés a szolgáltatónak, hogy a képet felhasználtuk (ha kéri)."""
        return False

    def _observe_response(self, response: requests.Response) -> None:
        """A válasz fejléceiből tanulhat a szolgáltató (pl. óránkénti keret)."""

    def _get(self, url: str, *, params: dict, headers: dict | None = None) -> dict:
        request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        try:
            response = requests.get(
                url, params=params, headers=request_headers, timeout=TIMEOUT
            )
        except requests.RequestException as exc:
            raise ProviderError(f"{self.label}: hálózati hiba ({exc.__class__.__name__})") from exc
        self._observe_response(response)
        if response.status_code in (401, 403):
            raise ProviderError(f"{self.label}: érvénytelen vagy lejárt API-kulcs")
        if response.status_code == 429:
            raise ProviderError(f"{self.label}: elérted a lekérdezési limitet")
        if response.status_code >= 400:
            raise ProviderError(f"{self.label}: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(f"{self.label}: nem JSON válasz") from exc


class PexelsProvider(ImageProvider):
    name = "pexels"
    label = "Pexels"
    URL = "https://api.pexels.com/v1/search"
    ORIENTATIONS = {"landscape": "landscape", "portrait": "portrait", "square": "square"}

    def search(
        self, query: str, per_page: int = 8, orientation: str = "landscape"
    ) -> list[ImageResult]:
        params: dict = {"query": query, "per_page": per_page}
        mapped = self.ORIENTATIONS.get(orientation)
        if mapped:
            params["orientation"] = mapped
        payload = self._get(self.URL, params=params, headers={"Authorization": self.api_key})
        results: list[ImageResult] = []
        for photo in payload.get("photos", []) or []:
            src = photo.get("src") or {}
            url = src.get("large2x") or src.get("large") or src.get("original")
            if not url:
                continue
            results.append(
                ImageResult(
                    download_url=url,
                    source=self.name,
                    author=photo.get("photographer", "") or "",
                    page_url=photo.get("url", "") or "",
                    width=int(photo.get("width") or 0),
                    height=int(photo.get("height") or 0),
                    preview_url=src.get("medium") or src.get("small") or url,
                    label=photo.get("alt", "") or "",
                )
            )
        return results


class UnsplashProvider(ImageProvider):
    name = "unsplash"
    label = "Unsplash"
    URL = "https://api.unsplash.com/search/photos"
    ORIENTATIONS = {"landscape": "landscape", "portrait": "portrait", "square": "squarish"}

    def __init__(self, api_key: str = "", budget: RequestBudget | None = None) -> None:
        super().__init__(api_key)
        self.budget = budget

    @property
    def remaining(self) -> int | None:
        return None if self.budget is None else self.budget.remaining()

    def _authorized(self, url: str, params: dict) -> dict:
        """Kérés a kéréskeret terhére; a kulcs fejlécben megy, nem URL-ben."""
        if self.budget is not None and not self.budget.try_consume():
            raise ProviderError(
                f"{self.label}: elfogyott az óránkénti kéréskeret "
                f"({self.budget.limit} kérés/óra). A már letöltött képek és a "
                "helyi placeholder továbbra is használható; a keret legkésőbb "
                "egy óra múlva újra feltöltődik."
            )
        return self._get(
            url, params=params, headers={"Authorization": f"Client-ID {self.api_key}"}
        )

    def search(
        self, query: str, per_page: int = 8, orientation: str = "landscape"
    ) -> list[ImageResult]:
        params: dict = {
            "query": query,
            "per_page": max(1, min(30, int(per_page))),
            "content_filter": "high",
        }
        mapped = self.ORIENTATIONS.get(orientation)
        if mapped:
            params["orientation"] = mapped
        payload = self._authorized(self.URL, params)
        results: list[ImageResult] = []
        for photo in payload.get("results", []) or []:
            urls = photo.get("urls") or {}
            url = urls.get("regular") or urls.get("full")
            if not url:
                continue
            user = photo.get("user") or {}
            links = photo.get("links") or {}
            results.append(
                ImageResult(
                    download_url=url,
                    source=self.name,
                    author=user.get("name", "") or "",
                    page_url=links.get("html", "") or "",
                    author_url=(user.get("links") or {}).get("html", "") or "",
                    width=int(photo.get("width") or 0),
                    height=int(photo.get("height") or 0),
                    preview_url=urls.get("small") or urls.get("thumb") or url,
                    label=(photo.get("alt_description") or photo.get("description") or "") or "",
                    download_location=links.get("download_location", "") or "",
                )
            )
        return results

    def _observe_response(self, response: requests.Response) -> None:
        """Az Unsplash a válasz fejlécében közli az érvényes óránkénti keretet.

        Demo kulcsnál 50, jóváhagyás után 1000 – így a program magától a helyes
        értékkel számol, és nem kell kézzel átállítani semmit.
        """
        if self.budget is None:
            return
        if response.status_code == 429:
            self.budget.freeze()
            return
        raw = response.headers.get("X-Ratelimit-Limit")
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            return
        if value > 0:
            self.budget.set_limit(value)

    def notify_download(self, result: ImageResult) -> bool:
        """Az Unsplash API-előírás szerinti letöltés-jelzés (egy kérés)."""
        if not result.download_location:
            return False
        if self.budget is not None and self.budget.remaining() <= 0:
            return False
        try:
            self._authorized(result.download_location, {})
        except ProviderError:
            return False
        return True


class PixabayProvider(ImageProvider):
    name = "pixabay"
    label = "Pixabay"
    URL = "https://pixabay.com/api/"
    ORIENTATIONS = {"landscape": "horizontal", "portrait": "vertical"}

    def search(
        self, query: str, per_page: int = 8, orientation: str = "landscape"
    ) -> list[ImageResult]:
        params: dict = {
            "key": self.api_key,
            "q": query,
            "per_page": max(3, per_page),
            "image_type": "photo",
            "safesearch": "true",
        }
        mapped = self.ORIENTATIONS.get(orientation)
        if mapped:
            params["orientation"] = mapped
        payload = self._get(self.URL, params=params)
        results: list[ImageResult] = []
        for hit in payload.get("hits", []) or []:
            url = hit.get("largeImageURL") or hit.get("webformatURL")
            if not url:
                continue
            results.append(
                ImageResult(
                    download_url=url,
                    source=self.name,
                    author=hit.get("user", "") or "",
                    page_url=hit.get("pageURL", "") or "",
                    width=int(hit.get("imageWidth") or 0),
                    height=int(hit.get("imageHeight") or 0),
                    preview_url=hit.get("webformatURL") or url,
                    label=(hit.get("tags", "") or ""),
                )
            )
        return results


_CLASSES = {
    "pexels": (PexelsProvider, "pexels_api_key"),
    "unsplash": (UnsplashProvider, "unsplash_access_key"),
    "pixabay": (PixabayProvider, "pixabay_api_key"),
}


def build_providers(
    settings: Settings, usage_path: Path | str | None = USAGE_PATH
) -> list[ImageProvider]:
    order = [p.strip().lower() for p in settings.image_provider_order.split(",") if p.strip()]
    providers: list[ImageProvider] = []
    for name in order:
        entry = _CLASSES.get(name)
        if not entry:
            continue
        cls, key_field = entry
        if name == "unsplash":
            budget = RequestBudget(
                getattr(settings, "unsplash_hourly_limit", 50),
                provider="unsplash",
                state_path=usage_path,
            )
            provider = cls(getattr(settings, key_field, ""), budget=budget)
        else:
            provider = cls(getattr(settings, key_field, ""))
        if provider.available():
            providers.append(provider)
    return providers


def configured_provider_labels(settings: Settings) -> list[str]:
    return [provider_label(p.name) for p in build_providers(settings)]


__all__ = [
    "ImageProvider",
    "ImageResult",
    "ORIENTATIONS",
    "PexelsProvider",
    "PixabayProvider",
    "PROVIDER_LABELS",
    "ProviderError",
    "RequestBudget",
    "UnsplashProvider",
    "USAGE_PATH",
    "build_providers",
    "configured_provider_labels",
    "provider_label",
]
