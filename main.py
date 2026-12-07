"""DiaStudio – prezentáció- és diaszerkesztő stúdió.

Indítás:
    python main.py
"""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from slidestudio.config import ensure_directories, load_settings
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.uithemes import build_stylesheet, get_ui_palette


def main() -> int:
    ensure_directories()
    settings = load_settings()

    app = QApplication(sys.argv)
    app.setApplicationName("DiaStudio")
    app.setApplicationDisplayName("DiaStudio")
    app.setOrganizationName("DiaStudio")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(build_stylesheet(get_ui_palette(settings.ui_theme)))

    window = MainWindow(settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
