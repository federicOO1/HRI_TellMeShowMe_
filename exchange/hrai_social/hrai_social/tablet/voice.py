"""The robot's voice (text-to-speech), with whatever engine the machine has.

Order of preference:
1. Piper (neural TTS, offline): needs the `piper` command and a voice model in $PIPER_MODEL
   (an .onnx file); the audio is played with afplay (macOS) or aplay (Linux);
2. `say` (built into macOS);
3. `espeak-ng` / `espeak` (Linux);
4. silent.

Speech runs on a background thread, in order, so the console never waits for it.
Call wait() to let the last sentence finish (before quitting, or between lines of a script).
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable


def _player() -> list[str] | None:
    for cmd in (["afplay"], ["aplay", "-q"], ["paplay"]):
        if shutil.which(cmd[0]):
            return cmd
    return None


def _piper_command(model: str, player: list[str]) -> Callable[[str], None]:
    def speak(text: str) -> None:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav = f.name
        try:
            subprocess.run(["piper", "--model", model, "--output_file", wav], input=text.encode(),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            subprocess.run([*player, wav], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            os.unlink(wav)
    return speak


def _simple_command(cmd: list[str]) -> Callable[[str], None]:
    def speak(text: str) -> None:
        subprocess.run([*cmd, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return speak


def detect_engine(preferred: str = "auto") -> tuple[str, Callable[[str], None] | None]:
    """(engine name, speak function); the function is None for the silent engine."""
    if preferred in ("off", "none", "silent"):
        return "silent", None
    model = os.environ.get("PIPER_MODEL")
    player = _player()
    if preferred in ("auto", "piper") and shutil.which("piper") and model and player:
        return "piper", _piper_command(model, player)
    if preferred in ("auto", "say") and sys.platform == "darwin" and shutil.which("say"):
        return "say", _simple_command(["say", "-r", "185"])
    for name in ("espeak-ng", "espeak"):
        if preferred in ("auto", "espeak") and shutil.which(name):
            return name, _simple_command([name, "-s", "155"])
    return "silent", None


class Voice:
    def __init__(self, engine: str = "auto"):
        self.engine, self._speak = detect_engine(engine)
        self.enabled = self._speak is not None
        self.spoken: list[str] = []      # everything sent to the voice, also when silent
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._thread: threading.Thread | None = None

    def say(self, text: str) -> None:
        self.spoken.append(text)
        if not self.enabled or self._speak is None:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        self._queue.put(text)

    def wait(self) -> None:
        if self._thread is not None:
            self._queue.join()

    def set_enabled(self, on: bool) -> bool:
        self.enabled = on and self._speak is not None
        return self.enabled

    def _run(self) -> None:
        while True:
            text = self._queue.get()
            try:
                if text is not None and self._speak is not None:
                    self._speak(text)
            except Exception:  # a voice problem must never stop the robot
                pass
            finally:
                self._queue.task_done()
