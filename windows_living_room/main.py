"""Windows Living Room — application entry point.

    python main.py                 Fullscreen TV mode
    python main.py --windowed      Windowed development mode (1280x720)
"""

import sys

from PySide6.QtCore import QCoreApplication, QTimer, Qt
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

    screen = app.primaryScreen().size()
    
    scale = min(
        screen.width() / 1920,
        screen.height() / 1080,
    )
    
    if windowed:
        scale = min(scale, 720 / 1080)
    
    theme.set_scale(scale)

    theme.apply_palette(app)

    from app.main_window import MainWindow
    from app.gamepad import GamepadBridge
    from app.intro import LogoOpening

    win = MainWindow()

    # Initialize controller as a child of the main window.
    gamepad = GamepadBridge(win, parent=win)
    win.gamepad = gamepad

    # Clean up controller resources when the application exits.
    app.aboutToQuit.connect(gamepad.shutdown)

    # Opening: the logo animation (line, logo and name) plays and then waits on
    # the logo until the app is ready; then the screen swipes open onto the app.
    # The animation widget removes itself when it is done. It is created before
    # the window is shown so the app never flashes.
    logo = LogoOpening(win)
    win.input_locked = True

    ready_check = QTimer(win)
    ready_check.setInterval(150)

    def finish_logo():
        try:
            logo.finish()
        except RuntimeError:
            pass    # the animation already removed itself

    def check_ready():
        if win.is_ready():
            ready_check.stop()
            # A moment for the first banner picture to arrive.
            QTimer.singleShot(600, finish_logo)

    def opened():
        ready_check.stop()
        win.input_locked = False

    ready_check.timeout.connect(check_ready)
    logo.done.connect(opened)
    ready_check.start()

    if windowed:
        win.resize(1280, 720)
        win.show()
    else:
        win.showFullScreen()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())