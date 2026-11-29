"""Design tokens, scaling helpers and the global Qt palette."""
from PySide6.QtGui import QColor, QFont, QPalette

BG = QColor("#0b0c0f")
SURFACE = QColor("#16181d")
SURFACE_HI = QColor("#1f222a")
TEXT = QColor("#ffffff")
MUTED = QColor("#9aa0ab")
ACCENT = QColor("#4f7cff")

_scale = 1.0


def set_scale(factor: float) -> None:
    """Scale factor relative to a 1920x1080 design canvas."""
    global _scale
    _scale = max(0.4, factor)


def S(px: float) -> int:
    """Convert a 1080p design pixel to real pixels."""
    return max(1, round(px * _scale))


def font(size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont("Segoe UI")
    f.setPixelSize(S(size))
    f.setWeight(weight)
    return f


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * t,
        a.greenF() + (b.greenF() - a.greenF()) * t,
        a.blueF() + (b.blueF() - a.blueF()) * t,
        a.alphaF() + (b.alphaF() - a.alphaF()) * t,
    )


def apply_palette(app) -> None:
    pal = QPalette()
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base):
        pal.setColor(role, BG)
    pal.setColor(QPalette.ColorRole.Button, SURFACE)
    pal.setColor(QPalette.ColorRole.WindowText, TEXT)
    pal.setColor(QPalette.ColorRole.Text, TEXT)
    pal.setColor(QPalette.ColorRole.ButtonText, TEXT)
    app.setPalette(pal)