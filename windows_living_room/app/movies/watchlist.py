"""Watchlist: movies the user saved, persisted in ~/.windows_living_room/watchlist.json."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, Signal

from .. import config
from .tmdb import Movie, movie_from_json

PATH = config.DIR / "watchlist.json"


class Watchlist(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._movies: list[Movie] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(PATH.read_text(encoding="utf-8"))
            self._movies = [movie_from_json(d) for d in raw if d.get("id")]
        except (OSError, ValueError, TypeError, AttributeError):
            self._movies = []

    def _save(self) -> None:
        try:
            config.DIR.mkdir(parents=True, exist_ok=True)
            tmp = PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps([m.to_json() for m in self._movies]), encoding="utf-8")
            tmp.replace(PATH)
        except OSError as error:
            print(f"Could not save watchlist: {error}")

    def __contains__(self, movie_id: int) -> bool:
        return any(m.id == movie_id for m in self._movies)

    def movies(self) -> list[Movie]:
        return list(self._movies)

    def toggle(self, movie: Movie) -> bool:
        """Add or remove `movie`. Returns True when it is now on the watchlist."""
        if movie.id in self:
            self._movies = [m for m in self._movies if m.id != movie.id]
            added = False
        else:
            self._movies.insert(0, movie)
            added = True
        self._save()
        self.changed.emit()
        return added