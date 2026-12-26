"""Alkalmazás-témák: a felület QSS-palettái (a diák témájától függetlenül)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class UiPalette:
    key: str
    name: str
    bg: str
    panel: str
    panel_alt: str
    line: str
    ink: str
    muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    hover: str
    on_accent: str
    danger: str


UI_THEMES: dict[str, UiPalette] = {
    "studio-light": UiPalette(
        key="studio-light",
        name="Világos",
        bg="#EEF1F5",
        panel="#FFFFFF",
        panel_alt="#F7F8FA",
        line="#E1E5EB",
        ink="#15191F",
        muted="#667085",
        accent="#2F6FED",
        accent_hover="#2559C9",
        accent_soft="#EBF1FF",
        hover="#F1F3F7",
        on_accent="#FFFFFF",
        danger="#C4453B",
    ),
    "studio-dark": UiPalette(
        key="studio-dark",
        name="Sötét stúdió",
        bg="#0F1318",
        panel="#171C23",
        panel_alt="#1D232C",
        line="#2A313B",
        ink="#E9EDF2",
        muted="#94A0AE",
        accent="#7BA5FF",
        accent_hover="#93B6FF",
        accent_soft="#1E2B44",
        hover="#20262F",
        on_accent="#0F1318",
        danger="#F08A80",
    ),
    "studio-editorial": UiPalette(
        key="studio-editorial",
        name="Szerkesztői",
        bg="#F2EDE4",
        panel="#FFFCF6",
        panel_alt="#F8F3EA",
        line="#E2D9C9",
        ink="#221E18",
        muted="#7B6E5C",
        accent="#A4512F",
        accent_hover="#8A4226",
        accent_soft="#F7E8E0",
        hover="#F3EDE3",
        on_accent="#FFFCF6",
        danger="#A83A2B",
    ),
}

DEFAULT_UI_THEME = "studio-light"

_ICONS = Path(__file__).with_name("icons")
_TOKEN = re.compile(r"@([A-Z_]+)")


def get_ui_palette(key: str | None) -> UiPalette:
    return UI_THEMES.get((key or "").strip(), UI_THEMES[DEFAULT_UI_THEME])


def ui_theme_choices() -> list[tuple[str, str]]:
    return [(palette.key, palette.name) for palette in UI_THEMES.values()]


_QSS_TEMPLATE = """
QWidget {
    color: @INK;
    font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    font-size: 11pt;
}
QMainWindow, QDialog, QWidget#Root { background: @BG; }
QToolTip {
    background: @PANEL;
    color: @INK;
    border: 1px solid @LINE;
    padding: 6px 8px;
    border-radius: 4px;
}

/* ---------- keretek ---------- */
QFrame#TopBar { background: @PANEL; border-bottom: 1px solid @LINE; }
QFrame#StatusBar { background: @PANEL; border-top: 1px solid @LINE; }
QFrame#Filmstrip { background: @PANEL; border-right: 1px solid @LINE; }
QFrame#Panel { background: @PANEL; border-left: 1px solid @LINE; }
QFrame#StepBar { background: @PANEL; border-bottom: 1px solid @LINE; }
QWidget#Page { background: @BG; }
QFrame#Stage { background: @BG; }
QFrame#VLine { background: @LINE; border: none; }
QFrame#Card { background: @PANEL; border: 1px solid @LINE; border-radius: 10px; }

QLabel { background: transparent; }
QLabel#Wordmark { color: @MUTED; font-size: 8.5pt; font-weight: 700; }
QLabel#H1 { font-size: 16pt; font-weight: 600; }
QLabel#Section { font-size: 10pt; font-weight: 700; color: @MUTED; }
QLabel#Muted { color: @MUTED; }
QLabel#Hint { color: @MUTED; font-size: 10pt; }
QLabel#Notice {
    background: @ACCENT_SOFT;
    border: 1px solid @LINE;
    border-radius: 8px;
    padding: 10px 12px;
}
QLabel#Error { color: @DANGER; }
QLabel#ImageThumb {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 8px;
    color: @MUTED;
    font-size: 8.5pt;
}
QLabel#PresenterNote {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 10px;
    padding: 12px;
    color: @INK;
}
QLabel#PresenterClock, QLabel#PresenterClockOver {
    font-family: "Consolas", "Cascadia Mono", "Courier New", monospace;
    font-size: 12pt;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 6px;
}
QLabel#PresenterClock { color: @INK; background: @PANEL_ALT; }
QLabel#PresenterClockOver { color: @DANGER; background: @PANEL_ALT; }
QLabel#PresenterTotal, QLabel#PresenterTotalOver {
    font-family: "Consolas", "Cascadia Mono", "Courier New", monospace;
    font-size: 9.5pt;
    padding: 2px 4px;
}
QLabel#PresenterTotal { color: @MUTED; }
QLabel#PresenterTotalOver { color: @DANGER; font-weight: 700; }

