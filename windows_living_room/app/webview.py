"""Embedded web apps, with a TV setup for YouTube (youtube.com/tv)."""

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from . import config
from .intro import Curtain
from .theme import S

# YouTube TV picks its interface and quality limit partly from this identity.
YOUTUBE_USER_AGENT = (
    "Mozilla/5.0 (PlayStation 4 8.52) AppleWebKit/605.1.15 (KHTML, like Gecko)"
)

TV_URL = "https://www.youtube.com/tv"
YOUTUBE_HOSTS = ("youtube.com", "www.youtube.com", "m.youtube.com")
DESKTOP_PATHS = ("/watch", "/results", "/feed", "/shorts", "/channel", "/@")

# Chromium's own "I am a desktop browser" object, hidden from the page.
HIDE_CLIENT_HINTS = """
Object.defineProperty(Navigator.prototype, 'userAgentData',
                      { get: () => undefined, configurable: true });
"""


def is_desktop_page(host: str, path: str) -> bool:
    return host in YOUTUBE_HOSTS and (path in ("", "/") or path.startswith(DESKTOP_PATHS))


class WebApp(QWidget):
    closed = Signal()

    def __init__(self, name: str, url: str, user_agent: str = "", parent=None):
        super().__init__(parent)

        self._shutdown = False
        self._redirects = 0
        self._was_fullscreen = True
        self._loaded = False
        self.youtube = "youtube.com/tv" in url

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # YouTube gets a fresh profile so old desktop data cannot affect it.
        folder = f"{name}-tv" if self.youtube else name
        store = config.DIR / "web" / folder
        store.mkdir(parents=True, exist_ok=True)

        self.profile = QWebEngineProfile(folder)
        self.profile.setPersistentStoragePath(str(store / "storage"))
        self.profile.setCachePath(str(store / "cache"))
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)

        if self.youtube:
            user_agent = config.load().get("youtube_user_agent") or YOUTUBE_USER_AGENT
            self._hide_desktop_identity()
        if user_agent:
            self.profile.setHttpUserAgent(user_agent)

        self.page = QWebEnginePage(self.profile, self)
        self.page.setBackgroundColor(QColor(15, 15, 15))
        settings = self.page.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        self.page.fullScreenRequested.connect(self._handle_fullscreen_request)

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        layout.addWidget(self.view)

        # Opening animation (the back button is created after it, so it stays on top).
        # snapshot=False: a web page cannot be photographed reliably, so the
        # screen opens over the live page instead.
        self.loading = Curtain(
            self,
            "YOUTUBE" if self.youtube else name.upper(),
            accent=QColor(255, 0, 51) if self.youtube else None,
            min_ms=1600,
            snapshot=False,
        )

        self.back_button = QPushButton("‹  Back", self)
        self.back_button.setFixedSize(S(150), S(60))
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.back_button.setStyleSheet(f"""
            QPushButton {{
                background: rgba(15, 17, 22, 175); color: white;
                border: 1px solid rgba(255, 255, 255, 50);
                border-radius: {S(30)}px;
                font-family: "Segoe UI"; font-size: {S(22)}px; font-weight: 600;
            }}
            QPushButton:hover {{ background: white; color: #0f1014; }}
        """)
        self.back_button.clicked.connect(self.closed.emit)

        self.page.urlChanged.connect(self._keep_tv_interface)
        self.view.loadStarted.connect(self._apply_zoom)
        self.view.loadFinished.connect(self._on_load_finished)

        self.shortcuts = []
        for sequence in ("Home", "F1", "Ctrl+W"):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(self.closed.emit)
            self.shortcuts.append(shortcut)

        self.view.destroyed.connect(self.page.deleteLater)
        self.page.destroyed.connect(self.profile.deleteLater)

        # Never leave the splash up for good if a load stalls.
        QTimer.singleShot(20_000, self._timeout)

        self.view.load(QUrl(url))

    # ---------------------------------------------------------- identity

    def _hide_desktop_identity(self):
        hints = getattr(self.profile, "clientHints", None)    # Qt 6.8+
        if hints is not None:
            hints().setAllClientHintsEnabled(False)

        script = QWebEngineScript()
        script.setName("hide-client-hints")
        script.setSourceCode(HIDE_CLIENT_HINTS)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(True)
        self.profile.scripts().insert(script)

    def _keep_tv_interface(self, url):
        if (self.youtube and self._redirects < 3
                and is_desktop_page(url.host(), url.path())):
            self._redirects += 1
            print(f"Desktop page opened ({url.toString()}), returning to TV")
            QTimer.singleShot(0, lambda: self.view.load(QUrl(TV_URL)))

    # ---------------------------------------------------------- sharpness

    def _apply_zoom(self):
        """Give the page one CSS pixel per screen pixel, despite Windows scaling.

        YouTube chooses thumbnail size and video quality from the page size.
        """
        if self.youtube:
            ratio = self.devicePixelRatioF()
            self.view.setZoomFactor(max(0.25, 1.0 / ratio))

    def showEvent(self, event):
        super().showEvent(event)
        window = self.window()
        if self.youtube and not window.isFullScreen():
            # A 1280x720 window limits YouTube to 720p.
            self._was_fullscreen = False
            window.showFullScreen()

    # ---------------------------------------------------------- events

    def _on_load_finished(self, success: bool):
        self._apply_zoom()

        if not success:
            self.loading.fail("COULD NOT LOAD. CHECK YOUR INTERNET, THEN PRESS BACK")
            return

        self._loaded = True
        self.loading.recover()
        # A moment for the TV interface to draw before the screen opens.
        QTimer.singleShot(1200, self._open_curtain)
        self.page.runJavaScript(
            "JSON.stringify({w: innerWidth, h: innerHeight, dpr: devicePixelRatio,"
            " ua: navigator.userAgent,"
            " vp9: MediaSource.isTypeSupported('video/webm; codecs=\"vp9\"'),"
            " av1: MediaSource.isTypeSupported('video/mp4; codecs=\"av01.0.08M.08\"')})",
            lambda info: print("YOUTUBE CHECK:", info))

    def _open_curtain(self):
        if not self._shutdown:
            self.loading.finish()

    def _timeout(self):
        if not self._shutdown and not self._loaded:
            self.loading.fail("TAKING TOO LONG. PRESS BACK")

    def _handle_fullscreen_request(self, request):
        request.accept()
        self.back_button.setVisible(not request.toggleOn())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.back_button.move(S(28), S(28))
        self.back_button.raise_()
        self._apply_zoom()

    def focus_in(self) -> None:
        if not self._shutdown:
            self.view.setFocus()

    def focus_out(self) -> None:
        self.clearFocus()

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True

        if not self._was_fullscreen:
            self.window().showNormal()

        self.view.stop()
        self.view.deleteLater()