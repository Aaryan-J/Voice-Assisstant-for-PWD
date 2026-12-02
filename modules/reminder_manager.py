import json
import threading
import wave
from datetime import datetime
import numpy as np
import sounddevice as sd
from .utils import get_data_path, get_asset_path
from . import events, voice_output

REMINDERS_FILE = "reminders.json"
ALARM_FILE = "alarms.wav"
_lock = threading.RLock()


def _load_reminders():
    path = get_data_path(REMINDERS_FILE)
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return []


def _save_reminders(reminders):
    path = get_data_path(REMINDERS_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(reminders, f, indent=2)


def read_reminders():
    with _lock:
        return _load_reminders()


def add_reminder(reminder_text, time_str, date_str=None):
    with _lock:
        reminders = _load_reminders()
        entry = {"text": reminder_text, "time": time_str}
        if date_str:
            entry["date"] = date_str
        reminders.append(entry)
        _save_reminders(reminders)
    events.emit("reminders_changed")


def delete_reminder(index):
    with _lock:
        reminders = _load_reminders()
        if 0 <= index < len(reminders):
            reminders.pop(index)
            _save_reminders(reminders)
    events.emit("reminders_changed")


def _play_alarm():
    alarm_path = get_asset_path(ALARM_FILE)
    if not alarm_path.exists():
        return
    try:
        with wave.open(str(alarm_path), "rb") as wf:
            if wf.getsampwidth() != 2:
                print(f"Warning: {ALARM_FILE} is not 16-bit audio, skipping alarm.")
                return
            if wf.getnchannels() != 1:
                print(f"Warning: {ALARM_FILE} is not mono, skipping alarm.")
                return
            frames = wf.readframes(wf.getnframes())
            rate = wf.getframerate()
            audio_np = np.frombuffer(frames, dtype=np.int16)
        sd.play(audio_np, samplerate=rate)
        sd.wait()
    except Exception as e:
        print(f"Error playing alarm: {e}")


def check_reminders():
    with _lock:
        reminders = _load_reminders()
        if not reminders:
            return

        now = datetime.now()
        now_time = now.strftime("%H:%M")

        triggered = []
        remaining = []
        for r in reminders:
            time_str = r.get("time")
            date_str = r.get("date")
            if not time_str:
                remaining.append(r)
                continue

            if date_str:
                try:
                    scheduled = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
                except ValueError:
                    remaining.append(r)
                    continue
                fire = now >= scheduled
            else:
                fire = now_time >= time_str

            if fire:
                triggered.append(r)
            else:
                remaining.append(r)

        if not triggered:
            return

        _save_reminders(remaining)

    events.emit("reminders_changed")

    for r in triggered:
        print(f"Reminder: {r['text']}")
        events.emit("reminder_fired", text=r["text"])
        voice_output.speak(r["text"])

    _play_alarm()
