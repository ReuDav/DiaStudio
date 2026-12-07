"""Teljes képernyős előadói nézet: aktuális dia, következő dia, jegyzet, időkeret."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..exporters import slide_minutes
from ..models import Deck
from ..templates.themes import Theme
from .preview import SlidePreview
from .uithemes import build_stylesheet, get_ui_palette


def format_clock(seconds: float) -> str:
    """Másodpercből ``MM:SS`` (óra felett ``H:MM:SS``), negatív érték nélkül."""
    total = int(max(0.0, seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def plan_drift(planned: list[int], spent: list[float], index: int) -> float:
    """A tervhez viszonyított csúszás másodpercben az adott dián.

    ``planned`` a diánként tervezett másodperc, ``spent`` a diánként eltöltött
    idő (az aktuális dia futó idejével együtt). A lezárt diák eltéréséhez az
    aktuális dia terv feletti ideje adódik, így a mutató a dián belül is
    követi a csúszást; a terv alatt töltött idő nem számít előnynek.
    """
    if not 0 <= index < len(planned):
        return 0.0
    before = sum(s - p for s, p in zip(spent[:index], planned[:index]))
    current = spent[index] if index < len(spent) else 0.0
    return before + max(0.0, current - planned[index])


def format_drift(seconds: float) -> tuple[str, bool]:
    """A csúszás felirata (pl. ``CSÚSZÁS +3 perc``) és hogy el van-e maradva."""
    minutes = int(round(seconds / 60))
    if not minutes:
        return "TERV SZERINT", False
    sign = "+" if minutes > 0 else "-"
    return f"CSÚSZÁS {sign}{abs(minutes)} perc", minutes > 0


def remaining_text(prefix: str, seconds: float) -> tuple[str, bool]:
    """Hátralévő idő felirata a megadott előtaggal, vagy túllépés-jelzés."""
    if seconds < 0:
        return f"TÚLLÉPÉS +{format_clock(-seconds)}", True
    return f"{prefix} {format_clock(math.ceil(seconds))}", False


class PresenterWindow(QDialog):
    def __init__(
        self,
        deck: Deck,
        index: int,
        theme: Theme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.deck = deck
        self.index = max(0, min(index, len(deck.slides) - 1))
        self._minutes = slide_minutes(deck)
        # Tervezett másodpercek diánként, és a diánként már eltöltött idő.
        self._planned = [max(0, int(minute)) * 60 for minute in self._minutes]
        self._spent = [0.0] * len(self._planned)
        # Az aktuális dia órájának indulása (monoton óra, nem falióra).
        self._started_at: float | None = None
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._tick_timer.timeout.connect(self._update_clock)
        self.setWindowTitle("Előadói nézet")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet(build_stylesheet(get_ui_palette("studio-dark")))

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("ELŐADÓI NÉZET")
        title.setObjectName("Section")
        header.addWidget(title)
        header.addStretch(1)
        self.slide_clock = self._header_clock(header, "PresenterClock")
        self.total_clock = self._header_clock(header, "PresenterTotal")
        self.drift_label = self._header_clock(header, "PresenterTotal")
        hint = QLabel("← → lapozás · Esc kilépés")
        hint.setObjectName("Muted")
        header.addWidget(hint)
        close_button = QPushButton("Kilépés")
        close_button.setObjectName("Ghost")
        close_button.clicked.connect(self.close)
        header.addWidget(close_button)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(8)
        self.current_preview = SlidePreview(theme)
        self.current_preview.set_backdrop("#0B0E12")
        self.current_preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        left.addWidget(self.current_preview, 1)
        self.counter = QLabel("")
        self.counter.setObjectName("Muted")
        self.counter.setAlignment(Qt.AlignmentFlag.AlignRight)
        left.addWidget(self.counter)
        body.addLayout(left, 1)

        side = QWidget()
        side.setFixedWidth(330)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 4, 0, 4)
        side_layout.setSpacing(8)

        next_label = QLabel("KÖVETKEZŐ DIA")
        next_label.setObjectName("Section")
        side_layout.addWidget(next_label)
        self.next_preview = SlidePreview(theme)
        self.next_preview.set_backdrop("#0B0E12")
        self.next_preview.setFixedHeight(172)
        self.next_preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        side_layout.addWidget(self.next_preview)

        notes_label = QLabel("ELŐADÓI JEGYZET")
        notes_label.setObjectName("Section")
        side_layout.addWidget(notes_label)
        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.notes.setPlaceholderText("Ehhez a diához nincs jegyzet.")
        side_layout.addWidget(self.notes, 1)
        body.addWidget(side)

        root.addLayout(body, 1)
        self._show_index(self.index)

    # ---------- időmérés ----------

    def _header_clock(self, header: QHBoxLayout, name: str) -> QLabel:
        """Fejléc-óra: fókusz nélküli címke a megadott stílus-osztállyal."""
        label = QLabel("")
        label.setObjectName(name)
        label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        header.addWidget(label)
        return label

    def _running(self, now: float) -> float:
        """Az aktuális dia futó ideje másodpercben (leállított óránál nulla)."""
        return 0.0 if self._started_at is None else max(0.0, now - self._started_at)

    def _totals(self, now: float) -> list[float]:
        """Diánként eltöltött másodpercek, az aktuális dia futó idejével együtt."""
        spent = list(self._spent)
        if 0 <= self.index < len(spent):
            spent[self.index] += self._running(now)
        return spent

    def _commit_current(self) -> None:
        """A futó dia idejének lezárása és az új dia órájának indítása."""
        if self._started_at is None:
            return
        now = time.monotonic()
        if 0 <= self.index < len(self._spent):
            self._spent[self.index] += self._running(now)
        self._started_at = now

    def _set_state(self, label: QLabel, text: str, base: str, over: bool) -> None:
        """Szöveg és stílus-osztály (``base`` / ``base`` + ``Over``) beállítása."""
        name = f"{base}Over" if over else base
        if label.objectName() != name:
            label.setObjectName(name)
            style = label.style()
            style.unpolish(label)
            style.polish(label)
        label.setText(text)

    def _update_clock(self) -> None:
        planned_total = sum(self._planned)
        if planned_total <= 0:
            self._set_state(self.slide_clock, "NINCS IDŐKERET", "PresenterClock", False)
            self._set_state(self.total_clock, "", "PresenterTotal", False)
            self._set_state(self.drift_label, "", "PresenterTotal", False)
            return

        spent = self._totals(time.monotonic())
        slide_left = self._planned[self.index] - spent[self.index]
        total_left = planned_total - sum(spent)

        text, over = remaining_text("DIA", slide_left)
        self._set_state(self.slide_clock, text, "PresenterClock", over)
        text, over = remaining_text("HÁTRA", total_left)
        self._set_state(self.total_clock, text, "PresenterTotal", over)
        text, over = format_drift(plan_drift(self._planned, spent, self.index))
        self._set_state(self.drift_label, text, "PresenterTotal", over)

    # ---------- diák ----------

    def _show_index(self, index: int) -> None:
        index = max(0, min(index, len(self.deck.slides) - 1))
        if index != self.index:
            self._commit_current()
        self.index = index
        self.current_preview.set_slide(self.deck.slides[index], self.deck, index)
        current = self._minutes[index] if index < len(self._minutes) else 0
        text = f"{index + 1} / {len(self.deck.slides)}"
        if current:
            text += f" · ~{current} perc tervezett"
        self.counter.setText(text)
        if index + 1 < len(self.deck.slides):
            self.next_preview.set_slide(self.deck.slides[index + 1], self.deck, index + 1)
        else:
            self.next_preview.set_slide(None, self.deck, index)
        self.notes.setPlainText(self.deck.slides[index].notes)
        self._update_clock()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._started_at is None:
            self._started_at = time.monotonic()
        if not self._tick_timer.isActive():
            self._tick_timer.start()
        self._update_clock()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._tick_timer.stop()
        self._commit_current()
        self._started_at = None
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (
            Qt.Key.Key_Right,
            Qt.Key.Key_Down,
            Qt.Key.Key_Space,
            Qt.Key.Key_PageDown,
        ):
            self._show_index(self.index + 1)
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp):
            self._show_index(self.index - 1)
            return
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            self.close()
            return
        if event.key() == Qt.Key.Key_Home:
            self._show_index(0)
            return
        if event.key() == Qt.Key.Key_End:
            self._show_index(len(self.deck.slides) - 1)
            return
        super().keyPressEvent(event)


__all__ = ["PresenterWindow", "format_clock", "format_drift", "plan_drift"]
