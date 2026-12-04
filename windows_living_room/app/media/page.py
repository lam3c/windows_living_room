
"""Local music library page."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtGui import QPixmap, QIcon, QFont
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QPushButton,
    QFileDialog,
)

from .. import config, theme
from ..theme import S, font
from ..widgets import PillButton
from .library import scan_music


class MusicScanner(QThread):
    tracks_ready = Signal(object)
    scan_failed = Signal(str)

    def __init__(self, folders, parent=None):
        super().__init__(parent)
        self.folders = folders

    def run(self):
        try:
            tracks = scan_music(self.folders)
            self.tracks_ready.emit(tracks)
        except Exception as error:
            self.scan_failed.emit(str(error))


class MusicPage(QWidget):
    """TV-style local music library."""

    def __init__(self, player, parent=None):
        super().__init__(parent)

        self.player = player
        self.tracks = []
        self.filtered_tracks = []
        self._worker = None

        self.setStyleSheet(
            f"background:{theme.BG.name()};"
            f"color:{theme.TEXT.name()};"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(S(76), S(120), S(76), S(42))
        root.setSpacing(S(22))

        # Header
        header = QHBoxLayout()

        title = QLabel("Music")
        title.setFont(font(42, QFont.Weight.Bold))

        self.count_label = QLabel("Loading library...")
        self.count_label.setFont(font(19))
        self.count_label.setStyleSheet(
            f"color:{theme.MUTED.name()};"
        )

        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.count_label)

        root.addLayout(header)

        # Search and library actions
        toolbar = QHBoxLayout()
        toolbar.setSpacing(S(14))

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search songs, artists or albums")
        self.search.setFont(font(20))
        self.search.setFixedHeight(S(56))
        self.search.setStyleSheet(
            f"""
            QLineEdit {{
                background: {theme.SURFACE.name()};
                color: white;
                border: 1px solid #343945;
                border-radius: {S(12)}px;
                padding: 0 {S(18)}px;
            }}
            QLineEdit:focus {{
                border: 2px solid {theme.ACCENT.name()};
            }}
            """
        )
        self.search.textChanged.connect(self._filter_tracks)

        self.add_folder_button = QPushButton("Add folder")
        self.rescan_button = QPushButton("Rescan")

        for button in (
            self.add_folder_button,
            self.rescan_button,
        ):
            button.setFont(font(18, QFont.Weight.DemiBold))
            button.setFixedHeight(S(56))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    background: {theme.SURFACE_HI.name()};
                    color: white;
                    border: 1px solid #343945;
                    border-radius: {S(12)}px;
                    padding: 0 {S(22)}px;
                }}
                QPushButton:hover {{
                    background: {theme.ACCENT.name()};
                }}
                """
            )

        self.add_folder_button.clicked.connect(self._add_folder)
        self.rescan_button.clicked.connect(self.scan_library)

        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.add_folder_button)
        toolbar.addWidget(self.rescan_button)

        root.addLayout(toolbar)

        # Main track list
        self.track_list = QListWidget()
        self.track_list.setIconSize(QSize(S(58), S(58)))
        self.track_list.setSpacing(S(5))
        self.track_list.setFont(font(19))
        self.track_list.setStyleSheet(
            f"""
            QListWidget {{
                background: transparent;
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                background: {theme.SURFACE.name()};
                color: white;
                border-radius: {S(10)}px;
                padding: {S(9)}px;
                margin-bottom: {S(3)}px;
            }}
            QListWidget::item:selected {{
                background: {theme.SURFACE_HI.name()};
                border: 2px solid {theme.ACCENT.name()};
            }}
            """
        )

        self.track_list.itemClicked.connect(self._play_item)
        root.addWidget(self.track_list, 1)

        # Now playing section
        footer = QHBoxLayout()
        footer.setSpacing(S(18))

        self.now_playing = QLabel("Nothing playing")
        self.now_playing.setFont(font(19, QFont.Weight.DemiBold))
        self.now_playing.setStyleSheet(
            f"color:{theme.MUTED.name()};"
        )

        self.play_button = PillButton(
            "Play",
            primary=True,
            icon="play",
        )
        self.play_button.activated.connect(
            lambda _: self.player.toggle()
        )

        footer.addWidget(self.now_playing, 1)
        footer.addWidget(self.play_button)

        root.addLayout(footer)

        self.player.source_changed.connect(
            self._on_source_changed
        )
        self.player.error_occurred.connect(
            self._on_player_error
        )

        self._load_folders()

    def _load_folders(self):
        folders = config.load().get("music_folders", [])

        # Use the standard Windows Music folder if none is configured.
        if not folders:
            default_folder = Path.home() / "Music"

            if default_folder.is_dir():
                folders = [str(default_folder)]
                config.update(music_folders=folders)

        self.scan_library()

    def scan_library(self):
        if self._worker is not None and self._worker.isRunning():
            return

        folders = config.load().get("music_folders", [])

        if not folders:
            self.count_label.setText("Add a music folder to begin")
            return

        self.count_label.setText("Scanning music...")
        self.rescan_button.setEnabled(False)

        self._worker = MusicScanner(folders, self)
        self._worker.tracks_ready.connect(self._on_tracks_ready)
        self._worker.scan_failed.connect(self._on_scan_failed)
        self._worker.finished.connect(self._on_scan_finished)
        self._worker.start()

    def _on_tracks_ready(self, tracks):
        self.tracks = tracks
        self._filter_tracks()

    def _on_scan_failed(self, message):
        self.count_label.setText(f"Scan failed: {message}")

    def _on_scan_finished(self):
        self.rescan_button.setEnabled(True)
        self._worker = None

    def _filter_tracks(self, query=""):
        query = query.casefold().strip()

        self.filtered_tracks = [
            track for track in self.tracks
            if not query or query in " ".join((
                track.title,
                track.artist,
                track.album,
                track.genre,
            )).casefold()
        ]

        self.track_list.clear()

        for track in self.filtered_tracks:
            subtitle = f"{track.artist}  •  {track.album}"
            text = f"{track.title}\n{subtitle}"

            item = QListWidgetItem(text)
            item.setData(
                Qt.ItemDataRole.UserRole,
                track.path,
            )
            item.setSizeHint(QSize(0, S(78)))

            if track.artwork:
                pixmap = QPixmap()

                if pixmap.loadFromData(track.artwork):
                    item.setIcon(QIcon(pixmap))

            self.track_list.addItem(item)

        self.count_label.setText(
            f"{len(self.filtered_tracks):,} of {len(self.tracks):,} tracks"
        )

        if self.track_list.count():
            self.track_list.setCurrentRow(0)

    def _play_item(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)

        track = next(
            (t for t in self.filtered_tracks if t.path == path),
            None,
        )

        if track is None:
            return

        if self.player.play(track.path):
            self.now_playing.setText(
                f"{track.title}  •  {track.artist}"
            )

    def _on_source_changed(self, path):
        track = next(
            (t for t in self.tracks if t.path == path),
            None,
        )

        if track:
            self.now_playing.setText(
                f"{track.title}  •  {track.artist}"
            )

    def _on_player_error(self, message):
        self.now_playing.setText(f"Playback error: {message}")

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose a music folder",
            str(Path.home()),
        )

        if not folder:
            return

        folders = config.load().get("music_folders", [])

        if folder not in folders:
            folders.append(folder)
            config.update(music_folders=folders)

        self.scan_library()

    def focus_in(self):
        if self.track_list.count():
            self.track_list.setFocus()

    def focus_out(self):
        pass

    def handle_key(self, key):
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            item = self.track_list.currentItem()

            if item:
                self._play_item(item)

            return True

        return False
