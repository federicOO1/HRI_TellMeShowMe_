"""Alternatives: what to offer when a person's restriction forbids a request.

This is the robot's side of a negotiation (guidelines, slide 6: "the robot can access its
database and see what are similar dishes that are chosen by similar families").

General part (any home):
- objects are grouped by the need they meet, a property such as "snack";
- a substitute meets the same need as the refused object, is in the flat (not in someone's
  hands) or is a known procedure of the person it is for, and the rule layer ALLOWS it for
  the people involved (a CONFIRM, e.g. tea before 16:00, is not offered).

Task-specific part (`scenario.build_alternatives`): how each substitute is named, which
procedures meet which need, a short fact about each food for children, and what similar
people choose (a small seeded table of other households with the same restriction).

Ranking, strongest evidence first (proposal §4.3):
1. the history of the person it is for ("you had them on the 26th of November");
2. the share of people with the same restriction who choose it ("6 in 10 people who avoid
   sugar");
3. what was declined before goes last; what was declined in this conversation is excluded
   by the caller, so the robot never repeats an offer that was just turned down.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from hrai_social.knowledge.norms import Decision
from hrai_social.knowledge.objects import properties_of
from hrai_social.knowledge.rule_layer import RuleLayer
from hrai_social.models import Action, ActionType, Outcome, User, WorldState

if TYPE_CHECKING:
    from hrai_social.memory import Memory

NEED_PROPERTIES = frozenset({"snack"})
DECLINED = "declined:"   # feedback of an episode in which an offer was turned down


@dataclass(frozen=True)
class SimilarPeople:
    """What people with the same restriction choose instead (seeded, not learned)."""
    restriction: str               # the forbidden property they share, e.g. "sugary"
    description: str               # "people who avoid sugar"
    choices: Mapping[str, float]   # substitute -> share of them who choose it


@dataclass(frozen=True)
class Offer:
    item: str                      # object or procedure name
    phrase: str                    # how the robot names it: "the almonds"
    procedure: bool
    source: str                    # "history" | "similar_people" | "knowledge"
    last: datetime | None = None   # history: when the person last had it
    times: int = 0                 # history: how many times
    share: float | None = None     # similar people: share who choose it
    similar: str | None = None     # similar people: "people who avoid sugar"
    fact: str | None = None        # a short fact about it, for children
    declined_before: int = 0


@dataclass(frozen=True)
class Restriction:
    person: User                   # whose restriction forbids the object
    properties: frozenset[str]     # which forbidden properties the object has


@dataclass
class Alternatives:
    phrases: dict[str, str] = field(default_factory=dict)          # item -> spoken name
    procedure_needs: dict[str, str] = field(default_factory=dict)  # procedure -> need it meets
    facts: dict[str, str] = field(default_factory=dict)            # item -> fact for children
    similar: tuple[SimilarPeople, ...] = ()

    def phrase(self, item: str) -> str:
        return self.phrases.get(item, f"the {item.replace('_', ' ')}")

    @staticmethod
    def needs(world: WorldState, obj: str) -> set[str]:
        return properties_of(world.obj(obj)) & NEED_PROPERTIES

    @staticmethod
    def restriction(world: WorldState, obj: str, people: Iterable[User]) -> Restriction | None:
        """The first person (requester, then recipient) whose own restriction forbids `obj`."""
        props = properties_of(world.obj(obj))
        for person in people:
            hit = props & person.forbidden_properties
            if hit:
                return Restriction(person, frozenset(hit))
        return None

    def offers(self, obj: str, requester: User, recipient: User, world: WorldState,
               memory: Memory, rules: RuleLayer, exclude: Iterable[str] = (),
               limit: int = 2) -> list[Offer]:
        """Up to `limit` allowed substitutes for `obj`, best evidence first."""
        needs = self.needs(world, obj)
        restriction = self.restriction(world, obj, (requester, recipient))
        if not needs or restriction is None:
            return []
        person = recipient.user_id       # evidence and declines: whoever would get it
        skip = set(exclude) | {obj}
        episodes = memory.episodes.recent(None, limit=1000)
        offers = []
        for item, procedure in self._candidates(needs, world, memory, skip):
            action = (Action(ActionType.RUN_PROCEDURE, requester.user_id, target=item)
                      if procedure else
                      Action(ActionType.HANDOVER, requester.user_id, obj=item,
                             recipient=recipient.user_id))
            if rules.check(action, world, requester).decision is not Decision.ALLOW:
                continue
            if procedure and memory.procedures.get(item).owner != person:
                continue
            had = [e.timestamp for e in episodes
                   if e.outcome is Outcome.SUCCESS and _received(e, item, person)]
            declined = sum(1 for e in episodes
                           if e.feedback == DECLINED + item and _for(e, person))
            share, similar = self._share(item, restriction)
            source = "history" if had else "similar_people" if share else "knowledge"
            offers.append(Offer(item, self.phrase(item), procedure, source,
                                last=max(had) if had else None, times=len(had),
                                share=share, similar=similar, fact=self.facts.get(item),
                                declined_before=declined))
        offers.sort(key=lambda o: (o.declined_before > 0, not o.times, -o.times,
                                   -(o.share or 0.0), o.item))
        return offers[:limit]

    def _candidates(self, needs: set[str], world: WorldState, memory: Memory,
                    skip: set[str]) -> list[tuple[str, bool]]:
        found = [(o.name, False) for o in world.objects.values()
                 if o.name not in skip and properties_of(o) & needs
                 and o.location not in world.people]
        found += [(name, True) for name, need in self.procedure_needs.items()
                  if need in needs and name not in skip and memory.procedures.get(name)]
        return found

    def _share(self, item: str, restriction: Restriction) -> tuple[float | None, str | None]:
        best: tuple[float | None, str | None] = (None, None)
        for group in self.similar:
            share = group.choices.get(item)
            if group.restriction in restriction.properties and share is not None:
                if best[0] is None or share > best[0]:
                    best = (share, group.description)
        return best


def _for(episode, person: str) -> bool:
    action = episode.action
    if action is not None and action.recipient is not None:
        return action.recipient == person
    return episode.user_id == person


def _received(episode, item: str, person: str) -> bool:
    action = episode.action
    if action is None or not _for(episode, person):
        return False
    if action.type is ActionType.RUN_PROCEDURE:
        return action.target == item
    return action.type is ActionType.HANDOVER and action.obj == item
