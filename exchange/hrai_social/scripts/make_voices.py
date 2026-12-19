"""Synthetic voices for the demo: each line a person says in a tablet script, as a WAV in their voice.

    python scripts/make_voices.py                  # scripts/video_demo.txt -> voices/
    python scripts/make_voices.py --check          # then Whisper reads every clip back
    python scripts/make_voices.py --script FILE --out DIR

Run it from exchange/hrai_social. Needs requirements-voices.txt (piper-tts, scipy); --check also
needs requirements-speech.txt. The Piper voices are downloaded once, to $PIPER_VOICES
(default ~/.local/share/piper-voices).

Writes, in --out:
- lines/NN_<person>.wav     each line a person says in the script, in their voice;
- enroll/<person>/K.wav     sentences that are not in the script, to register each voice
                            (speaker identification);
- visitor/K.wav             lines in the voice of someone the robot does not know;
- <script>_voiced.txt       the script with each spoken line replaced by `/hear` of its clip;
- index.json                each file: who, what, which voice.

All clips are 16 kHz, mono, 16-bit, as the tablet's /hear wants. A line after /unsure is said from
another room (lines/NN_<person>_far.wav: the room's echo, a muffled sound and background noise): the
words stay clear, the voice does not, so speaker identification cannot tell who it is (the tablet's
--speaker-id, perception/voice_id.py). The voices are synthetic: say so wherever the clips are used
(report, video).

--check reads every clip back with Whisper and, where sherpa-onnx is installed, checks the voice too:
a line said nearby is recognised as its speaker, a line from another room is not recognised as anyone,
the visitor is no one the robot knows. A clip that fails is made again (up to TRIES times), so the
clips show what the script means; scripts/eval_speaker_id.py measures how often each case happens.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
import wave
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

RATE = 16000
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"
NOISE_SNR_DB = 12.0     # the /unsure lines: speech this much louder than the noise (the words stay clear)
SEED = 7
# The /unsure lines, from another room: reverberation time, direct sound against the echo, the band
# that comes through the door. Stronger than this and Whisper mishears the words (tried: 0.8-1 s,
# -9 to -12 dB, 300-2000 Hz or narrower).
ROOM_RT60_S = 0.6
ROOM_DRR_DB = -6.0
ROOM_BAND_HZ = (300, 3400)


@dataclass(frozen=True)
class Voice:
    model: str                 # a Piper voice, e.g. en_GB-jenny_dioco-medium
    length_scale: float = 1.0  # > 1: slower
    semitones: float = 0.0     # higher (> 0) or lower, by resampling: formants move too


# Three different speakers. Luca's voice is a woman's voice raised by 3 semitones, with its
# formants: no Piper voice is a child's (4 semitones made Whisper mishear him).
VOICES = {
    "nonna": Voice("en_GB-jenny_dioco-medium", length_scale=1.15, semitones=-1.0),
    "luca": Voice("en_US-hfc_female-medium", length_scale=1.0, semitones=3.0),
    "visitor": Voice("en_US-ryan-medium"),
}

# To register each voice: what they would say on any day, none of it in the video script.
ENROLL = {
    "nonna": [
        "Good morning, dear. Did you sleep well?",
        "I always have my tea at four in the afternoon.",
        "Luca, put your jacket on, it is cold outside.",
        "My glasses must be somewhere in the living room.",
    ],
    "luca": [
        "Can I play football after school today?",
        "Nonna, I finished all my homework!",
        "I like the almonds, but I like the cookies more.",
        "Look, the robot is going to the kitchen.",
    ],
}
VISITOR = [
    "Hello, is anyone home? I'm here to read the gas meter.",
    "Could you give me the knife, please?",
    "Bring me the pills.",
]


# --- voices ------------------------------------------------------------------------------------

def voices_dir() -> Path:
    return Path(os.environ.get("PIPER_VOICES", Path.home() / ".local/share/piper-voices"))


def model_path(name: str) -> Path:
    """The voice's .onnx, downloaded with its .json the first time."""
    lang, speaker, quality = name.split("-")
    onnx = voices_dir() / f"{name}.onnx"
    for path in (onnx, onnx.with_suffix(".onnx.json")):
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"{HF}/{lang.split('_')[0]}/{lang}/{speaker}/{quality}/{path.name}"
            print(f"downloading {url}", file=sys.stderr)
            tmp = path.with_suffix(path.suffix + ".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.rename(path)
    return onnx


class Speaker:
    def __init__(self, voice: Voice):
        from piper import PiperVoice  # piper-tts 1.x (2.0 will call it piper_tts)
        self.voice = voice
        self.piper = PiperVoice.load(str(model_path(voice.model)))

    def say(self, text: str) -> np.ndarray:
        """`text` in this voice: float32 at 16 kHz."""
        from piper import SynthesisConfig
        from scipy.signal import resample_poly
        k = 2 ** (self.voice.semitones / 12)
        # Synthesised k times slower, then played k times faster: the pitch moves by k and the
        # length comes back to what length_scale asks.
        cfg = SynthesisConfig(length_scale=self.voice.length_scale * k)
        chunks = list(self.piper.synthesize(text, syn_config=cfg))
        audio = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float64)
        rate = chunks[0].sample_rate
        ratio = Fraction(RATE / (rate * k)).limit_denominator(2000)
        out = resample_poly(audio, ratio.numerator, ratio.denominator)
        return (out / max(1e-9, np.abs(out).max()) * 0.8).astype(np.float32)


