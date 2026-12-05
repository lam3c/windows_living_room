"""Shared audio/video playback engine and the music play queue."""

import random
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget


class MediaPlayer(QObject):
    """One playback engine for local music and movies."""

    position_changed = Signal(int)
    duration_changed = Signal(int)
    playback_changed = Signal(object)
    source_changed = Signal(str)
    error_occurred = Signal(str)
    ended = Signal()  # the current file played to its end

    def __init__(self, parent=None):
        super().__init__(parent)

        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)

        self.video_widget = QVideoWidget()
        self.player.setVideoOutput(self.video_widget)

        self.player.positionChanged.connect(self.position_changed.emit)
        self.player.durationChanged.connect(self.duration_changed.emit)
        self.player.playbackStateChanged.connect(self.playback_changed.emit)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)

    # Playback

    def play(self, path: str) -> bool:
        """Play a local audio or video file."""
        file_path = Path(path).expanduser()

        if not file_path.is_file():
            self.error_occurred.emit(f"File not found: {path}")
            return False

        self.player.setSource(QUrl.fromLocalFile(str(file_path.resolve())))
        self.source_changed.emit(str(file_path))
        self.player.play()
        return True

    def pause(self):
        self.player.pause()

    def resume(self):
        self.player.play()

    def toggle(self):
        if self.is_playing():
            self.pause()
        else:
            self.resume()

    def stop(self):
        self.player.stop()

    def seek(self, position: int):
        self.player.setPosition(max(0, int(position)))

    # State

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def position(self) -> int:
        return self.player.position()

    def duration(self) -> int:
        return self.player.duration()

    def set_volume(self, volume: float):
        self.audio.setVolume(max(0.0, min(1.0, volume)))

    def volume(self) -> float:
        return self.audio.volume()

    # Internals

    def _on_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.ended.emit()

    def _on_error(self, error, message):
        if message:
            self.error_occurred.emit(message)


class PlayQueue:
    """Ordered queue with shuffle and repeat. Pure Python (no Qt), so it is easy to test.

    The queue is a snapshot of the tracks that were on screen when playback started.
    'order' is the play order (a permutation of track indexes); 'pos' points into it.
    """

    REPEAT_MODES = ("off", "all", "one")

    def __init__(self):
        self.tracks: list = []
        self.order: list[int] = []
        self.pos = -1
        self.shuffle = False
        self.repeat = "off"

    # Building

    def set_tracks(self, tracks, start: int = 0) -> None:
        self.tracks = list(tracks)
        self._rebuild(start)

    def _rebuild(self, current: int) -> None:
        n = len(self.tracks)
        self.order = list(range(n))

        if self.shuffle and n > 1:
            if 0 <= current < n:
                rest = [i for i in range(n) if i != current]
                random.shuffle(rest)
                self.order = [current] + rest
                self.pos = 0
            else:
                random.shuffle(self.order)
                self.pos = -1
        else:
            self.pos = current if 0 <= current < n else -1

    def set_shuffle(self, on: bool) -> None:
        current = self.current_index()
        self.shuffle = bool(on)
        if self.tracks:
            self._rebuild(current)

    def cycle_repeat(self) -> str:
        modes = self.REPEAT_MODES
        self.repeat = modes[(modes.index(self.repeat) + 1) % len(modes)]
        return self.repeat

    # Reading

    def current_index(self) -> int:
        if 0 <= self.pos < len(self.order):
            return self.order[self.pos]
        return -1

    @property
    def current(self):
        index = self.current_index()
        return self.tracks[index] if index >= 0 else None

    def peek_next(self):
        """The track that would follow the current one (None if the queue would end)."""
        if not self.tracks or self.pos < 0:
            return None
        if self.repeat == "one":
            return self.current
        if self.pos + 1 < len(self.order):
            return self.tracks[self.order[self.pos + 1]]
        if self.repeat == "all":
            return self.tracks[self.order[0]]
        return None

    # Moving

    def jump_to(self, index: int) -> None:
        if index in self.order:
            self.pos = self.order.index(index)

    def next(self, auto: bool = False):
        """Advance. auto=True when a track ended by itself.

        A manual 'next' at the end wraps around; an automatic one only wraps when repeat is 'all'.
        """
        if not self.tracks:
            return None

        if auto and self.repeat == "one":
            return self.current

        if self.pos + 1 < len(self.order):
            self.pos += 1
            return self.current

        if auto and self.repeat != "all":
            return None

        # wrap around (reshuffle so a new lap is not identical)
        last = self.current_index()
        if self.shuffle and len(self.tracks) > 1:
            self.order = list(range(len(self.tracks)))
            random.shuffle(self.order)
            if self.order[0] == last:
                self.order[0], self.order[-1] = self.order[-1], self.order[0]
        self.pos = 0
        return self.current

    def previous(self):
        if not self.tracks:
            return None

        if self.pos > 0:
            self.pos -= 1
        elif self.repeat == "all":
            self.pos = len(self.order) - 1
        else:
            self.pos = 0

        return self.current