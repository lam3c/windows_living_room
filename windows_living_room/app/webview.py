"""Embedded web apps such as Youtube TV."""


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
        
        self.back_button = QPushButton(
            "Back to Living Room"
        )
        
        self.back_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        
        self.back_button.setStyleSheet("""
                                       QPushButton {
                                           background: #252a33;
                                           color: white;
                                           border: none;
                                           border-radius: 8px;
                                           padding: 10px, 18px;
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
        
        self.back_button.clicked.connect(
            self.closed.emit
        )
        
        toolbar.addWidget(self.back_button)
        toolbar.addStretch(1)
        
        layout.addLayout(toolbar)
        
        #Persistent browser profile
        
        store = config.DIR / "web" / name
        
        store.mkdir(
            parents=True,
            exist_ok=True
        )
        
        self.profile = QWebEngineProfile(
            name, 
            self,
        )
        
        self.profile.setPersistentStoragePath(
            str(store / "cache")
        )
        
        self.profile.setPersistentCookiesPolicy(
            
QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        
        if user_agent:
            self.profile.setHttpUserAgent(
                user_agent
            )
            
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
            lambda req: req.accept()
        )
        
        #Browser view
        
        self.view = QWebEngineView(self)
        
        self.view.setPage(self.page)
        
        self.view.setStyleSheet(
            "background: #0b0c0f;"
        )
        
        layout.addChildWidget(self.view)
        
        # Keyboard shortcuts to return to the launcher
        
        for sequence in (
            "Home",
            "F1",
            "Ctrl+W",
        ):
            
            shortcut = QShortcut(
                QKeySequence(sequence),
                self,
            )
            
            shortcut.activated.connect(
                self.closed.emit
            )
            
            
            #Open the requested website
            
            self.view.load(
                QUrl(url)
            )
            
        def focus_in(self) -> None:
            self.view.setFocus()
            
        def shutdown(self) -> None:
            
            self.view.stop()
            self.view.setPage(None)
            
            self.page.deleteLater()
            self.profile.deleteLater()
        