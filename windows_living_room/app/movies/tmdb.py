"""TMDN client: movie metadata and artwork. All network I/O goes through Qt's network stack, so nothing here blocks the UI. Responses are cached on disk; when the network is down, stale cached data is served instead of an error whenever it exists."""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlencode

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .. import config
from ..data import Item

# Overridable so tests can point at a local fake server.
API_BASE = os.environ.get("WLR_TMDB_API_BASE", "https://api.themoviedb.org/3")
IMAGE_BASE = os.environ.get("WLR_TMDB_IMAGE_BASE", "https://image.tmdb.org/t/p")

CATEGORY_PATHS = {
    "trending": "/trending/movie/week",
    "popular": "/movie/popular",
    "top_rated": "/movie/top_rated",
    "upcoming": "/movie/upcoming",
}


class TmdbError(Exception):
    NO_KEY = "no_key"
    BAD_KEY = "bad_key"
    OFFLINE = "offline"
    HTTP = "http"
    PARSE = "parse"

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass
class Movie(Item):
    """A TMDB movie. It is also an 'item' so the existing card widgets accept it."""
    id: int = 0
    genre_ids: list = field(default_factory=list)
    poster_path: str = ""
    backdrop_path: str = ""
    release_date: str = ""
    vote_count: int = 0
    runtime: int = 0
    tagline: str = ""

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "release_date": self.release_date,
            "overview": self.desc,
            "vote_average": float(self.rating) if self.rating else 0.0,
            "vote_count": self.vote_count,
            "genre_ids": list(self.genre_ids),
            "poster_path": self.poster_path,
            "backdrop_path": self.backdrop_path,
        }


def movie_from_json(d: dict) -> Movie:
    release = str(d.get("release_date") or "")
    try:
        year = int(release[:4])
    except ValueError:
        year = 0
    votes = int(d.get("vote_count") or 0)
    average = float(d.get("vote_average") or 0.0)
    genres = d.get("genres")
    genre_ids = [g["id"] for g in genres] if genres else list(d.get("genre_ids") or [])
    return Movie(
        title=str(d.get("title") or d.get("name") or "Untitled"),
        kind="movie",
        year=year,
        genre=" · ".join(g["name"] for g in genres[:3]) if genres else "",
        desc=str(d.get("overview") or ""),
        rating=f"{average:.1f}" if votes > 0 and average > 0 else "",
        id=int(d.get("id") or 0),
        genre_ids=genre_ids,
        poster_path=str(d.get("poster_path") or ""),
        backdrop_path=str(d.get("backdrop_path") or ""),
        release_date=release,
        vote_count=votes,
        runtime=int(d.get("runtime") or 0),
        tagline=str(d.get("tagline") or ""),
    )


@dataclass
class MovieDetails:
    movie: Movie
    region: str = ""
    link: str = ""
    flatrate: list = field(default_factory=list)
    rent: list = field(default_factory=list)
    buy: list = field(default_factory=list)


def _later(fn, *args) -> None:
    QTimer.singleShot(0, lambda: fn(*args))


def _safe_call(fn, *args) -> None:
    """Callbacks may outlive the widget they belong to; ignore deleted-object errors."""
    try:
        fn(*args)
    except RuntimeError:
        pass


