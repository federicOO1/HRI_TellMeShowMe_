"""Speech in: a microphone instead of the keyboard (HRI-5).

    microphone (16 kHz, mono)  ->  Silero VAD, frame by frame (32 ms)  ->  the utterance ends at a
    pause  ->  faster-whisper (English)  ->  text, how sure  ->  the tablet, handled exactly like
    a typed line

Push to talk: the tablet listens only when asked (Enter on an empty line), after the robot has
finished speaking, so it never hears its own voice. Typing stays the fallback, and it is what
the tests, the validation and the video script use.

Where the audio comes from (`open_source`):
- `sounddevice`: Windows, macOS, Linux with PortAudio;
- `parec`: Linux and WSL with PulseAudio or PipeWire (WSLg passes the Windows microphone on);
- `wav:FILE`: a recording, e.g. a sentence spoken by a text-to-speech voice (tests, checks).

Optional dependencies (requirements-speech.txt): faster-whisper, which also brings the Silero
VAD model and onnxruntime, and sounddevice. Without them the tablet works as before, typed.
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import time
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path

RATE = 16000
FRAME = 512                 # samples per VAD frame at 16 kHz (32 ms)
FRAME_MS = FRAME * 1000 // RATE


class NoMicrophone(RuntimeError):
    """No way to record here; the message says why."""


# --- when does an utterance start and end? --------------------------------------------------

@dataclass(frozen=True)
class EndpointConfig:
    threshold: float = 0.5          # speech probability of a frame
    min_speech_ms: int = 160        # shorter bursts are noise (a click, a cough)
    end_silence_ms: int = 700       # a pause this long ends the utterance
    preroll_ms: int = 300           # kept from before the speech started (the first syllable)
    max_utterance_s: float = 15.0
    listen_timeout_s: float = 8.0   # nothing said for this long: stop listening

    def frames(self, ms: float) -> int:
        return max(1, int(round(ms / FRAME_MS)))


class Endpointer:
    """Frame by frame: waiting -> speech -> done (a pause after speech) or timeout (no speech).
    Pure logic, so it is tested without audio; frames can be anything."""

    def __init__(self, cfg: EndpointConfig = EndpointConfig()):
        self.cfg = cfg
        self.min_run = cfg.frames(cfg.min_speech_ms)
        self.end_silence = cfg.frames(cfg.end_silence_ms)
        self.max_frames = cfg.frames(cfg.max_utterance_s * 1000)
        self.timeout = cfg.frames(cfg.listen_timeout_s * 1000)
        self.before: deque = deque(maxlen=cfg.frames(cfg.preroll_ms) + self.min_run)
        self.frames: list = []
        self.state = "waiting"
        self.run = self.silence = self.waited = 0

    def push(self, frame, prob: float) -> str:
        if self.state in ("done", "timeout"):
            return self.state
        if self.state == "waiting":
            self.before.append(frame)
            self.waited += 1
            self.run = self.run + 1 if prob >= self.cfg.threshold else 0
            if self.run >= self.min_run:
                self.state, self.frames = "speech", list(self.before)
            elif self.waited >= self.timeout:
                self.state = "timeout"
            return self.state
        self.frames.append(frame)
        # hysteresis: a frame counts as silence only well below the threshold
        self.silence = self.silence + 1 if prob < self.cfg.threshold - 0.15 else 0
        if self.silence >= self.end_silence or len(self.frames) >= self.max_frames:
            keep = len(self.frames) - max(0, self.silence - self.cfg.frames(200))
            self.frames = self.frames[:keep]          # keep 200 ms of the final pause
            self.state = "done"
        return self.state

    @property
    def speech_s(self) -> float:
        return len(self.frames) * FRAME / RATE


# --- voice activity: Silero VAD, as shipped with faster-whisper -----------------------------

class SileroVAD:
    """Speech probability of each 32 ms frame, keeping the model's state between frames."""

    CONTEXT = 64

    def __init__(self, path: str | Path | None = None):
        import numpy as np
        import onnxruntime
        if path is None:
            from faster_whisper.utils import get_assets_path
            path = Path(get_assets_path()) / "silero_vad_v6.onnx"
        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"],
                                                    sess_options=opts)
        self.np = np
        self.reset()

    def reset(self) -> None:
        np = self.np
        self.h = np.zeros((1, 1, 128), dtype="float32")
        self.c = np.zeros((1, 1, 128), dtype="float32")
        self.context = np.zeros((1, self.CONTEXT), dtype="float32")

    def __call__(self, frame) -> float:
        """`frame`: FRAME int16 samples."""
        np = self.np
        x = (np.asarray(frame, dtype="float32") / 32768.0).reshape(1, FRAME)
        out, self.h, self.c = self.session.run(
            None, {"input": np.concatenate([self.context, x], axis=1), "h": self.h, "c": self.c})
        self.context = x[:, -self.CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


# --- where the audio comes from ---------------------------------------------------------------

class WavSource:
    """A WAV file (16 kHz mono 16-bit), then a second of silence so the pause ends it."""

    def __init__(self, path: str | Path, tail_s: float = 1.0):
        self.path, self.tail_s = Path(path), tail_s

    def frames(self):
        import numpy as np
        with wave.open(str(self.path), "rb") as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                raise ValueError(f"{self.path}: need 16 kHz mono 16-bit, not "
                                 f"{w.getframerate()} Hz x{w.getnchannels()} {8 * w.getsampwidth()}-bit")
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        audio = np.concatenate([audio, np.zeros(int(self.tail_s * RATE), dtype="<i2")])
        audio = np.pad(audio, (0, -len(audio) % FRAME))
        yield from audio.reshape(-1, FRAME)

    def close(self) -> None:
        pass


class ParecSource:
    """PulseAudio (or PipeWire) through `parec`: Linux, and WSL, where WSLg passes on the
    Windows microphone. `$HRAI_PAREC` can point to a parec that is not on the PATH."""

    def __init__(self, device: str | None = None):
        exe = os.environ.get("HRAI_PAREC") or shutil.which("parec")
        if not exe:
            raise NoMicrophone("parec not found (pulseaudio-utils), and $HRAI_PAREC is not set")
        cmd = [exe, "--raw", "--format=s16le", f"--rate={RATE}", "--channels=1", "--latency-msec=30"]
        if device:
            cmd.append(f"--device={device}")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def frames(self):
        import numpy as np
        size = FRAME * 2
        while True:
            data = self.proc.stdout.read(size)
            if len(data) < size:
                raise NoMicrophone("the microphone stream stopped (parec ended): is a microphone "
                                   "connected, and may desktop apps use it?")
            yield np.frombuffer(data, dtype="<i2")

    def close(self) -> None:
        self.proc.kill()
        self.proc.wait()


class SoundDeviceSource:
    """PortAudio through `sounddevice` (Windows, macOS, Linux with libportaudio2)."""

    def __init__(self, device=None):
        import sounddevice as sd
        self.queue: queue.Queue = queue.Queue()
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                        device=device, callback=lambda data, *_: self.queue.put(bytes(data)))
        self.stream.start()

    def frames(self):
        import numpy as np
        while True:
            yield np.frombuffer(self.queue.get(timeout=5), dtype="<i2")

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


