"""Gamepad -> keyboard bridge (Xbox / PlayStation / generic via SDL through pygame-ce).

Translates D-pad, left stick and face buttons into Qt key events.
Silently disabled if pygame is missing.
"""
import os

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

K = Qt.Key
BUTTON_MAP = {0: K.Key_Return, 1: K.Key_Escape,   # A/Cross = select, B/Circle = back
              6: K.Key_Home, 7: K.Key_Home}       # Back/Select or Start = exit web app
STICK_THRESHOLD = 0.6


class GamepadBridge(QObject):
    def __init__(self, target, parent=None):
        super().__init__(parent)
        self.target = target
        self.available = False
        self._sticks: dict[int, int] = {}
        self._joys = []
        try:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame
            self.pg = pygame
            pygame.display.init()
            pygame.joystick.init()
            for i in range(pygame.joystick.get_count()):
                self._joys.append(pygame.joystick.Joystick(i))
            self.available = True
        except Exception:
            return
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _send(self, key) -> None:
        target = QApplication.focusWidget() or self.target   # web views hold focus
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.postEvent(
                target, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

    def _poll(self) -> None:
        pg = self.pg
        for e in pg.event.get():
            if e.type == pg.JOYDEVICEADDED:
                self._joys.append(pg.joystick.Joystick(e.device_index))
            elif e.type == pg.JOYHATMOTION:
                x, y = e.value
                if x: self._send(K.Key_Right if x > 0 else K.Key_Left)
                if y: self._send(K.Key_Up if y > 0 else K.Key_Down)
            elif e.type == pg.JOYBUTTONDOWN and e.button in BUTTON_MAP:
                self._send(BUTTON_MAP[e.button])
            elif e.type == pg.JOYAXISMOTION and e.axis in (0, 1):
                state = 0 if abs(e.value) < STICK_THRESHOLD else (1 if e.value > 0 else -1)
                if state and state != self._sticks.get(e.axis, 0):
                    if e.axis == 0:
                        self._send(K.Key_Right if state > 0 else K.Key_Left)
                    else:
                        self._send(K.Key_Down if state > 0 else K.Key_Up)
                self._sticks[e.axis] = state