class TmdbClient(QObject):
    genres_changed = Signal()
    FRESH_SECONDS = 6 * 3600
    IMAGE_MEMORY_LIMIT = 300

    def __init__(self, parent=None):
        super().__init__(parent)
        self._nam = QNetworkAccessManager(self)
        self._genres: dict[int, str] = {}
        self._genres_loading = False
        self._images: dict[tuple, QPixmap] = {}
        self._image_waiting: dict[tuple, list] = {}
        self._cache_dir = config.DIR / "cache" / "tmdb"
        self._image_dir = config.DIR / "cache" / "posters"

    # Configuration
    def configured(self) -> bool:
        return bool(config.tmdb_credential())

    def language(self) -> str:
        return str(config.load().get("tmdb_language") or "en-US")

    def _list_region(self) -> str:
        return str(config.load().get("tmdb_region") or "").upper()

    # Generic JSON request
    def request(self, path: str, params: dict | None, on_ok, on_error, ttl: float | None = None) -> None:
        """GET 'path', Callbacks are always invoked asynchronously on the GUI thread."""
        credential = config.tmdb_credential()
        if not credential:
            _later(on_error, TmdbError(
                TmdbError.NO_KEY, "No TMDB API key is configured."))
            return
        query = {"language": self.language(), "include_adult": "false"}
        query.update(params or {})
        key = self._cache_key(path, query)
        cached = self._read_cache(key)
        ttl = self.FRESH_SECONDS if ttl is None else ttl
        if cached is not None and time.time() - cached["ts"] < ttl:
            _later(on_ok, cached["data"])
            return
        headers = {}
        if len(credential) > 40:  # v4 read-access token (a JWT)
            headers["Authorization"] = f"Bearer {credential}"
        else:  # v3 API key
            query["api_key"] = credential
        url = QUrl(f"{API_BASE}{path}?{urlencode(query)}")
        req = QNetworkRequest(url)
        req.setTransferTimeout(15000)
        req.setRawHeader(b"Accept", b"application/json")
        for name, value in headers.items():
            req.setRawHeader(name.encode(), value.encode())
        reply = self._nam.get(req)
        reply.finished.connect(
            lambda r=reply: self._finished(r, key, cached, on_ok, on_error)
        )

    def _finished(self, reply: QNetworkReply, key, cached, on_ok, on_error) -> None:
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        net_error = reply.error()
        body = bytes(reply.readAll())
        reply.deleteLater()
        if status == 200 and net_error == QNetworkReply.NetworkError.NoError:
            try:
                data = json.loads(body.decode("utf-8"))
            except ValueError:
                _safe_call(on_error, TmdbError(TmdbError.PARSE, "TMDB sent an unreadable response."))
                return
            self._write_cache(key, data)
            _safe_call(on_ok, data)
            return
        if status in (401, 403):
            _safe_call(on_error, TmdbError(
                TmdbError.BAD_KEY, "TMDB rejected the configured API key."))
            return
        if not status:  # no HTTP response at all: DNS failure, offline, timeout...
            if cached is not None:
                _safe_call(on_ok, cached["data"])  # stale data beats an error
                return
            _safe_call(on_error, TmdbError(
                TmdbError.OFFLINE, "Could not reach TMDB. Check your internet connection."))
            return
        if cached is not None:
            _safe_call(on_ok, cached["data"])
            return
        _safe_call(on_error, TmdbError(TmdbError.HTTP, f"TMDB returned an error (HTTP {status})."))

    # Disk cache
    @staticmethod
    def _cache_key(path: str, query: dict) -> str:
        # api_key is never part of the key (and never written to disk).
        items = sorted((k, str(v)) for k, v in query.items() if k != "api_key")
        return hashlib.sha1(f"{path}?{items}".encode()).hexdigest()

    def _read_cache(self, key: str):
        try:
            return json.loads((self._cache_dir / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write_cache(self, key: str, data) -> None:
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            (self._cache_dir / f"{key}.json").write_text(
                json.dumps({"ts": time.time(), "data": data}), encoding="utf-8")
        except OSError:
            pass

    # Genres
    def load_genres(self) -> None:
        if self._genres or self._genres_loading or not self.configured():
            return
        self._genres_loading = True

        def ok(data):
            self._genres_loading = False
            self._genres = {g["id"]: g["name"] for g in data.get("genres", [])}
            self.genres_changed.emit()

        def fail(_error):
            self._genres_loading = False

        self.request("/genre/movie/list", {}, ok, fail, ttl=7 * 24 * 3600)

    def genres(self) -> dict[int, str]:
        return dict(self._genres)

    def genre_text(self, genre_ids, limit: int = 3) -> str:
        names = [self._genres[i] for i in genre_ids if i in self._genres]
        return " · ".join(names[:limit])

    # Movie list
    def _movies(self, path, params, on_ok, on_error) -> None:
        def ok(data):
            movies = [movie_from_json(r) for r in data.get("results", []) if r.get("id")]
            for movie in movies:
                movie.genre = self.genre_text(movie.genre_ids)
            on_ok(movies)

        self.request(path, params, ok, on_error)

    def category(self, name: str, on_ok, on_error) -> None:
        params = {"page": 1}
        region = self._list_region()
        if region and name != "trending":
            params["region"] = region
        self._movies(CATEGORY_PATHS[name], params, on_ok, on_error)

    def discover(self, genre_id: int, sort: str, on_ok, on_error) -> None:
        params = {"with_genres": genre_id, "sort_by": sort, "page": 1}
        if sort.startswith("vote_average"):
            params["vote_count.gte"] = 300
        elif sort.startswith("primary_release_date"):
            params["vote_count.gte"] = 10
            params["primary_release_date.lte"] = date.today().isoformat()
