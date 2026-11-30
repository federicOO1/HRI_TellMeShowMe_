from __future__ import annotations

from hrai_social.models import GraspType, User, WorldObject

RISKY_PROPERTIES = frozenset({"sharp", "hot", "fragile"})

DEFAULT_GRASP_FOR_PROPERTY = {
    "hot": GraspType.HANDLE,
    "sharp": GraspType.TOP,
}


def preferred_grasp(obj: WorldObject, user: User | None = None) -> GraspType:
    candidates: list[str] = []
    if user is not None:
        keys = [f"grasp.{obj.name}", f"grasp.{obj.category}"]
        keys += [f"grasp.{prop}" for prop in sorted(obj.properties)]
        candidates += [user.preferences[k] for k in keys if k in user.preferences]
    candidates += [DEFAULT_GRASP_FOR_PROPERTY[p].value for p in sorted(obj.properties)
                   if p in DEFAULT_GRASP_FOR_PROPERTY]
    for value in candidates:
        grasp = GraspType(value)
        if grasp in obj.grasps:
            return grasp
    return obj.grasps[0]


def risky_properties(obj: WorldObject) -> set[str]:
    return obj.properties & RISKY_PROPERTIES
