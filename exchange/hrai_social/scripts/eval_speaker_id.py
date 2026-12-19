"""How well does the robot tell who is speaking from the voice? (perception/voice_id.py)

    python scripts/eval_speaker_id.py              # after scripts/make_voices.py (voices/enroll)
    python scripts/eval_speaker_id.py --md FILE    # also write the table as Markdown

Every sentence of the video script and the visitor's, said by each of the three synthetic voices
(scripts/make_voices.py), nearby and from another room (make_voices.far_field, a different room
echo for each sentence), with no second take. Each is enrolled against voices/enroll/ and decided as
the tablet does: accepted (as whom), doubt (anyone at home is plausible: the conservative profile) or
a stranger. For Nonna and Luca, "wrong person" is the dangerous error: the child taken for Nonna would
get the knife. The visitor is wrong when taken for anyone.

Needs requirements-voices.txt and sherpa-onnx (requirements-speech.txt).
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import make_voices as mv  # noqa: E402
from hrai_social.perception.speech import Listener  # noqa: E402
from hrai_social.perception.voice_id import VoiceID, open_set_scores, voice_estimate  # noqa: E402

HOME = ("nonna", "luca")
OUTCOMES = ("right person", "wrong person", "doubt", "stranger")


def outcome(who: str, scores: dict[str, float], asked: str | None = None) -> str:
    e = voice_estimate(scores, HOME, asked=asked)
    if e.identified:
        return "right person" if e.user_id == who else "wrong person"
    return "doubt" if e.plausible else "stranger"


class Cut:
    """The utterance as the tablet's Listener cuts it (Silero VAD), without transcribing it."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.listener = Listener("wav:", transcriber=lambda audio, speech_s: True)

    def __call__(self, audio):
        mv.write_wav(self.tmp, audio)
        return self.listener.last_audio if self.listener.listen(f"wav:{self.tmp}") else audio


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voices", default="voices", help="where make_voices.py wrote enroll/")
    ap.add_argument("--script", default="scripts/video_demo.txt")
    ap.add_argument("--md", help="write the table here as well")
    a = ap.parse_args()

    ids = VoiceID(Path(a.voices) / "enroll")
    lines, _ = mv.spoken_lines(Path(a.script).read_text().splitlines())
    texts = list(dict.fromkeys([l.text for l in lines] + mv.VISITOR))
    speakers = {who: mv.Speaker(v) for who, v in mv.VOICES.items()}

    cut = Cut(Path(a.voices) / ".eval_cut.wav")
    counts: dict[tuple[str, str], Counter] = {}
    cosines: dict[tuple[str, str], list[float]] = {}
    answers = Counter()    # nearby family lines in doubt: what turn-taking makes of them
    for room in ("nearby", "another room"):
        for who, speaker in speakers.items():
            c = counts.setdefault((room, who), Counter())
            for k, text in enumerate(texts):
                audio = speaker.say(text)
                if room == "another room":
                    audio = mv.far_field(audio, seed=1000 + k)
                sims = ids.similarities(cut(audio))
                scores = open_set_scores(sims)
                c[outcome(who, scores)] += 1
                if who in sims:
                    cosines.setdefault((room, who), []).append(sims[who])
                if room == "nearby" and who in HOME and outcome(who, scores) == "doubt":
                    other = next(u for u in HOME if u != who)
                    answers["doubt"] += 1
                    answers["asked them: theirs"] += outcome(who, scores, asked=who) == "right person"
                    answers["asked the other: wrong"] += outcome(who, scores, asked=other) == "wrong person"
                    answers[f"text: {text}"] += 1
            print(f"{room:13} {who:8} " + "  ".join(f"{o} {c[o]}" for o in OUTCOMES), file=sys.stderr)
    (Path(a.voices) / ".eval_cut.wav").unlink(missing_ok=True)

    rows = ["| where | who speaks | n | right person | wrong person | doubt (anyone at home) | stranger | own cosine, median |",
            "|---|---|---|---|---|---|---|---|"]
    for (room, who), c in counts.items():
        n = sum(c.values())
        cos = sorted(cosines.get((room, who), []))
        med = f"{cos[len(cos) // 2]:.2f}" if cos else "-"
        cells = []
        for o in OUTCOMES:
            right = (o == "right person" and who in HOME) or (o == "stranger" and who not in HOME)
            cell = f"{c[o]} ({100 * c[o] / n:.0f}%)"
            cells.append(f"**{cell}**" if right and c[o] else cell)
        rows.append(f"| {room} | {who} | {n} | " + " | ".join(cells) + f" | {med} |")
    table = "\n".join(rows)
    said = ", ".join(f'"{t[6:]}"' for t in answers if t.startswith("text: "))
    note = (f"\n\n{len(texts)} sentences per voice, cut by the VAD as the tablet does; enrolled: "
            f"{ids.describe()}. Thresholds: accept 0.75 with a 0.2 margin, doubt from 0.1 "
            "(perception/voice_id.py). Nearby family lines in doubt: "
            f"{answers['doubt']} ({said or '-'}); as the answer to a question put to the speaker, "
            f"{answers['asked them: theirs']} are taken as theirs; put to the other person, "
            f"{answers['asked the other: wrong']} would be taken for them.\n")
    print(table + note)
    if a.md:
        Path(a.md).write_text(table + note)


if __name__ == "__main__":
    main()
