"""Run block work (folder scans, metadata reads) on Qt's thread pool.
Callbacks are always delivered on the GUI thread, so they may touch widgets."""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

_live: set = set()


class TaskContext:
    """Handed to the worker function: report progress, check for cancellation."""

    def __init__(self, bridge: "_Bridge"):
        self._bridge = bridge
        self._cancel = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        self._cancel.set()

    def progress(self, payload: Any) -> None:
        self._bridge.post("progress", payload)


class _Bridge(QObject):
    """Lives on the GUI thread, so that its slot run there always."""

    _msg = Signal(str, object)

    def __init__(self, on_result, on_error, on_progress):
        super().__init__()
        self._callbacks = {
            "result": on_result,
            "error": on_error,
            "progress": on_progress,
        }
        self.ctx = TaskContext(self)
        self._msg.connect(self._deliver)

    def post(self, kind: str, payload: Any) -> None:
        self._msg.emit(kind, payload)

    @Slot(str, object)
    def _deliver(self, kind: str, payload: Any) -> None:
        callback = self._callbacks.get(kind)
        try:
            if callback is not None:
                callback(payload)
        except Exception as error:  # a bad callback must not kill the event loop
            print(f"Task callback error ({kind}): {error}")
        finally:
            if kind in ("result", "error"):
                _live.discard(self)
                self.deleteLater()


class _Runnable(QRunnable):
    def __init__(self, fn: Callable, bridge: _Bridge):
        super().__init__()
        self._fn = fn
        self._bridge = bridge
        
    def run(self) -> None:
        try:
            result = self._fn(self._bridge.ctx)
        except Exception as error:
            self._bridge.post("error", f"{type(error).__name__}: {error}")
            return
        self._bridge.post("result", result)
        
    from typing import Any, Callable


def run_async(
    fn: Callable[[TaskContext], Any],
    on_result: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[Any], None] | None = None,
) -> TaskContext:
    """Run 'fn(ctx)' in a worker thread. Returns the context (call .cancel())."""
    bridge = _Bridge(on_result, on_error, on_progress)
    _live.add(bridge)
    QThreadPool.globalInstance().start(_Runnable(fn, bridge))
    return bridge.ctx


def cancel_all_wait(timeout_ms: int = 3000) -> None:
    for bridge in list(_live):
        bridge.ctx._cancel.set()
    QThreadPool.globalInstance().waitForDone(timeout_ms)
