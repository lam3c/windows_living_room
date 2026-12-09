"""Ambient (idle) screen: big clock, slowly changing wallpaper and a few quiet cards.

Self-contained, like settings.py. It covers the whole window, watches for
inactivity by itself and wakes on any key, click, scroll or mouse movement.

Hook-up in main_window.py (three small additions):

    from .ambient import AmbientOverlay

    # in __init__, after self.settings = SettingsOverlay(self)
    self.ambient = AmbientOverlay(self, can_show=self._can_idle)

    # anywhere in the class
    def _can_idle(self):
        return not (
            self._closing
            or self.input_locked
            or self.web is not None
            or self.video.active
            or self.settings.isVisible()
        )

While can_show() is False (video, web app, settings...) the idle timer keeps
resetting, so the screen only appears after real inactivity.

Testing: press F10 to open it straight away.

Settings live in config.json (all optional, defaults below):
    ambient_enabled, ambient_idle_minutes, ambient_wallpaper_folder,
    ambient_city, ambient_calendar_url, ambient_news_feeds,
    ambient_show_weather / _calendar / _movie / _news, ambient_sponsored_text
"""

import html
import json
import random
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QApplication, QWidget

from . import config, theme
from .theme import S, font


DEFAULTS = {
    "ambient_enabled": True,
    "ambient_idle_minutes": 5,
    "ambient_wallpaper_folder": "",     # empty = use Wikimedia Commons landscapes
    "ambient_city": "Nairobi",
    "ambient_calendar_url": "",         # an iCal (.ics) link; empty = no calendar card
    "ambient_news_feeds": [
        "https://feeds.bbci.co.uk/news/world/africa/rss.xml",
        "https://feeds.bbci.co.uk/news/technology/rss.xml",
    ],
    "ambient_show_weather": True,
    "ambient_show_calendar": True,
    "ambient_show_movie": True,
    "ambient_show_news": True,
    "ambient_sponsored_text": "",       # empty = no sponsored card
}

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

REFRESH_SECONDS = 1800      # weather / news / movie are refreshed every 30 minutes
WALLPAPER_SECONDS = 45
NEWS_SECONDS = 12
DRIFT_SECONDS = 60          # the clock moves a little, to protect OLED screens
DIM_AFTER_SECONDS = 1800    # after 30 quiet minutes on screen, dim everything
MAX_CARDS = 4

E = QEvent.Type
INPUT_EVENTS = (
    E.KeyPress,
    E.KeyRelease,
    E.MouseButtonPress,
    E.MouseButtonRelease,
    E.MouseMove,
    E.Wheel,
)


def _flags(*items) -> int:
    value = 0
    for item in items:
        value |= int(getattr(item, "value", item))
    return value


A = Qt.AlignmentFlag
LEFT_V = _flags(A.AlignLeft, A.AlignVCenter)
RIGHT_V = _flags(A.AlignRight, A.AlignVCenter)
WRAP = _flags(A.AlignLeft, A.AlignTop, Qt.TextFlag.TextWordWrap)


# -------------------------------------------------------------
# Small helpers


def _json(data):
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8", "replace"))
    except ValueError:
        return None


def _condition(code) -> str:
    code = int(code or 0)
    if code == 0:
        return "Clear"
    if code == 1:
        return "Mostly clear"
    if code == 2:
        return "Partly cloudy"
    if code == 3:
        return "Overcast"
    if code in (45, 48):
        return "Fog"
    if 51 <= code <= 57:
        return "Drizzle"
    if 61 <= code <= 67:
        return "Rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if 80 <= code <= 82:
        return "Showers"
    if code >= 95:
        return "Thunderstorm"
    return "Cloudy"


def _ics_time(value: str):
    """Returns (datetime in local time without tzinfo, is_all_day)."""
    value = value.strip()
    try:
        if len(value) == 8:
            return datetime.strptime(value, "%Y%m%d"), True
        if value.endswith("Z"):
            utc = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            return utc.astimezone().replace(tzinfo=None), False
        return datetime.strptime(value[:15], "%Y%m%dT%H%M%S"), False
    except ValueError:
        return None, False


