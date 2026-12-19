"""Template-based understanding of requests.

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
    corrected: str | None = None  # "jug -> mug": a word read as the nearest object word (a guess)


@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    obj: ObjectRef | None = None
    recipient: str | None = None   # user id, or None = the speaker
    person: str | None = None      # IDENTIFY
    procedure: str | None = None   # RUN_PROCEDURE


CATEGORY_WORDS = {
    "mug": ("mug", "cup"),
    "teapot": ("teapot",),
    "bowl": ("bowl", "almonds", "almond"),
    "knife": ("knife",),
    "tray": ("tray",),
    "medicine": ("pills", "pill", "medicine", "medicines"),
    "jar": ("cookies", "cookie"),
}
COLOR_WORDS = {"blue": ("blue",), "red": ("red",)}
# More words for the same kinds of object, for the templates only. CATEGORY_WORDS is also the
# vocabulary of the LLM's prompt (reasoning/llm.py): changing it would change the prompt, and the
# recorded LLM answers would no longer be replayed.
SYNONYMS = {
    "mug": ("mugs", "cups", "teacup", "teacups"),
    "teapot": ("pot", "teapots", "kettle"),
    "bowl": ("bowls", "nuts"),
    "knife": ("knives",),
    "tray": ("trays",),
    "medicine": ("pillbox", "tablets", "meds"),
    "jar": ("jar", "biscuit", "biscuits"),
}
VOCABULARY = {c: CATEGORY_WORDS[c] + SYNONYMS.get(c, ()) for c in CATEGORY_WORDS}

# A word after one of these is the object's name, if any word is: "bring me the knif".
_HEAD = r"\b(?:the|my|a|an|some|that|this|your|his|her|their|our)\s+([a-z']+)"
# Never read as a misspelt object word.
_NOT_OBJECTS = frozenset({"one", "ones", "other", "others", "it", "them", "same", "rest", "please",
                          "now", "here", "there", "too", "again", "mum", "mom", "dad", "son", "kid"})
# A short line with one of these is a question or a refusal, not a request ("where is my mug?").
_NOT_A_REQUEST = frozenset({"where", "where's", "what", "what's", "which", "who", "who's", "why",
                            "how", "is", "are", "do", "does", "did", "not", "no", "don't", "isn't",
                            "can't", "never", "nope"})

_BRING = r"\b(bring|give|pass|hand|fetch|get|take)\b"
_POSSESSIVE = r"\b(my|mine)\b"
_POLITE = r"\bplease\b"
_DEICTIC = r"\b(that|this)\b"
_MORE = r"(you can (just )?do it|don'?t ask|no need to ask)"
_LESS = r"(always ask|ask me first)"
_TEACH = r"\b(let me teach|i'?ll teach|i will teach|teach you)\b"
_IDENTIFY = r"\b(it'?s me|i am|i'm|this is)\b[ ,]*(\w+)?"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def _one_edit(a: str, b: str) -> bool:
    """a and b differ by one letter: changed, added, dropped, or two neighbours swapped."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = sorted((a, b), key=len)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


def _guess(text: str) -> tuple[str, str, str] | None:
    """(word said, object word meant, category) for a misspelt or misheard object name.

    Only the word after "the", "my", ... or the last word is tried, and only a word one letter away
    from the words of exactly one kind of object: "jug" -> mug, "knif" -> knife.
    """
    low = text.lower()
    words = _words(low)
    heads = [m.group(1) for m in re.finditer(_HEAD, low)] + words[-1:]
    for said in heads:
        if len(said) < 3 or said in _NOT_OBJECTS:
            continue
        near = sorted((w, c) for c, ws in VOCABULARY.items() for w in ws
                      if len(w) >= 3 and _one_edit(said, w))
        if near and len({c for _, c in near}) == 1:
            return said, near[0][0], near[0][1]
    return None


def object_ref(text: str) -> ObjectRef | None:
    words = set(_words(text))
    category = next((c for c, ws in VOCABULARY.items() if words & set(ws)), None)
    color = next((c for c, ws in COLOR_WORDS.items() if words & set(ws)), None)
    corrected = None
    if category is None and (guess := _guess(text)) is not None:
        said, meant, category = guess
        corrected = f"{said} -> {meant}"
    if category is None and color is None:
        return None
    low = text.lower()
    return ObjectRef(text, category, color, bool(re.search(_POSSESSIVE, low)),
                     bool(re.search(_DEICTIC, low)), corrected)


def is_bare(text: str) -> bool:
    """A short line that is only an object ("my mug", "the tea cup", "the red one, please"),
    not a question about it ("where is my mug?")."""
    words = _words(text)
    return (0 < len(words) <= 4 and "?" not in text and not _NOT_A_REQUEST & set(words)
            and object_ref(text) is not None)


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
        to = re.search(r"\bto\s+(\w+)", low)
        recipient = _person(to.group(1), names) if to else None   # None: the speaker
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
