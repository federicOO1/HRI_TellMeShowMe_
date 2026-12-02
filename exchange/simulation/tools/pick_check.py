#!/usr/bin/env python3
"""MoveIt reach and grasp check in home.world, from the approach poses of scenario.py.

Run inside the container while nav.launch.py world_name:=home is up:
    python3 tools/pick_check.py                              # table, then counter: plan every grasp, run the picks
    python3 tools/pick_check.py kitchen_table --here         # the robot is already at the table
    python3 tools/pick_check.py --pick blue_mug:handle,teapot:handle
    python3 tools/pick_check.py --no-pick                    # plan only

At each place Nav2 drives to the approach pose. The planning scene is built from the world file and the
model poses in Gazebo (ground-truth perception, relative to the robot's true pose). For every object there
and every grasp the social layer allows for it, the candidates of simulation/grasps.py are tried in order
until one has a collision-free IK solution at the pre-grasp, a straight approach to the grasp, and an
OMPL plan from the current arm pose. A pick then runs: open, reach, approach, close, attach, lift, check
that the object follows the gripper, put it back, release, retreat, and tuck the arm again.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))                  # the simulation package, from the source tree
sys.path.insert(0, str(HERE.parents[2] / "hrai_social"))  # scenario.py

import rclpy  # noqa: E402
from gazebo_msgs.msg import LinkStates, ModelStates  # noqa: E402
from geometry_msgs.msg import PoseStamped  # noqa: E402
from nav2_simple_commander.robot_navigator import BasicNavigator  # noqa: E402

from hrai_social.scenario import build_world  # noqa: E402
from simulation.arm import GRIPPER_OPEN, TUCKED, Arm, collision_object, is_tucked  # noqa: E402
from simulation.grasps import (FINGER_FRONT, FINGER_HALF_WIDTH, GAP_MARGIN, Pose, add, candidates,  # noqa: E402
                               load_parts, q_yaw, wrap)

WORLD = HERE.parents[1] / "worlds" / "home.world"
LINK = "tiago::arm_7_link"
LIFT = 0.08          # m
MIN_LIFT = 0.03      # m, a shorter straight lift than this fails the pick
RETREAT_UP = 0.03    # m, at least, straight up after releasing
REST_LIFT = 0.003    # objects go in the planning scene this much above their support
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
        self.models = load_parts(WORLD)
        self.nav = BasicNavigator()
        self.arm = Arm(self.nav)
        self.gz: dict[str, Pose] = {}
        self.link: Pose | None = None
        self.last_ik: dict[str, float] = {}
        self.stuck = False  # the gripper could not get clear of an object: stop the run
        self.nav.create_subscription(ModelStates, "/model_states", self._on_models, 10)
        self.nav.create_subscription(LinkStates, "/link_states", self._on_links, 10)

    def _on_models(self, m):
        self.gz = {n: Pose((p.position.x, p.position.y, p.position.z),
                           (p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w))
                   for n, p in zip(m.name, m.pose)}

    def _on_links(self, m):
        if LINK in m.name:
            p = m.pose[m.name.index(LINK)]
            self.link = Pose((p.position.x, p.position.y, p.position.z),
                             (p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w))

    def spin(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self.nav, timeout_sec=0.05)

    def now(self) -> float:
        return self.nav.get_clock().now().nanoseconds * 1e-9

    # --- scene ---------------------------------------------------------------------------------

    def robot(self) -> Pose:
        self.spin(0.3)
        return self.gz["tiago"]

    def scene(self, robot: Pose) -> dict:
        """Every model of the world with collision shapes (but the walking person), relative to the robot."""
        base = robot.inverse()
        objects = {}
        for name, (sdf_pose, parts) in self.models.items():
            if not parts or name in ("walking_person", "ground_plane"):
                continue
            lift = REST_LIFT if name in self.world.objects else 0.0
            objects[name] = collision_object(name, base * self.gz.get(name, sdf_pose), parts, lift)
        return objects

    # --- planning ------------------------------------------------------------------------------

    def find_grasp(self, obj: str, kind: str, robot: Pose) -> dict:
        t0 = time.monotonic()
        self.arm.set_scene(list(self.scene(robot).values()))
        cands = candidates(obj, kind, self.gz[obj], self.models[obj][1], robot.position[:2])
        if not cands:
            return {"ok": False, "why": "no candidate: the object does not fit the gripper this way", "tried": 0,
                    "secs": time.monotonic() - t0}
        base = robot.inverse()
        # The arm reaches the pre-grasp with the gripper as it is (open fingers touch the base when the arm
        # is tucked), then opens it there: the pre-grasp and the approach are checked with the fingers open.
        start = self.arm.state(gripper=None)
        seeds = [self.arm.state()] + ([self.arm.state(joints=self.last_ik)] if self.last_ik else [])
        reasons = {"ik": 0, "approach": 0, "plan": 0}
        for i, g in enumerate(cands, 1):
            # IK at the grasp (KDL seeded from the tucked arm misses some poses: the last solution is a
            # second seed), then the straight retreat to the pre-grasp: the approach is the same path reversed.
            at_grasp = next((s for s in (self.arm.ik(base * g.pose, seed) for seed in seeds) if s is not None), None)
            if at_grasp is None:
                reasons["ik"] += 1
                continue
            self.last_ik = {n: v for n, v in Arm.joints_of(at_grasp).items() if n.startswith(("arm_", "torso_lift"))}
            retreat, fraction = self.arm.cartesian(at_grasp, [base * g.pre_grasp])
            if retreat is None or fraction < 0.99:
                reasons["approach"] += 1
                continue
            jt = retreat.joint_trajectory
            pre = dict(zip(jt.joint_names, jt.points[-1].positions))
            # The approach that runs is this one, planned from the pre-grasp: recomputed from wherever the
            # arm ends up, the Cartesian IK can drift to another wrist pose and stop short.
            approach, fraction = self.arm.cartesian(self.arm.state(joints=pre), [base * g.pose])
            if approach is None or fraction < 0.99:
                reasons["approach"] += 1
                continue
            plan, planning_time = self.arm.plan(start, pre)
            if plan is None:
                reasons["plan"] += 1
                continue
            return {"ok": True, "grasp": g, "plan": plan, "approach": approach, "planning_time": planning_time,
                    "tried": i, "of": len(cands), "secs": time.monotonic() - t0}
        why = ", ".join(f"{k} failed {v}x" for k, v in reasons.items() if v)
        return {"ok": False, "why": f"no reachable candidate ({why})", "tried": len(cands), "secs": time.monotonic() - t0}

    # --- execution -----------------------------------------------------------------------------

    def tuck(self, tries: int = 3) -> bool:
        """Back to the tucked arm (for driving), if it is not there. Only call it with the gripper clear of
        any object: it closes the gripper first (open fingers touch the base when the arm is tucked).
        It plans again when move_group turns a path down (a smoothed path can graze the object just let go)."""
        self.spin(0.3)
        if is_tucked(self.arm.joints):
            return True
        self.arm.gripper(0.0)
        for _ in range(tries):
            plan, _ = self.arm.plan(self.arm.state(gripper=None), TUCKED)
            if plan is not None and self.arm.execute(plan):
                break
        else:
            return False
        end = time.monotonic() + 3.0  # the controllers settle after the trajectory ends
        while not is_tucked(self.arm.joints) and time.monotonic() < end:
            self.spin(0.1)
        return is_tucked(self.arm.joints)

    def pick(self, obj: str, kind: str, robot: Pose, found: dict) -> str:
        arm, g = self.arm, found["grasp"]
        base = robot.inverse()
        grasp = base * g.pose
        parts = self.models[obj][1]
        start_pose = self.gz[obj]
        steps = []

        def step(name, ok):
            steps.append(f"{name} {'ok' if ok else 'FAILED'}")
            return ok

        def move_to(target: Pose, name: str, gripper=GRIPPER_OPEN) -> bool:
            traj, fraction = arm.cartesian(arm.state(gripper=gripper), [target])
            if traj is None or fraction < 0.95:
                return step(f"{name} (path {fraction * 100:.0f} %)", False)
            return step(name, arm.execute(traj))

        reached = []

        def attempt() -> None:
            if not (step("reach", arm.execute(found["plan"])) and step("open", arm.gripper(GRIPPER_OPEN))
                    and (step("approach", arm.execute(found["approach"])) or move_to(grasp, "approach again"))):
                return
            reached.append(True)
            step("close", arm.gripper(g.gap + GAP_MARGIN))
            self.spin(0.5)
            step("attach", arm.attach(collision_object(obj, base * self.gz[obj], parts, REST_LIFT)))
            self.spin(1.0)
            rel0 = self.link.inverse() * self.gz[obj]
            z0 = self.gz[obj].position[2]
            # Up to LIFT: near the end of its reach (the tray, at the back of the counter) the arm gets part
            # of the way, which is enough to see the object follow.
            traj, fraction = arm.cartesian(arm.state(gripper=None), [Pose(add(grasp.position, (0, 0, LIFT)),
                                                                          grasp.orientation)])
            if traj is None or fraction * LIFT < MIN_LIFT:
                lifted = step(f"lift (path {fraction * 100:.0f} %)", False)
            else:
                lifted = step(f"lift {fraction * LIFT * 100:.0f} cm", arm.execute(traj))
            self.spin(1.0)
            rel = self.link.inverse() * self.gz[obj]
            steps.append(f"object rose {(self.gz[obj].position[2] - z0) * 100:.1f} cm, "
                         f"{math.dist(rel.position, rel0.position) * 100:.1f} cm off the gripper")
            if lifted:
                move_to(Pose(add(grasp.position, (0, 0, 0.005)), grasp.orientation), "put back", gripper=None)

        try:
            attempt()
        finally:
            self._leave(obj, parts, g, base, bool(reached), steps, step)
            moved = math.dist(self.gz[obj].position[:2], start_pose.position[:2])
            dyaw = math.degrees(abs(wrap(q_yaw(self.gz[obj].orientation) - q_yaw(start_pose.orientation))))
            steps.append(f"object now {moved * 100:.1f} cm / {dyaw:.0f} deg from where it was")
        return ", ".join(steps)

    def _leave(self, obj, parts, g, base, reached, steps, step) -> None:
        """Release, get the gripper clear of the object, tuck the arm. The gripper closes (in tuck) only
        once it is clear of the object: closed on it, it would throw it."""
        arm = self.arm
        if arm.attached:
            arm.detach()
            self.spin(1.0)
            steps.append("released")
        if reached:
            arm.gripper(GRIPPER_OPEN)
            # Straight up until the open fingers are above the object (OMPL then plans the way to the
            # tucked arm), or else back along the approach.
            top = max(self.gz[obj].apply(p.offset)[2] + p.height / 2 for p in parts)
            lowest = g.pose.position[2] - (FINGER_FRONT if g.approach[2] < -0.5 else FINGER_HALF_WIDTH)
            up = max(RETREAT_UP, top - lowest + 0.02)
            back = base * g.pre_grasp
            now = arm.state()
            here = arm.tip(now)
            fraction = 0.0
            for name, waypoints in (("up", [Pose(add(here.position, (0, 0, up)), here.orientation)] if here else []),
                                    ("back", [Pose(add(back.position, (0, 0, 0.01)), back.orientation)])):
                traj, fraction = arm.cartesian(now, waypoints) if waypoints else (None, 0.0)
                if traj is not None and fraction >= 0.95 and arm.execute(traj):
                    step(f"retreat {name} {up * 100:.0f} cm" if name == "up" else "retreat back", True)
                    break
            else:
                step(f"retreat (path {fraction * 100:.0f} %)", False)
                self.stuck = True
                return
        step("tuck", self.tuck())
        self.spin(1.0)

    # --- places --------------------------------------------------------------------------------

    def go(self, place: str) -> bool:
        if not self.tuck():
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
        r = self.robot()
        err = math.hypot(r.position[0] - x, r.position[1] - y)
        derr = math.degrees(abs(wrap(q_yaw(r.orientation) - yaw)))
        print(f"[nav]  {place}: {result} in {self.now() - t0:.1f} s sim, {err * 100:.1f} cm / {derr:.1f} deg "
              f"from the approach pose", flush=True)
        return result == "SUCCEEDED"

    def run(self) -> None:
        a = self.args
        if not a.here:
            self.nav.waitUntilNav2Active(localizer="amcl")
        if not self.arm.wait_for_joints():
            sys.exit("no /joint_states")
        self.spin(1.0)
        picks = [tuple(p.split(":")) for p in a.pick.split(",") if p] if not a.no_pick else []
        only = {o for o in a.objects.split(",") if o}
        for place in a.places:
            if not a.here and not self.go(place):
                continue
            robot = self.robot()
            objects = [o for o in self.world.objects.values() if o.location == place and (not only or o.name in only)]
            found = {}
            for o in objects:
                for kind in (gt.name.lower() for gt in o.grasps):
                    r = self.find_grasp(o.name, kind, robot)
                    found[(o.name, kind)] = r
                    if r["ok"]:
                        print(f"[plan] {o.name:10s} {kind:6s} OK  {r['grasp'].label:22s} candidate {r['tried']}/{r['of']}, "
                              f"OMPL {r['planning_time']:.2f} s, {r['secs']:.1f} s in all", flush=True)
                    else:
                        print(f"[plan] {o.name:10s} {kind:6s} NO  {r['why']} ({r['secs']:.1f} s)", flush=True)
            for obj, kind in picks:
                if (obj, kind) not in found:
                    continue
                r = found[(obj, kind)]
                if not r["ok"]:
                    print(f"[pick] {obj:10s} {kind:6s} skipped: not planned", flush=True)
                    continue
                r = self.find_grasp(obj, kind, robot)  # again: the scene may have changed since
                if not r["ok"]:
                    print(f"[pick] {obj:10s} {kind:6s} skipped: {r['why']}", flush=True)
                    continue
                t0 = self.now()
                summary = self.pick(obj, kind, robot, r)
                print(f"[pick] {obj:10s} {kind:6s} {r['grasp'].label}: {summary} ({self.now() - t0:.0f} s sim)", flush=True)
                if self.stuck:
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
