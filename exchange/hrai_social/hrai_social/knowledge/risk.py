from __future__ import annotations

from hrai_social.knowledge.objects import risky_properties
from hrai_social.models import MANIPULATION_ACTIONS, Action, WorldState


def risk_reasons(action: Action, world: WorldState) -> list[str]:
    if action.type not in MANIPULATION_ACTIONS or action.obj is None:
        return []
    obj = world.obj(action.obj)
    reasons = [f"the {obj.label} is {prop}" for prop in sorted(risky_properties(obj))]
    involved = {action.requested_by, action.recipient}
    if obj.owner is not None and obj.owner not in involved:
        reasons.append(f"the {obj.label} belongs to {obj.owner}")
    bystanders = sorted(p for p in world.people_at(world.place_of(action.obj))
                        if p not in involved)
    if bystanders:
        verb = "is" if len(bystanders) == 1 else "are"
        reasons.append(f"{', '.join(bystanders)} {verb} close by")
    return reasons


def is_risky(action: Action, world: WorldState) -> bool:
    return bool(risk_reasons(action, world))
