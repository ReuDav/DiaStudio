"""Lépésenkénti útmutató, ha a helyi AI (Ollama) nem érhető el."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class AIHelpDialog(QDialog):
    def __init__(self, model: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Az AI beállítása")
        self.setMinimumWidth(600)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)
        heading = QLabel("Így állíthatod be az AI-t")
        heading.setObjectName("H1")
        root.addWidget(heading)
        steps = QLabel(
            "Az AI a saját gépeden fut, egy Ollama nevű ingyenes programmal.\n\n"
            "1. Ha még nincs a gépen, töltsd le az ollama.com oldalról, és telepítsd.\n"
            "2. Indítsd el a Start menüből. Az óra mellett megjelenik az ikonja.\n"
            "3. Töltsd le az AI-modellt: nyisd meg a Start menüből a PowerShellt, "
            "illeszd be az alábbi sort, és nyomj Entert. Több gigabájt, eltarthat egy ideig.\n"
            "4. Ha kész, kattints az 1. lépésben a „Újra ellenőrzöm” gombra."
        )
        steps.setWordWrap(True)
        root.addWidget(steps)
        row = QHBoxLayout()
        self.command = QLineEdit(f"ollama pull {model}")
        self.command.setReadOnly(True)
        row.addWidget(self.command, 1)
        copy = QPushButton("Másolás")
        copy.clicked.connect(
            lambda: QApplication.clipboard().setText(self.command.text())
        )
        row.addWidget(copy)
        root.addLayout(row)
        close = QPushButton("Rendben")
        close.setObjectName("Primary")
        close.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close)
        root.addLayout(bottom)


__all__ = ["AIHelpDialog"]
