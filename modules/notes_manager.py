import json
import threading

from . import events
from .utils import get_data_path

NOTES_FILE = "notes.json"
_lock = threading.RLock()


def _load_notes():
    path = get_data_path(NOTES_FILE)
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return []


def _save_notes(notes):
    path = get_data_path(NOTES_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(notes, f, indent=2)


def read_notes():
    with _lock:
        return _load_notes()


def add_note(note_text):
    with _lock:
        notes = _load_notes()
        notes.append(note_text)
        _save_notes(notes)
    events.emit("notes_changed")


def delete_note(index):
    with _lock:
        notes = _load_notes()
        if 0 <= index < len(notes):
            notes.pop(index)
            _save_notes(notes)
    events.emit("notes_changed")
