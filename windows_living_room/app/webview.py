"""Embedded web apps, with a TV setup for YouTube (youtube.com/tv).

There is no on-screen back button. Going home is handled by MainWindow:
Esc on the keyboard, or Select/Start on the controller.
"""

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import config
from .appicons import icons
from .intro import Curtain

# YouTube TV picks its interface and quality limit partly from this identity.
YOUTUBE_USER_AGENT = (
    "Mozilla/5.0 (PlayStation; PlayStation 5/14.10)"
    "AppleWebKit/605.1.15 (KHTML, like Gecko)"
    "Version/17.0 Safari/605.1.15"
)

# Every other site (Netflix, Spotify, ...) gets a normal desktop browser identity.
DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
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

    def __init__(self, name: str, url: str, user_agent: str = "", parent=None,
                 title: str = "", domain: str = ""):
        super().__init__(parent)

        # The tile's name and website, used to find its icon for the loading screen.
        self._title = title or name
        self._domain = domain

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
            user_agent = YOUTUBE_USER_AGENT
            self._hide_desktop_identity()
        else:
            user_agent = user_agent or DESKTOP_USER_AGENT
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

        # Opening animation.
        # snapshot=False: a web page cannot be photographed reliably, so the
        # screen opens over the live page instead.
        # The loading screen shows the app's round icon (the name is the fallback).
        store = icons()
        store.ready.connect(self._on_icon)

        self.loading = Curtain(
            self,
            "YOUTUBE" if self.youtube else name.upper(),
            accent=QColor(255, 0, 51) if self.youtube else None,
            min_ms=1600,
            snapshot=False,
            icon=store.get(self._title, self._domain),
        )

        self.page.urlChanged.connect(self._keep_tv_interface)
        self.view.loadStarted.connect(self._apply_zoom)
        self.view.loadFinished.connect(self._on_load_finished)

        # Extra keyboard ways home. Esc and the controller are handled by MainWindow.
        self.shortcuts = []
        for sequence in ("F1", "Ctrl+W"):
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
            self.loading.fail("COULD NOT LOAD. CHECK YOUR INTERNET, THEN PRESS START OR ESC")
            return

        self._loaded = True
        self.loading.recover()
        # A moment for the page to draw before the screen opens.
        QTimer.singleShot(1200, self._open_curtain)

        if self.youtube:
            self.page.runJavaScript(
                "JSON.stringify({w: innerWidth, h: innerHeight, dpr: devicePixelRatio,"
                " ua: navigator.userAgent,"
                " vp9: MediaSource.isTypeSupported('video/webm; codecs=\"vp9\"'),"
                " av1: MediaSource.isTypeSupported('video/mp4; codecs=\"av01.0.08M.08\"')})",
                lambda info: print("YOUTUBE CHECK:", info))

    def _on_icon(self, name: str):
        """The icon finished downloading after the loading screen appeared."""
        if name != self._title or self._shutdown:
            return
        try:
            self.loading.set_icon(icons().get(name))
        except RuntimeError:
            pass   # the loading screen has already closed

    def _open_curtain(self):
        if not self._shutdown:
            self.loading.finish()

    def _timeout(self):
        if not self._shutdown and not self._loaded:
            self.loading.fail("TAKING TOO LONG. PRESS START OR ESC")

    def _handle_fullscreen_request(self, request):
        # Let the page (for example a video) go fullscreen inside the app.
        request.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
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

        # Leave any page-level fullscreen (such as a playing video) cleanly.
        try:
            self.page.triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
        except Exception:
            pass

        if not self._was_fullscreen:
            self.window().showNormal()

        self.view.stop()
        self.view.deleteLater()