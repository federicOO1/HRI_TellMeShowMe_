"""Template-based understanding of requests (English and Italian).

This is the deterministic baseline of the dialogue manager: it always works, it is
testable, and an LLM parser can later produce the same `Intent` objects.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from hrai_social.perception import SignalKind, interpret


class IntentKind(str, Enum):
    BRING = "bring"
    RUN_PROCEDURE = "run_procedure"
    TEACH = "teach"
    MORE_AUTONOMY = "more_autonomy"
    LESS_AUTONOMY = "less_autonomy"
    IDENTIFY = "identify"
    YES = "yes"
    NO = "no"
    STOP = "stop"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ObjectRef:
    """What the person said about the object, before resolving it."""
    text: str
    category: str | None = None
    color: str | None = None
    possessive: bool = False   # "my mug"
    deictic: bool = False      # "that cup"


@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    obj: ObjectRef | None = None
    recipient: str | None = None   # user id, or None = the speaker
    person: str | None = None      # IDENTIFY
    procedure: str | None = None   # RUN_PROCEDURE


CATEGORY_WORDS = {
    "mug": ("mug", "cup", "tazza", "tazzina"),
    "teapot": ("teapot", "teiera"),
    "bowl": ("bowl", "ciotola", "scodella", "almonds", "almond", "mandorle", "mandorla"),
    "knife": ("knife", "coltello"),
    "tray": ("tray", "vassoio"),
    "medicine": ("pills", "pill", "medicine", "medicines", "medicina", "medicine", "pastiglie"),
    "jar": ("cookies", "cookie", "biscotti", "biscotto"),
}
COLOR_WORDS = {"blue": ("blue", "blu", "azzurra", "azzurro"), "red": ("red", "rossa", "rosso")}

_BRING = (r"\b(bring|give|pass|hand|fetch|get|take|porta|portami|portale|portagli|dammi|dai|"
          r"passami|prendi|prendimi)\b")
_ME = r"\b(me|mi|portami|dammi|passami|prendimi)\b"
_POSSESSIVE = r"\b(my|mine|mia|mio)\b"
_POLITE = r"\b(please|per favore|per piacere)\b"
_DEICTIC = r"\b(that|this|quella|quello|questa|questo|quel)\b"
_MORE = (r"(you can (just )?do it|don'?t ask|no need to ask|puoi fare da sol|"
         r"non (serve|c'è bisogno di) chiedere|fai pure)")
_LESS = r"(always ask|ask me first|chiedimi sempre|chiedi(mi)? prima)"
_TEACH = r"\b(let me teach|i'?ll teach|i will teach|teach you|ti insegno|ti mostro come)\b"
_IDENTIFY = r"\b(it'?s me|i am|i'm|this is|sono|sono io)\b[ ,]*(\w+)?"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zàèéìòù']+", text.lower())


def object_ref(text: str) -> ObjectRef | None:
    words = set(_words(text))
    category = next((c for c, ws in CATEGORY_WORDS.items() if words & set(ws)), None)
    color = next((c for c, ws in COLOR_WORDS.items() if words & set(ws)), None)
    if category is None and color is None:
        return None
    low = text.lower()
    return ObjectRef(text, category, color, bool(re.search(_POSSESSIVE, low)),
                     bool(re.search(_DEICTIC, low)))


def _person(text: str, names: dict[str, str]) -> str | None:
    words = set(_words(text))
    return next((uid for uid, name in names.items()
                 if {w.lower() for w in name.split()} & words or uid in words), None)


def parse(utterance: str, names: dict[str, str], procedure: str | None = None) -> Intent:
    """`names` maps user id -> display name; `procedure` is a procedure the memory matched."""
    low = utterance.lower().strip()
    signal = interpret(utterance)
    if signal.kind is SignalKind.STOP:
        return Intent(IntentKind.STOP)
    if re.search(_LESS, low):
        return Intent(IntentKind.LESS_AUTONOMY)
    if re.search(_MORE, low):
        return Intent(IntentKind.MORE_AUTONOMY)
    if re.search(_TEACH, low):
        return Intent(IntentKind.TEACH)
    if m := re.search(_IDENTIFY, low):
        who = _person(low[m.start():], names)
        if who is not None:
            return Intent(IntentKind.IDENTIFY, person=who)
    if procedure is not None:
        return Intent(IntentKind.RUN_PROCEDURE, procedure=procedure)
    if re.search(_BRING, low):
        ref = object_ref(utterance)
        recipient = None
        to = re.search(r"\b(to|a|alla|al|per)\s+(?:la |il )?(\w+)", low)
        if to:
            recipient = _person(to.group(2), names)
        if recipient is None and re.search(_ME, low):
            recipient = None  # the speaker
        return Intent(IntentKind.BRING, obj=ref, recipient=recipient)
    if signal.kind is SignalKind.APPROVE:
        return Intent(IntentKind.YES)
    if signal.kind is SignalKind.REJECT:
        return Intent(IntentKind.NO)
    ref = object_ref(utterance)
    if ref is not None and re.search(_POLITE, low):  # "My cup, please"
        return Intent(IntentKind.BRING, obj=ref)
    if ref is not None:  # "the red one" as an answer to a question
        return Intent(IntentKind.UNKNOWN, obj=ref)
    return Intent(IntentKind.UNKNOWN)
