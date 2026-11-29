"""Reusable TV-style widgets: Card, AppTile, Row, PillButton, Hero."""
import hashlib

from PySide6.QtCore import (
    QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QVariantAnimation,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from . import theme
from .appicons import icons
from .artwork import make_art
from .data import Item
from .theme import S, font, mix

# Base sizes at 1080p design resolution (artwork area, not counting margins)
CARD_SIZES = {"poster": (200, 300), "wide": (340, 191)}


class _Animated(QWidget):
    """Focus animation helper: self._t goes 0 -> 1 smoothly."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_t)
        self.focused = False

    def _on_t(self, v):
        self._t = float(v)
        self.update()

    def set_focused(self, on: bool) -> None:
        if on == self.focused:
            return
        self.focused = on
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()


def _draw_focus(p: QPainter, r: QRectF, radius: float, t: float) -> None:
    """Soft shadow, shared by Card and AppTile."""
    if t <= 0:
        return
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(5):
        sr = r.adjusted(-i * 3, -i * 3 + S(8), i * 3, i * 3 + S(8))
        p.setBrush(QColor(0, 0, 0, int(34 * t)))
        p.drawRoundedRect(sr, radius + i * 2, radius + i * 2)


def _draw_ring(p: QPainter, r: QRectF, radius: float, t: float) -> None:
    if t <= 0:
        return
    c = QColor(255, 255, 255)
    c.setAlphaF(t)
    p.setPen(QPen(c, max(2, S(3.5))))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r, radius, radius)


class Card(_Animated):
    def __init__(self, item: Item, kind: str, parent=None):
        super().__init__(parent)
        self.item, self.kind = item, kind
        bw, bh = CARD_SIZES[kind]
        self.aw, self.ah = S(bw), S(bh)
        self.M = S(18)
        self.cap_h = S(62) if kind == "wide" else 0
        self.setFixedSize(self.aw + 2 * self.M,
                          self.ah + self.cap_h + 2 * self.M)
        self.pm = make_art(item.title, self.aw * 2, self.ah * 2,
                           show_title=(kind == "poster"))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t, M = self._t, self.M
        grow = S(9) * t
        r = QRectF(M - grow, M - grow, self.aw + 2 * grow, self.ah + 2 * grow)
        radius = S(16)

        _draw_focus(p, r, radius, t)
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(r.toRect(), self.pm)
        if self.item.progress > 0:
            bar_h = max(4, S(6))
            bar = QRectF(r.left(), r.bottom() - bar_h, r.width(), bar_h)
            p.fillRect(bar, QColor(255, 255, 255, 70))
            p.fillRect(QRectF(bar.left(), bar.top(),
                              bar.width() * self.item.progress, bar_h), theme.ACCENT)
        p.restore()
        _draw_ring(p, r, radius, t)

        if self.cap_h:
            fm_font = font(21, QFont.Weight.DemiBold)
            p.setFont(fm_font)
            p.setPen(mix(QColor(200, 204, 212), theme.TEXT, t))
            y = M + self.ah + S(16)
            fm = QFontMetrics(fm_font)
            p.drawText(QRectF(M, y, self.aw, S(28)),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(self.item.title, Qt.TextElideMode.ElideRight, self.aw))
            sub = self.item.subtitle or self.item.genre
            if sub:
                p.setPen(theme.MUTED)
                p.setFont(font(17))
                fm2 = QFontMetrics(p.font())
                p.drawText(QRectF(M, y + S(28), self.aw, S(24)),
                           int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                           fm2.elidedText(sub, Qt.TextElideMode.ElideRight, self.aw))


class AppTile(_Animated):
    """Launcher tile showing the app's real icon (or a letter tile fallback)."""

    def __init__(self, item: Item, parent=None):
        super().__init__(parent)
        self.item = item
        self.aw, self.ah = S(210), S(118)
        self.M = S(18)
        self.cap_h = S(40)
        self.setFixedSize(self.aw + 2 * self.M, self.ah + self.cap_h + 2 * self.M)
        store = icons()
        store.ready.connect(self._on_icon)
        self._icon = store.get(item.title, item.domain)

    def _on_icon(self, name: str) -> None:
        if name == self.item.title:
            self._icon = icons().get(name)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t, M = self._t, self.M
        grow = S(8) * t
        r = QRectF(M - grow, M - grow, self.aw + 2 * grow, self.ah + 2 * grow)
        radius = S(20)

        _draw_focus(p, r, radius, t)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, mix(QColor("#262a33"), QColor("#323744"), t))
        g.setColorAt(1.0, mix(QColor("#171a21"), QColor("#232733"), t))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, radius, radius)

        box = r.height() * 0.56
        ir = QRectF(r.center().x() - box / 2, r.center().y() - box / 2, box, box)
        if self._icon is not None:
            iw, ih = self._icon.width(), self._icon.height()
            k = box / max(iw, ih)
            dw, dh = iw * k, ih * k
            p.drawPixmap(QRectF(ir.center().x() - dw / 2, ir.center().y() - dh / 2, dw, dh),
                         self._icon, QRectF(self._icon.rect()))
        else:
            hue = hashlib.md5(self.item.title.encode()).digest()[0] / 255 * 359
            p.setBrush(QColor.fromHsv(int(hue), 150, 190))
            p.drawEllipse(ir)
            p.setPen(QColor(255, 255, 255))
            p.setFont(font(34, QFont.Weight.Bold))
            p.drawText(ir, int(Qt.AlignmentFlag.AlignCenter), self.item.title[:1].upper())

        _draw_ring(p, r, radius, t)

        p.setFont(font(21, QFont.Weight.DemiBold))
        p.setPen(mix(QColor(140, 146, 158), theme.TEXT, t))
        p.drawText(QRectF(M, M + self.ah + S(14), self.aw, S(28)),
                   int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                   self.item.title)


