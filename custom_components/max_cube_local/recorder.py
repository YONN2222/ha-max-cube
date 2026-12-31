"""Flight recorder: writes down what the Cube reported before it lost its config."""

import json
import os
import time
from datetime import datetime

MAX_BYTES = 2_000_000
HEARTBEAT_SECONDS = 3600


def _count_configs(lines: list[str]) -> int:
    return sum(line.startswith("C:") for line in lines)


class Recorder:
    def __init__(self, path: str, state_path: str) -> None:
        self.path = path
        self.state_path = state_path
        self._saved: list[str] = []
        self._last = None
        self._written = 0.0
        self._devices = None

    def poll(self, lines: list[str], error: str | None = None) -> bool:
        """Record one poll. Returns True when the Cube just lost its devices."""
        state = {"error": error}
        for line in lines:
            if line.startswith("H:"):
                fields = line[2:].split(",")
                if len(fields) > 6:
                    state.update(duty=fields[5], slots=fields[6])
                    state["cube_time"] = ",".join(fields[7:9])
        live = bool(lines)
        # The Cube itself has a C line too.
        count = _count_configs(lines) - 1 if live else None
        state["devices"] = count

        if self._devices is None:
            self._devices = self._read_last_count()
        lost = live and bool(self._devices) and count is not None and count <= 0

        key = (error, state.get("duty"), state.get("slots"), count)
        now = time.monotonic()
        if lost:
            self.write("lost", **state, devices_before=self._devices, raw=lines)
        elif key != self._last or now - self._written > HEARTBEAT_SECONDS:
            self.write("poll", **state)
        self._last = key
        if live:
            self._devices = count
        return lost

    def write(self, event: str, **data) -> None:
        entry = {"at": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
        if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_BYTES:
            os.replace(self.path, self.path + ".1")
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._written = time.monotonic()

    def save_state(self, lines: list[str]) -> None:
        """Keep the list and all settings in a file, but only write it when they changed."""
        kept = [line for line in lines if line.startswith(("M:", "C:"))]
        if kept == self._saved:
            return
        if _count_configs(self._read_state()) > _count_configs(lines):
            # Devices are gone, keep what we knew about them for setting them up again.
            os.replace(self.state_path, self.state_path + ".before_loss")
        state = {"at": datetime.now().isoformat(timespec="seconds"), "raw_lines": lines}
        with open(self.state_path + ".new", "w", encoding="utf-8") as file:
            json.dump(state, file, indent=2)
        os.replace(self.state_path + ".new", self.state_path)
        self._saved = kept

    def saved_list(self) -> list[str]:
        """The M lines from the last time the Cube still had its list."""
        return [line for line in self._read_state() if line.startswith("M:")]

    def _read_state(self) -> list[str]:
        try:
            with open(self.state_path, encoding="utf-8") as file:
                return json.load(file)["raw_lines"]
        except (OSError, ValueError, KeyError):
            return []

    def _read_last_count(self) -> int:
        try:
            with open(self.path, encoding="utf-8") as file:
                entries = [json.loads(line) for line in file if line.strip()]
        except (OSError, ValueError):
            return 0
        for entry in reversed(entries):
            if entry.get("devices") is not None:
                return entry["devices"]
        return 0
