"""DiaStudio – prezentáció- és diaszerkesztő stúdió.

Indítás:
    python main.py
"""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from slidestudio.config import PROJECT_ROOT, ensure_directories, load_settings
from slidestudio.ui.main_window import MainWindow
from slidestudio.ui.uithemes import build_stylesheet, get_ui_palette


def main() -> int:
    args = sys.argv[1:]
    if "--export-selftest" in args:
        # Ablak nélküli exportpróba a csomagolt buildhez (rejtett importok,
        # adatfájlok); az eredmény a mappába írt jelentésben van.
        from slidestudio.selftest import run_export_selftest

        index = args.index("--export-selftest")
        target = args[index + 1] if index + 1 < len(args) else PROJECT_ROOT / "exports" / "selftest"
        return run_export_selftest(target)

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
