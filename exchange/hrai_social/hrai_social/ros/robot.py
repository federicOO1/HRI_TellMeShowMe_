"""RobotAPI on the simulated TIAGo: Nav2 drives, MoveIt moves the arm (simulation.manipulation), the
head controller turns the head. The social layer runs on it unchanged: MockRobot has the same interface.

The symbolic world (WorldState) is kept up to date by the actions, as on the mock: what the robot holds,
where each object is (on a place, on the tray, in the gripper, with a person), where the robot is.
Poses come from Gazebo (ground-truth perception, a stated simplification).

What the robot shows and says goes out on topics, for RViz and the tablet:
  /hri/preview_state  moveit_msgs/DisplayRobotState   the planned arm motion, before it is approved, played
                                                      in a loop (RViz display "Preview")
  /hri/preview        moveit_msgs/DisplayTrajectory   the same motion, once (MoveIt's Trajectory display
                                                      draws it where the robot was when RViz started)
  /hri/markers        visualization_msgs/MarkerArray  the plan's sentence, the gripper's path, where the
                                                      object will be put down
  /hri/robot_says     std_msgs/String (JSON {"to", "text"})
  /hri/notifications  std_msgs/String (JSON {"person", "message"})
"""
from __future__ import annotations

import copy
import json
import math
import time

from geometry_msgs.msg import Point, PoseStamped
from moveit_msgs.msg import DisplayRobotState, DisplayTrajectory
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from std_msgs.msg import ColorRGBA, String
from visualization_msgs.msg import Marker, MarkerArray

from hrai_social.models import GRIPPER, ActionResult, ActionType, GraspType, Plan, UnknownEntityError, WorldState
from hrai_social.robot_api.base import PlanningError, RobotAPI
from simulation import targets
from simulation.arm import pose_msg
from simulation.grasps import Pose, add, q_rotate, q_yaw, wrap
from simulation.head import AHEAD
from simulation.head import JOINTS as HEAD_JOINTS
from simulation.head import Head
from simulation.manipulation import HEAD_LINK, Manipulator, Motion, Steps

APPROACH = {
    GraspType.SIDE: "from the side",
    GraspType.TOP: "from above",
    GraspType.HANDLE: "by the handle",
}
# Said before the wider handover search, which can take up to 40 s (manipulation.HANDOVER_WIDER_SECS).
HANDOVER_WAIT = "Just a moment, I'm finding a better way to hand it to you."
CARRY_LIFT = 0.05     # m, straight up after a grasp, before moving to the carry pose
AT_PLACE = 0.5        # m, the robot is "at" a place within this distance of its approach pose
AT_YAW = math.radians(15)
FACE = math.radians(20)   # before a handover the robot turns to a person further than this off its heading
BACK_OFF = 0.15       # m, the base backs off this much when the arm cannot get clear after a handover
LEAVE = 0.2           # m, the robot steps back this much from a table or the counter before driving off
NAV_TIMEOUT = 240.0   # s
FRAME = "map"         # the map frame is the world frame (the robot starts at the origin)
PREVIEW_FRAMES = 40   # robot states in one loop of the preview, 0.1 s each
PREVIEW_HOLD = 10     # times the last one is shown before the loop starts again
HEAD_SETTLE = 3.0     # s, at most, waiting for the head to get where it was sent (1 s of simulated time)


