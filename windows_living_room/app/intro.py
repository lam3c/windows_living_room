"""Startup, shutdown and loading animations, calm like webOS.

Opening and closing the app use the logo animation:

    LogoOpening(window)         plays the logo animation, then WAITS on the logo
                                until you call finish() (the app is ready), then
                                the screen swipes open from the centre to the top
                                and bottom and the widget removes itself.

    LogoClosing(window)         the screen swipes closed over the app, then the
                                logo animation plays backwards, then done is emitted.

The logo animation itself: a thin line is drawn at the centre, the Windows logo
slides out of it to the left while the name slides out of it to the right, and
the line melts away.

Web apps (YouTube, Netflix, ...) keep using Curtain, the loading screen that
shows the app's round icon and a thin ring:

    Curtain(parent_widget, "NETFLIX", icon=pixmap)
    curtain.finish()        # call when ready; it opens once the minimum time has passed
"""

from PySide6.QtCore import QElapsedTimer, QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from .theme import S, font

BG = QColor(11, 12, 15)

# How the screen opens once everything is ready.
#   True  = the screen splits open from the centre to the top and bottom.
#   False = a gentle fade into the app (no sliding).
SWIPE_OPEN_STARTUP = False   # when Windows Living Room itself starts
SWIPE_OPEN_APPS = False      # when an app such as YouTube has loaded
FADE_OPEN_MS = 900           # length of the fade

# Web-app loading screen (Curtain)
MIN_MS = 3200           # shortest time before the screen opens
OPEN_MS = 1800          # the screen splits open
CYCLE_MS = 2000         # one grow-and-shrink of the ring
ICON_SIZE = 170         # diameter of the round app icon (at 1080p)

# Logo animation
LOGO_TEXT = "Windows TV"
LOGO_PLAY_MS = 2600     # line, logo and name come out
LOGO_BACK_MS = 2200     # the same, backwards (closing)
HOLD_MS = 500           # the finished logo stays this long before the screen opens
READY_TIMEOUT_MS = 15000  # open anyway if the app is never reported ready
CLOSE_MS = 1500         # the screen swipes closed (closing)
END_PAUSE_MS = 350      # a short rest on the empty screen before the app quits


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
_in_out = _bezier(0.65, 0.0, 0.35, 1.0)         # the screen opening and closing
_sweep = _bezier(0.4, 0.0, 0.2, 1.0)            # the ring


def _alpha(color: QColor, value: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(_clamp(value))
    return c


def _fills_square(pixmap) -> bool:
    """True when the icon has a solid background (all four corners opaque)."""
    image = pixmap.toImage()
    w, h = image.width(), image.height()
    if w <= 4 or h <= 4:
        return False
    corners = ((1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2))
    return all(image.pixelColor(x, y).alpha() > 240 for x, y in corners)


# ---------------------------------------------------------------------------
# The logo animation
# ---------------------------------------------------------------------------

def _draw_logo_mark(p: QPainter, size: float) -> None:
    """Four panes, in the style of the Windows start-menu logo."""
    gap = S(7)
    pane = (size - gap) / 2

    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#5fd0ff"))
    gradient.setColorAt(1.0, QColor("#0a78d7"))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)

    radius = S(4)
    for row in range(2):
        for col in range(2):
            p.drawRoundedRect(
                QRectF(col * (pane + gap), row * (pane + gap), pane, pane),
                radius, radius)


