
"""TV-style virtual keyboard for controller, remote and mouse input."""

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from . import theme
from .theme import S, font


K = Qt.Key

LOWER, UPPER, SYMBOLS = 0, 1, 2

ROW_UNITS = 11.6

REPEATABLE = (
    K.Key_Left,
    K.Key_Right,
    K.Key_Up,
    K.Key_Down,
    K.Key_Backspace,
    K.Key_Delete,
)


class Key:
    __slots__ = ("label", "kind", "value", "weight")

    def __init__(self, label, kind="char", value=None, weight=1.0):
        self.label = label
        self.kind = kind
        self.value = label if value is None else value
        self.weight = weight


def _chars(text, upper=False):
    return [
        Key(
            c.upper() if upper else c,
            "char",
            c.upper() if upper else c,
        )
        for c in text
    ]


def build_rows(layer: int, secret: bool, revealed: bool):
    upper = layer == UPPER

    back = Key("⌫", "back", weight=1.6)
    clear = Key("Clear", "clear", weight=1.6)
    done = Key("Done", "done", weight=1.6)

    row1 = _chars("1234567890") + [back]

    if layer == SYMBOLS:
        row2 = _chars("!@#$%^&*()") + [clear]
        row3 = _chars("-_=+/\\;:\"'") + [done]
        row4 = [Key("~", "char", "~", 1.6)] + _chars(",.?`<>[]{}")
    else:
        row2 = _chars("qwertyuiop", upper) + [clear]
        row3 = _chars("asdfghjkl'", upper) + [done]
        row4 = [
            Key("⇧", "shift", weight=1.6)
        ] + _chars("zxcvbnm,.?", upper)

    last = (
        Key("Hide" if revealed else "Show", "show")
        if secret
        else Key(".com", "char", ".com")
    )

    row5 = [
        Key("abc" if layer == SYMBOLS else "123", "sym", weight=1.6),
        Key("Paste", "paste", weight=1.6),
        Key("◄", "left"),
        Key("Space", "space", " ", weight=5.4),
        Key("►", "right"),
        last,
    ]

    return [row1, row2, row3, row4, row5]


