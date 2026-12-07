"""Kompatibilitási belépő a stíluslaphoz (a témák a `uithemes` modulban élnek)."""

from __future__ import annotations

from .uithemes import (
    DEFAULT_UI_THEME,
    UI_THEMES,
    UiPalette,
    build_stylesheet,
    get_ui_palette,
    ui_theme_choices,
)

APP_STYLESHEET = build_stylesheet(UI_THEMES[DEFAULT_UI_THEME])

__all__ = [
    "APP_STYLESHEET",
    "DEFAULT_UI_THEME",
    "UI_THEMES",
    "UiPalette",
    "build_stylesheet",
    "get_ui_palette",
    "ui_theme_choices",
]
