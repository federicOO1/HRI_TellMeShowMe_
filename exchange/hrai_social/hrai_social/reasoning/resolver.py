"""Which object does the person mean? (interaction 1)

Order of evidence:
1. what was said explicitly (category + colour) when it leaves one candidate;
2. "that one" + a pointing gesture ("show me");
3. "my ..." + ownership, then the person's stated preference, then their habit from the
   episodic memory ("the blue one, as usual");
4. otherwise the reference is ambiguous and the robot asks.
"""
from __future__ import annotations

from dataclasses import dataclass

from hrai_social.memory import Memory
from hrai_social.models import User, WorldState
from hrai_social.reasoning.intents import ObjectRef


@dataclass(frozen=True)
class Resolution:
    obj: str | None
    candidates: tuple[str, ...]
    source: str | None = None  # explicit | pointing | ownership | preference | habit

    @property
    def ambiguous(self) -> bool:
        return self.obj is None and len(self.candidates) > 1


def candidates(ref: ObjectRef, world: WorldState) -> list[str]:
    names = [o.name for o in world.objects.values()
             if (ref.category is None or o.category == ref.category)
             and (ref.color is None or o.name.startswith(ref.color + "_"))]
    return sorted(names)


def resolve(ref: ObjectRef, speaker: User | None, world: WorldState, memory: Memory,
            pointing: str | None = None) -> Resolution:
    cands = candidates(ref, world)
    if not cands:
        return Resolution(None, ())
    if pointing in cands and (ref.deictic or len(cands) > 1):
        return Resolution(pointing, tuple(cands), "pointing")
    if len(cands) == 1:
        return Resolution(cands[0], tuple(cands), "explicit")
    if ref.deictic:  # "that cup" without a gesture: only the person knows
        return Resolution(None, tuple(cands))
    if speaker is not None:
        if ref.possessive:
            owned = [c for c in cands if world.obj(c).owner == speaker.user_id]
            if len(owned) == 1:
                return Resolution(owned[0], tuple(cands), "ownership")
        if ref.category is not None:
            preferred = speaker.preferences.get(ref.category)
            if preferred in cands:
                return Resolution(preferred, tuple(cands), "preference")
            usual = memory.episodes.usual_object(speaker.user_id, ref.category, world)
            if usual in cands:
                return Resolution(usual, tuple(cands), "habit")
    return Resolution(None, tuple(cands))


def narrow(answer: ObjectRef | None, options: tuple[str, ...], world: WorldState,
           pointing: str | None = None) -> str | None:
    """Pick one of the options from an answer such as "the red one" or a gesture."""
    if pointing in options:
        return pointing
    if answer is None:
        return None
    left = [o for o in options
            if (answer.color is None or o.startswith(answer.color + "_"))
            and (answer.category is None or world.obj(o).category == answer.category)]
    return left[0] if len(left) == 1 else None
