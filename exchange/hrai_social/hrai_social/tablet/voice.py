"""The robot's voice (text-to-speech), with whatever engine the machine has.

Order of preference:
1. a voice host, if $HRAI_VOICE_HOST names one (`python -m hrai_social.tablet.voice_host` on another
   machine, or on the computer that runs the simulation's container): it speaks each sentence with its
   own engine. The tablet in the container uses it, since the container has no sound: under Docker Desktop
   the WSLg sound socket mounted into it does not answer;
2. Piper (neural TTS, offline): needs the `piper` command and a voice model in $PIPER_MODEL
   (an .onnx file); the audio is played with afplay (macOS), aplay or paplay (Linux);
3. `say` (built into macOS);
4. SAPI, Windows' own voice, through PowerShell (built into Windows);
5. `espeak-ng` / `espeak` (Linux);
6. silent.

Speech runs on a background thread, in order, so the console never waits for it.
Call wait() to let the last sentence finish (before quitting, or between lines of a script).
"""
from __future__ import annotations

import http.client
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable

HOST_TIMEOUT = 2.0      # s, to find the voice host
SAY_TIMEOUT = 120.0     # s, for the voice host to say one sentence
# Windows: one PowerShell process speaks every sentence it reads, and writes a line when it has finished.
SAPI = ("[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "while (($l = [Console]::In.ReadLine()) -ne $null) { $s.Speak($l); [Console]::Out.WriteLine('.') }")
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # the host is local: no proxy


def _player() -> Callable[[str], None] | None:
    """Plays a .wav file to the end: winsound on Windows, else afplay, aplay or paplay."""
    if sys.platform == "win32":
        import winsound
        return lambda wav: winsound.PlaySound(wav, winsound.SND_FILENAME)
    for cmd in (["afplay"], ["aplay", "-q"], ["paplay"]):
        if shutil.which(cmd[0]):
            return lambda wav, cmd=cmd: subprocess.run([*cmd, wav], stdout=subprocess.DEVNULL,
                                                       stderr=subprocess.DEVNULL)
    return None


def _piper_command(model: str, play: Callable[[str], None]) -> Callable[[str], None]:
    def speak(text: str) -> None:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav = f.name
        try:
            subprocess.run(["piper", "--model", model, "--output_file", wav], input=text.encode(),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            play(wav)
        finally:
            os.unlink(wav)
    return speak


def _simple_command(cmd: list[str]) -> Callable[[str], None]:
    def speak(text: str) -> None:
        subprocess.run([*cmd, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return speak


def _sapi_command() -> Callable[[str], None]:
    proc: subprocess.Popen | None = None

    def speak(text: str) -> None:
        nonlocal proc
        if proc is None or proc.poll() is not None:
            proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8")
        proc.stdin.write(" ".join(text.split()) + "\n")
        proc.stdin.flush()
        proc.stdout.readline()   # when the sentence has been said
    return speak


def host_engine(url: str) -> str | None:
    """The engine the voice host at `url` speaks with, or None if no voice host answers there."""
    try:
        with _direct.open(url.rstrip("/") + "/", timeout=HOST_TIMEOUT) as resp:
            name = resp.read(200).decode("utf-8", "replace").strip()
    except (OSError, ValueError, http.client.HTTPException):   # nothing there, or not a voice host
        return None
    return name if name and name != "silent" else None


def _host_command(url: str) -> Callable[[str], None]:
    def speak(text: str) -> None:
        req = urllib.request.Request(url.rstrip("/") + "/say", data=text.encode("utf-8"), method="POST",
                                     headers={"Content-Type": "text/plain; charset=utf-8"})
        try:
            with _direct.open(req, timeout=SAY_TIMEOUT) as resp:   # answers once the sentence has been said
                resp.read()
        except urllib.error.HTTPError as err:   # keep the voice host's own reason
            raise RuntimeError(f"voice host: {err.read().decode('utf-8', 'replace') or err}") from None
    return speak


def detect_engine(preferred: str = "auto", use_host: bool = True) -> tuple[str, Callable[[str], None] | None]:
    """(engine name, speak function); the function is None for the silent engine. Without `use_host`,
    only this machine's engines (the voice host itself)."""
    if preferred in ("off", "none", "silent"):
        return "silent", None
    host = os.environ.get("HRAI_VOICE_HOST") if use_host else None
    if preferred in ("auto", "host") and host:
        remote = host_engine(host)
        if remote is not None:
            return f"{remote} on {host}", _host_command(host)
    model = os.environ.get("PIPER_MODEL")
    play = _player()
    if preferred in ("auto", "piper") and shutil.which("piper") and model and play:
        return "piper", _piper_command(model, play)
    if preferred in ("auto", "say") and sys.platform == "darwin" and shutil.which("say"):
        return "say", _simple_command(["say", "-r", "185"])
    if preferred in ("auto", "sapi") and sys.platform == "win32" and shutil.which("powershell"):
        return "sapi", _sapi_command()
    for name in ("espeak-ng", "espeak"):
        if preferred in ("auto", "espeak") and shutil.which(name):
            return name, _simple_command([name, "-s", "155"])
    if host and preferred in ("auto", "host"):
        return f"silent (no voice host answers at {host})", None
    if use_host and preferred in ("auto", "host"):
        return "silent (no voice engine here, and $HRAI_VOICE_HOST is not set)", None
    return "silent", None


class Voice:
    def __init__(self, engine: str = "auto"):
        self.engine, self._speak = detect_engine(engine)
        self.enabled = self._speak is not None
        self.spoken: list[str] = []      # everything sent to the voice, also when silent
        self.error: str | None = None    # why the last sentence could not be said (shown by /voice)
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
                    self.error = None
            except Exception as err:  # a voice problem must never stop the robot; /voice tells it
                self.error = f"{type(err).__name__}: {err}"
            finally:
                self._queue.task_done()
