from __future__ import annotations

from abc import ABC, abstractmethod

from hrai_social.models import ActionResult, GraspType, Plan, WorldState


class PlanningError(Exception):
    pass


class RobotAPI(ABC):
    @property
    @abstractmethod
    def world(self) -> WorldState: ...

    @abstractmethod
    def navigate_to(self, destination: str) -> ActionResult: ...

    @abstractmethod
    def plan_pick(self, obj: str, grasp: GraspType | None = None) -> Plan: ...

    @abstractmethod
    def plan_place(self, obj: str, target: str) -> Plan: ...

    @abstractmethod
    def display_preview(self, plan: Plan) -> None:
        """Show the planned motion to the user (RViz trajectory on the real system)."""

    @abstractmethod
    def execute(self, plan: Plan) -> ActionResult: ...

    @abstractmethod
    def handover(self, person: str) -> ActionResult: ...

    @abstractmethod
    def look_at(self, target: str) -> ActionResult: ...

    @abstractmethod
    def say(self, text: str, to: str | None = None) -> None: ...

    @abstractmethod
    def notify(self, person: str, message: str) -> ActionResult:
        """Reach a person who is not in front of the robot (call, message, go and tell)."""
