"""Settings overlay: edits ~/.windows_living_room/config.json from the TV interface.

Self-contained. It covers the whole window while open, listens for its own keys
(so the main window's navigation never sees them) and removes itself when closed.

Controls
  Up / Down      move between rows
  Left / Right   change a choice, volume or toggle
  Enter / A      activate the row (toggle, add folder, edit text, run action)
  Esc / B        close settings

The main window only needs:   self.settings = SettingsOverlay(self)
and   self.settings.open()   when the gear is pressed.
"""

import os

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QWidget,
)

from . import config, theme
from .theme import S, font


K = Qt.Key

LANGUAGES = ["en-US", "en-GB", "es-ES", "fr-FR", "de-DE", "pt-BR"]
REPEAT_MODES = ["off", "all", "one"]

POWER_RED = QColor(232, 65, 56)
RESTART_MSG = "Saved - restart the app to apply"

# Keys the overlay handles itself. Anything else (F11, ...) passes through.
HANDLED = (
    K.Key_Up,
    K.Key_Down,
    K.Key_Left,
    K.Key_Right,
    K.Key_Return,
    K.Key_Enter,
    K.Key_Space,
    K.Key_Escape,
    K.Key_Backspace,
)

# Held keys that should not repeat (so one press = one action).
NO_REPEAT = (
    K.Key_Return,
    K.Key_Enter,
    K.Key_Space,
    K.Key_Escape,
    K.Key_Backspace,
)


class Row:
    def __init__(self, kind, label, key=None, options=None,
                 secret=False, empty="Not set", action=None):
        self.kind = kind          # section | toggle | choice | slider | text | folders | action
        self.label = label
        self.key = key
        self.options = options or []
        self.secret = secret
        self.empty = empty
        self.action = action


