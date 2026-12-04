"""LLM fallback parser: a local LLM (Ollama) reads what the templates do not understand.

In the taxonomy of Iocchi's talk this is the narrowest role, the *parser*: a sentence in,
a data structure out. The templates run first. Only when they return UNKNOWN does the
sentence go to the LLM, with the names it may use (people, kinds of object, colours,
routines). It must answer with JSON that fits a schema built from those names, and the
answer becomes the same `Intent` the templates produce. The rule layer, the gating and the
preview then treat it like any other request: the LLM never chooses or runs an action.

The model runs on this machine (Ollama), so nothing the family says leaves the house, and
no API key is needed. Answers are recorded in a JSON file and replayed, so the video, the
tests and the validation run without Ollama and give the same result every time.

Modes (`HRAI_LLM`, or the tablet's --llm):
- off:    templates only (the default);
- replay: answers from the recording only; a sentence never recorded stays UNKNOWN;
- live:   the recording first, then Ollama, and every new answer is recorded.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from hrai_social.reasoning.intents import CATEGORY_WORDS, COLOR_WORDS, Intent, IntentKind, ObjectRef

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_CACHE = Path(__file__).with_name("llm_cache.json")
NONE = "none"

# What the LLM may answer. TEACH and IDENTIFY stay with the templates: they start a lesson
# or change who the robot thinks is speaking, so they need the exact words.
KINDS = {
    "bring": IntentKind.BRING,
    "run_routine": IntentKind.RUN_PROCEDURE,
    "more_autonomy": IntentKind.MORE_AUTONOMY,
    "less_autonomy": IntentKind.LESS_AUTONOMY,
    "yes": IntentKind.YES,
    "no": IntentKind.NO,
    "stop": IntentKind.STOP,
    "unknown": IntentKind.UNKNOWN,
}


@dataclass(frozen=True)
class Context:
    """The names the LLM may use, from what the robot knows right now."""
    people: dict[str, str]                 # user id -> name
    objects: dict[str, list[str]]          # category -> how its objects are called
    colors: tuple[str, ...]
    routines: dict[str, list[str]]         # routine name -> its aliases

    def key(self) -> str:
        """Changes whenever the prompt or the schema does, so an old recording is never replayed."""
        data = system_prompt(self) + json.dumps(schema(self), sort_keys=True)
        return hashlib.sha1(data.encode()).hexdigest()[:10]


def context(names: dict[str, str], world, procedures) -> Context:
    """The context for this household: its people, the objects in the world, the known routines."""
    cats = sorted({o.category for o in world.objects.values()})
    objects = {c: sorted({o.label for o in world.objects.values() if o.category == c}
                         | set(CATEGORY_WORDS.get(c, ()))) for c in cats}
    routines = {p.name: list(p.aliases) for p in sorted(procedures, key=lambda p: p.name)}
    return Context(dict(names), objects, tuple(COLOR_WORDS), routines)


def schema(ctx: Context) -> dict:
    def enum(values) -> dict:
        return {"type": "string", "enum": [*values, NONE]}
    return {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(KINDS)},
            "object": enum(ctx.objects),
            "color": enum(ctx.colors),
            "my": {"type": "boolean"},
            "that": {"type": "boolean"},
            "for_person": enum(ctx.people),
            "routine": enum(ctx.routines),
        },
        "required": ["kind", "object", "color", "my", "that", "for_person", "routine"],
    }


def system_prompt(ctx: Context) -> str:
    people = ", ".join(f"{uid} ({name})" for uid, name in ctx.people.items())
    objects = "; ".join(f"{cat}: {', '.join(names)}" for cat, names in ctx.objects.items())
    routines = ("; ".join(f"{name}: {', '.join(al) or name}" for name, al in ctx.routines.items())
                or "none yet")
    return f"""You are the language parser of a home robot (TIAGo) that fetches objects for a family.
Read what a person says (English or Italian) and fill in the JSON fields. Do not answer the person.

Fields:
- kind: "bring" (get, fetch, hand, pass, take, carry, or ask for an object, also indirectly:
  "I'd like...", "can I have...", "vorrei..."); "run_routine" (do one of the known routines);
  "more_autonomy" (the robot may act without asking); "less_autonomy" (the robot must always ask
  first); "yes" (agree, approve, go ahead); "no" (refuse, decline, not now); "stop" (stop or wait
  right now); "unknown" (anything else, including questions and chit-chat).
- object: the kind of object meant, from this list, or "none": {objects}.
- color: the colour said, from: {', '.join(ctx.colors)}, or "none".
- my: true if the person says "my"/"mio"/"mia" about the object.
- that: true if the person says "that"/"this"/"quella"/"questa" about the object without naming
  which one.
- for_person: who the object is for, when it is someone other than the speaker, from: {people};
  otherwise "none".
- routine: for "run_routine", which routine, from: {routines}; otherwise "none".

