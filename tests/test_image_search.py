"""Képkeresők, licencszűrés, tartalék források és a helyi mentés (hálózat nélkül)."""

import json
from io import BytesIO
from pathlib import Path

import pytest
import requests
from PIL import Image

from slidestudio.config import Settings
from slidestudio.images import (
    ImageProcessingError,
    ImageProvider,
    ImageResult,
    ImageService,
    ProviderError,
    attribution_html,
    build_providers,
    providers,
)
from slidestudio.images.licenses import read_license
from slidestudio.images.providers import OpenverseProvider, PexelsProvider, WikimediaProvider

FIXTURES = Path(__file__).parent / "fixtures" / "images"


class _Response:
    def __init__(self, payload=None, status=200, headers=None, body=b"") -> None:
        self.payload, self.status_code = payload, status
        self.headers = headers or {}
        self.body = body

    def json(self):
        return self.payload

    def iter_content(self, _size):
        yield self.body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass


@pytest.fixture()
def web(monkeypatch):
    """Előre beállított válaszok; a kérések paramétereit is megőrzi."""
    calls: list[dict] = []
    answers: list = []

    def get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(requests, "get", get)
    return calls, answers


@pytest.mark.parametrize(
    ("code", "version", "expected"),
    [
        ("by", "2.0", "CC BY 2.0"),
        ("by-sa", "4.0", "CC BY-SA 4.0"),
        ("CC BY-SA 3.0", "", "CC BY-SA 3.0"),
        ("cc0", "1.0", "CC0"),
        ("pdm", "1.0", "közkincs"),
        ("Public domain", "", "közkincs"),
        ("by-nd", "4.0", None),
        ("by-nc-nd", "4.0", None),
        ("CC BY-ND 2.0", "", None),
        ("by-nc", "4.0", None),
        ("GFDL", "", None),
        ("", "", None),
    ],
)
def test_csak_modosithato_es_szabad_licenc_fogadhato_el(code, version, expected):
    found = read_license(code, version)
    assert (found.name if found else None) == expected


def test_openverse_valasz_es_szures(web):
    calls, answers = web
    payload = json.loads((FIXTURES / "openverse.json").read_text(encoding="utf-8"))
    payload["results"].append({**payload["results"][0], "license": "by-nd"})
    answers.append(_Response(payload))
    results = OpenverseProvider().search("green leaf", orientation="portrait")

    assert len(results) == len(payload["results"]) - 1
    first = results[0]
    assert (first.author, first.license) == ("Patrick Hoesly", "CC BY 2.0")
    assert first.page_url.startswith("https://www.flickr.com/")
    assert "nd" not in calls[0]["params"]["license"].replace("pdm", "")
    assert calls[0]["params"]["aspect_ratio"] == "tall"


def test_wikimedia_valasz(web):
    _calls, answers = web
    answers.append(
        _Response(json.loads((FIXTURES / "wikimedia.json").read_text(encoding="utf-8")))
    )
    results = WikimediaProvider().search("green leaf")
    assert [r.title for r in results] == ["Leaf 1 web", "Green leaf texture", "Lisc lipy"]
    assert [r.license for r in results] == ["közkincs", results[1].license, "CC BY-SA 3.0"]
    assert results[1].preview_url.count("/330px-") == 1
    assert all("utm_" not in r.download_url for r in results)
    assert results[2].page_url == "https://commons.wikimedia.org/?curid=166598"


def test_wikimedia_tulterheltseg_es_halozati_hiba_ertheto(web):
    _calls, answers = web
    busy = _Response({"error": {"code": "cirrussearch-too-busy-error"}})
    pauses: list[float] = []
    provider = WikimediaProvider(sleep=pauses.append)
    answers += [busy, _Response({"query": {"pages": []}})]
    assert provider.search("x") == [] and len(pauses) == 1
    answers += [busy] * 3
    with pytest.raises(ProviderError, match="A Wikimedia Commons most túlterhelt"):
        provider.search("x")
    answers += [requests.ConnectionError("nyers angol hiba")]
    with pytest.raises(ProviderError, match="Ellenőrizd az internetkapcsolatot") as info:
        OpenverseProvider().search("x")
    assert "nyers" not in str(info.value)


def test_elfogyott_keret_utan_nem_kerdezunk_ujra(web):
    calls, answers = web
    now = [0.0]
    provider = OpenverseProvider(clock=lambda: now[0])
    answers += [_Response(status=429, headers={"Retry-After": "120"}), _Response({"results": []})]
    for _ in range(3):
        with pytest.raises(ProviderError, match="elfogytak"):
            provider.search("x")
    assert len(calls) == 1
    now[0] = 121.0
    assert provider.search("x") == []


