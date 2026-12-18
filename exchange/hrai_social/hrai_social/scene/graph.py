"""The scene graph: house → rooms → places → objects and people, with what the robot saw and remembers.

Map nodes (house, rooms, places, the robot) are always known. An object or a person enters the graph
when the head camera sees it, or when the robot holds it; once out of view it stays as remembered, with
where it was and what it was on, and when it was last seen (world clock and tablet turn). A memory the
camera proves wrong (it looks where the thing was and the thing is not there) is dropped.

Relations: in_room, door (between rooms), on (an object on a place), in (an object in a container),
held_by (the robot or a person), near (a person near a place), owned_by.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from hrai_social.models import GRIPPER, WorldState
from hrai_social.scene.poses import PERSON_HEIGHT, PoseSource
from hrai_social.scene.world_file import Model, Vec3, walls

HOUSE, ROBOT = "house", "robot"


@dataclass
class Node:
    id: str
    kind: str                       # house | room | place | object | person | robot
    position: Vec3 | None
    state: str                      # known | seen | remembered
    last_seen: str | None = None


@dataclass(frozen=True)
class Edge:
    source: str
    relation: str                   # in_room | door | on | in | held_by | near | owned_by
    target: str


@dataclass
class SceneGraph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    def edges_of(self, node_id: str) -> list[Edge]:
        return [e for e in self.edges if e.source == node_id]

    def to_dict(self) -> dict:
        return {"nodes": [asdict(n) for n in self.nodes.values()], "edges": [asdict(e) for e in self.edges]}


class SceneTracker:
    def __init__(self, models: dict[str, Model], near: float = 1.2) -> None:
        self.models, self.near = models, near
        self.walls = walls(models)
        self._memory: dict[str, tuple[Node, list[Edge]]] = {}   # last sighting of each object / person
        self.graph = SceneGraph()

    def update(self, world: WorldState, poses: PoseSource, turn: int) -> SceneGraph:
        g = SceneGraph()
        self._map(g, world, poses)
        cam, positions = poses.camera(), poses.positions()
        when = f"{world.clock:%H:%M}, turn {turn}"
        entities = [n for n in positions if n != ROBOT]
        for name in entities:
            pos = positions[name]
            is_person = name not in world.objects
            point = (pos[0], pos[1], pos[2] + PERSON_HEIGHT) if is_person else pos
            if self._held(world, name) or cam.sees(point, self.walls):
                node = Node(name, "person" if is_person else "object", pos, "seen", when)
                edges = self._relations(world, name, pos, is_person)
                self._memory[name] = (node, edges)
                g.nodes[name] = node
                g.edges.extend(edges)
            elif name in self._memory:
                seen, edges = self._memory[name]
                if self._proved_wrong(seen, cam):
                    del self._memory[name]      # the camera looks where it was and it is not there
                    continue
                g.nodes[name] = Node(name, seen.kind, seen.position, "remembered", seen.last_seen)
                g.edges.extend(edges)
        self.graph = g
        return g

    # --- helpers --------------------------------------------------------------------------------

    def _map(self, g: SceneGraph, world: WorldState, poses: PoseSource) -> None:
        g.nodes[HOUSE] = Node(HOUSE, "house", None, "known")
        rooms = sorted({p.room for p in world.places.values()})
        for room in rooms:
            g.nodes[room] = Node(room, "room", None, "known")
            g.edges.append(Edge(room, "in_room", HOUSE))
        if {"living_room", "kitchen"} <= set(rooms):
            g.edges.append(Edge("living_room", "door", "kitchen"))
        for name, place in world.places.items():
            m = self.models.get(name)
            pos = (m.position[0], m.position[1], m.top) if m else (
                (place.pose[0], place.pose[1], 0.0) if place.pose else None)
            g.nodes[name] = Node(name, "place", pos, "known")
            g.edges.append(Edge(name, "in_room", place.room))
        g.nodes[ROBOT] = Node(ROBOT, "robot", poses.positions().get(ROBOT), "known")
        g.edges.append(Edge(ROBOT, "in_room", world.places[world.robot_place].room))

    def _proved_wrong(self, seen: Node, cam) -> bool:
        x, y, z = seen.position
        point = (x, y, z + PERSON_HEIGHT) if seen.kind == "person" else (x, y, z)
        return cam.sees(point, self.walls)

    @staticmethod
    def _held(world: WorldState, name: str) -> bool:
        seen: set[str] = set()
        while name in world.objects and name not in seen:
            seen.add(name)
            name = world.objects[name].location
        return name == GRIPPER

    def _relations(self, world: WorldState, name: str, pos: Vec3, is_person: bool) -> list[Edge]:
        if is_person:
            return [Edge(name, "near", place) for place, m in self.models.items()
                    if place in world.places and math.dist(pos[:2], m.position[:2]) <= self.near]
        o = world.objects[name]
        edges = []
        if o.location == GRIPPER:
            edges.append(Edge(name, "held_by", ROBOT))
        elif o.location in world.people:
            edges.append(Edge(name, "held_by", o.location))
        elif o.location in world.objects:
            edges.append(Edge(name, "in", o.location))
        elif o.location in world.places:
            edges.append(Edge(name, "on", o.location))
        if o.owner:
            edges.append(Edge(name, "owned_by", o.owner))
        return edges
