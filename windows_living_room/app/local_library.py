"""Library tab: music albums and local videos, plus the offline video player."""

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from . import config
from .data import Item
from .media.music_widgets import track_pixmap
from .tasks import run_async
from .theme import S, font
from .widgets import PillButton, Row

K = Qt.Key
PER_ROW = 7
VIDEO_TYPES = (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".webm", ".mpg", ".mpeg")


def video_folders() -> list:
    folders = list(config.load().get("movie_folders", []))
    default = Path.home() / "Videos"
    if not folders and default.is_dir():
        folders = [str(default)]
    return folders


def scan_videos(folders) -> list:
    found = set()
    for folder in folders:
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if name.lower().endswith(VIDEO_TYPES):
                    found.add(os.path.join(root, name))
    return sorted(found, key=lambda p: os.path.basename(p).lower())


def video_title(path: str) -> str:
    return Path(path).stem.replace(".", " ").replace("_", " ")


def album_poster(track) -> QPixmap:
    poster = QPixmap(400, 600)
    poster.fill(QColor("#16181d"))
    painter = QPainter(poster)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(0, 100, 400, 400, track_pixmap(track, 400))
    painter.end()
    return poster


class LibraryPage(QWidget):

    video_chosen = Signal(str)
    album_chosen = Signal(object)

    def __init__(self, music, parent=None):
        super().__init__(parent)
        self.music = music          # the Music page already scans your songs
        self.videos = []
        self.rows = []              # list of (Row, [actions])
        self.r = 0                  # 0 is the "Add video folder" button
        self.c = 0
        self._scanned = False
        self._focused = False
        self._shown_tracks = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, S(120), 0, 0)

        top = QHBoxLayout()
        top.setContentsMargins(S(80), 0, S(80), 0)
        self.status = QLabel()
        self.status.setFont(font(22))
        self.status.setStyleSheet("color:#aeb5c2")
        top.addWidget(self.status, 1)
        self.add_button = PillButton("Add video folder", icon="plus")
        self.add_button.activated.connect(lambda *_: self.add_folder())
        top.addWidget(self.add_button)
        outer.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)

    # Loading
    def showEvent(self, event):
        super().showEvent(event)
        if not self._scanned:
            self.scan()
        elif self._shown_tracks is not self.music.tracks:
            self.build()

    def scan(self):
        self._scanned = True
        self.status.setText("Scanning...")
        folders = video_folders()
        run_async(lambda ctx: scan_videos(folders), self._on_scanned)

    def _on_scanned(self, videos):
        self.videos = videos
        self.build()

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a video folder")
        if folder:
            folders = video_folders()
            if folder not in folders:
                config.update(movie_folders=folders + [folder])
            self.scan()

    def build(self):
        self._shown_tracks = self.music.tracks
        albums = {}
        for track in self.music.tracks:
            albums.setdefault((track.artist, track.album), []).append(track)

        # (title, picture, action) for each card
        music = [
            (songs[0].album if songs[0].has_album else songs[0].artist,
             album_poster(songs[0]),
             lambda s=songs: self.album_chosen.emit(s))
            for songs in list(albums.values())[:140]
        ]
        videos = [
            (video_title(path), None, lambda p=path: self.video_chosen.emit(p))
            for path in self.videos[:140]
        ]

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, S(12), 0, S(80))
        self.rows = []

        for heading, entries in (("Music", music), ("Videos", videos)):
            for start in range(0, len(entries), PER_ROW):
                chunk = entries[start:start + PER_ROW]
                row = Row(heading if start == 0 else "", "poster",
                          [Item(title, "movie") for title, _pm, _act in chunk])
                for card, (title, picture, action) in zip(row.cards, chunk):
                    card.setToolTip(title)
                    if picture is not None:
                        card.pm = picture
                    card.activated.connect(lambda _c, a=action: a())
                self.rows.append((row, [action for _t, _p, action in chunk]))
                column.addWidget(row)

        column.addStretch(1)
        self.scroll.setWidget(content)     # replaces the previous content
        self.status.setText(f"{len(albums)} albums  ·  {len(self.videos)} videos")
        self.r = self.c = 0
        self._apply()

    # Keyboard and gamepad
    def focus_in(self):
        self._focused = True
        self._apply()

    def focus_out(self):
        self._focused = False
        self.add_button.set_focused(False)
        for row, _actions in self.rows:
            row.set_focus(None)

    def handle_key(self, key) -> bool:
        if key == K.Key_Left:
            self.c -= 1
        elif key == K.Key_Right:
            self.c += 1
        elif key == K.Key_Up:
            if self.r == 0:
                return False
            self.r -= 1
        elif key == K.Key_Down:
            self.r = min(len(self.rows), self.r + 1)
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            if self.r == 0:
                self.add_folder()
            else:
                self.rows[self.r - 1][1][self.c]()
            return True
        else:
            return False
        self._apply()
        return True

    def _apply(self):
        if not self._focused:
            return
        count = 1 if self.r == 0 else len(self.rows[self.r - 1][1])
        self.c = max(0, min(self.c, count - 1))
        self.add_button.set_focused(self.r == 0)
        for number, (row, _actions) in enumerate(self.rows, start=1):
            row.set_focus(self.c if number == self.r else None)
        if self.r:
            self.scroll.ensureWidgetVisible(self.rows[self.r - 1][0], 0, S(20))
        else:
            self.scroll.verticalScrollBar().setValue(0)


class VideoScreen(QWidget):
    """Plays one local video using the whole window. Works offline."""

    closed = Signal()

    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.player = player
        self.active = False
        self.setStyleSheet("background:black")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        player.video_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(player.video_widget, 1)
        hint = QLabel("A / Enter: pause    Left / Right: skip 10s    "
                      "Up / Down: volume    B / Esc: back")
        hint.setFont(font(18))
        hint.setStyleSheet(f"color:#aeb5c2;padding:{S(10)}px {S(40)}px")
        layout.addWidget(hint)

        player.ended.connect(self.stop)
        player.error_occurred.connect(self._on_error)

    def start(self, path):
        self.active = True
        if not self.player.play(path):
            self.stop()

    def stop(self):
        if self.active:
            self.active = False
            self.player.stop()
            self.closed.emit()

    def _on_error(self, message):
        self.window().show_toast(f"Can't play this video: {message}"[:90])
        self.stop()

    def handle_key(self, key):
        if key in (K.Key_Escape, K.Key_Backspace, K.Key_Home):
            self.stop()
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            self.player.toggle()
        elif key == K.Key_Left:
            self.player.seek(self.player.position() - 10_000)
        elif key == K.Key_Right:
            self.player.seek(self.player.position() + 10_000)
        elif key == K.Key_Up:
            self.player.set_volume(self.player.volume() + 0.05)
        elif key == K.Key_Down:
            self.player.set_volume(self.player.volume() - 0.05)