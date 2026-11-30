from __future__ import annotations

from hrai_social.models import GraspType, User, WorldObject

RISKY_PROPERTIES = frozenset({"sharp", "hot", "fragile", "medicine"})

DEFAULT_GRASP_FOR_PROPERTY = {
    "hot": GraspType.HANDLE,
    "sharp": GraspType.TOP,
}

# (state, categories it applies to, derived property): inference on top of the
# perceived/declared state, e.g. a filled mug or teapot is hot.
DERIVATION_RULES: tuple[tuple[str, frozenset[str], str], ...] = (
    ("filled", frozenset({"mug", "teapot"}), "hot"),
)


def properties_of(obj: WorldObject) -> set[str]:
    derived = {prop for state, categories, prop in DERIVATION_RULES
               if state in obj.state and obj.category in categories}
    return obj.properties | derived


def preferred_grasp(obj: WorldObject, user: User | None = None) -> GraspType:
    props = sorted(properties_of(obj))
    candidates: list[str] = []
    if user is not None:
        keys = [f"grasp.{obj.name}", f"grasp.{obj.category}"]
        keys += [f"grasp.{prop}" for prop in props]
        candidates += [user.preferences[k] for k in keys if k in user.preferences]
    candidates += [DEFAULT_GRASP_FOR_PROPERTY[p].value for p in props
                   if p in DEFAULT_GRASP_FOR_PROPERTY]
    for value in candidates:
        grasp = GraspType(value)
        if grasp in obj.grasps:
            return grasp
    return obj.grasps[0]


def risky_properties(obj: WorldObject) -> set[str]:
    return properties_of(obj) & RISKY_PROPERTIES


def declare_property(obj: WorldObject, prop: str) -> str:
    """Record a fact a person told the robot ("it's hot") and return what was stored.

    If a derivation rule explains the property from a state (a hot mug is a filled mug),
    the state is stored, so the fact goes away when the state changes; otherwise the
    property itself is stored.
    """
    for state, categories, derived in DERIVATION_RULES:
        if derived == prop and obj.category in categories:
            obj.state.add(state)
            return f"state:{state}"
    obj.properties.add(prop)
    return f"property:{prop}"
