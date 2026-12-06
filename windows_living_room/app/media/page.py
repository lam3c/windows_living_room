"""Local music page: now-playing panel (cover, seek, transport) + searchable library."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .. import config, theme
from ..theme import S, font
from .library import scan_music
from .music_widgets import (
    CoverArt,
    ElidedLabel,
    IconButton,
    KbPill,
    SearchField,
    SeekBar,
    TrackList,
    VolumeBar,
    track_pixmap,
)
from .player import PlayQueue

K = Qt.Key

# Keyboard zones
LIST, TOOLBAR, PANEL = "list", "toolbar", "panel"
# Panel rows
ROW_SEEK, ROW_BUTTONS, ROW_VOLUME = 0, 1, 2
# Transport buttons, left to right
B_SHUFFLE, B_PREV, B_STOP, B_PLAY, B_NEXT, B_REPEAT = range(6)

SEEK_STEP_MS = 10_000
VOLUME_STEP = 0.05


class MusicScanner(QThread):
    progress = Signal(int)
    tracks_ready = Signal(object)
    scan_failed = Signal(str)

    def __init__(self, folders, parent=None):
        super().__init__(parent)
        self.folders = folders

    def run(self):
        try:
            tracks = scan_music(self.folders, progress=self.progress.emit)
            self.tracks_ready.emit(tracks)
        except Exception as error:
            self.scan_failed.emit(str(error))


class MusicPage(QWidget):
    """TV-style local music player."""

    library_changed = Signal(object)    # list of tracks after a scan

    def __init__(self, player, parent=None):
        super().__init__(parent)

        self.player = player
        self.queue = PlayQueue()
        self.tracks = []
        self.filtered_tracks = []
        self._worker = None
        self._active = False          # the player is currently playing one of our queue tracks
        self._failures = 0
        self._current = None          # MusicTrack shown in the now-playing panel

        # keyboard focus state
        self.zone = LIST
        self.tb_index = 0             # 0 search, 1 add folder, 2 rescan
        self.panel_row = ROW_BUTTONS
        self.btn_index = B_PLAY
        self._page_focused = False

        # ambient background
        self._bg = None
        self._bg_prev = None
        self._bg_fade = 1.0
        self._bg_anim = QVariantAnimation(self)
        self._bg_anim.setDuration(700)
        self._bg_anim.setStartValue(0.0)
        self._bg_anim.setEndValue(1.0)
        self._bg_anim.valueChanged.connect(self._on_bg_fade)

        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        settings = config.load()
        self.queue.shuffle = bool(settings.get("music_shuffle", False))
        repeat = settings.get("music_repeat", "off")
        self.queue.repeat = repeat if repeat in PlayQueue.REPEAT_MODES else "off"
        volume = float(settings.get("music_volume", 0.7) or 0.0)
        self.player.set_volume(volume)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save_volume)

        self._build_ui(volume)
        self._connect_player()
        self._sync_mode_buttons()
        self._apply_focus()
        self._load_folders()

    # ------------------------------------------------------------------ UI

    def _build_ui(self, volume: float) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(S(76), S(118), S(76), S(44))
        root.setSpacing(S(60))

        # ---- Left: now playing
        left = QVBoxLayout()
        left.setSpacing(S(6))

        self.np_label = ElidedLabel(
            "NOW PLAYING", 17, QFont.Weight.DemiBold, theme.MUTED.name(), letter_spacing=3,
        )
        left.addWidget(self.np_label)

        self.cover = CoverArt()
        left.addWidget(self.cover, 1)

        self.title_label = ElidedLabel("Nothing playing", 36, QFont.Weight.Bold)
        self.artist_label = ElidedLabel("", 24, QFont.Weight.Normal, "#c9ced8")
        self.album_label = ElidedLabel("Pick a song from your library", 19,
                                       QFont.Weight.Normal, theme.MUTED.name())
        left.addWidget(self.title_label)
        left.addWidget(self.artist_label)
        left.addWidget(self.album_label)

        self.seek = SeekBar()
        self.seek.seek_requested.connect(self.player.seek)
        left.addSpacing(S(6))
        left.addWidget(self.seek)

        specs = [
            ("shuffle", 62, False),
            ("prev", 68, False),
            ("stop", 62, False),
            ("play", 92, True),
            ("next", 68, False),
            ("repeat", 62, False),
        ]
        self.buttons = [IconButton(kind, d, primary) for kind, d, primary in specs]

        row = QHBoxLayout()
        row.setSpacing(S(2))
        row.addStretch(1)
        for button in self.buttons:
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        left.addLayout(row)

        self.buttons[B_SHUFFLE].activated.connect(self._toggle_shuffle)
        self.buttons[B_PREV].activated.connect(self._previous)
        self.buttons[B_STOP].activated.connect(self._stop)
        self.buttons[B_PLAY].activated.connect(self._toggle_play)
        self.buttons[B_NEXT].activated.connect(self._next)
        self.buttons[B_REPEAT].activated.connect(self._cycle_repeat)

        self.volume = VolumeBar()
        self.volume.set_volume(volume)
        self.volume.volume_changed.connect(self._set_volume)
        vol_row = QHBoxLayout()
        vol_row.addStretch(1)
        vol_row.addWidget(self.volume, 3)
        vol_row.addStretch(1)
        left.addLayout(vol_row)

        left_host = QWidget()
        left_host.setLayout(left)
        left_host.setFixedWidth(S(600))
        root.addWidget(left_host)

        # ---- Right: library
        right = QVBoxLayout()
        right.setSpacing(S(20))

        header = QHBoxLayout()
        title = QLabel("Music")
        title.setFont(font(42, QFont.Weight.Bold))
        title.setStyleSheet("background:transparent;color:white")
        self.count_label = QLabel("Loading library...")
        self.count_label.setFont(font(19))
        self.count_label.setStyleSheet(f"background:transparent;color:{theme.MUTED.name()}")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.count_label)
        right.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(S(14))
        self.search = SearchField()
        self.search.textChanged.connect(self._filter_tracks)
        self.add_folder_button = KbPill("Add folder", icon="plus")
        self.rescan_button = KbPill("Rescan")
        self.add_folder_button.activated.connect(lambda *_: self._add_folder())
        self.rescan_button.activated.connect(lambda *_: self.scan_library())
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.add_folder_button)
        toolbar.addWidget(self.rescan_button)
        right.addLayout(toolbar)

        self.track_list = TrackList()
        self.track_list.activated.connect(self._on_list_activated)
        right.addWidget(self.track_list, 1)

        root.addLayout(right, 1)

    def _connect_player(self) -> None:
        p = self.player
        p.source_changed.connect(self._on_source_changed)
        p.error_occurred.connect(self._on_player_error)
        p.position_changed.connect(self._on_position)
        p.duration_changed.connect(self._on_duration)
        p.playback_changed.connect(self._on_playback_changed)
        p.ended.connect(self._on_ended)

    # ------------------------------------------------------------ background

    def _on_bg_fade(self, value):
        self._bg_fade = float(value)
        self.update()

    def _set_background(self, track) -> None:
        self._bg_prev = self._bg
        pm = track_pixmap(track, 96) if track is not None else None
        self._bg = (
            pm.scaled(40, 40, Qt.AspectRatioMode.IgnoreAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)
            if pm is not None else None
        )
        self._bg_anim.stop()
        self._bg_anim.start()

    def _draw_bg(self, p, pm, opacity):
        size = pm.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        p.setOpacity(opacity)
        p.drawPixmap((self.width() - size.width()) // 2,
                     (self.height() - size.height()) // 2,
                     size.width(), size.height(), pm)
        p.setOpacity(1.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), theme.BG)

        if self._bg_prev is not None and self._bg_fade < 1.0:
            self._draw_bg(p, self._bg_prev, 1.0)
        if self._bg is not None:
            self._draw_bg(p, self._bg, self._bg_fade)

        # keep text readable: dim everything, fade to the page colour at the edges
        p.fillRect(self.rect(), QColor(11, 12, 15, 168 if self._bg is not None else 0))
        vertical = QLinearGradient(0, 0, 0, self.height())
        vertical.setColorAt(0.0, QColor(11, 12, 15, 230))
        vertical.setColorAt(0.28, QColor(11, 12, 15, 0))
        vertical.setColorAt(0.78, QColor(11, 12, 15, 0))
        vertical.setColorAt(1.0, QColor(11, 12, 15, 235))
        p.fillRect(self.rect(), vertical)

    # --------------------------------------------------------------- library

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
            self.track_list.empty_text = "No music folder yet.\nChoose  Add folder  to pick one."
            self.track_list.update()
            return

        self.count_label.setText("Scanning music...")
        self.track_list.empty_text = "Scanning your music..."
        self.track_list.update()

        self._worker = MusicScanner(folders, self)
        self._worker.progress.connect(
            lambda n: self.count_label.setText(f"Scanning...  {n:,} songs")
        )
        self._worker.tracks_ready.connect(self._on_tracks_ready)
        self._worker.scan_failed.connect(self._on_scan_failed)
        self._worker.finished.connect(self._on_scan_finished)
        self._worker.start()

    def _on_tracks_ready(self, tracks):
        self.tracks = tracks
        self._filter_tracks()
        self.library_changed.emit(tracks)

    def _on_scan_failed(self, message):
        self.count_label.setText(f"Scan failed: {message}")

    def _on_scan_finished(self):
        self._worker = None

    def _filter_tracks(self, _text=None):
        query = self.search.text().casefold().strip()

        self.filtered_tracks = [
            track for track in self.tracks
            if not query or query in " ".join((
                track.title, track.artist, track.album, track.genre,
            )).casefold()
        ]

        self.track_list.empty_text = (
            f"No songs match “{self.search.text().strip()}”" if query
            else "No songs found in your music folders.\nChoose  Add folder  to add more."
        )
        self.track_list.set_tracks(self.filtered_tracks)
        self._mark_playing_row()

        if query:
            self.count_label.setText(
                f"{len(self.filtered_tracks):,} of {len(self.tracks):,} songs"
            )
        else:
            self.count_label.setText(f"{len(self.tracks):,} songs")

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose a music folder", str(Path.home())
        )
        if not folder:
            return

        folders = config.load().get("music_folders", [])
        if folder not in folders:
            folders.append(folder)
            config.update(music_folders=folders)

        self.scan_library()

    # -------------------------------------------------------------- playback

    def _on_list_activated(self, index: int):
        self._play_from_list(index)

    def play_tracks(self, tracks):
        """Play a set of songs chosen elsewhere (for example the Library)."""
        if not tracks:
            return
        self.queue.set_tracks(tracks, 0)
        self._start(self.queue.current)

    def _play_from_list(self, index: int):
        if not 0 <= index < len(self.filtered_tracks):
            return
        self.queue.set_tracks(self.filtered_tracks, index)
        self._start(self.queue.current)

    def _start(self, track) -> None:
        if track is None:
            return
        self._active = True
        if not self.player.play(track.path):
            self._active = False

    def _toggle_play(self, *_):
        if self._active and self.queue.current is not None:
            self.player.toggle()
        else:
            self._play_from_list(self.track_list.current_index())

    def _stop(self, *_):
        self.player.stop()

    def _next(self, *_):
        if not self.queue.tracks:
            self._play_from_list(self.track_list.current_index())
            return
        self._start(self.queue.next(auto=False))

    def _previous(self, *_):
        if not self.queue.tracks:
            return
        if self.player.position() > 3000:
            self.player.seek(0)
            return
        self._start(self.queue.previous())

    def _toggle_shuffle(self, *_):
        self.queue.set_shuffle(not self.queue.shuffle)
        config.update(music_shuffle=self.queue.shuffle)
        self._sync_mode_buttons()
        self._toast("Shuffle on" if self.queue.shuffle else "Shuffle off")

    def _cycle_repeat(self, *_):
        mode = self.queue.cycle_repeat()
        config.update(music_repeat=mode)
        self._sync_mode_buttons()
        self._toast({"off": "Repeat off", "all": "Repeat all", "one": "Repeat this song"}[mode])

    def _sync_mode_buttons(self):
        self.buttons[B_SHUFFLE].set_active(self.queue.shuffle)
        self.buttons[B_REPEAT].set_kind("repeat_one" if self.queue.repeat == "one" else "repeat")
        self.buttons[B_REPEAT].set_active(self.queue.repeat != "off")

    def _seek_by(self, delta_ms: int):
        duration = self.player.duration()
        target = self.player.position() + delta_ms
        if duration > 0:
            target = min(target, max(0, duration - 500))
        self.player.seek(max(0, target))

    def _set_volume(self, value: float):
        value = max(0.0, min(1.0, value))
        self.player.set_volume(value)
        self.volume.set_volume(value)
        self._save_timer.start()

    def _save_volume(self):
        config.update(music_volume=round(self.player.volume(), 3))

    # ---------------------------------------------------------- player events

    def _on_source_changed(self, path: str):
        track = self.queue.current
        if track is not None and track.path == path:
            self._active = True
            self._show_track(track)
        else:
            self._active = False

    def _show_track(self, track) -> None:
        self._current = track
        self.cover.set_track(track)
        self._set_background(track)

        self.title_label.setText(track.title)
        self.artist_label.setText(track.artist if track.has_artist else "Unknown artist")
        bits = [b for b in (track.album if track.has_album else "", track.year) if b]
        self.album_label.setText("  ·  ".join(bits))

        self.seek.set_position(0)
        self.seek.set_duration(track.duration_ms)
        self._mark_playing_row()

    def _mark_playing_row(self):
        playing = self.player.is_playing() and self._active
        path = self._current.path if (self._current and self._active) else None
        self.track_list.set_playing(path, playing)

    def _on_position(self, ms: int):
        if self._active:
            self.seek.set_position(ms)
            if ms > 1000:
                self._failures = 0

    def _on_duration(self, ms: int):
        if self._active and ms > 0:
            self.seek.set_duration(ms)

    def _on_playback_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.buttons[B_PLAY].set_kind("pause" if playing and self._active else "play")
        self._mark_playing_row()

    def _on_ended(self):
        if not self._active:
            return
        nxt = self.queue.next(auto=True)
        if nxt is not None:
            self._start(nxt)
        else:
            self.player.stop()

    def _on_player_error(self, message: str):
        if not self._active:
            return
        self._failures += 1
        self._toast(f"Can't play this song: {message}"[:90])
        # skip unplayable files, but never loop forever when everything fails
        if self._failures < min(5, len(self.queue.tracks)) and self.queue.peek_next() is not None:
            QTimer.singleShot(700, lambda: self._start(self.queue.next(auto=False)))

    def _toast(self, message: str):
        window = self.window()
        show = getattr(window, "show_toast", None)
        if callable(show):
            show(message)

    # ------------------------------------------------------------ focus / keys

    def focus_in(self):
        self._page_focused = True
        self.search.clearFocus()
        self.setFocus()
        self._apply_focus()

    def focus_out(self):
        self._page_focused = False
        self.search.clearFocus()
        self._apply_focus()

    def mousePressEvent(self, event):
        self.search.clearFocus()
        self.setFocus()
        super().mousePressEvent(event)

    def _apply_focus(self):
        on = self._page_focused
        self.track_list.set_zone_focus(on and self.zone == LIST)

        self.search.set_kb(on and self.zone == TOOLBAR and self.tb_index == 0)
        self.add_folder_button.set_kb(on and self.zone == TOOLBAR and self.tb_index == 1)
        self.rescan_button.set_kb(on and self.zone == TOOLBAR and self.tb_index == 2)

        in_panel = on and self.zone == PANEL
        self.seek.set_kb(in_panel and self.panel_row == ROW_SEEK)
        self.volume.set_kb(in_panel and self.panel_row == ROW_VOLUME)
        for i, button in enumerate(self.buttons):
            button.set_kb(in_panel and self.panel_row == ROW_BUTTONS and self.btn_index == i)

    def _go(self, zone: str, **state):
        self.zone = zone
        for name, value in state.items():
            setattr(self, name, value)
        self._apply_focus()

    def _leave_search(self, zone: str, tb_index: int = 0):
        self.search.clearFocus()
        self.setFocus()
        self._go(zone, tb_index=tb_index)

    def handle_key(self, key: int) -> bool:
        # While typing in the search box, keys that reach us are the ones it ignored.
        if self.search.hasFocus():
            if key in (K.Key_Return, K.Key_Enter, K.Key_Down):
                self._leave_search(LIST)
            elif key in (K.Key_Escape, K.Key_Up):
                self._leave_search(TOOLBAR, 0)
            return True

        # Global shortcuts (work in every zone)
        if key in (K.Key_Space, K.Key_MediaTogglePlayPause, K.Key_MediaPlay, K.Key_MediaPause):
            self._toggle_play()
            return True
        if key in (K.Key_MediaNext, K.Key_N):
            self._next()
            return True
        if key in (K.Key_MediaPrevious, K.Key_P):
            self._previous()
            return True
        if key in (K.Key_MediaStop, K.Key_X):
            self._stop()
            return True
        if key == K.Key_S:
            self._toggle_shuffle()
            return True
        if key == K.Key_R:
            self._cycle_repeat()
            return True
        if key in (K.Key_Plus, K.Key_Equal, K.Key_VolumeUp):
            self._set_volume(self.player.volume() + VOLUME_STEP)
            return True
        if key in (K.Key_Minus, K.Key_VolumeDown):
            self._set_volume(self.player.volume() - VOLUME_STEP)
            return True
        if key in (K.Key_Slash, K.Key_F):
            self._go(TOOLBAR, tb_index=0)
            self._begin_search()
            return True

        if self.zone == LIST:
            return self._key_list(key)
        if self.zone == TOOLBAR:
            return self._key_toolbar(key)
        return self._key_panel(key)

    def _begin_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _key_list(self, key) -> bool:
        lst = self.track_list
        if key == K.Key_Down:
            lst.move(1)
        elif key == K.Key_Up:
            if lst.cursor <= 0:
                self._go(TOOLBAR, tb_index=1)
            else:
                lst.move(-1)
        elif key == K.Key_PageDown:
            lst.move(lst.rows_per_page())
        elif key == K.Key_PageUp:
            lst.move(-lst.rows_per_page())
        elif key == K.Key_Home:
            lst.set_cursor(0)
        elif key == K.Key_End:
            lst.set_cursor(len(lst.tracks) - 1)
        elif key == K.Key_Left:
            self._go(PANEL, panel_row=ROW_BUTTONS, btn_index=B_PLAY)
        elif key == K.Key_Right:
            pass
        elif key in (K.Key_Return, K.Key_Enter):
            self._play_from_list(lst.current_index())
        else:
            return False  # Esc / Backspace -> navigation bar
        return True

    def _key_toolbar(self, key) -> bool:
        if key == K.Key_Left:
            if self.tb_index == 0:
                self._go(PANEL, panel_row=ROW_BUTTONS, btn_index=B_PLAY)
            else:
                self._go(TOOLBAR, tb_index=self.tb_index - 1)
        elif key == K.Key_Right:
            self._go(TOOLBAR, tb_index=min(2, self.tb_index + 1))
        elif key == K.Key_Down:
            self._go(LIST)
        elif key in (K.Key_Return, K.Key_Enter):
            if self.tb_index == 0:
                self._begin_search()
            elif self.tb_index == 1:
                self._add_folder()
            else:
                self.scan_library()
        else:
            return False  # Up / Esc / Backspace -> navigation bar
        return True

    def _key_panel(self, key) -> bool:
        row = self.panel_row

        if key in (K.Key_Escape, K.Key_Backspace):
            self._go(LIST)
            return True

        if row == ROW_SEEK:
            if key == K.Key_Left:
                self._seek_by(-SEEK_STEP_MS)
            elif key == K.Key_Right:
                self._seek_by(SEEK_STEP_MS)
            elif key == K.Key_Down:
                self._go(PANEL, panel_row=ROW_BUTTONS)
            elif key in (K.Key_Return, K.Key_Enter):
                self._toggle_play()
            else:
                return False  # Up -> navigation bar
            return True

        if row == ROW_BUTTONS:
            if key == K.Key_Left:
                self._go(PANEL, btn_index=max(0, self.btn_index - 1))
            elif key == K.Key_Right:
                if self.btn_index >= len(self.buttons) - 1:
                    self._go(LIST)
                else:
                    self._go(PANEL, btn_index=self.btn_index + 1)
            elif key == K.Key_Up:
                self._go(PANEL, panel_row=ROW_SEEK)
            elif key == K.Key_Down:
                self._go(PANEL, panel_row=ROW_VOLUME)
            elif key in (K.Key_Return, K.Key_Enter):
                button = self.buttons[self.btn_index]
                button.activated.emit(button)
            else:
                return False
            return True

        # volume row
        if key == K.Key_Left:
            self._set_volume(self.player.volume() - VOLUME_STEP)
        elif key == K.Key_Right:
            self._set_volume(self.player.volume() + VOLUME_STEP)
        elif key == K.Key_Up:
            self._go(PANEL, panel_row=ROW_BUTTONS)
        elif key == K.Key_Down:
            pass
        else:
            return False
        return True