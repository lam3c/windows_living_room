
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

    # Scale the interface against its 1920x1080 design reference.
    screen = app.primaryScreen()
    screen_height = screen.size().height()

    if fullscreen:
        theme.set_scale(screen_height / 1080)
    else:
        theme.set_scale(min(720, screen_height) / 1080)

    theme.apply_palette(app)

    from app.main_window import MainWindow

    # Create the application window.
    win = MainWindow()

    # TEMPORARILY DISABLED:
    # GamepadBridge initialization is isolated while diagnosing startup.
    # Do not remove the controller implementation from app/gamepad.py.

    if fullscreen:
        win.setCursor(Qt.CursorShape.BlankCursor)
        win.showFullScreen()
    else:
        win.resize(1280, 720)
        win.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
