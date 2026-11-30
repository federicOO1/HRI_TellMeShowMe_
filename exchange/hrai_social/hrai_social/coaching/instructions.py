"""One coaching instruction, as a person says it while teaching (English and Italian).

    "Put the mug on the tray" / "Metti la tazza sul vassoio"    -> PUT
    "Now the teapot" / "Ora la teiera"                          -> AGAIN (same as before)
    "Bring the tray to Nonna" / "Porta il vassoio alla nonna"   -> BRING
    "Pick up the bowl" / "Prendi la ciotola"                    -> PICK
    "Go to the counter" / "Vai al bancone"                      -> GO
    "That's it" / "Fatto"                                       -> FINISH
    "Forget it" / "Lascia stare"                                -> ABORT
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
    "kitchen_table": ("table", "tavolo"),
    "kitchen_counter": ("counter", "bancone"),
    "armchair": ("armchair", "poltrona"),
    "dock": ("dock", "base"),
}

_FINISH = (r"\b(that'?s it|that'?s all|done|finished|i'?m done|fatto|finito|ecco fatto|"
           r"basta così|basta cosi|ho finito)\b")
_ABORT = r"\b(forget it|never mind|cancel|lascia stare|annulla|lascia perdere)\b"
_PUT = r"\b(put|place|set|metti|mettila|mettilo|appoggia|posa)\b"
_ON = r"\b(on|onto|in|into|on top of|sul|sulla|sullo|sui|nel|nella|sopra|dentro)\b"
_BRING = r"\b(bring|take|carry|porta|portalo|portala|portagli|portale)\b"
_TO = r"\b(?:to|alla|al|a|da|per)\s+(?:la |il )?(\w+)"
_PICK = r"\b(pick up|pick|grab|take|prendi|afferra|solleva)\b"
_GO = r"\b(go to|go|vai|spostati)\b"
_AGAIN = r"^\s*(now|then|and|also|next|ora|poi|e|anche|adesso|dopo)\b"


def _place(text: str) -> str | None:
    words = set(re.findall(r"[a-zàèéìòù]+", text.lower()))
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