def test_pexels_csak_sajat_kulccsal_es_a_kulcs_a_fejlecben(web):
    names = [p.name for p in build_providers(Settings())]
    assert names == ["openverse", "wikimedia"]
    names = [p.name for p in build_providers(Settings(pexels_api_key="teszt"))]
    assert names == ["openverse", "wikimedia", "pexels"]

    calls, answers = web
    photo = {"src": {"large": "https://p/1.jpg"}, "photographer": "Anna", "url": "https://p/1"}
    answers.append(_Response({"photos": [photo]}))
    assert PexelsProvider("teszt").search("x")[0].author == "Anna"
    assert "teszt" not in calls[0]["url"] + str(calls[0]["params"])


class _Fake(ImageProvider):
    def __init__(self, name: str, count: int = 0, error: str = "") -> None:
        super().__init__()
        self.name = self.label = name
        self.count, self.error = count, error
        self.calls: list[str] = []

    def search(self, query, per_page=12, orientation="any"):
        self.calls.append(query)
        if self.error:
            raise ProviderError(self.error)
        return [ImageResult(f"https://{self.name}/{n}.jpg", self.name) for n in range(self.count)]


def _service(tmp_path, *fakes) -> ImageService:
    return ImageService(Settings(), images_dir=tmp_path, providers=list(fakes))


def test_tartalek_forras_csak_szukseg_eseten(tmp_path):
    first, second = _Fake("a", 12), _Fake("b", 12)
    assert len(_service(tmp_path, first, second).search("leaf")) == 12
    assert second.calls == []

    first, second = _Fake("a", error="hiba"), _Fake("b", 12)
    service = _service(tmp_path, first, second)
    assert {r.source for r in service.search("leaf")} == {"b"}
    assert service.errors == ["hiba"]


def test_nincs_talalat_vagy_egyik_forras_sem_valaszol(tmp_path):
    assert _service(tmp_path, _Fake("a"), _Fake("b")).search("leaf") == []
    with pytest.raises(ProviderError, match="x y"):
        _service(tmp_path, _Fake("a", error="x"), _Fake("b", error="y")).search("leaf")


def test_ismetelt_kereses_es_kulcsszovaltozatok_szama(tmp_path):
    fake = _Fake("a", 1)
    service = _service(tmp_path, fake)
    service.search("történelem óra a diákoknak")
    assert len(fake.calls) == 2 and "history" in fake.calls[0]
    service.search("történelem óra a diákoknak")
    assert len(fake.calls) == 2


def test_angol_kifejezes_valtozatlanul_megy(tmp_path):
    assert ImageService.build_query_variants("green leaf") == ["green leaf"]
    assert ImageService.build_query_variants("  ") == []
    assert ImageService.build_query_variants("green_leaf, tree") == ["green leaf tree"]


def _jpeg(color=(20, 120, 40)) -> bytes:
    buffer = BytesIO()
    Image.effect_noise((900, 600), 40).convert("RGB").save(buffer, "JPEG")
    return buffer.getvalue()


def test_valasztott_kep_helyben_marad(tmp_path, web):
    _calls, answers = web
    answers.append(_Response(headers={"Content-Type": "image/jpeg"}, body=_jpeg()))
    asset = _service(tmp_path).import_result(ImageResult("https://a/1.jpg", "a"), "leaf")
    assert asset.path.parent == tmp_path and asset.path.is_file()

    answers.append(_Response(headers={"Content-Type": "text/html"}, body=b"<html>"))
    with pytest.raises(ProviderError):
        _service(tmp_path).import_result(ImageResult("https://a/2.jpg", "a"), "leaf")


def test_sajat_kep_masolata_kerul_be_az_eredeti_erintetlen(tmp_path):
    source = tmp_path / "Saját kép.jpg"
    source.write_bytes(_jpeg())
    before = source.read_bytes()
    asset = _service(tmp_path / "images").import_file(source)
    assert asset.path.parent == tmp_path / "images"
    assert source.read_bytes() == before

    broken = tmp_path / "rossz.jpg"
    broken.write_bytes(b"nem kep" * 50)
    with pytest.raises(ImageProcessingError):
        _service(tmp_path / "images").import_file(broken)


def test_forras_megjeloles_vedi_a_szoveget_es_a_hivatkozast():
    html = attribution_html(
        "<b>Anna</b>", "unsplash", author_url="javascript:alert(1)", page_url="https://u/1"
    )
    assert "<b>" not in html and "javascript" not in html
    assert '<a href="https://u/1">Unsplash</a>' in html
    assert providers.provider_label("pixabay") == "Pixabay"
