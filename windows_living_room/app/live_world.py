
"""Live World: news and market information for Windows Living Room."""

import json
import re
import xml.etree.ElementTree as ET

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkRequest,
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QFrame, QSizePolicy,
)

from .theme import S, font
from . import theme


FEEDS = {
    "Local News": "https://www.the-star.co.ke/rss/",
    "World News": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Technology": "https://techcrunch.com/feed/",
    "Entertainment": "https://variety.com/feed/",
}

CATEGORIES = [
    "Local News",
    "World News",
    "Technology",
    "Entertainment",
    "Markets",
]

MARKET_SYMBOLS = {
    "S&P 500": "%5EGSPC",
    "NASDAQ": "%5EIXIC",
    "Gold": "GC%3DF",
    "Oil": "CL%3DF",
    "Bitcoin": "BTC-USD",
}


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
        root.setContentsMargins(S(76), S(112), S(76), S(45))
        root.setSpacing(S(25))

        header = QHBoxLayout()

        heading = QVBoxLayout()

        title = QLabel("Live World")
        title.setFont(font(42, QFont.Weight.Bold))

        subtitle = QLabel(
            "The stories and developments shaping the world."
        )
        subtitle.setFont(font(17))
        subtitle.setStyleSheet(
            f"color:{theme.MUTED.name()};"
        )

        heading.addWidget(title)
        heading.addWidget(subtitle)

        header.addLayout(heading)
        header.addStretch()

        self.status = QLabel("CONNECTING")
        self.status.setFont(font(13, QFont.Weight.DemiBold))
        self.status.setStyleSheet(
            f"color:{theme.MUTED.name()};"
        )
        header.addWidget(self.status)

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
            button.setStyleSheet(self._category_style(False))

            button.clicked.connect(
                lambda checked=False, value=name:
                self.select_category(value)
            )

            self.category_buttons[name] = button
            self.category_row.addWidget(button)

        self.category_row.addStretch()
        root.addLayout(self.category_row)

        # News cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
            "QScrollBar:horizontal { height:5px; }"
            "QScrollBar::handle:horizontal { "
            "background:#454b58; border-radius:2px; }"
        )

        self.card_container = QWidget()
        self.card_layout = QHBoxLayout(self.card_container)
        self.card_layout.setContentsMargins(
            S(2), S(8), S(2), S(12)
        )
        self.card_layout.setSpacing(S(18))
        self.card_layout.addStretch()

        self.scroll.setWidget(self.card_container)
        root.addWidget(self.scroll, 1)

        self.footer = QLabel(
            "Select a story to open its original source."
        )
        self.footer.setFont(font(13))
        self.footer.setStyleSheet(
            f"color:{theme.MUTED.name()};"
        )
        root.addWidget(self.footer)

        self._render_cards()

    def _category_style(self, selected):
        if selected:
            return """
                QPushButton {
                    background:#ffffff;
                    color:#111318;
                    border:1px solid white;
                    border-radius:17px;
                    padding:8px 20px;
                }
            """

        return """
            QPushButton {
                background:#191c22;
                color:#b7bdc8;
                border:1px solid #292d36;
                border-radius:17px;
                padding:8px 20px;
            }
            QPushButton:hover, QPushButton:focus {
                background:#292e38;
                color:white;
                border:1px solid #727d91;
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

    def _clear_cards(self):
        while self.card_layout.count():
            item = self.card_layout.takeAt(0)
            widget = item.widget()

            if widget:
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

        for item in items[:12]:
            card = self._make_card(item)
            self.card_layout.addWidget(card)
            self.card_buttons.append(card)

        self.card_layout.addStretch()

        if self.focus_area == "cards" and self.card_buttons:
            self.selected_card = min(
                self.selected_card,
                len(self.card_buttons) - 1,
            )
            self.card_buttons[self.selected_card].setFocus()

    def _make_card(self, item):
        card = QPushButton()
        card.setFixedSize(S(350), S(300))
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        card.setStyleSheet("""
            QPushButton {
                text-align:left;
                background:#16191f;
                border:1px solid #292d36;
                border-radius:18px;
                padding:20px;
            }
            QPushButton:hover, QPushButton:focus {
                background:#222731;
                border:1px solid #75839a;
            }
        """)

        layout = QVBoxLayout(card)
        layout.setSpacing(S(13))

        source = QLabel(item.get("source", "Live World"))
        source.setFont(font(13, QFont.Weight.DemiBold))
        source.setStyleSheet("color:#8faaff;")
        source.setWordWrap(True)

        title = QLabel(item.get("title", ""))
        title.setFont(font(22, QFont.Weight.DemiBold))
        title.setWordWrap(True)
        title.setStyleSheet("color:white;")

        summary = QLabel(item.get("summary", ""))
        summary.setFont(font(15))
        summary.setWordWrap(True)
        summary.setStyleSheet("color:#aab1bd;")

        layout.addWidget(source)
        layout.addWidget(title)
        layout.addWidget(summary, 1)

        card.clicked.connect(
            lambda url=item.get("url", ""):
            self._open_story(url)
        )

        return card

    def _open_story(self, url):
        if url:
            QDesktopServices.openUrl(QUrl(url))

    # --------------------------------------------------
    # Network
    # --------------------------------------------------

    def _get(self, url, callback):
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(
            b"User-Agent",
            b"WindowsLivingRoom/1.0",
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
        self.status.setText("UPDATING")

        for category, url in FEEDS.items():
            self._get(
                url,
                lambda data, name=category:
                self._feed_received(name, data),
            )

        self._refresh_markets()

    # --------------------------------------------------
    # RSS news
    # --------------------------------------------------

    @staticmethod
    def _clean_text(value):
        value = re.sub(r"<[^>]+>", " ", value or "")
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

    def _feed_received(self, category, data):
        if not data:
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

                if not title:
                    continue

                entries.append({
                    "title": self._clean_text(title),
                    "source": category,
                    "summary": self._clean_text(
                        description
                    )[:190],
                    "url": link.strip(),
                })

                if len(entries) >= 12:
                    break

            if entries:
                self.news[category] = entries

            if category == self.category:
                self._render_cards()

            self.status.setText("LIVE FEEDS")

        except ET.ParseError:
            print(f"Live World: invalid RSS feed: {category}")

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
            return

        try:
            payload = json.loads(data)
            result = payload["chart"]["result"][0]
            meta = result["meta"]

            price = meta.get("regularMarketPrice")
            change = meta.get("regularMarketChangePercent")

            if price is None:
                return

            self.markets[name] = {
                "price": price,
                "change": change,
                "currency": meta.get("currency", "USD"),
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
            }

            self._update_market_strip()

            if self.category == "Markets":
                self._render_cards()

        except (ValueError, KeyError, TypeError):
            pass

    def _market_cards(self):
        cards = []

        for name, value in self.markets.items():
            price = value["price"]
            currency = value["currency"]
            change = value.get("change")

            formatted = f"{price:,.2f} {currency}"

            if change is None:
                movement = "Latest available exchange rate"
            else:
                movement = f"{change:+.2f}%"

            cards.append({
                "source": "MARKET DATA",
                "title": name,
                "summary": f"{formatted}\n{movement}",
                "url": "",
            })

        return cards

    def _update_market_strip(self):
        while self.market_row.count():
            item = self.market_row.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        names = [
            "S&P 500",
            "NASDAQ",
            "USD/KES",
            "Gold",
            "Bitcoin",
        ]

        for name in names:
            value = self.markets.get(name)

            if value:
                price = value["price"]
                currency = value["currency"]

                if name == "USD/KES":
                    display = f"{price:,.2f}"
                elif currency == "USD":
                    display = f"${price:,.2f}"
                else:
                    display = f"{price:,.2f} {currency}"
            else:
                display = "—"

            label = QLabel(f"{name}   {display}")
            label.setFont(font(13, QFont.Weight.DemiBold))
            label.setStyleSheet("""
                background:#191c22;
                color:#dce1ea;
                border:1px solid #292d36;
                border-radius:12px;
                padding:12px 15px;
            """)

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

        self.card_buttons[self.selected_card].setFocus()

        target = self.card_buttons[
            self.selected_card
        ]

        self.scroll.ensureWidgetVisible(
            target,
            S(30),
            S(20),
        )

    def shutdown(self):
        self.refresh_timer.stop()
