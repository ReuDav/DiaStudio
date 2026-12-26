"""Képoptimalizálás, placeholder és keresési fallback."""

from pathlib import Path

import pytest
from PIL import Image

from slidestudio.images import (
    create_placeholder,
    ensure_placeholders,
    optimize_image,
)
from slidestudio.models import Deck, Layout, Slide
from slidestudio.templates.themes import get_theme


def _gradient(width: int = 2400, height: int = 1200) -> Image.Image:
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(height):
        for x in range(0, width, 8):
            color = (x * 255 // width, y * 255 // height, 120)
            for offset in range(8):
                if x + offset < width:
                    pixels[x + offset, y] = color
    return image


def test_optimalizalas_meretezes_es_metaadat(tmp_path):
    source = tmp_path / "forras.jpg"
    _gradient().save(source, "JPEG", quality=95)

    output = tmp_path / "kimenet.webp"
    asset = optimize_image(
        source, output, max_width=1200, max_height=700, quality=80, image_format="webp"
    )

    assert asset.path.exists()
    assert (asset.width, asset.height) == (1200, 600)
    with Image.open(asset.path) as result:
        assert result.format == "WEBP"
        assert dict(result.getexif()) == {}
        assert "exif" not in {key.lower() for key in result.info}
        assert result.size == (1200, 600)


def test_jpeg_alpha_flatten_es_kicsinyites(tmp_path):
    source = tmp_path / "alfa.png"
    Image.new("RGBA", (800, 800), (255, 0, 0, 0)).save(source)

    asset = optimize_image(
        source, tmp_path / "out.jpg", max_width=400, max_height=400, image_format="jpeg"
    )

    with Image.open(asset.path) as result:
        assert result.mode == "RGB"
        assert result.size == (400, 400)
        assert result.convert("RGB").getpixel((5, 5)) == (255, 255, 255)


def test_nem_upscalel(tmp_path):
    source = tmp_path / "kicsi.png"
    Image.new("RGB", (320, 180), (30, 30, 30)).save(source)
    asset = optimize_image(source, tmp_path / "kicsi.webp", max_width=1600, max_height=900)
    assert (asset.width, asset.height) == (320, 180)


def test_placeholder_keszul(tmp_path):
    theme = get_theme("minimal-light")
    asset = create_placeholder(tmp_path / "hely.webp", theme, label="iskola diák")
    assert asset.path.exists()
    assert asset.is_placeholder
    with Image.open(asset.path) as image:
        assert image.format == "WEBP"
        assert image.size == (1600, 900)


_LONG = "A fotoszintézis fényszakaszának részletes bemutatása"


@pytest.mark.parametrize("titles", [(f"{_LONG}: első", f"{_LONG}: második"), ("Δ", "Ω")])
def test_kulonbozo_cimu_diak_helyi_kepe_nem_irja_felul_egymast(tmp_path, titles):
    """Regresszió: a rövidített, ékezet nélküli fájlnév két címnél is azonos lehet."""
    theme = get_theme("minimal-light")
    deck = Deck(title="T", slides=[Slide(title=t, layout=Layout.IMAGE_LEFT) for t in titles])
    ensure_placeholders(deck, theme, tmp_path / "export")
    first, second = (Path(slide.image_path) for slide in deck.slides)
    assert first != second
    assert first.read_bytes() != second.read_bytes()


def test_masik_tema_nem_festi_at_a_meglevo_helyi_kepet(tmp_path):
    paths = []
    for key in ("minimal-light", "minimal-ink"):
        deck = Deck(title="T", slides=[Slide(title="Sejt", layout=Layout.IMAGE_LEFT)])
        ensure_placeholders(deck, get_theme(key), tmp_path)
        paths.append(deck.slides[0].image_path)
    assert paths[0] != paths[1]
