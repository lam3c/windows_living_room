
"""Windows Living Room — application entry point.

    python main.py                 Windowed development mode (1280x720)
    python main.py --fullscreen    Fullscreen TV mode
"""

import sys

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication

# Import before QApplication is created.
try:
    from PySide6 import QtWebEngineWidgets  # noqa: F401
except ImportError:
    pass

from app import theme


def main() -> int:
    QCoreApplication.setAttribute(
        Qt.ApplicationAttribute.AA_ShareOpenGLContexts
    )

    app = QApplication(sys.argv)

    fullscreen = "--fullscreen" in sys.argv

    screen_height = app.primaryScreen().size().height()

    if fullscreen:
        theme.set_scale(screen_height / 1080)
    else:
        theme.set_scale(min(720, screen_height) / 1080)

    theme.apply_palette(app)

    from app.main_window import MainWindow
    from app.gamepad import GamepadBridge

    win = MainWindow()

    # Initialize controller as a child of the main window.
    gamepad = GamepadBridge(win, parent=win)
    win.gamepad = gamepad

    # Clean up controller resources when the application exits.
    app.aboutToQuit.connect(gamepad.shutdown)

    if fullscreen:
        win.setCursor(Qt.CursorShape.BlankCursor)
        win.showFullScreen()
    else:
        win.resize(1280, 720)
        win.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
