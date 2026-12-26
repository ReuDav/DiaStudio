"""Vízjelmentes stock képkereső: találati rács, tájolás-szűrő, egy kattintásos beillesztés."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..errors import friendly_error
from ..images import (
    ImageAsset,
    ImageResult,
    ImageService,
    ProviderError,
    attribution_html,
    provider_label,
)

_THUMB = QSize(168, 95)


class _SearchWorker(QThread):
    results_ready = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        service: ImageService,
        query: str,
        orientation: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.query = query
        self.orientation = orientation

    def run(self) -> None:  # pragma: no cover - hálózat
        try:
            results = self.service.search(
                self.query, orientation=self.orientation, per_page=12
            )
        except ProviderError as exc:
            self.failed.emit(friendly_error(exc))
            return
        except Exception as exc:  # a felületnek minden hibát meg kell jelenítenie
            self.failed.emit(friendly_error(exc))
            return
        self.results_ready.emit(results)


class _ImportWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        service: ImageService,
        result: ImageResult,
        query: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.result = result
        self.query = query

    def run(self) -> None:  # pragma: no cover - hálózat
        try:
            asset = self.service.import_result(self.result, self.query)
        except Exception as exc:
            self.failed.emit(friendly_error(exc))
            return
        self.succeeded.emit(asset)


class ImageSearchDialog(QDialog):
    """Kép keresése és beillesztése a kiválasztott diára."""

    def __init__(
        self,
        service: ImageService,
        initial_query: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.asset: ImageAsset | None = None
        self.query = ""
        self._search_worker: _SearchWorker | None = None
        self._import_worker: _ImportWorker | None = None
        self._close_pending = False
        self._network = QNetworkAccessManager(self)
        self._replies: list[QNetworkReply] = []

        self.setWindowTitle("Kép keresése")
        self.setModal(True)
        self.resize(880, 680)
        self.setMinimumSize(720, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(10)

        heading = QLabel("Vízjelmentes stock fotó")
        heading.setObjectName("H1")
        root.addWidget(heading)

        providers = ", ".join(self.service.provider_labels) or "nincs beállított forrás"
        hint = QLabel(
            f"Elérhető források: {providers}. Csak licencelt, vízjel nélküli fotók; "
            "a kép a szolgáltató CDN-jéről töltődik be, a fotóst és a forrást "
            "linkelve jelöljük."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.query_edit = QLineEdit(initial_query)
        self.query_edit.setPlaceholderText("Angol kulcsszó, pl. classroom students")
        self.query_edit.returnPressed.connect(self._start_search)
        search_row.addWidget(self.query_edit, 1)

        self.orientation_combo = QComboBox()
        for label, value in (
            ("Mindegy", "any"),
            ("Fekvő", "landscape"),
            ("Álló", "portrait"),
            ("Négyzet", "square"),
        ):
            self.orientation_combo.addItem(label, value)
        search_row.addWidget(self.orientation_combo)

        self.search_button = QPushButton("Keresés")
        self.search_button.setObjectName("Primary")
        self.search_button.clicked.connect(self._start_search)
        search_row.addWidget(self.search_button)
        root.addLayout(search_row)

        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.variants_label = QLabel("")
        self.variants_label.setObjectName("Hint")
        self.variants_label.setWordWrap(True)
        root.addWidget(self.variants_label)

        self.results = QListWidget()
        self.results.setObjectName("Results")
        self.results.setViewMode(QListWidget.ViewMode.IconMode)
        self.results.setIconSize(_THUMB)
        self.results.setGridSize(QSize(190, 152))
        self.results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.results.setMovement(QListWidget.Movement.Static)
        self.results.setWordWrap(True)
        self.results.setSpacing(4)
        self.results.setUniformItemSizes(True)
        self.results.currentItemChanged.connect(self._on_selection)
        self.results.itemDoubleClicked.connect(lambda _item: self._accept_selection())
        root.addWidget(self.results, 1)

        self.credit = QLabel("")
        self.credit.setObjectName("Hint")
        self.credit.setWordWrap(True)
        self.credit.setTextFormat(Qt.TextFormat.RichText)
        self.credit.setOpenExternalLinks(True)
        root.addWidget(self.credit)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.provider_hint = QLabel("")
        self.provider_hint.setObjectName("Hint")
        buttons.addWidget(self.provider_hint, 1)

        close_button = QPushButton("Bezárás")
        close_button.setObjectName("Ghost")
        close_button.clicked.connect(self.reject)
        buttons.addWidget(close_button)

        self.insert_button = QPushButton("Kép beillesztése")
        self.insert_button.setObjectName("Primary")
        self.insert_button.setEnabled(False)
        self.insert_button.clicked.connect(self._accept_selection)
        buttons.addWidget(self.insert_button)
        root.addLayout(buttons)

        if not self.service.has_providers:
            self.search_button.setEnabled(False)
            self.query_edit.setEnabled(False)
            self.status.setObjectName("Error")
            self.status.setText(
                "Nincs beállított kép API-kulcs. Nyisd meg a Beállításokat, és add meg "
                "a Pexels, Unsplash vagy Pixabay kulcsot – utána itt kereshetsz."
            )
        elif initial_query.strip():
            self.status.setText("Keresés…")
            from PySide6.QtCore import QTimer

            QTimer.singleShot(120, self._start_search)

    # ---------- keresés ----------

    def _start_search(self) -> None:
        if self._search_worker is not None:
            return
        query = self.query_edit.text().strip()
        if not query:
            self.status.setObjectName("Error")
            self.status.setText("Adj meg egy kulcsszót a kereséshez.")
            self.query_edit.setFocus()
            return
        if not self.service.has_providers:
            return

        self.status.setObjectName("Muted")
        self.status.setText(f"Keresés: „{query}”…")
        variants = self.service.planned_variants(query)
        self.variants_label.setText("Keresési változatok: " + " · ".join(variants))
        self.search_button.setEnabled(False)
        self.insert_button.setEnabled(False)
        self.results.clear()
        self._abort_thumbs()

        worker = _SearchWorker(
            self.service, query, self.orientation_combo.currentData(), self
        )
        worker.results_ready.connect(self._on_results)
        worker.failed.connect(self._on_search_failed)
        worker.finished.connect(self._on_search_finished)
        worker.finished.connect(worker.deleteLater)
        self._search_worker = worker
        worker.start()

    def _on_results(self, results: list[ImageResult]) -> None:
        if self._close_pending:
            return
        for result in results:
            item = QListWidgetItem(f"{result.orientation} · {provider_label(result.source)}")
            item.setData(Qt.ItemDataRole.UserRole, result)
            item.setIcon(self._placeholder_icon())
            item.setSizeHint(QSize(184, 148))
            item.setTextAlignment(
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
            )
            item.setToolTip(result.label or result.author or "Stock fotó")
            self.results.addItem(item)

        self._load_thumbnails(results)
        errors = self.service.report.errors
        if results:
            self.status.setObjectName("Muted")
            quota = self.service.quota_label()
            suffix = f" · {quota}" if quota else ""
            self.status.setText(f"{len(results)} vízjelmentes találat.{suffix}")
        elif errors:
            self.status.setObjectName("Error")
            self.status.setText(errors[0])
        else:
            self.status.setObjectName("Muted")
            self.status.setText(
                "Nincs találat. Próbálj egyszerűbb angol kulcsszót vagy más tájolást."
            )
        if self.results.count():
            self.results.setCurrentRow(0)

    def _on_search_failed(self, message: str) -> None:
        self.status.setObjectName("Error")
        self.status.setText(message)

    def _on_search_finished(self) -> None:
        self._search_worker = None
        self.search_button.setEnabled(self.service.has_providers)
        self._maybe_close()

    # ---------- miniatűrök ----------

    def _load_thumbnails(self, results: list[ImageResult]) -> None:
        for index, result in enumerate(results):
            url = result.preview_url or result.download_url
            if not url:
                continue
            request = QNetworkRequest(QUrl(url))
            request.setHeader(
                QNetworkRequest.KnownHeaders.UserAgentHeader, "DiaStudio/1.0"
            )
            reply = self._network.get(request)
            self._replies.append(reply)
            reply.finished.connect(lambda r=reply, i=index: self._on_thumb(r, i))

    def _on_thumb(self, reply: QNetworkReply, index: int) -> None:
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                data = bytes(reply.readAll().data())
                pixmap = QPixmap()
                if data and pixmap.loadFromData(data):
                    scaled = pixmap.scaled(
                        _THUMB,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    item = self.results.item(index)
                    if item is not None:
                        item.setIcon(QIcon(scaled))
        finally:
            if reply in self._replies:
                self._replies.remove(reply)
            reply.deleteLater()

    def _abort_thumbs(self) -> None:
        for reply in list(self._replies):
            reply.abort()
        self._replies.clear()

    @staticmethod
    def _placeholder_icon() -> QIcon:
        pixmap = QPixmap(_THUMB)
        pixmap.fill(Qt.GlobalColor.transparent)
        return QIcon(pixmap)

    # ---------- kiválasztás ----------

    def _on_selection(self, current: QListWidgetItem | None, _previous=None) -> None:
        self.insert_button.setEnabled(current is not None)
        if current is None:
            self.credit.setText("")
            return
        result = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, ImageResult):
            return
        author = result.author or "ismeretlen szerző"
        dimensions = (
            f"{result.width}×{result.height}" if result.width and result.height else "méret nélkül"
        )
        self.credit.setText(
            attribution_html(
                author,
                result.source,
                author_url=result.author_url,
                page_url=result.page_url,
                suffix=f"{dimensions} · vízjelmentes",
            )
        )

    def _accept_selection(self) -> None:
        if self._import_worker is not None:
            return
        item = self.results.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, ImageResult):
            return
        query = self.query_edit.text().strip()
        self._set_busy(True, "A kiválasztott kép letöltése és optimalizálása…")

        worker = _ImportWorker(self.service, result, query, self)
        worker.succeeded.connect(self._on_imported)
        worker.failed.connect(self._on_import_failed)
        worker.finished.connect(self._on_import_finished)
        worker.finished.connect(worker.deleteLater)
        self._import_worker = worker
        worker.start()

    def _on_imported(self, asset: ImageAsset) -> None:
        # Az ablakot csak a szál lefutása után zárjuk be, különben a szülő
        # párbeszéd a futó szállal együtt semmisülne meg.
        self.asset = asset
        self.query = self.query_edit.text().strip()
        self.status.setObjectName("Muted")
        self.status.setText(f"Kép letöltve: {asset.path.name}")

    def _on_import_failed(self, message: str) -> None:
        self._set_busy(False, "")
        self.status.setObjectName("Error")
        self.status.setText(message)

    def _on_import_finished(self) -> None:
        self._import_worker = None
        if self.asset is not None:
            self._abort_thumbs()
            super().accept()
            return
        self._set_busy(False, "")
        self._maybe_close()

    def _set_busy(self, busy: bool, message: str) -> None:
        self.search_button.setEnabled(not busy and self.service.has_providers)
        self.query_edit.setEnabled(not busy and self.service.has_providers)
        self.orientation_combo.setEnabled(not busy)
        self.insert_button.setEnabled(not busy and self.results.currentItem() is not None)
        if message:
            self.status.setObjectName("Muted")
            self.status.setText(message)

    # ---------- bezárás ----------

    def _workers_running(self) -> bool:
        return bool(
            (self._search_worker is not None and self._search_worker.isRunning())
            or (self._import_worker is not None and self._import_worker.isRunning())
        )

    def _maybe_close(self) -> None:
        if self._close_pending and not self._workers_running():
            self._close_pending = False
            self._abort_thumbs()
            super().reject()

    def reject(self) -> None:  # noqa: D401 - Qt felülírás
        if self._workers_running():
            self._close_pending = True
            self.status.setObjectName("Muted")
            self.status.setText("A folyamat befejezésére vár…")
            return
        self._abort_thumbs()
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._workers_running():
            self._close_pending = True
            self.status.setObjectName("Muted")
            self.status.setText("A folyamat befejezésére vár…")
            event.ignore()
            return
        self._abort_thumbs()
        super().closeEvent(event)


__all__ = ["ImageSearchDialog"]
