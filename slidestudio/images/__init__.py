"""Képréteg: keresés, licencek, optimalizálás, helyi illusztráció."""

from .optimizer import ImageAsset, ImageProcessingError, optimize_image
from .placeholder import create_placeholder
from .providers import (
    ImageProvider,
    ImageResult,
    ProviderError,
    attribution_html,
    build_providers,
    provider_label,
)
from .service import ImageService, ensure_placeholders

__all__ = [
    "ImageAsset",
    "ImageProcessingError",
    "ImageProvider",
    "ImageResult",
    "ImageService",
    "ProviderError",
    "attribution_html",
    "build_providers",
    "create_placeholder",
    "ensure_placeholders",
    "optimize_image",
    "provider_label",
]
