"""Embedded web apps (Youtube TV etc.) using Qt WebnEngine.

Each app gets its own persistent profile, so you sign in once and stay signed in.
Exit bac to the launcher with Home of F1 (gamepad: Back/Select or Start button.)"""

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import config

class WebApp(QWidget):
    closed = Signal()
    
    def __init__(self, name: str, url: str, user_agent: str = "",parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        
        store = config.DIR / "web" / name
        store.mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile(name, self)
        self.profile.setPersistentStoragePath(str(store / "data"))
        self.profile.serCchePath(str(store / "cache"))
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        if user_agent:
            self.profile.setHttpUserAgent(user_agent)
        
        self.page = QWebEnginePage(self.profile, self)
        s = self.page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        self.page.fullScreenRequested.connect(lambda req: req.accept())
        
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setStyleSheet("background:#0b0c0f")
        lay.addWidget(self.view)
        
        for seq in ("Home", "F1", "Ctrl+W"):
            QShortcut(QKeySequence(seq), self, activated=self.closed.emit,
                       context=Qt.ShortcutContext.WindowShortcut)
            
        self.view.load(QUrl(url))
        
    def focus_in(self) -> None:
        self.view.setFocus()
        
    def shutdown(self) -> None:
        self.view.setPage(None)
        self.page.deleteLater()
        self.profile.deleteLater()