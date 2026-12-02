"""Static checks of exchange/simulation/worlds/home.world against scenario.py.

They do not replace opening the world in Gazebo, but they catch what can be checked
without a simulator: the file parses, it is in sync with its generator, every symbol the
social layer uses exists in the world, objects rest on their surfaces, nothing overlaps,
the robot fits through the door and at every approach pose, and what it must grasp or hand
over is within reach.
"""
from __future__ import annotations

import importlib.util
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import pytest

from hrai_social.scenario import build_world

SIM = Path(__file__).resolve().parents[2] / "simulation"
WORLD = SIM / "worlds" / "home.world"
GENERATOR = SIM / "tools" / "generate_home_world.py"
MAP_GENERATOR = SIM / "tools" / "generate_home_map.py"

pytestmark = pytest.mark.skipif(not WORLD.exists(), reason="simulation package not present")

TIAGO_RADIUS = 0.27      # base footprint radius, m
ARM_REACH = 0.85         # horizontal distance base centre -> grasp point that MoveIt can plan
HANDOVER_MIN, HANDOVER_MAX = 0.6, 1.1   # comfortable distance to a person (proxemics)
GRIPPER_HALF_WIDTH = 0.05  # clearance the open gripper needs on each side of its reach line
FURNITURE = ("kitchen_table", "kitchen_counter", "armchair")
PEOPLE = ("nonna", "luca")


@dataclass
class Shape:
    """2D footprint (rectangle or circle) with its height range."""
    model: str
    x: float
    y: float
    kind: str          # "box" | "circle"
    sx: float = 0.0    # box size, or circle radius in sx
    sy: float = 0.0
    z0: float = 0.0
    z1: float = 0.0

    def distance_to_point(self, px: float, py: float) -> float:
        if self.kind == "circle":
            return max(0.0, math.hypot(px - self.x, py - self.y) - self.sx)
        dx = max(abs(px - self.x) - self.sx / 2, 0.0)
        dy = max(abs(py - self.y) - self.sy / 2, 0.0)
        return math.hypot(dx, dy)

    def bbox(self):
        hx, hy = (self.sx, self.sx) if self.kind == "circle" else (self.sx / 2, self.sy / 2)
        return self.x - hx, self.x + hx, self.y - hy, self.y + hy


def _floats(text: str) -> list[float]:
    return [float(v) for v in text.split()]


def load_models() -> dict[str, list[Shape]]:
    root = ET.parse(WORLD).getroot()
    models: dict[str, list[Shape]] = {}
    for m in root.iter("model"):
        name = m.get("name")
        if name == "ground_plane":
            continue
        pose = m.find("pose")
        mx, my, mz = _floats(pose.text)[:3] if pose is not None else (0, 0, 0)
        shapes = []
        for col in m.iter("collision"):
            off = col.find("pose")
            ox, oy, oz = _floats(off.text)[:3] if off is not None else (0, 0, 0)
            g = col.find("geometry")
            if (box := g.find("box")) is not None:
                sx, sy, sz = _floats(box.find("size").text)
                shapes.append(Shape(name, mx + ox, my + oy, "box", sx, sy,
                                    mz + oz - sz / 2, mz + oz + sz / 2))
            elif (cyl := g.find("cylinder")) is not None:
                r, length = float(cyl.find("radius").text), float(cyl.find("length").text)
                shapes.append(Shape(name, mx + ox, my + oy, "circle", r, 0,
                                    mz + oz - length / 2, mz + oz + length / 2))
            elif (sph := g.find("sphere")) is not None:
                r = float(sph.find("radius").text)
                shapes.append(Shape(name, mx + ox, my + oy, "circle", r, 0, mz + oz - r, mz + oz + r))
        models[name] = shapes
    return models


@pytest.fixture(scope="module")
def models():
    return load_models()


@pytest.fixture(scope="module")
def scenario():
    return build_world()


def _origin(models, name):
    s = models[name][0]
    return s.x, s.y


def _obstacles(models, exclude=()):
    """Shapes that touch the floor area the base moves in (below 0.4 m)."""
    return [s for name, shapes in models.items() if name not in exclude
            for s in shapes if s.z0 < 0.4 and name not in ("dock", "walking_person")]


# --- file -------------------------------------------------------------------------

def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_world_parses_and_is_in_sync_with_generator():
    root = ET.parse(WORLD).getroot()
    assert root.tag == "sdf" and root.find("world").get("name") == "home"
    assert WORLD.read_text() == _load(GENERATOR).build_xml(), "run tools/generate_home_world.py"


def test_map_is_in_sync_with_world_and_approach_poses_are_free(scenario):
    gen = _load(MAP_GENERATOR)
    pgm, yaml = gen.build_map()
    assert gen.PGM.read_bytes() == pgm and gen.YAML.read_text() == yaml, "run tools/generate_home_map.py"
    width, height = gen.SIZE
    cells = pgm[-width * height:]
    for place in scenario.places.values():
        x, y, _ = place.pose
        col = int((x - gen.ORIGIN[0]) / gen.RESOLUTION)
        row = height - 1 - int((y - gen.ORIGIN[1]) / gen.RESOLUTION)
        assert cells[row * width + col] == gen.FREE, f"{place.name} approach pose is not free in the map"


