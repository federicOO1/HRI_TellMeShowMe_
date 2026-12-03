"""A coaching session: a person teaches the robot a routine, one executed step at a time.

    "Let me teach you Nonna's tea" / "Ti insegno il tè della nonna"
        -> name "nonna_tea", owner Nonna, author the speaker,
           recalled by "the usual tea" / "il solito tè"

Steps are recorded only after the robot has executed them successfully, so a stored
routine is always one the robot has actually performed once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from hrai_social.coaching.instructions import Instruction, InstrKind
from hrai_social.memory import Memory, Procedure, Step
from hrai_social.models import Action, ActionType, User, WorldState
from hrai_social.reasoning.resolver import resolve

_TEACH_PHRASE = (r"(?:teach you(?: how to make| how to do| to make| to do)?|ti insegno(?: a fare| come si fa)?|"
                 r"ti mostro come si fa|ti mostro come)\s+(.+)")
_STOPWORDS = {"the", "a", "an", "how", "to", "make", "do", "prepare", "my", "il", "la", "lo",
              "i", "le", "gli", "della", "del", "dello", "dei", "di", "come", "si", "fa", "fare",
              "preparare", "mio", "mia", "per"}
# Italian words -> English, so that a routine taught in either language gets the same name.
_TRANSLATE = {"tè": "tea", "te": "tea", "merenda": "snack", "colazione": "breakfast",
              "pranzo": "lunch", "cena": "dinner"}
_BACK = {v: k for k, v in _TRANSLATE.items() if k != "te"}


@dataclass
class CoachingSession:
    name: str
    owner: str
    author: str
    aliases: list[str]
    replacing: bool = False
    steps: list[Step] = field(default_factory=list)
    last: Instruction | None = None

    def holding(self) -> str | None:
        """What the robot holds at the end of the steps recorded so far."""
        held = None
        for s in self.steps:
            if s.type is ActionType.PICK:
                held = s.obj
            elif s.type in (ActionType.PLACE, ActionType.HANDOVER):
                held = None
        return held


def routine_name(utterance: str, author: User, users: dict[str, User]) -> tuple[str, str, list[str]]:
    """(name, owner, aliases) from "let me teach you Nonna's tea"."""
    m = re.search(_TEACH_PHRASE, utterance.lower())
    phrase = m.group(1).strip(" .!?") if m else ""
    words = [w.replace("'s", "") for w in re.findall(r"[a-zàèéìòù']+", phrase)]
    owner = author.user_id
    rest: list[str] = []
    for w in words:
        uid = next((u for u, user in users.items()
                    if w == u or w in {n.lower() for n in user.name.split()}), None)
        if uid is not None:
            owner = uid
        elif w not in _STOPWORDS:
            rest.append(_TRANSLATE.get(w, w))
    if not rest:
        rest = ["routine"]
    names = {n.lower() for u in users.values() for n in u.name.split()} | set(users)
    phrase = " ".join(w.capitalize() if w.replace("'s", "") in names else w for w in phrase.split())
    name = "_".join([owner] + rest)
    activity = " ".join(rest)
    aliases = [phrase] if phrase else []
    aliases += [activity, f"the usual {activity}"]
    italian = " ".join(_BACK.get(w, w) for w in rest)
    if italian != activity:
        aliases += [italian, f"il solito {italian}"]
    return name, owner, aliases


def to_actions(instr: Instruction, session: CoachingSession, world: WorldState, memory: Memory,
               author: User) -> list[Action] | str:
    """Actions for one instruction, or a sentence explaining why it can't be done."""
    if instr.kind is InstrKind.AGAIN:
        last = session.last
        if last is None or last.kind not in (InstrKind.PUT, InstrKind.PICK, InstrKind.BRING):
            return "Sorry, what should I do with it?"
        instr = Instruction(last.kind, obj=instr.obj, target_obj=last.target_obj,
                            target_place=last.target_place, recipient=last.recipient, text=instr.text)

    # Objects are resolved from the point of view of the routine's owner: while Luca
    # teaches Nonna's tea, "the mug" is Nonna's mug.
    context = memory.profiles.get(session.owner) or author

    def obj_of(ref) -> str | None:
        if ref is None:
            return world.holding
        return resolve(ref, context, world, memory).obj

    if instr.kind is InstrKind.GO:
        return [Action(ActionType.NAVIGATE, author.user_id, target=instr.target_place)]

    obj = obj_of(instr.obj)
    if obj is None:
        if instr.obj is None:
            return "What should I take?"
        options = resolve(instr.obj, context, world, memory).candidates
        if len(options) > 1:
            labels = " or the ".join(o.replace("_", " ") for o in options)
            return f"Which one: the {labels}? Tell me again with the colour."
        return "I can't see that here."
    # Teaching someone else's routine means acting on their behalf: the owner is the
    # beneficiary of every step (personal-object norm), while safety norms still apply
    # to the person who is teaching.
    for_whom = session.owner if session.owner != author.user_id else None
    actions: list[Action] = []
    if instr.kind in (InstrKind.PUT, InstrKind.PICK, InstrKind.BRING) and world.holding != obj:
        if world.holding is not None:
            held = world.holding.replace("_", " ")
            return f"I'm holding the {held}. Tell me where to put it first."
        actions.append(Action(ActionType.PICK, author.user_id, obj=obj, recipient=for_whom))
    if instr.kind is InstrKind.PUT:
        target = obj_of(instr.target_obj) if instr.target_obj else instr.target_place
        if target is None or target == obj:
            return "Where should I put it?"
        actions.append(Action(ActionType.PLACE, author.user_id, obj=obj, target=target,
                              recipient=for_whom))
    elif instr.kind is InstrKind.BRING:
        actions.append(Action(ActionType.HANDOVER, author.user_id, obj=obj, recipient=instr.recipient))
    return actions


