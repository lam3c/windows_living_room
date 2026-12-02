"""Where a movie can actually be watched.

TMDB only provides metadata - it never provides streams. Availability comes from:
  * a local video file in one of the user's movie folders (played in-app),
  * TMDB's watch-provider data (JustWatch), turned into "open in <service>" links
    for well-known legitimate services,
  * TMDB's own "where to watch" page as the always-available fallback.
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote_plus

from PySide6.QtCore import QLocale, QObject, Signal

from .. import config
from ..tasks import run_async
from .tmdb import Movie

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".webm", ".mpg", ".mpeg", ".ts"}

# provider-name fragment -> (label, search URL with {q}). Legitimate services only.
PROVIDER_SITES = [
    ("netflix", "Netflix", "https://www.netflix.com/search?q={q}"),
    ("amazon prime", "Prime Video", "https://www.primevideo.com/search/?phrase={q}"),
    ("amazon video", "Prime Video", "https://www.primevideo.com/search/?phrase={q}"),
    ("disney", "Disney+", "https://www.disneyplus.com/search?q={q}"),
    ("apple tv", "Apple TV", "https://tv.apple.com/search?term={q}"),
    ("showmax", "Showmax", "https://www.showmax.com/eng/search?q={q}"),
    ("max", "Max", "https://www.max.com/search?q={q}"),
    ("hulu", "Hulu", "https://www.hulu.com/search?q={q}"),
    ("paramount", "Paramount+", "https://www.paramountplus.com/search/?q={q}"),
    ("peacock", "Peacock", "https://www.peacocktv.com/search?q={q}"),
    ("google play", "Google Play Movies", "https://play.google.com/store/search?q={q}&c=movies"),
    ("youtube", "YouTube", "https://www.youtube.com/results?search_query={q}+movie"),
]


def resolve_region() -> str:
    """Country used for streaming availability: config, else Windows locale, else US."""
    configured = str(config.load().get("tmdb_region") or "").strip().upper()
    if len(configured) == 2:
        return configured
    parts = QLocale.system().name().split("_")
    if len(parts) > 1 and len(parts[-1]) == 2 and parts[-1].isalpha():
        return parts[-1].upper()
    return "US"


def where_to_watch_url(movie: Movie, region: str, link: str = "") -> str:
    if link.startswith("https://"):
        return link
    if movie.id:
        return f"https://www.themoviedb.org/movie/{movie.id}/watch?locale={region}" #movie metadata database.
    return f"https://www.justwatch.com/us/search?q={quote_plus(movie.title)}"


def provider_actions(details, limit: int = 2) -> list[tuple[str, str]]:
    """[(button label, url)] for known services that carry the movie in this region."""
    title = quote_plus(details.movie.title)
    seen: set[str] = set()
    actions: list[tuple[str, str]] = []
    # Included-with-subscription first, then rent / buy.
    for kind, names in (("flatrate", details.flatrate), ("rent", details.rent), ("buy", details.buy)):
        for name in names:
            lowered = name.lower()
            for fragment, label, url in PROVIDER_SITES:
                if fragment in lowered and label not in seen:
                    seen.add(label)
                    actions.append((label, url.format(q=title)))
                    break
            if len(actions) >= limit:
                return actions
    return actions


def describe_providers(details) -> str:
    parts = []
    if details.flatrate:
        parts.append("Streaming on " + ", ".join(details.flatrate[:4]))
    if details.rent:
        parts.append("Rent on " + ", ".join(details.rent[:3]))
    elif details.buy:
        parts.append("Buy on " + ", ".join(details.buy[:3]))
    return "  ·  ".join(parts)


# ----------------------------------------------------------------------
# Local files - located in pc or external attached media

_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_NOISE = re.compile(
    r"\b(1080p|720p|480p|2160p|4k|uhd|bluray|blu-ray|brrip|bdrip|webrip|web-dl|webdl|hdrip|"
    r"dvdrip|x264|x265|h264|h265|hevc|aac|ac3|dts|hdr|remux|extended|unrated|proper|repack)\b",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def parse_filename(stem: str) -> tuple[str, int | None]:
    """'Dune.Part.Two.2024.1080p' -> ('duneparttwo', 2024)."""
    matches = list(_YEAR.finditer(stem))
    year = None
    title_part = stem
    if matches:
        last = matches[-1]
        if last.start() > 0:                 # "2012.1080p" is a title, not a year
            year = int(last.group(1))
            title_part = stem[:last.start()]
    title_part = re.sub(r"[._]+", " ", title_part)
    title_part = _NOISE.sub(" ", title_part)
    title_part = re.sub(r"[\[\(\{\]\)\}]", " ", title_part)
    return normalize(title_part), year


def scan_videos(folders: list[str], ctx=None) -> list[tuple[str, int | None, str]]:
    found = []
    for folder in folders:
        for root, _dirs, files in os.walk(folder):
            if ctx is not None and ctx.cancelled:
                return found
            for name in files:
                stem, ext = os.path.splitext(name)
                if ext.lower() in VIDEO_EXTENSIONS:
                    title, year = parse_filename(stem)
                    if title:
                        found.append((title, year, os.path.join(root, name)))
    return found


class LocalMovieIndex(QObject):
    """Index of video files in the user's movie folders (built in the background)."""

    changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._index: dict[str, list[tuple[int | None, str]]] = {}
        self._count = 0
        self._task = None

    def folders(self) -> list[str]:
        return [f for f in config.load().get("movie_folders", []) if isinstance(f, str)]

    def count(self) -> int:
        return self._count

    def rebuild(self) -> None:
        folders = self.folders()
        if self._task is not None:
            self._task.cancel()
        if not folders:
            self._index, self._count = {}, 0
            self.changed.emit(0)
            return

        def done(videos):
            index: dict[str, list] = {}
            for title, year, path in videos:
                index.setdefault(title, []).append((year, path))
            self._index, self._count = index, len(videos)
            self._task = None
            self.changed.emit(self._count)

        def failed(message):
            print(f"Movie folder scan failed: {message}")
            self._task = None

        self._task = run_async(lambda ctx: scan_videos(folders, ctx), done, failed)

    def add_folder(self, path: str) -> None:
        folders = self.folders()
        if path not in folders:
            folders.append(path)
            config.update(movie_folders=folders)
        self.rebuild()

    def find(self, movie: Movie) -> str | None:
        for year, path in self._index.get(normalize(movie.title), []):
            if year is None or not movie.year or abs(year - movie.year) <= 1:
                if os.path.isfile(path):
                    return path
        return None