/* ---------- beviteli mezők ---------- */
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 7px;
    padding: 7px 9px;
    selection-background-color: @ACCENT;
    selection-color: @ON_ACCENT;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QComboBox:focus {
    border-color: @ACCENT;
    background: @PANEL;
}
QLineEdit#DeckTitle {
    background: transparent;
    border: 1px solid transparent;
    font-size: 13pt;
    font-weight: 600;
    padding: 4px 6px;
}
QLineEdit#DeckTitle:hover { border-color: @LINE; }
QLineEdit#DeckTitle:focus { background: @PANEL_ALT; border-color: @ACCENT; }
QLineEdit#Topic { font-size: 14pt; padding: 10px 12px; }
QLineEdit:disabled, QPlainTextEdit:disabled { color: @MUTED; }
QComboBox#TopCombo { background: @PANEL_ALT; padding: 6px 8px; font-size: 10pt; }

/* ---------- gombok ---------- */
QPushButton {
    background: @PANEL;
    border: 1px solid @LINE;
    border-radius: 7px;
    padding: 8px 13px;
    color: @INK;
}
QPushButton:hover { background: @HOVER; }
QPushButton:pressed { background: @ACCENT_SOFT; }
QPushButton:disabled { color: @MUTED; background: @PANEL_ALT; }
QPushButton#Primary {
    background: @ACCENT;
    border-color: @ACCENT;
    color: @ON_ACCENT;
    font-weight: 600;
    padding: 10px 18px;
}
QPushButton#Primary:hover { background: @ACCENT_HOVER; border-color: @ACCENT_HOVER; }
QPushButton#Primary:disabled { background: @ACCENT_SOFT; color: @MUTED; border-color: @LINE; }
QPushButton#Ghost {
    background: transparent;
    border: 1px solid transparent;
    color: @MUTED;
}
QPushButton#Ghost:hover { background: @HOVER; color: @INK; }
QPushButton#Mini {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    padding: 7px 8px;
    font-size: 10pt;
}
QPushButton#Mini:hover { background: @HOVER; border-color: @MUTED; }
QPushButton#Export {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton#Export:hover { background: @HOVER; border-color: @ACCENT; color: @ACCENT; }
QPushButton#Seg {
    background: transparent;
    border: 1px solid transparent;
    color: @MUTED;
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 9pt;
}
QPushButton#Seg:hover { background: @HOVER; color: @INK; }
QPushButton#Seg:checked {
    background: @ACCENT_SOFT;
    color: @ACCENT;
    font-weight: 600;
}
QPushButton#Step {
    background: @PANEL_ALT;
    color: @MUTED;
    padding: 10px 12px;
    font-weight: 600;
    text-align: left;
}
QPushButton#Step:hover { background: @HOVER; color: @INK; }
QPushButton#Step:checked {
    background: @ACCENT;
    border-color: @ACCENT;
    color: @ON_ACCENT;
}
QPushButton:focus { border-color: @ACCENT; }
QPushButton#Danger:hover { color: @DANGER; border-color: @DANGER; }

QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 8px;
    color: @MUTED;
}
QToolButton:hover { background: @HOVER; color: @INK; }
QToolButton:pressed { background: @ACCENT_SOFT; }
QToolButton#Tool { font-size: 13pt; padding: 3px 8px; }
QToolButton#Tool:disabled { color: @LINE; }
QToolButton#LayoutTile {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 8px;
    padding: 6px 4px 4px 4px;
    color: @MUTED;
    font-size: 9.5pt;
}
QToolButton#LayoutTile:hover { border-color: @ACCENT; color: @INK; }
QToolButton#LayoutTile:checked {
    border-color: @ACCENT;
    background: @ACCENT_SOFT;
    color: @ACCENT;
    font-weight: 600;
}

/* ---------- fülek ---------- */
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab {
    background: transparent;
    color: @MUTED;
    padding: 9px 8px;
    border-bottom: 2px solid transparent;
    font-size: 10.5pt;
    font-weight: 600;
}
QTabBar::tab:hover { color: @INK; }
QTabBar::tab:selected { color: @INK; border-bottom-color: @ACCENT; }

