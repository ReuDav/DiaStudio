"""Képoptimalizálás Pillow-val: átméretezés, WEBP/JPEG/PNG, metaadat-mentesítés."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import VALID_IMAGE_FORMATS
from ..errors import friendly_error

_FORMAT_SUFFIX = {"webp": ".webp", "jpeg": ".jpg", "png": ".png"}


class ImageProcessingError(RuntimeError):
    """A kép nem nyitható meg vagy nem menthető."""


@dataclass
class ImageAsset:
    path: Path
    width: int
    height: int
    source: str = ""
    author: str = ""
    page_url: str = ""
    url: str = ""
    author_url: str = ""
    is_placeholder: bool = False


def suffix_for(image_format: str) -> str:
    return _FORMAT_SUFFIX.get(image_format, ".webp")


def optimize_image(
    source: bytes | str | Path,
    destination: str | Path,
    *,
    max_width: int = 1600,
    max_height: int = 900,
    quality: int = 82,
    image_format: str = "webp",
) -> ImageAsset:
    """Kép optimalizálása és mentése.

    - EXIF-forgatás alkalmazása, majd metaadatok (EXIF/GPS/ICC) elhagyása
    - arányos kicsinyítés a max_width × max_height határig (felnagyítás nélkül)
    - WEBP/JPEG/PNG kimenet, JPEG/WEBP tömörítéssel
    """
    image_format = image_format.lower()
    if image_format not in VALID_IMAGE_FORMATS:
        raise ImageProcessingError(f"Nem támogatott képformátum: {image_format}")

    destination = Path(destination)
    if destination.suffix.lower() not in (".webp", ".jpg", ".jpeg", ".png"):
        destination = destination.with_suffix(suffix_for(image_format))
    destination.parent.mkdir(parents=True, exist_ok=True)

    try:
        if isinstance(source, (bytes, bytearray)):
            if len(source) < 64:
                raise ImageProcessingError("A letöltött kép túl kicsi (hibás letöltés?).")
            image = Image.open(BytesIO(source))
        else:
            image = Image.open(source)
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageProcessingError("Ezt a képet nem tudom megnyitni: sérült, vagy nem képfájl. Válassz másikat.") from exc

    try:
        image = ImageOps.exif_transpose(image)
        if image_format == "png":
            converted = image.convert("RGBA")
        else:
            # Átlátszóságot fehér háttérre lapítjuk (JPEG nem tud alfát).
            has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            if has_alpha:
                rgba = image.convert("RGBA")
                converted = Image.new("RGB", rgba.size, (255, 255, 255))
                converted.paste(rgba, mask=rgba.getchannel("A"))
            else:
                converted = image.convert("RGB")

        # Új kép a pixelekből: nem öröklődik EXIF, ICC, XMP vagy egyéb metaadat.
        clean = Image.new(converted.mode, converted.size)
        clean.paste(converted, (0, 0))
        clean = _resize_to_fit(clean, max_width, max_height)

        save_kwargs: dict = {"optimize": True}
        if image_format == "webp":
            save_kwargs.update(quality=max(40, min(95, quality)), method=6)
        elif image_format == "jpeg":
            save_kwargs.update(quality=max(40, min(95, quality)), progressive=True)
        else:
            save_kwargs.update(compress_level=7)

        clean.save(destination, format=_pil_format(image_format), **save_kwargs)
        return ImageAsset(path=destination, width=clean.width, height=clean.height)
    except OSError as exc:
        raise ImageProcessingError(friendly_error(exc)) from exc


def _resize_to_fit(image: Image.Image, max_width: int, max_height: int) -> Image.Image:
    max_width = max(64, int(max_width))
    max_height = max(64, int(max_height))
    width, height = image.size
    if width <= max_width and height <= max_height:
        return image
    ratio = min(max_width / width, max_height / height)
    size = (max(1, round(width * ratio)), max(1, round(height * ratio)))
    return image.resize(size, Image.Resampling.LANCZOS)


def _pil_format(image_format: str) -> str:
    return {"webp": "WEBP", "jpeg": "JPEG", "png": "PNG"}[image_format]


def image_dimensions(path: str | Path) -> tuple[int, int]:
    try:
        with Image.open(path) as image:
            return image.size
    except OSError:
        return (0, 0)


__all__ = [
    "ImageAsset",
    "ImageProcessingError",
    "image_dimensions",
    "optimize_image",
    "suffix_for",
]
