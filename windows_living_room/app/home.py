"""Home screen: hero + rows, driven entirely by directional navigation."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from .data import HERO_DEFAULT, HOME_ROWS
from .theme import S
from .widgets import Hero, Row

K = Qt.Key


class HomeScreen(QWidget):
    activated = Signal(object)   # the Item the user selected
    scrolled = Signal(int)       # vertical scroll position (for the nav bar)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        outer.addWidget(self.scroll)

        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 0, S(120))
        col.setSpacing(S(14))

        self.hero = Hero(HERO_DEFAULT)
        col.addWidget(self.hero)
        self.rows = [Row(title, kind, items) for title, kind, items in HOME_ROWS]
        for r in self.rows:
            col.addWidget(r)
        col.addStretch(1)
        self.scroll.setWidget(content)

        self.groups = [self.hero] + self.rows
        self.r = 0   # focused group (0 = hero buttons)
        self.c = 0   # focused index inside the group

        self._vanim = QPropertyAnimation(self.scroll.verticalScrollBar(), b"value", self)
        self._vanim.setDuration(300)
        self._vanim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.scroll.verticalScrollBar().valueChanged.connect(self.scrolled)

    # page protocol --------------------------------------------------------
    def focus_in(self) -> None:
        self._apply()

    def focus_out(self) -> None:
        self.groups[self.r].set_focus(None)

    def handle_key(self, key: int) -> bool:
        g = self.groups[self.r]
        if key == K.Key_Left:
            self.c = max(0, self.c - 1)
        elif key == K.Key_Right:
            self.c = min(g.count() - 1, self.c + 1)
        elif key == K.Key_Up:
            if self.r == 0:
                return False          # let the window move focus to the nav bar
            self._move_row(self.r - 1)
        elif key == K.Key_Down:
            if self.r < len(self.groups) - 1:
                self._move_row(self.r + 1)
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            self.activated.emit(g.item_at(self.c))
            return True
        else:
            return False
        self._apply()
        return True

    # internals ------------------------------------------------------------
    def _move_row(self, new_r: int) -> None:
        self.groups[self.r].set_focus(None)
        self.r = new_r
        self.c = min(self.c, self.groups[new_r].count() - 1)

    def _apply(self) -> None:
        g = self.groups[self.r]
        g.set_focus(self.c)
        if self.r > 0:
            it = g.item_at(self.c)
            if it.kind != "app":
                self.hero.set_item(it)   # hero follows the focused title
        self._scroll_to(g)

    def _scroll_to(self, g: QWidget) -> None:
        bar = self.scroll.verticalScrollBar()
        # focused row settles where the first row sits when the page is at rest
        target = max(0, g.y() - self.rows[0].y()) if self.r > 0 else 0
        target = min(target, bar.maximum())
        if target != bar.value():
            self._vanim.stop()
            self._vanim.setStartValue(bar.value())
            self._vanim.setEndValue(target)
            self._vanim.start()