/* ---------- listák ---------- */
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { border-radius: 8px; padding: 4px; margin: 1px 0; color: @MUTED; }
QListWidget::item:hover { background: @HOVER; }
QListWidget::item:selected { background: @ACCENT_SOFT; color: @INK; }
QListWidget#FilmstripList::item { padding: 4px 6px; }
QListWidget#Results {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 10px;
}
QListWidget#Results::item { padding: 6px; border-radius: 8px; }

QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("@ICONS/down.svg"); width: 12px; height: 12px; }
QSpinBox { padding-right: 28px; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 26px;
    border: none;
    background: transparent;
}
QSpinBox::up-button { subcontrol-position: top right; }
QSpinBox::down-button { subcontrol-position: bottom right; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: @HOVER; }
QSpinBox::up-arrow { image: url("@ICONS/up.svg"); width: 11px; height: 11px; }
QSpinBox::down-arrow { image: url("@ICONS/down.svg"); width: 11px; height: 11px; }
QComboBox QAbstractItemView {
    background: @PANEL;
    border: 1px solid @LINE;
    selection-background-color: @ACCENT_SOFT;
    selection-color: @INK;
    padding: 4px;
}

QTreeWidget, QTableWidget {
    gridline-color: @LINE;
    background: @PANEL;
    border: 1px solid @LINE;
    border-radius: 10px;
    alternate-background-color: @PANEL_ALT;
    outline: 0;
}
QTreeWidget::item { padding: 5px 4px; }
QTableWidget::item { padding: 4px 8px; }
QTableWidget QComboBox { margin: 3px; padding: 2px 9px; }
QTreeWidget::item:selected, QTableWidget::item:selected { background: @ACCENT_SOFT; color: @INK; }
QHeaderView, QTableCornerButton::section { background: @PANEL_ALT; border: none; }
QHeaderView::section {
    background: @PANEL_ALT;
    color: @MUTED;
    border: none;
    border-bottom: 1px solid @LINE;
    padding: 6px;
    font-size: 9pt;
    font-weight: 700;
}

QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QProgressBar {
    border: none;
    background: @HOVER;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
}
QProgressBar::chunk { background: @ACCENT; border-radius: 3px; }

QGroupBox {
    background: @PANEL_ALT;
    border: 1px solid @LINE;
    border-radius: 10px;
    margin-top: 16px;
    padding: 16px 12px 12px 12px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: @MUTED;
    font-weight: 700;
    font-size: 9pt;
    background: @BG;
}
QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid @LINE;
    border-radius: 4px;
    background: @PANEL;
}
QCheckBox::indicator:checked { background: @ACCENT; border-color: @ACCENT; }
QSlider::groove:horizontal { height: 3px; background: @LINE; border-radius: 2px; }
QSlider::handle:horizontal {
    background: @ACCENT;
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 7px;
}

QMenu { background: @PANEL; border: 1px solid @LINE; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: 5px; }
QMenu::item:selected { background: @ACCENT_SOFT; color: @INK; }
QMenu::separator { height: 1px; background: @LINE; margin: 5px 8px; }

QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: @LINE; border-radius: 4px; min-height: 26px; }
QScrollBar::handle:vertical:hover { background: @MUTED; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 11px; background: transparent; margin: 2px; }
QScrollBar::handle:horizontal { background: @LINE; border-radius: 4px; min-width: 26px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
"""


def build_stylesheet(palette: UiPalette | None = None) -> str:
    palette = palette or UI_THEMES[DEFAULT_UI_THEME]
    tokens = {
        "BG": palette.bg,
        "PANEL": palette.panel,
        "PANEL_ALT": palette.panel_alt,
        "LINE": palette.line,
        "INK": palette.ink,
        "MUTED": palette.muted,
        "ACCENT": palette.accent,
        "ACCENT_HOVER": palette.accent_hover,
        "ACCENT_SOFT": palette.accent_soft,
        "HOVER": palette.hover,
        "ON_ACCENT": palette.on_accent,
        "DANGER": palette.danger,
        "ICONS": _ICONS.as_posix(),
    }
    return _TOKEN.sub(lambda match: tokens.get(match.group(1), match.group(0)), _QSS_TEMPLATE)


__all__ = [
    "DEFAULT_UI_THEME",
    "UI_THEMES",
    "UiPalette",
    "build_stylesheet",
    "get_ui_palette",
    "ui_theme_choices",
]
