"""Movies page: TMDB category rows with real posters, keyboard/gamepad navigation."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import config, theme
from ..theme import S, font
from ..widgets import Row
from .tmdb import TmdbClient, TmdbError

K = Qt.Key

CATEGORIES = [
    ("trending", "Trending this week"),
    ("popular", "Popular"),
    ("top_rated", "Top rated"),
    ("upcoming", "Upcoming"),
]


class MoviesPage(QWidget):

    activated = Signal(object)      # a Movie

    def __init__(self, client: TmdbClient | None = None, parent=None):
        super().__init__(parent)

        self.client = client or TmdbClient(self)

        self._rows: dict[str, Row] = {}
        self._groups: list[Row] = []
        self._state = "idle"        # idle | loading | ready | no_key | error
        self._generation = 0
        self._pending = 0
        self._errors: list[TmdbError] = []
        self._focused = False
        self.r = 0
        self.c = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack)

        # Page 0: loading / error / setup message
        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setFont(font(30, QFont.Weight.DemiBold))
        self.message.setStyleSheet(
            f"color:{theme.MUTED.name()}; padding: 0 {S(240)}px")
        self.stack.addWidget(self.message)

        # Page 1: scrolling rows
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)

        content = QWidget()
        self.col = QVBoxLayout(content)
        self.col.setContentsMargins(0, S(120), 0, S(120))
        self.col.setSpacing(S(14))
        self.col.addStretch(1)
        self.scroll.setWidget(content)
        self.stack.addWidget(self.scroll)

        self._vanim = QPropertyAnimation(self.scroll.verticalScrollBar(), b"value", self)
        self._vanim.setDuration(300)
        self._vanim.setEasingCurve(QEasingCurve.Type.OutCubic)

    # ------------------------------------------------------------------
    # Page protocol (same as HomeScreen)
    def focus_in(self) -> None:
        self._focused = True
        if self._state in ("idle", "no_key", "error"):
            self.load()
        self._apply()

    def focus_out(self) -> None:
        self._focused = False
        self._clear_focus()

    def handle_key(self, key: int) -> bool:
        if self._state != "ready" or not self._groups:
            if key in (K.Key_Return, K.Key_Enter, K.Key_Space) and self._state in ("no_key", "error"):
                self.load()
                return True
            return False

        group = self._groups[self.r]

        if key == K.Key_Left:
            self.c = max(0, self.c - 1)
        elif key == K.Key_Right:
            self.c = min(group.count() - 1, self.c + 1)
        elif key == K.Key_Up:
            if self.r == 0:
                return False
            self._move_row(self.r - 1)
        elif key == K.Key_Down:
            if self.r < len(self._groups) - 1:
                self._move_row(self.r + 1)
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            self.activated.emit(group.item_at(self.c))
            return True
        else:
            return False

        self._apply()
        return True

    # ------------------------------------------------------------------
    # Loading
    def load(self) -> None:
        if self._state == "loading":
            return

        if not self.client.configured():
            self._state = "no_key"
            self._show_message(
                "Movies needs a free TMDB API key.\n\n"
                f"Open  {config.PATH}  and paste your key into \"tmdb_api_key\".\n"
                "Then come back here and press Enter.")
            return

        self._generation += 1
        generation = self._generation
        self._state = "loading"
        self._pending = len(CATEGORIES)
        self._errors = []
        self._remove_rows()
        self._show_message("Loading movies…")

        self.client.load_genres()
        for name, _title in CATEGORIES:
            self.client.category(
                name,
                lambda movies, n=name, g=generation: self._on_movies(g, n, movies),
                lambda error, g=generation: self._on_error(g, error),
            )

    def _remove_rows(self) -> None:
        for row in self._rows.values():
            self.col.removeWidget(row)
            row.deleteLater()
        self._rows.clear()
        self._groups = []
        self.r = self.c = 0

    def _on_movies(self, generation: int, name: str, movies: list) -> None:
        if generation != self._generation:
            return
        self._pending -= 1
        if movies:
            self._add_row(name, movies)
        self._finish_if_done()

    def _on_error(self, generation: int, error: TmdbError) -> None:
        if generation != self._generation:
            return
        self._pending -= 1
        self._errors.append(error)
        self._finish_if_done()

    def _finish_if_done(self) -> None:
        if self._pending > 0:
            return
        if self._rows:
            self._state = "ready"
            return

        self._state = "error"
        error = self._errors[0] if self._errors else None
        if error is None:
            text = "TMDB returned no movies."
        elif error.kind == TmdbError.BAD_KEY:
            text = ("TMDB rejected your API key.\n\n"
                    f"Check \"tmdb_api_key\" in  {config.PATH}")
        elif error.kind == TmdbError.OFFLINE:
            text = "Can't reach TMDB.\nCheck your internet connection."
        else:
            text = error.message
        self._show_message(f"{text}\n\nPress Enter to try again.")

    # ------------------------------------------------------------------
    # Rows
    def _add_row(self, name: str, movies: list) -> None:
        title = dict(CATEGORIES)[name]
        current = self._groups[self.r] if self._groups else None

        row = Row(title, "poster", movies[:20])
        self._rows[name] = row

        order = [n for n, _ in CATEGORIES]
        position = sum(1 for n in self._rows if order.index(n) < order.index(name))
        self.col.insertWidget(position, row)

        for index, card in enumerate(row.cards):
            card.activated.connect(
                lambda _c, rw=row, i=index: self._on_mouse(rw, i))
            path = card.item.poster_path
            if path:
                self.client.image(path, "w342", lambda pm, cd=card: self._set_poster(cd, pm))

        self._groups = [self._rows[n] for n in order if n in self._rows]
        self.r = self._groups.index(current) if current in self._groups else 0

        if self.stack.currentWidget() is not self.scroll:
            self.stack.setCurrentWidget(self.scroll)
        self._apply()

    @staticmethod
    def _set_poster(card, pixmap) -> None:
        card.pm = pixmap
        card.update()

    # Focus / scrolling
    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self.stack.setCurrentWidget(self.message)
        
    def _clear_focus(self) -> None:
        for group in self._groups:
            group.set_focus(None)
            
    def _move_row(self, new_r: int) -> None:
        self._groups[self.r].set_focus(None)
        self.r = new_r
        self.c = min(self.c, self._groups[new_r].count() -1)
        
    def _apply(self) -> None:
        if not self._focused or not self._groups:
            return
        group = self._groups[self.r]
        group.set_focus(self.c)
        self._scroll_to(group)
        
    def _scroll_to(self, group: QWidget) -> None:
        bar = self.scroll.verticalScrollBar()
        target = 0 if self.r == 0 else max(0, group.y() - S(110))
        target = min(target, bar.maximum())
        if target != bar.value():
            self._vanim.stop()
            self._vanim.setStartValue(bar.value())
            self._vanim.setEndValue(target)
            self._vanim.start()
            
    def _on_mouse(self, row: Row, index: int) -> None:
        if row not in self._groups:
            return
        self._clear_focus()
        self.r = self.groups.index(row)
        self.c = index
        self._apply()
        self.activated.emit(row.item_at(index))
    