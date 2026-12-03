
"""TMDB client: movie metadata, discovery, search and artwork.

All network requests use Qt's asynchronous network stack.
Movie data and artwork are cached locally.
Supports TMDB v3 API keys and v4 read-access tokens.
"""

from __future__ import annotations

import hashlib
import json
import os
import time

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)

from .. import config
from ..data import Item


API_BASE = os.environ.get(
    "WLR_TMDB_API_BASE",
    "https://api.themoviedb.org/3",
)

IMAGE_BASE = os.environ.get(
    "WLR_TMDB_IMAGE_BASE",
    "https://image.tmdb.org/t/p",
)

CATEGORY_PATHS = {
    "trending": "/trending/movie/week",
    "popular": "/movie/popular",
    "top_rated": "/movie/top_rated",
    "upcoming": "/movie/upcoming",
    "now_playing": "/movie/now_playing",
}

IMAGE_SIZES = {
    "poster": "w500",
    "backdrop": "w1280",
    "thumbnail": "w342",
}


# ---------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------

class TmdbError(Exception):
    NO_KEY = "no_key"
    BAD_KEY = "bad_key"
    OFFLINE = "offline"
    HTTP = "http"
    PARSE = "parse"
    NOT_FOUND = "not_found"

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


# ---------------------------------------------------------------------
# Movie models
# ---------------------------------------------------------------------

@dataclass
class Movie(Item):
    """Movie metadata compatible with the existing card widgets."""

    id: int = 0
    genre_ids: list[int] = field(default_factory=list)

    poster_path: str = ""
    backdrop_path: str = ""

    release_date: str = ""
    vote_count: int = 0
    runtime: int = 0

    tagline: str = ""
    original_title: str = ""
    original_language: str = ""

    popularity: float = 0.0
    adult: bool = False
    status: str = ""

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "release_date": self.release_date,
            "overview": self.desc,
            "vote_average": float(self.rating or 0),
            "vote_count": self.vote_count,
            "genre_ids": list(self.genre_ids),
            "poster_path": self.poster_path,
            "backdrop_path": self.backdrop_path,
            "original_title": self.original_title,
            "original_language": self.original_language,
            "popularity": self.popularity,
        }


@dataclass
class MovieDetails:
    """Extended movie information returned by the details endpoint."""

    movie: Movie

    region: str = ""
    link: str = ""

    flatrate: list[dict] = field(default_factory=list)
    rent: list[dict] = field(default_factory=list)
    buy: list[dict] = field(default_factory=list)

    production_companies: list[dict] = field(default_factory=list)
    production_countries: list[dict] = field(default_factory=list)

    spoken_languages: list[dict] = field(default_factory=list)
    genres: list[dict] = field(default_factory=list)

    credits: dict = field(default_factory=dict)
    videos: list[dict] = field(default_factory=list)
    similar: list[Movie] = field(default_factory=list)


# ---------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------

def _integer(value, default=0) -> int:
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _number(value, default=0.0) -> float:
    try:
        return float(value or default)
    except (TypeError, ValueError):
        return default


def movie_from_json(data: dict) -> Movie:
    """Convert a TMDB movie response into the application's Movie model."""

    release = str(data.get("release_date") or "")

    try:
        year = int(release[:4])
    except (ValueError, TypeError):
        year = 0

    genres = data.get("genres") or []
    genre_ids = data.get("genre_ids") or []

    if genres:
        genre_ids = [
            _integer(g.get("id"))
            for g in genres
            if isinstance(g, dict) and g.get("id") is not None
        ]

    genre_names = [
        str(g.get("name"))
        for g in genres[:3]
        if isinstance(g, dict) and g.get("name")
    ]

    votes = _integer(data.get("vote_count"))
    average = _number(data.get("vote_average"))

    return Movie(
        title=str(
            data.get("title")
            or data.get("name")
            or "Untitled"
        ),

        kind="movie",
        year=year,

        genre=" · ".join(genre_names),

        desc=str(data.get("overview") or ""),

        rating=(
            f"{average:.1f}"
            if votes > 0 and average > 0
            else ""
        ),

        id=_integer(data.get("id")),

        genre_ids=[
            _integer(value)
            for value in genre_ids
        ],

        poster_path=str(data.get("poster_path") or ""),
        backdrop_path=str(data.get("backdrop_path") or ""),

        release_date=release,
        vote_count=votes,
        runtime=_integer(data.get("runtime")),

        tagline=str(data.get("tagline") or ""),

        original_title=str(
            data.get("original_title")
            or data.get("original_name")
            or ""
        ),

        original_language=str(
            data.get("original_language") or ""
        ),

        popularity=_number(data.get("popularity")),
        adult=bool(data.get("adult", False)),
        status=str(data.get("status") or ""),
    )


