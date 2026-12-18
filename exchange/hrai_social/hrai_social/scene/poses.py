"""Where things are, for the scene graph: a PoseSource gives the head camera and every position.

- MockPoses (here): the mock robot on any laptop. Positions from home.world; an object the robot moved
  is placed from where the world model says it is (on a place, in a container, in the gripper, with a
  person). The robot stands at its place's approach pose; its head looks ahead and a little down after
  a drive, and at the target of `look_at` until the next drive.
- RosPoses (hrai_social/ros/scene.py): Gazebo's poses and the real head, in the simulation.
"""
from __future__ import annotations

import math
from typing import Protocol

from hrai_social.models import GRIPPER, WorldState
from hrai_social.robot_api.mock import MockRobot
from hrai_social.scene.camera import Camera
from hrai_social.scene.world_file import Model, Vec3

PERSON_HEIGHT = 1.0   # m above a person's model position: the point the camera must see
HELD_HEIGHT = 1.0     # m, an object in the gripper or in a person's hand
IN_CONTAINER = 0.05   # m above the container's position
HOME_RADIUS = 1.5     # m, a model this close to a place's model is still where the world file put it
PAN_LIMIT = 1.24      # rad, TIAGo's head_1_joint (simulation/targets.py): the head cannot look behind
BESIDE = 0.6          # m, a person moved to a place stands this far from it, towards its approach pose


def person_spot(world: WorldState, models: dict[str, Model], place: str) -> Vec3:
    """Where a person moved to a place stands (/move): next to it, on the side the robot comes from, not
    on the approach pose where the robot itself stands. The tablet moves the person's model there in Gazebo."""
    if place in models:
        px, py = models[place].position[:2]
    else:
        px, py, _ = world.places[place].pose or (0.0, 0.0, 0.0)
    ax, ay, _ = world.places[place].pose or (px + 1.0, py, 0.0)
    d = math.hypot(ax - px, ay - py)
    ux, uy = ((ax - px) / d, (ay - py) / d) if d > 1e-6 else (1.0, 0.0)
    return (px + BESIDE * ux, py + BESIDE * uy, 0.0)


class PoseSource(Protocol):
    def camera(self) -> Camera: ...

    def positions(self) -> dict[str, Vec3]: ...


class MockPoses:
    def __init__(self, robot: MockRobot, models: dict[str, Model], head_height: float = 1.2,
                 tilt: float = -0.3) -> None:
        self.robot, self.models = robot, models
        self.head_height, self.tilt = head_height, tilt

    @property
    def world(self) -> WorldState:
        return self.robot.world

    def _robot_pose(self) -> tuple[float, float, float]:
        pose = self.world.places[self.world.robot_place].pose or (0.0, 0.0, 0.0)
        return pose

    def _at_home(self, name: str, place: str) -> bool:
        m, p = self.models.get(name), self.models.get(place)
        return m is not None and p is not None and math.dist(m.position[:2], p.position[:2]) <= HOME_RADIUS

    def _place_point(self, place: str) -> Vec3:
        if place in self.models:
            m = self.models[place]
            return (m.position[0], m.position[1], m.top)
        x, y, _ = self.world.places[place].pose or (0.0, 0.0, 0.0)
        return (x, y, 0.0)

    def _person(self, person: str) -> Vec3:
        place = self.world.people[person]
        if self._at_home(person, place):
            return self.models[person].position
        return self._beside(place)

    def _beside(self, place: str) -> Vec3:
        return person_spot(self.world, self.models, place)

    def _object(self, name: str, seen: frozenset[str] = frozenset()) -> Vec3:
        loc = self.world.objects[name].location
        if loc == GRIPPER:
            x, y, _ = self._robot_pose()
            return (x, y, HELD_HEIGHT)
        if loc in self.world.people:
            x, y, _ = self._person(loc)
            return (x, y, HELD_HEIGHT)
        if loc in self.world.objects and loc not in seen:
            x, y, z = self._object(loc, seen | {name})
            return (x, y, z + IN_CONTAINER)
        if loc in self.world.places and self._at_home(name, loc):
            return self.models[name].position
        return self._place_point(loc) if loc in self.world.places else (0.0, 0.0, 0.0)

    def positions(self) -> dict[str, Vec3]:
        x, y, _ = self._robot_pose()
        out: dict[str, Vec3] = {"robot": (x, y, 0.0)}
        out.update({p: self._person(p) for p in self.world.people})
        out.update({o: self._object(o) for o in self.world.objects})
        return out

    def camera(self) -> Camera:
        x, y, yaw = self._robot_pose()
        eye = (x, y, self.head_height)
        target = self.robot.gaze
        if target is None:
            return Camera(eye, yaw, self.tilt)
        if isinstance(target, tuple):          # look_toward a point, as far as the head can turn
            cam = Camera.looking_at(eye, target)
            pan = (cam.yaw - yaw + math.pi) % (2 * math.pi) - math.pi
            return Camera(eye, yaw + max(-PAN_LIMIT, min(PAN_LIMIT, pan)), cam.pitch)
        if target in self.world.people:
            px, py, pz = self._person(target)
            point = (px, py, pz + PERSON_HEIGHT)
        elif target in self.world.objects:
            point = self._object(target)
        else:
            point = self._place_point(target)
        return Camera.looking_at(eye, point)