def parse_ics(text: str) -> list:
    """Minimal iCal reader: start time and title of each event.

    Repeating events (RRULE) are not expanded.
    """
    text = re.sub(r"\r?\n[ \t]", "", text)
    events, current = [], None

    for line in text.splitlines():
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            if current and "start" in current:
                events.append(current)
            current = None
        elif current is not None and ":" in line:
            name, _, value = line.partition(":")
            name = name.split(";")[0].upper()

            if name == "DTSTART":
                start, all_day = _ics_time(value)
                if start:
                    current["start"] = start
                    current["allday"] = all_day

            elif name == "SUMMARY":
                current["title"] = (
                    value.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()
                )

    return events


def _upcoming(events, limit=3) -> list:
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    horizon = today + timedelta(days=7)

    keep = []
    for event in events or []:
        start = event["start"]

        if event["allday"]:
            if today <= start < horizon:
                keep.append(event)
        elif now - timedelta(hours=1) <= start < horizon:
            keep.append(event)

    keep.sort(key=lambda e: e["start"])
    return keep[:limit]


def _when(start: datetime, all_day: bool) -> str:
    days = (start.date() - date.today()).days

    if days == 0:
        day = "Today"
    elif days == 1:
        day = "Tomorrow"
    else:
        day = start.strftime("%a")

    return f"{day}  ·  {'All day' if all_day else start.strftime('%H:%M')}"


# -------------------------------------------------------------
# The overlay