class VirtualKeyboard(QWidget):

    def __init__(self, window):
        super().__init__(window)

        self._window = window

        self.text = ""
        self.cursor = 0
        self.title = ""
        self.placeholder = ""
        self.secret = False

        self._symbols = False
        self._shift = 0
        self._reveal = False

        self._on_change = None
        self._on_done = None
        self._on_cancel = None
        self._send_to = None
        self._restore = None

        self._sending = False
        self._captured_keys = set()
        self.auto = False

        self._blink = True
        self._flash = None

        self.rows = build_rows(LOWER, False, False)
        self._focus = (1, 0)

        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(530)
        self._blink_timer.timeout.connect(self._tick)

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.hide()

    # ---------------------------------------------------------
    # Open / close

    @property
    def direct(self) -> bool:
        return self._send_to is not None

    def open(
        self,
        title="",
        text="",
        *,
        secret=False,
        placeholder="",
        on_change=None,
        on_done=None,
        on_cancel=None,
        send_to=None,
        restore=None,
        auto=False,
    ):
        if self.isVisible():
            return

        self.title = title
        self.placeholder = placeholder
        self.secret = secret

        self._on_change = on_change
        self._on_done = on_done
        self._on_cancel = on_cancel
        self._send_to = send_to
        self._restore = restore
        self.auto = auto

        self.text = "" if send_to is not None else str(text or "")
        self.cursor = len(self.text)

        self._symbols = False
        self._shift = 0
        self._reveal = False
        self._blink = True
        self._flash = None
        self._captured_keys.clear()

        self._rebuild()
        self._focus = (1, 0)

        self._place()
        self.raise_()
        self.show()

        self._blink_timer.start()

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def close_keyboard(self, cancel=False):
        if not self.isVisible():
            return

        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

        self._blink_timer.stop()
        self.hide()

        restore, self._restore = self._restore, None
        on_cancel = self._on_cancel if cancel else None

        self._on_change = None
        self._on_done = None
        self._on_cancel = None
        self._send_to = None

        self.auto = False
        self._captured_keys.clear()

        if restore is not None:
            restore()

        if on_cancel is not None:
            on_cancel()

    def _finish(self):
        on_done = self._on_done
        text = self.text
        direct = self._send_to

        self.close_keyboard()

        if direct is not None:
            self._send_key_to(direct, K.Key_Return)

        elif on_done is not None:
            on_done(text)

    # ---------------------------------------------------------
    # Layout

    def _layer(self) -> int:
        if self._symbols:
            return SYMBOLS

        return UPPER if self._shift else LOWER

    def _rebuild(self):
        self.rows = build_rows(
            self._layer(),
            self.secret,
            self._reveal,
        )

        r, c = self._focus
        r = min(r, len(self.rows) - 1)
        c = min(c, len(self.rows[r]) - 1)
        self._focus = (r, c)

    def _panel_size(self):
        pad, gap, kh = S(32), S(10), S(84)
        title_h, prev_h, mid = S(44), S(88), S(20)

        pw = min(self._window.width() - S(120), S(1400))
        ph = (
            pad * 2
            + title_h
            + prev_h
            + mid
            + 5 * kh
            + 4 * gap
        )

        return pw, ph

    def _place(self):
        pw, ph = self._panel_size()
        margin = S(24)

        width = int(pw + 2 * margin)
        height = int(ph + 2 * margin)

        x = (self._window.width() - width) // 2
        y = self._window.height() - height - S(12)

        self.setGeometry(
            x,
            max(0, y),
            width,
            height,
        )

    def _frame(self):
        pad, gap, kh = S(32), S(10), S(84)
        title_h, prev_h, mid = S(44), S(88), S(20)

        pw, ph = self._panel_size()
        px = py = S(24)

        panel = QRectF(px, py, pw, ph)

        ix = px + pad
        iw = pw - 2 * pad

        title = QRectF(
            ix,
            py + pad,
            iw,
            title_h,
        )

        preview = QRectF(
            ix,
            title.bottom(),
            iw,
            prev_h,
        )

        top = preview.bottom() + mid

        unit = (
            iw - gap * (ROW_UNITS - 1)
        ) / ROW_UNITS

        rects = []

        for r, row in enumerate(self.rows):
            y = top + r * (kh + gap)
            x = ix
            line = []

            for key in row:
                width = (
                    unit * key.weight
                    + gap * (key.weight - 1)
                )

                line.append(
                    QRectF(x, y, width, kh)
                )

                x += width + gap

            rects.append(line)

        return panel, title, preview, rects

    # ---------------------------------------------------------
    # Typing

    def _tick(self):
        self._blink = not self._blink
        self.update()

    def _bump(self):
        self._blink = True
        self._blink_timer.start()

    def _notify(self):
        if self._on_change is not None and not self.direct:
            self._on_change(self.text)

    def _insert(self, value: str):
        if not value:
            return

        if self.direct:
            for char in value:
                self._send_char(char)

            self.text += value
            self.cursor = len(self.text)

        else:
            self.text = (
                self.text[:self.cursor]
                + value
                + self.text[self.cursor:]
            )

            self.cursor += len(value)

        self._bump()
        self._notify()
        self.update()

    def backspace(self):
        if not self.isVisible():
            return

        if self.direct:
            self._send_key_to(
                self._send_to,
                K.Key_Backspace,
            )

            self.text = self.text[:-1]
            self.cursor = len(self.text)

        elif self.cursor > 0:
            self.text = (
                self.text[:self.cursor - 1]
                + self.text[self.cursor:]
            )

            self.cursor -= 1

        self._bump()
        self._notify()
        self.update()

    def _delete_forward(self):
        if self.direct:
            self._send_key_to(
                self._send_to,
                K.Key_Delete,
            )

        elif self.cursor < len(self.text):
            self.text = (
                self.text[:self.cursor]
                + self.text[self.cursor + 1:]
            )

            self._notify()

        self._bump()
        self.update()

    def _clear(self):
        if self.direct:
            self._send_key_to(
                self._send_to,
                K.Key_A,
                Qt.KeyboardModifier.ControlModifier,
            )

            self._send_key_to(
                self._send_to,
                K.Key_Backspace,
            )

        self.text = ""
        self.cursor = 0

        self._bump()
        self._notify()
        self.update()

    def _paste(self):
        app = QApplication.instance()

        if app is None:
            return

        clip = app.clipboard().text() or ""
        clip = " ".join(clip.split())

        self._insert(clip)

    def _move_cursor(self, delta: int):
        if self.direct:
            self._send_key_to(
                self._send_to,
                K.Key_Left if delta < 0 else K.Key_Right,
            )
            return

        self.cursor = max(
            0,
            min(len(self.text), self.cursor + delta),
        )

        self._bump()
        self.update()

    def cycle_shift(self):
        if not self.isVisible():
            return

        self._symbols = False
        self._shift = (self._shift + 1) % 3

        self._rebuild()
        self.update()

    def _toggle_symbols(self):
        self._symbols = not self._symbols
        self._shift = 0

        self._rebuild()
        self.update()

    # ---------------------------------------------------------
    # Sending keys to another widget

    def _send_key_to(
        self,
        target,
        key,
        modifiers=Qt.KeyboardModifier.NoModifier,
        text="",
    ):
        widget = target() if callable(target) else target

        if widget is None:
            return

        self._sending = True

        try:
            QApplication.sendEvent(
                widget,
                QKeyEvent(
                    QEvent.Type.KeyPress,
                    key,
                    modifiers,
                    text,
                ),
            )

            QApplication.sendEvent(
                widget,
                QKeyEvent(
                    QEvent.Type.KeyRelease,
                    key,
                    modifiers,
                    text,
                ),
            )

        finally:
            self._sending = False

    def _send_char(self, char: str):
        key = (
            ord(char.upper())
            if char.isascii() and char.isprintable()
            else 0
        )

        modifiers = (
            Qt.KeyboardModifier.ShiftModifier
            if char.isalpha() and char.isupper()
            else Qt.KeyboardModifier.NoModifier
        )

        self._send_key_to(
            self._send_to,
            key,
            modifiers,
            char,
        )

    # ---------------------------------------------------------
    # Pressing keys

    def _press(self, row_index: int, column_index: int):
        key = self.rows[row_index][column_index]

        self._flash = (row_index, column_index)
        QTimer.singleShot(110, self._clear_flash)

        kind = key.kind

        if kind == "char":
            self._insert(key.value)

            if self._shift == 1:
                self._shift = 0
                self._rebuild()

        elif kind == "space":
            self._insert(" ")

        elif kind == "back":
            self.backspace()

        elif kind == "clear":
            self._clear()

        elif kind == "shift":
            self.cycle_shift()

        elif kind == "sym":
            self._toggle_symbols()

        elif kind == "paste":
            self._paste()

        elif kind == "left":
            self._move_cursor(-1)

        elif kind == "right":
            self._move_cursor(1)

        elif kind == "show":
            self._reveal = not self._reveal
            self._rebuild()

        elif kind == "done":
            self._finish()
            return

        self.update()

    def _press_focused(self):
        self._press(*self._focus)

    def _clear_flash(self):
        self._flash = None
        self.update()

    # ---------------------------------------------------------
    # Navigation

    def _move(self, dx: int, dy: int):
        row_index, column_index = self._focus
        row = self.rows[row_index]

        if dx:
            column_index = (
                column_index + dx
            ) % len(row)

        if dy:
            next_row = max(
                0,
                min(len(self.rows) - 1, row_index + dy),
            )

            if next_row != row_index:
                rects = self._frame()[3]

                center_x = rects[row_index][column_index].center().x()

                column_index = min(
                    range(len(rects[next_row])),
                    key=lambda index: abs(
                        rects[next_row][index].center().x()
                        - center_x
                    ),
                )

                row_index = next_row

        self._focus = (
            row_index,
            column_index,
        )

        self.update()

    # ---------------------------------------------------------
    # Input filtering

    def eventFilter(self, watched, event):
        kind = event.type()

        if (
            kind == QEvent.Type.Resize
            and watched is self._window
        ):
            self._place()
            return False

        if kind not in (
            QEvent.Type.KeyPress,
            QEvent.Type.KeyRelease,
        ):
            return False

        if self._sending:
            return False

        key = event.key()

        # Let the application's global fullscreen shortcut work.
        if key == K.Key_F11:
            return False

        # A physical Shift key is a modifier for the real keyboard.
        # Only the controller's synthetic Shift activates the on-screen
        # keyboard's shift layer.
        if key == K.Key_Shift and event.spontaneous():
            return False

        if kind == QEvent.Type.KeyRelease:
            if event.isAutoRepeat():
                return key in self._captured_keys

            if key in self._captured_keys:
                self._captured_keys.discard(key)
                return True

            return False

        if event.isAutoRepeat() and key not in REPEATABLE:
            return key in self._captured_keys

        modifiers = event.modifiers()

        ctrl = bool(
            modifiers & Qt.KeyboardModifier.ControlModifier
        )

        alt = bool(
            modifiers & Qt.KeyboardModifier.AltModifier
        )

        meta = bool(
            modifiers & Qt.KeyboardModifier.MetaModifier
        )

        handled_keys = {
            K.Key_Escape,
            K.Key_Left,
            K.Key_Right,
            K.Key_Up,
            K.Key_Down,
            K.Key_Return,
            K.Key_Enter,
            K.Key_Backspace,
            K.Key_Delete,
            K.Key_Home,
            K.Key_End,
            K.Key_Space,
            K.Key_Shift,
        }

        printable = (
            event.spontaneous()
            and not ctrl
            and not alt
            and not meta
            and bool(event.text())
            and event.text().isprintable()
        )

        paste = ctrl and key == K.Key_V

        if (
            key not in handled_keys
            and not printable
            and not paste
        ):
            return False

        self._captured_keys.add(key)
        self._handle_key(event)

        return True

    def keyPressEvent(self, event):
        event.accept()

    def _handle_key(self, event):
        key = event.key()
        text = event.text()

        physical = event.spontaneous()

        ctrl = bool(
            event.modifiers()
            & Qt.KeyboardModifier.ControlModifier
        )

        if key == K.Key_Escape:
            self.close_keyboard(cancel=True)

        elif key == K.Key_Left:
            self._move(-1, 0)

        elif key == K.Key_Right:
            self._move(1, 0)

        elif key == K.Key_Up:
            self._move(0, -1)

        elif key == K.Key_Down:
            self._move(0, 1)

        elif key in (K.Key_Return, K.Key_Enter):
            if physical:
                self._finish()
            else:
                self._press_focused()

        elif key == K.Key_Shift:
            if not physical:
                self.cycle_shift()

        elif key == K.Key_Backspace:
            self.backspace()

        elif key == K.Key_Delete:
            self._delete_forward()

        elif key == K.Key_Home and not self.direct:
            self.cursor = 0
            self._bump()
            self.update()

        elif key == K.Key_End and not self.direct:
            self.cursor = len(self.text)
            self._bump()
            self.update()

        elif key == K.Key_Space:
            if physical:
                self._insert(" ")
            else:
                self._press_focused()

        elif ctrl and key == K.Key_V:
            self._paste()

        elif physical and not ctrl and text and text.isprintable():
            self._insert(text)

    # ---------------------------------------------------------
    # Mouse

    def _key_at(self, position):
        for row_index, line in enumerate(self._frame()[3]):
            for column_index, rect in enumerate(line):
                if rect.contains(position):
                    return row_index, column_index

        return None

    def mouseMoveEvent(self, event):
        hit = self._key_at(event.position())

        if hit is not None and hit != self._focus:
            self._focus = hit
            self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        hit = self._key_at(event.position())

        if hit is not None:
            self._focus = hit
            self._press(*hit)

    # ---------------------------------------------------------
    # Painting

    def _shown_text(self) -> str:
        if self.secret and not self._reveal:
            return "•" * len(self.text)

        return self.text

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        painter.setRenderHint(
            QPainter.RenderHint.TextAntialiasing
        )

        panel, title, preview, rects = self._frame()

        # Soft shadow.
        painter.setPen(Qt.PenStyle.NoPen)

        for index in range(1, 7):
            grow = S(4) * index

            painter.setBrush(QColor(0, 0, 0, 16))

            painter.drawRoundedRect(
                panel.adjusted(
                    -grow,
                    -grow / 2,
                    grow,
                    grow * 1.5,
                ),
                S(28) + grow,
                S(28) + grow,
            )

        # Panel.
        painter.setPen(QColor(255, 255, 255, 28))

        painter.setBrush(
            QColor(theme.mix(theme.BG, theme.SURFACE, 0.55))
        )

        painter.drawRoundedRect(
            panel,
            S(28),
            S(28),
        )

        left = (
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignVCenter
        )

        right = (
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )

        painter.setPen(theme.ACCENT)
        painter.setFont(font(20, QFont.Weight.Bold))

        painter.drawText(
            title,
            int(left),
            (self.title or "Keyboard").upper(),
        )

        painter.setPen(theme.MUTED)
        painter.setFont(font(17))

        painter.drawText(
            title,
            int(right),
            "Enter / A  Type      Esc / B  Close      X  Delete      Y  Shift",
        )

        self._paint_preview(painter, preview)

        for row_index, (row, line) in enumerate(
            zip(self.rows, rects)
        ):
            for column_index, (key, rect) in enumerate(
                zip(row, line)
            ):
                self._paint_key(
                    painter,
                    key,
                    rect,
                    (row_index, column_index) == self._focus,
                    (row_index, column_index) == self._flash,
                )

    def _paint_preview(self, painter, rect):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.SURFACE)

        painter.drawRoundedRect(
            rect,
            S(18),
            S(18),
        )

        selected_font = font(30)
        metrics = QFontMetrics(selected_font)

        pad = S(28)
        inner = rect.adjusted(pad, 0, -pad, 0)

        shown = self._shown_text()
        before = shown[:self.cursor]

        before_width = metrics.horizontalAdvance(before)
        total_width = metrics.horizontalAdvance(shown)

        offset = max(
            0.0,
            before_width - inner.width() + S(6),
        )

        painter.save()
        painter.setClipRect(inner)
        painter.setFont(selected_font)

        if shown:
            painter.setPen(theme.TEXT)

            painter.drawText(
                QRectF(
                    inner.left() - offset,
                    inner.top(),
                    max(total_width, inner.width()) + S(20),
                    inner.height(),
                ),
                int(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignVCenter
                ),
                shown,
            )

        elif self.placeholder or self.direct:
            painter.setPen(theme.MUTED)

            painter.drawText(
                inner,
                int(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignVCenter
                ),
                self.placeholder or "Typing into the page…",
            )

        if self._blink:
            x = inner.left() + before_width - offset
            height = S(44)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.ACCENT)

            painter.drawRoundedRect(
                QRectF(
                    x,
                    rect.center().y() - height / 2,
                    S(3),
                    height,
                ),
                S(1.5),
                S(1.5),
            )

        painter.restore()

    def _paint_key(
        self,
        painter,
        key,
        rect,
        focused,
        flashing,
    ):
        kind = key.kind

        active = (
            (kind == "shift" and self._shift == 1)
            or (kind == "sym" and self._symbols)
            or (kind == "show" and self._reveal)
        )

        caps = kind == "shift" and self._shift == 2

        if flashing:
            fill = theme.ACCENT
            foreground = QColor(255, 255, 255)

        elif focused:
            fill = QColor(255, 255, 255, 240)
            foreground = QColor(15, 15, 20)

        elif caps:
            fill = theme.ACCENT
            foreground = QColor(255, 255, 255)

        elif active:
            fill = theme.mix(
                theme.SURFACE_HI,
                theme.ACCENT,
                0.55,
            )
            foreground = theme.TEXT

        elif kind == "done":
            fill = theme.ACCENT
            foreground = QColor(255, 255, 255)

        else:
            fill = theme.SURFACE_HI
            foreground = theme.TEXT

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)

        painter.drawRoundedRect(
            rect,
            S(14),
            S(14),
        )

        if caps and not focused:
            painter.setBrush(QColor(255, 255, 255))

            painter.drawEllipse(
                QRectF(
                    rect.center().x() - S(4),
                    rect.bottom() - S(16),
                    S(8),
                    S(8),
                )
            )

        long_label = len(key.label) > 2

        painter.setPen(foreground)

        painter.setFont(
            font(
                22 if long_label else 30,
                QFont.Weight.Medium,
            )
        )

        painter.drawText(
            rect,
            int(Qt.AlignmentFlag.AlignCenter),
            key.label,
        )
