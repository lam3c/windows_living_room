"""Custom-painted widgets for the Music page, in the Living Room design language:
CoverArt, SeekBar, IconButton, VolumeBar, TrackList, SearchField, ElidedLabel, KbPill."""

import math

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QLineEdit, QSizePolicy, QWidget

from .. import theme
from ..artwork import make_art
from ..theme import S, font, mix
from ..widgets import PillButton, _Animated, _draw_ring

DARK = QColor(15, 15, 20)


def fmt_time(ms: float) -> str:
    seconds = max(0, int(ms // 1000))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


# ------------------------------------------------------------------- cover pixmaps

_pm_cache: dict = {}


def track_pixmap(track, px: int, show_title: bool = False) -> QPixmap | None:
    """Square cover for 'track': its own artwork, or a generated one in the app's style."""
    if track is None:
        return None

    if track.artwork:
        key = (track.art_key or id(track.artwork), px)
    else:
        label = track.album if track.has_album else track.title
        key = ("gen", track.artist, label, px, show_title)

    pm = _pm_cache.get(key)
    if pm is not None:
        return pm

    if track.artwork:
        img = QImage.fromData(track.artwork)
        if not img.isNull():
            side = min(img.width(), img.height())
            img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
            pm = QPixmap.fromImage(
                img.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
            )

    if pm is None:
        label = track.album if track.has_album else track.title
        pm = make_art(label, px, px, seed=f"{track.artist}|{label}", show_title=show_title)

    if len(_pm_cache) > 700:
        _pm_cache.clear()
    _pm_cache[key] = pm
    return pm


def draw_rounded_pixmap(p: QPainter, rect: QRectF, pm: QPixmap, radius: float) -> None:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.save()
    p.setClipPath(path)
    p.drawPixmap(rect.toRect(), pm)
    p.restore()


# --------------------------------------------------------------- keyboard focus mixin

class _KbMixin:
    """Mouse hover and keyboard focus both drive the same focus animation."""

    def _kb_init(self):
        self._hover = False
        self._kb = False

    def _sync_focus(self):
        self.set_focused(self._hover or self._kb)

    def set_kb(self, on: bool) -> None:
        self._kb = bool(on)
        self._sync_focus()

    def enterEvent(self, event):
        self._hover = True
        self._sync_focus()
        QWidget.enterEvent(self, event)

    def leaveEvent(self, event):
        self._hover = False
        self._sync_focus()
        QWidget.leaveEvent(self, event)


class _Focusable(_KbMixin, _Animated):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._kb_init()


class KbPill(_KbMixin, PillButton):
    def __init__(self, text, primary=False, icon="", parent=None):
        super().__init__(text, primary=primary, icon=icon, parent=parent)
        self._kb_init()


# ---------------------------------------------------------------------- small labels

class ElidedLabel(QWidget):
    """Single-line text that elides with '…' instead of resizing the layout."""

    def __init__(self, text="", size=20, weight=QFont.Weight.Normal, color="#ffffff",
                 align=Qt.AlignmentFlag.AlignHCenter, letter_spacing=0.0, parent=None):
        super().__init__(parent)
        self._text = text
        self._font = font(size, weight)
        if letter_spacing:
            self._font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, S(letter_spacing))
        self._color = QColor(color)
        self._align = align
        self.setFixedHeight(QFontMetrics(self._font).height() + S(6))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def setText(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(self._font)
        p.setPen(self._color)
        text = QFontMetrics(self._font).elidedText(
            self._text, Qt.TextElideMode.ElideRight, self.width()
        )
        p.drawText(self.rect(), int(self._align | Qt.AlignmentFlag.AlignVCenter), text)


# ------------------------------------------------------------------------- cover art

class CoverArt(QWidget):
    """Large rounded album cover with a soft shadow and a crossfade between songs."""

    PAD = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pm = None
        self._prev = None
        self._fade = 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_fade)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(S(240))

    def _on_fade(self, value):
        self._fade = float(value)
        self.update()

    def set_track(self, track) -> None:
        self._prev = self._pm
        self._pm = track_pixmap(track, S(760), show_title=True)
        self._anim.stop()
        self._anim.start()

    def _cover_rect(self) -> QRectF:
        pad = S(self.PAD)
        side = max(0, min(self.width() - 2 * pad, self.height() - 2 * pad))
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def _paint_item(self, p, pm, rect, radius, opacity):
        p.setOpacity(opacity)
        if pm is not None:
            draw_rounded_pixmap(p, rect, pm, radius)
        else:
            self._paint_placeholder(p, rect, radius)
        p.setOpacity(1.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = self._cover_rect()
        if rect.width() < 4:
            return
        radius = S(28)

        # soft drop shadow
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(1, 10):
            p.setBrush(QColor(0, 0, 0, 15))
            grow = i * S(3)
            p.drawRoundedRect(
                rect.adjusted(-grow, -grow + S(18), grow, grow + S(18)),
                radius + grow, radius + grow,
            )

        if self._fade < 1.0:
            self._paint_item(p, self._prev, rect, radius, 1.0)
        self._paint_item(p, self._pm, rect, radius, self._fade)

        # hairline edge
        edge = QColor(255, 255, 255, 28)
        p.setPen(QPen(edge, max(1, S(1.5))))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)

    def _paint_placeholder(self, p, rect, radius):
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        g.setColorAt(0.0, QColor("#2a2e39"))
        g.setColorAt(1.0, QColor("#15171d"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(rect, radius, radius)

        # music note
        s = rect.width() * 0.17
        c = rect.center()
        p.setBrush(QColor(255, 255, 255, 70))
        h1 = QPointF(c.x() - s * 0.7, c.y() + s * 0.75)
        h2 = QPointF(c.x() + s * 0.9, c.y() + s * 0.45)
        p.drawEllipse(h1, s * 0.42, s * 0.31)
        p.drawEllipse(h2, s * 0.42, s * 0.31)
        sw = s * 0.11
        top = c.y() - s * 0.95
        x1 = h1.x() + s * 0.42 - sw
        x2 = h2.x() + s * 0.42 - sw
        p.drawRect(QRectF(x1, top, sw, h1.y() - top))
        p.drawRect(QRectF(x2, top - s * 0.25, sw, h2.y() - top + s * 0.25))
        p.drawPolygon(QPolygonF([
            QPointF(x1, top), QPointF(x2 + sw, top - s * 0.25),
            QPointF(x2 + sw, top - s * 0.25 + s * 0.32), QPointF(x1, top + s * 0.32),
        ]))


# ---------------------------------------------------------------------------- seek bar

class SeekBar(_Focusable):
    seek_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pos = 0
        self._dur = 0
        self._dragging = False
        self._drag_pos = 0
        self.setFixedHeight(S(62))
        self.setMinimumWidth(S(200))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_position(self, ms: int) -> None:
        if not self._dragging:
            self._pos = max(0, ms)
            self.update()

    def set_duration(self, ms: int) -> None:
        self._dur = max(0, ms)
        self.update()

    def _bounds(self):
        m = S(8)
        return m, self.width() - m

    def _frac(self) -> float:
        if self._dur <= 0:
            return 0.0
        pos = self._drag_pos if self._dragging else self._pos
        return max(0.0, min(1.0, pos / self._dur))

    def _ms_at(self, x: float) -> int:
        x0, x1 = self._bounds()
        if x1 <= x0 or self._dur <= 0:
            return 0
        return int(max(0.0, min(1.0, (x - x0) / (x1 - x0))) * self._dur)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self._t
        x0, x1 = self._bounds()
        cy = S(16)
        h = S(6) + S(4) * t
        frac = self._frac()

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 48))
        p.drawRoundedRect(QRectF(x0, cy - h / 2, x1 - x0, h), h / 2, h / 2)

        if frac > 0:
            p.setBrush(QColor(255, 255, 255, 240))
            p.drawRoundedRect(QRectF(x0, cy - h / 2, (x1 - x0) * frac, h), h / 2, h / 2)

        if t > 0.02 or self._dragging:
            kx = x0 + (x1 - x0) * frac
            r = S(8) + S(3) * t
            ring = QColor(theme.ACCENT)
            ring.setAlphaF(max(t, 0.9 if self._dragging else 0.0))
            p.setBrush(QColor(255, 255, 255))
            p.setPen(QPen(ring, max(2, S(3))))
            p.drawEllipse(QPointF(kx, cy), r, r)

        pos = self._drag_pos if self._dragging else self._pos
        p.setFont(font(17, QFont.Weight.DemiBold))
        p.setPen(theme.MUTED)
        rect_l = QRectF(x0, S(32), S(160), S(26))
        rect_r = QRectF(x1 - S(160), S(32), S(160), S(26))
        p.drawText(rect_l, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   fmt_time(pos))
        p.drawText(rect_r, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                   fmt_time(self._dur) if self._dur else "–:––")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dur > 0:
            self._dragging = True
            self._drag_pos = self._ms_at(event.position().x())
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._drag_pos = self._ms_at(event.position().x())
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._pos = self._ms_at(event.position().x())
            self.seek_requested.emit(self._pos)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)


