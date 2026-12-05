"""Read-only local music library scanner: tags, embedded cover art and folder-cover fallback."""

import base64
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from mutagen import File
from mutagen.flac import Picture


AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".m4a", ".mp4", ".aac", ".ogg", ".opus",
    ".wav", ".wma", ".aiff", ".aif", ".ape", ".wv",
}

# Used when a song has no embedded picture: cover.jpg, folder.png ... next to the file.
COVER_STEMS = ("cover", "folder", "front", "albumart", "album", "artwork", "thumb")
COVER_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MAX_COVER_BYTES = 8 * 1024 * 1024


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
    art_key: str = ""  # identical covers share one key (and one bytes object)

    @property
    def duration_ms(self) -> int:
        return int(self.duration * 1000)

    @property
    def filename(self) -> str:
        return Path(self.path).name

    @property
    def track_no(self) -> int:
        match = re.match(r"\s*(\d+)", self.track_number or "")
        return int(match.group(1)) if match else 0

    @property
    def has_artist(self) -> bool:
        return bool(self.artist) and self.artist != "Unknown Artist"

    @property
    def has_album(self) -> bool:
        return bool(self.album) and self.album != "Unknown Album"


# --------------------------------------------------------------------------- tags

def _first_tag(tags, *keys) -> str:
    """Return the first non-empty tag value among 'keys'."""
    if not tags:
        return ""

    for key in keys:
        try:
            value = tags.get(key)
        except Exception:
            continue

        if value is None:
            continue

        if isinstance(value, (list, tuple)):
            if not value:
                continue
            value = value[0]

        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="replace")

        value = str(value).strip().strip("\x00")

        if value:
            return value

    return ""


# ----------------------------------------------------------------------- artwork

def _best_picture(pictures) -> Optional[bytes]:
    """Prefer the 'front cover' picture (type 3), else the first one."""
    best = None
    for pic in pictures:
        data = getattr(pic, "data", None)
        if not data:
            continue
        if getattr(pic, "type", 3) == 3:
            return bytes(data)
        if best is None:
            best = bytes(data)
    return best


def _asf_picture(value) -> Optional[bytes]:
    """WMA 'WM/Picture': type(1) size(4) mime\\0\\0 description\\0\\0 data."""
    raw = bytes(getattr(value, "value", value))
    if len(raw) < 6:
        return None
    pos = 5
    for _ in range(2):  # skip two UTF-16 null-terminated strings
        while pos + 1 < len(raw) and raw[pos:pos + 2] != b"\x00\x00":
            pos += 2
        pos += 2
    return raw[pos:] or None


def _read_embedded_art(path: Path, easy_audio) -> Optional[bytes]:
    """Extract embedded artwork without modifying the file.

    Files are re-opened WITHOUT easy mode: EasyID3/EasyMP4 hide the APIC/covr frames,
    which is why covers of MP3 and M4A files were never found before.
    """
    pictures = getattr(easy_audio, "pictures", None)  # FLAC
    if pictures:
        data = _best_picture(pictures)
        if data:
            return data

    try:
        audio = File(str(path))
    except Exception:
        return None

    tags = getattr(audio, "tags", None)
    if audio is None or tags is None:
        return None

    pictures = getattr(audio, "pictures", None)
    if pictures:
        data = _best_picture(pictures)
        if data:
            return data

    # MP3 / WAV / AIFF (ID3)
    try:
        apics = tags.getall("APIC")
        if apics:
            data = _best_picture(apics)
            if data:
                return data
    except Exception:
        pass

    # M4A / MP4
    try:
        covr = tags.get("covr")
        if covr:
            return bytes(covr[0])
    except Exception:
        pass

    # OGG / Opus / Vorbis comments
    try:
        encoded = tags.get("metadata_block_picture")
        if encoded:
            return Picture(base64.b64decode(encoded[0])).data
    except Exception:
        pass

    try:
        cover = tags.get("coverart")
        if cover:
            return base64.b64decode(cover[0])
    except Exception:
        pass

    # WMA
    try:
        pics = tags.get("WM/Picture")
        if pics:
            data = _asf_picture(pics[0])
            if data:
                return data
    except Exception:
        pass

    # APEv2 (.ape / .wv)
    try:
        for key in ("Cover Art (Front)", "Cover Art (Back)"):
            if key in tags:
                blob = bytes(tags[key].value)
                head, sep, rest = blob.partition(b"\x00")
                if sep and rest:
                    return rest
    except Exception:
        pass

    return None