def with_noise(audio: np.ndarray, snr_db: float = NOISE_SNR_DB, seed: int = SEED) -> np.ndarray:
    """Background noise (a room, a running tap), pink-ish, at `snr_db` below the speech."""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(len(audio))
    spectrum = np.fft.rfft(white) / np.sqrt(np.maximum(1, np.arange(len(white) // 2 + 1)))
    noise = np.fft.irfft(spectrum, n=len(white))
    gain = np.sqrt(np.mean(audio ** 2) / np.mean(noise ** 2) / 10 ** (snr_db / 10))
    out = audio + gain * noise
    return (out / np.abs(out).max() * 0.8).astype(np.float32)


def far_field(audio: np.ndarray, seed: int = SEED) -> np.ndarray:
    """`audio` as heard from another room: the room's echo (an exponentially decaying tail), the
    band that comes through, then background noise."""
    from scipy.signal import butter, fftconvolve, sosfilt
    rng = np.random.default_rng(seed)
    n = int(ROOM_RT60_S * RATE)
    t = np.arange(n) / RATE
    ir = rng.standard_normal(n) * np.exp(-6.9 * t / ROOM_RT60_S)   # -60 dB after RT60
    ir[: RATE // 200] = 0                                           # first reflections after 5 ms
    ir /= np.sqrt(np.sum(ir ** 2))
    ir[0] = 10 ** (ROOM_DRR_DB / 20)                                # the direct sound
    out = fftconvolve(audio.astype(np.float64), ir)[: len(audio) + n // 2]
    out = sosfilt(butter(4, ROOM_BAND_HZ, btype="band", fs=RATE, output="sos"), out)
    return with_noise((out / np.abs(out).max() * 0.8).astype(np.float32), seed=seed)


def write_wav(path: Path, audio: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


# --- the script --------------------------------------------------------------------------------

@dataclass
class Line:
    file: str
    who: str
    text: str
    far: bool = False          # said from another room (after /unsure)


def spoken_lines(script: list[str]) -> tuple[list[Line], list[str]]:
    """The lines people say, and the script with each of them replaced by /hear of its clip."""
    lines, voiced = [], []
    current, unsure = None, False
    for raw in script:
        s = raw.strip()
        if not s or s.startswith("#"):
            voiced.append(raw)
            continue
        if s.startswith("/"):
            cmd = s.split()
            if cmd[0] == "/as" and len(cmd) > 1:
                current = cmd[1].lower()
            elif cmd[0] == "/unsure":
                unsure = True
            voiced.append(raw)
            continue
        who, text = current, s
        if m := re.match(r"@(\w+)\s+(.*)", s):
            who, text = m.group(1).lower(), m.group(2)
        if who not in VOICES:
            raise SystemExit(f"no voice for {who!r} (line {s!r}): start the script with /as")
        n = len(lines) + 1
        line = Line(f"lines/{n:02d}_{who}{'_far' if unsure else ''}.wav", who, text, unsure)
        lines.append(line)
        hear = f"/hear {OUT_PREFIX}{line.file}"
        voiced += [hear] if who == current else [f"/as {who}", hear, f"/as {current}"]
        unsure = False
    # An /as straight before another /as, or naming who already speaks, does nothing: drop it.
    tidy, speaking = [], None
    for v, nxt in zip(voiced, voiced[1:] + [""]):
        if v.startswith("/as "):
            if nxt.startswith("/as ") or v[4:].strip().lower() == speaking:
                continue
            speaking = v[4:].strip().lower()
        tidy.append(v)
    return lines, tidy


OUT_PREFIX = ""   # set in main: where the clips are, as seen from where the tablet runs


TRIES = 3   # with --check: a clip Whisper mishears is made again (Piper's output varies a little)


class Checker:
    """Whisper reads a clip back through the tablet's own pipeline."""

    def __init__(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from hrai_social.perception.speech import Listener, Transcriber, vocabulary
        from hrai_social.scenario import build_users, build_world
        names = {uid: user.name for uid, user in build_users().items()}
        # The household's words, as the tablet gives them to Whisper (tablet/__main__.py).
        self.ears = Listener("wav:", Transcriber(prompt=vocabulary(names, build_world().objects.values())))

    def heard(self, path: Path, text: str) -> tuple[bool, str]:
        """(read back exactly and sure, what Whisper wrote)"""
        def norm(t: str) -> str:
            return " ".join(re.findall(r"[a-z']+", t.lower()))
        h = self.ears.listen(f"wav:{path}")
        got = h.text if h else ""
        self.audio = self.ears.last_audio    # what the tablet's speaker identification gets
        return h is not None and h.sure and norm(got) == norm(text), got

    voices = None   # perception/voice_id.VoiceID, once the enrolment clips are written
    audio = None    # the last utterance, as the tablet's Listener cut it

    def enroll(self, folder: Path) -> None:
        try:
            from hrai_social.perception.voice_id import VoiceID
            self.voices = VoiceID(folder)
        except ImportError:
            print("no sherpa-onnx: the voices are not checked (requirements-speech.txt)")

    def voice(self, path: Path, clip: Line) -> tuple[bool, str]:
        """(the voice gives what the clip means, what it gives), on the utterance as the tablet cuts
        it. A line said nearby must be its speaker's, at least when they were just asked (a short
        answer); one from another room nobody's, when nobody was asked."""
        if self.voices is None:
            return True, ""
        from hrai_social.perception.voice_id import read_wav, verdict, voice_estimate
        audio = self.audio if self.audio is not None else read_wav(path)
        home = list(self.voices.voices)
        scores = self.voices.scores(audio)
        if clip.who not in home:
            estimate, ok = voice_estimate(scores, home), lambda e: verdict(e) == "no one I know"
        elif clip.far:
            estimate, ok = voice_estimate(scores, home), lambda e: not e.identified and e.plausible
        else:
            estimate, ok = voice_estimate(scores, home, asked=clip.who), lambda e: e.user_id == clip.who
        return bool(ok(estimate)), verdict(estimate)


def main() -> None:
    global OUT_PREFIX
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--script", default="scripts/video_demo.txt")
    ap.add_argument("--out", default="voices")
    ap.add_argument("--check", action="store_true",
                    help=f"read every clip back with Whisper; make a misheard one again (up to {TRIES} times)")
    a = ap.parse_args()
    out, script = Path(a.out), Path(a.script)
    OUT_PREFIX = f"{a.out.rstrip('/')}/"

    lines, voiced = spoken_lines(script.read_text().splitlines())
    enroll = [Line(f"enroll/{who}/{k}.wav", who, text)
              for who, sentences in ENROLL.items() for k, text in enumerate(sentences, 1)]
    clips = enroll + lines + [Line(f"visitor/{k}.wav", "visitor", text) for k, text in enumerate(VISITOR, 1)]
    speakers = {who: Speaker(v) for who, v in VOICES.items()}
    checker = Checker() if a.check else None
    misheard = wrong_voice = 0
    for i, clip in enumerate(clips):
        if checker is not None and i == len(enroll):
            checker.enroll(out / "enroll")
        for attempt in range(1, TRIES + 1):
            audio = speakers[clip.who].say(clip.text)
            write_wav(out / clip.file, far_field(audio, seed=SEED + attempt - 1) if clip.far else audio)
            if checker is None:
                break
            words, got = checker.heard(out / clip.file, clip.text)
            voice, who = checker.voice(out / clip.file, clip) if i >= len(enroll) else (True, "")
            if words and voice:
                break
        if checker is not None:
            misheard += not words
            wrong_voice += not voice
            note = (f"  MISHEARD: {got!r}" if not words else f"  VOICE: {who}" if not voice
                    else f" (take {attempt})" if attempt > 1 else "")
            print(f"{'ok' if words and voice else '!!'} {clip.file:30} {clip.text!r}{note}")

    voiced_path = out / f"{script.stem}_voiced.txt"
    voiced_path.write_text("# Made by scripts/make_voices.py from " + script.name
                           + ": the spoken lines are synthetic voices (Piper).\n" + "\n".join(voiced) + "\n")
    (out / "index.json").write_text(json.dumps(
        {"voices": {w: asdict(v) for w, v in VOICES.items()}, "clips": [asdict(c) for c in clips]}, indent=1))
    print(f"{len(clips)} clips in {out}/ ({len(lines)} script lines); voiced script: {voiced_path}")
    if checker is not None:
        print(f"Whisper: {len(clips) - misheard} of {len(clips)} read back exactly")
        if checker.voices is not None:
            checked = len(clips) - len(enroll)
            print(f"voice: {checked - wrong_voice} of {checked} give the speaker the script means")


if __name__ == "__main__":
    main()
