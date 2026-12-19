"""Who is speaking, from the voice: the "voice" evidence of speaker_id.py, measured instead of typed.

    the utterance (16 kHz)  ->  speaker embedding (WeSpeaker ResNet34 through sherpa-onnx, 256
    numbers)  ->  cosine with each person's enrolled voice  ->  open-set scores  ->  who is speaking

Enrolment: a few sentences per person, none of them said in the demo (voices/enroll/<person>/*.wav,
written by scripts/make_voices.py); a person's voice is the mean of their embeddings.

Open set: the household is not everyone. Next to the enrolled people there is "someone else", a
fixed anchor at cosine TAU, and a softmax at temperature T turns the cosines into scores that add up
to one with it. A clear voice of a family member wins by far (cosine 0.5-0.9 against <0.25 for the
others); a stranger's voice matches no one and the anchor takes almost everything.

What the robot concludes (`voice_estimate`):
- accepted:  one person scores at least ACCEPT, and MARGIN more than the next;
- doubt:     someone scores at least FLOOR but nobody is accepted. A weak voice (from another room,
             over noise) cannot rule anyone out: measured on far-field clips, Nonna's "Yes" matched
             Luca better than Nonna, and Luca's "Bring me the bowl" matched both the same. So every
             family member at home is plausible, and the rule layer gets the conservative profile
             (a child's restrictions if a child is at home);
- unknown:   nobody reaches FLOOR: someone the robot does not know.
An answer is the exception to doubt: a one-word "Yes" carries little of the voice (it often stays
below ACCEPT even nearby), so if the robot has just asked someone and the weak voice leans to them,
it is their answer.

The numbers behind these thresholds are in scripts/eval_speaker_id.py (README, "Speaker
identification from the voice").

The tablet computes the scores where the audio is and sends them before the line as
`/voiceid nonna=0.87 luca=0.04`, so the social node needs neither the model nor the audio.
Optional dependency: sherpa-onnx (requirements-speech.txt); the model is downloaded once to
$HRAI_SPEAKER_MODEL (default ~/.local/share/speaker-models/).
"""
from __future__ import annotations

import os
import sys
import urllib.request
import wave
from collections.abc import Iterable, Mapping
from pathlib import Path

from hrai_social.perception.speaker_id import SpeakerEstimate

T = 0.1          # softmax temperature on the cosines
TAU = 0.3        # cosine of "someone else"
ACCEPT = 0.75
MARGIN = 0.2
FLOOR = 0.1

MODEL = "wespeaker_en_voxceleb_resnet34.onnx"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/"
             f"speaker-recongition-models/{MODEL}")   # sic: the release tag is spelt that way


# --- from cosines to a decision (pure, tested without the model) ---------------------------

def open_set_scores(similarities: Mapping[str, float], t: float = T, tau: float = TAU) -> dict[str, float]:
    """Softmax over the enrolled people and "someone else" (cosine `tau`); that one is left out,
    so the scores add up to less than one."""
    import math
    top = max([tau, *similarities.values()])
    z = {who: math.exp((s - top) / t) for who, s in similarities.items()}
    total = sum(z.values()) + math.exp((tau - top) / t)
    return {who: v / total for who, v in z.items()}


def voice_estimate(scores: Mapping[str, float], home: Iterable[str], asked: str | None = None,
                   accept: float = ACCEPT, margin: float = MARGIN, floor: float = FLOOR) -> SpeakerEstimate:
    """Accepted, doubt (everyone at `home` plausible) or unknown (nobody plausible).

    `asked`: the person the robot is waiting for an answer from (a question, a preview). A short
    answer ("Yes", "No") carries little of the voice: if it is too weak to tell but leans to the
    person who was asked, it is theirs, as in any conversation. It never overrides a voice that
    leans to someone else, and without a question nothing changes."""
    ranked = sorted(scores, key=scores.get, reverse=True)
    best = scores[ranked[0]] if ranked else 0.0
    second = scores[ranked[1]] if len(ranked) > 1 else 0.0
    if ranked and best >= accept and best - second >= margin:
        return SpeakerEstimate(ranked[0], best, (ranked[0],), dict(scores))
    home = set(home)
    if best >= floor and asked is not None and ranked[0] == asked and asked in home:
        return SpeakerEstimate(asked, best, (asked,), dict(scores))
    if best >= floor:
        plausible = tuple(sorted(home, key=lambda u: -scores.get(u, 0.0)))
        return SpeakerEstimate(None, best, plausible, dict(scores))
    return SpeakerEstimate(None, best, (), dict(scores))


