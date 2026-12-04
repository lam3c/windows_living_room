
"""Shared audio and video playback engine."""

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

    def __init__(self, parent=None):
        super().__init__(parent)

        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)

        self.video_widget = QVideoWidget()
        self.player.setVideoOutput(self.video_widget)

        self.player.positionChanged.connect(
            self.position_changed.emit
        )
        self.player.durationChanged.connect(
            self.duration_changed.emit
        )
        self.player.playbackStateChanged.connect(
            self.playback_changed.emit
        )
        self.player.errorOccurred.connect(self._on_error)

    def play(self, path: str) -> bool:
        """Play a local audio or video file."""

        file_path = Path(path).expanduser()

        if not file_path.is_file():
            self.error_occurred.emit(
                f"File not found: {path}"
            )
            return False

        self.player.setSource(
            QUrl.fromLocalFile(str(file_path.resolve()))
        )
        self.source_changed.emit(str(file_path))
        self.player.play()

        return True

    def pause(self):
        self.player.pause()

    def resume(self):
        self.player.play()

    def toggle(self):
        if self.player.playbackState() == (
            QMediaPlayer.PlaybackState.PlayingState
        ):
            self.pause()
        else:
            self.resume()

    def stop(self):
        self.player.stop()

    def seek(self, position: int):
        self.player.setPosition(position)

    def set_volume(self, volume: float):
        self.audio.setVolume(
            max(0.0, min(1.0, volume))
        )

    def volume(self) -> float:
        return self.audio.volume()

    def _on_error(self, error, message):
        if message:
            self.error_occurred.emit(message)
