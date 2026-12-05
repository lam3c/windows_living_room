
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
    QVBoxLayout,
    QPushButton,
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
        self._browser_fullscreen = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Persistent browser profile
        store = config.DIR / "web" / name
        store.mkdir(parents=True, exist_ok=True)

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
            self._handle_fullscreen_request
        )

        # Browser view
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setMouseTracking(True)
        self.view.setStyleSheet(
            "background: #0b0c0f;"
        )

        layout.addWidget(self.view)

        # Floating glass Back button
        self.back_button = QPushButton("‹", self)
        self.back_button.setFixedSize(34, 34)
        self.back_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.back_button.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )
        self.back_button.setAccessibleName(
            "Back to Living Room"
        )
        self.back_button.setToolTip(
            "Back to Living Room"
        )

        self.back_button.setStyleSheet("""
            QPushButton {
                background-color: rgba(12, 15, 20, 105);
                color: rgba(255, 255, 255, 220);
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 17px;
                font-family: "Segoe UI";
                font-size: 25px;
                font-weight: 300;
                padding: 0px 0px 3px 0px;
            }

            QPushButton:hover {
                background-color: rgba(35, 40, 49, 165);
                border: 1px solid rgba(255, 255, 255, 105);
                color: white;
            }

            QPushButton:focus {
                background-color: rgba(35, 40, 49, 185);
                border: 1px solid rgba(255, 255, 255, 190);
                color: white;
            }

            QPushButton:pressed {
                background-color: rgba(5, 7, 10, 210);
                border: 1px solid rgba(255, 255, 255, 130);
            }
        """)

        self.back_button.clicked.connect(
            self.closed.emit
        )

        # Loading diagnostics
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
            shortcut.setContext(
                Qt.ShortcutContext.WidgetWithChildrenShortcut
            )
            shortcut.activated.connect(
                self.closed.emit
            )
            self.shortcuts.append(shortcut)

        # Browser cleanup order: view -> page -> profile
        self.view.destroyed.connect(
            self.page.deleteLater
        )
        self.page.destroyed.connect(
            self.profile.deleteLater
        )

        print(f"Opening web app: {url}")
        self.view.load(QUrl(url))

    def _handle_fullscreen_request(self, request):
        """Allow websites such as YouTube to enter video fullscreen."""
        request.accept()
        self._browser_fullscreen = request.toggleOn()

        # Hide overlay during video fullscreen.
        self.back_button.setVisible(
            not self._browser_fullscreen
        )

        if not self._browser_fullscreen:
            self.back_button.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # Floating overlay; does not consume browser layout space.
        self.back_button.move(18, 18)
        self.back_button.raise_()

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
            lambda result: print(
                "YOUTUBE IMAGE DIAGNOSTICS:", result
            )
        )

    def _on_javascript_result(self, result) -> None:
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
