"""Windows Living Room — application entry point.

    python main.py                 Fullscreen TV mode
    python main.py --windowed      Windowed development mode (1280x720)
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

    windowed = "--windowed" in sys.argv

    screen_height = app.primaryScreen().size().height()

    if windowed:
        theme.set_scale(min(720, screen_height) / 1080)
    else:
        theme.set_scale(screen_height / 1080)

    theme.apply_palette(app)

    from app.main_window import MainWindow
    from app.gamepad import GamepadBridge
    from app.intro import Curtain

    win = MainWindow()

    # Initialize controller as a child of the main window.
    gamepad = GamepadBridge(win, parent=win)
    win.gamepad = gamepad

    # Clean up controller resources when the application exits.
    app.aboutToQuit.connect(gamepad.shutdown)

    # Opening animation: created before the window is shown so the app never flashes.
    intro = Curtain(win, "LIVING ROOM", min_ms=2400)
    intro.finish()

    if windowed:
        win.resize(1280, 720)
        win.show()
    else:
        win.showFullScreen()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())