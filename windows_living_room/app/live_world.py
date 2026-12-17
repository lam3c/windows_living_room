"""Live World: news and market information for Windows Living Room."""

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QBrush, QColor, QDesktopServices, QFont, QFontMetrics,
    QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from .theme import S, font
from . import theme


# Each category lists feeds in priority order; the next one is only
# tried when the previous one returns nothing.
FEEDS = {
    "Local News": [
        "https://www.the-star.co.ke/rss/",
        "https://news.google.com/rss?hl=en-KE&gl=KE&ceid=KE:en",
    ],
    "World News": ["https://feeds.bbci.co.uk/news/world/rss.xml"],
    "Technology": ["https://techcrunch.com/feed/"],
    "Entertainment": ["https://variety.com/feed/"],
}

CATEGORIES = [
    "Local News",
    "World News",
    "Technology",
    "Entertainment",
    "Markets",
]

# Tint used for cards that have no picture.
CATEGORY_TINT = {
    "Local News": "#2f9e6e",
    "World News": "#4f7cff",
    "Technology": "#8a5cf5",
    "Entertainment": "#e0567a",
    "Markets": "#d9a23a",
}

MARKET_SYMBOLS = {
    "S&P 500": "%5EGSPC",
    "NASDAQ": "%5EIXIC",
    "Gold": "GC%3DF",
    "Oil": "CL%3DF",
    "Bitcoin": "BTC-USD",
}

UP = QColor("#3ddc97")
DOWN = QColor("#ff6b6b")

BROWSER_UA = (
    b"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    b"AppleWebKit/537.36 (KHTML, like Gecko) "
    b"Chrome/124.0 Safari/537.36"
)


def _wrap(text, fm, width, max_lines):
    """Greedy word wrap that elides the last line."""
    words = text.split()
    lines, current = [], ""

    for word in words:
        trial = f"{current} {word}".strip()

        if fm.horizontalAdvance(trial) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = word

    if current:
        lines.append(current)

    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fm.elidedText(
            lines[-1] + " …", Qt.TextElideMode.ElideRight, width
        )

    return [
        fm.elidedText(l, Qt.TextElideMode.ElideRight, width)
        for l in lines
    ]


def _ago(stamp):
    if not stamp:
        return ""

    try:
        try:
            moment = parsedate_to_datetime(stamp)
        except (TypeError, ValueError):
            moment = datetime.fromisoformat(
                stamp.strip().replace("Z", "+00:00")
            )

        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)

        seconds = (
            datetime.now(timezone.utc) - moment
        ).total_seconds()
    except (TypeError, ValueError, AttributeError):
        return ""

    if seconds < 3600:
        return f"{max(1, int(seconds // 60))}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


