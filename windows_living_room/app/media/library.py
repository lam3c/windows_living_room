
"""Read-only local music library scanner and metadata reader."""

import base64
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from mutagen import File
from mutagen.flac import Picture


AUDIO_EXTENSIONS = {
    ".mp3",
    ".flac",
    ".m4a",
    ".mp4",
    ".aac",
    ".ogg",
    ".opus",
    ".wav",
    ".wma",
    ".aiff",
    ".aif",
    ".ape",
    ".wv",
}


@dataclass
class MusicTrack:
    path: str
    title: str
    artist: str
    album: str
    genre: str
    year: str
    track_number: str
    duration: float
    artwork: Optional[bytes] = None

    @property
    def duration_ms(self) -> int:
        return int(self.duration * 1000)

    @property
    def filename(self) -> str:
        return Path(self.path).name


def _first_tag(tags, *keys) -> str:
    """Return the first available tag value."""

    if not tags:
        return ""

    for key in keys:
        value = tags.get(key)

        if value is None:
            continue

        if isinstance(value, (list, tuple)):
            if not value:
                continue
            value = value[0]

        if isinstance(value, bytes):
            try:
                value = value.decode("utf-8", errors="replace")
            except Exception:
                continue

        value = str(value).strip()

        if value:
            return value

    return ""


def _read_artwork(audio) -> Optional[bytes]:
    """Extract embedded album artwork without modifying the file."""

    if audio is None:
        return None

    tags = audio.tags

    if not tags:
        return None

    # MP3 / ID3 artwork.
    try:
        pictures = tags.getall("APIC")
        if pictures:
            return pictures[0].data
    except (AttributeError, TypeError):
        pass

    # MP4 / M4A artwork.
    try:
        pictures = tags.get("covr")
        if pictures:
            return bytes(pictures[0])
    except (AttributeError, TypeError, ValueError):
        pass

    # FLAC artwork.
    try:
        pictures = getattr(audio, "pictures", [])
        if pictures:
            return pictures[0].data
    except (AttributeError, TypeError):
        pass

    # Vorbis comments / OGG embedded artwork.
    try:
        encoded_pictures = tags.get("metadata_block_picture", [])

        if encoded_pictures:
            raw = base64.b64decode(encoded_pictures[0])
            picture = Picture(raw)
            return picture.data
    except Exception:
        pass

    # Some formats store artwork under the COVERART tag.
    try:
        cover = tags.get("coverart", [])

        if cover:
            return base64.b64decode(cover[0])
    except Exception:
        pass

    return None


def read_track(file_path: str) -> Optional[MusicTrack]:
    """Read one audio file and return its metadata."""

    path = Path(file_path).expanduser()

    if not path.is_file():
        return None

    if path.suffix.lower() not in AUDIO_EXTENSIONS:
        return None

    try:
        audio = File(str(path), easy=True)

        if audio is None:
            return None

        tags = audio.tags or {}

        title = _first_tag(tags, "title") or path.stem
        artist = _first_tag(tags, "artist", "albumartist", "performer")
        album = _first_tag(tags, "album")
        genre = _first_tag(tags, "genre")
        year = _first_tag(tags, "date", "year")
        track_number = _first_tag(tags, "tracknumber", "track")

        # Keep only the year when the tag contains a full date.
        if len(year) >= 4:
            year = year[:4]

        duration = 0.0

        if audio.info:
            duration = float(
                getattr(audio.info, "length", 0.0) or 0.0
            )

        return MusicTrack(
            path=str(path.resolve()),
            title=title,
            artist=artist or "Unknown Artist",
            album=album or "Unknown Album",
            genre=genre or "Unknown Genre",
            year=year,
            track_number=track_number,
            duration=duration,
            artwork=_read_artwork(audio),
        )

    except Exception:
        return None


def scan_music(folders) -> list[MusicTrack]:
    """Recursively scan music folders and return readable tracks."""

    tracks = []
    seen = set()

    for folder in folders:
        root = Path(folder).expanduser()

        if not root.is_dir():
            continue

        for current_root, _, filenames in os.walk(root):
            for filename in filenames:
                path = Path(current_root) / filename

                if path.suffix.lower() not in AUDIO_EXTENSIONS:
                    continue

                try:
                    resolved = str(path.resolve()).lower()

                    if resolved in seen:
                        continue

                    seen.add(resolved)

                    track = read_track(str(path))

                    if track is not None:
                        tracks.append(track)

                except (OSError, PermissionError):
                    continue

    tracks.sort(
        key=lambda track: (
            track.artist.casefold(),
            track.album.casefold(),
            track.title.casefold(),
        )
    )

    return tracks
