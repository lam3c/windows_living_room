
"""Gamepad to application keyboard bridge.

Supports Xbox, PlayStation and generic controllers through pygame-ce.
Controller input is routed to MainWindow so the active page handles it.
"""

import os

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication


K = Qt.Key

BUTTON_MAP = {
    0: K.Key_Return,       # A / Cross: Select
    1: K.Key_Escape,       # B / Circle: Back
    6: K.Key_Home,         # Select / Share
    7: K.Key_Home,         # Start / Options
}

STICK_THRESHOLD = 0.6
POLL_INTERVAL = 16


class GamepadBridge(QObject):

    def __init__(self, target, parent=None):
        super().__init__(parent)

        self.target = target
        self.available = False

        self.pg = None
        self._sticks = {}
        self._joys = []
        self._timer = None

        try:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault(
                "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1"
            )
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

            import pygame

            self.pg = pygame

            pygame.display.init()
            pygame.joystick.init()

            for index in range(pygame.joystick.get_count()):
                joystick = pygame.joystick.Joystick(index)
                joystick.init()
                self._joys.append(joystick)

            self.available = True

        except Exception as error:
            print(f"Controller unavailable: {error}")
            return

        # Independently owned timer; the bridge retains its reference.
        self._timer = QTimer()
        self._timer.setInterval(POLL_INTERVAL)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _send(self, key):
        """Send keyboard input to the active application target."""

        web = getattr(self.target, "web", None)

        if web is not None:
            target = QApplication.focusWidget() or web
        else:
            target = self.target

        if target is None:
            return

        for event_type in (
            QEvent.Type.KeyPress,
            QEvent.Type.KeyRelease,
        ):
            QApplication.postEvent(
                target,
                QKeyEvent(
                    event_type,
                    key,
                    Qt.KeyboardModifier.NoModifier,
                ),
            )

    def _poll(self):
        """Read controller events and translate them into keyboard input."""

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

                elif event.type == pg.JOYDEVICEREMOVED:
                    self._sticks.clear()

                    self._joys = [
                        joystick
                        for joystick in self._joys
                        if joystick.get_instance_id()
                        != event.instance_id
                    ]

                elif event.type == pg.JOYHATMOTION:
                    x, y = event.value

                    if x:
                        self._send(
                            K.Key_Right if x > 0 else K.Key_Left
                        )

                    if y:
                        self._send(
                            K.Key_Up if y > 0 else K.Key_Down
                        )

                elif event.type == pg.JOYBUTTONDOWN:
                    key = BUTTON_MAP.get(event.button)

                    if key is not None:
                        self._send(key)

                elif (
                    event.type == pg.JOYAXISMOTION
                    and event.axis in (0, 1)
                ):
                    state = (
                        0
                        if abs(event.value) < STICK_THRESHOLD
                        else (1 if event.value > 0 else -1)
                    )

                    previous = self._sticks.get(event.axis, 0)

                    if state and state != previous:
                        if event.axis == 0:
                            key = (
                                K.Key_Right
                                if state > 0
                                else K.Key_Left
                            )
                        else:
                            key = (
                                K.Key_Down
                                if state > 0
                                else K.Key_Up
                            )

                        self._send(key)

                    self._sticks[event.axis] = state

        except Exception as error:
            print(f"Gamepad polling error: {error}")

    def shutdown(self):
        """Stop polling and release controller resources."""

        if self._timer is not None:
            self._timer.stop()
            self._timer.timeout.disconnect()
            self._timer = None

        for joystick in self._joys:
            try:
                joystick.quit()
            except Exception:
                pass

        self._joys.clear()
        self._sticks.clear()
        self.available = False