class RosRobot(RobotAPI):
    def __init__(self, world: WorldState, node: BasicNavigator | None = None) -> None:
        self._world = world
        self.node = node or BasicNavigator("hrai_robot")
        self.man = Manipulator(self.node)
        self.head = Head(self.node)
        self._says = self.node.create_publisher(String, "/hri/robot_says", 10)
        self._notes = self.node.create_publisher(String, "/hri/notifications", 10)
        self._preview = self.node.create_publisher(DisplayTrajectory, "/hri/preview", 10)
        self._markers = self.node.create_publisher(MarkerArray, "/hri/markers", 10)
        self._preview_state = self.node.create_publisher(DisplayRobotState, "/hri/preview_state", 10)
        self._frames: list[DisplayRobotState] = []
        self._frame = 0
        self.node.create_timer(0.1, self._play_preview)
        self._gazing: tuple[float, float] | None = None   # where look_at last sent the head (pan, tilt)
        self.spoken: list[tuple[str | None, str]] = []
        self.notifications: list[tuple[str, str]] = []
        self.log: list[str] = []

    # --- set-up ---------------------------------------------------------------------------------

    def start(self, reset: bool = True) -> bool:
        """Wait for Nav2, the arm and Gazebo; put the objects back where the world file has them (reset),
        so that the scene matches the symbolic world; find where the robot is."""
        if not self.man.wait_ready():
            return False
        # While it waits for Nav2, BasicNavigator gives AMCL an initial pose, by default the origin (the
        # dock): a node restarted with the robot at the counter left AMCL 4.5 m off. It gets where the robot
        # is, and only if AMCL has published no pose yet (heard while wait_ready spun the node): a restarted
        # node keeps AMCL's estimate.
        r = self.man.robot()
        p = PoseStamped()
        p.header.frame_id = FRAME
        p.header.stamp = self.node.get_clock().now().to_msg()
        p.pose.position.x, p.pose.position.y = r.position[0], r.position[1]
        yaw = q_yaw(r.orientation)
        p.pose.orientation.z, p.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        self.node.initial_pose = p
        self.node.waitUntilNav2Active(localizer="amcl")
        self._head_to(AHEAD)   # a head tilted into the arm's way makes every fold fail
        ok = self.man.reset() if reset else self.man.tuck()
        ok = ok or self._step_back_and_tuck()
        self._world.robot_place = self.where()
        self._log(f"ready at {self._world.robot_place or 'no place'}" + ("" if ok else " (arm not tucked)"))
        return ok

    def reset(self, world: WorldState) -> bool:
        """A new symbolic world, and the simulated objects back where the world file has them."""
        self._head_to(AHEAD)
        ok = self.man.reset() or self._step_back_and_tuck()
        for person in world.people:          # people moved with /move go back where the world file has them
            if person in self.man.models:
                pose, _ = self.man.models[person]
                self.man.set_model(person, pose.position, pose.orientation)
        self._world = world
        self._world.robot_place = self.where()
        self.clear_preview()
        return ok

    def where(self) -> str:
        """The place whose approach pose the robot is at, or "" between places."""
        r = self.man.robot()
        best, dist = "", AT_PLACE
        for name, p in self._world.places.items():
            if p.pose is None:
                continue
            d = math.hypot(r.position[0] - p.pose[0], r.position[1] - p.pose[1])
            if d < dist:
                best, dist = name, d
        return best

    @property
    def world(self) -> WorldState:
        return self._world

    # --- navigation -----------------------------------------------------------------------------

    def _at(self, place: str) -> bool:
        """At the approach pose of `place` (and facing the right way: a handover may have turned the robot)."""
        pose = self._world.places[place].pose
        if pose is None:
            return True
        r = self.man.robot()
        return (math.hypot(r.position[0] - pose[0], r.position[1] - pose[1]) < AT_PLACE
                and abs(wrap(q_yaw(r.orientation) - pose[2])) < AT_YAW)

    def navigate_to(self, destination: str) -> ActionResult:
        place = self._resolve_place(destination)
        if place == self._world.robot_place and self._at(place):
            return ActionResult(True, f"already at {place}")
        pose = self._world.places[place].pose
        if pose is None:
            return ActionResult(False, f"no approach pose for {place}")
        if self.man.stuck:
            self._log(f"navigate_to {place}: the gripper is stuck")
            return ActionResult(False, "my gripper is stuck around an object")
        # Step back first: too close to the table, the folded arm would hit it.
        self._leave()
        if self._world.holding is None and not self.man.tuck():
            self._log(f"navigate_to {place}: arm not tucked")
            return ActionResult(False, "my arm is not folded")
        return self._drive(place)

    def _drive(self, place: str) -> ActionResult:
        """Nav2 to the approach pose of `place`, checked against where Gazebo has the robot."""
        self.head.ahead()
        x, y, yaw = self._world.places[place].pose
        goal = PoseStamped()
        goal.header.frame_id = FRAME
        goal.header.stamp = self.node.get_clock().now().to_msg()
        goal.pose.position.x, goal.pose.position.y = x, y
        goal.pose.orientation.z, goal.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        t0 = time.monotonic()
        self.node.goToPose(goal)
        while not self.node.isTaskComplete():
            if time.monotonic() - t0 > NAV_TIMEOUT:
                self.node.cancelTask()
        arrived = self.node.getResult() == TaskResult.SUCCEEDED
        # Nav2 arrives where AMCL puts the robot: with AMCL lost, somewhere else (once 152 cm away).
        ok = arrived and self._at(place)
        self._world.robot_place = place if ok else self.where()
        r = self.man.robot()
        err = math.hypot(r.position[0] - x, r.position[1] - y)
        derr = math.degrees(abs(wrap(q_yaw(r.orientation) - yaw)))
        status = "ok" if ok else "FAILED (Nav2 arrived, the robot is elsewhere)" if arrived else "FAILED"
        self._log(f"navigate_to {place}: {status} in {time.monotonic() - t0:.0f} s, "
                  f"{err * 100:.0f} cm / {derr:.0f} deg from the approach pose")
        return ActionResult(ok, f"arrived at {place}" if ok else f"could not reach the {place.replace('_', ' ')}")

    def _step_back_and_tuck(self) -> bool:
        """When the arm cannot fold where the robot is (a table in the way), step back and try again."""
        self._leave()
        return self.man.tuck()

    def _leave(self) -> None:
        """Step back from what the robot faces (a table, the counter) before driving off: turning in place
        right in front of it, the base drifted into the table and Nav2 gave up."""
        fixed = {n: (self.man.gz.get(n, pose), parts) for n, (pose, parts) in self.man.models.items()
                 if n not in self.man.movable}
        if not targets.blocked_ahead(self.man.robot(), fixed):
            return
        self.node.backup(backup_dist=LEAVE, backup_speed=0.1, time_allowance=20)
        while not self.node.isTaskComplete():
            pass
        self._log(f"stepped back {LEAVE * 100:.0f} cm: {self.node.getResult()}")

    # --- manipulation ---------------------------------------------------------------------------

    def plan_pick(self, obj: str, grasp: GraspType | None = None) -> Plan:
        o = self._world.obj(obj)
        if self._world.holding is not None:
            raise PlanningError(f"my gripper already holds the {self._world.obj(self._world.holding).label}")
        self._require_reachable(obj)
        grasp = grasp or o.grasps[0]
        if grasp not in o.grasps:
            raise PlanningError(f"the {o.label} cannot be held {APPROACH[grasp]}")
        gaze = self._look_and_wait(obj)
        motion, why = self.man.plan_pick(obj, grasp.value)
        self._log(f"plan_pick {obj} {grasp.value}: " + (f"{motion.label}, candidate {motion.tried}/{motion.of}, "
                                                         f"{motion.secs:.1f} s" if motion else why))
        if motion is None:
            raise PlanningError(f"I can't reach the {o.label} {APPROACH[grasp]} from here")
        motion.head = gaze
        approach = APPROACH[grasp]
        return Plan(kind=ActionType.PICK, obj=obj, grasp=grasp, approach=approach,
                    description=f"I'll pick up the {o.label} {approach}.", motion=motion)

    def plan_place(self, obj: str, target: str) -> Plan:
        o = self._world.obj(obj)
        if self._world.holding != obj:
            raise PlanningError(f"I'm not holding the {o.label}")
        if target == obj:
            raise PlanningError(f"I can't put the {o.label} on itself")
        if target in self._world.objects:
            if not self._world.obj(target).is_container:
                raise PlanningError(f"I can't put things on the {target.replace('_', ' ')}")
        elif target not in self._world.places:
            raise UnknownEntityError(f"unknown target '{target}'")
        self._require_reachable(target)
        label = target.replace("_", " ")
        if not self.man.models.get(target, (None, []))[1]:
            raise PlanningError(f"I can't put things on the {label}")
        gaze = self._look_and_wait(obj)
        n0 = len(self.man.path_log)
        motion, why = self.man.plan_place(target)
        self._log(f"plan_place {obj} on {target}: " + (f"{motion.tried} tried, {motion.secs:.1f} s" if motion else why)
                  + self._paths(n0))
        if motion is None:
            raise PlanningError(f"I can't find a free spot on the {label} that I can reach")
        motion.head = gaze
        return Plan(kind=ActionType.PLACE, obj=obj, target=target, approach="from above",
                    description=f"I'll put the {o.label} on the {label}.", motion=motion)

    def display_preview(self, plan: Plan) -> None:
        m: Motion | None = plan.motion
        self._log(f"preview {plan.kind.value} {plan.obj} ({plan.approach})")
        if m is None:
            return
        start = self.man.arm.current_state()
        if start is not None:
            d = DisplayTrajectory()
            d.trajectory_start = start
            d.trajectory = list(m.trajectories)
            self._preview.publish(d)
            self._frames, self._frame = self._preview_frames(start, m.trajectories), 0
        self._markers.publish(self._plan_markers(plan, m))

    def clear_preview(self) -> None:
        arr = MarkerArray()
        arr.markers.append(Marker(action=Marker.DELETEALL))
        self._markers.publish(arr)
        if self._frames:
            self._preview_state.publish(DisplayRobotState(state=self._frames[-1].state, hide=True))
        self._frames = []

    @staticmethod
    def _preview_frames(start, trajectories) -> list[DisplayRobotState]:
        """The planned motion as robot states, for RViz's RobotState display. MoveIt's Trajectory display
        places the robot's root (base_footprint, there is no virtual joint) in the map once, when RViz
        starts: the motion was drawn on the dock wherever the robot was. The RobotState display places it
        on every frame."""
        names = list(start.joint_state.name)
        index = {n: i for i, n in enumerate(names)}
        pos = list(start.joint_state.position)
        points = [(t.joint_trajectory.joint_names, p.positions)
                  for t in trajectories for p in t.joint_trajectory.points]
        every = max(1, len(points) // PREVIEW_FRAMES)
        frames = []
        for i, (joints, values) in enumerate(points):
            for n, v in zip(joints, values):     # every point, so a short trajectory (the torso) counts
                if n in index:
                    pos[index[n]] = v
            if i % every == 0 or i == len(points) - 1:
                state = copy.deepcopy(start)
                state.joint_state.position = list(pos)
                frames.append(DisplayRobotState(state=state))
        return frames + frames[-1:] * PREVIEW_HOLD

    def _play_preview(self) -> None:
        """Timer: the next robot state of the preview, in a loop, until it is cleared."""
        if self._frames:
            self._preview_state.publish(self._frames[self._frame % len(self._frames)])
            self._frame += 1

    def execute(self, plan: Plan) -> ActionResult:
        m: Motion | None = plan.motion
        if m is None:
            return ActionResult(False, "nothing planned")
        steps = Steps()
        n0 = len(self.man.path_log)
        t0 = time.monotonic()
        if m.head is not None:   # back where it was planned with: it may have turned to who said "yes"
            self._head_to(m.head)
        if plan.kind is ActionType.PICK:
            ok = self._pick(m, steps)
            if ok:
                self._world.obj(plan.obj).location = GRIPPER
                self._world.holding = plan.obj
        elif plan.kind is ActionType.PLACE:
            ok = self.man.place(m, steps)
            # Let go even if a later step failed: the object is no longer in the gripper.
            if "released ok" in steps:
                self._world.obj(plan.obj).location = plan.target
                self._world.holding = None
                # The object is down and the gripper clear: if only the fold failed (the counter in
                # the way of the folding arm), fold after stepping back, then drive back to the
                # approach pose, where the next step expects the robot. The place is done either way.
                if not ok and not self.man.stuck:
                    place = self._world.robot_place
                    if steps("step back and tuck", self._step_back_and_tuck()) and place is not None:
                        steps(f"back to the {place}", self._drive(place).success)
                    ok = True
        else:
            raise PlanningError(f"cannot execute plan of kind {plan.kind.value}")
        self.clear_preview()
        self._log(f"execute {plan.kind.value} {plan.obj}: {steps} ({time.monotonic() - t0:.0f} s){self._paths(n0)}")
        if self.man.stuck:
            return ActionResult(False, "my gripper is stuck around an object")
        return ActionResult(ok, plan.description if ok else f"failed to {plan.kind.value} the {plan.obj}")

    def _pick(self, m: Motion, steps: Steps) -> bool:
        """Grab, lift a little, then hold the object upright above the base, ready to drive."""
        if not self.man.grab(m, steps):
            return False
        lifted = self.man.lift(steps, CARRY_LIFT)
        if lifted and self.man.carry(steps):
            return True
        # Could not get the object to the carry pose: put it back down and let go.
        if lifted:
            self.man.put_back(steps)
        self.man.release(steps)
        return False

    def handover(self, person: str) -> ActionResult:
        held = self._world.holding
        if held is None:
            raise PlanningError("I have nothing to hand over")
        if person not in self._world.people:
            raise UnknownEntityError(f"unknown person '{person}'")
        if self._world.people[person] != self._world.robot_place:
            raise PlanningError(f"{person} is not here")
        self._face(person)
        self._look_and_wait(person)
        n0 = len(self.man.path_log)
        motion, why = self.man.plan_handover(person, on_fallback=lambda: self.say(HANDOVER_WAIT, to=person))
        if motion is None:
            self._log(f"handover {held} to {person}: {why}{self._paths(n0)}")
            return ActionResult(False, f"I can't hold the {held.replace('_', ' ')} out to {person}")
        steps = Steps()
        ok = self.man.handover(motion, steps)
        taken = "taken ok" in steps
        if taken:
            self._world.obj(held).location = person
            self._world.holding = None
            if not ok:
                self._back_off(steps)
        self._log(f"handover {held} to {person}: {steps}{f' ({why})' if why else ''}{self._paths(n0)}")
        # Once the person has it, the handover is done, even if the arm is not folded yet.
        return ActionResult(taken, f"handed the {held} to {person}" if taken else f"failed to hand over the {held}")

    def _back_off(self, steps: Steps) -> bool:
        """The person has the object but the arm cannot get clear of it (or fold): drive the base straight
        back, so that the open gripper leaves the way it came, then tuck."""
        self.node.backup(backup_dist=BACK_OFF, backup_speed=0.1, time_allowance=20)
        while not self.node.isTaskComplete():
            pass
        if not steps(f"back off {BACK_OFF * 100:.0f} cm", self.node.getResult() == TaskResult.SUCCEEDED):
            return False
        self.man.stuck = False
        return steps("tuck", self.man.tuck())

    def _face(self, person: str) -> None:
        """Turn the base towards a person who is off to the side (the arm reaches across badly)."""
        if person not in self.man.gz:
            return
        r = self.man.robot()
        p = self.man.gz[person].position
        turn = wrap(math.atan2(p[1] - r.position[1], p[0] - r.position[0]) - q_yaw(r.orientation))
        if abs(turn) < FACE:
            return
        self.node.spin(spin_dist=turn, time_allowance=30)
        while not self.node.isTaskComplete():
            pass
        self._log(f"turned {math.degrees(turn):+.0f} deg towards {person}: {self.node.getResult()}")

    # --- gaze, speech ---------------------------------------------------------------------------

    def look_at(self, target: str) -> ActionResult:
        if not self._world.exists(target):
            raise UnknownEntityError(f"unknown target '{target}'")
        point = self._point(target)
        head = self.man.links.get(HEAD_LINK)
        if point is None or head is None or "tiago" not in self.man.gz:
            return ActionResult(False, f"cannot see the {target}")
        self._gazing = self.head.look_at(self.man.gz["tiago"], head.position, point)
        self._log(f"look_at {target}")
        return ActionResult(True)

    def look_toward(self, point: tuple[float, float, float]) -> ActionResult:
        """Turn the head toward a point (where a sound came from) and wait until it is there, so the head
        camera read from the joints is the turned one (perception/hearing.py). Not part of RobotAPI."""
        head = self.man.links.get(HEAD_LINK)
        if head is None or "tiago" not in self.man.gz:
            return ActionResult(False, "cannot turn the head yet")
        self._gazing = self.head.look_at(self.man.gz["tiago"], head.position, tuple(point))
        self._head_to(self._gazing)
        self._log("look_toward " + ",".join(f"{v:.1f}" for v in point))
        return ActionResult(True)

    def move_person(self, person: str, point: tuple[float, float, float]) -> ActionResult:
        """Move a person's model in Gazebo (the tablet's /move): the people do not walk by themselves, so
        the scene, the scene graph and the speaker's direction follow the story. Not part of RobotAPI."""
        if person not in self.man.models:
            return ActionResult(False, f"no model for {person}")
        pose, _ = self.man.models[person]
        ok = self.man.set_model(person, (point[0], point[1], pose.position[2]), pose.orientation)
        self._log(f"move_person {person} " + ",".join(f"{v:.1f}" for v in point[:2]))
        return ActionResult(ok, "" if ok else f"could not move {person}")

    def _look_and_wait(self, target: str) -> tuple[float, float] | None:
        """Look at `target` before planning an arm motion, and wait until the head is there: the head is in
        the planning scene. Planned first and looked after, the head tilted down into the arm's way: at the
        tray's corner `arm_5_link` touched `head_2_link`, and MoveIt then planned no way out from there,
        so the open gripper stayed at the mug it had put down. Returns the head's pan and tilt."""
        if not self.look_at(target).success or self._gazing is None:
            return None
        self._head_to(self._gazing)
        return self._gazing

    def _head_to(self, angles: tuple[float, float]) -> None:
        """Turn the head to (pan, tilt) and wait until it is there, at most HEAD_SETTLE."""
        self.head.turn(*angles)
        end = time.monotonic() + HEAD_SETTLE
        while time.monotonic() < end:
            self.man.spin(0.1)
            joints = self.man.arm.joints
            if all(abs(joints.get(n, math.inf) - a) < 0.02 for n, a in zip(HEAD_JOINTS, angles)):
                return

    def say(self, text: str, to: str | None = None) -> None:
        self.spoken.append((to, text))
        self._says.publish(String(data=json.dumps({"to": to, "text": text})))
        self._log(f"say[{to or 'all'}] {text}")

    def notify(self, person: str, message: str) -> ActionResult:
        if person not in self._world.people:
            raise UnknownEntityError(f"unknown person '{person}'")
        self.notifications.append((person, message))
        self._notes.publish(String(data=json.dumps({"person": person, "message": message})))
        self._log(f"notify[{person}] {message}")
        return ActionResult(True, f"notified {person}")

    # --- helpers --------------------------------------------------------------------------------

    def _paths(self, since: int) -> str:
        """How the arm's paths since `since` were found (straight, up-over-down, OMPL upright) and how long
        each search took."""
        found = self.man.path_log[since:]
        return " [paths: " + ", ".join(f"{how} {secs:.1f} s" for how, secs in found) + "]" if found else ""

    def _log(self, text: str) -> None:
        self.log.append(text)
        self.node.get_logger().info(text)

    def _resolve_place(self, destination: str) -> str:
        if destination in self._world.places:
            return destination
        if destination in self._world.people:
            return self._world.people[destination]
        raise UnknownEntityError(f"unknown destination '{destination}'")

    def _require_reachable(self, name: str) -> None:
        where = self._world.place_of(name)
        if where != self._world.robot_place:
            raise PlanningError(f"the {name.replace('_', ' ')} is at the {where.replace('_', ' ')}, "
                                f"and I'm at the {(self._world.robot_place or 'nowhere').replace('_', ' ')}")

    def _point(self, target: str):
        """A point to look at: the top of an object or a surface, a person's head."""
        man = self.man
        name = target
        if target in self._world.places and target not in man.gz:
            pose = self._world.places[target].pose
            return (pose[0], pose[1], 0.5) if pose else None
        if name not in man.gz:
            return None
        parts = man.models.get(name, (None, []))[1]
        pose = man.gz[name]
        if not parts:
            return pose.position
        if target in self._world.people:
            head = max(parts, key=lambda p: p.offset[2])
            return pose.apply(head.offset)
        if target in self._world.places:  # furniture: the middle of its top
            s = targets.support_surface(parts)
            return pose.apply((s.offset[0], s.offset[1], targets.surface_top(parts)))
        return pose.apply((0.0, 0.0, man.top_of(name) - pose.position[2]))

    def _plan_markers(self, plan: Plan, m: Motion) -> MarkerArray:
        """The plan's sentence over the object, the gripper's path, and where a placed object will be."""
        arr = MarkerArray()
        arr.markers.append(Marker(action=Marker.DELETEALL))
        stamp = self.node.get_clock().now().to_msg()

        def marker(mid: int, kind: int, color: tuple[float, float, float, float]) -> Marker:
            mk = Marker(id=mid, type=kind, action=Marker.ADD, ns="hri_preview")
            mk.header.frame_id, mk.header.stamp = FRAME, stamp
            mk.pose.orientation.w = 1.0
            mk.color = ColorRGBA(r=color[0], g=color[1], b=color[2], a=color[3])
            return mk

        where = m.object_pose.position if m.object_pose else self.man.gz.get(plan.obj, Pose((0, 0, 0))).position
        text = marker(0, Marker.TEXT_VIEW_FACING, (1.0, 1.0, 1.0, 1.0))
        text.pose.position.x, text.pose.position.y, text.pose.position.z = add(where, (0, 0, 0.45))
        text.scale.z = 0.07
        text.text = plan.description
        arr.markers.append(text)

        path = marker(1, Marker.LINE_STRIP, (0.1, 0.8, 1.0, 0.9))
        path.scale.x = 0.012
        for p in self._gripper_path(m):
            path.points.append(Point(x=p[0], y=p[1], z=p[2]))
        if path.points:
            arr.markers.append(path)

        end = marker(2, Marker.ARROW, (1.0, 0.6, 0.1, 0.9))
        end.scale.x, end.scale.y, end.scale.z = 0.012, 0.025, 0.03
        tip = m.gripper.position
        x = q_rotate(m.gripper.orientation, (1.0, 0.0, 0.0))
        end.points = [Point(x=tip[0] - 0.08 * x[0], y=tip[1] - 0.08 * x[1], z=tip[2] - 0.08 * x[2]),
                      Point(x=tip[0], y=tip[1], z=tip[2])]
        arr.markers.append(end)

        if plan.kind is ActionType.PLACE and m.object_pose is not None:
            for i, part in enumerate(self.man.models[plan.obj][1]):
                ghost = marker(10 + i, Marker.CUBE if part.kind == "box" else
                               Marker.CYLINDER if part.kind == "cylinder" else Marker.SPHERE, (0.2, 1.0, 0.3, 0.45))
                ghost.pose = pose_msg(m.object_pose * Pose(part.offset))
                if part.kind == "box":
                    ghost.scale.x, ghost.scale.y, ghost.scale.z = part.size
                elif part.kind == "cylinder":
                    ghost.scale.x = ghost.scale.y = 2 * part.size[0]
                    ghost.scale.z = part.size[1]
                else:
                    ghost.scale.x = ghost.scale.y = ghost.scale.z = 2 * part.size[0]
                arr.markers.append(ghost)
        return arr

    def _gripper_path(self, m: Motion, per_trajectory: int = 12) -> list[tuple[float, float, float]]:
        """Positions of the gripper along the plan (world), from forward kinematics at a few points."""
        arm, robot = self.man.arm, m.robot
        out = []
        for traj in m.trajectories:
            jt = traj.joint_trajectory
            n = len(jt.points)
            if n == 0:
                continue
            for k in sorted({round(i * (n - 1) / max(1, per_trajectory - 1)) for i in range(per_trajectory)}):
                tip = arm.tip(arm.state(joints=dict(zip(jt.joint_names, jt.points[k].positions)), gripper=None))
                if tip is not None:
                    out.append((robot * tip).position)
        return out
