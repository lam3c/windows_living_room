
"""Embedded web apps such as YouTube TV."""

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import config


class WebApp(QWidget):

    closed = Signal()

    def __init__(
        self,
        name: str,
        url: str,
        user_agent: str = "",
        parent=None,
    ):
        super().__init__(parent)

        self._shutdown = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Browser toolbar
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(12, 8, 12, 8)

        self.back_button = QPushButton("Back to Living Room")
        self.back_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )

        self.back_button.setStyleSheet("""
            QPushButton {
                background: #252a33;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                font-size: 14px;
                font-weight: 600;
            }

            QPushButton:hover {
                background: #3a414e;
            }

            QPushButton:pressed {
                background: #171a21;
            }
        """)

        self.back_button.clicked.connect(self.closed.emit)

        toolbar.addWidget(self.back_button)
        toolbar.addStretch(1)

        layout.addLayout(toolbar)

        # Persistent browser profile
        store = config.DIR / "web" / name
        store.mkdir(parents=True, exist_ok=True)

        # Keep the profile alive until its page is destroyed.
        self.profile = QWebEngineProfile(name)

        self.profile.setPersistentStoragePath(
            str(store / "storage")
        )

        self.profile.setCachePath(
            str(store / "cache")
        )

        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )

        if user_agent:
            self.profile.setHttpUserAgent(user_agent)

        # Browser page
        self.page = QWebEnginePage(
            self.profile,
            self,
        )

        settings = self.page.settings()

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,
            False,
        )

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,
            True,
        )

        self.page.fullScreenRequested.connect(
            lambda request: request.accept()
        )

        # Browser view
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)

        self.view.setStyleSheet(
            "background: #0b0c0f;"
        )

        layout.addWidget(self.view)

        # Useful loading diagnostics
        self.view.loadFinished.connect(
            self._on_load_finished
        )

        # Keyboard shortcuts
        self.shortcuts = []

        for sequence in ("Home", "F1", "Ctrl+W"):
            shortcut = QShortcut(
                QKeySequence(sequence),
                self,
            )

            shortcut.activated.connect(self.closed.emit)
            self.shortcuts.append(shortcut)

        # Browser cleanup order: view -> page -> profile
        self.view.destroyed.connect(self.page.deleteLater)
        self.page.destroyed.connect(self.profile.deleteLater)

        # Open the requested website
        print(f"Opening web app: {url}")
        self.view.load(QUrl(url))
    
    
    
    def _on_load_finished(self, success: bool):
        print(
            f"Web page loaded: {success} | "
            f"{self.view.url().toString()}"
        )

        script = """
            (() => {
                const images = Array.from(document.images || []).slice(0, 20);
                return images.map((image) => ({
                    src: image.currentSrc || image.src,
                    width: image.naturalWidth,
                    height: image.naturalHeight,
                    complete: image.complete
                }));
            })()
        """

        self.page.runJavaScript(
            script,
            lambda result: print("YOUTUBE IMAGE DIAGNOSTICS:", result)
        )

    def _on_javascript_result(self, result) -> None:
        """Report diagnostics returned by the browser page."""
        print(f"Web page diagnostics: {result}")

    def focus_in(self) -> None:
        """Give keyboard input to the browser."""
        if not self._shutdown:
            self.view.setFocus()

    def focus_out(self) -> None:
        """Release browser focus."""
        self.clearFocus()

    def shutdown(self) -> None:
        """Stop the browser and release resources."""
        if self._shutdown:
            return

        self._shutdown = True

        self.view.stop()
        self.view.deleteLater()