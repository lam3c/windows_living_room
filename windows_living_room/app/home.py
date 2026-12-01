
"""Home screen with mouse and directional keyboard navigation."""

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    Qt,
    Signal,
)

from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .data import HERO_DEFAULT, HOME_ROWS
from .theme import S
from .widgets import Hero, Row


K = Qt.Key


class HomeScreen(QWidget):

    activated = Signal(object)
    scrolled = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea()

        self.scroll.setFrameShape(
            QFrame.Shape.NoFrame
        )

        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setWidgetResizable(True)

        outer.addWidget(self.scroll)

        content = QWidget()

        col = QVBoxLayout(content)

        col.setContentsMargins(
            0,
            0,
            0,
            S(120),
        )

        col.setSpacing(S(14))

        self.hero = Hero(HERO_DEFAULT)

        col.addWidget(self.hero)

        self.rows = [
            Row(title, kind, items)
            for title, kind, items in HOME_ROWS
        ]

        for row in self.rows:
            col.addWidget(row)

        col.addStretch(1)

        self.scroll.setWidget(content)

        self.groups = [self.hero] + self.rows

        self.r = 0
        self.c = 0

        # Connect mouse clicks to the home navigation system.

        for group_index, group in enumerate(self.groups):

            if group_index == 0:

                for item_index, button in enumerate(
                    self.hero.buttons
                ):

                    button.activated.connect(
                        lambda _, g=group_index, i=item_index:
                        self._activate_mouse(g, i)
                    )

            else:

                for item_index, card in enumerate(
                    group.cards
                ):

                    card.activated.connect(
                        lambda _, g=group_index, i=item_index:
                        self._activate_mouse(g, i)
                    )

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

    # Page protocol

    def focus_in(self) -> None:
        self._apply()

    def focus_out(self) -> None:
        self.groups[self.r].set_focus(None)

    def handle_key(self, key: int) -> bool:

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

    # Mouse activation

    def _activate_mouse(
        self,
        group_index: int,
        item_index: int,
    ) -> None:

        # Remove the previous keyboard focus.

        self.groups[self.r].set_focus(None)

        # Synchronise mouse selection with keyboard navigation.

        self.r = group_index
        self.c = item_index

        self._apply()

        # Send the selected item to the main window.

        self.activated.emit(
            self.groups[self.r].item_at(self.c)
        )

    # Internal navigation

    def _move_row(self, new_r: int) -> None:

        self.groups[self.r].set_focus(None)

        self.r = new_r

        self.c = min(
            self.c,
            self.groups[new_r].count() - 1,
        )

    def _apply(self) -> None:

        group = self.groups[self.r]

        group.set_focus(self.c)

        if self.r > 0:

            item = group.item_at(self.c)

            if item.kind != "app":
                self.hero.set_item(item)

        self._scroll_to(group)

    def _scroll_to(self, group: QWidget) -> None:

        bar = self.scroll.verticalScrollBar()

        target = (
            max(
                0,
                group.y() - self.rows[0].y(),
            )
            if self.r > 0
            else 0
        )

        target = min(
            target,
            bar.maximum(),
        )

        if target != bar.value():

            self._vanim.stop()

            self._vanim.setStartValue(
                bar.value()
            )

            self._vanim.setEndValue(
                target
            )

            self._vanim.start()
