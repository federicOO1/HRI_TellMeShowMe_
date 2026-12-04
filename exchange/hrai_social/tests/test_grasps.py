"""Grasp poses of exchange/simulation/simulation/grasps.py for the objects of home.world.

What MoveIt cannot tell from a plan that succeeds: that every grasp the social layer may ask for fits
the gripper, and that the gripper does not go through the table or the object to get there. Whether the
arm reaches the poses is checked in Gazebo (tools/pick_check.py, see PROGRESS.md).
"""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

from hrai_social.scenario import build_world

SIM = Path(__file__).resolve().parents[2] / "simulation"
WORLD = SIM / "worlds" / "home.world"
GRASPS = SIM / "simulation" / "grasps.py"

pytestmark = pytest.mark.skipif(not GRASPS.exists(), reason="simulation package not present")


def _load():
    spec = importlib.util.spec_from_file_location("sim_grasps", GRASPS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["sim_grasps"] = module  # dataclasses look the module up while the class is built
    spec.loader.exec_module(module)
    return module


g = _load() if GRASPS.exists() else None


@pytest.fixture(scope="module")
def cases():
    """(object, grasp kind, its candidates, the object's parts and pose) for every grasp of the scenario."""
    world = build_world()
    models = g.load_parts(WORLD)
    out = []
    for obj in world.objects.values():
        x, y, _ = world.places[obj.location].pose
        pose, parts = models[obj.name]
        for grasp in obj.grasps:
            kind = grasp.name.lower()
            out.append((obj.name, kind, g.candidates(obj.name, kind, pose, parts, (x, y)), parts, pose))
    return out


def _bottom(parts, pose):
    return min(pose.apply(p.offset)[2] - p.height / 2 for p in parts)


def test_every_grasp_of_the_scenario_fits_the_gripper(cases):
    for obj, kind, cands, _, _ in cases:
        assert cands, f"no {kind} grasp for {obj}"
        for c in cands:
            assert c.gap + g.GAP_MARGIN <= g.MAX_GAP, f"{obj} {c.label}: {c.gap:.3f} m"


def test_the_gripper_stays_above_the_surface(cases):
    """The surface an object stands on is at the bottom of the object."""
    for obj, kind, cands, parts, pose in cases:
        surface = _bottom(parts, pose)
        for c in cands:
            z = c.pose.position[2]
            lowest = z - g.FINGER_FRONT if c.approach[2] < -0.5 else z - g.PALM_HALF_HEIGHT
            assert lowest >= surface + 0.003, f"{obj} {c.label}: {lowest - surface:+.3f} m"


def test_side_grasps_keep_the_palm_off_the_object(cases):
    for obj, kind, cands, parts, pose in cases:
        for c in cands:
            if kind != "side" or c.approach[2] < -0.5:
                continue  # top grasps, and the rim of the tray, pinched from above
            part = next(p for p in parts if p.name == c.part)
            centre = pose.apply(part.offset)
            psi = math.atan2(c.approach[1], c.approach[0])
            palm = g.add(c.pose.position, c.approach, -g.PALM)
            along = g.dot(g.add(palm, centre, -1), c.approach)
            assert along <= -part.half_extent(psi) - g.CLEARANCE + 1e-9, f"{obj} {c.label}: palm in the object"


def test_handle_grasps_stop_before_the_body(cases):
    for obj, kind, cands, parts, pose in cases:
        if kind != "handle":
            continue
        body = next(p for p in parts if p.name not in ("handle", "knob"))
        centre = pose.apply(body.offset)
        for c in cands:
            tip = g.add(c.pose.position, c.approach, g.FINGER_FRONT)
            assert math.dist(tip[:2], centre[:2]) >= body.size[0] + g.CLEARANCE - 1e-9, f"{obj} {c.label}"


def test_the_approach_starts_clear_of_the_object(cases):
    for obj, kind, cands, _, _ in cases:
        for c in cands:
            assert c.pre_distance >= c.travel + g.PRE_CLEAR - 1e-9
            assert c.pre_distance >= g.PRE_GRASP


def test_a_flipped_grasp_is_the_same_grasp():
    """Half a turn about the approach axis: same position and approach, closing axis reversed."""
    world = build_world()
    pose, parts = g.load_parts(WORLD)["blue_mug"]
    x, y, _ = world.places["kitchen_table"].pose
    cands = g.candidates("blue_mug", "side", pose, parts, (x, y))
    half = len(cands) // 2
    for a, b in zip(cands[:half], cands[half:]):
        assert b.label == f"{a.label} flipped" and b.pose.position == a.pose.position
        ya, yb = (g.q_rotate(c.pose.orientation, (0, 1, 0)) for c in (a, b))
        assert g.dot(ya, yb) == pytest.approx(-1.0)
