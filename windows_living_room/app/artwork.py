
"""Cinematic procedural artwork (placeholder until real posters/backdrops are fetched)."""

import hashlib
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath,
    QPixmap, QRadialGradient,
)

_cache: dict[tuple, QPixmap] = {}


def _rng(seed: str) -> random.Random:
    return random.Random(int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:12], 16))


def make_art(title: str, w: int, h: int, seed: str | None = None,
             show_title: bool = True) -> QPixmap:
    key = (title, w, h, seed, show_title)
    if key in _cache:
        return _cache[key]

    r = _rng(seed or title)
    hue = r.randrange(360)
    hue2 = (hue + r.choice([-45, 30, 160, 190])) % 360
    night = r.random() < 0.6

    pm = QPixmap(w, h)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    # sky
    g = QLinearGradient(0, 0, w, h)
    if night:
        g.setColorAt(0.0, QColor.fromHsv(hue, 210, 34))
        g.setColorAt(0.5, QColor.fromHsv(hue, 180, 105))
        g.setColorAt(0.8, QColor.fromHsv(hue2, 150, 225))
    else:
        g.setColorAt(0.0, QColor.fromHsv(hue, 150, 115))
        g.setColorAt(0.5, QColor.fromHsv(hue2, 120, 215))
        g.setColorAt(0.8, QColor.fromHsv(hue2, 80, 255))

    g.setColorAt(1.0, QColor.fromHsv(hue2, 120, 200))
    p.fillRect(0, 0, w, h, g)

    # sun / moon with glow
    sx, sy = w * r.uniform(0.2, 0.8), h * r.uniform(0.36, 0.52)
    sr = min(w, h) * r.uniform(0.07, 0.15)

    glow = QRadialGradient(sx, sy, max(w, h) * 0.55)
    glow.setColorAt(0.0, QColor.fromHsv(hue2, 60, 225, 210))
    glow.setColorAt(0.35, QColor.fromHsv(hue2, 130, 255, 80))
    glow.setColorAt(1.0, QColor.fromHsv(hue2, 130, 255, 0))

    p.fillRect(0, 0, w, h, glow)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 248, 232, 235))
    p.drawEllipse(QPointF(sx, sy), sr, sr)

    # ridges, far -> near
    layers = 4
    for i in range(layers):
        k = i / (layers - 1)
        base = h * (0.60 + 0.085 * i)
        amp = h * (0.11 - 0.012 * i)

        f1, f2, f3 = (
            r.uniform(0.8, 1.6),
            r.uniform(2.0, 3.4),
            r.uniform(4.5, 7.5),
        )

        p1, p2, p3 = (r.uniform(0, 6.28) for _ in range(3))

        path = QPainterPath()
        path.moveTo(0, h)

        n = 64
        for j in range(n + 1):
            t = j / n * math.tau

            y = base - amp * (
                0.55 * math.sin(t * f1 + p1)
                + 0.30 * math.sin(t * f2 + p2)
                + 0.15 * math.sin(t * f3 + p3)
            )

            path.lineTo(w * j / n, y)

        path.lineTo(w, h)
        path.closeSubpath()

        col = QColor.fromHsv(
            hue2, 90, 255, int(165 - 140 * k)
        )

        p.setBrush(col)
        p.drawPath(path)

        haze = QLinearGradient(0, base - amp, 0, base + amp * 1.6)

        c0 = QColor.fromHsv(hue, 90, 255)
        c1 = QColor(c0)
        c1.setAlpha(0)

        haze.setColorAt(0.0, c1)
        haze.setColorAt(1.0, c0)

        p.fillRect(0, int(base - amp), w, int(amp * 2.6), haze)

    # vignette
    vg = QRadialGradient(w / 2, h / 2, max(w, h) * 0.78)
    vg.setColorAt(0.55, QColor(0, 0, 0, 0))
    vg.setColorAt(1.0, QColor(0, 0, 0, 150))

    p.fillRect(0, 0, w, h, vg)

    if show_title:
        fade = QLinearGradient(0, h * 0.5, 0, h)
        fade.setColorAt(0.0, QColor(0, 0, 0, 0))
        fade.setColorAt(1.0, QColor(0, 0, 0, 210))

        p.fillRect(0, 0, w, h, fade)

        f = QFont("Segoe UI")
        f.setWeight(QFont.Weight.Bold)
        f.setPixelSize(max(12, int(min(w * 0.11, h * 0.09))))

        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 240))

        pad = w * 0.07

        p.drawText(
            QRectF(pad, 0, w - 2 * pad, h - pad),
            int(
                Qt.AlignmentFlag.AlignBottom
                | Qt.AlignmentFlag.AlignLeft
                | Qt.TextFlag.TextWordWrap
            ),
            title.upper(),
        )

    p.end()

    _cache[key] = pm
    return pm
