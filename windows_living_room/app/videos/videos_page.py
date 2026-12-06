"""Library page: music albums and videos (with TMDB titles and posters) on this PC."""

import os
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from .. import config, theme
from ..data import Item
from ..media.music_widgets import track_pixmap
from ..tasks import run_async
from ..theme import S, font
from ..widgets import PillButton, Row
from .library import best_match, scan_videos

K = Qt.Key
PER_ROW = 7
MAX_ALBUMS = 140


def _album_poster(track) -> QPixmap:
    """The square album cover centred on a poster-shaped card."""
    poster = QPixmap(400, 600)
    poster.fill(QColor("#16181d"))
    cover = track_pixmap(track, 400)
    if cover is not None:
        painter = QPainter(poster)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(0, 100, 400, 400, cover)
        painter.end()
    return poster


class LibraryPage(QWidget):

    activated = Signal(str, str)    # video file path, title
    album_activated = Signal(object)  # list of music tracks

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self._rows = []
        self._video_rows = []
        self._music_rows = []
        self._albums = {}           # card -> tracks
        self._video_count = 0
        self._cards = {}            # path -> card
        self._ids = {}              # TMDB movie id -> path
        self._queue = []
        self._generation = 0
        self._task = None
        self._scanned = False
        self._focused = False
        self.r = 0                  # 0 = toolbar, 1.. = poster rows
        self.c = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, S(120), 0, 0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(S(80), 0, S(80), 0)
        self.status = QLabel("")
        self.status.setFont(font(22, QFont.Weight.DemiBold))
        self.status.setStyleSheet(f"color:{theme.MUTED.name()}")
        toolbar.addWidget(self.status, 1)
        self.buttons = [PillButton("Add video folder", icon="plus"), PillButton("Rescan")]
        for button in self.buttons:
            toolbar.addWidget(button)
        self.buttons[0].activated.connect(lambda *_: self._add_folder())
        self.buttons[1].activated.connect(lambda *_: self._rescan())
        outer.addLayout(toolbar)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        content = QWidget()
        self.col = QVBoxLayout(content)
        self.col.setContentsMargins(0, S(12), 0, S(80))
        self.col.addStretch(1)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, 1)

        self._anim = QPropertyAnimation(self.scroll.verticalScrollBar(), b"value", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    # Scanning
    def folders(self) -> list:
        folders = list(config.load().get("movie_folders", []))
        default = Path.home() / "Videos"
        if not folders and default.is_dir():
            folders = [str(default)]
        return folders

    def _rescan(self) -> None:
        self.scan()
        self.rescan_music()

    def rescan_music(self) -> None:
        """Replaced by the main window with the music page's scanner."""

    def scan(self) -> None:
        if self._task is not None:
            return
        self._scanned = True
        folders = self.folders()
        self.status.setText("Scanning videos...")
        self._task = run_async(
            lambda ctx: scan_videos(folders, ctx), self._on_scanned, self._on_scan_failed)

    def _on_scan_failed(self, message) -> None:
        self._task = None
        self.status.setText(f"Scan failed: {message}")

    def _on_scanned(self, videos) -> None:
        self._task = None
        self._generation += 1
        self._remove(self._video_rows)
        self._video_rows, self._cards, self._ids = [], {}, {}
        self._video_count = len(videos)

        for start in range(0, len(videos), PER_ROW):
            chunk = videos[start:start + PER_ROW]
            items = [Item(v.title, "movie", year=v.year, subtitle=v.label) for v in chunk]
            row = Row("Videos" if start == 0 else "", "poster", items)
            self.col.insertWidget(len(self._music_rows) + len(self._video_rows), row)
            self._video_rows.append(row)
            for i, (video, card) in enumerate(zip(chunk, row.cards)):
                self._cards[video.path] = card
                card.setToolTip(os.path.basename(video.path))
                card.activated.connect(lambda _c, p=video.path: self._open(p))

        self._refresh()

        self._queue = list(videos) if self.client.configured() else []
        for _ in range(4):          # at most four lookups at a time
            self._next_lookup(self._generation)

    # Music
    def set_music(self, tracks) -> None:
        self._remove(self._music_rows)
        self._music_rows, self._albums = [], {}

        albums = {}
        for track in tracks:
            albums.setdefault((track.artist, track.album), []).append(track)
        groups = list(albums.items())[:MAX_ALBUMS]

        for start in range(0, len(groups), PER_ROW):
            chunk = groups[start:start + PER_ROW]
            items = [Item(album if songs[0].has_album else artist, "movie")
                     for (artist, album), songs in chunk]
            row = Row("Music" if start == 0 else "", "poster", items)
            self.col.insertWidget(len(self._music_rows), row)
            self._music_rows.append(row)
            for ((artist, album), songs), card in zip(chunk, row.cards):
                card.pm = _album_poster(songs[0])
                card.setToolTip(f"{album}\n{artist}")
                card.activated.connect(lambda _c, s=songs: self.album_activated.emit(s))
                self._albums[card] = songs

        self._refresh()

    def _remove(self, rows) -> None:
        for row in rows:
            self.col.removeWidget(row)
            row.deleteLater()

    def _refresh(self) -> None:
        self._rows = self._music_rows + self._video_rows
        parts = [f"{len(self._albums)} albums", f"{self._video_count} videos"]
        if self._video_count and not self.client.configured():
            parts.append("add a TMDB key for video posters")
        self.status.setText("  ·  ".join(parts))
        self.r = min(self.r, len(self._rows))
        self.c = 0
        self._apply()

    def _add_folder(self) -> None:
        # Adds a video folder; music folders are added on the Music tab.
        folder = QFileDialog.getExistingDirectory(self, "Choose a video folder", str(Path.home()))
        if not folder:
            return
        folders = self.folders()
        if folder not in folders:
            folders.append(folder)
        config.update(movie_folders=folders)
        self.scan()

    # Online metadata
    def _next_lookup(self, generation) -> None:
        if generation != self._generation or not self._queue:
            return
        video = self._queue.pop(0)

        def done(data):
            if generation != self._generation:
                return
            match = best_match(video, data.get("results", []))
            if match:
                self._apply_metadata(video, match, generation)
            self._next_lookup(generation)

        def failed(_error):
            self._next_lookup(generation)

        self.client.request(
            "/search/tv" if video.is_episode else "/search/movie",
            {"query": video.title}, done, failed, ttl=30 * 24 * 3600)

    def _apply_metadata(self, video, match, generation) -> None:
        card = self._cards.get(video.path)
        if card is None:
            return
        date = str(match.get("release_date") or match.get("first_air_date") or "")
        card.item.title = str(match.get("title") or match.get("name") or video.title)
        card.item.desc = str(match.get("overview") or "")
        card.item.year = int(date[:4]) if date[:4].isdigit() else video.year
        card.setToolTip(f"{card.item.title} {video.label}\n{card.item.desc}")
        if not video.is_episode:
            self._ids[match["id"]] = video.path

        poster = match.get("poster_path")
        if poster:
            def show(pixmap):
                if generation == self._generation and not pixmap.isNull():
                    card.pm = pixmap
                    card.update()
            self.client.image(poster, "w342", show)

    def find(self, movie_id):
        return self._ids.get(movie_id)

    def _open(self, path) -> None:
        card = self._cards.get(path)
        if card is not None:
            self.activated.emit(path, card.item.title)

    # Page protocol
    def focus_in(self) -> None:
        self._focused = True
        if not self._scanned:
            self.scan()
        self._apply()

    def focus_out(self) -> None:
        self._focused = False
        for button in self.buttons:
            button.set_focused(False)
        for row in self._rows:
            row.set_focus(None)

    def handle_key(self, key: int) -> bool:
        count = len(self.buttons) if self.r == 0 else self._rows[self.r - 1].count()

        if key == K.Key_Left:
            self.c = max(0, self.c - 1)
        elif key == K.Key_Right:
            self.c = min(count - 1, self.c + 1)
        elif key == K.Key_Up:
            if self.r == 0:
                return False
            self.r -= 1
        elif key == K.Key_Down:
            self.r = min(len(self._rows), self.r + 1)
        elif key == K.Key_PageUp:
            self.r = max(0, self.r - 3)
        elif key == K.Key_PageDown:
            self.r = min(len(self._rows), self.r + 3)
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            if self.r == 0:
                button = self.buttons[self.c]
                button.activated.emit(button)
            else:
                card = self._rows[self.r - 1].cards[self.c]
                if card in self._albums:
                    self.album_activated.emit(self._albums[card])
                for path, other in self._cards.items():
                    if other is card:
                        self._open(path)
                        break
            return True
        else:
            return False

        self._apply()
        return True

    def _apply(self) -> None:
        if not self._focused:
            return
        count = len(self.buttons) if self.r == 0 else self._rows[self.r - 1].count()
        self.c = min(self.c, count - 1)

        for i, button in enumerate(self.buttons):
            button.set_focused(self.r == 0 and i == self.c)
        for i, row in enumerate(self._rows, start=1):
            row.set_focus(self.c if i == self.r else None)

        bar = self.scroll.verticalScrollBar()
        target = 0 if self.r <= 1 else min(self._rows[self.r - 1].y(), bar.maximum())
        self._anim.stop()
        if target != bar.value():
            self._anim.setStartValue(bar.value())
            self._anim.setEndValue(target)
            self._anim.start()