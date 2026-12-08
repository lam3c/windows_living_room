"""Real app icons, fetched/extracted at runtime and cached on disk.

Order of preference for each app:
  1. cached PNG   (~/.windows_living_room/icons/<name>.png)
  2. icon from the installed program on this PC (Windows exe icon)
  3. the service's own website icon, downloaded in the background
  4. (the UI draws a letter tile if none of the above is available)
"""
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import QFileInfo, QObject, QPointF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QFileIconProvider

CACHE_DIR = Path.home() / ".windows_living_room" / "icons"

# Likely install locations for desktop apps (first existing wins).
LOCAL_EXES = {
    "Steam": [r"C:\Program Files (x86)\Steam\steam.exe"],
    "VLC": [r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe"],
    "Kodi": [r"C:\Program Files\Kodi\kodi.exe"],
    "Spotify": [os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe")],
    "Plex": [os.path.expandvars(r"%LOCALAPPDATA%\Plex\Plex\Plex.exe"),
             r"C:\Program Files\Plex\Plex\Plex.exe"],
    "Stremio": [os.path.expandvars(r"%LOCALAPPDATA%\Programs\LNV\Stremio-4\stremio.exe")],
}


def _ambient_icon() -> QPixmap:
    """Built-in icon for the Ambient tile: a quiet sunrise over two hills."""
    size = 256
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Sky (solid to every corner, so the icon fills its round tile).
    sky = QLinearGradient(0, 0, 0, size)
    sky.setColorAt(0.00, QColor("#131838"))
    sky.setColorAt(0.50, QColor("#4b3578"))
    sky.setColorAt(0.78, QColor("#e5796b"))
    sky.setColorAt(1.00, QColor("#f7c27b"))
    p.fillRect(pm.rect(), sky)

    p.setPen(Qt.PenStyle.NoPen)

    for x, y, r, alpha in (
        (52, 44, 2.2, 200), (110, 28, 1.6, 160), (190, 52, 2.0, 190),
        (150, 84, 1.4, 130), (78, 92, 1.4, 120), (222, 100, 1.6, 120),
    ):
        p.setBrush(QColor(255, 255, 255, alpha))
        p.drawEllipse(QPointF(x, y), r, r)

    sun = QPointF(128, 168)
    glow = QRadialGradient(sun, 110)
    glow.setColorAt(0.0, QColor(255, 214, 150, 190))
    glow.setColorAt(1.0, QColor(255, 214, 150, 0))
    p.setBrush(glow)
    p.drawEllipse(sun, 110, 110)

    p.setBrush(QColor("#ffe6b0"))
    p.drawEllipse(sun, 34, 34)

    back = QPainterPath()
    back.moveTo(0, 190)
    back.cubicTo(60, 150, 110, 176, 150, 184)
    back.cubicTo(190, 192, 225, 160, 256, 172)
    back.lineTo(256, 256)
    back.lineTo(0, 256)
    back.closeSubpath()
    p.setBrush(QColor("#3a2a5c"))
    p.drawPath(back)

    front = QPainterPath()
    front.moveTo(0, 222)
    front.cubicTo(70, 196, 120, 236, 180, 216)
    front.cubicTo(215, 205, 240, 208, 256, 214)
    front.lineTo(256, 256)
    front.lineTo(0, 256)
    front.closeSubpath()
    p.setBrush(QColor("#1a1534"))
    p.drawPath(front)

    p.end()
    return pm


BUILTIN = {"Ambient": _ambient_icon}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


class IconStore(QObject):
    ready = Signal(str)   # app name whose icon just became available

    def __init__(self):
        super().__init__()
        self._mem: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._nam = QNetworkAccessManager(self)
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    def get(self, name: str, domain: str = "") -> QPixmap | None:
        if name in self._mem:
            return self._mem[name]
        if name in BUILTIN:
            self._mem[name] = BUILTIN[name]()
            return self._mem[name]
        path = CACHE_DIR / f"{_slug(name)}.png"
        if path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                self._mem[name] = pm
                return pm
        pm = self._local_icon(name)
        if pm is not None:
            self._store(name, pm)
            return pm
        if domain and name not in self._pending:
            self._fetch(name, domain)
        return None

    # ------------------------------------------------------------------
    def _store(self, name: str, pm: QPixmap) -> None:
        self._mem[name] = pm
        try:
            pm.save(str(CACHE_DIR / f"{_slug(name)}.png"), "PNG")
        except Exception:
            pass

    def _local_icon(self, name: str) -> QPixmap | None:
        if sys.platform != "win32":
            return None
        for exe in LOCAL_EXES.get(name, []):
            if os.path.exists(exe):
                pm = QFileIconProvider().icon(QFileInfo(exe)).pixmap(256, 256)
                if not pm.isNull():
                    return pm
        return None

    def _fetch(self, name: str, domain: str) -> None:
        self._pending.add(name)
        url = QUrl(f"https://www.google.com/s2/favicons?domain={domain}&sz=256")
        req = QNetworkRequest(url)
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        reply = self._nam.get(req)
        reply.finished.connect(lambda r=reply, n=name: self._done(r, n))

    def _done(self, reply: QNetworkReply, name: str) -> None:
        data = reply.readAll()
        reply.deleteLater()
        pm = QPixmap()
        if reply.error() == QNetworkReply.NetworkError.NoError and pm.loadFromData(bytes(data)):
            if pm.width() >= 32:
                self._store(name, pm)
                self.ready.emit(name)


_store_singleton: IconStore | None = None


def icons() -> IconStore:
    global _store_singleton
    if _store_singleton is None:
        _store_singleton = IconStore()
    return _store_singleton