
"""Top navigation bar with grouped controls and internet status."""

import math
import time

from PySide6.QtCore import (
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import QWidget

from . import theme
from .theme import S, font


TABS = [
    "For you",
    "Music",
    "Library",
]

SEARCH = 0
SETTINGS = len(TABS) + 1
PROFILE = len(TABS) + 2
POWER = len(TABS) + 3
COUNT = len(TABS) + 4

POWER_RED = QColor(232, 65, 56)


class NavBar(QWidget):

    activated = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setFixedHeight(S(96))
        self.setMouseTracking(True)

        self.index = 1
        self.selected = 0
        self.focused = False
        self.bg = 0.0
        self._t = 0.0
        self._pressed_index = None

        self.internet_status = "checking"

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.valueChanged.connect(self._on_t)

        self._clock = QTimer(self)
        self._clock.setInterval(20000)
        self._clock.timeout.connect(self.update)
        self._clock.start()

        # Check real internet access without blocking the interface.
        self._network = QNetworkAccessManager(self)

        self._network_timer = QTimer(self)
        self._network_timer.setInterval(30000)
        self._network_timer.timeout.connect(self._check_internet)
        self._network_timer.start()

        QTimer.singleShot(1000, self._check_internet)

    # ---------------------------------------------------------
    # Internet status
    # ---------------------------------------------------------

    def _check_internet(self):
        request = QNetworkRequest(
            QUrl("https://www.msftconnecttest.com/connecttest.txt")
        )
        request.setTransferTimeout(7000)

        reply = self._network.get(request)
        reply.finished.connect(
            lambda r=reply: self._internet_check_finished(r)
        )

    def _internet_check_finished(self, reply):
        online = (
            reply.error() == QNetworkReply.NetworkError.NoError
            and reply.readAll().data().strip() == b"Microsoft Connect Test"
        )

        new_status = "online" if online else "offline"

        if new_status != self.internet_status:
            self.internet_status = new_status
            self.update()

        reply.deleteLater()

    # ---------------------------------------------------------
    # Focus and selection
    # ---------------------------------------------------------

    def _on_t(self, value):
        self._t = float(value)
        self.update()

    def set_bg(self, value: float) -> None:
        value = max(0.0, min(1.0, value))

        if abs(value - self.bg) > 0.01:
            self.bg = value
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
        self.index = max(
            0,
            min(COUNT - 1, self.index + delta),
        )

        if 1 <= self.index <= len(TABS):
            self.selected = self.index - 1

        self.update()

    # ---------------------------------------------------------
    # Mouse interaction
    # ---------------------------------------------------------

    def _hit_test(self, position):
        for index, rect in self._rects().items():
            if rect.contains(position):
                return index

        return None

    def mouseMoveEvent(self, event):
        index = self._hit_test(event.position())

        if index is not None:
            if index != self.index:
                self.index = index
                self.update()

            self.set_focused(True)
        else:
            self.set_focused(False)

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.set_focused(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_index = self._hit_test(
                event.position()
            )
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            released_index = self._hit_test(
                event.position()
            )

            if (
                released_index is not None
                and released_index == self._pressed_index
            ):
                self.index = released_index
                self.update()
                self.activated.emit(released_index)

            self._pressed_index = None
            event.accept()
            return

        super().mouseReleaseEvent(event)

    # ---------------------------------------------------------
    # Layout
    # ---------------------------------------------------------

    def _group_rect(self):
        width = S(370)
        height = S(64)

        return QRectF(
            self.width() - S(80) - width,
            (self.height() - height) / 2,
            width,
            height,
        )

    def _rects(self):
        diameter = S(46)
        y = (self.height() - diameter) / 2

        rects = {}

        fm = QFontMetrics(font(21))
        x = S(80)

        for i, name in enumerate(TABS):
            width = fm.horizontalAdvance(name) + S(52)

            rects[i + 1] = QRectF(
                x,
                y,
                width,
                S(52),
            )

            x += width + S(4)

        group = self._group_rect()
        x = group.left() + S(10)

        rects[SEARCH] = QRectF(
            x, y + S(3), diameter, diameter
        )
        x += diameter + S(4)

        # The Wi-Fi indicator and clock are deliberately
        # display-only; they are not controller focus targets.
        x += diameter + S(4)
        x += S(78) + S(4)

        rects[SETTINGS] = QRectF(
            x, y + S(3), diameter, diameter
        )
        x += diameter + S(4)

        rects[PROFILE] = QRectF(
            x, y + S(3), diameter, diameter
        )
        x += diameter + S(4)

        rects[POWER] = QRectF(
            x, y + S(3), diameter, diameter
        )

        return rects

    def _network_rect(self):
        group = self._group_rect()
        diameter = S(46)
        y = (self.height() - diameter) / 2 + S(3)

        return QRectF(
            group.left() + S(10) + diameter + S(4),
            y,
            diameter,
            diameter,
        )

    def _clock_rect(self):
        network = self._network_rect()

        return QRectF(
            network.right() + S(4),
            network.top(),
            S(78),
            network.height(),
        )

    # ---------------------------------------------------------
    # Painting
    # ---------------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        gradient = QLinearGradient(
            0, 0, 0, self.height()
        )

        gradient.setColorAt(
            0.0,
            QColor(11, 12, 15, int(150 + 105 * self.bg)),
        )
        gradient.setColorAt(
            0.8,
            QColor(11, 12, 15, int(250 * self.bg)),
        )
        gradient.setColorAt(
            1.0,
            QColor(11, 12, 15, int(250 * self.bg)),
        )

        painter.fillRect(self.rect(), gradient)

        # One enclosed control group on the right.
        group = self._group_rect()

        painter.setPen(
            QPen(QColor(255, 255, 255, 32), 1)
        )
        painter.setBrush(QColor(255, 255, 255, 17))
        painter.drawRoundedRect(
            group,
            group.height() / 2,
            group.height() / 2,
        )

        rects = self._rects()

        for index, rect in rects.items():
            is_focus = (
                self.focused and index == self.index
            )

            is_selected = (
                1 <= index <= len(TABS)
                and index - 1 == self.selected
            )

            fg = (
                QColor(15, 15, 20)
                if is_focus
                else (
                    theme.TEXT
                    if (
                        is_selected
                        or index in (SEARCH, SETTINGS, POWER)
                    )
                    else QColor(170, 176, 188)
                )
            )

            if is_focus and index == POWER:
                fg = QColor(255, 255, 255)

            if is_focus:
                color = (
                    POWER_RED
                    if index == POWER
                    else QColor(255, 255, 255)
                )
                color.setAlpha(int(240 * self._t))

                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(
                    rect,
                    rect.height() / 2,
                    rect.height() / 2,
                )

            elif is_selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 38))
                painter.drawRoundedRect(
                    rect,
                    rect.height() / 2,
                    rect.height() / 2,
                )

            if index == SEARCH:
                self._icon_search(painter, rect, fg)

            elif index == SETTINGS:
                self._icon_gear(painter, rect, fg)

            elif index == PROFILE:
                self._avatar(painter, rect, is_focus)

            elif index == POWER:
                self._icon_power(painter, rect, fg)

            else:
                painter.setPen(fg)
                painter.setFont(
                    font(
                        21,
                        QFont.Weight.DemiBold
                        if is_selected or is_focus
                        else QFont.Weight.Medium,
                    )
                )
                painter.drawText(
                    rect,
                    int(Qt.AlignmentFlag.AlignCenter),
                    TABS[index - 1],
                )

        self._draw_network(painter)
        self._draw_clock(painter)

    # ---------------------------------------------------------
    # Network and clock indicators
    # ---------------------------------------------------------

    def _draw_network(self, painter):
        rect = self._network_rect()
        center = rect.center()

        if self.internet_status == "online":
            color = QColor(91, 205, 135)
        elif self.internet_status == "offline":
            color = QColor(235, 92, 82)
        else:
            color = QColor(170, 176, 188)

        pen = QPen(
            color,
            max(2, S(2.5)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        path = QPainterPath()
        path.moveTo(
            QPointF(center.x() - S(13), center.y() - S(2))
        )
        path.quadTo(
            QPointF(center.x(), center.y() - S(16)),
            QPointF(center.x() + S(13), center.y() - S(2)),
        )

        path.moveTo(
            QPointF(center.x() - S(8), center.y() + S(3))
        )
        path.quadTo(
            QPointF(center.x(), center.y() - S(6)),
            QPointF(center.x() + S(8), center.y() + S(3)),
        )

        path.moveTo(
            QPointF(center.x() - S(3), center.y() + S(8))
        )
        path.quadTo(
            QPointF(center.x(), center.y() + S(5)),
            QPointF(center.x() + S(3), center.y() + S(8)),
        )

        painter.drawPath(path)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(
            QPointF(center.x(), center.y() + S(12)),
            S(2.5),
            S(2.5),
        )

    def _draw_clock(self, painter):
        rect = self._clock_rect()

        painter.setPen(QColor(215, 219, 227))
        painter.setFont(font(21, QFont.Weight.DemiBold))

        painter.drawText(
            rect,
            int(
                Qt.AlignmentFlag.AlignCenter
                | Qt.AlignmentFlag.AlignVCenter
            ),
            time.strftime("%H:%M"),
        )

    # ---------------------------------------------------------
    # Icons
    # ---------------------------------------------------------

    def _icon_search(self, painter, rect, fg):
        center = rect.center()
        radius = rect.width() * 0.17

        pen = QPen(
            fg,
            max(2, S(3)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        origin = QPointF(
            center.x() - radius * 0.3,
            center.y() - radius * 0.3,
        )

        painter.drawEllipse(origin, radius, radius)

        painter.drawLine(
            QPointF(
                origin.x() + radius * 0.72,
                origin.y() + radius * 0.72,
            ),
            QPointF(
                origin.x() + radius * 1.65,
                origin.y() + radius * 1.65,
            ),
        )

    def _icon_gear(self, painter, rect, fg):
        center = rect.center()
        radius = rect.width() * 0.25

        pen = QPen(
            fg,
            max(2, S(3)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.drawEllipse(
            center,
            radius * 0.62,
            radius * 0.62,
        )

        for k in range(8):
            angle = k * math.tau / 8

            painter.drawLine(
                QPointF(
                    center.x() + math.cos(angle) * radius * 0.95,
                    center.y() + math.sin(angle) * radius * 0.95,
                ),
                QPointF(
                    center.x() + math.cos(angle) * radius * 1.3,
                    center.y() + math.sin(angle) * radius * 1.3,
                ),
            )

    def _icon_power(self, painter, rect, fg):
        center = rect.center()
        radius = rect.width() * 0.25

        pen = QPen(
            fg,
            max(2, S(3)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        ring = QRectF(
            center.x() - radius,
            center.y() - radius,
            radius * 2,
            radius * 2,
        )

        painter.drawArc(ring, 120 * 16, 300 * 16)

        painter.drawLine(
            QPointF(center.x(), center.y() - radius * 1.15),
            QPointF(center.x(), center.y() - radius * 0.1),
        )

    def _avatar(self, painter, rect, focus):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.ACCENT)

        inner = rect.adjusted(5, 5, -5, -5)
        painter.drawEllipse(inner)

        if focus:
            painter.setPen(
                QPen(QColor(255, 255, 255), max(2, S(3)))
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(
                rect.adjusted(1, 1, -1, -1)
            )

        painter.setPen(QColor(255, 255, 255))
        painter.setFont(font(22, QFont.Weight.Bold))
        painter.drawText(
            inner,
            int(Qt.AlignmentFlag.AlignCenter),
            "L",
        )
