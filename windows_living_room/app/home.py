"""Home screen with live TMDB content and TV-style navigation."""

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QTimer,
    Qt,
    Signal,
)

from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .data import HERO_DEFAULT, HOME_ROWS
from .theme import S
from .widgets import Hero, Row
from .movies.tmdb import TmdbClient, TmdbError


K = Qt.Key

CATEGORIES = [
    ("trending", "Trending this week"),
    ("popular", "Popular movies"),
    ("top_rated", "Top rated"),
    ("upcoming", "Coming soon"),
]


class HomeScreen(QWidget):

    activated = Signal(object)
    scrolled = Signal(int)

    def __init__(self, client=None, parent=None):
        super().__init__(parent)

        self.client = client or TmdbClient(self)

        self._loaded = False
        self._pending = 0
        self._errors = []

        self._category_rows = {}
        self._hero_movie = None
        self._featured_movies = []
        self._featured_index = -1

        # Hero carousel: cycles through featured movies.
        self._hero_timer = QTimer(self)
        self._hero_timer.setInterval(7000)
        self._hero_timer.timeout.connect(self._next_featured_movie)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setWidgetResizable(True)
        outer.addWidget(self.scroll)

        content = QWidget()
        self.col = QVBoxLayout(content)

        self.col.setContentsMargins(0, 0, 0, S(120))
        self.col.setSpacing(S(14))

        self.hero = Hero(HERO_DEFAULT)
        # Tighter margins so the text fits in a shorter banner.
        self.hero.layout().setContentsMargins(S(80), S(96), S(80), S(12))
        self.col.addWidget(self.hero)

        self.status = QLabel()
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setStyleSheet(
            "color:#aeb5c2; padding:12px;"
        )
        self.col.addWidget(self.status)
        self.status.hide()

        # Permanent rows (for example "Your apps").
        self.rows = []

        for title, kind, items in HOME_ROWS:
            row = Row(title, kind, items)
            self.rows.append(row)
            self.col.addWidget(row)
            self._connect_row(row)

        self._permanent_rows = list(self.rows)

        self.col.addStretch(1)

        self.scroll.setWidget(content)

        self.groups = [self.hero] + self.rows

        self.r = 0
        self.c = 0

        self._vanim = QPropertyAnimation(
            self.scroll.verticalScrollBar(),
            b"value",
            self,
        )

        self._vanim.setDuration(300)

        self._vanim.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )

        self.scroll.verticalScrollBar().valueChanged.connect(
            self.scrolled
        )

    # ---------------------------------------------------------
    # Layout
    # ---------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_hero()

    def _fit_hero(self) -> None:
        """Size the banner so apps and the first movie row fit on screen."""
        apps_height = sum(
            row.sizeHint().height() for row in self._permanent_rows
        )

        movie_height = S(290)  # estimate until movies have loaded

        for name, _title in CATEGORIES:
            if name in self._category_rows:
                movie_height = self._category_rows[name].sizeHint().height()
                break

        spacing = self.col.spacing() * (len(self._permanent_rows) + 1)
        height = self.height() - apps_height - movie_height - spacing

        self.hero.setFixedHeight(max(S(420), height))

    # ---------------------------------------------------------
    # Loading
    # ---------------------------------------------------------

    def focus_in(self) -> None:

        if not self._loaded:
            self.load()

        self._apply()

    def load(self) -> None:

        if self._loaded:
            return

        if not self.client.configured():
            self._show_status(
                "TMDB is not configured.\n\n"
                "Add your TMDB API key to:\n"
                "config.json\n\n"
                "Then return to Home."
            )
            return

        self._loaded = True
        self._pending = len(CATEGORIES)
        self._errors = []

        self._show_status("Loading movies from TMDB…")

        self.client.load_genres()

        for name, _title in CATEGORIES:

            self.client.category(
                name,
                lambda movies, n=name:
                    self._on_movies(n, movies),

                lambda error:
                    self._on_error(error),
            )

    def _on_movies(self, name: str, movies: list) -> None:

        self._pending -= 1

        if movies:
            self._add_category_row(name, movies)

        # Add unique movies to the featured carousel.
        existing_ids = {
            movie.id for movie in self._featured_movies
        }

        for movie in movies:
            if movie.id not in existing_ids:
                self._featured_movies.append(movie)
                existing_ids.add(movie.id)

        # Start the carousel once the first movies arrive.
        if self._featured_movies and self._featured_index == -1:
            self._featured_index = 0
            self._set_hero_movie(self._featured_movies[0])
            self._hero_timer.start()

        self._finish_loading()

    def _on_error(self, error: TmdbError) -> None:

        self._pending -= 1
        self._errors.append(error)

        self._finish_loading()

    def _finish_loading(self) -> None:

        if self._pending > 0:
            return

        if self._category_rows:
            self.status.hide()
            self._apply()
            return

        self._loaded = False

        error = self._errors[0] if self._errors else None

        if error is None:
            message = "TMDB returned no movies."

        elif error.kind == TmdbError.BAD_KEY:
            message = "TMDB rejected your API key. Check config.json."

        elif error.kind == TmdbError.OFFLINE:
            message = "Unable to reach TMDB. Check your internet connection."

        else:
            message = error.message

        self._show_status(
            message + "\n\nReturn to Home to retry."
        )

    def _show_status(self, message: str) -> None:
        self.status.setText(message)
        self.status.show()

    def _scroll_to(self, group):
        bar = self.scroll.verticalScrollBar()

        # Banner, apps and the first movie row share the first screen.
        if self.r <= len(self._permanent_rows) + 1:
            target = 0
        else:
            target = max(0, min(group.y() - S(120), bar.maximum()))

        self._vanim.stop()

        if target != bar.value():
            self._vanim.setStartValue(bar.value())
            self._vanim.setEndValue(target)
            self._vanim.start()

    # ---------------------------------------------------------
    # Dynamic movie rows
    # ---------------------------------------------------------

    def _add_category_row(
        self,
        name: str,
        movies: list,
    ) -> None:

        if name in self._category_rows:
            return

        title = dict(CATEGORIES)[name]

        row = Row(
            title,
            "wide",
            movies[:20],
        )

        self._category_rows[name] = row

        order = [
            category
            for category, _title in CATEGORIES
        ]

        earlier = sum(
            1
            for category in order
            if category in self._category_rows
            and order.index(category) < order.index(name)
        )

        # Layout: hero (0), status (1), permanent rows, then
        # category rows in CATEGORIES order. This matches the
        # order used by _rebuild_groups for keyboard navigation.
        index = 2 + len(self._permanent_rows) + earlier

        self.col.insertWidget(index, row)

        self._connect_row(row)

        for card in row.cards:
            
            backdrop = getattr(card.item, "backdrop_path", "")
            path = backdrop or card.item.poster_path
            
            if path:
                image_size = "w780" if backdrop else "w342"
                
                self.client.image(
                    path,
                    image_size,
                    lambda pixmap, c=card:
                        self._set_poster(c, pixmap),
                )

        self._rebuild_groups()

        self.status.hide()

        self._fit_hero()

        self._apply()

    def _connect_row(self, row: Row) -> None:

        for index, card in enumerate(row.cards):

            card.activated.connect(
                lambda _card, rw=row, i=index:
                    self._activate_row(rw, i)
            )

    @staticmethod
    def _set_poster(card, pixmap) -> None:

        if pixmap is None or pixmap.isNull():
            return

        card.pm = pixmap
        card.update()

    def _rebuild_groups(self) -> None:

        previous_group = (
            self.groups[self.r]
            if self.groups and self.r < len(self.groups)
            else self.hero
        )

        category_rows = [
            self._category_rows[name]
            for name, _title in CATEGORIES
            if name in self._category_rows
        ]

        # Hero, then your apps, then the movie recommendation rows.
        self.rows = list(self._permanent_rows) + category_rows
        self.groups = [self.hero] + self.rows

        if previous_group in self.groups:
            self.r = self.groups.index(previous_group)
        else:
            self.r = 0

        self.c = min(
            self.c,
            self.groups[self.r].count() - 1,
        )

    # ---------------------------------------------------------
    # Hero artwork
    # ---------------------------------------------------------

    def _next_featured_movie(self) -> None:

        if len(self._featured_movies) < 2:
            return

        self._featured_index = (
            self._featured_index + 1
        ) % len(self._featured_movies)

        movie = self._featured_movies[self._featured_index]

        self._set_hero_movie(movie)

    def _set_hero_movie(self, movie) -> None:

        if movie is self._hero_movie:
            return

        self._hero_movie = movie

        self.hero.set_item(movie)

        path = getattr(movie, "backdrop_path", "")

        if not path:
            return

        self.client.image(
            path,
            "w1280",
            lambda pixmap, m=movie:
                self._set_hero_backdrop(m, pixmap),
        )

    def _set_hero_backdrop(self, movie, pixmap) -> None:

        if movie is not self.hero.item:
            return

        if pixmap is not None and not pixmap.isNull():
            self.hero.set_backdrop(pixmap)

    # ---------------------------------------------------------
    # Navigation
    # ---------------------------------------------------------

    def focus_out(self) -> None:

        if self.groups:
            self.groups[self.r].set_focus(None)

    def handle_key(self, key: int) -> bool:

        if not self.groups:
            return False

        group = self.groups[self.r]

        if key == K.Key_Left:

            self.c = max(0, self.c - 1)

        elif key == K.Key_Right:

            self.c = min(
                group.count() - 1,
                self.c + 1,
            )

        elif key == K.Key_Up:

            if self.r == 0:
                return False

            self._move_row(self.r - 1)

        elif key == K.Key_Down:

            if self.r < len(self.groups) - 1:
                self._move_row(self.r + 1)

        elif key in (
            K.Key_Return,
            K.Key_Enter,
            K.Key_Space,
        ):

            self.activated.emit(
                group.item_at(self.c)
            )

            return True

        else:
            return False

        self._apply()

        return True

    def _activate_row(self, row: Row, index: int) -> None:

        if row not in self.groups:
            return

        self.groups[self.r].set_focus(None)

        self.r = self.groups.index(row)
        self.c = index

        self._apply()

        self.activated.emit(
            row.item_at(index)
        )

    def _move_row(self, new_r: int) -> None:

        self.groups[self.r].set_focus(None)

        self.r = new_r

        self.c = min(
            self.c,
            self.groups[new_r].count() - 1,
        )

    def _apply(self) -> None:

        if not self.groups:
            return

        group = self.groups[self.r]

        group.set_focus(self.c)

        self._scroll_to(group)