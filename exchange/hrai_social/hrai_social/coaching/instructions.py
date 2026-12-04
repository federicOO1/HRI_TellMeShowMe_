"""One coaching instruction, as a person says it while teaching.

    "Put the mug on the tray"    -> PUT
    "Now the teapot"             -> AGAIN (same as before)
    "Bring the tray to Nonna"    -> BRING
    "Pick up the bowl"           -> PICK
    "Go to the counter"          -> GO
    "That's it"                  -> FINISH
    "Forget it"                  -> ABORT
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from hrai_social.reasoning.intents import ObjectRef, object_ref


class InstrKind(str, Enum):
    PUT = "put"
    AGAIN = "again"
    BRING = "bring"
    PICK = "pick"
    GO = "go"
    FINISH = "finish"
    ABORT = "abort"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Instruction:
    kind: InstrKind
    obj: ObjectRef | None = None
    target_obj: ObjectRef | None = None
    target_place: str | None = None
    recipient: str | None = None
    text: str = ""


PLACE_WORDS = {
    "kitchen_table": ("table",),
    "kitchen_counter": ("counter",),
    "armchair": ("armchair",),
    "dock": ("dock", "base"),
}

_FINISH = r"\b(that'?s it|that'?s all|done|finished|i'?m done)\b"
_ABORT = r"\b(forget it|never mind|cancel)\b"
_PUT = r"\b(put|place|set)\b"
_ON = r"\b(on|onto|in|into|on top of)\b"
_BRING = r"\b(bring|take|carry)\b"
_TO = r"\bto\s+(\w+)"
_PICK = r"\b(pick up|pick|grab|take)\b"
_GO = r"\b(go to|go)\b"
_AGAIN = r"^\s*(now|then|and|also|next)\b"


def _place(text: str) -> str | None:
    words = set(re.findall(r"[a-z]+", text.lower()))
    return next((p for p, ws in PLACE_WORDS.items() if words & set(ws)), None)


def _person(word: str, names: dict[str, str]) -> str | None:
    w = word.lower()
    return next((uid for uid, name in names.items()
                 if w == uid or w in {n.lower() for n in name.split()}), None)


def parse_instruction(text: str, names: dict[str, str]) -> Instruction:
    low = text.lower().strip()
    if re.search(_ABORT, low):
        return Instruction(InstrKind.ABORT, text=text)
    if re.search(_FINISH, low):
        return Instruction(InstrKind.FINISH, text=text)

    if re.search(_PUT, low) and (m := re.search(_ON, low)):
        before, after = low[:m.start()], low[m.end():]
        target = object_ref(after)
        return Instruction(InstrKind.PUT, obj=object_ref(before), target_obj=target,
                           target_place=None if target else _place(after), text=text)

    if re.search(_BRING, low) and (m := re.search(_TO, low)):
        recipient = _person(m.group(1), names)
        if recipient is not None:
            return Instruction(InstrKind.BRING, obj=object_ref(low[:m.start()]),
                               recipient=recipient, text=text)

    if re.search(_GO, low) and (place := _place(low)) and object_ref(low) is None:
        return Instruction(InstrKind.GO, target_place=place, text=text)

    if re.search(_PICK, low) and (ref := object_ref(low)):
        return Instruction(InstrKind.PICK, obj=ref, text=text)

    if (ref := object_ref(low)) is not None and (re.search(_AGAIN, low) or len(low.split()) <= 3):
        return Instruction(InstrKind.AGAIN, obj=ref, text=text)

    return Instruction(InstrKind.UNKNOWN, text=text)
