"""Minimalista témák – semleges háttér, egyetlen visszafogott akcentus."""

from __future__ import annotations

from dataclasses import dataclass

from ..utils import mix, readable_text_color, rgb_to_hex


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    background: str
    surface: str
    ink: str
    muted: str
    accent: str
    font_stack: str
    heading_font_stack: str
    heading_scale: float = 1.0
    serif_headings: bool = False


THEMES: dict[str, Theme] = {
    "minimal-light": Theme(
        key="minimal-light",
        name="Minimal – világos",
        background="#FFFFFF",
        surface="#F6F7F8",
        ink="#1B1F24",
        muted="#6B7280",
        accent="#2F6FED",
        font_stack="Segoe UI, Inter, Helvetica Neue, Arial, sans-serif",
        heading_font_stack="Segoe UI Semibold, Segoe UI, Inter, Arial, sans-serif",
    ),
    "minimal-sand": Theme(
        key="minimal-sand",
        name="Minimal – meleg",
        background="#FBFAF7",
        surface="#F2EFE8",
        ink="#23211D",
        muted="#7A7368",
        accent="#9A6A3F",
        font_stack="Georgia, Cambria, Times New Roman, serif",
        heading_font_stack="Georgia, Cambria, Times New Roman, serif",
        serif_headings=True,
    ),
    "minimal-slate": Theme(
        key="minimal-slate",
        name="Minimal – pala",
        background="#F7F8FA",
        surface="#ECEFF3",
        ink="#1A2029",
        muted="#68727F",
        accent="#3E6E8E",
        font_stack="Segoe UI, Inter, Helvetica Neue, Arial, sans-serif",
        heading_font_stack="Segoe UI Semibold, Segoe UI, Inter, Arial, sans-serif",
    ),
    "minimal-ink": Theme(
        key="minimal-ink",
        name="Minimal – sötét",
        background="#14171A",
        surface="#1D2227",
        ink="#F2F4F6",
        muted="#9AA4AE",
        accent="#7FA7D9",
        font_stack="Segoe UI, Inter, Helvetica Neue, Arial, sans-serif",
        heading_font_stack="Segoe UI Semibold, Segoe UI, Inter, Arial, sans-serif",
    ),
}

DEFAULT_THEME_KEY = "minimal-light"


@dataclass(frozen=True)
class SlidePalette:
    """A dia tényleges színei – a diánkénti felülírásokkal együtt."""

    background: str
    surface: str
    ink: str
    muted: str
    accent: str


def slide_palette(theme: Theme, slide: object) -> SlidePalette:
    """Téma + diánkénti háttér/akcentszín feloldása egyetlen palettává.

    Ha a dia saját hátteret kap, a szövegszínt a háttér világosságához igazítjuk,
    így a sötét és a világos egyedi háttér is olvasható marad.
    """
    background = getattr(slide, "background", "") or theme.background
    accent = getattr(slide, "accent", "") or theme.accent
    if getattr(slide, "background", ""):
        ink = readable_text_color(background)
        muted = rgb_to_hex(mix(ink, background, 0.42))
        surface = rgb_to_hex(mix(background, ink, 0.06))
    else:
        ink, muted, surface = theme.ink, theme.muted, theme.surface
    return SlidePalette(
        background=background, surface=surface, ink=ink, muted=muted, accent=accent
    )


def get_theme(key: str | None) -> Theme:
    return THEMES.get((key or "").strip(), THEMES[DEFAULT_THEME_KEY])


def theme_choices() -> list[tuple[str, str]]:
    return [(theme.key, theme.name) for theme in THEMES.values()]


__all__ = [
    "DEFAULT_THEME_KEY",
    "SlidePalette",
    "THEMES",
    "Theme",
    "get_theme",
    "slide_palette",
    "theme_choices",
]
