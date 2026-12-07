"""Unsplash kéréskeret: nem léphető túl az óránkénti limit, és cache-elődik."""

import pytest

from slidestudio.config import Settings
from slidestudio.images import (
    ImageProvider,
    ImageResult,
    ImageService,
    ProviderError,
    RequestBudget,
    UnsplashProvider,
    attribution_html,
    attributed_url,
)


class _Clock:
    def __init__(self, value: float = 1000.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


def test_keret_a_limiten_tart(tmp_path):
    clock = _Clock()
    budget = RequestBudget(3, state_path=tmp_path / "usage.json", clock=clock)

    assert budget.remaining() == 3
    assert [budget.try_consume() for _ in range(3)] == [True, True, True]
    assert budget.try_consume() is False
    assert budget.exhausted()


def test_keret_ujraindulas_utan_is_szamol(tmp_path):
    path = tmp_path / "usage.json"
    clock = _Clock()
    RequestBudget(2, state_path=path, clock=clock).try_consume(2)

    # Új példány ugyanazzal az állapotfájllal: a keret elfogyott marad.
    fresh = RequestBudget(2, state_path=path, clock=clock)
    assert fresh.remaining() == 0
    assert fresh.try_consume() is False

    # Egy óra múlva a csúszóablak kiürül.
    clock.value += 3601
    assert fresh.remaining() == 2


def test_unsplash_elfogyott_keretnel_ertheto_hiba(tmp_path):
    clock = _Clock()
    provider = UnsplashProvider(
        "kulcs", budget=RequestBudget(1, state_path=tmp_path / "u.json", clock=clock)
    )
    provider._get = lambda *a, **k: {"results": []}

    assert provider.search("school") == []
    with pytest.raises(ProviderError) as exc:
        provider.search("school")
    assert "kéréskeret" in str(exc.value)


def test_unsplash_kulcs_fejlecben_es_download_location(tmp_path):
    seen: dict = {}

    def fake_get(url, *, params, headers=None):
        seen["url"] = url
        seen["params"] = dict(params)
        seen["headers"] = dict(headers or {})
        return {
            "results": [
                {
                    "urls": {"regular": "https://img/reg.jpg", "small": "https://img/s.jpg"},
                    "user": {"name": "Fotós Anna"},
                    "links": {
                        "html": "https://unsplash.com/photos/1",
                        "download_location": "https://api.unsplash.com/photos/1/download",
                    },
                    "width": 3000,
                    "height": 2000,
                    "alt_description": "classroom",
                }
            ]
        }

    provider = UnsplashProvider("titkos-kulcs", budget=RequestBudget(5, state_path=None))
    provider._get = fake_get

    results = provider.search("school", per_page=12)

    assert seen["headers"]["Authorization"] == "Client-ID titkos-kulcs"
    assert "client_id" not in seen["params"]
    assert seen["params"]["per_page"] == 12
    assert results[0].author == "Fotós Anna"
    assert results[0].download_location.endswith("/download")
    assert results[0].page_url == "https://unsplash.com/photos/1"


class _CountingProvider(ImageProvider):
    name = "unsplash"
    label = "Unsplash"

    def __init__(self) -> None:
        super().__init__("kulcs")
        self.calls: list[str] = []

    def search(self, query, per_page=8, orientation="landscape"):
        self.calls.append(query)
        return [
            ImageResult(
                download_url=f"https://example.invalid/{query}.jpg",
                source="unsplash",
                preview_url="https://example.invalid/t.jpg",
            )
        ]


def test_kereses_legfeljebb_ket_kulcsszot_kuld(tmp_path):
    provider = _CountingProvider()
    service = ImageService(
        Settings(),
        images_dir=tmp_path / "images",
        placeholders_dir=tmp_path / "placeholders",
        providers=[provider],
    )

    service.search("történelem óra a diákoknak", per_page=4)

    assert len(provider.calls) <= service.max_search_requests


def test_ismetelt_kereses_nem_kuld_uj_kepkerest(tmp_path):
    provider = _CountingProvider()
    service = ImageService(
        Settings(),
        images_dir=tmp_path / "images",
        placeholders_dir=tmp_path / "placeholders",
        providers=[provider],
    )

    service.search("classroom", per_page=4)
    first = len(provider.calls)
    service.search("classroom", per_page=4)

    assert len(provider.calls) == first


class _Response:
    def __init__(self, status_code: int = 200, **headers: str) -> None:
        self.status_code = status_code
        self.headers = {k.replace("_", "-"): v for k, v in headers.items()}


def test_unsplash_keret_atveszi_a_szerver_fejlecet():
    """Jóváhagyás után a program magától 1000-rel számol, demo kulcsnál 50-nel."""
    budget = RequestBudget(50, state_path=None)
    provider = UnsplashProvider("kulcs", budget=budget)

    provider._observe_response(_Response(200, **{"X-Ratelimit-Limit": "1000"}))
    assert budget.limit == 1000
    assert budget.remaining() == 1000

    provider._observe_response(_Response(200, **{"X-Ratelimit-Limit": "50"}))
    assert budget.limit == 50


def test_unsplash_429_utan_megall_a_keret():
    budget = RequestBudget(1000, state_path=None)
    assert budget.try_consume()
    provider = UnsplashProvider("kulcs", budget=budget)

    provider._observe_response(_Response(429))

    assert budget.exhausted()
    assert budget.try_consume() is False


def test_linkek_utm_parameterekkel():
    linked = attributed_url("https://unsplash.com/photos/1?foo=bar")
    assert "utm_source=dia_studio" in linked
    assert "utm_medium=referral" in linked
    assert "foo=bar" in linked
    assert attributed_url("") == ""

    credit = attribution_html(
        "Fotós Anna", "unsplash", author_url="https://unsplash.com/@anna"
    )
    assert "Fotó: " in credit
    assert "@anna?utm_source=dia_studio&amp;utm_medium=referral" in credit
    assert "unsplash.com/?utm_source=dia_studio&amp;utm_medium=referral" in credit