class SettingsOverlay(QWidget):

    def __init__(self, window):
        super().__init__(window)

        self._window = window
        self.cfg = config.load()
        self._scroll = 0
        self._hits = []

        self.rows = [
            Row("action", "‹  Back", action="back"),

            Row("section", "Music"),
            Row("folders", "Music folders", "music_folders"),
            Row("action", "Clear music folders", action="clear_music"),
            Row("slider", "Default volume", "music_volume"),
            Row("toggle", "Shuffle", "music_shuffle"),
            Row("choice", "Repeat", "music_repeat", REPEAT_MODES),

            Row("section", "Movies"),
            Row("folders", "Movie folders", "movie_folders"),
            Row("action", "Clear movie folders", action="clear_movies"),
            Row("text", "TMDB API key", "tmdb_api_key", secret=True),
            Row("text", "TMDB region", "tmdb_region", empty="Auto"),
            Row("choice", "Language", "tmdb_language", LANGUAGES),

            Row("section", "System"),
            Row("action", "Toggle fullscreen  (F11)", action="fullscreen"),
            Row("action", "Open settings folder", action="open_folder"),
            Row("action", "Quit Windows Living Room", action="quit"),
        ]

        self._actions = {
            "back": self.close_settings,
            "clear_music": lambda: self._clear("music_folders", "Music folders cleared"),
            "clear_movies": lambda: self._clear("movie_folders", "Movie folders cleared"),
            "fullscreen": self._toggle_fullscreen,
            "open_folder": self._open_folder,
            "quit": self._quit,
        }

        self.sel = self._selectable()[0]

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.hide()

    # ---------------------------------------------------------
    # Open / close

    def open(self):
        if self.isVisible():
            return

        self.cfg = config.load()
        self.sel = self._selectable()[0]
        self._scroll = 0

        self.setGeometry(self._window.rect())
        self.raise_()
        self.show()
        self.setFocus()

        QApplication.instance().installEventFilter(self)

    def close_settings(self):
        if not self.isVisible():
            return

        QApplication.instance().removeEventFilter(self)
        self.hide()
        self._window.setFocus()

    # ---------------------------------------------------------
    # Input

    def eventFilter(self, watched, event):
        kind = event.type()

        if kind == QEvent.Type.Resize and watched is self._window:
            self.setGeometry(self._window.rect())
            return False

        if kind != QEvent.Type.KeyPress:
            return False

        # Dialogs opened from here (text entry) keep their own keys.
        if QApplication.activeModalWidget() is not None:
            return False

        key = event.key()

        if key not in HANDLED:
            return False

        if event.isAutoRepeat() and key in NO_REPEAT:
            return True

        self._handle_key(key)
        return True

    def keyPressEvent(self, event):
        event.accept()

    def _handle_key(self, key):
        row = self.rows[self.sel]

        if key in (K.Key_Escape, K.Key_Backspace):
            self.close_settings()

        elif key == K.Key_Up:
            self._move(-1)

        elif key == K.Key_Down:
            self._move(1)

        elif key in (K.Key_Left, K.Key_Right):
            delta = -1 if key == K.Key_Left else 1

            if row.kind in ("choice", "slider"):
                self._step(row, delta)
            elif row.kind == "toggle":
                self._flip(row)

        else:
            self._activate(row)

    # ---------------------------------------------------------
    # Selection

    def _selectable(self):
        return [i for i, r in enumerate(self.rows) if r.kind != "section"]

    def _move(self, delta: int):
        order = self._selectable()
        pos = max(0, min(len(order) - 1, order.index(self.sel) + delta))

        self.sel = order[pos]
        self.update()

    def wheelEvent(self, event):
        self._move(-1 if event.angleDelta().y() > 0 else 1)

    def mouseMoveEvent(self, event):
        for rect, index in self._hits:
            if rect.contains(event.position()):
                if index != self.sel:
                    self.sel = index
                    self.update()
                return

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        for rect, index in self._hits:
            if rect.contains(event.position()):
                self.sel = index
                self.update()
                self._activate(self.rows[index])
                return

    # ---------------------------------------------------------
    # Changing values

    def _say(self, text: str):
        self._window.show_toast(text)

    def _set(self, key, value):
        self.cfg = config.update(**{key: value})
        self.update()

    def _flip(self, row):
        self._set(row.key, not bool(self.cfg.get(row.key)))

    def _step(self, row, delta: int):
        if row.kind == "slider":
            value = float(self.cfg.get(row.key, 0.7)) + 0.05 * delta
            self._set(row.key, round(max(0.0, min(1.0, value)), 2))
            return

        options = row.options
        current = self.cfg.get(row.key)
        pos = options.index(current) if current in options else 0
        self._set(row.key, options[(pos + delta) % len(options)])

    def _activate(self, row):
        if row.kind == "toggle":
            self._flip(row)

        elif row.kind == "choice":
            self._step(row, 1)

        elif row.kind == "text":
            self._edit_text(row)

        elif row.kind == "folders":
            self._add_folder(row)

        elif row.kind == "action":
            self._actions[row.action]()

    def _edit_text(self, row):
        current = str(self.cfg.get(row.key, "") or "")

        text, ok = QInputDialog.getText(
            self._window,
            row.label,
            f"{row.label}:",
            QLineEdit.EchoMode.Normal,
            current,
        )

        if ok:
            self._set(row.key, text.strip())
            self._say(RESTART_MSG)

    def _add_folder(self, row):
        folder = QFileDialog.getExistingDirectory(
            self._window, f"Add to {row.label.lower()}"
        )

        if not folder:
            return

        folder = os.path.normpath(folder)
        folders = list(self.cfg.get(row.key) or [])

        if folder in folders:
            self._say("That folder is already added")
            return

        folders.append(folder)
        self._set(row.key, folders)
        self._say(RESTART_MSG)

    def _clear(self, key, text):
        self._set(key, [])
        self._say(text)

    def _toggle_fullscreen(self):
        self._window.toggle_fullscreen()

    def _open_folder(self):
        try:
            os.startfile(config.DIR)        # Windows only
        except (AttributeError, OSError):
            self._say(str(config.DIR))

    def _quit(self):
        self.close_settings()
        self._window.quit_app()

    # ---------------------------------------------------------
    # Painting

    def _value_text(self, row) -> str:
        value = self.cfg.get(row.key)

        if row.kind == "folders":
            folders = value or []
            if not folders:
                return "None added"
            if len(folders) == 1:
                return os.path.basename(folders[0]) or folders[0]
            return f"{len(folders)} folders"

        text = str(value or "")

        if not text:
            return row.empty

        if row.secret:
            return "••••" + (text[-4:] if len(text) > 8 else "")

        return text

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        p.fillRect(self.rect(), theme.BG)

        cw = min(self.width() - S(160), S(1100))
        x0 = (self.width() - cw) / 2
        top = S(200)
        view = self.height() - S(90) - top

        p.setPen(theme.TEXT)
        p.setFont(font(46, QFont.Weight.Bold))
        p.drawText(
            QRectF(x0, S(80), cw, S(90)),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "Settings",
        )

        # Row positions (relative to the list top)
        slots, y = [], 0
        for row in self.rows:
            h = S(70) if row.kind == "section" else S(76)
            slots.append((y, h))
            y += h + S(8)

        # Keep the selected row in view
        sy, sh = slots[self.sel]
        if sy < self._scroll:
            self._scroll = max(0, sy - S(70))
        elif sy + sh - self._scroll > view:
            self._scroll = sy + sh - view

        p.setClipRect(QRectF(0, top, self.width(), view))

        self._hits = []
        pad = S(28)

        for i, (row, (ry, rh)) in enumerate(zip(self.rows, slots)):
            y = top + ry - self._scroll

            if y + rh < top or y > top + view:
                continue

            rect = QRectF(x0, y, cw, rh)

            if row.kind == "section":
                p.setPen(theme.ACCENT)
                p.setFont(font(20, QFont.Weight.Bold))
                p.drawText(
                    rect.adjusted(pad, 0, 0, -S(6)),
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                    row.label.upper(),
                )
                continue

            self._hits.append((rect, i))
            self._paint_row(p, row, rect, i == self.sel, pad)

        p.setClipping(False)
        p.setPen(theme.MUTED)
        p.setFont(font(18))
        p.drawText(
            QRectF(0, self.height() - S(70), self.width(), S(40)),
            int(Qt.AlignmentFlag.AlignCenter),
            "Esc / B  Back        Enter / A  Select        ◄ ►  Change",
        )

    def _paint_row(self, p, row, rect, focused, pad):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 240) if focused else theme.SURFACE)
        p.drawRoundedRect(rect, S(16), S(16))

        fg = QColor(15, 15, 20) if focused else theme.TEXT
        sub = QColor(70, 74, 84) if focused else theme.MUTED

        if row.action == "quit" and not focused:
            fg = POWER_RED

        p.setPen(fg)
        p.setFont(font(24, QFont.Weight.Medium))
        p.drawText(
            rect.adjusted(pad, 0, 0, 0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            row.label,
        )

        right = rect.right() - pad
        value = self.cfg.get(row.key) if row.key else None

        if row.kind == "toggle":
            w, h = S(76), S(40)
            pill = QRectF(right - w, rect.center().y() - h / 2, w, h)
            on = bool(value)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(
                theme.ACCENT if on
                else (QColor(0, 0, 0, 60) if focused else QColor(255, 255, 255, 40))
            )
            p.drawRoundedRect(pill, h / 2, h / 2)

            knob = h - S(8)
            kx = pill.right() - S(4) - knob if on else pill.left() + S(4)
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QRectF(kx, pill.top() + S(4), knob, knob))

        elif row.kind == "slider":
            level = max(0.0, min(1.0, float(value if value is not None else 0.7)))
            bw, bh = S(260), S(10)
            bar = QRectF(right - bw, rect.center().y() - bh / 2, bw, bh)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 50) if focused else QColor(255, 255, 255, 40))
            p.drawRoundedRect(bar, bh / 2, bh / 2)

            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(
                QRectF(bar.left(), bar.top(), max(bh, bw * level), bh), bh / 2, bh / 2
            )

            p.setPen(sub)
            p.setFont(font(22))
            p.drawText(
                QRectF(bar.left() - S(100), rect.top(), S(84), rect.height()),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                f"{round(level * 100)}%",
            )

        elif row.kind != "action":
            text = self._value_text(row)

            if row.kind == "choice" and focused:
                text = f"‹   {text}   ›"

            p.setPen(sub)
            p.setFont(font(22))

            avail = rect.width() - S(360) - pad
            text = QFontMetrics(font(22)).elidedText(
                text, Qt.TextElideMode.ElideMiddle, int(avail)
            )

            p.drawText(
                QRectF(right - avail, rect.top(), avail, rect.height()),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                text,
            )