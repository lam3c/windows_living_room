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
    "Live World",
    "Browser",
]

# Index 0 is unused: tabs are 1..len(TABS), then the two icon buttons.
SETTINGS = len(TABS) + 1
POWER = len(TABS) + 2
COUNT = len(TABS) + 3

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
            1,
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
        width = S(256)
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

        # The Wi-Fi indicator and clock are deliberately
        # display-only; they are not controller focus targets.
        x += diameter + S(4)
        x += S(78) + S(4)

        rects[SETTINGS] = QRectF(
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
            group.left() + S(10),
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
                        or index in (SETTINGS, POWER)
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

            if index == SETTINGS:
                self._icon_gear(painter, rect, fg)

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
        """Standard Wi-Fi symbol: a dot and three arcs fanning upward.

        Same white as the other icons when online, dimmed while checking,
        red with a slash when offline.
        """
        rect = self._network_rect()

        if self.internet_status == "online":
            color = QColor(225, 229, 236)
        elif self.internet_status == "offline":
            color = QColor(235, 92, 82)
        else:
            color = QColor(120, 126, 138)

        pen = QPen(
            color,
            max(2, S(3)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # All arcs share one centre near the bottom of the icon.
        cx = rect.center().x()
        cy = rect.center().y() + S(9)

        for radius in (S(8), S(14.5), S(21)):
            painter.drawArc(
                QRectF(
                    cx - radius,
                    cy - radius,
                    radius * 2,
                    radius * 2,
                ),
                45 * 16,
                90 * 16,
            )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(
            QPointF(cx, cy - S(1)),
            S(2.6),
            S(2.6),
        )

        if self.internet_status == "offline":
            painter.setPen(pen)
            painter.drawLine(
                QPointF(rect.center().x() - S(15), rect.center().y() - S(14)),
                QPointF(rect.center().x() + S(15), rect.center().y() + S(14)),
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

    def _icon_gear(self, painter, rect, fg):
        """Outlined cog: eight square-ish teeth around a ring with a hole."""
        center = rect.center()
        outer = rect.width() * 0.31
        inner = outer * 0.76
        teeth = 8
        pitch = math.tau / teeth

        # Each tooth is a trapezoid; the gap between teeth sits on the inner radius.
        points = []
        for k in range(teeth):
            a = k * pitch - math.pi / 2

            for angle, radius in (
                (a - pitch * 0.30, inner),
                (a - pitch * 0.16, outer),
                (a + pitch * 0.16, outer),
                (a + pitch * 0.30, inner),
            ):
                points.append(
                    QPointF(
                        center.x() + math.cos(angle) * radius,
                        center.y() + math.sin(angle) * radius,
                    )
                )

        path = QPainterPath()
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)
        path.closeSubpath()

        pen = QPen(
            fg,
            max(2, S(2.6)),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.drawPath(path)
        painter.drawEllipse(center, outer * 0.36, outer * 0.36)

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