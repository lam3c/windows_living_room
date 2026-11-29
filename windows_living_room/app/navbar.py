"""Top navigation bar, drawn as an overlay on top of the page (Google TV style)."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme
from .theme import S, font

TABS = ["For you", "Movies", "Series", "Live", "Music", "Games", "Apps", "Library"]
# focus order: 0 = search, 1..8 = tabs, 9 = settings, 10 = profile
SEARCH, SETTINGS, PROFILE = 0, len(TABS) + 1, len(TABS) + 2
COUNT = len(TABS) + 3


class NavBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(S(96))
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.index = 1          # focused entry
        self.selected = 0       # shown tab (0..len(TABS)-1)
        self.focused = False
        self.bg = 0.0           # 0 = transparent over hero, 1 = solid
        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.valueChanged.connect(self._on_t)
        self._clock = QTimer(self, interval=20000)
        self._clock.timeout.connect(self.update)
        self._clock.start()

    def _on_t(self, v):
        self._t = float(v)
        self.update()

    def set_bg(self, v: float) -> None:
        v = max(0.0, min(1.0, v))
        if abs(v - self.bg) > 0.01:
            self.bg = v
            self.update()

    def set_focused(self, on: bool) -> None:
        if on == self.focused:
            return
        self.focused = on
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def move(self, delta: int) -> None:
        self.index = max(0, min(COUNT - 1, self.index + delta))
        if 1 <= self.index <= len(TABS):
            self.selected = self.index - 1
        self.update()

    # layout ---------------------------------------------------------------
    def _rects(self):
        d = S(52)
        y = (self.height() - d) / 2
        rects = {SEARCH: QRectF(S(80), y, d, d)}
        fm = QFontMetrics(font(21, QFont.Weight.DemiBold))
        x = S(80) + d + S(22)
        for i, name in enumerate(TABS):
            w = fm.horizontalAdvance(name) + S(52)
            rects[i + 1] = QRectF(x, y, w, d)
            x += w + S(4)
        rects[PROFILE] = QRectF(self.width() - S(80) - d, y, d, d)
        rects[SETTINGS] = QRectF(rects[PROFILE].left() - S(14) - d, y, d, d)
        return rects

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(11, 12, 15, int(150 + 105 * self.bg)))
        grad.setColorAt(0.8, QColor(11, 12, 15, int(250 * self.bg)))
        grad.setColorAt(1.0, QColor(11, 12, 15, int(250 * self.bg)))
        p.fillRect(self.rect(), grad)

        rects = self._rects()
        for i, r in rects.items():
            is_focus = self.focused and i == self.index
            is_sel = 1 <= i <= len(TABS) and (i - 1) == self.selected
            fg = QColor(15, 15, 20) if is_focus else (
                theme.TEXT if (is_sel or i in (SEARCH, SETTINGS)) else QColor(170, 176, 188))
            if is_focus:
                c = QColor(255, 255, 255, int(240 * self._t))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            elif is_sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 38))
                p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

            if i == SEARCH:
                self._icon_search(p, r, fg)
            elif i == SETTINGS:
                self._icon_gear(p, r, fg)
            elif i == PROFILE:
                self._avatar(p, r, is_focus)
            else:
                p.setPen(fg)
                p.setFont(font(21, QFont.Weight.DemiBold if (is_sel or is_focus) else QFont.Weight.Medium))
                p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), TABS[i - 1])

        # clock
        p.setPen(QColor(215, 219, 227))
        p.setFont(font(22, QFont.Weight.DemiBold))
        txt = time.strftime("%H:%M")
        cr = QRectF(rects[SETTINGS].left() - S(130), rects[SETTINGS].top(), S(110), rects[SETTINGS].height())
        p.drawText(cr, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), txt)

    # icons ----------------------------------------------------------------
    def _icon_search(self, p, r, fg):
        c = r.center()
        rad = r.width() * 0.17
        pen = QPen(fg, max(2, S(3)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        o = QPointF(c.x() - rad * 0.3, c.y() - rad * 0.3)
        p.drawEllipse(o, rad, rad)
        p.drawLine(QPointF(o.x() + rad * 0.72, o.y() + rad * 0.72),
                   QPointF(o.x() + rad * 1.65, o.y() + rad * 1.65))

    def _icon_gear(self, p, r, fg):
        c = r.center()
        R = r.width() * 0.25
        pen = QPen(fg, max(2, S(3)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, R * 0.62, R * 0.62)
        for k in range(8):
            a = k * math.tau / 8
            p.drawLine(QPointF(c.x() + math.cos(a) * R * 0.95, c.y() + math.sin(a) * R * 0.95),
                       QPointF(c.x() + math.cos(a) * R * 1.3, c.y() + math.sin(a) * R * 1.3))

    def _avatar(self, p, r, focus):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.ACCENT)
        rr = r.adjusted(5, 5, -5, -5)
        p.drawEllipse(rr)
        if focus:
            p.setPen(QPen(QColor(255, 255, 255), max(2, S(3))))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r.adjusted(1, 1, -1, -1))
        p.setPen(QColor(255, 255, 255))
        p.setFont(font(22, QFont.Weight.Bold))
        p.drawText(rr, int(Qt.AlignmentFlag.AlignCenter), "L")