def _has_input_device() -> bool:
    try:
        import sounddevice as sd
        return any(d["max_input_channels"] > 0 for d in sd.query_devices())
    except Exception:          # not installed, or no PortAudio library
        return False


def open_source(spec: str = "auto"):
    """auto | sounddevice | parec[:DEVICE] | wav:FILE"""
    if spec.startswith("wav:"):
        return WavSource(spec[4:])
    if spec == "sounddevice" or (spec == "auto" and _has_input_device()):
        return SoundDeviceSource()
    if spec.startswith("parec") or spec == "auto":
        return ParecSource(spec.split(":", 1)[1] if ":" in spec else None)
    raise ValueError(f"unknown audio source {spec!r}")


# --- what was said --------------------------------------------------------------------------

@dataclass
class Heard:
    text: str
    avg_logprob: float          # Whisper's mean log-probability per token (0 = sure)
    no_speech_prob: float       # Whisper's estimate that there was no speech at all
    speech_s: float = 0.0       # length of the utterance
    asr_ms: float = 0.0         # time to transcribe it

    @property
    def sure(self) -> bool:
        """Clear enough to act on; otherwise the robot asks to hear it again."""
        return bool(self.text) and self.avg_logprob > -1.0 and self.no_speech_prob < 0.6

    def describe(self) -> str:
        how = "" if self.sure else ", unsure"
        return (f"microphone: \"{self.text}\" ({self.speech_s:.1f} s of speech, "
                f"transcribed in {self.asr_ms:.0f} ms, log-prob {self.avg_logprob:.2f}{how})")