def test_state_plugin_for_person_walker():
    plugins = [p.get("filename") for p in ET.parse(WORLD).getroot().iter("plugin")]
    assert "libgazebo_ros_state.so" in plugins


# --- symbols ------------------------------------------------------------------------

def test_every_scenario_symbol_exists_in_world(models, scenario):
    for name in scenario.objects:
        assert name in models, f"object {name} missing from home.world"
    for person in scenario.people:
        assert person in models, f"person {person} missing from home.world"
    for place in scenario.places:
        assert place in models, f"place {place} missing from home.world"
    assert "walking_person" in models


def test_objects_rest_on_their_surface(models, scenario):
    for obj in scenario.objects.values():
        surface = max(models[obj.location], key=lambda s: s.z1)  # table top / counter block
        lowest = min(s.z0 for s in models[obj.name])
        assert lowest == pytest.approx(surface.z1, abs=0.005), f"{obj.name} floats or sinks"
        x0, x1, y0, y1 = surface.bbox()
        for s in models[obj.name]:
            assert x0 <= s.x <= x1 and y0 <= s.y <= y1, f"{obj.name} is off its {obj.location}"


def test_people_stand_where_the_scenario_says(models, scenario):
    for person, place in scenario.people.items():
        px, py = _origin(models, person)
        assert math.dist((px, py), scenario.places[place].pose[:2]) < HANDOVER_MAX + 0.3


# --- geometry ------------------------------------------------------------------------

def test_furniture_and_people_do_not_overlap(models):
    names = FURNITURE + PEOPLE
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for sa in models[a]:
                for sb in models[b]:
                    ax0, ax1, ay0, ay1 = sa.bbox()
                    bx0, bx1, by0, by1 = sb.bbox()
                    overlap = ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1
                    assert not overlap, f"{a} overlaps {b}"


def test_door_lets_the_robot_through(models):
    north = min(s.y - s.sy / 2 for s in models["wall_mid_n"])
    south = max(s.y + s.sy / 2 for s in models["wall_mid_s"])
    assert north - south >= 2 * TIAGO_RADIUS + 0.4  # 20 cm of clearance per side


def test_robot_fits_at_every_approach_pose(models, scenario):
    obstacles = _obstacles(models)
    for place in scenario.places.values():
        x, y, _ = place.pose
        clearance = min(s.distance_to_point(x, y) for s in obstacles)
        assert clearance >= TIAGO_RADIUS + 0.02, f"robot collides at {place.name} ({clearance:.2f} m)"


def test_objects_within_reach_and_in_front(models, scenario):
    for obj in scenario.objects.values():
        x, y, yaw = scenario.places[obj.location].pose
        ox, oy = _origin(models, obj.name)
        dist = math.hypot(ox - x, oy - y)
        bearing = math.atan2(oy - y, ox - x) - yaw
        bearing = math.atan2(math.sin(bearing), math.cos(bearing))
        assert dist <= ARM_REACH, f"{obj.name} too far ({dist:.2f} m) from {obj.location}"
        assert abs(bearing) <= math.radians(50), f"{obj.name} not in front of the robot"


def test_nothing_blocks_the_reach_to_each_object(models, scenario):
    """No other object stands on the straight line from the approach pose to the object
    (the bowl used to sit right behind the red mug)."""
    for obj in scenario.objects.values():
        x, y, _ = scenario.places[obj.location].pose
        ox, oy = _origin(models, obj.name)
        others = [s for name, shapes in models.items()
                  if name in scenario.objects and name != obj.name for s in shapes]
        steps = max(1, int(math.hypot(ox - x, oy - y) / 0.005))
        for i in range(steps + 1):
            px, py = x + (ox - x) * i / steps, y + (oy - y) * i / steps
            for s in others:
                assert s.distance_to_point(px, py) >= GRIPPER_HALF_WIDTH, \
                    f"{s.model} is in the way of {obj.name} from {obj.location}"


def test_handover_distance_to_people(models, scenario):
    for person, place in scenario.people.items():
        x, y, yaw = scenario.places[place].pose
        px, py = _origin(models, person)
        dist = math.hypot(px - x, py - y)
        assert HANDOVER_MIN <= dist <= HANDOVER_MAX, f"{person} at {dist:.2f} m"
        bearing = math.atan2(py - y, px - x) - yaw
        bearing = math.atan2(math.sin(bearing), math.cos(bearing))
        assert abs(bearing) <= math.radians(60), f"robot does not face {person}"


def test_walking_person_crosses_the_path_but_not_the_door(models, scenario):
    """The person must cross the dock -> door segment, and never stand in the door."""
    gen_x, y_min, y_max = 1.0, -2.2, 2.2   # person_walker defaults
    dock = scenario.places["dock"].pose
    assert dock[0] < gen_x < 2.0 and y_min < dock[1] < y_max
    radius = models["walking_person"][0].sx
    wall_x = models["wall_mid_n"][0].x
    assert wall_x - gen_x - radius >= 2 * TIAGO_RADIUS, "person too close to the door"
    for s in _obstacles(models, exclude=PEOPLE):
        for y in (y_min, 0.0, y_max):
            assert s.distance_to_point(gen_x, y) >= radius, f"walker hits {s.model}"
