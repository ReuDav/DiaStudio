"""Képkeresők: Openverse és Wikimedia Commons kulcs nélkül, Pexels saját kulccsal."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from html import escape, unescape
from urllib.parse import urlsplit, urlunsplit

import requests

from ..config import Settings
from .licenses import read_license

USER_AGENT = "DiaStudio/1.0 (desktop slide editor)"
TIMEOUT = 20

# Az Unsplash és a Pixabay már nem kereshető; a régi projektek képeinek forrása.
PROVIDER_LABELS = {
    "openverse": "Openverse",
    "wikimedia": "Wikimedia Commons",
    "pexels": "Pexels",
    "unsplash": "Unsplash",
    "pixabay": "Pixabay",
}


def provider_label(name: str) -> str:
    return PROVIDER_LABELS.get((name or "").lower(), (name or "").title())


def web_link(url: str) -> str:
    """Csak http(s) hivatkozás: a kép adatai az internetről jönnek."""
    url = (url or "").strip()
    return url if urlsplit(url).scheme in ("http", "https") else ""


def attribution_html(
    author: str = "",
    source: str = "",
    *,
    author_url: str = "",
    page_url: str = "",
    license_name: str = "",
    license_url: str = "",
    suffix: str = "",
) -> str:
    """Kattintható forrásmegjelölés a felülethez."""

    def link(text: str, url: str) -> str:
        url = web_link(url)
        return f'<a href="{escape(url, quote=True)}">{escape(text)}</a>' if url else escape(text)

    parts = [f"Fotó: {link((author or '').strip() or 'ismeretlen szerző', author_url)}"]
    if source:
        parts.append(link(provider_label(source), page_url))
    if license_name:
        parts.append(link(license_name, license_url))
    if suffix:
        parts.append(escape(suffix))
    return " · ".join(parts)


class ProviderError(RuntimeError):
    """Egy képkereső nem adott választ (a többi még próbálkozhat)."""


@dataclass(frozen=True)
class ImageResult:
    download_url: str
    source: str
    title: str = ""
    author: str = ""
    page_url: str = ""
    author_url: str = ""
    license: str = ""
    license_url: str = ""
    width: int = 0
    height: int = 0
    preview_url: str = ""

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


class ImageProvider:
    name: str = "provider"
    label: str = ""

    # Ennyi másodperc szünetekkel próbálja újra, ha a szolgáltató túlterhelt.
    RETRY_DELAYS: tuple[float, ...] = ()

    def __init__(
        self, api_key: str = "", *, clock=time.monotonic, sleep=time.sleep
    ) -> None:
        self.api_key = (api_key or "").strip()
        self._sleep = sleep
        self._clock = clock
        # Elfogyott keret után eddig nem kérdezzük újra a szolgáltatót.
        self._blocked_until = 0.0

    def available(self) -> bool:
        return True

    def search(
        self, query: str, per_page: int = 12, orientation: str = "any"
    ) -> list[ImageResult]:  # pragma: no cover - hálózat
        raise NotImplementedError

    def _get(self, url: str, *, params: dict, headers: dict | None = None) -> dict:
        for delay in (*self.RETRY_DELAYS, None):
            payload = self._request(url, params, headers)
            # A Wikimedia a túlterheltséget is 200-as válaszban jelzi.
            if "error" not in payload:
                return payload
            if delay is not None:
                self._sleep(delay)
        raise ProviderError(f"{self._the} most túlterhelt. Próbáld később.")

    def _request(self, url: str, params: dict, headers: dict | None) -> dict:
        if self._clock() < self._blocked_until:
            raise ProviderError(self._limit_message())
        request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        request_headers.update(headers or {})
        try:
            response = requests.get(
                url, params=params, headers=request_headers, timeout=TIMEOUT
            )
        except requests.RequestException as exc:
            raise ProviderError(
                f"{self._the} nem érhető el. Ellenőrizd az internetkapcsolatot."
            ) from exc
        if response.status_code == 429:
            self._blocked_until = self._clock() + _retry_after(response)
            raise ProviderError(self._limit_message())
        if response.status_code in (401, 403) and self.api_key:
            raise ProviderError(
                f"{self._the} nem fogadta el a kulcsot. Nézd meg a Beállításokban."
            )
        if response.status_code >= 400:
            raise ProviderError(f"{self._the} most nem válaszol. Próbáld később.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"{self._the} hibás választ adott. Próbáld később."
            ) from exc
        return payload if isinstance(payload, dict) else {}

    @property
    def _the(self) -> str:
        return f"{'Az' if self.label[:1] in 'AEIOU' else 'A'} {self.label}"

    def _limit_message(self) -> str:
        return f"{self._the} mostani ingyenes keresései elfogytak."


def _retry_after(response) -> float:
    try:
        return max(60.0, min(86400.0, float(response.headers.get("Retry-After"))))
    except (TypeError, ValueError):
        return 900.0


class OpenverseProvider(ImageProvider):
    """Szabad licencű képek gyűjteménye. Kulcs nélkül naponta csak néhány keresés."""

    name = "openverse"
    label = "Openverse"
    URL = "https://api.openverse.org/v1/images/"
    ORIENTATIONS = {"landscape": "wide", "portrait": "tall", "square": "square"}

    def search(
        self, query: str, per_page: int = 12, orientation: str = "any"
    ) -> list[ImageResult]:
        params: dict = {
            "q": query,
            "page_size": min(20, per_page),
            "license": "cc0,pdm,by,by-sa",
            "mature": "false",
        }
        if orientation in self.ORIENTATIONS:
            params["aspect_ratio"] = self.ORIENTATIONS[orientation]
        results: list[ImageResult] = []
        for row in self._get(self.URL, params=params).get("results") or []:
            url = web_link(row.get("url"))
            found = read_license(
                row.get("license"), row.get("license_version") or "", row.get("license_url") or ""
            )
            if not url or found is None:
                continue
            results.append(
                ImageResult(
                    download_url=url,
                    source=self.name,
                    title=row.get("title") or "",
                    author=row.get("creator") or "",
                    page_url=web_link(row.get("foreign_landing_url")),
                    author_url=web_link(row.get("creator_url")),
                    license=found.name,
                    license_url=found.url,
                    width=int(row.get("width") or 0),
                    height=int(row.get("height") or 0),
                    preview_url=web_link(row.get("thumbnail")) or url,
                )
            )
        return results


class WikimediaProvider(ImageProvider):
    name = "wikimedia"
    label = "Wikimedia Commons"
    RETRY_DELAYS = (1.5, 3.0)
    URL = "https://commons.wikimedia.org/w/api.php"
    _MIMES = ("image/jpeg", "image/png", "image/webp")
    _ORIENTATIONS = {"landscape": "fekvő", "portrait": "álló", "square": "négyzet"}

    def search(
        self, query: str, per_page: int = 12, orientation: str = "any"
    ) -> list[ImageResult]:
        wanted = self._ORIENTATIONS.get(orientation)
        payload = self._get(
            self.URL,
            params={
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "generator": "search",
                "gsrnamespace": 6,
                # A tájolást csak a válaszból tudjuk szűrni, ezért többet kérünk.
                "gsrlimit": min(50, per_page * (3 if wanted else 1)),
                "gsrsearch": f"{query} filetype:bitmap",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 1920,
                "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist",
            },
        )
        pages = (payload.get("query") or {}).get("pages") or []
        results: list[ImageResult] = []
        for page in sorted(pages, key=lambda item: item.get("index") or 0):
            result = self._read_page(page)
            if result and (wanted is None or result.orientation == wanted):
                results.append(result)
        return results[:per_page]

    def _read_page(self, page: dict) -> ImageResult | None:
        info = (page.get("imageinfo") or [{}])[0]
        meta = {
            key: str(value.get("value") or "")
            for key, value in (info.get("extmetadata") or {}).items()
            if isinstance(value, dict)
        }
        found = read_license(meta.get("LicenseShortName", ""), url=meta.get("LicenseUrl", ""))
        url = _without_query(info.get("thumburl") or info.get("url"))
        if found is None or not url or info.get("mime") not in self._MIMES:
            return None
        name = re.sub(r"^File:|\.[A-Za-z]+$", "", str(page.get("title") or ""))
        return ImageResult(
            download_url=url,
            source=self.name,
            title=name.replace("_", " "),
            author=_plain(meta.get("Artist", "")),
            page_url=f"https://commons.wikimedia.org/?curid={int(page.get('pageid') or 0)}",
            license=found.name,
            license_url=web_link(found.url),
            width=int(info.get("width") or 0),
            height=int(info.get("height") or 0),
            # A kicsinyített változat szélessége a fájlnévben van.
            preview_url=url.replace("/1920px-", "/330px-"),
        )


def _plain(html: str) -> str:
    text = unescape(re.sub(r"<[^>]+>", " ", html))
    return re.sub(r"\s+", " ", text).strip()[:120]


def _without_query(url: str | None) -> str:
    parts = urlsplit(web_link(url or ""))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


class PexelsProvider(ImageProvider):
    name = "pexels"
    label = "Pexels"
    URL = "https://api.pexels.com/v1/search"

    def available(self) -> bool:
        return bool(self.api_key)

    def search(
        self, query: str, per_page: int = 12, orientation: str = "any"
    ) -> list[ImageResult]:
        params: dict = {"query": query, "per_page": per_page}
        if orientation in ("landscape", "portrait", "square"):
            params["orientation"] = orientation
        payload = self._get(self.URL, params=params, headers={"Authorization": self.api_key})
        results: list[ImageResult] = []
        for photo in payload.get("photos") or []:
            src = photo.get("src") or {}
            url = web_link(src.get("large2x") or src.get("large") or src.get("original"))
            if not url:
                continue
            results.append(
                ImageResult(
                    download_url=url,
                    source=self.name,
                    title=photo.get("alt") or "",
                    author=photo.get("photographer") or "",
                    page_url=web_link(photo.get("url")),
                    author_url=web_link(photo.get("photographer_url")),
                    license="Pexels-licenc",
                    license_url="https://www.pexels.com/license/",
                    width=int(photo.get("width") or 0),
                    height=int(photo.get("height") or 0),
                    preview_url=web_link(src.get("medium") or src.get("small")) or url,
                )
            )
        return results


def build_providers(settings: Settings) -> list[ImageProvider]:
    """A keresők sorrendben; a Pexels kulcs nélkül kimarad."""
    providers = [
        OpenverseProvider(),
        WikimediaProvider(),
        PexelsProvider(settings.pexels_api_key),
    ]
    return [provider for provider in providers if provider.available()]


__all__ = [
    "ImageProvider",
    "ImageResult",
    "OpenverseProvider",
    "PROVIDER_LABELS",
    "PexelsProvider",
    "ProviderError",
    "USER_AGENT",
    "WikimediaProvider",
    "attribution_html",
    "build_providers",
    "provider_label",
    "web_link",
]