def _later(callback, *args):
    """Schedule a callback on the Qt event loop."""
    QTimer.singleShot(0, lambda: callback(*args))


def _safe_call(callback, *args):
    """Ignore callbacks targeting widgets that have already been deleted."""
    try:
        callback(*args)
    except RuntimeError:
        pass


# ---------------------------------------------------------------------
# TMDB client
# ---------------------------------------------------------------------

class TmdbClient(QObject):

    genres_changed = Signal()

    FRESH_SECONDS = 6 * 60 * 60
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

    # -----------------------------------------------------------------
    # Configuration
    # -----------------------------------------------------------------

    def configured(self) -> bool:
        return bool(config.tmdb_credential())

    def language(self) -> str:
        return str(
            config.load().get("tmdb_language") or "en-US"
        )

    def _list_region(self) -> str:
        return str(
            config.load().get("tmdb_region") or ""
        ).upper()

    # -----------------------------------------------------------------
    # Generic API requests
    # -----------------------------------------------------------------

    def request(
        self,
        path: str,
        params: dict | None,
        on_ok,
        on_error,
        ttl: float | None = None,
    ) -> None:

        credential = config.tmdb_credential()

        if not credential:
            _later(
                on_error,
                TmdbError(
                    TmdbError.NO_KEY,
                    "No TMDB API key is configured.",
                ),
            )
            return

        query = {
            "language": self.language(),
            "include_adult": "false",
        }

        query.update(params or {})

        cache_key = self._cache_key(path, query)
        cached = self._read_cache(cache_key)

        if ttl is None:
            ttl = self.FRESH_SECONDS

        if (
            cached is not None
            and time.time() - cached["ts"] < ttl
        ):
            _later(on_ok, cached["data"])
            return

        headers = {}

        if len(credential) > 40:
            headers["Authorization"] = f"Bearer {credential}"
        else:
            query["api_key"] = credential

        url = QUrl(
            f"{API_BASE}{path}?{urlencode(query)}"
        )

        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)
        request.setRawHeader(b"Accept", b"application/json")

        for name, value in headers.items():
            request.setRawHeader(
                name.encode(),
                value.encode(),
            )

        reply = self._nam.get(request)

        reply.finished.connect(
            lambda r=reply, k=cache_key, c=cached:
            self._finished(r, k, c, on_ok, on_error)
        )

    def _finished(
        self,
        reply: QNetworkReply,
        cache_key,
        cached,
        on_ok,
        on_error,
    ) -> None:

        status = reply.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )

        network_error = reply.error()
        body = bytes(reply.readAll())

        reply.deleteLater()

        if (
            status == 200
            and network_error == QNetworkReply.NetworkError.NoError
        ):
            try:
                data = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                _safe_call(
                    on_error,
                    TmdbError(
                        TmdbError.PARSE,
                        "TMDB returned an unreadable response.",
                    ),
                )
                return

            self._write_cache(cache_key, data)
            _safe_call(on_ok, data)
            return

        if status in (401, 403):
            _safe_call(
                on_error,
                TmdbError(
                    TmdbError.BAD_KEY,
                    "TMDB rejected the configured API key.",
                ),
            )
            return

        if status == 404:
            _safe_call(
                on_error,
                TmdbError(
                    TmdbError.NOT_FOUND,
                    "The requested TMDB resource was not found.",
                ),
            )
            return

        if not status:
            if cached is not None:
                _safe_call(on_ok, cached["data"])
                return

            _safe_call(
                on_error,
                TmdbError(
                    TmdbError.OFFLINE,
                    "Could not reach TMDB. Check your internet connection.",
                ),
            )
            return

        if cached is not None:
            _safe_call(on_ok, cached["data"])
            return

        _safe_call(
            on_error,
            TmdbError(
                TmdbError.HTTP,
                f"TMDB returned an error (HTTP {status}).",
            ),
        )

    # -----------------------------------------------------------------
    # JSON disk cache
    # -----------------------------------------------------------------

    @staticmethod
    def _cache_key(path: str, query: dict) -> str:
        safe_items = sorted(
            (key, str(value))
            for key, value in query.items()
            if key != "api_key"
        )

        raw = f"{path}?{safe_items}"

        return hashlib.sha1(
            raw.encode("utf-8")
        ).hexdigest()

    def _read_cache(self, key: str):
        try:
            data = json.loads(
                (self._cache_dir / f"{key}.json").read_text(
                    encoding="utf-8"
                )
            )

            if not isinstance(data, dict):
                return None

            if "data" not in data or "ts" not in data:
                return None

            return data

        except (OSError, ValueError, TypeError):
            return None

    def _write_cache(self, key: str, data) -> None:
        try:
            self._cache_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            path = self._cache_dir / f"{key}.json"

            path.write_text(
                json.dumps({
                    "ts": time.time(),
                    "data": data,
                }),
                encoding="utf-8",
            )

        except OSError:
            pass

    # -----------------------------------------------------------------
    # Genres
    # -----------------------------------------------------------------

    def load_genres(self) -> None:

        if (
            self._genres
            or self._genres_loading
            or not self.configured()
        ):
            return

        self._genres_loading = True

        def success(data):
            self._genres_loading = False

            self._genres = {
                _integer(genre["id"]): str(genre["name"])
                for genre in data.get("genres", [])
                if isinstance(genre, dict)
                and genre.get("id") is not None
                and genre.get("name")
            }

            self.genres_changed.emit()

        def failure(_error):
            self._genres_loading = False

        self.request(
            "/genre/movie/list",
            {},
            success,
            failure,
            ttl=7 * 24 * 3600,
        )

    def genres(self) -> dict[int, str]:
        return dict(self._genres)

    def genre_text(self, genre_ids, limit: int = 3) -> str:

        names = [
            self._genres[value]
            for value in genre_ids
            if value in self._genres
        ]

        return " · ".join(names[:limit])

    # -----------------------------------------------------------------
    # Movie lists
    # -----------------------------------------------------------------

    def _movies(
        self,
        path,
        params,
        on_ok,
        on_error,
    ) -> None:

        def success(data):
            movies = []

            for result in data.get("results", []):
                if not isinstance(result, dict):
                    continue

                if not result.get("id"):
                    continue

                movie = movie_from_json(result)

                if not movie.genre:
                    movie.genre = self.genre_text(
                        movie.genre_ids
                    )

                movies.append(movie)

            _safe_call(on_ok, movies)

        self.request(
            path,
            params,
            success,
            on_error,
        )

    def category(
        self,
        name: str,
        on_ok,
        on_error,
    ) -> None:

        if name not in CATEGORY_PATHS:
            _later(
                on_error,
                TmdbError(
                    TmdbError.HTTP,
                    f"Unknown movie category: {name}",
                ),
            )
            return

        params = {"page": 1}

        region = self._list_region()

        if region and name not in ("trending",):
            params["region"] = region

        self._movies(
            CATEGORY_PATHS[name],
            params,
            on_ok,
            on_error,
        )

    def discover(
        self,
        genre_id: int,
        sort: str,
        on_ok,
        on_error,
    ) -> None:

        params = {
            "with_genres": genre_id,
            "sort_by": sort,
            "page": 1,
        }

        if sort.startswith("vote_average"):
            params["vote_count.gte"] = 300

        elif sort.startswith("primary_release_date"):
            params["vote_count.gte"] = 10
            params["primary_release_date.lte"] = (
                date.today().isoformat()
            )

        region = self._list_region()

        if region:
            params["region"] = region

        self._movies(
            "/discover/movie",
            params,
            on_ok,
            on_error,
        )

    # -----------------------------------------------------------------
    # Search
    # -----------------------------------------------------------------

    def search_movies(
        self,
        query: str,
        on_ok,
        on_error,
        page: int = 1,
    ) -> None:

        query = str(query or "").strip()

        if not query:
            _later(on_ok, [])
            return

        self._movies(
            "/search/movie",
            {
                "query": query,
                "page": max(1, int(page)),
                "include_adult": "false",
            },
            on_ok,
            on_error,
        )

    # -----------------------------------------------------------------
    # Movie details
    # -----------------------------------------------------------------

    def movie_details(
        self,
        movie_id: int,
        on_ok,
        on_error,
    ) -> None:

        movie_id = _integer(movie_id)

        if movie_id <= 0:
            _later(
                on_error,
                TmdbError(
                    TmdbError.NOT_FOUND,
                    "Invalid movie ID.",
                ),
            )
            return

        def success(data):

            movie = movie_from_json(data)

            providers = (
                data.get("watch/providers", {})
                .get("results", {})
            )

            region = self._list_region()

            provider_data = providers.get(region, {})

            details = MovieDetails(
                movie=movie,
                region=region,
                link=str(provider_data.get("link") or ""),
                flatrate=provider_data.get("flatrate") or [],
                rent=provider_data.get("rent") or [],
                buy=provider_data.get("buy") or [],
                production_companies=(
                    data.get("production_companies") or []
                ),
                production_countries=(
                    data.get("production_countries") or []
                ),
                spoken_languages=(
                    data.get("spoken_languages") or []
                ),
                genres=data.get("genres") or [],
                credits=data.get("credits") or {},
                videos=(
                    data.get("videos", {}).get("results", [])
                ),
            )

            _safe_call(on_ok, details)

        self.request(
            f"/movie/{movie_id}",
            {
                "append_to_response": (
                    "watch/providers,credits,videos"
                ),
            },
            success,
            on_error,
        )

    # -----------------------------------------------------------------
    # Similar movies
    # -----------------------------------------------------------------

    def recommendations(
        self,
        movie_id: int,
        on_ok,
        on_error,
    ) -> None:

        movie_id = _integer(movie_id)

        if movie_id <= 0:
            _later(on_ok, [])
            return

        self._movies(
            f"/movie/{movie_id}/recommendations",
            {"page": 1},
            on_ok,
            on_error,
        )

    def similar(
        self,
        movie_id: int,
        on_ok,
        on_error,
    ) -> None:

        movie_id = _integer(movie_id)

        if movie_id <= 0:
            _later(on_ok, [])
            return

        self._movies(
            f"/movie/{movie_id}/similar",
            {"page": 1},
            on_ok,
            on_error,
        )

    # -----------------------------------------------------------------
    # Artwork loading
    # -----------------------------------------------------------------

    def image(
        self,
        path: str,
        size: str,
        callback,
    ) -> None:
        """Load a TMDB poster or backdrop asynchronously."""

        if not path:
            _later(callback, QPixmap())
            return

        if not path.startswith("/"):
            path = "/" + path

        key = (path, size)

        if key in self._images:
            _later(callback, self._images[key])
            return

        if key in self._image_waiting:
            self._image_waiting[key].append(callback)
            return

        self._image_waiting[key] = [callback]

        filename = hashlib.sha1(
            f"{size}:{path}".encode("utf-8")
        ).hexdigest() + ".img"

        disk_path = self._image_dir / filename

        if disk_path.is_file():
            pixmap = QPixmap()

            if pixmap.load(str(disk_path)):
                self._finish_image_load(key, pixmap)
                return

        url = QUrl(
            f"{IMAGE_BASE}/{size}{path}"
        )

        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)

        reply = self._nam.get(request)

        reply.finished.connect(
            lambda r=reply, k=key, p=disk_path:
            self._image_finished(r, k, p)
        )

    def _image_finished(
        self,
        reply: QNetworkReply,
        key,
        disk_path: Path,
    ) -> None:

        status = reply.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )

        network_error = reply.error()
        data = bytes(reply.readAll())

        reply.deleteLater()

        pixmap = QPixmap()

        if (
            status == 200
            and network_error == QNetworkReply.NetworkError.NoError
            and pixmap.loadFromData(data)
        ):

            try:
                self._image_dir.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                disk_path.write_bytes(data)

            except OSError:
                pass

            self._finish_image_load(key, pixmap)

        else:
            self._finish_image_load(key, QPixmap())

    def _finish_image_load(
        self,
        key,
        pixmap: QPixmap,
    ) -> None:

        self._images[key] = pixmap

        if len(self._images) > self.IMAGE_MEMORY_LIMIT:
            oldest = next(iter(self._images))

            if oldest != key:
                self._images.pop(oldest, None)

        callbacks = self._image_waiting.pop(key, [])

        for callback in callbacks:
            _safe_call(callback, pixmap)
