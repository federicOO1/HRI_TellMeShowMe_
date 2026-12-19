"""Pick, carry, place and hand over the objects of home.world with TIAGo's arm.

Used by the social layer's RosRobot (hrai_social/ros/robot.py) and by tools/pick_check.py.

Perception is Gazebo's ground truth: the planning scene is the world file's shapes at the poses of
/model_states, relative to the robot's true pose. Motions are planned first and run later, so that the
social layer can show them before asking (plan_pick, plan_place, plan_handover, then grab, place,
handover):
  grab      OMPL from the arm's pose to a pre-grasp, the straight approach, close, attach (with what
            stands on the object: the tray's load);
  lift      straight up;
  carry     the held object above the front of the base, upright, for driving;
  place     to above a free spot on the table, the counter or the tray, straight down, let go, retreat;
  handover  the object held out to a person, who takes it (object_attacher passes it to the person).
After letting go the arm retreats and is tucked again. If the gripper cannot get clear of an object
(`stuck`), the caller must stop: tucking would close the fingers on it and throw it.
"""
from __future__ import annotations

import math
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import rclpy
from gazebo_msgs.msg import EntityState, LinkStates, ModelStates
from gazebo_msgs.srv import SetEntityState
from moveit_msgs.msg import RobotState, RobotTrajectory

from simulation import targets
from simulation.arm import GRIPPER_OPEN, TUCKED, UPRIGHT_TOLERANCE, Arm, collision_object, is_tucked
from simulation.grasps import (FINGER_FRONT, FINGER_HALF_WIDTH, GAP_MARGIN, Grasp, Pose, add, candidates,
                               load_parts, q_mul, q_rotate)

GRIPPER_LINK = "tiago::arm_7_link"
HEAD_LINK = "tiago::head_2_link"
LIFT = 0.08          # m
MIN_LIFT = 0.03      # m, a shorter straight lift than this fails
RETREAT_UP = 0.03    # m, at least, straight up after letting go
CLEAR_ABOVE = 0.01   # m, the fingertips end this much above what was let go (then the arm tucks)
RETREAT_BACK = 0.12  # m, straight back (away from the object) after letting go
REST_LIFT = 0.003    # objects go in the planning scene this much above their support
PRE_PLACE = 0.06     # m, the descent to a place starts this much above it
MAX_TRIES = 60       # IK attempts when searching for a handover pose (6 turns per spot)
HANDOVER_WIDER_SECS = 40.0  # s, at most, for the wider handover search (its 660 poses without IK took 36 s)
SEARCH_IK = 0.1      # s, IK timeout per pose in a search (KDL restarts from random seeds until then)
CARRY_AGAIN_IK = 0.3        # s, the same in the carry's second search, which looks at the same poses again
CARRY_AGAIN_SECS = 60.0     # s, at most, for the carry's second search
PLACE_TRIES = 150   # for a place, all the turns of each spot (the tray is at the edge of the reach)
UPRIGHT_PLANNING = 5.0  # s, OMPL with the held object kept upright
OMPL_PER_SEARCH = 3     # plans with the upright constraint per search (they take seconds and seldom succeed)
NOT_IN_SCENE = ("walking_person", "ground_plane")

Step = Callable[[str, bool], bool]


def world_file() -> Path:
    """home.world: from the source tree if this module runs from it, else from the installed package."""
    here = Path(__file__).resolve().parents[1] / "worlds" / "home.world"
    if here.exists():
        return here
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory("simulation")) / "worlds" / "home.world"


def movable_models(world: Path | str) -> set[str]:
    """Models that are neither static nor kinematic: the objects that can be picked up."""
    out = set()
    for m in ET.parse(world).getroot().iter("model"):
        static = (m.findtext("static") or "0").strip() in ("1", "true")
        kinematic = any((k.text or "").strip() in ("1", "true") for k in m.iter("kinematic"))
        if not static and not kinematic:
            out.add(m.get("name"))
    return out


class Steps(list):
    """What happened, step by step, for logs and reports: `steps("reach", ok)` records and returns ok."""

    def __call__(self, name: str, ok: bool) -> bool:
        self.append(f"{name} {'ok' if ok else 'FAILED'}")
        return ok

    def __str__(self) -> str:
        return ", ".join(self)


@dataclass
class Motion:
    """A planned arm motion, to run later: the trajectories in order, and what they are for."""
    kind: str                            # pick | place | handover | carry
    obj: str                             # the object grasped or held
    robot: Pose                          # where the robot was when it was planned (world)
    trajectories: list[RobotTrajectory]
    gripper: Pose                        # gripper at the grasp, release or handover (world)
    grasp: Grasp | None = None
    target: str | None = None            # place: the support; handover: the person
    object_pose: Pose | None = None      # place, handover: where the object will be (world)
    label: str = ""
    tried: int = 0
    of: int = 0
    planning_time: float = 0.0
    secs: float = 0.0
    head: tuple[float, float] | None = None   # head pan, tilt it was planned with (the head is in the scene)


