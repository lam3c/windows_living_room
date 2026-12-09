
"""Standalone browser page for Windows Living Room."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLineEdit,
    QLabel,
)

from . import config, theme
from .theme import S, font


HOME_URL = "https://www.google.com"


class BrowserPage(QWidget):
    """A persistent, single-tab browser integrated into the launcher."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._build_profile()
        self._build_interface()
        self._connect_browser()
        self._install_shortcuts()

        self.navigate(HOME_URL)

    # ---------------------------------------------------------
    # Browser profile
    # ---------------------------------------------------------

    def _build_profile(self):
        folder = config.DIR / "web" / "living-room-browser"
        folder.mkdir(parents=True, exist_ok=True)

        self.profile = QWebEngineProfile(
            "living-room-browser",
            self,
        )

        self.profile.setPersistentStoragePath(
            str(folder / "storage")
        )
        self.profile.setCachePath(
            str(folder / "cache")
        )

        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy
            .ForcePersistentCookies
        )

        self.page = QWebEnginePage(
            self.profile,
            self,
        )

        self.page.setBackgroundColor(theme.BG)

        settings = self.page.settings()

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptEnabled,
            True,
        )

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalStorageEnabled,
            True,
        )

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,
            True,
        )

    # ---------------------------------------------------------
    # Interface
    # ---------------------------------------------------------

    def _build_interface(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(S(8))

        toolbar = QWidget(self)
        toolbar.setFixedHeight(S(76))
        toolbar.setStyleSheet(
            f"background:{theme.SURFACE.name()};"
        )

        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(S(20), S(10), S(20), S(10))
        bar.setSpacing(S(8))

        self.back_button = self._button("‹", "Back")
        self.forward_button = self._button("›", "Forward")
        self.reload_button = self._button("↻", "Reload")
        self.home_button = self._button("⌂", "Home")

        bar.addWidget(self.back_button)
        bar.addWidget(self.forward_button)
        bar.addWidget(self.reload_button)
        bar.addWidget(self.home_button)

        self.address = QLineEdit()
        self.address.setPlaceholderText(
            "Search Google or enter a website address"
        )
        self.address.setClearButtonEnabled(True)
        self.address.setMinimumHeight(S(48))
        self.address.setFont(font(19))
        self.address.setStyleSheet(
            f"""
            QLineEdit {{
                background: {theme.BG.name()};
                color: white;
                border: 1px solid #343944;
                border-radius: {S(12)}px;
                padding: 0px {S(16)}px;
                selection-background-color: {theme.ACCENT.name()};
            }}
            QLineEdit:focus {{
                border: 2px solid {theme.ACCENT.name()};
            }}
            """
        )

        bar.addWidget(self.address, 1)

        self.go_button = self._button("Go", "Go to address")
        bar.addWidget(self.go_button)

        root.addWidget(toolbar)

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setStyleSheet("border: none;")
        root.addWidget(self.view, 1)

        self.status = QLabel("Ready")
        self.status.setFont(font(13))
        self.status.setStyleSheet(
            f"color:{theme.MUTED.name()};"
            f"padding:0px {S(18)}px;"
        )
        self.status.setFixedHeight(S(25))

        root.addWidget(self.status)

    def _button(self, text, tooltip):
        button = QPushButton(text)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setMinimumSize(S(48), S(46))
        button.setFont(font(23))
        button.setStyleSheet(
            f"""
            QPushButton {{
                background: {theme.SURFACE_HI.name()};
                color: white;
                border: 1px solid #343944;
                border-radius: {S(11)}px;
                padding: 0px {S(12)}px;
            }}
            QPushButton:hover,
            QPushButton:focus {{
                background: {theme.ACCENT.name()};
                border: 1px solid {theme.ACCENT.name()};
            }}
            QPushButton:pressed {{
                background: #345bc0;
            }}
            """
        )
        return button

    # ---------------------------------------------------------
    # Browser behaviour
    # ---------------------------------------------------------

    def _connect_browser(self):
        self.back_button.clicked.connect(self.view.back)
        self.forward_button.clicked.connect(self.view.forward)
        self.reload_button.clicked.connect(self.view.reload)
        self.home_button.clicked.connect(
            lambda: self.navigate(HOME_URL)
        )
        self.go_button.clicked.connect(self._submit_address)
        self.address.returnPressed.connect(self._submit_address)

        self.view.urlChanged.connect(self._url_changed)
        self.view.loadStarted.connect(
            lambda: self.status.setText("Loading…")
        )
        self.view.loadProgress.connect(
            lambda value: self.status.setText(
                f"Loading… {value}%"
            )
        )
        self.view.loadFinished.connect(self._load_finished)

        self.view.titleChanged.connect(
            lambda title: self.window().setWindowTitle(
                f"{title} — Windows Living Room"
            )
        )

    def _install_shortcuts(self):
        self.shortcuts = []

        shortcuts = {
            "Ctrl+L": self.focus_address,
            "Ctrl+R": self.view.reload,
            "Alt+Left": self.view.back,
            "Alt+Right": self.view.forward,
            "Escape": self.focus_browser,
        }

        for sequence, callback in shortcuts.items():
            shortcut = QShortcut(
                QKeySequence(sequence),
                self,
            )
            shortcut.setContext(
                Qt.ShortcutContext.WidgetWithChildrenShortcut
            )
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def navigate(self, destination):
        destination = destination.strip()

        if not destination:
            return

        # Explicit URL, including localhost and IP addresses.
        if (
            destination.startswith("http://")
            or destination.startswith("https://")
        ):
            url = QUrl(destination)

        elif (
            " " not in destination
            and (
                "." in destination
                or destination.startswith("localhost")
                or destination.startswith("127.")
            )
        ):
            url = QUrl("https://" + destination)

        else:
            url = QUrl(
                "https://www.google.com/search?q="
                + QUrl.toPercentEncoding(destination).data().decode("ascii")
            )

        self.view.setUrl(url)
        self.view.setFocus()

    def _submit_address(self):
        self.navigate(self.address.text())

    def _url_changed(self, url):
        self.address.setText(url.toString())

    def _load_finished(self, success):
        self.status.setText(
            "Page loaded" if success else "Page could not be loaded"
        )

        self.back_button.setEnabled(self.view.history().canGoBack())
        self.forward_button.setEnabled(
            self.view.history().canGoForward()
        )

    # ---------------------------------------------------------
    # Focus and navigation
    # ---------------------------------------------------------

    def focus_in(self):
        self.view.setFocus()

    def focus_out(self):
        self.clearFocus()

    def focus_address(self):
        self.address.setFocus()
        self.address.selectAll()

    def focus_browser(self):
        self.view.setFocus()

    def handle_key(self, key: int) -> bool:
        if key == Qt.Key.Key_F6:
            self.focus_address()
            return True

        return False

    # ---------------------------------------------------------
    # Cleanup
    # ---------------------------------------------------------

    def shutdown(self):
        self.view.stop()
        self.page.setAudioMuted(True)
        self.view.setPage(None)
        self.view.deleteLater()
        self.page.deleteLater()
        self.profile.deleteLater()
