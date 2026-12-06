"""Opening animation, calm like webOS: slow fades, a thin loading ring, and a
long eased split of the screen from the centre to the top and bottom.

    curtain = Curtain(parent_widget, "LIVING ROOM")
    curtain.finish()        # call when ready; it opens once the minimum time has passed

Smoothness: the curtain is fully opaque while it plays, so Qt never redraws the
page underneath. When it opens, one picture of the page is taken and the panels
part over that picture.
"""

from PySide6.QtCore import QElapsedTimer, QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .theme import S, font

MIN_MS = 3200           # shortest time before the screen opens
OPEN_MS = 1800          # the screen splits open
CYCLE_MS = 2000         # one grow-and-shrink of the ring


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _bezier(x1: float, y1: float, x2: float, y2: float):
    """CSS-style cubic-bezier easing."""
    def point(a, b, s):
        return 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s ** 2 * b + s ** 3

    def ease(x: float) -> float:
        x = _clamp(x)
        lo, hi = 0.0, 1.0
        for _ in range(24):
            mid = (lo + hi) / 2
            if point(x1, x2, mid) < x:
                lo = mid
            else:
                hi = mid
        return point(y1, y2, (lo + hi) / 2)

    return ease


_soft_out = _bezier(0.16, 1.0, 0.3, 1.0)        # fades and settling
_in_out = _bezier(0.65, 0.0, 0.35, 1.0)         # the screen opening
_sweep = _bezier(0.4, 0.0, 0.2, 1.0)            # the ring


def _alpha(color: QColor, value: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(_clamp(value))
    return c


class Curtain(QWidget):

    done = Signal()

    def __init__(self, parent, title, accent=None, min_ms=MIN_MS, caption="",
                 snapshot=True):
        super().__init__(parent)
        self.title = title
        self.caption = caption
        self.accent = accent or QColor(255, 255, 255)
        self.min_ms = max(min_ms, MIN_MS)
        self.bg = QColor(11, 12, 15)
        self.use_snapshot = snapshot
        self._shot = None

        self._ready = False
        self._failed = False
        self._finished = False
        self._started = False
        self._open_at = None

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Opaque: Qt does not redraw anything underneath on every frame.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.raise_()
        self.show()

    # Control
    def finish(self) -> None:
        """Ready: open as soon as the minimum time has passed."""
        self._ready = True

    def fail(self, message: str) -> None:
        self._failed = True
        self.caption = message

    def recover(self) -> None:
        self._failed = False
        self.caption = ""

    # Qt
    def showEvent(self, event):
        super().showEvent(event)
        if not self._started:
            self._started = True
            self._clock.restart()

    def eventFilter(self, obj, event):
        if obj is self.parent() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parent().rect())
            self.raise_()
        return False

    def _begin_open(self, t: int) -> None:
        if self.use_snapshot:
            # One picture of the page, taken with the curtain out of the way.
            # Nothing is painted in between, so there is no flicker.
            parent = self.parent()
            self.hide()
            self._shot = parent.grab()
            self.show()
            self.raise_()
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self._open_at = t

    def _tick(self) -> None:
        t = self._clock.elapsed()

        if (self._ready and not self._failed and self._open_at is None
                and t >= self.min_ms):
            self._begin_open(t)
            t = self._clock.elapsed()

        if self._open_at is not None and t - self._open_at >= OPEN_MS:
            if not self._finished:
                self._finished = True
                self._timer.stop()
                self.hide()
                self._shot = None
                self.done.emit()
                self.deleteLater()
            return

        self.update()

    # Drawing
    def paintEvent(self, event):
        t = self._clock.elapsed()
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2

        open_p = 0.0
        if self._open_at is not None:
            open_p = _clamp((t - self._open_at) / OPEN_MS)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # The page, frozen, behind the two panels.
        if self._shot is not None:
            p.drawPixmap(self.rect(), self._shot)
        elif self._open_at is None:
            p.fillRect(self.rect(), self.bg)

        # Two panels that part slowly from the centre to the top and bottom.
        panel = cy * (1 - _in_out(open_p))
        p.fillRect(QRectF(0, 0, w, panel + 1), self.bg)
        p.fillRect(QRectF(0, h - panel - 1, w, panel + 1), self.bg)

        if open_p > 0:
            fade = (1 - open_p) ** 2 * 0.4
            p.setPen(QPen(_alpha(QColor(255, 255, 255), fade), S(1.5)))
            p.drawLine(QPointF(0, panel), QPointF(w, panel))
            p.drawLine(QPointF(0, h - panel), QPointF(w, h - panel))

        # Content fades away gently as the screen starts to open.
        content = 1 - _soft_out(_clamp(open_p / 0.35))
        if content <= 0:
            return

        # Title: a slow fade in with a very small settle.
        tp = _soft_out(_clamp((t - 300) / 1800))
        scale = 0.94 + 0.06 * tp
        p.save()
        p.translate(cx, cy - S(60))
        p.scale(scale, scale)
        title_font = font(44, QFont.Weight.Light)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, S(14))
        p.setFont(title_font)
        p.setPen(_alpha(QColor(255, 255, 255), content * tp))
        p.drawText(QRectF(-w / 2, -S(45), w, S(90)),
                   int(Qt.AlignmentFlag.AlignCenter), self.title)
        p.restore()

        # Thin loading ring: fades in, then sweeps slowly.
        rp = _soft_out(_clamp((t - 1000) / 1400))
        if rp > 0:
            size = S(54) * (0.85 + 0.15 * rp)
            width = S(3)
            ring = QRectF(cx - size / 2, cy + S(50) - size / 2, size, size)
            ring = ring.adjusted(width, width, -width, -width)
            vis = content * rp

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_alpha(QColor(255, 255, 255), vis * 0.12), width))
            p.drawEllipse(ring)

            # Head and tail of the arc ease at different moments, so it
            # stretches and shrinks while the ring keeps turning.
            local = max(0, t - 1000)
            c = (local % CYCLE_MS) / CYCLE_MS
            n = local // CYCLE_MS
            head = _sweep(c / 0.75)
            tail = _sweep((c - 0.25) / 0.75)
            sweep = max((head - tail) * 360, 4)
            start = tail * 360 + n * 90 + local * 0.09

            arc = QPen(_alpha(self.accent, vis), width)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(ring, int((90 - start) * 16), int(-sweep * 16))

        # Only shown when something goes wrong.
        if self.caption:
            cap_font = font(15, QFont.Weight.Medium)
            cap_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, S(3))
            p.setFont(cap_font)
            p.setPen(_alpha(QColor(170, 175, 185), content))
            p.drawText(QRectF(0, cy + S(100), w, S(40)),
                       int(Qt.AlignmentFlag.AlignCenter), self.caption)