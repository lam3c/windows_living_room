"""Gamepad to application keyboard bridge.

Supports Xbox, PlayStation and generic controllers through pygame-ce.
Controller input is routed to MainWindow so the active page handles it.

    A / Cross      Select
    B / Circle     Back (Escape key; inside YouTube this is YouTube's own Back)
    Select, Start  Go home (closes the web app and returns to the launcher)
"""

import os

# Set SDL environment before importing pygame.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication


K = Qt.Key

BUTTON_MAP = {
    0: K.Key_Return,   # A / Cross: Select
    1: K.Key_Escape,   # B / Circle: Back
}

# Select / Share (6) and Start / Options (7): go home.
# If your controller numbers them differently, watch the console: unmapped
# button presses are printed as "Gamepad button: N".
HOME_BUTTONS = (6, 7)

STICK_THRESHOLD = 0.6
POLL_INTERVAL = 16


class GamepadBridge(QObject):

    def __init__(self, target, parent=None):
        super().__init__(parent)

        self.target = target
        self.pg = None
        self.available = False

        self._timer = None
        self._sticks = {}
        self._joys = []

        try:
            import pygame

            self.pg = pygame

            pygame.display.init()
            pygame.joystick.init()

            self._connect_existing_controllers()

            self.available = True

            print(
                f"Gamepad bridge ready. "
                f"Controllers detected: {len(self._joys)}"
            )

        except Exception as error:
            print(f"Controller initialization failed: {error}")
            return

        # Timer belongs to the GamepadBridge QObject.
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_INTERVAL)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _connect_existing_controllers(self):
        """Initialize controllers already connected."""

        pg = self.pg

        for index in range(pg.joystick.get_count()):
            try:
                joystick = pg.joystick.Joystick(index)
                joystick.init()
                self._joys.append(joystick)

                print(
                    f"Controller connected: {joystick.get_name()}"
                )

            except Exception as error:
                print(f"Could not initialize controller: {error}")

    def _go_home(self):
        """Select/Start: ask the main window to go home."""

        go_home = getattr(self.target, "go_home", None)

        if go_home is not None:
            go_home()

    def _send(self, key):
        """Send a press and release to the active application."""

        web = getattr(self.target, "web", None)

        if web is not None:
            recipient = QApplication.focusWidget() or web
        else:
            recipient = self.target

        if recipient is None:
            return

        press = QKeyEvent(
            QEvent.Type.KeyPress,
            key,
            Qt.KeyboardModifier.NoModifier,
        )

        release = QKeyEvent(
            QEvent.Type.KeyRelease,
            key,
            Qt.KeyboardModifier.NoModifier,
        )

        QApplication.postEvent(recipient, press)
        QApplication.postEvent(recipient, release)

    def _handle_hat(self, event):
        x, y = event.value

        if x > 0:
            self._send(K.Key_Right)
        elif x < 0:
            self._send(K.Key_Left)

        if y > 0:
            self._send(K.Key_Down)
        elif y < 0:
            self._send(K.Key_Up)

    def _handle_axis(self, event):
        if event.axis not in (0, 1):
            return

        state = (
            0
            if abs(event.value) < STICK_THRESHOLD
            else (1 if event.value > 0 else -1)
        )

        previous = self._sticks.get(event.axis, 0)

        if state == previous:
            return

        self._sticks[event.axis] = state

        if state == 0:
            return

        if event.axis == 0:
            key = K.Key_Right if state > 0 else K.Key_Left
        else:
            key = K.Key_Down if state > 0 else K.Key_Up

        self._send(key)

    def _poll(self):
        """Poll pygame events on the Qt GUI thread."""

        if not self.available or self.pg is None:
            return

        pg = self.pg

        try:
            for event in pg.event.get():

                if event.type == pg.JOYDEVICEADDED:
                    joystick = pg.joystick.Joystick(
                        event.device_index
                    )
                    joystick.init()
                    self._joys.append(joystick)

                    print(
                        f"Controller connected: {joystick.get_name()}"
                    )

                elif event.type == pg.JOYDEVICEREMOVED:
                    self._sticks.clear()

                    remaining = []

                    for joystick in self._joys:
                        if (
                            joystick.get_instance_id()
                            != event.instance_id
                        ):
                            remaining.append(joystick)

                    self._joys = remaining

                    print("Controller disconnected")

                elif event.type == pg.JOYHATMOTION:
                    self._handle_hat(event)

                elif event.type == pg.JOYBUTTONDOWN:

                    if event.button in HOME_BUTTONS:
                        self._go_home()
                        continue

                    key = BUTTON_MAP.get(event.button)

                    if key is not None:
                        self._send(key)
                    else:
                        print(f"Gamepad button: {event.button}")

                elif event.type == pg.JOYAXISMOTION:
                    self._handle_axis(event)

        except Exception as error:
            print(f"Gamepad polling error: {error}")

    def shutdown(self):
        """Stop polling and release controller resources."""

        if self._timer is not None:
            self._timer.stop()
            self._timer = None

        for joystick in self._joys:
            try:
                joystick.quit()
            except Exception:
                pass

        self._joys.clear()
        self._sticks.clear()

        if self.pg is not None:
            try:
                self.pg.joystick.quit()
                self.pg.display.quit()
            except Exception:
                pass

        self.available = False