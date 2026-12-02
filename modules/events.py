"""Tiny thread-safe event bus for decoupling the audio/command layer from the UI.

The terminal app simply ignores these events; the Tkinter UI subscribes and
marshals them onto the main thread via a queue.
"""

import threading

_lock = threading.Lock()
_subscribers = []


def subscribe(callback) -> None:
    with _lock:
        if callback not in _subscribers:
            _subscribers.append(callback)


def unsubscribe(callback) -> None:
    with _lock:
        try:
            _subscribers.remove(callback)
        except ValueError:
            pass


def emit(event: str, **payload) -> None:
    with _lock:
        subscribers = list(_subscribers)
    for callback in subscribers:
        try:
            callback(event, payload)
        except Exception:
            pass