class Manipulator:
    def __init__(self, node, world: Path | str | None = None) -> None:
        self.node = node
        self.world = Path(world) if world else world_file()
        self.arm = Arm(node)
        self.models = load_parts(self.world)
        self.movable = movable_models(self.world)
        self.gz: dict[str, Pose] = {}
        self.links: dict[str, Pose] = {}
        self.last_ik: dict[str, float] = {}
        self.held: list[str] = []          # attached objects, the grasped one first
        self.hold: Pose | None = None      # the grasped object in the gripper frame
        self.grasp: Grasp | None = None    # how it was grasped (world frame, at the grasp)
        self.stuck = False                 # the gripper could not get clear of an object
        self.path_log: list[tuple[str, float]] = []   # how each motion of a held object was planned, and in how long
        self._set_state = node.create_client(SetEntityState, "/set_entity_state")
        node.create_subscription(ModelStates, "/model_states", self._on_models, 10)
        node.create_subscription(LinkStates, "/link_states", self._on_links, 10)

    # --- state ---------------------------------------------------------------------------------

    def _on_models(self, m: ModelStates) -> None:
        self.gz = {n: _pose(p) for n, p in zip(m.name, m.pose)}

    def _on_links(self, m: LinkStates) -> None:
        for name in (GRIPPER_LINK, HEAD_LINK):
            if name in m.name:
                self.links[name] = _pose(m.pose[m.name.index(name)])

    def spin(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=0.05)

    def wait_ready(self, timeout: float = 30.0) -> bool:
        """Joint states and Gazebo's model poses are coming in."""
        end = time.monotonic() + timeout
        while time.monotonic() < end and not ("tiago" in self.gz and self.arm.joints):
            rclpy.spin_once(self.node, timeout_sec=0.1)
        return "tiago" in self.gz and bool(self.arm.joints)

    def robot(self) -> Pose:
        self.spin(0.3)
        return self.gz["tiago"]

    def top_of(self, obj: str) -> float:
        """Height of the top of an object, now (world)."""
        return max(self.gz[obj].apply(p.offset)[2] + p.height / 2 for p in self.models[obj][1])

    def scene(self, robot: Pose) -> list:
        """Every model with collision shapes (but the walking person), relative to the robot."""
        base = robot.inverse()
        objects = []
        for name, (sdf_pose, parts) in self.models.items():
            if not parts or name in NOT_IN_SCENE:
                continue
            lift = REST_LIFT if name in self.movable else 0.0
            objects.append(collision_object(name, base * self.gz.get(name, sdf_pose), parts, lift))
        return objects

    def contents(self, container: str) -> list[str]:
        """Objects standing on `container` now (what is on the tray)."""
        sp, parts = self.gz[container], self.models[container][1]
        return sorted(n for n in self.movable if n != container and n in self.gz
                      and targets.resting_on(sp, parts, self.gz[n], self.models[n][1]))

    # --- arm -----------------------------------------------------------------------------------

    def tuck(self, tries: int = 3) -> bool:
        """Back to the tucked arm (for driving), if it is not there. Only call it with the gripper clear of
        any object: it closes the gripper first (open fingers touch the base when the arm is tucked).
        It plans again when move_group turns a path down (a smoothed path can graze the object just let go)."""
        self.spin(0.3)
        if is_tucked(self.arm.joints):
            return True
        self.arm.set_scene(self.scene(self.robot()))  # objects may have moved (fallen, been handed over)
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

    def _path(self, start: RobotState, goal: dict[str, float], goal_pose: Pose, upright: bool,
              ompl: bool = True) -> RobotTrajectory | None:
        """From `start` to a goal (joints, and the gripper pose they give, base frame). A held object stays
        upright along straight lines (the gripper only turns about the vertical), so these come first: the
        straight line, then up-over-down. Then, with `upright`, plain OMPL plans kept only if the object stays
        upright along them (_upright_plan), and, if `ompl`, OMPL with the upright constraint, which seldom
        finds a path. Unchecked, plain OMPL turned the mug upside down on the way to the carry pose, and the
        arm then pushed it, moved by object_attacher, into the robot's own links (joint speeds of 33 rad/s,
        the base flung 170 deg)."""
        t0 = time.monotonic()
        here = self.arm.tip(start)
        routes = [[goal_pose]]
        if here is not None:
            z = max(here.position[2], goal_pose.position[2]) + 0.05
            routes.append([Pose((here.position[0], here.position[1], z), here.orientation),
                           Pose((goal_pose.position[0], goal_pose.position[1], z), goal_pose.orientation), goal_pose])
        for i, waypoints in enumerate(routes):
            traj, fraction = self.arm.cartesian(start, waypoints)
            if traj is not None and fraction >= 0.99:
                self.path_log.append(("straight" if i == 0 else "up-over-down", time.monotonic() - t0))
                return traj
        if upright:
            plan = self._upright_plan(start, goal)
            if plan is not None:
                self.path_log.append(("OMPL, checked upright", time.monotonic() - t0))
                return plan
        if not ompl:
            self.path_log.append(("none", time.monotonic() - t0))
            return None
        if upright:
            constraints = self.arm.upright(start, goal_pose.orientation)
            plan = None
            if constraints is not None:
                plan, _ = self.arm.plan(start, goal, planning_time=UPRIGHT_PLANNING, path_constraints=constraints)
            self.path_log.append(("OMPL upright" if plan is not None else "none upright", time.monotonic() - t0))
            return plan
        plan, _ = self.arm.plan(start, goal)
        self.path_log.append(("OMPL" if plan is not None else "none", time.monotonic() - t0))
        return plan

    def _upright_plan(self, start: RobotState, goal: dict[str, float], tries: int = 2) -> RobotTrajectory | None:
        """A plain OMPL plan to `goal` along which the held object tilts at most UPRIGHT_TOLERANCE more than
        it does now (FK at every other point). Many IK goals for a turned object are a full roll of the wrist
        away from the arm's configuration (TIAGo's arm_5 and arm_7 turn only 120 deg each way): every plan to
        them tips the object over (measured 140-178 deg), while plans to the others keep it within 14 deg."""
        here = self.arm.tip(start)
        if here is None or self.hold is None:
            return None
        limit = targets.tilt(q_mul(here.orientation, self.hold.orientation)) + UPRIGHT_TOLERANCE
        for _ in range(tries):
            plan, _ = self.arm.plan(start, goal)
            if plan is None:
                continue
            jt = plan.joint_trajectory
            tips = (self.arm.tip(self.arm.state(joints=dict(zip(jt.joint_names, p.positions)), gripper=None))
                    for p in jt.points[1::2] + [jt.points[-1]])
            if all(tip is not None and targets.tilt(q_mul(tip.orientation, self.hold.orientation)) <= limit
                   for tip in tips):
                return plan
        return None

    def _run(self, trajectories: list[RobotTrajectory], name: str, step: Step) -> bool:
        for i, t in enumerate(trajectories):
            if not self.arm.execute(t):
                return step(f"{name} ({i + 1}/{len(trajectories)})", False)
        return step(name, True)

    # --- pick ----------------------------------------------------------------------------------

    def plan_pick(self, obj: str, kind: str) -> tuple[Motion | None, str]:
        """The first grasp of `kind` (side, handle, top) that MoveIt can reach: collision-free IK at the
        grasp, a straight retreat to the pre-grasp (the approach is the same path reversed), and an OMPL
        plan from the arm's pose to the pre-grasp. Grasps that leave the wrist room to turn the object
        towards the carry pose come first (targets.wrist_room). (None, why) if there is none."""
        t0 = time.monotonic()
        robot = self.robot()
        if obj not in self.gz:
            return None, f"there is no {obj} in the simulation"
        self.arm.set_scene(self.scene(robot))
        cands = candidates(obj, kind, self.gz[obj], self.models[obj][1], robot.position[:2])
        if not cands:
            return None, "it does not fit the gripper that way"
        for room in (targets.WRIST_ROOM, None):
            m, why = self._pick_search(obj, cands, robot, room)
            if m is not None:
                m.secs = time.monotonic() - t0
                return m, ""
        return None, why

    def _pick_search(self, obj: str, cands: list[Grasp], robot: Pose,
                     room: float | None) -> tuple[Motion | None, str]:
        """plan_pick over the candidates in order; with `room`, only grasps whose wrist has that much room."""
        base = robot.inverse()
        # The arm reaches the pre-grasp with the gripper as it is (open fingers touch the base when the arm
        # is tucked), then opens it there: the pre-grasp and the approach are checked with the fingers open.
        start = self.arm.state(gripper=None)
        seeds = [self.arm.state()] + ([self.arm.state(joints=self.last_ik)] if self.last_ik else [])
        reasons = {"ik": 0, "approach": 0, "wrist": 0, "plan": 0}
        for i, g in enumerate(cands, 1):
            # IK at the grasp (KDL seeded from the tucked arm misses some poses: the last solution is a
            # second seed), then the straight retreat to the pre-grasp: the approach is the same path reversed.
            at_grasp = next((s for s in (self.arm.ik(base * g.pose, seed) for seed in seeds) if s is not None), None)
            if at_grasp is None:
                reasons["ik"] += 1
                continue
            self.last_ik = {n: v for n, v in Arm.joints_of(at_grasp).items() if n.startswith(("arm_", "torso_lift"))}
            retreat, fraction = self.arm.cartesian(at_grasp, [base * g.pre_grasp], check=False)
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
            if room is not None and targets.wrist_room(_last(approach)) < room:
                reasons["wrist"] += 1
                continue
            plan, planning_time = self.arm.plan(start, pre)
            if plan is None:
                reasons["plan"] += 1
                continue
            return Motion("pick", obj, robot, [plan, approach], g.pose, grasp=g, label=g.label, tried=i,
                          of=len(cands), planning_time=planning_time), ""
        why = ", ".join(f"{k} failed {v}x" for k, v in reasons.items() if v)
        return None, f"no reachable grasp ({why})"

    def grab(self, m: Motion, step: Step) -> bool:
        """Reach, open, approach, close, attach (with what stands on the object). If it fails once the
        gripper is at the object, it lets go and tucks the arm (or sets `stuck`)."""
        arm, g = self.arm, m.grasp
        if not (step("reach", arm.execute(m.trajectories[0])) and step("open", arm.gripper(GRIPPER_OPEN))):
            self.tuck()
            return False
        self.grasp = g
        if not step("approach", arm.execute(m.trajectories[1])):
            self._release(step, [m.obj])
            return False
        step("close", arm.gripper(g.gap + GAP_MARGIN))
        self.spin(0.5)
        base = self.robot().inverse()
        load = self.contents(m.obj)
        held = [m.obj] + load
        ok = arm.attach(*(collision_object(n, base * self.gz[n], self.models[n][1], REST_LIFT) for n in held))
        step("attach" + (f" (with {', '.join(load)})" if load else ""), ok)
        self.held, self.grasp = held, g
        self.spin(1.0)
        # The object as object_attacher holds it, relative to where the gripper really is: the arm and the
        # base settle a little away from the planned grasp.
        here = arm.tip(arm.state(gripper=None))
        self.hold = ((self.robot() * here) if here is not None else g.pose).inverse() * self.gz[m.obj]
        return True

    def lift(self, step: Step, height: float = LIFT) -> float:
        """Straight up by `height` (Arm.up: the torso, then the arm), or with the arm alone as far as it goes
        if that is at least MIN_LIFT (near the end of its reach, the tray at the back of the counter). Returns
        how far it went (0 if it did not move)."""
        arm = self.arm
        start = arm.state(gripper=None)
        here = arm.tip(start)
        if here is None:
            step("lift (no gripper pose)", False)
            return 0.0
        got = arm.up(start, height, at_least=MIN_LIFT)
        if got is not None:
            trajs, went = got
            return went if step(f"lift {went * 100:.0f} cm", all(arm.execute(t) for t in trajs)) else 0.0
        traj, fraction = arm.cartesian(start, [Pose(add(here.position, (0, 0, height)), here.orientation)])
        if traj is None or fraction * height < MIN_LIFT:
            step(f"lift (path {fraction * 100:.0f} %)", False)
            return 0.0
        if not step(f"lift {fraction * height * 100:.0f} cm", arm.execute(traj)):
            return 0.0
        return fraction * height

    def put_back(self, step: Step) -> bool:
        """Lower the held object to just above where it was grasped (tools/pick_check.py)."""
        g = self.grasp
        base = self.robot().inverse()
        target = base * Pose(add(g.pose.position, (0, 0, 0.005)), g.pose.orientation)
        traj, fraction = self.arm.cartesian(self.arm.state(gripper=None), [target])
        if traj is None or fraction < 0.95:
            return step(f"put back (path {fraction * 100:.0f} %)", False)
        return step("put back", self.arm.execute(traj))

    # --- holding -------------------------------------------------------------------------------

    def _search(self, spots: list[tuple], kind: str, step_name: str, pre_up: float = 0.0,
                leave: bool = False, back_first: bool = False, turns: int = 6,
                max_tries: int = MAX_TRIES, room_first: bool = False, person: tuple | None = None,
                deadline: float | None = None, ik_timeout: float = SEARCH_IK) -> tuple[Motion | None, str]:
        """A motion that brings the held object to one of `spots` (positions, world), turned about the
        vertical so that the arm reaches naturally. With `pre_up`, the motion ends with a straight descent
        of that height (a place), else it is one move. With `leave`, only poses the gripper can get clear
        from after letting go (see _can_leave). With `person` (a handover, world position), not the poses
        whose backing off after letting go would move the open gripper towards the person
        (targets.back_towards). With `deadline` (s), no new pose is looked at, and no new path planned, after
        that long, and no constrained OMPL plan is started that could not end by then; a path being planned
        when it passes still ends (plain OMPL plans, seconds). `ik_timeout` (s) is how long IK may look for
        each pose.

        With `room_first`, the path (the slow part, seconds when it fails) is planned at once only for
        goals that leave the wrist room (targets.wrist_room, as for grasps); the others wait until every
        pose has been looked at, and go best first. A goal with the wrist at a limit is often a full roll
        of the wrist away, and no path to it keeps the object upright (the teapot's carry: 8 such goals,
        8 failed paths, while poses further on had room). For a place it made the search look at every
        pose (19 s for the teapot on the table), so only the carry uses it: every later motion starts there."""
        t0 = time.monotonic()
        robot = self.robot()
        base = robot.inverse()
        self.arm.set_scene(self.scene(robot))
        start = self.arm.state(gripper=None)
        here = self.arm.tip(start)
        if here is None or self.hold is None:
            return None, "the gripper pose is unknown"
        gripper_now = robot * here
        obj_now = gripper_now * self.hold
        top_now = max((self.top_of(o) for o in self.held if o in self.gz), default=obj_now.position[2])
        tried = 0
        failed = {"backing off towards the person": 0, "no IK": 0, "no way down": 0,
                  "no way out after letting go": 0, "no path": 0, "no descent from the path's end": 0}
        ompl_left = OMPL_PER_SEARCH
        later = []
        out_of_time = False

        def attempt(goal, goal_pose, g, obj_t, down) -> Motion | None:
            nonlocal ompl_left
            fits = deadline is None or time.monotonic() - t0 + UPRIGHT_PLANNING <= deadline
            path = self._path(start, goal, goal_pose, upright=True, ompl=ompl_left > 0 and fits)
            if self.path_log and self.path_log[-1][0].startswith(("OMPL upright", "none upright")):
                ompl_left -= 1
            if path is None:
                failed["no path"] += 1
                return None
            if down is not None:
                # The descent starts where the path ends: a straight path can end in another arm
                # configuration than the IK one, and move_group runs a trajectory only from where the arm is.
                down, fraction = self.arm.cartesian(self.arm.state(joints=_last(path), gripper=None), [base * g])
                if down is None or fraction < 0.99:
                    failed["no descent from the path's end"] += 1
                    return None
            trajs = [path] + ([down] if down is not None else [])
            return Motion(kind, self.held[0], robot, trajs, g, grasp=self.grasp, object_pose=obj_t,
                          tried=tried, secs=time.monotonic() - t0)

        for at in spots:
            if out_of_time:
                break
            for angle in targets.turns(gripper_now.orientation, robot.position[:2], at)[:turns]:
                if tried == max_tries:
                    break
                if deadline is not None and time.monotonic() - t0 > deadline:
                    out_of_time = True
                    break
                tried += 1
                obj_t = targets.turned(obj_now, at, angle)
                g = targets.gripper_for(obj_t, self.hold)
                if person is not None and targets.back_towards(g.orientation, at, person) > targets.BACK_TOWARDS:
                    failed["backing off towards the person"] += 1
                    continue
                sol = self.arm.ik(base * g, start, timeout=ik_timeout)
                if sol is None:
                    failed["no IK"] += 1
                    continue
                end, down = sol, None
                if pre_up > 0:
                    pre = Pose(add(g.position, (0, 0, pre_up)), g.orientation)
                    up, fraction = self.arm.cartesian(sol, [base * pre], check=False)
                    if up is None or fraction < 0.99:
                        failed["no way down"] += 1
                        continue
                    goal, goal_pose = _last(up), base * pre
                    down, fraction = self.arm.cartesian(self.arm.state(joints=goal, gripper=None), [base * g],
                                                        check=False)
                    if down is None or fraction < 0.99:
                        failed["no way down"] += 1
                        continue
                    end = self.arm.state(joints=_last(down), gripper=None)
                else:
                    goal = {n: v for n, v in Arm.joints_of(sol).items() if n.startswith(("arm_", "torso_lift"))}
                    goal_pose = base * g
                if leave and not self._can_leave(end, top_now - obj_now.position[2] + obj_t.position[2], back_first):
                    failed["no way out after letting go"] += 1
                    continue
                room = targets.wrist_room(goal)
                if room_first and room < targets.WRIST_ROOM:
                    later.append((room, tried, (goal, goal_pose, g, obj_t, down)))
                    continue
                m = attempt(goal, goal_pose, g, obj_t, down)
                if m is not None:
                    return m, ""
        for _, i, args in sorted(later, key=lambda c: (-c[0], c[1])):
            if deadline is not None and time.monotonic() - t0 > deadline:
                out_of_time = True
                break
            m = attempt(*args)
            if m is not None:
                m.tried = i   # the pose it was, not how many had been looked at
                return m, ""
        why = ", ".join(f"{k} {v}" for k, v in failed.items() if v)
        late = f"; no new pose after {deadline:.0f} s, stopped at {time.monotonic() - t0:.0f} s" if out_of_time else ""
        return None, f"no pose found for the {step_name} ({tried} tried: {why}{late})"

    def _can_leave(self, state: RobotState, top: float, back_first: bool) -> bool:
        """Whether, at `state`, the gripper can get clear of what it lets go of (its top at `top`, world) by
        one of the straight moves of _retreat (up: the torso first, Arm.up). Checked with the object still held, so
        what it finds is the arm's reach: an arm folded against its joint limits (a handover too near the
        body) cannot leave."""
        here = self.arm.tip(state)
        if here is None:
            return False
        for name, direction, need in self._ways_out(here, top, self.grasp, back_first):
            dist = need + 0.03
            if name == "up" and self.arm.up(state, dist, at_least=need, allow=tuple(self.held)) is not None:
                return True
            traj, fraction = self.arm.cartesian(state, [Pose(add(here.position, direction, dist), here.orientation)])
            if traj is not None and fraction * dist >= need:
                return True
        return False

    def carry(self, step: Step, on_again: Callable[[], None] | None = None) -> bool:
        """The held object above the front of the base, upright, to drive with it. Every turn of every
        spot: an object held far from the gripper (the teapot by its handle, 17 cm) reaches the carry
        spots near the torso only turned well away from the direction of the reach. The spots within
        targets.CARRY_NEAR of the robot's centre come first, wrist room or not; the ones further out
        only if none of those works (see CARRY_NEAR).

        If neither finds a motion, the same search runs once more, near the body first again (after calling
        `on_again`, for the robot to say why it waits), with a fresh OMPL budget per group and CARRY_AGAIN_IK
        for each IK; it looks at no new pose after CARRY_AGAIN_SECS in all. Both IK (KDL from random seeds) and
        OMPL are random: in the second full run of the video script (4 December) the blue mug's handle grasp,
        carried in 3 of 4 runs, found no carry pose (no IK for 59 of the 84 poses, no path for the other 25),
        and the recall stopped there."""
        robot = self.robot()
        spots = targets.carry_spots(robot)
        near = [s for s in spots if math.dist(s[:2], robot.position[:2]) <= targets.CARRY_NEAR]
        groups = [("near the body", near), ("further out", [s for s in spots if s not in near])]
        m, _, why = self._carry_search(groups)
        if m is None:
            if on_again is not None:
                on_again()
            t0 = time.monotonic()
            m, where, more = self._carry_search(groups, CARRY_AGAIN_SECS, CARRY_AGAIN_IK)
            if m is None:
                return step(f"carry ({why}; then once more: {more})", False)
            step(f"carry once more (the first: {why}): found {where}, at its try {m.tried}, "
                 f"{time.monotonic() - t0:.0f} s,", True)
        if not self._run(m.trajectories, "carry", step):
            return False
        self._raise_for_driving(step)
        return True

    def _carry_search(self, groups: list[tuple[str, list[tuple]]], secs: float | None = None,
                      ik_timeout: float = SEARCH_IK) -> tuple[Motion | None, str, str]:
        """The carry motion from the first group of spots that gives one, every turn of every spot, the goals
        with wrist room first within each group: (motion, the group's name, why none). With `secs`, the
        groups share that time: no new pose is looked at after it."""
        t0, whys = time.monotonic(), []
        n = len(targets.TURNS)
        for name, group in groups:
            left = None if secs is None else secs - (time.monotonic() - t0)
            if left is not None and left <= 0:
                whys.append(f"{name}: no time left")
                break
            m, why = self._search(group, "carry", "carry", turns=n, max_tries=n * len(group), room_first=True,
                                  deadline=left, ik_timeout=ik_timeout)
            if m is not None:
                return m, name, ""
            whys.append(f"{name}: {why}")
        return None, "", "; ".join(whys)

    def _raise_for_driving(self, step: Step) -> None:
        """Raise the carried object until its lowest point is at targets.CARRY_CLEAR: with the torso first,
        which lifts it straight up without moving the wrist (the carry spots that leave wrist room are low,
        0.95-1.05 m), then with the arm. As far as it goes: a lower object is carried all the same."""
        obj = self.held[0]
        pose, parts = self.gz[obj], self.models[obj][1]
        need = targets.CARRY_CLEAR - (pose.position[2] + min(p.offset[2] - p.height / 2 for p in parts))
        if need < 0.01:
            return
        got = self.arm.up(self.arm.state(gripper=None), need, at_least=0.01)
        if got is None:
            step("up for driving", False)
            return
        trajs, went = got
        step(f"up {went * 100:.0f} cm for driving", all(self.arm.execute(t) for t in trajs))

    def plan_place(self, target: str) -> tuple[Motion | None, str]:
        """Where and how to put the held object down on `target` (a table, the counter, the tray): a free
        spot within reach, the motion above it and the straight descent."""
        if not self.held:
            return None, "the gripper holds nothing"
        if target not in self.gz or target not in self.models:
            return None, f"there is no {target} in the simulation"
        robot = self.robot()
        obj = self.held[0]
        radius = targets.footprint(self.models[obj][1])
        others = [(self.gz[n].position, targets.footprint(self.models[n][1]))
                  for n in self.movable if n not in self.held and n != target and n in self.gz]
        parts = self.models[target][1]
        walls = max((p.offset[2] + p.height / 2 for p in parts), default=0.0) - targets.surface_top(parts)
        here = self.arm.tip(self.arm.state(gripper=None))
        gap = targets.PLACE_GAP
        if here is not None and self.hold is not None:
            gripper = robot * here
            gap = targets.place_gap(walls, targets.palm_low(gripper) - (gripper * self.hold).position[2])
        spots = targets.place_spots(self.gz[target], parts, radius, robot, others, gap=gap)
        if not spots:
            return None, f"there is no free spot on the {target.replace('_', ' ')} within reach"
        m, why = self._search(spots, "place", "place", pre_up=max(PRE_PLACE, walls + 0.03), leave=True,
                              turns=len(targets.TURNS), max_tries=PLACE_TRIES)
        if m is not None:
            m.target = target
        return m, why

    def place(self, m: Motion, step: Step) -> bool:
        """Run a planned place: above the spot, down, let go, retreat, tuck."""
        if not self._run(m.trajectories, "to the spot", step):
            return False
        return self.release(step)

    def plan_handover(self, person: str, fallback: bool = True,
                      on_fallback: Callable[[], None] | None = None) -> tuple[Motion | None, str]:
        """How to hold the object out to `person` (a model in Gazebo), from where the robot is. `why` is
        empty when the first search found the motion.

        The first search looks at MAX_TRIES poses: the 10 spots at 0.85 m, the gripper 0.44-0.48 m out,
        turned -30..+45 deg. Once (4 December) it found nothing usable: the bowl grasped at -45 deg and
        carried at one of the far carry spots, 55 of 60 poses without IK, 5 with IK but no way out or no
        path, while the same handover had worked twice that day (a probe with the same grasp and carry later
        found a pose: KDL's single-seed IK fails there only some of the time). Then, with `fallback` (after
        calling `on_fallback`, for the robot to say why it waits), a wider search: every spot, the ones
        nearest to where the object is held first, with every turn up to 90 deg (the half turn would put the
        gripper between the object and the person), for at most HANDOVER_WIDER_SECS. Both leave out the poses
        whose backing off after letting go would move the open gripper towards the person."""
        if not self.held:
            return None, "the gripper holds nothing"
        if person not in self.gz:
            return None, f"{person} is not in the simulation"
        robot = self.robot()
        here = self.arm.tip(self.arm.state(gripper=None))
        if here is None or self.hold is None:
            return None, "the gripper pose is unknown"
        gripper = robot * here
        obj = gripper * self.hold
        hold = math.hypot(obj.position[0] - gripper.position[0], obj.position[1] - gripper.position[1])
        spots = targets.handover_spots(robot, self.gz[person].position, targets.footprint(self.models[person][1]), hold)
        if not spots:
            return None, f"{person} is too close or too far"
        where = self.gz[person].position
        m, why = self._search(spots, "handover", "handover", leave=True, back_first=True, person=where)
        if m is None and fallback:
            if on_fallback is not None:
                on_fallback()
            n = targets.TURNS.index(180)  # the turns before the half turn: up to 90 deg (TURNS goes by size)
            near = sorted(spots, key=lambda s: math.dist(s, obj.position))
            m, more = self._search(near, "handover", "handover", leave=True, back_first=True, person=where,
                                   turns=n, max_tries=n * len(near), deadline=HANDOVER_WIDER_SECS)
            why = (f"found by the wider search at its try {m.tried}, after: {why}" if m is not None
                   else f"{why}; then, every spot with every turn up to 90 deg: {more}")
        if m is not None:
            m.target = person
        return m, why

    def handover(self, m: Motion, step: Step) -> bool:
        """Hold the object out, the person takes it (it follows the person from then on), retreat, tuck."""
        if not self._run(m.trajectories, "offer", step):
            return False
        self.spin(0.5)
        held, grasp = list(self.held), self.grasp
        step("taken", self.arm.hand_to(f"{m.target}::link"))
        self.held, self.hold, self.grasp = [], None, None
        self.spin(1.0)
        if not self._retreat(step, held, grasp, back_first=True):
            return False
        return step("tuck", self.tuck())

    # --- letting go ----------------------------------------------------------------------------

    def release(self, step: Step) -> bool:
        """Let go of what the gripper holds where it is, get clear of it, tuck."""
        held, grasp = list(self.held), self.grasp
        self.arm.detach()
        self.held, self.hold, self.grasp = [], None, None
        self.spin(1.0)
        step("released", True)
        if not self._retreat(step, held, grasp):
            return False
        return step("tuck", self.tuck())

    def _release(self, step: Step, objs: list[str]) -> bool:
        """After a failed approach: nothing is attached, but the fingers may be around the object."""
        grasp = self.grasp
        self.arm.detach()
        self.held, self.hold, self.grasp = [], None, None
        if not self._retreat(step, objs, grasp):
            return False
        return step("tuck", self.tuck())

    def _retreat(self, step: Step, objs: list[str], grasp: Grasp | None, back_first: bool = False) -> bool:
        """Open the gripper and get it clear of `objs`. Straight up until the open fingers are above them,
        or straight back until the fingertips are out (a shorter move that still clears them will do);
        failing both, OMPL plans a way out with the fingers open. Sets `stuck` if nothing works."""
        arm = self.arm
        arm.gripper(GRIPPER_OPEN)
        self.spin(0.3)
        self.arm.set_scene(self.scene(self.robot()))
        now = arm.state()
        here = arm.tip(now)
        if here is None:
            self.stuck = True
            return step("retreat (no gripper pose)", False)
        top = max((self.top_of(o) for o in objs if o in self.gz), default=None)
        for name, direction, need in self._ways_out(here, top, grasp, back_first):
            dist = need + 0.03
            if name == "up":
                got = arm.up(now, dist, at_least=need, allow=tuple(objs))
                if got is not None and all(arm.execute(t) for t in got[0]):
                    return step(f"retreat up {got[1] * 100:.0f} cm", True)
            traj, fraction = arm.cartesian(now, [Pose(add(here.position, direction, dist), here.orientation)])
            if traj is not None and fraction * dist >= need and arm.execute(traj):
                return step(f"retreat {name} {fraction * dist * 100:.0f} cm", True)
        # A way out planned by OMPL: to a gripper pose up and back from here, the fingers open.
        x = q_rotate(here.orientation, (1.0, 0.0, 0.0))
        flat = math.hypot(x[0], x[1])
        back = (-x[0] / flat, -x[1] / flat, 0.0) if flat > 0.3 else (0.0, 0.0, 0.0)
        for b, u in ((0.15, 0.10), (0.05, 0.20), (0.20, 0.0)):
            target = Pose(add(add(here.position, back, b), (0.0, 0.0, u)), here.orientation)
            sol = arm.ik(target, now, timeout=0.1)
            if sol is None:
                continue
            goal = {n: v for n, v in Arm.joints_of(sol).items() if n.startswith(("arm_", "torso_lift"))}
            plan, _ = arm.plan(now, goal)
            if plan is not None and arm.execute(plan):
                return step("retreat (planned)", True)
        self.stuck = True
        return step("retreat FAILED: the gripper cannot get clear", False)

    def _ways_out(self, here: Pose, top: float | None, grasp: Grasp | None,
                  back_first: bool) -> list[tuple[str, tuple[float, float, float], float]]:
        """The straight moves that get the open gripper (at `here`, base frame) clear of what it let go of
        (its top at `top`, world): up until the fingers are above it, or back along the approach until the
        fingertips are out. (name, direction, distance needed), in the order to try them."""
        robot_z = self.gz["tiago"].position[2] if "tiago" in self.gz else 0.0
        x = q_rotate(here.orientation, (1.0, 0.0, 0.0))
        lowest = here.position[2] + robot_z - (FINGER_FRONT if x[2] < -0.5 else FINGER_HALF_WIDTH)
        up = max(RETREAT_UP, top - lowest + CLEAR_ABOVE) if top is not None else RETREAT_UP
        back = grasp.travel + 0.02 if grasp is not None else RETREAT_BACK
        moves = [("up", (0.0, 0.0, 1.0), up), ("back", (-x[0], -x[1], -x[2]), back)]
        return moves[::-1] if back_first else moves

    # --- scene ---------------------------------------------------------------------------------

    def reset(self, objects: list[str] | None = None) -> bool:
        """Let go of everything (also what a person holds), tuck, and put the objects back where the
        world file has them. If the arm cannot be tucked with the objects where they are (one fell
        against the gripper), it is tucked again once they are back. Returns whether the arm is tucked."""
        self.arm.detach()
        self.arm.forget_attached()
        self.held, self.hold, self.grasp, self.stuck = [], None, None, False
        self.spin(2.0)  # what was let go falls and settles
        tucked = self.tuck()
        if not self._set_state.wait_for_service(timeout_sec=10.0):
            return False
        for name in objects or sorted(self.movable):
            pose, _ = self.models[name]
            s = EntityState(name=name, reference_frame="world")
            s.pose.position.x, s.pose.position.y, s.pose.position.z = add(pose.position, (0, 0, 0.002))
            (s.pose.orientation.x, s.pose.orientation.y, s.pose.orientation.z,
             s.pose.orientation.w) = pose.orientation
            self.arm._call(self._set_state, SetEntityState.Request(state=s))
        self.spin(1.0)
        return tucked or self.tuck()


def _last(trajectory: RobotTrajectory) -> dict[str, float]:
    """The joints at the end of a trajectory."""
    jt = trajectory.joint_trajectory
    return dict(zip(jt.joint_names, jt.points[-1].positions))


def _pose(p) -> Pose:
    return Pose((p.position.x, p.position.y, p.position.z),
                (p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w))
