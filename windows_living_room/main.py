"""Windows Living Room — entry point.

    python main.py                 windowed (720p dev window)
    python main.py --fullscreen    TV mode (scales from 1920x1080 design)
"""
import sys

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication

try: #must be imported before QApplication is created
    from PySide6 import QtWebEngineWidgets # noqa: F401
except ImportError:
    pass

from app import theme


def main() -> int:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    fullscreen = "--fullscreen" in sys.argv

    screen_h = app.primaryScreen().size().height()
    theme.set_scale((screen_h if fullscreen else min(720, screen_h)) / 1080)
    theme.apply_palette(app)

    from app.gamepad import GamepadBridge
    from app.main_window import MainWindow

    win = MainWindow()
    GamepadBridge(win, parent=win)

    if fullscreen:
        win.setCursor(Qt.CursorShape.BlankCursor)
        win.showFullScreen()
    else:
        win.resize(1280, 720)
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())