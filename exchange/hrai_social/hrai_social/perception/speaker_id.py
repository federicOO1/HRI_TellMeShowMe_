"""Who is speaking? Fusion of several cues into one estimate with a confidence.

Each source gives a score in [0, 1] for every enrolled person:
- voice:    similarity between the utterance and each person's enrolled voice
            (speaker embedding in a real system; the tablet's speaker field in simulation);
- face:     who the head camera sees after `look_at` toward the sound (Gazebo ground truth
            of the person model in the camera cone, in simulation);
- location: who is at the place the voice comes from (people positions in the world model).

When the estimate is uncertain, the robot does not guess: the rule layer receives a
conservative profile that merges every plausible speaker, so if the speaker might be a
child the child's restrictions apply.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from hrai_social.models import User, Verbosity, WorldState

DEFAULT_WEIGHTS = {"voice": 0.5, "face": 0.3, "location": 0.2}


@dataclass(frozen=True)
class Evidence:
    source: str
    scores: Mapping[str, float]


@dataclass(frozen=True)
class SpeakerEstimate:
    user_id: str | None
    confidence: float
    plausible: tuple[str, ...]
    scores: Mapping[str, float] = field(default_factory=dict)

    @property
    def identified(self) -> bool:
        return self.user_id is not None


def location_evidence(world: WorldState, place: str) -> Evidence:
    present = set(world.people_at(place))
    return Evidence("location", {p: 1.0 if p in present else 0.0 for p in world.people})


class SpeakerIdentifier:
    def __init__(
        self,
        users: Mapping[str, User],
        weights: Mapping[str, float] = DEFAULT_WEIGHTS,
        accept: float = 0.75,
        margin: float = 0.2,
        plausible: float = 0.25,
    ):
        self.users = users
        self.weights = dict(weights)
        self.accept = accept
        self.margin = margin
        self.plausible = plausible

    def identify(self, evidence: Iterable[Evidence]) -> SpeakerEstimate:
        evidence = [e for e in evidence if self.weights.get(e.source, 0) > 0]
        total = sum(self.weights[e.source] for e in evidence)
        if total == 0:
            return SpeakerEstimate(None, 0.0, ())
        fused = {
            uid: sum(self.weights[e.source] * e.scores.get(uid, 0.0) for e in evidence) / total
            for uid in self.users
        }
        ranked = sorted(fused, key=fused.get, reverse=True)
        best = ranked[0]
        second = fused[ranked[1]] if len(ranked) > 1 else 0.0
        plausible = tuple(u for u in ranked if fused[u] >= self.plausible)
        if fused[best] >= self.accept and fused[best] - second >= self.margin:
            return SpeakerEstimate(best, fused[best], plausible, fused)
        return SpeakerEstimate(None, fused[best], plausible, fused)


def conservative_profile(estimate: SpeakerEstimate, users: Mapping[str, User]) -> User | None:
    """Profile the rule layer should use for this speaker; None means unknown person."""
    if estimate.identified:
        return users[estimate.user_id]
    candidates = [users[u] for u in estimate.plausible if u in users]
    if not candidates:
        return None
    if len(candidates) == 1:
        only = candidates[0]
        # Plausible but not confirmed: same restrictions, but no personal privileges.
        return User(
            user_id=f"uncertain:{only.user_id}",
            name=f"someone who might be {only.name}",
            age=only.age,
            trust=only.trust,
            verbosity=Verbosity.HIGH,
            forbidden_properties=set(only.forbidden_properties),
            protected_routine_owners=set(only.protected_routine_owners),
        )
    return User(
        user_id="uncertain:" + "|".join(u.user_id for u in candidates),
        name="someone I could not identify",
        age=min(u.age for u in candidates),
        trust=min(u.trust for u in candidates),
        verbosity=Verbosity.HIGH,
        forbidden_properties=set().union(*(u.forbidden_properties for u in candidates)),
        protected_routine_owners=set().union(*(u.protected_routine_owners for u in candidates)),
    )