def as_steps(actions: list[Action]) -> list[Step]:
    return [Step(a.type, obj=a.obj, target=a.target, recipient=a.recipient) for a in actions]


def record(session: CoachingSession, actions: list[Action]) -> list[Step]:
    """Add the steps of an instruction the robot has just carried out; returns them.

    An instruction can use an object the robot was already holding: picked up in a step
    that failed afterwards (the tray picked up, then no room on the table) or before the
    lesson. A routine is recalled with empty hands, so its pick goes in front.
    """
    steps = as_steps(actions)
    use = next((s for s in steps if s.type is not ActionType.NAVIGATE), None)
    if (use is not None and use.type in (ActionType.PLACE, ActionType.HANDOVER)
            and use.obj != session.holding()):
        for_whom = session.owner if session.owner != session.author else None
        steps.insert(steps.index(use), Step(ActionType.PICK, obj=use.obj, recipient=for_whom))
    session.steps.extend(steps)
    return steps


def summary(steps: list[Step], users: dict[str, User]) -> str:
    """Human-readable list: pick+place -> "put X on Y", pick+handover -> "bring X to P"."""
    parts: list[str] = []
    i = 0
    label = lambda s: s.replace("_", " ") if s else ""  # noqa: E731
    while i < len(steps):
        s = steps[i]
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        if s.type is ActionType.PICK and nxt is not None and nxt.obj == s.obj:
            if nxt.type is ActionType.PLACE:
                parts.append(f"put the {label(s.obj)} on the {label(nxt.target)}")
                i += 2
                continue
            if nxt.type is ActionType.HANDOVER:
                who = users[nxt.recipient].name if nxt.recipient in users else nxt.recipient
                parts.append(f"bring the {label(s.obj)} to {who}")
                i += 2
                continue
        if s.type is ActionType.PICK:
            parts.append(f"pick up the {label(s.obj)}")
        elif s.type is ActionType.PLACE:
            parts.append(f"put the {label(s.obj)} on the {label(s.target)}")
        elif s.type is ActionType.HANDOVER:
            who = users[s.recipient].name if s.recipient in users else s.recipient
            parts.append(f"give the {label(s.obj)} to {who}")
        elif s.type is ActionType.NAVIGATE:
            parts.append(f"go to the {label(s.target)}")
        i += 1
    return "; ".join(parts)


def display_name(proc_or_session) -> str:
    """How the robot calls a routine: the phrase it was taught with ("Nonna's tea")."""
    aliases = proc_or_session.aliases
    return aliases[0] if aliases else proc_or_session.name.replace("_", " ")


def recall_phrase(proc_or_session) -> str:
    return next((a for a in proc_or_session.aliases if a.startswith("the usual")),
                display_name(proc_or_session))


def to_procedure(session: CoachingSession) -> Procedure:
    return Procedure(session.name, owner=session.owner, author=session.author,
                     steps=list(session.steps), aliases=session.aliases)
