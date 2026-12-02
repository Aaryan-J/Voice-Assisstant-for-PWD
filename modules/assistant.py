import re

from . import events, registry, voice_output


def normalize(command: str) -> str:
    command = command.lower().strip()
    command = re.sub(r"[.!?;,]+$", "", command)
    command = re.sub(r"^[.!?;,]+", "", command)
    command = re.sub(r"[^0-9a-z+\-*/%.: ]", " ", command)
    return re.sub(r"\s+", " ", command).strip()


def handle(command: str) -> int:
    command = normalize(command)
    if not command:
        return registry.NOT_HANDLED

    events.emit("status", state="thinking")
    result = registry.dispatch(command)
    if result == registry.NOT_HANDLED:
        message = "Sorry, I did not understand that command."
        voice_output.speak(message)
        print(message)
    return result
