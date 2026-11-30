from __future__ import annotations

from collections.abc import Iterable, Mapping

from hrai_social.knowledge.norms import DEFAULT_NORMS, SEVERITY, Decision, Norm, Verdict
from hrai_social.models import Action, User, WorldState


class RuleLayer:
    def __init__(self, users: Mapping[str, User], norms: Iterable[Norm] = DEFAULT_NORMS):
        self.users = users
        self.norms = tuple(norms)

    def check(self, action: Action, world: WorldState, requester: User | None = None) -> Verdict:
        """Evaluate every norm; the most restrictive decision wins.

        `requester` overrides the lookup of `action.requested_by`. It is used when the
        speaker is uncertain and the perception layer provides a conservative profile
        that merges every plausible speaker (see perception.speaker_id).
        """
        requester = requester or self.users.get(action.requested_by)
        if requester is None:
            return Verdict(Decision.DENY, (f"unknown user '{action.requested_by}'",), ("unknown_user",))
        verdicts = [v for n in self.norms if (v := n.evaluate(action, requester, self.users, world))]
        if not verdicts:
            return Verdict(Decision.ALLOW)
        worst = max(verdicts, key=lambda v: SEVERITY[v.decision]).decision
        top = [v for v in verdicts if v.decision is worst]
        return Verdict(
            worst,
            tuple(r for v in top for r in v.reasons),
            tuple(n for v in top for n in v.norms),
        )