def _paint_logo(p: QPainter, w: float, h: float, prog: float, alpha: float,
                text: str) -> None:
    """Draw the line, the logo and the name at progress 'prog'.

    prog 0 = nothing on screen, prog 1 = finished (logo and name side by side,
    centred on the screen, no line). Opening plays 0 -> 1, closing plays 1 -> 0.
    """
    if alpha <= 0:
        return

    cx, cy = w / 2, h / 2

    line_grow = _soft_out(_clamp(prog / 0.2))                  # the line is drawn
    emerge = _in_out(_clamp((prog - 0.18) / 0.52))             # logo and name slide out
    line_gone = _in_out(_clamp((prog - 0.66) / 0.24))          # the line melts away

    logo = S(120)
    gap = S(48)

    name_font = font(60, QFont.Weight.Light)
    name_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, S(2))
    name_w = QFontMetrics(name_font).horizontalAdvance(text) + S(6)

    # The line starts exactly at the screen centre and drifts a little to the
    # left while things come out of it, so that in the end the logo and the
    # name together are centred on the screen.
    line_x = cx + emerge * (logo - name_w) / 2
    logo_x = line_x - emerge * (gap / 2 + logo)
    name_x = line_x - name_w + emerge * (name_w + gap / 2)

    p.save()
    p.setOpacity(_clamp(alpha))

    # 1. The vertical line, drawn from its middle outwards.
    half = S(120) * line_grow * (1 - line_gone)
    if half > 0.5:
        pen = QPen(QColor(255, 255, 255, 235), max(2.0, S(2.5)))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(line_x, cy - half), QPointF(line_x, cy + half))

    # 2. The logo only exists to the left of the line.
    p.save()
    p.setClipRect(QRectF(0, 0, line_x, h))
    p.translate(logo_x, cy - logo / 2)
    _draw_logo_mark(p, logo)
    p.restore()

    # 3. The name only exists to the right of the line.
    p.save()
    p.setClipRect(QRectF(line_x, 0, w - line_x, h))
    p.setFont(name_font)
    p.setPen(QColor(255, 255, 255))
    p.drawText(QRectF(name_x, cy - S(60), name_w + S(20), S(120)),
               int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
               text)
    p.restore()

    p.restore()


