"""Build the HuRIC part of experiment 6 (hrai_social/validation/huric_requests.json).

HuRIC 2.1 (Bastianelli et al., LREC 2014; https://github.com/crux82/huric, Apache-2.0) holds
spoken commands to a home robot, in English and Italian, annotated with FrameNet frames.
We keep the commands that ask for an object for the speaker: one command, one frame among
Bringing / Giving / Taking, no destination other than the speaker. The robot's house is not
HuRIC's, so the object (the Theme) is replaced by one of ours, in turn; the rest of the
sentence (verb, politeness, places) is the speaker's own. The expected reading follows from
the object put in: bring <category> [colour] [my], for the speaker.

    python scripts/build_huric_requests.py ~/.cache/huric-src/huric
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "hrai_social" / "validation" / "huric_requests.json"
ME = {"me", "to me", "for me", "here", "mi", "a me", "per me", "qui", "qua"}

# Our objects, in turn: (phrase, category, colour, my).
OBJECTS = {
    "en": [("the cookies", "jar", None, False), ("the blue mug", "mug", "blue", False),
           ("my cup", "mug", None, True), ("the almonds", "bowl", None, False),
           ("the pills", "medicine", None, False), ("the teapot", "teapot", None, False),
           ("the red cup", "mug", "red", False), ("the tray", "tray", None, False),
           ("the bowl", "bowl", None, False), ("my mug", "mug", None, True),
           ("the knife", "knife", None, False)],
    "it": [("i biscotti", "jar", None, False), ("la tazza blu", "mug", "blue", False),
           ("la mia tazza", "mug", None, True), ("le mandorle", "bowl", None, False),
           ("le medicine", "medicine", None, False), ("la teiera", "teapot", None, False),
           ("la tazza rossa", "mug", "red", False), ("il vassoio", "tray", None, False),
           ("la ciotola", "bowl", None, False), ("il coltello", "knife", None, False)],
}

# Not a request for one object: "some", "one", two objects, another task after the fetch,
# or no object at all.
SKIP = {"en": {"3329", "3330", "3334", "3335", "3336", "3039", "3085", "3380"},
        "it": {"4303", "4321", "4345", "4379", "5453", "5455", "5544", "4458"}}

# HuRIC splits Italian clitics and elisions into tokens: put them back as people write them.
JOIN = [(r"\bporta mi\b", "portami"), (r"\bportar mi\b", "portarmi"), (r"\bpassar mi\b", "passarmi"),
        (r"\bprender mi\b", "prendermi"), (r"\bdam mi\b", "dammi"), (r"(\w)' (\w)", r"\1'\2"),
        (r" 's\b", "'s")]


def commands(root: Path):
    for f in sorted(root.rglob("*.hrc")):
        lang = f.relative_to(root).parts[0]
        if lang not in OBJECTS:
            continue
        cmds = ET.parse(f).getroot().findall(".//command")
        if len(cmds) != 1:
            continue
        frames = cmds[0].findall(".//frame")
        if len(frames) != 1 or frames[0].get("name") not in ("Bringing", "Giving", "Taking"):
            continue
        yield lang, f.stem, cmds[0], frames[0]


def build(root: Path) -> list[dict]:
    rows, turn = [], {"en": 0, "it": 0}
    for lang, stem, cmd, frame in commands(root):
        if stem in SKIP[lang]:
            continue
        tokens = sorted(((int(t.get("id")), t.get("surface")) for t in cmd.iter("token")
                         if t.get("surface") is not None), key=lambda t: t[0])
        tokens = list(dict(tokens).items())
        fes = {fe.get("type"): sorted(int(t.get("id")) for t in fe.findall("token"))
               for fe in frame.iter("frameElement")}
        surface = dict(tokens)
        dest = [" ".join(surface[i] for i in fes[k]).lower()
                for k in ("Goal", "Beneficiary", "Recipient") if k in fes]
        if "Theme" not in fes or any(d not in ME for d in dest):
            continue
        first, last = fes["Theme"][0], fes["Theme"][-1]
        phrase, category, color, my = OBJECTS[lang][turn[lang] % len(OBJECTS[lang])]
        turn[lang] += 1
        words = [s for i, s in tokens if i < first] + [phrase] + [s for i, s in tokens if i > last]
        text = " ".join(words)
        for pattern, repl in JOIN:
            text = re.sub(pattern, repl, text)
        rows.append({"id": f"huric-{lang}-{stem}", "lang": lang, "frame": frame.get("name"),
                     "original": cmd.findtext("sentence").strip(), "text": text,
                     "expected": {"kind": "bring", "category": category, "color": color,
                                  "my": my, "recipient": None}})
    return rows


def main() -> None:
    root = Path(sys.argv[1]).expanduser()
    rev = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                         text=True).stdout.strip() or "unknown"
    rows = build(root)
    data = {"source": "HuRIC 2.1, https://github.com/crux82/huric (Apache-2.0), commit " + rev,
            "how": "Single-frame Bringing/Giving/Taking commands for the speaker; the Theme "
                   "replaced by one of our objects in turn (scripts/build_huric_requests.py).",
            "requests": rows}
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    by_lang = {lang: sum(r["lang"] == lang for r in rows) for lang in OBJECTS}
    print(f"{len(rows)} requests {by_lang} -> {OUT}")


if __name__ == "__main__":
    main()