def _folder_art(folder: Path, cache: dict) -> Optional[bytes]:
    key = str(folder)
    if key in cache:
        return cache[key]

    found = None
    try:
        files = {p.name.lower(): p for p in folder.iterdir() if p.is_file()}
        for stem in COVER_STEMS:
            for ext in COVER_EXTS:
                candidate = files.get(stem + ext)
                if candidate and candidate.stat().st_size <= MAX_COVER_BYTES:
                    found = candidate.read_bytes()
                    break
            if found:
                break
    except OSError:
        found = None

    cache[key] = found
    return found


def _intern_art(data: bytes, pool: dict) -> tuple[bytes, str]:
    """Share identical cover bytes between tracks (an album is stored once)."""
    key = hashlib.md5(data).hexdigest()
    return pool.setdefault(key, data), key


# ------------------------------------------------------------------------ reading

def read_track(
    file_path: str,
    art_pool: Optional[dict] = None,
    folder_cache: Optional[dict] = None,
) -> Optional[MusicTrack]:
    """Read one audio file and return its metadata (None if unreadable)."""
    path = Path(file_path).expanduser()

    if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
        return None

    art_pool = {} if art_pool is None else art_pool
    folder_cache = {} if folder_cache is None else folder_cache

    try:
        audio = File(str(path), easy=True)
        if audio is None:
            return None

        tags = audio.tags or {}

        title = _first_tag(tags, "title", "Title", "TIT2")
        artist = _first_tag(
            tags, "artist", "albumartist", "performer", "Artist", "Author", "WM/AlbumArtist"
        )
        album = _first_tag(tags, "album", "Album", "WM/AlbumTitle")
        genre = _first_tag(tags, "genre", "Genre", "WM/Genre")
        year = _first_tag(tags, "date", "year", "originaldate", "Year", "WM/Year")
        track_number = _first_tag(tags, "tracknumber", "track", "Track", "WM/TrackNumber")

        if len(year) >= 4:
            year = year[:4]

        duration = 0.0
        if audio.info:
            duration = float(getattr(audio.info, "length", 0.0) or 0.0)

        art = _read_embedded_art(path, audio) or _folder_art(path.parent, folder_cache)
        art_key = ""
        if art:
            art, art_key = _intern_art(art, art_pool)

        return MusicTrack(
            path=str(path.resolve()),
            title=title or path.stem,
            artist=artist or "Unknown Artist",
            album=album or "Unknown Album",
            genre=genre or "Unknown Genre",
            year=year,
            track_number=track_number,
            duration=duration,
            artwork=art,
            art_key=art_key,
        )

    except Exception:
        return None


def scan_music(
    folders,
    progress: Optional[Callable[[int], None]] = None,
) -> list[MusicTrack]:
    """Recursively scan music folders and return readable tracks, sorted for browsing."""
    tracks: list[MusicTrack] = []
    seen: set[str] = set()
    art_pool: dict = {}
    folder_cache: dict = {}

    for folder in folders:
        root = Path(folder).expanduser()

        if not root.is_dir():
            continue

        for current_root, dirnames, filenames in os.walk(root):
            dirnames.sort()

            for filename in sorted(filenames):
                path = Path(current_root) / filename

                if path.suffix.lower() not in AUDIO_EXTENSIONS:
                    continue

                try:
                    resolved = os.path.normcase(os.path.realpath(path))

                    if resolved in seen:
                        continue

                    seen.add(resolved)

                    track = read_track(str(path), art_pool, folder_cache)

                    if track is not None:
                        tracks.append(track)

                        if progress and len(tracks) % 20 == 0:
                            progress(len(tracks))

                except (OSError, PermissionError):
                    continue

    tracks.sort(
        key=lambda t: (
            t.artist.casefold(),
            t.album.casefold(),
            t.track_no,
            t.title.casefold(),
        )
    )

    return tracks