class Row(QWidget):
    """A titled horizontal row of tiles with smooth scrolling."""

    SIDE = 62

    def __init__(self, title: str, kind: str, items: list[Item], parent=None):
        super().__init__(parent)
        self.items = items
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lbl = QLabel(title)
        lbl.setFont(font(27, QFont.Weight.DemiBold))
        lbl.setContentsMargins(S(self.SIDE + 18), 0, 0, 0)
        lay.addWidget(lbl)

        self.cards = [AppTile(it) if kind == "app" else Card(it, kind) for it in items]
        card_h = self.cards[0].height() if self.cards else 0
        total_w = S(self.SIDE) * 2 + sum(c.width() for c in self.cards)

        inner = QWidget()
        inner.setFixedSize(total_w, card_h)
        x = S(self.SIDE)
        for c in self.cards:
            c.setParent(inner)
            c.move(x, 0)
            x += c.width()

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(False)
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(card_h)
        self.scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.scroll)

        self._anim = QPropertyAnimation(self.scroll.horizontalScrollBar(), b"value", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._cur = -1

    # focus-group protocol -------------------------------------------------
    def count(self) -> int:
        return len(self.cards)

    def item_at(self, i: int) -> Item:
        return self.cards[i].item

    def set_focus(self, idx: int | None) -> None:
        if self._cur >= 0:
            self.cards[self._cur].set_focused(False)
        self._cur = -1 if idx is None else idx
        if idx is not None:
            self.cards[idx].set_focused(True)
            self._reveal(self.cards[idx])

    def _reveal(self, card: QWidget) -> None:
        bar = self.scroll.horizontalScrollBar()
        view_w = self.scroll.viewport().width()
        left, right = card.x(), card.x() + card.width()
        margin = S(self.SIDE)
        target = bar.value()
        if left - margin < bar.value():
            target = left - margin
        elif right + margin > bar.value() + view_w:
            target = right + margin - view_w
        target = max(0, min(target, bar.maximum()))
        if target != bar.value():
            self._anim.stop()
            self._anim.setStartValue(bar.value())
            self._anim.setEndValue(target)
            self._anim.start()


class PillButton(_Animated):
    def __init__(self, text: str, primary: bool = False, icon: str = "", parent=None):
        super().__init__(parent)
        self.text, self.primary, self.icon = text, primary, icon
        fm = QFontMetrics(font(22, QFont.Weight.DemiBold))
        extra = S(34) if icon else 0
        self.setFixedSize(fm.horizontalAdvance(text) + S(64) + extra, S(58))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = QColor(255, 255, 255, 40)
        bg = mix(base, QColor(255, 255, 255), self._t)
        fg = mix(theme.TEXT, QColor(15, 15, 20), self._t)
        if self.primary and self._t < 1:
            bg = mix(QColor(255, 255, 255, 235), QColor(255, 255, 255), self._t)
            fg = QColor(15, 15, 20)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self._t > 0:
            ring = QColor(theme.ACCENT)
            ring.setAlphaF(self._t)
            p.setPen(QPen(ring, max(2, S(3))))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), r.height() / 2, r.height() / 2)

        fm = QFontMetrics(font(22, QFont.Weight.DemiBold))
        tw = fm.horizontalAdvance(self.text)
        iw = S(34) if self.icon else 0
        x0 = r.center().x() - (tw + iw) / 2
        cy = r.center().y()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg)
        s = S(11)
        if self.icon == "play":
            p.drawPolygon(QPolygonF([QPointF(x0, cy - s), QPointF(x0, cy + s),
                                     QPointF(x0 + s * 1.7, cy)]))
        elif self.icon == "plus":
            p.setPen(QPen(fg, max(2, S(3)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x0, cy), QPointF(x0 + s * 1.6, cy))
            p.drawLine(QPointF(x0 + s * 0.8, cy - s * 0.8), QPointF(x0 + s * 0.8, cy + s * 0.8))
        p.setPen(fg)
        p.setFont(font(22, QFont.Weight.DemiBold))
        p.drawText(QRectF(x0 + iw, r.top(), tw + S(4), r.height()),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text)


class Hero(QWidget):
    """Full-bleed cinematic banner (Google TV style: text left, artwork right)."""

    HEIGHT = 640

    def __init__(self, item: Item, parent=None):
        super().__init__(parent)
        self.setFixedHeight(S(self.HEIGHT))
        self._pm = self._prev = None
        self._fade = 1.0
        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(400)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.valueChanged.connect(self._on_fade)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(S(80), S(110), S(80), S(36))
        lay.setSpacing(S(12))
        lay.addStretch(1)

        self.meta = QLabel()
        self.meta.setFont(font(21, QFont.Weight.DemiBold))
        self.meta.setStyleSheet("color:#c9ced8")
        self.title = QLabel()
        self.title.setFont(font(68, QFont.Weight.Bold))
        self.desc = QLabel()
        self.desc.setFont(font(22))
        self.desc.setWordWrap(True)
        self.desc.setMaximumWidth(S(700))
        self.desc.setStyleSheet("color:#b4bac6")
        for w in (self.title, self.meta, self.desc):
            lay.addWidget(w)

        btns = QHBoxLayout()
        btns.setSpacing(S(16))
        btns.setContentsMargins(0, S(16), 0, 0)
        self.buttons = [PillButton("Watch now", primary=True, icon="play"),
                        PillButton("Watchlist", icon="plus")]
        for b in self.buttons:
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

        self.item = None
        self.set_item(item)

    def _on_fade(self, v):
        self._fade = float(v)
        self.update()

    def set_item(self, item: Item) -> None:
        if self.item is item:
            return
        self.item = item
        bits = [str(item.year), item.genre]
        if item.rating:
            bits.append(f"★ {item.rating}")
        self.meta.setText("   ·   ".join(b for b in bits if b))
        self.title.setText(item.title)
        self.desc.setText(item.desc)
        self._prev = self._pm
        self._pm = make_art(item.title, 1600, 900, show_title=False)
        self._fade_anim.stop()
        self._fade_anim.start()

    def _draw_cover(self, p: QPainter, pm, opacity: float) -> None:
        sz = pm.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        x = (self.width() - sz.width()) // 2
        p.setOpacity(opacity)
        p.drawPixmap(x, 0, sz.width(), sz.height(), pm)
        p.setOpacity(1.0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), theme.BG)
        if self._prev is not None and self._fade < 1.0:
            self._draw_cover(p, self._prev, 1.0)
        if self._pm is not None:
            self._draw_cover(p, self._pm, self._fade)
        w, h = self.width(), self.height()
        left = QLinearGradient(0, 0, w, 0)
        left.setColorAt(0.0, QColor(11, 12, 15, 245))
        left.setColorAt(0.45, QColor(11, 12, 15, 170))
        left.setColorAt(0.8, QColor(11, 12, 15, 0))
        p.fillRect(self.rect(), left)
        bottom = QLinearGradient(0, h * 0.5, 0, h)
        bottom.setColorAt(0.0, QColor(11, 12, 15, 0))
        bottom.setColorAt(1.0, QColor(11, 12, 15, 255))
        p.fillRect(self.rect(), bottom)

    # focus-group protocol -------------------------------------------------
    def count(self) -> int:
        return len(self.buttons)

    def item_at(self, i: int):
        return self.item

    def set_focus(self, idx: int | None) -> None:
        for i, b in enumerate(self.buttons):
            b.set_focused(i == idx)