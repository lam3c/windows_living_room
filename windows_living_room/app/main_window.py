
"""Main window: page navigation, mouse input and embedded web apps."""

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import config, theme
from .home import HomeScreen
from .local_library import LibraryPage, VideoScreen
from .media.page import MusicPage
from .media.player import MediaPlayer
from .movies.page import MoviesPage
from .movies.tmdb import TmdbClient
from .navbar import (
    PROFILE,
    SEARCH,
    SETTINGS,
    TABS,
    NavBar,
)
from .theme import S, font


K = Qt.Key


class Placeholder(QWidget):
    """Temporary page for sections not implemented yet."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)

        label = QLabel(f"{name}\nComing next")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFont(font(40, QFont.Weight.DemiBold))
        label.setStyleSheet(f"color:{theme.MUTED.name()}")

        layout.addWidget(label)

    def focus_in(self):
        pass

    def focus_out(self):
        pass

    def handle_key(self, key: int) -> bool:
        return False


class MainWindow(QMainWindow):

    WEB_APPS = {
        "youtube": (
            "youtube",
            "https://www.youtube.com/tv",
        ),
    }

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Windows Living Room")

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.setCentralWidget(root)

        # Shared services
        self.tmdb = TmdbClient(self)
        self.player = MediaPlayer(self)

        # Pages (order must match TABS in navbar.py)
        self.home = HomeScreen(client=self.tmdb)
        self.home.activated.connect(self._on_activated)

        self.movies = MoviesPage(client=self.tmdb)
        self.movies.activated.connect(self._on_movie_activated)

        self.music = MusicPage(self.player)

        self.library = LibraryPage(self.music)
        self.library.video_chosen.connect(self._play_video)
        self.library.album_chosen.connect(self._play_album)

        self.pages = [
            self.home,
            self.movies,
            Placeholder("Series"),
            Placeholder("Live"),
            self.music,
            Placeholder("Games"),
            Placeholder("Apps"),
            self.library,
        ]

        for page in self.pages:
            self.stack.addWidget(page)

        # Videos use their own player, so your music is not replaced.
        self.video = VideoScreen(MediaPlayer(self))
        self.video.closed.connect(self._close_video)
        self.stack.addWidget(self.video)
        self._resume_music = False

        # Navigation bar
        self.nav = NavBar(root)
        self.nav.activated.connect(self._on_nav_activated)

        self.home.scrolled.connect(
            lambda value: self.nav.set_bg(value / S(260))
        )

        # Toast notifications
        self.toast = QLabel(self)
        self.toast.setFont(font(22))
        self.toast.setStyleSheet(
            f"background:{theme.SURFACE_HI.name()};"
            f"color:white;"
            f"padding:{S(14)}px {S(28)}px;"
            f"border-radius:{S(14)}px"
        )
        self.toast.hide()

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2200)
        self._toast_timer.timeout.connect(self.toast.hide)

        self.nav_focused = False
        self.web = None

        self._focus_page()

        # Application-wide keyboard handling.
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ---------------------------------------------------------
    # Current page

    @property
    def page(self):
        return self.pages[self.nav.selected]

    # ---------------------------------------------------------
    # Layout

    def _place_nav(self):
        root = self.centralWidget()

        if root is None:
            return

        self.nav.setGeometry(
            0,
            0,
            root.width(),
            self.nav.height(),
        )

        self.nav.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_nav()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_nav()

    # ---------------------------------------------------------
    # Focus management

    def _focus_nav(self):
        if self.nav_focused:
            return

        self.page.focus_out()

        self.nav_focused = True
        self.nav.index = self.nav.selected + 1

        self.nav.set_focused(True)
        self.nav.update()

    def _focus_page(self):
        self.nav_focused = False
        self.nav.set_focused(False)
        self.page.focus_in()

    def _show_selected(self):
        self.stack.setCurrentIndex(self.nav.selected)

        self.nav.set_bg(
            1.0 if self.nav.selected != 0 else 0.0
        )

    def _select_tab(self, tab_index: int):
        if not 0 <= tab_index < len(self.pages):
            return

        self.page.focus_out()

        self.nav.selected = tab_index
        self.nav.index = tab_index + 1

        self._show_selected()

        self.nav_focused = False
        self.nav.set_focused(False)

        self.page.focus_in()

    # ---------------------------------------------------------
    # Mouse navigation

    def _on_nav_activated(self, index: int):
        self.nav.index = index

        if 1 <= index <= len(TABS):
            self._select_tab(index - 1)

        elif index == SEARCH:
            self.show_toast("Search — coming soon")

        elif index == SETTINGS:
            self.show_toast("Settings — coming soon")

        elif index == PROFILE:
            self.show_toast("Profile — coming soon")

    # ---------------------------------------------------------
    # Fullscreen management

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.unsetCursor()
            self.activateWindow()
        else:
            self.showFullScreen()
            self.setCursor(Qt.CursorShape.BlankCursor)

    def eventFilter(self, watched, event):
        """Handle fullscreen shortcuts without blocking normal Qt events."""

        if event.type() == QEvent.Type.KeyPress:
            if event.isAutoRepeat():
                return False

            key = event.key()

            if key == K.Key_F11:
                self.toggle_fullscreen()
                return True

            if key == K.Key_Escape and self.isFullScreen() and not self.video.active:
                self.showNormal()
                self.unsetCursor()
                self.activateWindow()
                return True

        # Essential: every unhandled event must return False.
        return False

    # ---------------------------------------------------------
    # Local video and music from the Library

    def _play_video(self, path):
        self._resume_music = self.player.is_playing()
        self.player.pause()
        self.page.focus_out()
        self.nav.hide()
        self.stack.setCurrentWidget(self.video)
        self.setFocus()
        self.video.player.set_volume(self.player.volume())
        self.video.start(path)

    def _close_video(self):
        self.stack.setCurrentIndex(self.nav.selected)
        self.nav.show()
        self.setFocus()
        self._focus_page()
        if self._resume_music:
            self.player.resume()

    def _play_album(self, songs):
        self.music.queue.set_tracks(songs, 0)
        self.music._start(self.music.queue.current)
        self.show_toast(f"Playing: {songs[0].title}")

    # ---------------------------------------------------------
    # Keyboard navigation

    def keyPressEvent(self, event):
        key = event.key()

        if self.video.active:
            self.video.handle_key(key)
            return

        if self.nav_focused:

            if key == K.Key_Left:
                self.nav.move(-1)
                self._show_selected()

            elif key == K.Key_Right:
                self.nav.move(1)
                self._show_selected()

            elif key in (
                K.Key_Down,
                K.Key_Escape,
                K.Key_Backspace,
            ):
                self._focus_page()

            elif key in (
                K.Key_Return,
                K.Key_Enter,
                K.Key_Space,
            ):
                if self.nav.index in (
                    SEARCH,
                    SETTINGS,
                    PROFILE,
                ):
                    names = {
                        SEARCH: "Search",
                        SETTINGS: "Settings",
                        PROFILE: "Profile",
                    }

                    self.show_toast(
                        f"{names[self.nav.index]} — coming soon"
                    )
                else:
                    self._focus_page()

            else:
                super().keyPressEvent(event)

            return

        # Let the active page handle its own navigation.
        if self.page.handle_key(key):
            return

        if key in (
            K.Key_Up,
            K.Key_Escape,
            K.Key_Backspace,
        ):
            self._focus_nav()
            return

        super().keyPressEvent(event)

    # ---------------------------------------------------------
    # Embedded web apps

    def _open_web(self, key: str, url: str):
        if self.web is not None:
            return

        try:
            from .webview import WebApp

        except ImportError:
            self.show_toast(
                "Install WebEngine: "
                "pip install PySide6-Addons"
            )
            return

        try:
            settings = config.load()

            self.page.focus_out()

            self.web = WebApp(
                key,
                url,
                settings.get("tv_user_agent", ""),
                parent=self.stack,
            )

            self.web.closed.connect(self._close_web)

            self.stack.addWidget(self.web)
            self.stack.setCurrentWidget(self.web)

            self.nav.hide()
            self.web.focus_in()

        except Exception as error:

            if self.web is not None:
                self.stack.removeWidget(self.web)
                self.web.shutdown()
                self.web.deleteLater()
                self.web = None

            self.nav.show()

            self.show_toast(
                f"Could not open {key}: {error}"
            )

            print(f"Web app error: {error}")

    def _close_web(self):
        if self.web is None:
            return

        web = self.web
        self.web = None

        self.stack.removeWidget(web)

        web.shutdown()
        web.deleteLater()

        self.stack.setCurrentIndex(self.nav.selected)

        self.nav.show()
        self.setFocus()

        self._focus_page()

    # ---------------------------------------------------------
    # Selected home-screen items

    def _on_activated(self, item):
        app_key = item.title.casefold()

        if (
            item.kind == "app"
            and app_key in self.WEB_APPS
        ):
            key, url = self.WEB_APPS[app_key]
            self._open_web(key, url)
            return

        verb = (
            "Launching"
            if item.kind == "app"
            else "Playing"
        )

        self.show_toast(f"{verb}: {item.title}")

    def _on_movie_activated(self, movie):
        self.show_toast(
            f"{movie.title} - details coming next"
        )

    # ---------------------------------------------------------
    # Toast notifications

    def show_toast(self, message: str):
        self.toast.setText(message)
        self.toast.adjustSize()

        self.toast.move(
            (self.width() - self.toast.width()) // 2,
            self.height() - self.toast.height() - S(60),
        )

        self.toast.raise_()
        self.toast.show()

        self._toast_timer.start()