class _Overlay(QWidget):
    """Full-window overlay with a 16 ms clock that starts at the first painted frame.

    Starting the clock at the first frame (not at creation) keeps the animation
    from losing its first seconds while the window is still being built.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self._started = False
        self._finished = False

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

    def eventFilter(self, obj, event):
        if obj is self.parent() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parent().rect())
            self.raise_()
        return False

    def _elapsed(self) -> int:
        """Milliseconds since the first painted frame."""
        if not self._started:
            self._started = True
            self._clock.restart()
        return self._clock.elapsed()

    def _tick(self) -> None:           # overridden
        pass


class LogoOpening(_Overlay):
    """Opening: logo animation, wait until the app is ready, then swipe open.

        logo = LogoOpening(window)
        ...                          # the app loads underneath
        logo.finish()                # the app is ready
        logo.done.connect(...)       # emitted when the screen is fully open

    The widget removes itself when it is done.
    """

    done = Signal()

    def __init__(self, parent, text=LOGO_TEXT):
        super().__init__(parent)
        self.text = text
        self._ready = False
        self._open_at = None
        self._shot = None

        # Opaque: Qt does not repaint the app underneath while the logo plays.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def finish(self) -> None:
        """The app is ready: swipe open as soon as the logo has played."""
        self._ready = True

    def _open_ms(self) -> int:
        return OPEN_MS if SWIPE_OPEN_STARTUP else FADE_OPEN_MS

    def _begin_open(self, t: int) -> None:
        # One picture of the app, taken with this overlay out of the way.
        # Nothing is painted in between, so there is no flicker.
        parent = self.parent()
        self.hide()
        self._shot = parent.grab()
        self.show()
        self.raise_()
        self._open_at = t

    def _tick(self) -> None:
        if not self._started:
            return

        t = self._clock.elapsed()

        if self._open_at is None:
            waited = t - LOGO_PLAY_MS
            if (self._ready and waited >= HOLD_MS) or waited >= READY_TIMEOUT_MS:
                self._begin_open(t)
                t = self._clock.elapsed()

        if self._open_at is not None and t - self._open_at >= self._open_ms():
            if not self._finished:
                self._finished = True
                self._timer.stop()
                self.hide()
                self._shot = None
                self.done.emit()
                self.deleteLater()          # the animation widget is removed
            return

        self.update()

    def paintEvent(self, event):
        t = self._elapsed()
        w, h = self.width(), self.height()
        cy = h / 2

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        open_p = 0.0
        if self._open_at is not None:
            open_p = _clamp((t - self._open_at) / self._open_ms())

        # The app, frozen, behind the cover once the screen starts to open.
        if self._shot is not None:
            p.drawPixmap(self.rect(), self._shot)
        else:
            p.fillRect(self.rect(), BG)

        if SWIPE_OPEN_STARTUP:
            # Two panels that part slowly from the centre to the top and bottom.
            panel = cy * (1 - _in_out(open_p))
            p.fillRect(QRectF(0, 0, w, panel + 1), BG)
            p.fillRect(QRectF(0, h - panel - 1, w, panel + 1), BG)

            if open_p > 0:
                fade = (1 - open_p) ** 2 * 0.4
                p.setPen(QPen(_alpha(QColor(255, 255, 255), fade), S(1.5)))
                p.drawLine(QPointF(0, panel), QPointF(w, panel))
                p.drawLine(QPointF(0, h - panel), QPointF(w, h - panel))
        else:
            # No sliding: the cover simply melts away and the app appears.
            p.setOpacity(1 - _in_out(open_p))
            p.fillRect(self.rect(), BG)
            p.setOpacity(1.0)

        # The logo plays, rests, and fades gently as the screen opens.
        content = 1 - _soft_out(_clamp(open_p / 0.35))
        _paint_logo(p, w, h, _clamp(t / LOGO_PLAY_MS), content, self.text)


class LogoClosing(_Overlay):
    """Closing: the screen swipes closed over the app, then the logo animation
    plays backwards (name and logo slide into the line, which disappears).

        closing = LogoClosing(window)
        closing.done.connect(QApplication.quit)
    """

    done = Signal()

    def __init__(self, parent, text=LOGO_TEXT):
        super().__init__(parent)
        self.text = text
        # Not opaque: while the screen closes, the app stays visible in the gap.
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def _tick(self) -> None:
        if not self._started:
            return

        t = self._clock.elapsed()

        if t >= CLOSE_MS + LOGO_BACK_MS + END_PAUSE_MS:
            if not self._finished:
                self._finished = True
                self._timer.stop()
                self.update()
                self.done.emit()
            return

        self.update()

    def paintEvent(self, event):
        t = self._elapsed()
        w, h = self.width(), self.height()
        cy = h / 2

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        if t < CLOSE_MS:
            # Two panels meet in the centre (the opening, in reverse).
            close_p = t / CLOSE_MS
            panel = cy * _in_out(close_p)
            p.fillRect(QRectF(0, 0, w, panel + 1), BG)
            p.fillRect(QRectF(0, h - panel - 1, w, panel + 1), BG)
                       
            seam = close_p ** 2 * 0.4
            p.setPen(QPen(_alpha(QColor(255, 255, 255), seam), S(1.5)))
            p.drawLine(QPointF(0, panel), QPointF(w, panel))
            p.drawLine(QPointF(0, h - panel), QPointF(w, h - panel))
            return
        
        # The screen is closed: a short rest on the empty screen, then the app quits.
        p.fillRect(self.rect(), BG)


# ---------------------------------------------------------------------------
# Web-app loading screen
# ---------------------------------------------------------------------------

class Curtain(QWidget):

    done = Signal()

    def __init__(self, parent, title, accent=None, min_ms=MIN_MS, caption="",
                 snapshot=True, icon=None):
        super().__init__(parent)
        self.title = title
        self.caption = caption
        self.accent = accent or QColor(255, 255, 255)
        self.min_ms = max(min_ms, MIN_MS)
        self.bg = BG
        self.use_snapshot = snapshot
        self._shot = None

        self._icon = None
        self._icon_opaque = False
        self.set_icon(icon)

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

    def _open_ms(self) -> int:
        return OPEN_MS if SWIPE_OPEN_APPS else FADE_OPEN_MS

    # Control
    def set_icon(self, pixmap) -> None:
        """Show this round icon instead of the title (None goes back to the title)."""
        if pixmap is None or pixmap.isNull():
            self._icon = None
            self._icon_opaque = False
        else:
            self._icon = pixmap
            self._icon_opaque = _fills_square(pixmap)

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

        if self._open_at is not None and t - self._open_at >= self._open_ms():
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
    def _draw_round_icon(self, p: QPainter, cx: float, cy: float,
                         size: float, opacity: float) -> None:
        """The app icon as a circle, with a faint rim."""
        circle = QRectF(cx - size / 2, cy - size / 2, size, size)

        p.save()
        p.setOpacity(_clamp(opacity))
        p.setPen(Qt.PenStyle.NoPen)

        if self._icon_opaque:
            side = int(round(size))
            scaled = self._icon.scaled(
                side, side,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            brush = QBrush(scaled)
            brush.setTransform(QTransform.fromTranslate(circle.x(), circle.y()))
            p.setBrush(brush)
            p.drawEllipse(circle)
        else:
            gradient = QLinearGradient(circle.topLeft(), circle.bottomRight())
            gradient.setColorAt(0.0, QColor("#323744"))
            gradient.setColorAt(1.0, QColor("#171a21"))
            p.setBrush(gradient)
            p.drawEllipse(circle)

            box = size * 0.56
            scale = box / max(self._icon.width(), self._icon.height())
            dw = self._icon.width() * scale
            dh = self._icon.height() * scale
            p.drawPixmap(QRectF(cx - dw / 2, cy - dh / 2, dw, dh),
                         self._icon, QRectF(self._icon.rect()))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), max(1.0, S(2))))
        p.drawEllipse(circle)
        p.restore()

    def paintEvent(self, event):
        t = self._clock.elapsed()
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2

        open_p = 0.0
        if self._open_at is not None:
            open_p = _clamp((t - self._open_at) / self._open_ms())

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # The page, frozen, behind the cover.
        if self._shot is not None:
            p.drawPixmap(self.rect(), self._shot)
        elif self._open_at is None:
            p.fillRect(self.rect(), self.bg)

        if SWIPE_OPEN_APPS:
            # Two panels that part slowly from the centre to the top and bottom.
            panel = cy * (1 - _in_out(open_p))
            p.fillRect(QRectF(0, 0, w, panel + 1), self.bg)
            p.fillRect(QRectF(0, h - panel - 1, w, panel + 1), self.bg)

            if open_p > 0:
                fade = (1 - open_p) ** 2 * 0.4
                p.setPen(QPen(_alpha(QColor(255, 255, 255), fade), S(1.5)))
                p.drawLine(QPointF(0, panel), QPointF(w, panel))
                p.drawLine(QPointF(0, h - panel), QPointF(w, h - panel))
        else:
            # No sliding: the cover simply melts away and the page appears.
            p.setOpacity(1 - _in_out(open_p))
            p.fillRect(self.rect(), self.bg)
            p.setOpacity(1.0)

        # Content fades away gently as the screen starts to open.
        content = 1 - _soft_out(_clamp(open_p / 0.35))
        if content <= 0:
            return

        has_icon = self._icon is not None

        # Where the ring and the message sit (lower when an icon is shown).
        ring_y = cy + (S(105) if has_icon else S(50))
        caption_y = cy + (S(155) if has_icon else S(100))

        # Title or icon: a slow fade in with a very small settle.
        tp = _soft_out(_clamp((t - 300) / 1800))
        scale = 0.94 + 0.06 * tp

        if has_icon:
            self._draw_round_icon(
                p, cx, cy - S(40), S(ICON_SIZE) * scale, content * tp)
        else:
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
            ring = QRectF(cx - size / 2, ring_y - size / 2, size, size)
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
            p.drawText(QRectF(0, caption_y, w, S(40)),
                       int(Qt.AlignmentFlag.AlignCenter), self.caption)