Examples:
"could you fetch me the blue one?" -> kind bring, object none, color blue
"mi passeresti la mia tazza?" -> kind bring, object mug, my true
"take the pills over to Nonna" -> kind bring, object medicine, for_person nonna
"I'd love a biscuit" -> kind bring, object jar
"yeah sure, go on" -> kind yes
"no grazie, lascia stare" -> kind no
"hang on!" -> kind stop
"from now on just do it, you don't need to ask me" -> kind more_autonomy
"I'd like you to ask me every time" -> kind less_autonomy
"what's the weather like?" -> kind unknown
Fields that do not apply are "none" or false."""


def to_intent(answer: dict, utterance: str, ctx: Context) -> Intent | None:
    """The answer as an Intent, or None if it does not fit the schema (a syntactic error)."""
    try:
        kind = KINDS[answer["kind"]]
        obj, color = answer["object"], answer["color"]
        person, routine = answer["for_person"], answer["routine"]
        my, that = answer["my"], answer["that"]
    except (KeyError, TypeError):
        return None
    if (obj not in (*ctx.objects, NONE) or color not in (*ctx.colors, NONE)
            or person not in (*ctx.people, NONE) or routine not in (*ctx.routines, NONE)
            or not isinstance(my, bool) or not isinstance(that, bool)):
        return None
    if kind is IntentKind.RUN_PROCEDURE:
        return Intent(kind, procedure=routine) if routine != NONE else Intent(IntentKind.UNKNOWN)
    ref = None
    if obj != NONE or color != NONE:
        ref = ObjectRef(utterance, None if obj == NONE else obj, None if color == NONE else color,
                        my, that)
    if kind is IntentKind.BRING:
        return Intent(kind, obj=ref, recipient=None if person == NONE else person)
    if kind is IntentKind.UNKNOWN:
        return Intent(kind, obj=ref)
    return Intent(kind)


@dataclass
class Parsed:
    intent: Intent | None      # None: no usable answer
    source: str                # "recording" | "ollama" | "not recorded" | "error"
    ms: float = 0.0
    answer: dict | None = None
    error: str | None = None


class Recording:
    """LLM answers keyed by model, context and sentence, in a JSON file."""

    def __init__(self, path: str | Path = DEFAULT_CACHE):
        self.path = Path(path)
        self.data: dict[str, dict] = (json.loads(self.path.read_text(encoding="utf-8"))
                                      if self.path.exists() else {})

    @staticmethod
    def key(model: str, ctx: Context, utterance: str) -> str:
        return f"{model}|{ctx.key()}|{' '.join(utterance.lower().split())}"

    def get(self, key: str) -> dict | None:
        return self.data.get(key)

    def put(self, key: str, entry: dict) -> None:
        self.data[key] = entry
        lines = [f" {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, sort_keys=True)}"
                 for k, v in sorted(self.data.items())]
        try:   # one answer per line, so a new recording is a readable diff
            self.path.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
        except OSError:
            pass   # e.g. an installed package that is read-only: keep the answer in memory only


@dataclass
class LLMParser:
    mode: str = "replay"                         # replay | live
    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST
    recording: Recording = field(default_factory=Recording)
    timeout: float = 180.0

    def parse(self, utterance: str, ctx: Context) -> Parsed:
        key = Recording.key(self.model, ctx, utterance)
        entry = self.recording.get(key)
        if entry is not None:
            return Parsed(to_intent(entry["answer"], utterance, ctx), "recording", entry.get("ms", 0.0),
                          entry["answer"])
        if self.mode != "live":
            return Parsed(None, "not recorded")
        try:
            answer, ms = self._ask(utterance, ctx)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as err:
            return Parsed(None, "error", error=str(err))
        self.recording.put(key, {"utterance": utterance, "answer": answer, "ms": round(ms),
                                 "model": self.model})
        return Parsed(to_intent(answer, utterance, ctx), "ollama", ms, answer)

    def warm(self, ctx: Context) -> None:
        """Load the model before timing anything (the first answer can take a minute)."""
        try:
            self._ask("hello", ctx)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            pass

    def _ask(self, utterance: str, ctx: Context) -> tuple[dict, float]:
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": "30m",
                "format": schema(ctx), "options": {"temperature": 0, "seed": 0},
                "messages": [{"role": "system", "content": system_prompt(ctx)},
                             {"role": "user", "content": utterance}]}
        req = urllib.request.Request(f"{self.host}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        start = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            reply = json.load(resp)
        ms = (time.perf_counter() - start) * 1000
        return json.loads(reply["message"]["content"]), ms


MODES = ("off", "replay", "live")


def make(mode: str | None = None) -> LLMParser | None:
    """The parser for `mode` (default: HRAI_LLM, else off). HRAI_LLM_MODEL, HRAI_LLM_HOST and
    HRAI_LLM_CACHE change the model, the Ollama address and the recording file."""
    mode = (mode or os.environ.get("HRAI_LLM") or "off").lower()
    if mode not in MODES:
        raise ValueError(f"the LLM mode must be one of {', '.join(MODES)}, not {mode!r}")
    if mode == "off":
        return None
    return LLMParser(mode, os.environ.get("HRAI_LLM_MODEL", DEFAULT_MODEL),
                     os.environ.get("HRAI_LLM_HOST", DEFAULT_HOST),
                     Recording(os.environ.get("HRAI_LLM_CACHE", DEFAULT_CACHE)))


def describe(parsed: Parsed) -> str:
    """One line for the inner-state view."""
    head = f"llm parser ({parsed.source}"
    head += f", {parsed.ms:.0f} ms): " if parsed.source in ("recording", "ollama") else "): "
    it = parsed.intent
    if it is None:
        return head + (parsed.error or "no usable answer")
    parts = [it.kind.value]
    if it.obj is not None:
        parts.append(" ".join(x for x in (it.obj.color, it.obj.category or "one") if x))
        parts += [w for w, on in (("my", it.obj.possessive), ("that", it.obj.deictic)) if on]
    if it.recipient:
        parts.append(f"for {it.recipient}")
    if it.procedure:
        parts.append(it.procedure)
    return head + " ".join(parts)
