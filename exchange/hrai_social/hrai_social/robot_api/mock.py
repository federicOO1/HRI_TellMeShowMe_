from __future__ import annotations

import random
from collections.abc import Callable

from hrai_social.models import (
    GRIPPER,
    ActionResult,
    ActionType,
    GraspType,
    Plan,
    UnknownEntityError,
    WorldState,
)
from hrai_social.robot_api.base import PlanningError, RobotAPI

APPROACH = {
    GraspType.SIDE: "from the left side",
    GraspType.TOP: "from above",
    GraspType.HANDLE: "by the handle",
}


class MockRobot(RobotAPI):
    def __init__(self, world: WorldState, fail_rate: float = 0.0, seed: int | None = None):
        self._world = world
        self.fail_rate = fail_rate
        self._rng = random.Random(seed)
        self._forced_failures = 0
        self.gaze: str | tuple[float, float, float] | None = None   # a name, or a point (look_toward)
        self.spoken: list[tuple[str | None, str]] = []
        self.notifications: list[tuple[str, str]] = []
        self.previews: list[Plan] = []
        self.log: list[str] = []
        self.after_action: Callable[[], None] | None = None   # e.g. the scene graph looking again

    @property
    def world(self) -> WorldState:
        return self._world

    def inject_failure(self, count: int = 1) -> None:
        self._forced_failures += count

    def navigate_to(self, destination: str) -> ActionResult:
        place = self._resolve_place(destination)
        self._world.robot_place = place
        self.gaze = None   # after a drive the head looks ahead again (the scene graph's camera)
        self.log.append(f"navigate_to {place}")
        self._acted()
        return ActionResult(True, f"arrived at {place}")

    def plan_pick(self, obj: str, grasp: GraspType | None = None) -> Plan:
        o = self._world.obj(obj)
        if self._world.holding is not None:
            raise PlanningError(f"gripper already holds {self._world.holding}")
        self._require_reachable(obj)
        grasp = grasp or o.grasps[0]
        if grasp not in o.grasps:
            raise PlanningError(f"{o.label} cannot be grasped {APPROACH[grasp]}")
        approach = APPROACH[grasp]
        return Plan(
            kind=ActionType.PICK,
            obj=obj,
            grasp=grasp,
            approach=approach,
            description=f"I'll pick up the {o.label} {approach}.",
        )

    def plan_place(self, obj: str, target: str) -> Plan:
        o = self._world.obj(obj)
        if self._world.holding != obj:
            raise PlanningError(f"not holding {o.label}")
        if target == obj:
            raise PlanningError(f"cannot put the {o.label} on itself")
        if target in self._world.objects:
            if not self._world.obj(target).is_container:
                raise PlanningError(f"cannot put things on the {target}")
        elif target not in self._world.places:
            raise UnknownEntityError(f"unknown target '{target}'")
        self._require_reachable(target)
        label = target.replace("_", " ")
        return Plan(
            kind=ActionType.PLACE,
            obj=obj,
            target=target,
            approach="from above",
            description=f"I'll put the {o.label} on the {label}.",
        )

    def display_preview(self, plan: Plan) -> None:
        self.previews.append(plan)
        self.log.append(f"preview {plan.kind.value} {plan.obj} ({plan.approach})")

    def execute(self, plan: Plan) -> ActionResult:
        if self._should_fail():
            self.log.append(f"execute {plan.kind.value} {plan.obj} FAILED")
            return ActionResult(False, f"failed to {plan.kind.value} the {plan.obj}")
        o = self._world.obj(plan.obj)
        if plan.kind is ActionType.PICK:
            o.location = GRIPPER
            self._world.holding = plan.obj
        elif plan.kind is ActionType.PLACE:
            o.location = plan.target
            self._world.holding = None
        else:
            raise PlanningError(f"cannot execute plan of kind {plan.kind.value}")
        self.log.append(f"execute {plan.kind.value} {plan.obj}")
        self._acted()
        return ActionResult(True, plan.description)

    def handover(self, person: str) -> ActionResult:
        held = self._world.holding
        if held is None:
            raise PlanningError("nothing to hand over")
        if person not in self._world.people:
            raise UnknownEntityError(f"unknown person '{person}'")
        if self._world.people[person] != self._world.robot_place:
            raise PlanningError(f"{person} is not here")
        if self._should_fail():
            self.log.append(f"handover {held} to {person} FAILED")
            return ActionResult(False, f"failed to hand over the {held}")
        self._world.obj(held).location = person
        self._world.holding = None
        self.log.append(f"handover {held} to {person}")
        self._acted()
        return ActionResult(True, f"handed the {held} to {person}")

    def look_at(self, target: str) -> ActionResult:
        if not self._world.exists(target):
            raise UnknownEntityError(f"unknown target '{target}'")
        self.gaze = target
        self.log.append(f"look_at {target}")
        self._acted()
        return ActionResult(True)

    def look_toward(self, point: tuple[float, float, float]) -> ActionResult:
        """Turn the head toward a point (where a sound came from); not part of RobotAPI."""
        self.gaze = tuple(point)
        self.log.append("look_toward " + ",".join(f"{v:.1f}" for v in point))
        self._acted()
        return ActionResult(True)

    def say(self, text: str, to: str | None = None) -> None:
        self.spoken.append((to, text))
        self.log.append(f"say[{to or 'all'}] {text}")

    def notify(self, person: str, message: str) -> ActionResult:
        if person not in self._world.people:
            raise UnknownEntityError(f"unknown person '{person}'")
        self.notifications.append((person, message))
        self.log.append(f"notify[{person}] {message}")
        return ActionResult(True, f"notified {person}")

    def _acted(self) -> None:
        if self.after_action is not None:
            self.after_action()

    def _resolve_place(self, destination: str) -> str:
        if destination in self._world.places:
            return destination
        if destination in self._world.people:
            return self._world.people[destination]
        raise UnknownEntityError(f"unknown destination '{destination}'")

    def _require_reachable(self, name: str) -> None:
        where = self._world.place_of(name)
        if where != self._world.robot_place:
            raise PlanningError(f"{name} is at {where}, robot is at {self._world.robot_place}")

    def _should_fail(self) -> bool:
        if self._forced_failures > 0:
            self._forced_failures -= 1
            return True
        return self._rng.random() < self.fail_rate