class AmbientOverlay(QWidget):

    def __init__(self, window, can_show=None, now_playing=None):
        """
        can_show     callable -> bool; False while something else owns the screen.
        now_playing  optional callable -> (title, artist, QPixmap or None) or None,
                     adds a "Now playing" card while music plays.
        """
        super().__init__(window)

        self._window = window
        self._can_show = can_show or (lambda: True)
        self._now_playing = now_playing

        self._cfg = {}
        self._cfg_at = 0.0
        self._reload_cfg()

        # idle tracking
        self._last = time.monotonic()
        self._last_pos = None
        self._opened = 0.0
        self._seconds = 0
        self._waking = False
        self._alpha = 0.0
        self._alpha_anim = None
        self._dx = 0
        self._dy = 0

        # wallpapers
        self._files = []
        self._backdrops = []
        self._wp_i = 0
        self._wp_cur = None
        self._wp_next = None
        self._wp_loading = False
        self._wp_anim = None
        self._fade = 0.0

        # data
        self._net = QNetworkAccessManager(self)
        self._fetched_at = 0.0
        self._geo = None
        self._weather = None
        self._events = None
        self._pick = None
        self._poster = None
        self._news_src = {}
        self._news = []
        self._news_i = 0
        self._np = None

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hide()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        # Installed after the main window's own filter, so this one runs first.
        QTimer.singleShot(0, lambda: QApplication.instance().installEventFilter(self))

    # ---------------------------------------------------------
    # Config

    def _reload_cfg(self):
        self._cfg = config.load()
        self._cfg_at = time.monotonic()

    def _opt(self, key):
        return self._cfg.get(key, DEFAULTS[key])

    # ---------------------------------------------------------
    # Public

    def poke(self):
        """Call this if some input (a controller, say) does not send Qt events."""
        self._last = time.monotonic()

    def open(self):
        if self.isVisible():
            return

        self._reload_cfg()

        self._waking = False
        self._opened = time.monotonic()
        self._seconds = 0
        self._dx = self._dy = 0
        self._wp_cur = self._wp_next = None
        self._alpha = 0.0

        self._files = self._scan(str(self._opt("ambient_wallpaper_folder") or "").strip())
        self._wp_i = 0

        self.setGeometry(self._window.rect())
        self.raise_()
        self._advance_wallpaper()
        self.show()
        self.setFocus()

        self._fade_alpha(1.0, 800)
        self._refresh_if_stale()

    # ---------------------------------------------------------
    # Idle detection and input

    def _tick(self):
        now = time.monotonic()

        if now - self._cfg_at > 20:
            self._reload_cfg()

        # Keep weather, news and the movie pick fresh in the background, so
        # the cards are already there when the screen opens.
        if self._opt("ambient_enabled"):
            self._refresh_if_stale()

        if not self.isVisible():
            if not self._opt("ambient_enabled"):
                return

            # Something else (video, web app, settings) owns the screen:
            # count idle time from the moment it is free again.
            if not self._can_show():
                self._last = now
                return

            minutes = max(1, int(self._opt("ambient_idle_minutes") or 5))

            if now - self._last >= minutes * 60:
                self.open()
            return

        self._seconds += 1
        n = self._seconds

        if n % NEWS_SECONDS == 0 and self._news:
            self._news_i = (self._news_i + 1) % len(self._news)

        if n % WALLPAPER_SECONDS == 0 or (
            n % 5 == 0 and self._wp_cur is None and self._wp_next is None
        ):
            self._advance_wallpaper()

        if n % DRIFT_SECONDS == 0:
            self._dx = random.randint(-S(14), S(14))
            self._dy = random.randint(-S(14), S(14))

        self._refresh_if_stale()
        self.update()

    def eventFilter(self, watched, event):
        kind = event.type()

        if kind == E.Resize and watched is self._window:
            if self.isVisible():
                self.setGeometry(self._window.rect())
                self._wp_cur = self._wp_next = None    # reloaded at the new size
            return False

        if kind not in INPUT_EVENTS:
            return False

        if kind == E.MouseMove:
            pos = event.globalPosition()
            last = self._last_pos

            if last is not None and (pos - last).manhattanLength() < 6:
                return False

            self._last_pos = pos

        if kind == E.KeyPress and event.key() == Qt.Key.Key_F11:
            return False

        if not self.isVisible():
            if (
                kind == E.KeyPress
                and event.key() == Qt.Key.Key_F10
                and not event.isAutoRepeat()
            ):
                self.open()
                return True

            self._last = time.monotonic()
            return False

        # Visible: the first input wakes the screen and is not passed on.
        # The first 0.6 s are ignored, so the Enter / A press that opened it
        # (a held key repeats) cannot close it again straight away.
        if (
            not self._waking
            and time.monotonic() - self._opened > 0.6
            and kind in (E.KeyPress, E.MouseButtonPress, E.MouseMove, E.Wheel)
        ):
            self._wake()

        return kind != E.MouseMove

    def keyPressEvent(self, event):
        event.accept()

    def _wake(self):
        self._waking = True
        self._fade_alpha(0.0, 350, self._finish_wake)

    def _finish_wake(self):
        if self._alpha > 0.01:
            return

        self.hide()
        self._waking = False
        self._last = time.monotonic()
        self._window.setFocus()

    # ---------------------------------------------------------
    # Animations

    def _fade_alpha(self, to, ms, done=None):
        if self._alpha_anim is not None:
            self._alpha_anim.stop()

        anim = QVariantAnimation(self)
        anim.setDuration(ms)
        anim.setStartValue(float(self._alpha))
        anim.setEndValue(float(to))
        anim.valueChanged.connect(self._on_alpha)

        if done:
            anim.finished.connect(done)

        self._alpha_anim = anim
        anim.start()

    def _on_alpha(self, value):
        self._alpha = float(value)
        self.update()

    def _on_fade(self, value):
        self._fade = float(value)
        self.update()

    def _fade_done(self):
        if self._wp_next is not None:
            self._wp_cur = self._wp_next
            self._wp_next = None

        self._fade = 0.0
        self.update()

    # ---------------------------------------------------------
    # Wallpapers

    def _scan(self, folder: str) -> list:
        if not folder:
            return []

        try:
            files = [
                str(f)
                for f in Path(folder).iterdir()
                if f.is_file() and f.suffix.lower() in IMAGE_EXT
            ]
        except OSError:
            return []

        random.shuffle(files)
        return files

    def _cover(self, pix: QPixmap) -> QPixmap:
        size = self.size()
        scaled = pix.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = (scaled.width() - size.width()) // 2
        y = (scaled.height() - size.height()) // 2
        return scaled.copy(x, y, size.width(), size.height())

    def _load_image(self, path: str):
        reader = QImageReader(path)
        reader.setAutoTransform(True)

        original = reader.size()
        if original.isValid():
            reader.setScaledSize(
                original.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            )

        image = reader.read()
        if image.isNull():
            return None

        return self._cover(QPixmap.fromImage(image))

    def _set_next(self, pix):
        self._wp_next = pix
        self._fade = 0.0

        if self._wp_anim is not None:
            self._wp_anim.stop()

        anim = QVariantAnimation(self)
        anim.setDuration(2500)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(self._on_fade)
        anim.finished.connect(self._fade_done)

        self._wp_anim = anim
        anim.start()

    def _advance_wallpaper(self):
        if self._wp_next is not None or self._wp_loading or self.width() < 10:
            return

        if self._files:
            path = self._files[self._wp_i % len(self._files)]
            self._wp_i += 1

            pix = self._load_image(path)
            if pix is not None:
                self._set_next(pix)
            return

        if self._backdrops:
            url = self._backdrops[self._wp_i % len(self._backdrops)]
            self._wp_i += 1
            self._wp_loading = True

            def got(data):
                self._wp_loading = False
                pix = QPixmap()

                if data and pix.loadFromData(data):
                    self._set_next(self._cover(pix))

            self._get(url, got)

    # ---------------------------------------------------------
    # Networking

    def _get(self, url, done, headers=None):
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(12000)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        request.setRawHeader(b"User-Agent", b"WindowsLivingRoom/1.0")

        for key, value in (headers or {}).items():
            request.setRawHeader(key.encode(), value.encode())

        reply = self._net.get(request)

        def finished():
            ok = reply.error() == QNetworkReply.NetworkError.NoError
            data = bytes(reply.readAll()) if ok else None

            if not ok:
                self._log(f"download failed ({reply.errorString()}) from {QUrl(url).host()}")

            reply.deleteLater()
            done(data)

        reply.finished.connect(finished)

    def _log(self, text):
        print("Ambient:", text)

    def _retry_soon(self):
        """After a failed download, try everything again in about a minute."""
        self._fetched_at = time.monotonic() - REFRESH_SECONDS + 60

    def _refresh_if_stale(self):
        now = time.monotonic()

        if self._fetched_at and now - self._fetched_at < REFRESH_SECONDS:
            return

        self._fetched_at = now

        if self._opt("ambient_show_weather"):
            self._load_weather()

        if self._opt("ambient_show_calendar") and str(self._opt("ambient_calendar_url")).strip():
            self._load_calendar()

        if self._opt("ambient_show_news"):
            self._load_news()

        if self._opt("ambient_show_movie"):
            self._load_movie()

        if not self._backdrops:
            self._load_wallpapers()

    # --- weather (Open-Meteo, no key needed)

    def _load_weather(self):
        city = str(self._opt("ambient_city") or "").strip()
        if not city:
            return

        if self._geo and self._geo[0] == city:
            self._load_forecast()
            return

        def got(data):
            results = (_json(data) or {}).get("results") or []
            if not results:
                self._log(f"weather: could not find the place '{city}'")
                self._retry_soon()
                return

            first = results[0]
            self._geo = (city, first["latitude"], first["longitude"], first.get("name") or city)
            self._load_forecast()

        self._get(
            "https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + quote(city),
            got,
        )

    def _load_forecast(self):
        _, lat, lon, place = self._geo

        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,weather_code"
            "&daily=weather_code,temperature_2m_max,temperature_2m_min"
            "&timezone=auto&forecast_days=3"
        )

        def got(data):
            j = _json(data)
            if not j:
                self._log("weather: no forecast received")
                self._retry_soon()
                return

            try:
                daily = j["daily"]
                days = []

                for i, text in enumerate(daily["time"]):
                    name = "Today" if i == 0 else datetime.strptime(text, "%Y-%m-%d").strftime("%a")
                    days.append(
                        (
                            name,
                            daily["weather_code"][i],
                            daily["temperature_2m_max"][i],
                            daily["temperature_2m_min"][i],
                        )
                    )

                self._weather = {
                    "place": place,
                    "temp": j["current"]["temperature_2m"],
                    "code": j["current"]["weather_code"],
                    "days": days,
                }
                self._log(f"weather ok ({place})")
                self.update()

            except (KeyError, IndexError, ValueError, TypeError) as error:
                self._log(f"weather: unexpected forecast data ({error!r})")
                self._retry_soon()

        self._get(url, got)

    # --- calendar (iCal link)

    def _load_calendar(self):
        url = str(self._opt("ambient_calendar_url")).strip()

        if url.lower().startswith("webcal://"):
            url = "https://" + url[9:]

        def got(data):
            if data is None:
                self._retry_soon()
                return

            self._events = parse_ics(data.decode("utf-8", "replace"))
            self._log(f"calendar ok ({len(self._events)} events)")
            self.update()

        self._get(url, got)

    # --- news (RSS)

    def _load_news(self):
        feeds = [
            str(u).strip()
            for u in (self._opt("ambient_news_feeds") or [])
            if str(u).strip()
        ]

        for url in feeds[:4]:
            self._get(url, lambda data, u=url: self._got_feed(u, data))

    def _got_feed(self, url, data):
        items = []

        if data:
            try:
                root = ET.fromstring(data)
                source = (root.findtext("channel/title") or "").strip()

                for node in root.iter("item"):
                    title = html.unescape((node.findtext("title") or "").strip())

                    if title:
                        items.append((title, source))

                    if len(items) >= 6:
                        break

            except ET.ParseError:
                self._log(f"news: not a readable RSS feed ({QUrl(url).host()})")

        if not items:
            self._retry_soon()

        self._news_src[url] = items

        lists = [v for v in self._news_src.values() if v]
        merged = []

        for i in range(6):
            for lst in lists:
                if i < len(lst):
                    merged.append(lst[i])

        self._news = merged
        self._news_i = min(self._news_i, max(0, len(merged) - 1))
        if merged:
            self._log(f"news ok ({len(merged)} headlines)")
        self.update()

    # --- movie pick (TMDB)

    def _load_movie(self):
        credential = config.tmdb_credential()
        if not credential:
            self._log("movie pick skipped: no TMDB key set")
            return

        language = quote(str(self._cfg.get("tmdb_language") or "en-US"))
        url = f"https://api.themoviedb.org/3/trending/movie/week?language={language}"
        headers = {}

        if len(credential) > 40:
            headers["Authorization"] = "Bearer " + credential
        else:
            url += "&api_key=" + quote(credential)

        def got(data):
            results = [
                movie
                for movie in (_json(data) or {}).get("results", [])
                if movie.get("poster_path")
            ]

            if not results:
                self._log("movie pick: TMDB returned nothing")
                self._retry_soon()
                return

            movie = results[date.today().toordinal() % min(len(results), 10)]

            self._pick = {
                "title": movie.get("title") or "",
                "year": (movie.get("release_date") or "")[:4],
                "rating": float(movie.get("vote_average") or 0),
            }

            self._get(
                "https://image.tmdb.org/t/p/w342" + movie["poster_path"],
                self._got_poster,
            )

            self._log(f"movie pick ok ({self._pick['title']})")
            self.update()

        self._get(url, got, headers)

    def _load_wallpapers(self):
        url = (
            "https://commons.wikimedia.org/w/api.php"
            "?action=query"
            "&generator=categorymembers"
            "&gcmtitle=Category:Landscape_photography"
            "&gcmtype=file"
            "&gcmnamespace=6"
            "&prop=imageinfo"
            "&iiprop=url%7Cextmetadata"
            "&iiurlwidth=1920"
            "&format=json"
        )

        def got(data):
            payload = _json(data) or {}
            pages = payload.get("query", {}).get("pages", {})

            wallpapers = []
            credits = {}

            for page in pages.values():
                image_info = page.get("imageinfo") or []
                if not image_info:
                    continue

                info = image_info[0]
                image_url = info.get("thumburl") or info.get("url")

                if not image_url or not image_url.startswith("https://"):
                    continue

                metadata = info.get("extmetadata") or {}

                def metadata_value(key):
                    value = metadata.get(key, {}).get("value", "")

                    value = re.sub(r"<[^>]*>", "", str(value))
                    return html.unescape(value).strip()

                artist = metadata_value("Artist") or "Unknown Author"
                license_name = metadata_value("LicenseShortName") or "See source page"

                source = info.get("descriptionurl", "")

                wallpapers.append(image_url)
                credits[image_url] = {
                    "artist": artist,
                    "license": license_name,
                    "source": source,
                }

            if not wallpapers:
                self._log("wallpapers: Wikimedia returned no usable images")
                self._retry_soon()
                return

            import random
            random.shuffle(wallpapers)

            self._backdrops = wallpapers
            self._wallpaper_credits = credits
            self._wp_i = -1

            self._log(f"wallpapers: loaded {len(wallpapers)} Wikimedia images")
            self._advance_wallpaper()

        self._get(url, got)

    def _got_poster(self, data):
        pix = QPixmap()

        if data and pix.loadFromData(data):
            self._poster = pix
            self.update()

    # ---------------------------------------------------------
    # Painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        p.setOpacity(self._alpha)

        w, h = self.width(), self.height()

        # Background: wallpaper (or a soft gradient) with the next one fading in.
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0.0, theme.SURFACE_HI)
        base.setColorAt(1.0, theme.BG)
        p.fillRect(self.rect(), base)

        if self._wp_cur is not None:
            p.drawPixmap(0, 0, self._wp_cur)

        if self._wp_next is not None:
            p.setOpacity(self._alpha * self._fade)
            p.drawPixmap(0, 0, self._wp_next)
            p.setOpacity(self._alpha)

        # Darkening at the top (clock) and bottom (cards) keeps text readable.
        top = QLinearGradient(0, 0, 0, h * 0.45)
        top.setColorAt(0.0, QColor(0, 0, 0, 150))
        top.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, int(h * 0.45), top)

        y0 = int(h * 0.5)
        bottom = QLinearGradient(0, y0, 0, h)
        bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1.0, QColor(0, 0, 0, 210))
        p.fillRect(0, y0, w, h - y0, bottom)

        self._paint_clock(p)
        self._paint_cards(p)

        if self._opened and time.monotonic() - self._opened > DIM_AFTER_SECONDS:
            p.fillRect(self.rect(), QColor(0, 0, 0, 120))

    def _paint_clock(self, p):
        now = datetime.now()
        x = S(90) + self._dx
        y = S(60) + self._dy

        p.setPen(QColor(255, 255, 255, 245))
        p.setFont(font(150, QFont.Weight.Light))
        p.drawText(QRectF(x, y, S(900), S(190)), LEFT_V, now.strftime("%H:%M"))

        p.setPen(QColor(255, 255, 255, 200))
        p.setFont(font(34))
        p.drawText(
            QRectF(x + S(6), y + S(185), S(900), S(50)),
            LEFT_V,
            f"{now:%A}, {now.day} {now:%B}",
        )

    def _active_cards(self) -> list:
        cards = []

        if self._opt("ambient_show_weather") and self._weather:
            cards.append("weather")

        if (
            self._opt("ambient_show_calendar")
            and str(self._opt("ambient_calendar_url")).strip()
            and self._events is not None
        ):
            cards.append("calendar")

        self._np = None
        if self._now_playing:
            try:
                self._np = self._now_playing()
            except Exception:
                self._np = None

        if self._np:
            cards.append("music")

        if self._opt("ambient_show_movie") and self._pick:
            cards.append("movie")

        if self._opt("ambient_show_news") and self._news:
            cards.append("news")

        if str(self._opt("ambient_sponsored_text")).strip():
            cards.append("sponsored")

        return cards[:MAX_CARDS]

    def _paint_cards(self, p):
        cards = self._active_cards()
        if not cards:
            return

        w, h = self.width(), self.height()
        margin, gap, height = S(90), S(24), S(250)
        count = len(cards)

        width = min(S(520), (w - 2 * margin - gap * (count - 1)) / count)
        y = h - S(70) - height

        for i, name in enumerate(cards):
            rect = QRectF(margin + i * (width + gap), y, width, height)

            p.setPen(QPen(QColor(255, 255, 255, 38), 1))
            p.setBrush(QColor(10, 11, 15, 150))
            p.drawRoundedRect(rect, S(22), S(22))

            inner = rect.adjusted(S(26), S(22), -S(26), -S(22))
            getattr(self, "_card_" + name)(p, inner)

    # --- card helpers

    def _label(self, p, rect, text):
        p.setPen(QColor(255, 255, 255, 140))
        p.setFont(font(15, QFont.Weight.Bold))
        p.drawText(
            QRectF(rect.left(), rect.top(), rect.width(), S(24)),
            LEFT_V,
            str(text).upper(),
        )

    def _wrapped(self, p, rect, text, size, weight=QFont.Weight.DemiBold, alpha=255):
        p.save()
        p.setClipRect(rect)
        p.setPen(QColor(255, 255, 255, alpha))
        p.setFont(font(size, weight))
        p.drawText(rect, WRAP, text)
        p.restore()

    def _picture(self, p, rect, pix):
        path = QPainterPath()
        path.addRoundedRect(rect, S(10), S(10))

        p.save()
        p.setClipPath(path)
        p.drawPixmap(rect, pix, QRectF(pix.rect()))
        p.restore()

    # --- cards

    def _card_weather(self, p, r):
        wx = self._weather
        self._label(p, r, wx["place"])

        p.setPen(theme.TEXT)
        p.setFont(font(72, QFont.Weight.Light))
        p.drawText(
            QRectF(r.left(), r.top() + S(26), r.width() * 0.5, S(86)),
            LEFT_V,
            f"{round(wx['temp'])}°",
        )

        p.setPen(QColor(255, 255, 255, 190))
        p.setFont(font(21))
        p.drawText(
            QRectF(r.left() + r.width() * 0.46, r.top() + S(26), r.width() * 0.54, S(86)),
            RIGHT_V,
            _condition(wx["code"]),
        )

        days = wx["days"]
        column = r.width() / max(1, len(days))
        y = r.bottom() - S(56)

        for i, (name, _code, high, low) in enumerate(days):
            x = r.left() + i * column

            p.setPen(QColor(255, 255, 255, 140))
            p.setFont(font(16))
            p.drawText(QRectF(x, y, column, S(24)), LEFT_V, name)

            p.setPen(theme.TEXT)
            p.setFont(font(21, QFont.Weight.Medium))
            p.drawText(
                QRectF(x, y + S(26), column, S(28)),
                LEFT_V,
                f"{round(high)}° {round(low)}°",
            )

    def _card_calendar(self, p, r):
        self._label(p, r, "Up next")
        events = _upcoming(self._events)

        if not events:
            p.setPen(QColor(255, 255, 255, 150))
            p.setFont(font(22))
            p.drawText(
                QRectF(r.left(), r.top() + S(40), r.width(), S(80)),
                LEFT_V,
                "Nothing coming up",
            )
            return

        metrics = QFontMetrics(font(22, QFont.Weight.Medium))
        y = r.top() + S(36)

        for event in events:
            p.setPen(QColor(255, 255, 255, 140))
            p.setFont(font(16))
            p.drawText(
                QRectF(r.left(), y, r.width(), S(22)),
                LEFT_V,
                _when(event["start"], event["allday"]),
            )

            p.setPen(theme.TEXT)
            p.setFont(font(22, QFont.Weight.Medium))
            p.drawText(
                QRectF(r.left(), y + S(22), r.width(), S(30)),
                LEFT_V,
                metrics.elidedText(
                    event.get("title") or "(No title)",
                    Qt.TextElideMode.ElideRight,
                    int(r.width()),
                ),
            )

            y += S(54)

    def _card_movie(self, p, r):
        movie = self._pick
        text_x = r.left()

        if self._poster is not None:
            height = r.height()
            width = height * 2 / 3
            self._picture(p, QRectF(r.left(), r.top(), width, height), self._poster)
            text_x = r.left() + width + S(22)

        text = QRectF(text_x, r.top(), r.right() - text_x, r.height())
        self._label(p, text, "Tonight's pick")

        self._wrapped(
            p,
            QRectF(text.left(), text.top() + S(34), text.width(), S(110)),
            movie["title"],
            26,
        )

        sub = "  ·  ".join(
            part
            for part in (
                movie["year"],
                f"★ {movie['rating']:.1f}" if movie["rating"] else "",
            )
            if part
        )

        p.setPen(QColor(255, 255, 255, 150))
        p.setFont(font(18))
        p.drawText(
            QRectF(text.left(), text.bottom() - S(30), text.width(), S(30)),
            LEFT_V,
            sub,
        )

    def _card_news(self, p, r):
        title, source = self._news[self._news_i % len(self._news)]
        self._label(p, r, source or "News")

        self._wrapped(
            p,
            QRectF(r.left(), r.top() + S(34), r.width(), S(130)),
            title,
            27,
        )

        count = min(len(self._news), 8)
        p.setPen(Qt.PenStyle.NoPen)

        for i in range(count):
            active = i == self._news_i % len(self._news)
            p.setBrush(QColor(255, 255, 255, 230 if active else 70))
            p.drawEllipse(
                QPointF(r.left() + S(4) + i * S(18), r.bottom() - S(6)),
                S(4),
                S(4),
            )

    def _card_music(self, p, r):
        title, artist, art = self._np
        text_x = r.left()

        if art is not None and not art.isNull():
            size = r.height()
            self._picture(p, QRectF(r.left(), r.top(), size, size), art)
            text_x = r.left() + size + S(22)

        text = QRectF(text_x, r.top(), r.right() - text_x, r.height())
        self._label(p, text, "Now playing")

        self._wrapped(
            p,
            QRectF(text.left(), text.top() + S(34), text.width(), S(110)),
            title or "",
            26,
        )

        p.setPen(QColor(255, 255, 255, 150))
        p.setFont(font(18))
        p.drawText(
            QRectF(text.left(), text.bottom() - S(30), text.width(), S(30)),
            LEFT_V,
            QFontMetrics(font(18)).elidedText(
                artist or "", Qt.TextElideMode.ElideRight, int(text.width())
            ),
        )

    def _card_sponsored(self, p, r):
        self._label(p, r, "Sponsored")
        self._wrapped(
            p,
            QRectF(r.left(), r.top() + S(34), r.width(), S(150)),
            str(self._opt("ambient_sponsored_text")).strip(),
            26,
        )