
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
from .movies.tmdb import TmdbClient
from .intro import LogoClosing
from .navbar import (
    POWER,
    SETTINGS,
    TABS,
    NavBar,
)
from .settings import SettingsOverlay
from .ambient import AmbientOverlay
from .keyboard import VirtualKeyboard
from .theme import S, font
from .browser import BrowserPage
from .live_world import LiveWorldPage


K = Qt.Key


class Placeholder(QWidget):
    """Temporary page for sections not implemented yet."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)

        label = QLabel(f"{name}\nComing next")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFont(font(40, QFont.Weight.DemiBold))
        label.setStyleSheet(
            f"color:{theme.MUTED.name()}"
        )

        layout.addWidget(label)

    def focus_in(self):
        pass

    def focus_out(self):
        pass

    def handle_key(self, key: int) -> bool:
        return False


class MainWindow(QMainWindow):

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
    
    def closeEvent(self, event):
        if hasattr(self, "browser"):
            self.browser.shutdown()
            
        super().closeEvent(event)
        
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Windows Living Room")

        self.nav_focused = False
        self.web = None
        self._closing = False
        self.input_locked = False

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.setCentralWidget(root)

        # Shared services.
        self.tmdb = TmdbClient(self)
        self.player = MediaPlayer(self)

        # Pages.
        self.home = HomeScreen(client=self.tmdb)
        self.home.activated.connect(self._on_activated)

        self.music = MusicPage(self.player)

        self.library = LibraryPage(self.music)
        
        self.library.video_chosen.connect(self._play_video)
        
        self.library.album_chosen.connect(self._play_album)
        
        self.browser = BrowserPage(self.stack)
        
        self.live_world = LiveWorldPage(self.stack)
        
        self.pages = [
            self.home,
            self.music,
            self.library,
            self.live_world,
            self.browser,
        ]

        for page in self.pages:
            self.stack.addWidget(page)

        # Videos use their own player.
        self.video = VideoScreen(MediaPlayer(self))
        self.video.closed.connect(self._close_video)
        self.stack.addWidget(self.video)

        self._resume_music = False

        # Navigation bar.
        self.nav = NavBar(root)
        self.nav.activated.connect(self._on_nav_activated)

        self.home.scrolled.connect(
            lambda value: self.nav.set_bg(value / S(260))
        )

        # Toast notifications.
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

        # Settings and ambient overlays.
        self.settings = SettingsOverlay(self)
        self.ambient = AmbientOverlay(
            self,
            can_show=self._can_idle,
        )

        # Virtual keyboard.
        self.keyboard = VirtualKeyboard(self)

        self._focus_page()

        # Application-wide keyboard handling.
        app = QApplication.instance()

        if app is not None:
            app.installEventFilter(self)
            app.focusChanged.connect(self._on_focus_changed)

    # ---------------------------------------------------------
    # Current page

    @property
    def page(self):
        return self.pages[self.nav.selected]

    # ---------------------------------------------------------
    # Idle / ambient overlay

    def _can_idle(self):
        return not (
            self._closing
            or self.input_locked
            or self.web is not None
            or self.video.active
            or self.settings.isVisible()
            or self.keyboard.isVisible()
        )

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

        if hasattr(self, "keyboard") and self.keyboard.isVisible():
            self.keyboard._place()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_nav()
        
        if hasattr(self, "live_world"):
            self.live_world.shutdown()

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

        if self.keyboard.isVisible():
            self.keyboard.close_keyboard()

        self.page.focus_out()

        self.nav.selected = tab_index
        self.nav.index = tab_index + 1

        self._show_selected()

        self.nav_focused = False
        self.nav.set_focused(False)

        self.page.focus_in()

    # ---------------------------------------------------------
    # Virtual keyboard

    def _on_focus_changed(self, old, new):
        """Open the virtual keyboard when Music search receives focus."""

        if self._closing or self.input_locked:
            return

        if self.web is not None or self.settings.isVisible():
            return

        if new is self.music.search:
            QTimer.singleShot(
                0,
                self._open_music_keyboard_if_focused,
            )
            return

        if (
            self.keyboard.isVisible()
            and self.keyboard.auto
            and new is not self.music.search
        ):
            self.keyboard.close_keyboard()

    def _open_music_keyboard_if_focused(self):
        if self._closing or self.input_locked:
            return

        if self.nav.selected != 1:
            return

        if not self.music.search.hasFocus():
            return

        if self.keyboard.isVisible():
            return

        self.show_keyboard(
            self.music.search,
            title="Search music",
        )

    def show_keyboard(self, target=None, title="Enter text"):
        """Open the virtual keyboard for a Qt text input."""

        if self._closing or self.input_locked:
            return

        if target is None:
            target = self.music.search

        if target is None:
            return

        if self.keyboard.isVisible():
            return

        self.keyboard.open(
            title=title,
            text=target.text(),
            placeholder=target.placeholderText(),
            on_change=target.setText,
            on_done=target.setText,
            restore=target.setFocus,
            auto=True,
        )

    # ---------------------------------------------------------
    # Mouse navigation

    def _on_nav_activated(self, index: int):
        self.nav.index = index

        if 1 <= index <= len(TABS):
            self._select_tab(index - 1)

        elif index == SETTINGS:
            if self.keyboard.isVisible():
                self.keyboard.close_keyboard()

            self.settings.open()

        elif index == POWER:
            self.quit_app()

    # ---------------------------------------------------------
    # Closing the app

    def quit_app(self):
        """Power button: play the closing animation, then exit."""

        if self._closing:
            return

        self._closing = True

        if self.keyboard.isVisible():
            self.keyboard.close_keyboard()

        self.player.pause()
        self.toast.hide()

        self._logo_out = LogoClosing(self)
        self._logo_out.done.connect(QApplication.quit)

    # ---------------------------------------------------------
    # Startup

    def is_ready(self) -> bool:
        """True once the app has loaded what the first screen needs."""

        home = self.home

        if not home.client.configured():
            return True

        if home._pending > 0:
            return False

        return bool(home._category_rows or home._errors)

    # ---------------------------------------------------------
    # Going home

    def go_home(self):
        """Return to the launcher without changing fullscreen."""

        if self._closing or self.input_locked:
            return

        if self.keyboard.isVisible():
            self.keyboard.close_keyboard()
            return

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

        if (
            self._closing or self.input_locked
        ) and event.type() in (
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

            # Only a real physical Escape exits fullscreen or closes a web app.
            if key == K.Key_Escape and event.spontaneous():

                if self.keyboard.isVisible():
                    return False

                if self.web is not None:
                    self.go_home()
                    return True

                if self.isFullScreen() and not self.video.active:
                    self.showNormal()
                    self.unsetCursor()
                    self.activateWindow()
                    return True

        return False

    # ---------------------------------------------------------
    # Local video and music from the Library

    def _play_video(self, path):
        if self.keyboard.isVisible():
            self.keyboard.close_keyboard()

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

        self.show_toast(
            f"Playing: {songs[0].title}"
        )

    # ---------------------------------------------------------
    # Keyboard navigation

    def keyPressEvent(self, event):
        key = event.key()

        if self.keyboard.isVisible():
            return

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

                elif self.nav.index == SETTINGS:
                    self.settings.open()

                else:
                    self._focus_page()

            else:
                super().keyPressEvent(event)

            return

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

        if self.keyboard.isVisible():
            self.keyboard.close_keyboard()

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

        if item.kind == "app" and app_key == "ambient":
            self.ambient.open()
            return

        if (
            item.kind == "app"
            and app_key in self.WEB_APPS
        ):
            key, url = self.WEB_APPS[app_key]
            self._open_web(key, url, item)
            return

        if item.kind == "app":
            self.show_toast(
                f"{item.title} — not linked yet"
            )
            return

        self.show_toast(
            f"Playing: {item.title}"
        )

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