def verdict(estimate: SpeakerEstimate, accept: float = ACCEPT) -> str:
    if estimate.identified and estimate.confidence < accept:
        return f"weak, but {estimate.user_id} was asked: taken as theirs"
    if estimate.identified:
        return f"accepted: {estimate.user_id}"
    if estimate.plausible:
        return "too weak to tell: anyone at home"
    return "no one I know"


def format_scores(scores: Mapping[str, float]) -> str:
    """`nonna=0.87 luca=0.04`, the arguments of the tablet's /voiceid."""
    return " ".join(f"{who}={s:.2f}" for who, s in scores.items())


def parse_scores(args: Iterable[str]) -> dict[str, float]:
    """Inverse of format_scores; ValueError on anything else."""
    scores = {}
    for arg in args:
        who, _, value = arg.partition("=")
        if not who or not value:
            raise ValueError(arg)
        scores[who.lower()] = float(value)
        if not 0.0 <= scores[who.lower()] <= 1.0:
            raise ValueError(arg)
    return scores


# --- the model -------------------------------------------------------------------------------

def model_path() -> Path:
    """The embedding model, downloaded the first time."""
    path = Path(os.environ.get("HRAI_SPEAKER_MODEL", Path.home() / ".local/share/speaker-models" / MODEL))
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {MODEL_URL}", file=sys.stderr)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, tmp)
        tmp.rename(path)
    return path


def read_wav(path: str | Path):
    """16 kHz mono 16-bit -> float32 in [-1, 1]."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise ValueError(f"{path}: need 16 kHz mono 16-bit")
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32") / 32768.0


class VoiceID:
    """Speaker embeddings, and each person's enrolled voice. `enroll_dir`: one folder per person
    (named by user id) with a few WAVs of them speaking."""

    def __init__(self, enroll_dir: str | Path | None = None, model: str | Path | None = None,
                 threads: int = 2):
        import sherpa_onnx
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model or model_path()),
                                                          num_threads=threads)
        if not cfg.validate():
            raise RuntimeError(f"bad speaker model {model or model_path()}")
        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        self.voices: dict = {}
        self.clips: dict[str, int] = {}
        if enroll_dir is not None:
            for folder in sorted(p for p in Path(enroll_dir).iterdir() if p.is_dir()):
                wavs = sorted(folder.glob("*.wav"))
                if wavs:
                    self.enroll(folder.name, [read_wav(w) for w in wavs])

    def embed(self, audio):
        """Unit-length embedding of float32 audio at 16 kHz."""
        import numpy as np
        stream = self.extractor.create_stream()
        stream.accept_waveform(16000, np.asarray(audio, dtype="float32"))
        stream.input_finished()
        e = np.asarray(self.extractor.compute(stream), dtype="float64")
        return e / max(1e-9, float(np.linalg.norm(e)))

    def enroll(self, who: str, clips: list) -> None:
        import numpy as np
        mean = np.mean([self.embed(c) for c in clips], axis=0)
        self.voices[who] = mean / float(np.linalg.norm(mean))
        self.clips[who] = len(clips)

    def similarities(self, audio) -> dict[str, float]:
        e = self.embed(audio)
        return {who: float(e @ v) for who, v in self.voices.items()}

    def scores(self, audio) -> dict[str, float]:
        return open_set_scores(self.similarities(audio))

    def describe(self) -> str:
        return ", ".join(f"{who} ({n} clips)" for who, n in self.clips.items()) or "nobody"
