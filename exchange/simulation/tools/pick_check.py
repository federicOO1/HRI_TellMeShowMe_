#!/usr/bin/env python3
"""MoveIt reach and grasp check in home.world, from the approach poses of scenario.py.

Run inside the container while nav.launch.py world_name:=home is up:
    python3 tools/pick_check.py                              # table, then counter: plan every grasp, run the picks
    python3 tools/pick_check.py kitchen_table --here         # the robot is already at the table
    python3 tools/pick_check.py --pick blue_mug:handle,teapot:handle
    python3 tools/pick_check.py --no-pick                    # plan only

At each place Nav2 drives to the approach pose. For every object there and every grasp the social layer
allows for it, simulation/manipulation.py looks for a grasp MoveIt can reach (see plan_pick). A pick then
runs: reach, open, approach, close, attach, lift, check that the object follows the gripper, put it back,
let go, retreat, and tuck the arm again.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))                  # the simulation package, from the source tree
sys.path.insert(0, str(HERE.parents[2] / "hrai_social"))  # scenario.py

import rclpy  # noqa: E402
from geometry_msgs.msg import PoseStamped  # noqa: E402
from nav2_simple_commander.robot_navigator import BasicNavigator  # noqa: E402

from hrai_social.scenario import build_world  # noqa: E402
from simulation.grasps import q_yaw, wrap  # noqa: E402
from simulation.manipulation import GRIPPER_LINK, Manipulator, Motion, Steps  # noqa: E402

WORLD = HERE.parents[1] / "worlds" / "home.world"
NAV_TIMEOUT = 180.0  # s of simulated time
DEFAULT_PICKS = ("blue_mug:side", "blue_mug:handle", "teapot:handle", "bowl:side", "tray:side",
                 "pill_box:top", "cookie_jar:side")


def parse_args():
    world = build_world()
    places = ["kitchen_table", "kitchen_counter"]
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("places", nargs="*", default=places, help=f"default: {' '.join(places)}")
    ap.add_argument("--here", action="store_true", help="do not navigate: the robot is already at the (only) place")
    ap.add_argument("--pick", default=",".join(DEFAULT_PICKS), help="object:grasp,... to execute (those at the place)")
    ap.add_argument("--no-pick", action="store_true", help="plan only")
    ap.add_argument("--objects", default="", help="plan only these objects (comma separated)")
    args = ap.parse_args()
    for p in args.places:
        if p not in world.places:
            ap.error(f"unknown place {p!r} (known: {', '.join(world.places)})")
    return world, args


class Check:
    def __init__(self, world, args):
        self.world, self.args = world, args
        self.nav = BasicNavigator()
        self.m = Manipulator(self.nav, WORLD)

    def now(self) -> float:
        return self.nav.get_clock().now().nanoseconds * 1e-9

    def pick(self, obj: str, m: Motion) -> str:
        man = self.m
        start_pose = man.gz[obj]
        steps = Steps()
        try:
            if man.grab(m, steps):
                rel0 = man.links[GRIPPER_LINK].inverse() * man.gz[obj]
                z0 = man.gz[obj].position[2]
                height = man.lift(steps)
                man.spin(1.0)
                rel = man.links[GRIPPER_LINK].inverse() * man.gz[obj]
                steps.append(f"object rose {(man.gz[obj].position[2] - z0) * 100:.1f} cm, "
                             f"{math.dist(rel.position, rel0.position) * 100:.1f} cm off the gripper")
                if height:
                    man.put_back(steps)
                man.release(steps)
        finally:
            man.spin(0.5)
            moved = math.dist(man.gz[obj].position[:2], start_pose.position[:2])
            dyaw = math.degrees(abs(wrap(q_yaw(man.gz[obj].orientation) - q_yaw(start_pose.orientation))))
            steps.append(f"object now {moved * 100:.1f} cm / {dyaw:.0f} deg from where it was")
        return str(steps)

    def go(self, place: str) -> bool:
        if not self.m.tuck():
            print(f"[nav]  {place}: not driving, the arm could not be tucked", flush=True)
            return False
        x, y, yaw = self.world.places[place].pose
        goal = PoseStamped()
        goal.header.frame_id = "map"
        goal.header.stamp = self.nav.get_clock().now().to_msg()
        goal.pose.position.x, goal.pose.position.y = x, y
        goal.pose.orientation.z, goal.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        t0 = self.now()
        self.nav.goToPose(goal)
        while not self.nav.isTaskComplete():
            if self.now() - t0 > NAV_TIMEOUT:
                self.nav.cancelTask()
        result = str(self.nav.getResult()).split(".")[-1]
        r = self.m.robot()
        err = math.hypot(r.position[0] - x, r.position[1] - y)
        derr = math.degrees(abs(wrap(q_yaw(r.orientation) - yaw)))
        print(f"[nav]  {place}: {result} in {self.now() - t0:.1f} s sim, {err * 100:.1f} cm / {derr:.1f} deg "
              f"from the approach pose", flush=True)
        return result == "SUCCEEDED"

    def plan(self, obj: str, kind: str) -> Motion | None:
        m, why = self.m.plan_pick(obj, kind)
        if m is not None:
            print(f"[plan] {obj:10s} {kind:6s} OK  {m.label:22s} candidate {m.tried}/{m.of}, "
                  f"OMPL {m.planning_time:.2f} s, {m.secs:.1f} s in all", flush=True)
        else:
            print(f"[plan] {obj:10s} {kind:6s} NO  {why}", flush=True)
        return m

    def run(self) -> None:
        a = self.args
        if not a.here:
            self.nav.waitUntilNav2Active(localizer="amcl")
        if not self.m.wait_ready():
            sys.exit("no /joint_states or /model_states")
        self.m.spin(1.0)
        picks = [tuple(p.split(":")) for p in a.pick.split(",") if p] if not a.no_pick else []
        only = {o for o in a.objects.split(",") if o}
        for place in a.places:
            if not a.here and not self.go(place):
                continue
            objects = [o for o in self.world.objects.values() if o.location == place and (not only or o.name in only)]
            found = {(o.name, kind): self.plan(o.name, kind) for o in objects
                     for kind in (gt.name.lower() for gt in o.grasps)}
            for obj, kind in picks:
                if (obj, kind) not in found:
                    continue
                if found[(obj, kind)] is None:
                    print(f"[pick] {obj:10s} {kind:6s} skipped: not planned", flush=True)
                    continue
                m, why = self.m.plan_pick(obj, kind)  # again: the arm and the scene may have changed since
                if m is None:
                    print(f"[pick] {obj:10s} {kind:6s} skipped: {why}", flush=True)
                    continue
                t0 = self.now()
                summary = self.pick(obj, m)
                print(f"[pick] {obj:10s} {kind:6s} {m.label}: {summary} ({self.now() - t0:.0f} s sim)", flush=True)
                if self.m.stuck:
                    sys.exit("[pick] stopped: the gripper is still around an object")


def main():
    world, args = parse_args()
    rclpy.init()
    check = Check(world, args)
    try:
        check.run()
    finally:
        check.nav.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
