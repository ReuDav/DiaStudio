"""Képréteg: keresés, optimalizálás, placeholder."""

from .optimizer import ImageAsset, ImageProcessingError, optimize_image
from .placeholder import create_placeholder
from .providers import (
    ImageProvider,
    ImageResult,
    ProviderError,
    RequestBudget,
    UnsplashProvider,
    attribution_html,
    attributed_url,
    build_providers,
    provider_label,
    unsplash_link,
)
from .service import ImageReport, ImageService, ensure_placeholders

__all__ = [
    "ImageAsset",
    "ImageProcessingError",
    "optimize_image",
    "create_placeholder",
    "ImageProvider",
    "ImageResult",
    "ProviderError",
    "RequestBudget",
    "UnsplashProvider",
    "attribution_html",
    "attributed_url",
    "build_providers",
    "provider_label",
    "unsplash_link",
    "ImageReport",
    "ImageService",
    "ensure_placeholders",
]