class StoryCard(QPushButton):
    """A TV-style card: picture, source, headline and summary.

    The same widget draws news stories (with an optional featured
    layout) and market tiles with a sparkline.
    """

    def __init__(self, item, tint, featured=False, parent=None):
        super().__init__(parent)

        self.item = item
        self.tint = QColor(tint)
        self.featured = featured
        self.pixmap = None

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(
            S(700) if featured else S(350),
            S(430),
        )

    def set_picture(self, pixmap):
        self.pixmap = pixmap
        self.update()

    # ------------------------------------------------------

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        active = self.hasFocus() or self.underMouse()
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        radius = S(22)

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)

        p.save()
        p.setClipPath(clip)
        p.fillRect(rect, theme.SURFACE)

        if self.item.get("kind") == "market":
            self._paint_market(p, rect)
        elif self.featured:
            self._paint_featured(p, rect)
        else:
            self._paint_story(p, rect)

        p.restore()

        # Border / focus ring
        if active:
            pen = QPen(QColor("#ffffff"), max(2, S(3)))
        else:
            pen = QPen(QColor("#272b34"), 1)

        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
        p.end()

    # ------------------------------------------------------

    def _draw_picture(self, p, target):
        """Cover-crop the picture, or a tinted placeholder."""
        if self.pixmap and not self.pixmap.isNull():
            scaled = self.pixmap.scaled(
                target.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            dx = (scaled.width() - target.width()) / 2
            dy = (scaled.height() - target.height()) / 2
            p.drawPixmap(
                target,
                scaled,
                QRectF(dx, dy, target.width(), target.height()),
            )
            return

        grad = QLinearGradient(target.topLeft(), target.bottomRight())
        grad.setColorAt(0, theme.mix(
            theme.SURFACE_HI, self.tint, 0.55))
        grad.setColorAt(1, theme.mix(
            theme.SURFACE, self.tint, 0.12))
        p.fillRect(target, QBrush(grad))

        # Large faint initial of the source as artwork.
        source = (self.item.get("source") or "L").strip()
        p.setPen(QColor(255, 255, 255, 38))
        p.setFont(font(150, QFont.Weight.Bold))
        p.drawText(
            target,
            Qt.AlignmentFlag.AlignCenter,
            source[:1].upper(),
        )

    def _chip(self, p, x, y, text):
        f = font(12, QFont.Weight.Bold)
        p.setFont(f)
        fm = QFontMetrics(f)
        w = fm.horizontalAdvance(text) + S(22)
        h = fm.height() + S(10)
        chip = QRectF(x, y, w, h)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(11, 12, 15, 190))
        p.drawRoundedRect(chip, h / 2, h / 2)

        p.setBrush(self.tint)
        p.drawEllipse(QPointF(x + S(12), y + h / 2), S(3.5), S(3.5))

        p.setPen(QColor("#ffffff"))
        p.drawText(
            chip.adjusted(S(20), 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter,
            text,
        )

    def _paint_story(self, p, rect):
        pad = S(22)
        pic_h = rect.height() * 0.50
        pic = QRectF(rect.left(), rect.top(), rect.width(), pic_h)

        self._draw_picture(p, pic)

        fade = QLinearGradient(pic.bottomLeft() - QPointF(0, S(60)),
                               pic.bottomLeft())
        fade.setColorAt(0, QColor(22, 24, 29, 0))
        fade.setColorAt(1, theme.SURFACE)
        p.fillRect(pic, QBrush(fade))

        self._chip(p, rect.left() + pad, rect.top() + pad,
                   self.item.get("source", ""))

        x = rect.left() + pad
        width = rect.width() - pad * 2
        y = pic.bottom() + S(8)

        title_font = font(21, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor("#ffffff"))
        fm = QFontMetrics(title_font)

        for line in _wrap(self.item.get("title", ""), fm, width, 3):
            p.drawText(QPointF(x, y + fm.ascent()), line)
            y += fm.height() + S(1)

        summary = self.item.get("summary", "")
        sum_font = font(14)
        p.setFont(sum_font)
        p.setPen(QColor("#9aa0ab"))
        sfm = QFontMetrics(sum_font)
        y += S(6)
        room = int((rect.bottom() - pad - S(22) - y) // sfm.height())

        for line in _wrap(summary, sfm, width, max(0, min(3, room))):
            p.drawText(QPointF(x, y + sfm.ascent()), line)
            y += sfm.height()

        age = self.item.get("age", "")

        if age:
            p.setFont(font(12, QFont.Weight.DemiBold))
            p.setPen(QColor("#6f7685"))
            p.drawText(
                QRectF(x, rect.bottom() - pad - S(18), width, S(18)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                age.upper(),
            )

    def _paint_featured(self, p, rect):
        self._draw_picture(p, rect)

        fade = QLinearGradient(
            QPointF(0, rect.top() + rect.height() * 0.30),
            QPointF(0, rect.bottom()),
        )
        fade.setColorAt(0, QColor(11, 12, 15, 0))
        fade.setColorAt(1, QColor(11, 12, 15, 245))
        p.fillRect(rect, QBrush(fade))

        pad = S(34)
        self._chip(p, rect.left() + pad, rect.top() + pad,
                   "TOP STORY  ·  " + self.item.get("source", ""))

        x = rect.left() + pad
        width = rect.width() - pad * 2

        sum_font = font(16)
        sfm = QFontMetrics(sum_font)
        title_font = font(36, QFont.Weight.Bold)
        fm = QFontMetrics(title_font)

        summary_lines = _wrap(self.item.get("summary", ""),
                              sfm, width, 2)
        title_lines = _wrap(self.item.get("title", ""), fm, width, 3)

        total = (
            len(title_lines) * (fm.height() + S(2))
            + S(10)
            + len(summary_lines) * sfm.height()
        )
        y = rect.bottom() - pad - total

        p.setFont(title_font)
        p.setPen(QColor("#ffffff"))

        for line in title_lines:
            p.drawText(QPointF(x, y + fm.ascent()), line)
            y += fm.height() + S(2)

        y += S(10)
        p.setFont(sum_font)
        p.setPen(QColor("#c4c9d3"))

        for line in summary_lines:
            p.drawText(QPointF(x, y + sfm.ascent()), line)
            y += sfm.height()

    def _paint_market(self, p, rect):
        pad = S(26)
        change = self.item.get("change")
        colour = (
            UP if change is not None and change >= 0
            else DOWN if change is not None
            else QColor("#9aa0ab")
        )

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, theme.mix(theme.SURFACE_HI, colour, 0.10))
        grad.setColorAt(1, theme.SURFACE)
        p.fillRect(rect, QBrush(grad))

        p.setFont(font(13, QFont.Weight.Bold))
        p.setPen(QColor("#9aa0ab"))
        p.drawText(
            QPointF(rect.left() + pad, rect.top() + pad + S(14)),
            "MARKET",
        )

        p.setFont(font(28, QFont.Weight.Bold))
        p.setPen(QColor("#ffffff"))
        p.drawText(
            QPointF(rect.left() + pad, rect.top() + pad + S(62)),
            self.item.get("title", ""),
        )

        p.setFont(font(34, QFont.Weight.Bold))
        p.drawText(
            QPointF(rect.left() + pad, rect.top() + pad + S(120)),
            self.item.get("price_text", ""),
        )

        if change is None:
            text = "Latest rate"
        else:
            text = f"{'▲' if change >= 0 else '▼'} {abs(change):.2f}%"

        p.setFont(font(18, QFont.Weight.DemiBold))
        p.setPen(colour)
        p.drawText(
            QPointF(rect.left() + pad, rect.top() + pad + S(158)),
            text,
        )

        series = self.item.get("series") or []

        if len(series) > 2:
            area = QRectF(
                rect.left() + pad,
                rect.top() + pad + S(190),
                rect.width() - pad * 2,
                rect.height() - pad * 2 - S(190),
            )
            lo, hi = min(series), max(series)
            span = (hi - lo) or 1
            path = QPainterPath()

            for i, v in enumerate(series):
                x = area.left() + area.width() * i / (len(series) - 1)
                y = area.bottom() - area.height() * (v - lo) / span

                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)

            fill = QPainterPath(path)
            fill.lineTo(area.right(), area.bottom())
            fill.lineTo(area.left(), area.bottom())
            fill.closeSubpath()

            wash = QLinearGradient(area.topLeft(), area.bottomLeft())
            top = QColor(colour)
            top.setAlpha(80)
            bottom = QColor(colour)
            bottom.setAlpha(0)
            wash.setColorAt(0, top)
            wash.setColorAt(1, bottom)

            p.fillPath(fill, QBrush(wash))
            p.setPen(QPen(colour, max(2, S(3)),
                          Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)


class LiveWorldPage(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setStyleSheet(
            f"background:{theme.BG.name()}; color:white;"
        )

        self.network = QNetworkAccessManager(self)

        self.category = "Local News"
        self.category_buttons = {}
        self.card_buttons = []
        self.news = {name: [] for name in FEEDS}
        self.markets = {}
        self.images = {}          # url -> QPixmap
        self.image_pending = set()
        self._feed_index = {name: 0 for name in FEEDS}

        self.focus_area = "categories"
        self.selected_card = 0

        self._build_ui()

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(600000)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start()

        QTimer.singleShot(500, self.refresh)

    # --------------------------------------------------
    # Interface
    # --------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(S(76), S(104), S(76), S(36))
        root.setSpacing(S(20))

        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(S(2))

        title = QLabel("Live World")
        title.setFont(font(44, QFont.Weight.Bold))

        subtitle = QLabel(
            "The stories and developments shaping the world."
        )
        subtitle.setFont(font(17))
        subtitle.setStyleSheet(f"color:{theme.MUTED.name()};")

        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading)
        header.addStretch()

        self.status = QLabel("CONNECTING")
        self.status.setFont(font(13, QFont.Weight.Bold))
        self.status.setStyleSheet(self._status_style(theme.MUTED.name()))
        header.addWidget(
            self.status, 0, Qt.AlignmentFlag.AlignVCenter
        )
        root.addLayout(header)

        # Market ticker
        self.market_row = QHBoxLayout()
        self.market_row.setSpacing(S(12))
        root.addLayout(self.market_row)
        self._update_market_strip()

        # Category navigation
        self.category_row = QHBoxLayout()
        self.category_row.setSpacing(S(12))

        for name in CATEGORIES:
            button = QPushButton(name)
            button.setFont(font(17, QFont.Weight.DemiBold))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setMinimumHeight(S(48))
            button.setStyleSheet(self._category_style(name == self.category))
            button.clicked.connect(
                lambda checked=False, value=name:
                self.select_category(value)
            )
            self.category_buttons[name] = button
            self.category_row.addWidget(button)

        self.category_row.addStretch()
        root.addLayout(self.category_row)

        # Cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
        )
        self.scroll.viewport().setStyleSheet("background:transparent;")

        self.card_container = QWidget()
        self.card_container.setStyleSheet("background:transparent;")
        self.card_layout = QHBoxLayout(self.card_container)
        self.card_layout.setContentsMargins(S(4), S(8), S(4), S(12))
        self.card_layout.setSpacing(S(20))
        self.card_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.card_layout.addStretch()

        self.scroll.setWidget(self.card_container)
        root.addWidget(self.scroll, 1)

        self.footer = QLabel(
            "Select a story to open its original source."
        )
        self.footer.setFont(font(13))
        self.footer.setStyleSheet(f"color:{theme.MUTED.name()};")
        root.addWidget(self.footer)

        self._render_cards()

    def _status_style(self, colour):
        return (
            f"color:{colour}; background:#16181d;"
            "border:1px solid #272b34; border-radius:14px;"
            "padding:6px 14px;"
        )

    def _set_status(self, text, colour=None):
        self.status.setText(text)
        self.status.setStyleSheet(
            self._status_style(colour or theme.MUTED.name())
        )

    def _category_style(self, selected):
        if selected:
            return """
                QPushButton {
                    background:#ffffff;
                    color:#0b0c0f;
                    border:1px solid white;
                    border-radius:24px;
                    padding:8px 24px;
                }
            """

        return """
            QPushButton {
                background:#16181d;
                color:#b7bdc8;
                border:1px solid #272b34;
                border-radius:24px;
                padding:8px 24px;
            }
            QPushButton:hover, QPushButton:focus {
                background:#1f222a;
                color:white;
                border:2px solid #ffffff;
            }
        """

    # --------------------------------------------------
    # Categories and cards
    # --------------------------------------------------

    def select_category(self, name):
        self.category = name
        self.selected_card = 0

        for category, button in self.category_buttons.items():
            button.setStyleSheet(
                self._category_style(category == name)
            )

        self._render_cards()

        # Qt scrolls to the focused card on a stale layout; reset
        # once the new cards have been laid out.
        QTimer.singleShot(
            0, lambda: self.scroll.horizontalScrollBar().setValue(0)
        )

    def _clear_cards(self):
        while self.card_layout.count():
            item = self.card_layout.takeAt(0)
            widget = item.widget()

            if widget:
                widget.setParent(None)
                widget.deleteLater()

        self.card_buttons.clear()

    def _render_cards(self):
        self._clear_cards()

        if self.category == "Markets":
            items = self._market_cards()
        else:
            items = self.news.get(self.category, [])

        if not items:
            items = [{
                "title": "Waiting for updates",
                "source": "Live World",
                "summary": (
                    "Information will appear here when "
                    "the data feed becomes available."
                ),
                "url": "",
            }]

        tint = CATEGORY_TINT.get(self.category, "#4f7cff")

        for index, item in enumerate(items[:12]):
            card = StoryCard(
                item,
                tint,
                featured=(
                    index == 0
                    and self.category != "Markets"
                    and len(items) > 1
                ),
            )
            card.clicked.connect(
                lambda checked=False, url=item.get("url", ""):
                self._open_story(url)
            )

            picture = self.images.get(item.get("image", ""))

            if picture:
                card.set_picture(picture)
            elif item.get("image"):
                self._fetch_image(item["image"])

            self.card_layout.addWidget(card)
            self.card_buttons.append(card)

        self.card_layout.addStretch()

        if self.focus_area == "cards" and self.card_buttons:
            self.selected_card = min(
                self.selected_card,
                len(self.card_buttons) - 1,
            )
            self.card_buttons[self.selected_card].setFocus()

    def _open_story(self, url):
        if url:
            QDesktopServices.openUrl(QUrl(url))

    # --------------------------------------------------
    # Network
    # --------------------------------------------------

    def _get(self, url, callback):
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", BROWSER_UA)
        request.setRawHeader(
            b"Accept",
            b"application/rss+xml, application/xml, "
            b"application/json, text/xml, image/*, */*",
        )
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        request.setTransferTimeout(12000)

        reply = self.network.get(request)

        def finished():
            success = reply.error() == (
                reply.NetworkError.NoError
            )
            data = bytes(reply.readAll()) if success else b""
            reply.deleteLater()
            callback(data)

        reply.finished.connect(finished)

    def refresh(self):
        self._set_status("UPDATING")

        for category in FEEDS:
            self._feed_index[category] = 0
            self._fetch_feed(category)

        self._refresh_markets()

    def _fetch_feed(self, category):
        urls = FEEDS[category]
        index = self._feed_index[category]

        if index >= len(urls):
            print(f"Live World: all feeds failed for {category}")
            self._mark_failed()
            return

        self._get(
            urls[index],
            lambda data, name=category:
            self._feed_received(name, data),
        )

    def _mark_failed(self):
        has_data = any(self.news.values()) or self.markets
        if has_data:
            self._set_status("PARTIAL DATA", "#d9a23a")
        else:
            self._set_status("OFFLINE", "#ff6b6b")

    # --------------------------------------------------
    # Pictures
    # --------------------------------------------------

    def _fetch_image(self, url):
        if not url or url in self.image_pending or url in self.images:
            return

        self.image_pending.add(url)
        self._get(url, lambda data, link=url: self._image_received(link, data))

    def _image_received(self, url, data):
        self.image_pending.discard(url)

        if not data:
            return

        pixmap = QPixmap()

        if not pixmap.loadFromData(data) or pixmap.isNull():
            return

        # Keep memory small; cards are at most ~700px wide.
        if pixmap.width() > 1000:
            pixmap = pixmap.scaledToWidth(
                1000, Qt.TransformationMode.SmoothTransformation
            )

        self.images[url] = pixmap

        for card in self.card_buttons:
            if card.item.get("image") == url:
                card.set_picture(pixmap)

    # --------------------------------------------------
    # RSS news
    # --------------------------------------------------

    @staticmethod
    def _clean_text(value):
        value = re.sub(r"<[^>]+>", " ", value or "")
        value = (
            value.replace("&amp;", "&")
            .replace("&nbsp;", " ")
            .replace("&#8217;", "'")
            .replace("&#8211;", "-")
            .replace("&quot;", '"')
        )
        value = re.sub(r"\s+", " ", value)
        return value.strip()

    @staticmethod
    def _child_text(element, name):
        for child in element:
            if child.tag.split("}")[-1] == name:
                if name == "link":
                    return (
                        child.attrib.get("href")
                        or child.text
                        or ""
                    )
                return child.text or ""
        return ""

    @staticmethod
    def _find_image(element):
        """Best picture URL for an RSS/Atom entry, or ''."""
        for child in element.iter():
            tag = child.tag.split("}")[-1]
            url = child.attrib.get("url") or ""

            if tag == "thumbnail" and url:
                return url

            if tag in ("content", "enclosure") and url:
                kind = child.attrib.get("type", "")
                medium = child.attrib.get("medium", "")

                if (
                    kind.startswith("image")
                    or medium == "image"
                    or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I)
                ):
                    return url

        blob = "".join(
            (child.text or "")
            for child in element.iter()
            if child.tag.split("}")[-1]
            in ("description", "encoded", "summary", "content")
        )
        match = re.search(
            r"""<img[^>]+src=["']([^"']+)["']""", blob, re.I
        )

        return match.group(1) if match else ""

    def _feed_received(self, category, data):
        if not data:
            print(f"Live World: no data for {category}")
            self._feed_index[category] += 1
            self._fetch_feed(category)
            return

        try:
            root = ET.fromstring(data)
            entries = []

            for element in root.iter():
                tag = element.tag.split("}")[-1]

                if tag not in ("item", "entry"):
                    continue

                title = self._child_text(element, "title")
                link = self._child_text(element, "link")
                description = (
                    self._child_text(element, "description")
                    or self._child_text(element, "summary")
                )
                stamp = (
                    self._child_text(element, "pubDate")
                    or self._child_text(element, "published")
                    or self._child_text(element, "updated")
                )

                if not title:
                    continue

                entries.append({
                    "title": self._clean_text(title),
                    "source": category,
                    "summary": self._clean_text(description)[:220],
                    "url": link.strip(),
                    "image": self._find_image(element),
                    "age": _ago(stamp),
                })

                if len(entries) >= 12:
                    break

            if entries:
                self.news[category] = entries

                if category == self.category:
                    self._render_cards()

                self._set_status("LIVE", "#3ddc97")
            else:
                self._feed_index[category] += 1
                self._fetch_feed(category)

        except ET.ParseError:
            print(f"Live World: invalid RSS feed: {category}")
            self._feed_index[category] += 1
            self._fetch_feed(category)

    # --------------------------------------------------
    # Markets
    # --------------------------------------------------

    def _refresh_markets(self):
        for name, symbol in MARKET_SYMBOLS.items():
            url = (
                "https://query1.finance.yahoo.com/v8/finance/"
                f"chart/{symbol}?range=1d&interval=5m"
            )

            self._get(
                url,
                lambda data, label=name:
                self._market_received(label, data),
            )

        self._get(
            "https://api.frankfurter.dev/v1/latest"
            "?base=USD&symbols=KES",
            self._exchange_received,
        )

    def _market_received(self, name, data):
        if not data:
            print(f"Live World: no market data for {name}")
            return

        try:
            payload = json.loads(data)
            result = payload["chart"]["result"][0]
            meta = result["meta"]

            price = meta.get("regularMarketPrice")
            previous = (
                meta.get("chartPreviousClose")
                or meta.get("previousClose")
            )
            change = None

            if price is not None and previous:
                change = (price - previous) / previous * 100

            if price is None:
                return

            closes = result["indicators"]["quote"][0].get("close", [])

            self.markets[name] = {
                "price": price,
                "change": change,
                "currency": meta.get("currency", "USD"),
                "series": [c for c in closes if c is not None],
            }

            self._update_market_strip()

            if self.category == "Markets":
                self._render_cards()

        except (ValueError, KeyError, IndexError, TypeError):
            pass

    def _exchange_received(self, data):
        if not data:
            return

        try:
            payload = json.loads(data)
            rate = payload["rates"]["KES"]

            self.markets["USD/KES"] = {
                "price": rate,
                "change": None,
                "currency": "KES",
                "series": [],
            }

            self._update_market_strip()

            if self.category == "Markets":
                self._render_cards()

        except (ValueError, KeyError, TypeError):
            pass

    @staticmethod
    def _format_price(name, value):
        price = value["price"]
        currency = value["currency"]

        if name == "USD/KES":
            return f"{price:,.2f}"
        if currency == "USD":
            return f"${price:,.2f}"
        return f"{price:,.2f} {currency}"

    def _market_cards(self):
        cards = []

        for name, value in self.markets.items():
            cards.append({
                "kind": "market",
                "title": name,
                "price_text": self._format_price(name, value),
                "change": value.get("change"),
                "series": value.get("series", []),
                "url": "",
            })

        return cards

    def _update_market_strip(self):
        while self.market_row.count():
            item = self.market_row.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()

        names = ["S&P 500", "NASDAQ", "USD/KES", "Gold", "Bitcoin"]

        for name in names:
            value = self.markets.get(name)
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setFont(font(14, QFont.Weight.DemiBold))
            label.setStyleSheet("""
                background:#16181d;
                color:#dce1ea;
                border:1px solid #272b34;
                border-radius:18px;
                padding:9px 18px;
            """)

            if value:
                change = value.get("change")
                move = ""

                if change is not None:
                    colour = UP.name() if change >= 0 else DOWN.name()
                    arrow = "▲" if change >= 0 else "▼"
                    move = (
                        f" <span style='color:{colour};'>"
                        f"{arrow} {abs(change):.2f}%</span>"
                    )

                label.setText(
                    f"<span style='color:#9aa0ab;'>{name}</span>"
                    f"&nbsp;&nbsp;<b>{self._format_price(name, value)}"
                    f"</b>{move}"
                )
            else:
                label.setText(
                    f"<span style='color:#9aa0ab;'>{name}</span>"
                    "&nbsp;&nbsp;—"
                )

            self.market_row.addWidget(label)

        self.market_row.addStretch()

    # --------------------------------------------------
    # Controller and keyboard
    # --------------------------------------------------

    def focus_in(self):
        self.focus_area = "categories"
        self.category_buttons[self.category].setFocus()

    def focus_out(self):
        self.clearFocus()

    def handle_key(self, key):
        if key == Qt.Key.Key_Left:
            if self.focus_area == "categories":
                current = CATEGORIES.index(self.category)
                self.select_category(
                    CATEGORIES[max(0, current - 1)]
                )
                self.category_buttons[self.category].setFocus()
            else:
                self._move_card(-1)
            return True

        if key == Qt.Key.Key_Right:
            if self.focus_area == "categories":
                current = CATEGORIES.index(self.category)
                self.select_category(
                    CATEGORIES[min(
                        len(CATEGORIES) - 1,
                        current + 1,
                    )]
                )
                self.category_buttons[self.category].setFocus()
            else:
                self._move_card(1)
            return True

        if key == Qt.Key.Key_Down:
            if self.focus_area == "categories":
                self.focus_area = "cards"
                self.selected_card = 0

                if self.card_buttons:
                    self.card_buttons[0].setFocus()
            return True

        if key == Qt.Key.Key_Up:
            self.focus_area = "categories"
            self.category_buttons[self.category].setFocus()
            return True

        if key in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            if self.focus_area == "cards" and self.card_buttons:
                self.card_buttons[self.selected_card].click()
            return True

        return False

    def _move_card(self, delta):
        if not self.card_buttons:
            return

        self.selected_card = max(
            0,
            min(
                len(self.card_buttons) - 1,
                self.selected_card + delta,
            ),
        )

        target = self.card_buttons[self.selected_card]
        target.setFocus()
        self.scroll.ensureWidgetVisible(target, S(60), S(20))

    def shutdown(self):
        self.refresh_timer.stop()