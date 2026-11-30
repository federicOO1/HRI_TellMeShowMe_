from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import time
from enum import Enum

GRIPPER = "robot_gripper"


class UnknownEntityError(LookupError):
    pass


class GraspType(str, Enum):
    SIDE = "side"
    TOP = "top"
    HANDLE = "handle"


@dataclass
class Place:
    name: str
    room: str
    # Where the robot stands to act on this place: (x, y, yaw) in the map frame.
    # The map is built with the robot spawned at the world origin, so map = world frame.
    pose: tuple[float, float, float] | None = None


@dataclass
class WorldObject:
    name: str
    category: str
    location: str
    owner: str | None = None
    properties: set[str] = field(default_factory=set)
    state: set[str] = field(default_factory=set)
    grasps: tuple[GraspType, ...] = (GraspType.SIDE,)
    is_container: bool = False

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")


@dataclass
class WorldState:
    places: dict[str, Place]
    objects: dict[str, WorldObject]
    people: dict[str, str]
    robot_place: str
    holding: str | None = None
    clock: time = time(10, 0)

    def obj(self, name: str) -> WorldObject:
        try:
            return self.objects[name]
        except KeyError:
            raise UnknownEntityError(f"unknown object '{name}'") from None

    def exists(self, name: str) -> bool:
        return name in self.places or name in self.objects or name in self.people

    def place_of(self, name: str) -> str:
        seen: set[str] = set()
        current = name
        while True:
            if current in self.places:
                return current
            if current == GRIPPER:
                return self.robot_place
            if current in self.people:
                return self.people[current]
            if current in seen or current not in self.objects:
                raise UnknownEntityError(f"cannot locate '{name}'")
            seen.add(current)
            current = self.objects[current].location

    def room_of(self, name: str) -> str:
        return self.places[self.place_of(name)].room

    def objects_in_category(self, category: str) -> list[WorldObject]:
        return [o for o in self.objects.values() if o.category == category]

    def objects_at(self, place: str) -> list[WorldObject]:
        return [o for o in self.objects.values() if self.place_of(o.name) == place]

    def contents_of(self, container: str) -> list[WorldObject]:
        return [o for o in self.objects.values() if o.location == container]

    def people_at(self, place: str) -> list[str]:
        return [person for person, where in self.people.items() if where == place]

    def snapshot(self) -> WorldState:
        return copy.deepcopy(self)