def vocabulary(names: dict[str, str], objects) -> str:
    """A prompt with the household's words, so Whisper writes "Nonna" and "TIAGo" right."""
    people = ", ".join(sorted({n for n in names.values()}))
    things = ", ".join(sorted({o.label for o in objects}))
    return f"TIAGo, {people}. {things}, the cookies, the almonds, the pills."


class Transcriber:
    """faster-whisper, English. `device` auto tries the GPU, then the CPU."""

    def __init__(self, model: str | None = None, device: str | None = None, prompt: str = ""):
        from faster_whisper import WhisperModel
        self.name = model or os.environ.get("HRAI_ASR_MODEL", "small")
        device = device or os.environ.get("HRAI_ASR_DEVICE", "auto")
        self.prompt = prompt
        tries = [("cuda", "float16"), ("cpu", "int8")] if device == "auto" else \
                [(device, "float16" if device == "cuda" else "int8")]
        errors = []
        for dev, compute in tries:
            try:
                self.model = WhisperModel(self.name, device=dev, compute_type=compute)
                segments, _ = self.model.transcribe(_silence(), language="en")
                list(segments)   # the segments are lazy: run the model once, so a missing
                                 # CUDA library shows up here and not at the first sentence
                self.device = dev
                break
            except Exception as err:   # e.g. no CUDA libraries: fall back to the CPU
                errors.append(f"{dev}: {err}")
        else:
            raise RuntimeError("could not load Whisper: " + "; ".join(errors))

    def __call__(self, audio, speech_s: float = 0.0) -> Heard:
        start = time.perf_counter()
        segments, _ = self.model.transcribe(audio, language="en", beam_size=5, temperature=0.0,
                                            initial_prompt=self.prompt or None,
                                            condition_on_previous_text=False, vad_filter=False)
        segments = list(segments)
        text = " ".join(s.text.strip() for s in segments).strip()
        logprob = (sum(s.avg_logprob for s in segments) / len(segments)) if segments else -10.0
        no_speech = max((s.no_speech_prob for s in segments), default=1.0)
        return Heard(text, logprob, no_speech, speech_s, (time.perf_counter() - start) * 1000)


def _silence():
    import numpy as np
    return np.zeros(RATE // 2, dtype="float32")


class Listener:
    """One utterance per `listen()`: open the source, wait for speech, stop at the pause."""

    def __init__(self, source: str, transcriber: Transcriber, vad: SileroVAD | None = None,
                 cfg: EndpointConfig = EndpointConfig()):
        self.spec, self.transcriber, self.cfg = source, transcriber, cfg
        self.vad = vad or SileroVAD()
        self.last_audio = None      # the last utterance (float32, 16 kHz): who said it? (voice_id.py)

    def listen(self, spec: str | None = None) -> Heard | None:
        """None: nothing was said before the timeout. `spec`: another source for this time only
        (e.g. wav:FILE)."""
        import numpy as np
        self.last_audio = None
        source = open_source(spec or self.spec)
        self.vad.reset()
        ep = Endpointer(self.cfg)
        try:
            for frame in source.frames():
                if ep.push(frame, self.vad(frame)) in ("done", "timeout"):
                    break
        finally:
            source.close()
        if ep.state != "done":
            return None
        audio = np.concatenate(ep.frames).astype("float32") / 32768.0
        self.last_audio = audio
        return self.transcriber(audio, ep.speech_s)
