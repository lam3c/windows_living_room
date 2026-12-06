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

from . import theme
from .home import HomeScreen
from .local_library import LibraryPage, VideoScreen
from .media.page import MusicPage
from .media.player import MediaPlayer
from .movies.page import MoviesPage
from .movies.tmdb import TmdbClient
from .intro import LogoClosing
from .navbar import (
    POWER,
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

    # Home-screen tile title (lower case) -> (profile name, website).
    # Each site keeps its own saved login in its own profile folder.
    WEB_APPS = {
        "youtube": ("youtube", "https://www.youtube.com/tv"),
        "netflix": ("netflix", "https://www.netflix.com/browse"),
        "prime video": ("primevideo", "https://www.primevideo.com"),
        "disney+": ("disneyplus", "https://www.disneyplus.com"),
        "spotify": ("spotify", "https://open.spotify.com"),
        "twitch": ("twitch", "https://www.twitch.tv"),
        "crunchyroll": ("crunchyroll", "https://www.crunchyroll.com"),
        "steam": ("steam", "https://store.steampowered.com"),
        "stremio": ("stremio", "https://web.stremio.com"),
        "plex": ("plex", "https://app.plex.tv"),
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
        self._closing = False
        self.input_locked = False   # True while the opening animation plays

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

        elif index == POWER:
            self.quit_app()

    # ---------------------------------------------------------
    # Closing the app

    def quit_app(self):
        """Power button: play the closing animation, then exit."""
        if self._closing:
            return

        self._closing = True

        self.player.pause()
        self.toast.hide()

        # Closing: the screen swipes closed over the app, then the logo
        # animation plays backwards (name and logo slide into the line, which
        # then disappears), and only then does the app quit.
        self._logo_out = LogoClosing(self)
        self._logo_out.done.connect(QApplication.quit)

    # ---------------------------------------------------------
    # Startup

    def is_ready(self) -> bool:
        """True once the app has loaded what the first screen needs.

        The opening animation waits on its logo until this is True, then the
        screen swipes open.
        """
        home = self.home

        if not home.client.configured():
            return True            # nothing to wait for (the home screen explains why)

        if home._pending > 0:
            return False           # movie rows are still loading

        return bool(home._category_rows or home._errors)

    # ---------------------------------------------------------
    # Going home

    def go_home(self):
        if self._closing or self.input_locked:
            return

        """Select/Start on the controller, Esc on the keyboard.

        From a web app (YouTube, Netflix, ...) this closes it and returns to
        where you came from. From a video it closes the video. Anywhere else
        it jumps to the Home tab. It never changes fullscreen.
        """
        if self.web is not None:
            self._close_web()
            return

        if self.video.active:
            self.video.handle_key(K.Key_Escape)
            return

        self.nav.show()
        self._select_tab(0)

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
        """Handle global shortcuts without blocking normal Qt events."""

        # While the opening or closing animation plays, ignore the keyboard and controller.
        if (self._closing or self.input_locked) and event.type() in (
            QEvent.Type.KeyPress,
            QEvent.Type.KeyRelease,
        ):
            return True

        if event.type() == QEvent.Type.KeyPress:
            if event.isAutoRepeat():
                return False

            key = event.key()

            if key == K.Key_F11:
                self.toggle_fullscreen()
                return True

            # Only a real keyboard press is "spontaneous". The controller sends
            # synthetic keys, so its B button (Escape) passes through untouched
            # and acts as Back inside YouTube instead of leaving fullscreen.
            if key == K.Key_Escape and event.spontaneous():

                if self.web is not None:
                    self.go_home()
                    return True

                if self.isFullScreen() and not self.video.active:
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
                if self.nav.index == POWER:
                    self.quit_app()

                elif self.nav.index in (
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

    def _open_web(self, key: str, url: str, item=None):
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
            self.page.focus_out()

            # No user agent passed: YouTube picks its own TV identity,
            # every other site gets a normal desktop browser identity.
            self.web = WebApp(
                key,
                url,
                parent=self.stack,
                title=item.title if item else key,
                domain=item.domain if item else "",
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
            self._open_web(key, url, item)
            return

        if item.kind == "app":
            self.show_toast(f"{item.title} — not linked yet")
            return

        self.show_toast(f"Playing: {item.title}")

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