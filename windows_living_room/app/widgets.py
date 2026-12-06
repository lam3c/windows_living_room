"""Reusable TV-style widgets: Card, AppTile, Row, PillButton, Hero."""

import hashlib

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .appicons import icons
from .artwork import make_art
from .data import Item
from .theme import S, font, mix


# Base sizes at 1080p design resolution
CARD_SIZES = {"poster": (200, 300), "wide": (340, 191)}


class _Animated(QWidget):
    """Shared focus animation and mouse interaction."""

    activated = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._t = 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_t)

        self.focused = False

        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _on_t(self, value):
        self._t = float(value)
        self.update()

    def set_focused(self, on: bool) -> None:
        if on == self.focused:
            return

        self.focused = on

        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def enterEvent(self, event):
        self.set_focused(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.set_focused(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.activated.emit(self)
            event.accept()
            return

        super().mouseReleaseEvent(event)


def _draw_focus(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    t: float,
) -> None:
    """Draw the soft focus shadow."""

    if t <= 0:
        return

    painter.setPen(Qt.PenStyle.NoPen)

    for i in range(5):
        shadow_rect = rect.adjusted(
            -i * 3,
            -i * 3 + S(8),
            i * 3,
            i * 3 + S(8),
        )

        painter.setBrush(QColor(0, 0, 0, int(34 * t)))
        painter.drawRoundedRect(
            shadow_rect,
            radius + i * 2,
            radius + i * 2,
        )


def _draw_ring(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    t: float,
) -> None:
    """Draw the white focus border."""

    if t <= 0:
        return

    color = QColor(255, 255, 255)
    color.setAlphaF(t)

    painter.setPen(QPen(color, max(2, S(3.5))))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    painter.drawRoundedRect(rect, radius, radius)


class Card(_Animated):

    def __init__(self, item: Item, kind: str, parent=None):
        super().__init__(parent)

        self.item = item
        self.kind = kind

        bw, bh = CARD_SIZES[kind]

        self.aw = S(bw)
        self.ah = S(bh)

        self.M = S(18)
        self.cap_h = S(62) if kind == "wide" else 0

        self.setFixedSize(
            self.aw + 2 * self.M,
            self.ah + self.cap_h + 2 * self.M,
        )

        self.pm = make_art(
            item.title,
            self.aw * 2,
            self.ah * 2,
            show_title=(kind == "poster"),
        )

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        t = self._t
        M = self.M

        grow = S(9) * t

        rect = QRectF(
            M - grow,
            M - grow,
            self.aw + 2 * grow,
            self.ah + 2 * grow,
        )

        radius = S(16)

        _draw_focus(painter, rect, radius, t)

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        painter.save()
        painter.setClipPath(path)

        painter.drawPixmap(rect.toRect(), self.pm)

        if self.item.progress > 0:
            bar_h = max(4, S(6))

            bar = QRectF(
                rect.left(),
                rect.bottom() - bar_h,
                rect.width(),
                bar_h,
            )

            painter.fillRect(
                bar,
                QColor(255, 255, 255, 70),
            )

            painter.fillRect(
                QRectF(
                    bar.left(),
                    bar.top(),
                    bar.width() * self.item.progress,
                    bar_h,
                ),
                theme.ACCENT,
            )

        painter.restore()

        _draw_ring(painter, rect, radius, t)

        if self.cap_h:
            fm_font = font(21, QFont.Weight.DemiBold)

            painter.setFont(fm_font)
            painter.setPen(
                mix(QColor(200, 204, 212), theme.TEXT, t)
            )

            y = M + self.ah + S(16)

            fm = QFontMetrics(fm_font)

            painter.drawText(
                QRectF(M, y, self.aw, S(28)),
                int(
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignVCenter
                ),
                fm.elidedText(
                    self.item.title,
                    Qt.TextElideMode.ElideRight,
                    self.aw,
                ),
            )

            sub = self.item.subtitle or self.item.genre

            if sub:
                painter.setPen(theme.MUTED)
                painter.setFont(font(17))

                fm2 = QFontMetrics(painter.font())

                painter.drawText(
                    QRectF(
                        M,
                        y + S(28),
                        self.aw,
                        S(24),
                    ),
                    int(
                        Qt.AlignmentFlag.AlignLeft
                        | Qt.AlignmentFlag.AlignVCenter
                    ),
                    fm2.elidedText(
                        sub,
                        Qt.TextElideMode.ElideRight,
                        self.aw,
                    ),
                )


class AppTile(_Animated):
    """Application launcher: a round icon with its name underneath."""

    def __init__(self, item: Item, parent=None):
        super().__init__(parent)

        self.item = item

        # aw is the slot width (room for the name); ah is the circle's diameter.
        self.aw = S(190)
        self.ah = S(150)

        self.M = S(18)
        self.cap_h = S(40)

        self.setFixedSize(
            self.aw + 2 * self.M,
            self.ah + self.cap_h + 2 * self.M,
        )

        self._icon = None
        self._opaque = False

        store = icons()

        store.ready.connect(self._on_icon)

        self._set_icon(
            store.get(
                item.title,
                item.domain,
            )
        )

    def _set_icon(self, pixmap) -> None:
        """Remember the icon, and whether it fills its whole square.

        Icons with a solid background (most website icons) are drawn to fill
        the circle. Transparent ones (program icons) sit on a dark circle.
        """
        self._icon = pixmap
        self._opaque = False

        if pixmap is None or pixmap.isNull():
            return

        image = pixmap.toImage()

        w = image.width()
        h = image.height()

        if w > 4 and h > 4:
            corners = ((1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2))

            self._opaque = all(
                image.pixelColor(x, y).alpha() > 240
                for x, y in corners
            )

    def _on_icon(self, name: str) -> None:
        if name == self.item.title:
            self._set_icon(icons().get(name))
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        t = self._t
        M = self.M

        grow = S(8) * t

        diameter = self.ah

        circle = QRectF(
            M + self.aw / 2 - diameter / 2 - grow,
            M - grow,
            diameter + 2 * grow,
            diameter + 2 * grow,
        )

        radius = circle.width() / 2

        _draw_focus(painter, circle, radius, t)

        painter.setPen(Qt.PenStyle.NoPen)

        if self._icon is not None and self._opaque:
            # The icon itself becomes the circle (smooth, antialiased edge).
            side = int(round(circle.width()))

            scaled = self._icon.scaled(
                side,
                side,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )

            brush = QBrush(scaled)
            brush.setTransform(
                QTransform.fromTranslate(circle.x(), circle.y())
            )

            painter.setBrush(brush)
            painter.drawEllipse(circle)

        else:
            gradient = QLinearGradient(
                circle.topLeft(),
                circle.bottomRight(),
            )

            gradient.setColorAt(
                0.0,
                mix(QColor("#262a33"), QColor("#323744"), t),
            )

            gradient.setColorAt(
                1.0,
                mix(QColor("#171a21"), QColor("#232733"), t),
            )

            painter.setBrush(gradient)
            painter.drawEllipse(circle)

            box = circle.height() * 0.56

            icon_rect = QRectF(
                circle.center().x() - box / 2,
                circle.center().y() - box / 2,
                box,
                box,
            )

            if self._icon is not None:
                iw = self._icon.width()
                ih = self._icon.height()

                scale = box / max(iw, ih)

                dw = iw * scale
                dh = ih * scale

                painter.drawPixmap(
                    QRectF(
                        icon_rect.center().x() - dw / 2,
                        icon_rect.center().y() - dh / 2,
                        dw,
                        dh,
                    ),
                    self._icon,
                    QRectF(self._icon.rect()),
                )

            else:
                # No icon yet: a coloured circle with the first letter.
                hue = (
                    hashlib.md5(
                        self.item.title.encode()
                    ).digest()[0] / 255 * 359
                )

                painter.setBrush(
                    QColor.fromHsv(int(hue), 150, 190)
                )

                painter.drawEllipse(circle)

                painter.setPen(QColor(255, 255, 255))
                painter.setFont(font(44, QFont.Weight.Bold))

                painter.drawText(
                    circle,
                    int(Qt.AlignmentFlag.AlignCenter),
                    self.item.title[:1].upper(),
                )

        _draw_ring(painter, circle, radius, t)

        painter.setFont(font(21, QFont.Weight.DemiBold))

        painter.setPen(
            mix(QColor(140, 146, 158), theme.TEXT, t)
        )

        painter.drawText(
            QRectF(
                M,
                M + self.ah + S(16),
                self.aw,
                S(28),
            ),
            int(
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignVCenter
            ),
            self.item.title,
        )


class Row(QWidget):
    """A titled horizontal row of tiles with smooth scrolling."""

    SIDE = 62

    def __init__(
        self,
        title: str,
        kind: str,
        items: list[Item],
        parent=None,
    ):
        super().__init__(parent)

        self.items = items

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        label = QLabel(title)
        label.setFont(font(27, QFont.Weight.DemiBold))
        label.setContentsMargins(
            S(self.SIDE + 18),
            0,
            0,
            0,
        )

        layout.addWidget(label)

        self.cards = [
            AppTile(item) if kind == "app"
            else Card(item, kind)
            for item in items
        ]

        card_h = self.cards[0].height() if self.cards else 0

        total_w = (
            S(self.SIDE) * 2
            + sum(card.width() for card in self.cards)
        )

        inner = QWidget()
        inner.setFixedSize(total_w, card_h)

        x = S(self.SIDE)

        for card in self.cards:
            card.setParent(inner)
            card.move(x, 0)
            x += card.width()

        self.scroll = QScrollArea()

        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll.setWidgetResizable(False)
        self.scroll.setWidget(inner)
        self.scroll.setFixedHeight(card_h)

        self.scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        layout.addWidget(self.scroll)

        self._anim = QPropertyAnimation(
            self.scroll.horizontalScrollBar(),
            b"value",
            self,
        )

        self._anim.setDuration(240)

        self._anim.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )

        self._cur = -1

    def count(self) -> int:
        return len(self.cards)

    def item_at(self, index: int) -> Item:
        return self.cards[index].item

    def set_focus(self, index: int | None) -> None:
        if self._cur >= 0:
            self.cards[self._cur].set_focused(False)

        self._cur = -1 if index is None else index

        if index is not None:
            self.cards[index].set_focused(True)
            self._reveal(self.cards[index])

    def _reveal(self, card: QWidget) -> None:
        bar = self.scroll.horizontalScrollBar()

        view_w = self.scroll.viewport().width()

        left = card.x()
        right = card.x() + card.width()

        margin = S(self.SIDE)

        target = bar.value()

        if left - margin < bar.value():
            target = left - margin

        elif right + margin > bar.value() + view_w:
            target = right + margin - view_w

        target = max(
            0,
            min(target, bar.maximum()),
        )

        if target != bar.value():
            self._anim.stop()

            self._anim.setStartValue(bar.value())
            self._anim.setEndValue(target)

            self._anim.start()


class PillButton(_Animated):

    def __init__(
        self,
        text: str,
        primary: bool = False,
        icon: str = "",
        parent=None,
    ):
        super().__init__(parent)

        self.text = text
        self.primary = primary
        self.icon = icon

        fm = QFontMetrics(
            font(22, QFont.Weight.DemiBold)
        )

        extra = S(34) if icon else 0

        self.setFixedSize(
            fm.horizontalAdvance(text) + S(64) + extra,
            S(58),
        )

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        base = QColor(255, 255, 255, 40)

        bg = mix(base, QColor(255, 255, 255), self._t)

        fg = mix(theme.TEXT, QColor(15, 15, 20), self._t)

        if self.primary and self._t < 1:
            bg = mix(
                QColor(255, 255, 255, 235),
                QColor(255, 255, 255),
                self._t,
            )

            fg = QColor(15, 15, 20)

        rect = QRectF(self.rect()).adjusted(
            3, 3, -3, -3
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)

        painter.drawRoundedRect(
            rect,
            rect.height() / 2,
            rect.height() / 2,
        )

        if self._t > 0:
            ring = QColor(theme.ACCENT)
            ring.setAlphaF(self._t)

            painter.setPen(
                QPen(ring, max(2, S(3)))
            )

            painter.setBrush(Qt.BrushStyle.NoBrush)

            painter.drawRoundedRect(
                rect.adjusted(-1, -1, 1, 1),
                rect.height() / 2,
                rect.height() / 2,
            )

        fm = QFontMetrics(
            font(22, QFont.Weight.DemiBold)
        )

        tw = fm.horizontalAdvance(self.text)

        iw = S(34) if self.icon else 0

        x0 = rect.center().x() - (tw + iw) / 2
        cy = rect.center().y()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)

        s = S(11)

        if self.icon == "play":
            painter.drawPolygon(
                QPolygonF([
                    QPointF(x0, cy - s),
                    QPointF(x0, cy + s),
                    QPointF(x0 + s * 1.7, cy),
                ])
            )

        elif self.icon == "plus":
            painter.setPen(
                QPen(
                    fg,
                    max(2, S(3)),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )

            painter.drawLine(
                QPointF(x0, cy),
                QPointF(x0 + s * 1.6, cy),
            )

            painter.drawLine(
                QPointF(x0 + s * 0.8, cy - s * 0.8),
                QPointF(x0 + s * 0.8, cy + s * 0.8),
            )

        painter.setPen(fg)
        painter.setFont(font(22, QFont.Weight.DemiBold))

        painter.drawText(
            QRectF(
                x0 + iw,
                rect.top(),
                tw + S(4),
                rect.height(),
            ),
            int(
                Qt.AlignmentFlag.AlignVCenter
                | Qt.AlignmentFlag.AlignLeft
            ),
            self.text,
        )


class Hero(QWidget):
    """Full-bleed cinematic banner."""

    HEIGHT = 640

    def __init__(self, item: Item, parent=None):
        super().__init__(parent)

        self.setFixedHeight(S(self.HEIGHT))

        self._pm = None
        self._prev = None
        self._fade = 1.0

        self._fade_anim = QVariantAnimation(self)

        self._fade_anim.setDuration(400)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)

        self._fade_anim.valueChanged.connect(
            self._on_fade
        )

        layout = QVBoxLayout(self)

        layout.setContentsMargins(
            S(80),
            S(110),
            S(80),
            S(36),
        )

        layout.setSpacing(S(12))

        layout.addStretch(1)

        self.meta = QLabel()
        self.meta.setFont(
            font(21, QFont.Weight.DemiBold)
        )
        self.meta.setStyleSheet("color:#c9ced8")

        self.title = QLabel()
        self.title.setFont(
            font(68, QFont.Weight.Bold)
        )

        self.desc = QLabel()
        self.desc.setFont(font(22))
        self.desc.setWordWrap(True)
        self.desc.setMaximumWidth(S(700))
        self.desc.setStyleSheet("color:#b4bac6")

        for widget in (
            self.title,
            self.meta,
            self.desc,
        ):
            layout.addWidget(widget)

        buttons_layout = QHBoxLayout()

        buttons_layout.setSpacing(S(16))

        buttons_layout.setContentsMargins(
            0, S(16), 0, 0
        )

        self.buttons = [
            PillButton(
                "Watch now",
                primary=True,
                icon="play",
            ),
            PillButton(
                "Watchlist",
                icon="plus",
            ),
        ]

        for button in self.buttons:
            buttons_layout.addWidget(button)

        buttons_layout.addStretch(1)

        layout.addLayout(buttons_layout)

        self.item = None

        self.set_item(item)

    def _on_fade(self, value):
        self._fade = float(value)
        self.update()

    def set_item(self, item: Item) -> None:
        if self.item is item:
            return

        self.item = item

        bits = [
            str(item.year),
            item.genre,
        ]

        if item.rating:
            bits.append(f"★ {item.rating}")

        self.meta.setText(
            "   ·   ".join(
                bit for bit in bits if bit
            )
        )

        self.title.setText(item.title)
        self.desc.setText(item.desc)

        self._prev = self._pm

        self._pm = make_art(
            item.title,
            1600,
            900,
            show_title=False,
        )

        self._fade_anim.stop()
        self._fade_anim.start()
        
    def set_backdrop(self, pixmap) -> None:
        """Replace generated artwork with a real TMDB backdrop."""
        if pixmap is None or pixmap.isNull():
            return
        
        self._prev = self._pm
        self._pm = pixmap
        self._fade_anim.stop()
        self._fade_anim.start()

    def _draw_cover(
        self,
        painter: QPainter,
        pixmap,
        opacity: float,
    ) -> None:
        size = pixmap.size().scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        )

        x = (self.width() - size.width()) // 2

        painter.setOpacity(opacity)

        painter.drawPixmap(
            x,
            0,
            size.width(),
            size.height(),
            pixmap,
        )

        painter.setOpacity(1.0)

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        painter.fillRect(self.rect(), theme.BG)

        if self._prev is not None and self._fade < 1.0:
            self._draw_cover(
                painter,
                self._prev,
                1.0,
            )

        if self._pm is not None:
            self._draw_cover(
                painter,
                self._pm,
                self._fade,
            )

        width = self.width()
        height = self.height()

        left = QLinearGradient(
            0, 0, width, 0
        )

        left.setColorAt(
            0.0,
            QColor(11, 12, 15, 245),
        )

        left.setColorAt(
            0.45,
            QColor(11, 12, 15, 170),
        )

        left.setColorAt(
            0.8,
            QColor(11, 12, 15, 0),
        )

        painter.fillRect(self.rect(), left)

        bottom = QLinearGradient(
            0,
            height * 0.5,
            0,
            height,
        )

        bottom.setColorAt(
            0.0,
            QColor(11, 12, 15, 0),
        )

        bottom.setColorAt(
            1.0,
            QColor(11, 12, 15, 255),
        )

        painter.fillRect(self.rect(), bottom)

    # Focus-group protocol

    def count(self) -> int:
        return len(self.buttons)

    def item_at(self, index: int):
        return self.item

    def set_focus(self, index: int | None) -> None:
        for i, button in enumerate(self.buttons):
            button.set_focused(i == index)