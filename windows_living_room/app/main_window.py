"""Main window: page stack + nav bar overlay + key routing + toast."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from . import config, theme
from .home import HomeScreen
from .navbar import PROFILE, SEARCH, SETTINGS, TABS, NavBar
from .theme import S, font

K = Qt.Key


class Placeholder(QWidget):
    """Stand-in for sections not built yet."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lbl = QLabel(f"{name}\ncoming next")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setFont(font(40, QFont.Weight.DemiBold))
        lbl.setStyleSheet(f"color:{theme.MUTED.name()}")
        lay.addWidget(lbl)

    def focus_in(self): pass
    def focus_out(self): pass
    def handle_key(self, key: int) -> bool: return False


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Windows Living Room")

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack)
        self.setCentralWidget(root)

        self.home = HomeScreen()
        self.home.activated.connect(self._on_activated)
        self.pages = [self.home] + [Placeholder(t) for t in TABS[1:]]
        for pg in self.pages:
            self.stack.addWidget(pg)

        self.nav = NavBar(root)          # floats above the pages
        self.home.scrolled.connect(lambda v: self.nav.set_bg(v / S(260)))

        self.toast = QLabel(self)
        self.toast.setFont(font(22, QFont.Weight.DemiBold))
        self.toast.setStyleSheet(
            f"background:{theme.SURFACE_HI.name()};color:white;"
            f"padding:{S(14)}px {S(28)}px;border-radius:{S(14)}px")
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=2200)
        self._toast_timer.timeout.connect(self.toast.hide)

        self.nav_focused = False
        self._focus_page()
        
        self.web = None # the embedded web app currently open (if any)

    def _place_nav(self) -> None:
        root = self.centralWidget()
        self.nav.setGeometry(0, 0, root.width(), self.nav.height())
        self.nav.raise_()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._place_nav()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._place_nav()

    # ---------------------------------------------------------------- focus
    @property
    def page(self):
        return self.pages[self.nav.selected]

    def _focus_nav(self) -> None:
        self.page.focus_out()
        self.nav_focused = True
        self.nav.set_focused(True)

    def _focus_page(self) -> None:
        self.nav_focused = False
        self.nav.set_focused(False)
        self.page.focus_in()

    def _show_selected(self) -> None:
        self.stack.setCurrentIndex(self.nav.selected)
        self.nav.set_bg(1.0 if self.nav.selected != 0 else 0.0)

    # ----------------------------------------------------------------- keys
    def keyPressEvent(self, e) -> None:
        k = e.key()
        if k == K.Key_F11:
            self.setWindowState(self.windowState() ^ Qt.WindowState.WindowFullScreen)
            return
        if self.nav_focused:
            if k == K.Key_Left:
                self.nav.move(-1); self._show_selected()
            elif k == K.Key_Right:
                self.nav.move(1); self._show_selected()
            elif k in (K.Key_Down, K.Key_Escape, K.Key_Backspace):
                self._focus_page()
            elif k in (K.Key_Return, K.Key_Enter, K.Key_Space):
                if self.nav.index in (SEARCH, SETTINGS, PROFILE):
                    name = {SEARCH: "Search", SETTINGS: "Settings", PROFILE: "Profile"}[self.nav.index]
                    self.show_toast(f"{name} — coming soon")
                else:
                    self._focus_page()
            return
        if self.page.handle_key(k):
            return
        if k in (K.Key_Up, K.Key_Escape, K.Key_Backspace):
            self._focus_nav()
            
            
    # web apps
    WEB_APPS ={"Youtube": ("youtube", "https://www.youtube.com/tv")}
    
    def _open_web(self, key: str, url: str) -> None:
        try:
            from .webview import WebApp
        except ImportError:
            self.show_toast("Web apps need: pip install PySide6-WebEngine")
            return
        cfg = config.load()
        self.page.focus_out()
        self.web = WebApp(key, url, cfg.get("tv_user_agent",""))
        self.web.closed.connect(self.close_web)
        self.stac.setCurrentWidget(self.web)
        self.nav.hide()
        self.web.focus_in()
        
    def _close_web(self) -> None:
        if self.web is None:
            return
        web, self.web = self.web, None
        self.stack.removeWidget(web)
        web.shutdown()
        web.deleteLater()
        self.stack.setCurrentindex(self.nav.selected)
        self.nav.show()
        self.setFocus()
        self._focus_page()

    def _on_activated(self, item) -> None:
        if item.kind == "app" and item.title in self.WEB_APPS:
            key, url = self.WEB_APPS[item.title]
            self._open_web(key, url)
            return
        verb = "Launching" if item.kind == "app" else "Playing"
        self.show_toast(f"{verb}: {item.title}")

    def show_toast(self, text: str) -> None:
        self.toast.setText(text)
        self.toast.adjustSize()
        self.toast.move((self.width() - self.toast.width()) // 2,
                        self.height() - self.toast.height() - S(60))
        self.toast.raise_()
        self.toast.show()
        self._toast_timer.start()