# --------------------------------------------------------------------- transport buttons

class IconButton(_Focusable):
    """Round transport button with a vector icon.

    kind: play | pause | stop | next | prev | shuffle | repeat | repeat_one
    """

    def __init__(self, kind: str, diameter: float = 64, primary: bool = False, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.primary = primary
        self.active = False
        self.d = S(diameter)
        self.M = S(11)
        self.setFixedSize(self.d + 2 * self.M, self.d + 2 * self.M)

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self.update()

    def set_active(self, on: bool) -> None:
        if on != self.active:
            self.active = on
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self._t
        grow = S(4) * t
        rect = QRectF(self.M - grow, self.M - grow, self.d + 2 * grow, self.d + 2 * grow)

        if self.primary:
            bg = mix(QColor(255, 255, 255, 238), QColor(255, 255, 255), t)
            fg = DARK
        else:
            bg = mix(QColor(255, 255, 255, 30), QColor(255, 255, 255), t)
            fg = theme.ACCENT if self.active else mix(QColor(222, 226, 234), DARK, t)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawEllipse(rect)

        if t > 0:
            ring = QColor(theme.ACCENT)
            ring.setAlphaF(t)
            p.setPen(QPen(ring, max(2, S(3))))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(rect.adjusted(-1, -1, 1, 1))

        unit = rect.width() * (0.30 if self.primary else 0.27)
        p.save()
        p.translate(rect.center())
        p.scale(unit, unit)
        self._icon(p, fg)
        p.restore()

    # Icons are drawn in a [-1, 1] unit square.
    def _icon(self, p: QPainter, fg: QColor) -> None:
        k = self.kind
        fill = lambda: (p.setPen(Qt.PenStyle.NoPen), p.setBrush(fg))
        line = lambda: (
            p.setPen(QPen(fg, 0.2, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)),
            p.setBrush(Qt.BrushStyle.NoBrush),
        )

        if k == "play":
            fill()
            p.drawPolygon(QPolygonF([QPointF(-0.5, -0.95), QPointF(-0.5, 0.95), QPointF(1.0, 0)]))

        elif k == "pause":
            fill()
            p.drawRoundedRect(QRectF(-0.72, -0.9, 0.48, 1.8), 0.12, 0.12)
            p.drawRoundedRect(QRectF(0.24, -0.9, 0.48, 1.8), 0.12, 0.12)

        elif k == "stop":
            fill()
            p.drawRoundedRect(QRectF(-0.78, -0.78, 1.56, 1.56), 0.2, 0.2)

        elif k in ("next", "prev"):
            fill()
            sign = 1 if k == "next" else -1
            p.drawPolygon(QPolygonF([
                QPointF(sign * -0.9, -0.85), QPointF(sign * -0.9, 0.85), QPointF(sign * 0.5, 0),
            ]))
            bar_x = 0.6 if k == "next" else -0.9
            p.drawRoundedRect(QRectF(bar_x, -0.85, 0.3, 1.7), 0.08, 0.08)

        elif k == "shuffle":
            line()
            a = QPainterPath()
            a.moveTo(-1.0, 0.6)
            a.cubicTo(-0.2, 0.6, -0.15, -0.6, 0.55, -0.6)
            b = QPainterPath()
            b.moveTo(-1.0, -0.6)
            b.cubicTo(-0.2, -0.6, -0.15, 0.6, 0.55, 0.6)
            p.drawPath(a)
            p.drawPath(b)
            fill()
            p.drawPolygon(QPolygonF([QPointF(0.45, -1.0), QPointF(0.45, -0.2), QPointF(1.05, -0.6)]))
            p.drawPolygon(QPolygonF([QPointF(0.45, 0.2), QPointF(0.45, 1.0), QPointF(1.05, 0.6)]))

        elif k in ("repeat", "repeat_one"):
            line()
            top = QPainterPath()
            top.moveTo(-1.0, 0.15)
            top.lineTo(-1.0, -0.15)
            top.quadTo(-1.0, -0.65, -0.5, -0.65)
            top.lineTo(0.35, -0.65)
            bottom = QPainterPath()
            bottom.moveTo(1.0, -0.15)
            bottom.lineTo(1.0, 0.15)
            bottom.quadTo(1.0, 0.65, 0.5, 0.65)
            bottom.lineTo(-0.35, 0.65)
            p.drawPath(top)
            p.drawPath(bottom)
            fill()
            p.drawPolygon(QPolygonF([QPointF(0.3, -1.05), QPointF(0.3, -0.25), QPointF(0.95, -0.65)]))
            p.drawPolygon(QPolygonF([QPointF(-0.3, 1.05), QPointF(-0.3, 0.25), QPointF(-0.95, 0.65)]))
            if k == "repeat_one":
                f = QFont("Segoe UI")
                f.setWeight(QFont.Weight.Bold)
                f.setPixelSize(86)  # drawn at 1/100 scale -> 0.86 icon units
                p.save()
                p.scale(0.01, 0.01)
                p.setFont(f)
                p.setPen(fg)
                p.drawText(QRectF(-100, -100, 200, 200), int(Qt.AlignmentFlag.AlignCenter), "1")
                p.restore()

        if self.active and k in ("shuffle", "repeat", "repeat_one"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ACCENT)
            p.drawEllipse(QPointF(0, 1.5), 0.11, 0.11)


# ---------------------------------------------------------------------------- volume

class VolumeBar(_Focusable):
    volume_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = 0.7
        self._dragging = False
        self.setFixedHeight(S(48))
        self.setMinimumWidth(S(200))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def volume(self) -> float:
        return self._v

    def set_volume(self, v: float) -> None:
        self._v = max(0.0, min(1.0, v))
        self.update()

    def _track(self) -> QRectF:
        left = S(58)
        return QRectF(left, self.height() / 2 - S(4), self.width() - left - S(12), S(8))

    def _set_from_x(self, x: float) -> None:
        tr = self._track()
        v = max(0.0, min(1.0, (x - tr.left()) / max(1.0, tr.width())))
        self._v = v
        self.volume_changed.emit(v)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._t
        cy = self.height() / 2

        icon_col = mix(QColor(170, 176, 188), QColor(255, 255, 255), t)

        # speaker
        u = S(8)
        cx = S(24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(icon_col)
        p.drawPolygon(QPolygonF([
            QPointF(cx - u, cy - u * 0.45), QPointF(cx - u * 0.3, cy - u * 0.45),
            QPointF(cx + u * 0.45, cy - u * 1.1), QPointF(cx + u * 0.45, cy + u * 1.1),
            QPointF(cx - u * 0.3, cy + u * 0.45), QPointF(cx - u, cy + u * 0.45),
        ]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(icon_col, max(2, S(2.4)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self._v <= 0.001:
            p.drawLine(QPointF(cx + u * 0.9, cy - u * 0.5), QPointF(cx + u * 1.9, cy + u * 0.5))
            p.drawLine(QPointF(cx + u * 0.9, cy + u * 0.5), QPointF(cx + u * 1.9, cy - u * 0.5))
        else:
            waves = 1 if self._v < 0.34 else (2 if self._v < 0.67 else 3)
            for i in range(waves):
                r = u * (0.8 + 0.7 * i)
                p.drawArc(QRectF(cx + u * 0.3 - r, cy - r, 2 * r, 2 * r), -45 * 16, 90 * 16)

        tr = self._track()
        h = S(6) + S(3) * t
        track = QRectF(tr.left(), cy - h / 2, tr.width(), h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 48))
        p.drawRoundedRect(track, h / 2, h / 2)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * self._v, h), h / 2, h / 2)

        if t > 0.02:
            ring = QColor(theme.ACCENT)
            ring.setAlphaF(t)
            r = S(8) + S(2) * t
            p.setBrush(QColor(255, 255, 255))
            p.setPen(QPen(ring, max(2, S(3))))
            p.drawEllipse(QPointF(track.left() + track.width() * self._v, cy), r, r)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._set_from_x(event.position().x())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------- search

class SearchField(QLineEdit):
    """Search box. 'set_kb' draws the TV focus ring without grabbing the real keyboard focus."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Search songs, artists or albums")
        self.setFont(font(20))
        self.setFixedHeight(S(58))
        self.setClearButtonEnabled(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._kb = False
        self._apply()

    def set_kb(self, on: bool) -> None:
        self._kb = bool(on)
        self._apply()

    def _apply(self):
        border = (
            f"{S(3)}px solid #ffffff" if self._kb else "1px solid #343945"
        )
        self.setStyleSheet(
            f"""
            QLineEdit {{
                background: rgba(22, 24, 29, 215);
                color: white;
                border: {border};
                border-radius: {S(29)}px;
                padding: 0 {S(24)}px;
                selection-background-color: {theme.ACCENT.name()};
            }}
            QLineEdit:focus {{
                border: {S(3)}px solid {theme.ACCENT.name()};
            }}
            """
        )


# ------------------------------------------------------------------------- track list


class TrackList(QWidget):
    """Virtualised music library with smooth mouse and controller scrolling."""

    activated = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.tracks = []
        self.cursor = 0
        self.playing_path = None
        self.is_playing = False
        self.zone_focus = False
        self.empty_text = ""

        self.M = S(8)
        self.row_h = S(84)
        self.gap = S(8)
        self.stride = self.row_h + self.gap

        self._scroll = 0.0
        self._target = 0.0
        self._hover = -1
        self._press = -1
        self._phase = 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )
        self._anim.valueChanged.connect(self._on_scroll)

        self._eq = QTimer(self)
        self._eq.setInterval(90)
        self._eq.timeout.connect(self._tick)

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

    # Data

    def set_tracks(self, tracks):

        self.tracks = tracks
        self.cursor = 0
        self._hover = -1

        self._anim.stop()

        self._scroll = 0.0
        self._target = 0.0

        self.update()

    def set_playing(self, path, playing):

        self.playing_path = path
        self.is_playing = playing

        if playing and path:
            self._eq.start()
        else:
            self._eq.stop()

        self.update()

    def set_zone_focus(self, on):

        if on != self.zone_focus:
            self.zone_focus = on
            self.update()

    def current_index(self):

        if 0 <= self.cursor < len(self.tracks):
            return self.cursor

        return -1

    def index_of(self, path):

        for i, track in enumerate(self.tracks):
            if track.path == path:
                return i

        return -1

    # Scrolling

    def _max_scroll(self):

        content_height = (
            2 * self.M
            + len(self.tracks) * self.stride
            - self.gap
        )

        return max(
            0.0,
            content_height - self.height(),
        )

    def _on_scroll(self, value):

        self._scroll = float(value)
        self.update()

    def _animate_to(self, target):

        target = max(
            0.0,
            min(self._max_scroll(), target),
        )

        self._target = target

        if abs(target - self._scroll) < 0.5:
            return

        self._anim.stop()

        self._anim.setStartValue(self._scroll)
        self._anim.setEndValue(target)

        self._anim.start()

    def reveal(self, index):

        if not 0 <= index < len(self.tracks):
            return

        top = self.M + index * self.stride
        bottom = top + self.row_h

        margin = S(14)

        target = self._target

        if top - margin < target:

            target = top - margin

        elif bottom + margin > target + self.height():

            target = bottom + margin - self.height()

        self._animate_to(target)

    def move(self, delta):

        if not self.tracks:
            return

        self.cursor = max(
            0,
            min(
                len(self.tracks) - 1,
                self.cursor + delta,
            ),
        )

        self.reveal(self.cursor)
        self.update()

    def set_cursor(self, index):

        if not self.tracks:
            return

        self.cursor = max(
            0,
            min(len(self.tracks) - 1, index),
        )

        self.reveal(self.cursor)
        self.update()

    def resizeEvent(self, event):

        super().resizeEvent(event)

        maximum = self._max_scroll()

        self._scroll = max(
            0.0,
            min(maximum, self._scroll),
        )

        self._target = max(
            0.0,
            min(maximum, self._target),
        )

        self.update()

    def rows_per_page(self):

        return max(
            1,
            int(self.height() // self.stride) - 1,
        )

    def _tick(self):

        if self.is_playing:
            self._phase += 0.55
            self.update()

    # Mouse

    def _index_at(self, y):

        relative = y + self._scroll - self.M

        if relative < 0:
            return -1

        index = int(relative // self.stride)

        if (
            relative - index * self.stride > self.row_h
            or index >= len(self.tracks)
        ):
            return -1

        return index

    def wheelEvent(self, event):

        # Support both conventional mouse wheels and touchpads.
        pixel_delta = event.pixelDelta().y()
        angle_delta = event.angleDelta().y()

        if pixel_delta:
            distance = pixel_delta
        elif angle_delta:
            distance = (
                angle_delta / 120 * self.stride * 1.6
            )
        else:
            event.ignore()
            return

        self._animate_to(self._target - distance)

        event.accept()

    def mouseMoveEvent(self, event):

        index = self._index_at(event.position().y())

        if index != self._hover:

            self._hover = index

            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if index >= 0
                else Qt.CursorShape.ArrowCursor
            )

            self.update()

    def leaveEvent(self, event):

        self._hover = -1
        self.update()

        super().leaveEvent(event)

    def mousePressEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            self._press = self._index_at(
                event.position().y()
            )

            event.accept()
            return

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            index = self._index_at(
                event.position().y()
            )

            if index >= 0 and index == self._press:

                self.cursor = index
                self.activated.emit(index)
                self.update()

            self._press = -1

            event.accept()
            return

        super().mouseReleaseEvent(event)

    # Painting

    def paintEvent(self, event):

        p = QPainter(self)

        p.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        p.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        p.setRenderHint(
            QPainter.RenderHint.TextAntialiasing
        )

        w, h = self.width(), self.height()

        if not self.tracks:

            p.setPen(theme.MUTED)
            p.setFont(font(24))

            p.drawText(
                QRectF(S(40), 0, w - S(80), h),
                int(
                    Qt.AlignmentFlag.AlignCenter
                    | Qt.TextFlag.TextWordWrap
                ),
                self.empty_text,
            )

            return

        n = len(self.tracks)

        first = max(
            0,
            int((self._scroll - self.M) // self.stride),
        )

        last = min(
            n - 1,
            int(
                (self._scroll + h - self.M)
                // self.stride
            ) + 1,
        )

        row_w = w - 2 * self.M - S(12)
        radius = S(18)
        thumb = S(62)
        pad = S(14)

        title_font = font(21, QFont.Weight.DemiBold)
        sub_font = font(17)
        dur_font = font(18)

        title_fm = QFontMetrics(title_font)
        sub_fm = QFontMetrics(sub_font)
        dur_fm = QFontMetrics(dur_font)

        for i in range(first, last + 1):

            track = self.tracks[i]

            y = (
                self.M
                + i * self.stride
                - self._scroll
            )

            rect = QRectF(
                self.M,
                y,
                row_w,
                self.row_h,
            )

            playing = track.path == self.playing_path
            cursor = i == self.cursor
            hover = i == self._hover

            if playing:

                bg = mix(
                    QColor(22, 24, 29, 232),
                    theme.ACCENT,
                    0.20,
                )

            elif cursor or hover:

                bg = QColor(36, 40, 50, 244)

            else:

                bg = QColor(22, 24, 29, 214)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)

            p.drawRoundedRect(
                rect,
                radius,
                radius,
            )

            # Cover thumbnail

            t_rect = QRectF(
                rect.left() + pad,
                rect.center().y() - thumb / 2,
                thumb,
                thumb,
            )

            pm = track_pixmap(
                track,
                thumb * 2,
            )

            if pm is not None:
                draw_rounded_pixmap(
                    p,
                    t_rect,
                    pm,
                    S(11),
                )

            if playing:
                self._draw_equalizer(p, t_rect)

            # Track information

            tx = t_rect.right() + S(20)

            dur_text = (
                fmt_time(track.duration_ms)
                if track.duration
                else ""
            )

            dur_w = (
                dur_fm.horizontalAdvance(dur_text)
                if dur_text
                else 0
            )

            text_w = (
                rect.right()
                - S(24)
                - dur_w
                - S(20)
                - tx
            )

            p.setFont(title_font)

            p.setPen(
                mix(theme.TEXT, theme.ACCENT, 0.45)
                if playing
                else theme.TEXT
            )

            p.drawText(
                QRectF(
                    tx,
                    rect.top() + S(13),
                    text_w,
                    S(30),
                ),
                int(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignVCenter
                ),
                title_fm.elidedText(
                    track.title,
                    Qt.TextElideMode.ElideRight,
                    int(text_w),
                ),
            )

            bits = [
                b for b in (
                    track.artist if track.has_artist else "",
                    track.album if track.has_album else "",
                )
                if b
            ]

            p.setFont(sub_font)
            p.setPen(theme.MUTED)

            p.drawText(
                QRectF(
                    tx,
                    rect.top() + S(44),
                    text_w,
                    S(26),
                ),
                int(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignVCenter
                ),
                sub_fm.elidedText(
                    "  ·  ".join(bits) or "Unknown artist",
                    Qt.TextElideMode.ElideRight,
                    int(text_w),
                ),
            )

            if dur_text:

                p.setFont(dur_font)
                p.setPen(theme.MUTED)

                p.drawText(
                    QRectF(
                        rect.right() - S(24) - dur_w,
                        rect.top(),
                        dur_w,
                        rect.height(),
                    ),
                    int(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter
                    ),
                    dur_text,
                )

            # Focus ring

            if cursor:

                if self.zone_focus:

                    _draw_ring(
                        p,
                        rect,
                        radius,
                        1.0,
                    )

                else:

                    ring = QColor(theme.ACCENT)
                    ring.setAlpha(110)

                    p.setPen(
                        QPen(ring, max(1.5, S(2)))
                    )

                    p.setBrush(
                        Qt.BrushStyle.NoBrush
                    )

                    p.drawRoundedRect(
                        rect,
                        radius,
                        radius,
                    )

        # Scroll indicator

        maximum = self._max_scroll()

        if maximum > 0:

            bar_h = max(
                S(40),
                h * h / (maximum + h),
            )

            bar_y = (
                self._scroll / maximum
            ) * (h - bar_h)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 55))

            p.drawRoundedRect(
                QRectF(
                    w - S(8),
                    bar_y,
                    S(4),
                    bar_h,
                ),
                S(2),
                S(2),
            )

    def _draw_equalizer(self, p, rect):

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 135))

        path = QPainterPath()
        path.addRoundedRect(
            rect,
            S(11),
            S(11),
        )

        p.fillPath(
            path,
            QColor(0, 0, 0, 135),
        )

        bar_w = S(6)
        gap = S(5)

        total = 3 * bar_w + 2 * gap

        x = rect.center().x() - total / 2
        base = rect.center().y() + S(14)

        p.setBrush(QColor(255, 255, 255))

        for i in range(3):

            level = (
                0.5 + 0.5 * math.sin(
                    self._phase + i * 1.9
                )
                if self.is_playing
                else 0.3
            )

            bh = S(8) + S(22) * level

            p.drawRoundedRect(
                QRectF(
                    x + i * (bar_w + gap),
                    base - bh,
                    bar_w,
                    bh,
                ),
                S(2),
                S(2),
            )




    # Data

    def set_tracks(self, tracks) -> None:
        self.tracks = tracks
        self.cursor = 0
        self._hover = -1
        self._anim.stop()
        self._scroll = self._target = 0.0
        self.update()

    def set_playing(self, path, playing: bool) -> None:
        self.playing_path = path
        self.is_playing = playing
        if playing and path:
            self._eq.start()
        else:
            self._eq.stop()
        self.update()

    def set_zone_focus(self, on: bool) -> None:
        if on != self.zone_focus:
            self.zone_focus = on
            self.update()

    def current_index(self) -> int:
        return self.cursor if 0 <= self.cursor < len(self.tracks) else -1

    def index_of(self, path) -> int:
        for i, track in enumerate(self.tracks):
            if track.path == path:
                return i
        return -1

    # Scrolling

    def _max_scroll(self) -> float:
        content = 2 * self.M + len(self.tracks) * self.stride - self.gap
        return max(0.0, content - self.height())

    def _on_scroll(self, value):
        self._scroll = float(value)
        self.update()

    def _animate_to(self, target: float) -> None:
        target = max(0.0, min(self._max_scroll(), target))
        self._target = target
        if abs(target - self._scroll) < 0.5:
            return
        self._anim.stop()
        self._anim.setStartValue(self._scroll)
        self._anim.setEndValue(target)
        self._anim.start()

    def reveal(self, index: int) -> None:
        if not 0 <= index < len(self.tracks):
            return
        top = self.M + index * self.stride
        bottom = top + self.row_h
        margin = S(14)
        target = self._target
        if top - margin < target:
            target = top - margin
        elif bottom + margin > target + self.height():
            target = bottom + margin - self.height()
        self._animate_to(target)

    def move(self, delta: int) -> None:
        if not self.tracks:
            return
        self.cursor = max(0, min(len(self.tracks) - 1, self.cursor + delta))
        self.reveal(self.cursor)
        self.update()

    def set_cursor(self, index: int) -> None:
        if self.tracks:
            self.cursor = max(0, min(len(self.tracks) - 1, index))
            self.reveal(self.cursor)
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scroll = max(0.0, min(self._max_scroll(), self._scroll))
        self._target = max(0.0, min(self._max_scroll(), self._target))

    def rows_per_page(self) -> int:
        return max(1, int(self.height() // self.stride) - 1)

    def _tick(self):
        if self.is_playing:
            self._phase += 0.55
            self.update()

    # Mouse

    def _index_at(self, y: float) -> int:
        rel = y + self._scroll - self.M
        if rel < 0:
            return -1
        i = int(rel // self.stride)
        if rel - i * self.stride > self.row_h or i >= len(self.tracks):
            return -1
        return i

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self._animate_to(self._target - delta / 120 * self.stride * 1.6)
        event.accept()

    def mouseMoveEvent(self, event):
        i = self._index_at(event.position().y())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = self._index_at(event.position().y())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            i = self._index_at(event.position().y())
            if i >= 0 and i == self._press:
                self.cursor = i
                self.activated.emit(i)
                self.update()
            self._press = -1
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # Painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        w, h = self.width(), self.height()

        if not self.tracks:
            p.setPen(theme.MUTED)
            p.setFont(font(24))
            p.drawText(QRectF(S(40), 0, w - S(80), h),
                       int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                       self.empty_text)
            return

        n = len(self.tracks)
        first = max(0, int((self._scroll - self.M) // self.stride))
        last = min(n - 1, int((self._scroll + h - self.M) // self.stride) + 1)

        row_w = w - 2 * self.M - S(12)
        radius = S(18)
        thumb = S(62)
        pad = S(14)

        title_font = font(21, QFont.Weight.DemiBold)
        sub_font = font(17)
        dur_font = font(18)
        title_fm = QFontMetrics(title_font)
        sub_fm = QFontMetrics(sub_font)
        dur_fm = QFontMetrics(dur_font)

        for i in range(first, last + 1):
            track = self.tracks[i]
            y = self.M + i * self.stride - self._scroll
            rect = QRectF(self.M, y, row_w, self.row_h)

            playing = track.path == self.playing_path
            cursor = i == self.cursor
            hover = i == self._hover

            if playing:
                bg = mix(QColor(22, 24, 29, 232), theme.ACCENT, 0.20)
            elif cursor or hover:
                bg = QColor(36, 40, 50, 244)
            else:
                bg = QColor(22, 24, 29, 214)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(rect, radius, radius)

            # cover thumbnail
            t_rect = QRectF(rect.left() + pad, rect.center().y() - thumb / 2, thumb, thumb)
            pm = track_pixmap(track, thumb * 2)
            if pm is not None:
                draw_rounded_pixmap(p, t_rect, pm, S(11))

            if playing:
                self._draw_equalizer(p, t_rect)

            # text
            tx = t_rect.right() + S(20)
            dur_text = fmt_time(track.duration_ms) if track.duration else ""
            dur_w = dur_fm.horizontalAdvance(dur_text) if dur_text else 0
            text_w = rect.right() - S(24) - dur_w - S(20) - tx

            p.setFont(title_font)
            p.setPen(mix(theme.TEXT, theme.ACCENT, 0.45) if playing else theme.TEXT)
            p.drawText(
                QRectF(tx, rect.top() + S(13), text_w, S(30)),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                title_fm.elidedText(track.title, Qt.TextElideMode.ElideRight, int(text_w)),
            )

            bits = [b for b in (
                track.artist if track.has_artist else "",
                track.album if track.has_album else "",
            ) if b]
            p.setFont(sub_font)
            p.setPen(theme.MUTED)
            p.drawText(
                QRectF(tx, rect.top() + S(44), text_w, S(26)),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                sub_fm.elidedText("  ·  ".join(bits) or "Unknown artist",
                                  Qt.TextElideMode.ElideRight, int(text_w)),
            )

            if dur_text:
                p.setFont(dur_font)
                p.setPen(theme.MUTED)
                p.drawText(
                    QRectF(rect.right() - S(24) - dur_w, rect.top(), dur_w, rect.height()),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    dur_text,
                )

            # focus ring
            if cursor:
                if self.zone_focus:
                    _draw_ring(p, rect, radius, 1.0)
                else:
                    ring = QColor(theme.ACCENT)
                    ring.setAlpha(110)
                    p.setPen(QPen(ring, max(1.5, S(2))))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(rect, radius, radius)

        # scroll indicator
        max_scroll = self._max_scroll()
        if max_scroll > 0:
            bar_h = max(S(40), h * h / (max_scroll + h))
            bar_y = (self._scroll / max_scroll) * (h - bar_h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 55))
            p.drawRoundedRect(QRectF(w - S(8), bar_y, S(4), bar_h), S(2), S(2))

    def _draw_equalizer(self, p: QPainter, rect: QRectF) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 135))
        path = QPainterPath()
        path.addRoundedRect(rect, S(11), S(11))
        p.fillPath(path, QColor(0, 0, 0, 135))

        bar_w = S(6)
        gap = S(5)
        total = 3 * bar_w + 2 * gap
        x = rect.center().x() - total / 2
        base = rect.center().y() + S(14)
        p.setBrush(QColor(255, 255, 255))
        for i in range(3):
            level = 0.5 + 0.5 * math.sin(self._phase + i * 1.9) if self.is_playing else 0.3
            bh = S(8) + S(22) * level
            p.drawRoundedRect(QRectF(x + i * (bar_w + gap), base - bh, bar_w, bh), S(2), S(2))