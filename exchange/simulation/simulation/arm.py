"""TIAGo's arm through move_group: planning scene, IK, plans, Cartesian moves, gripper, attachment.

There is no MoveIt Python API in the image (Humble), so this talks to move_group's services and actions:
/compute_ik, /compute_cartesian_path, /apply_planning_scene, /move_action (plan only: the plan is shown
in RViz as /display_planned_path before it runs) and /execute_trajectory. The gripper is driven
through its controller's action.

Every call has a timeout and is retried: under load a service reply can be lost (see scripts/start_nav2.sh).
Poses are in `base_footprint`, MoveIt's planning frame.
"""
from __future__ import annotations

import time

import rclpy
from builtin_interfaces.msg import Duration
from control_msgs.action import FollowJointTrajectory
from geometry_msgs.msg import Pose as PoseMsg
from geometry_msgs.msg import PoseStamped
from moveit_msgs.action import ExecuteTrajectory, MoveGroup
from moveit_msgs.msg import (AttachedCollisionObject, CollisionObject, Constraints, JointConstraint,
                             MoveItErrorCodes, OrientationConstraint, PlanningScene, PlanningSceneComponents,
                             RobotState, RobotTrajectory)
from moveit_msgs.srv import (ApplyPlanningScene, GetCartesianPath, GetPlanningScene, GetPositionFK, GetPositionIK,
                             GetStateValidity)
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState
from shape_msgs.msg import SolidPrimitive
from std_msgs.msg import String
from trajectory_msgs.msg import JointTrajectoryPoint

from simulation.grasps import Part, Pose, Quat, add
from simulation.targets import follows, on_segment, upright_box

FRAME = "base_footprint"
GROUP = "arm_torso"
TIP = "gripper_grasping_frame"
GRIPPER_JOINTS = ("gripper_left_finger_joint", "gripper_right_finger_joint")
TOUCH_LINKS = ["gripper_link", "gripper_left_finger_link", "gripper_right_finger_link",
               "gripper_grasping_frame", "arm_tool_link", "arm_7_link"]
GRIPPER_OPEN = 0.09
TORSO_MAX = 0.345  # m, torso_lift_joint (URDF limit 0.35)
TORSO_SPEED = 0.03  # m/s, when the torso alone lifts the gripper (its limit is 0.07)
SPEED = 0.4  # velocity and acceleration scaling of the arm's motions
UPRIGHT_TOLERANCE = 0.35  # rad a held object may tilt during a planned motion (upright=True)
# The arm tucked as tiago_gazebo leaves it at start (tuck_arm), for driving.
TUCKED = {"torso_lift_joint": 0.15, "arm_1_joint": 0.50, "arm_2_joint": -1.34, "arm_3_joint": -0.48,
          "arm_4_joint": 1.94, "arm_5_joint": -1.49, "arm_6_joint": 1.37, "arm_7_joint": 0.0}


def is_tucked(joints: dict[str, float], tolerance: float = 0.05) -> bool:
    return all(abs(joints.get(n, 1e9) - v) <= tolerance for n, v in TUCKED.items())


def pose_msg(p: Pose) -> PoseMsg:
    m = PoseMsg()
    m.position.x, m.position.y, m.position.z = p.position
    m.orientation.x, m.orientation.y, m.orientation.z, m.orientation.w = p.orientation
    return m


def pose_of(m: PoseMsg) -> Pose:
    return Pose((m.position.x, m.position.y, m.position.z),
                (m.orientation.x, m.orientation.y, m.orientation.z, m.orientation.w))


def collision_object(obj_id: str, pose: Pose, parts: list[Part], lift: float = 0.0) -> CollisionObject:
    """A model as one collision object, `pose` in base_footprint. `lift` raises it (objects resting on a
    surface would otherwise touch it, and MoveIt counts a touch as a collision)."""
    co = CollisionObject()
    co.header.frame_id = FRAME
    co.id = obj_id
    co.pose = pose_msg(Pose((pose.position[0], pose.position[1], pose.position[2] + lift), pose.orientation))
    for p in parts:
        prim = SolidPrimitive()
        if p.kind == "box":
            prim.type, prim.dimensions = SolidPrimitive.BOX, list(p.size)
        elif p.kind == "cylinder":
            prim.type, prim.dimensions = SolidPrimitive.CYLINDER, [p.size[1], p.size[0]]  # height, radius
        else:
            prim.type, prim.dimensions = SolidPrimitive.SPHERE, [p.size[0]]
        co.primitives.append(prim)
        co.primitive_poses.append(pose_msg(Pose(p.offset)))
    co.operation = CollisionObject.ADD
    return co


class Arm:
    def __init__(self, node: Node) -> None:
        self.node = node
        self._ik = node.create_client(GetPositionIK, "/compute_ik")
        self._fk = node.create_client(GetPositionFK, "/compute_fk")
        self._validity = node.create_client(GetStateValidity, "/check_state_validity")
        self._cartesian = node.create_client(GetCartesianPath, "/compute_cartesian_path")
        self._scene = node.create_client(ApplyPlanningScene, "/apply_planning_scene")
        self._get_scene = node.create_client(GetPlanningScene, "/get_planning_scene")
        self._move = ActionClient(node, MoveGroup, "/move_action")
        self._execute = ActionClient(node, ExecuteTrajectory, "/execute_trajectory")
        self._gripper = ActionClient(node, FollowJointTrajectory, "/gripper_controller/follow_joint_trajectory")
        self._attacher = node.create_publisher(String, "/object_attacher/attach", 10)
        self.joints: dict[str, float] = {}
        node.create_subscription(JointState, "/joint_states", self._on_joints, 10)
        self._scene_ids: set[str] = set()
        self.attached: list[str] = []

    # --- plumbing ---------------------------------------------------------------------------

    def _on_joints(self, m: JointState) -> None:
        self.joints.update(zip(m.name, m.position))

    def _wait(self, future, timeout: float):
        rclpy.spin_until_future_complete(self.node, future, timeout_sec=timeout)
        return future.result() if future.done() else None

    def _call(self, client, request, timeout: float = 10.0, tries: int = 3):
        for _ in range(tries):
            if not client.wait_for_service(timeout_sec=timeout):
                continue
            reply = self._wait(client.call_async(request), timeout)
            if reply is not None:
                return reply
        self.node.get_logger().warn(f"no reply from {client.srv_name}")
        return None

    def _action(self, client: ActionClient, goal, timeout: float):
        if not client.wait_for_server(timeout_sec=10.0):
            self.node.get_logger().warn(f"{client._action_name} not available")
            return None
        handle = self._wait(client.send_goal_async(goal), 10.0)
        if handle is None or not handle.accepted:
            return None
        res = self._wait(handle.get_result_async(), timeout)
        if res is None:
            handle.cancel_goal_async()
        return res.result if res is not None else None

    def wait_for_joints(self, timeout: float = 10.0) -> bool:
        end = time.monotonic() + timeout
        while not self.joints and time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=0.1)
        return bool(self.joints)

    def state(self, joints: dict[str, float] | None = None, gripper: float | None = GRIPPER_OPEN) -> RobotState:
        """The current robot state (a diff, so attached objects stay), with `joints` and the gripper
        gap overridden (open by default: grasps are planned with the fingers open)."""
        rclpy.spin_once(self.node, timeout_sec=0.0)
        values = dict(self.joints)
        if joints:
            values.update(joints)
        if gripper is not None:
            values.update({j: gripper / 2 for j in GRIPPER_JOINTS})
        s = RobotState()
        s.is_diff = True
        s.joint_state.name = list(values)
        s.joint_state.position = [float(v) for v in values.values()]
        return s

    @staticmethod
    def joints_of(state: RobotState) -> dict[str, float]:
        return dict(zip(state.joint_state.name, state.joint_state.position))

    # --- planning scene -----------------------------------------------------------------------

    def set_scene(self, objects: list[CollisionObject]) -> bool:
        """Replace the collision objects added before with `objects` (an attached object is kept)."""
        scene = PlanningScene()
        scene.is_diff = True
        scene.robot_state.is_diff = True
        new = {o.id for o in objects}
        for old in self._scene_ids - new - set(self.attached):
            rm = CollisionObject()
            rm.header.frame_id = FRAME
            rm.id, rm.operation = old, CollisionObject.REMOVE
            scene.world.collision_objects.append(rm)
        scene.world.collision_objects.extend(o for o in objects if o.id not in self.attached)
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        if reply is not None and reply.success:
            self._scene_ids = new
            return True
        return False

    def attach(self, *objs: CollisionObject) -> bool:
        """Attach collision objects to the gripper, in MoveIt and in Gazebo (object_attacher): the grasped
        object first, then what stands on it (the tray's load).

        MoveIt moves the world object of the same id onto the gripper by itself (removing it from the
        world as well would fail the whole request). The objects count as attached even if the reply
        is lost, so that detach() always releases them."""
        scene = PlanningScene()
        scene.is_diff = True
        scene.robot_state.is_diff = True
        for obj in objs:
            aco = AttachedCollisionObject()
            aco.link_name = TIP
            aco.object = obj
            aco.object.operation = CollisionObject.ADD
            aco.touch_links = TOUCH_LINKS
            scene.robot_state.attached_collision_objects.append(aco)
        self.attached = [o.id for o in objs]
        self._attacher.publish(String(data=",".join(self.attached)))
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        return reply is not None and reply.success

    def _unattach(self) -> bool:
        """Take the attached objects off the gripper in MoveIt: they stay in the world where they are."""
        if not self.attached:
            return True
        scene = PlanningScene()
        scene.is_diff = True
        scene.robot_state.is_diff = True
        for obj_id in self.attached:
            aco = AttachedCollisionObject()
            aco.object.id, aco.object.operation = obj_id, CollisionObject.REMOVE
            scene.robot_state.attached_collision_objects.append(aco)
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        self.attached = []
        return reply is not None and reply.success

    def detach(self) -> bool:
        """Release the attached objects in Gazebo (they fall onto what is under them) and in MoveIt."""
        self._attacher.publish(String(data=""))
        return self._unattach()

    def current_state(self) -> RobotState | None:
        """The robot state as move_group has it, with the attached objects (for displaying a plan)."""
        req = GetPlanningScene.Request()
        req.components.components = (PlanningSceneComponents.ROBOT_STATE
                                     | PlanningSceneComponents.ROBOT_STATE_ATTACHED_OBJECTS)
        reply = self._call(self._get_scene, req)
        return reply.scene.robot_state if reply is not None else None

    def forget_attached(self) -> bool:
        """Take every attached object off the robot in MoveIt, also those this process does not know
        about (left by an earlier run)."""
        req = GetPlanningScene.Request()
        req.components.components = PlanningSceneComponents.ROBOT_STATE_ATTACHED_OBJECTS
        reply = self._call(self._get_scene, req)
        if reply is None:
            return False
        self.attached = [a.object.id for a in reply.scene.robot_state.attached_collision_objects]
        return self._unattach()

    def hand_to(self, link: str) -> bool:
        """Pass the attached objects to a Gazebo link (a person's): they follow it from now on."""
        self._attacher.publish(String(data=",".join(self.attached) + "@" + link))
        return self._unattach()

    # --- planning -----------------------------------------------------------------------------

    def ik(self, pose: Pose, start: RobotState, timeout: float = 0.5) -> RobotState | None:
        """A collision-free joint state with the grasping frame at `pose`, or None."""
        req = GetPositionIK.Request()
        r = req.ik_request
        r.group_name = GROUP
        r.robot_state = start
        r.avoid_collisions = True
        r.ik_link_name = TIP
        r.pose_stamped = PoseStamped()
        r.pose_stamped.header.frame_id = FRAME
        r.pose_stamped.pose = pose_msg(pose)
        r.timeout = Duration(sec=int(timeout), nanosec=int((timeout % 1) * 1e9))
        reply = self._call(self._ik, req, timeout=10.0)
        if reply is None or reply.error_code.val != MoveItErrorCodes.SUCCESS:
            return None
        sol = reply.solution
        sol.is_diff = True
        return sol

    def tip(self, state: RobotState | None = None) -> Pose | None:
        """Pose of the grasping frame in `state` (the current state by default)."""
        req = GetPositionFK.Request()
        req.header.frame_id = FRAME
        req.fk_link_names = [TIP]
        req.robot_state = state if state is not None else self.state(gripper=None)
        reply = self._call(self._fk, req)
        if reply is None or reply.error_code.val != MoveItErrorCodes.SUCCESS or not reply.pose_stamped:
            return None
        return pose_of(reply.pose_stamped[0].pose)

    def cartesian(self, start: RobotState, poses: list[Pose], speed: float = SPEED,
                  check: bool = True) -> tuple[RobotTrajectory | None, float]:
        """Straight-line motion of the grasping frame through `poses`: (trajectory, fraction achieved).
        With `check` (a path that will run), one that rolls the wrist over between two of its steps is
        refused (targets.follows); along a single segment, its part before the gripper leaves the segment
        is kept, with the fraction it covers (targets.on_segment)."""
        req = GetCartesianPath.Request()
        req.header.frame_id = FRAME
        req.start_state = start
        req.group_name = GROUP
        req.link_name = TIP
        req.waypoints = [pose_msg(p) for p in poses]
        req.max_step = 0.01
        req.jump_threshold = 0.0   # the absolute thresholds are ignored by Humble's move_group: see check
        req.avoid_collisions = True
        req.max_velocity_scaling_factor = speed
        req.max_acceleration_scaling_factor = speed
        reply = self._call(self._cartesian, req, timeout=15.0)
        if reply is None or reply.error_code.val != MoveItErrorCodes.SUCCESS:
            return None, 0.0
        if check and reply.fraction > 0.0:
            return self._checked(start, poses, reply.solution, reply.fraction)
        return reply.solution, reply.fraction

    def _checked(self, start: RobotState, poses: list[Pose], trajectory: RobotTrajectory,
                 fraction: float) -> tuple[RobotTrajectory | None, float]:
        """See cartesian."""
        here = self.tip(start)
        got = self._tips(trajectory)
        if here is None or got is None:
            return trajectory, fraction
        idx, tips = got
        if follows([here] + list(poses), [here] + tips):
            return trajectory, fraction
        if len(poses) != 1:
            return None, 0.0
        kept, progress = on_segment(here, poses[0], tips)
        if kept == 0:
            return None, 0.0
        jt = trajectory.joint_trajectory
        jt.points = jt.points[:idx[kept - 1] + 1]
        last = jt.points[-1]
        last.velocities = [0.0] * len(last.positions)
        last.accelerations = [0.0] * len(last.positions)
        return trajectory, min(fraction, progress)

    def _tips(self, trajectory: RobotTrajectory) -> tuple[list[int], list[Pose]] | None:
        """The gripper's poses (FK) at every other point of a trajectory and at its last (move_group
        resamples it every 0.1 s): (point indices, poses), or None if there are none or FK fails."""
        jt = trajectory.joint_trajectory
        if not jt.points:
            return None
        idx = list(range(1, len(jt.points), 2))
        if not idx or idx[-1] != len(jt.points) - 1:
            idx.append(len(jt.points) - 1)
        tips = []
        for i in idx:
            tip = self.tip(self.state(joints=dict(zip(jt.joint_names, jt.points[i].positions)), gripper=None))
            if tip is None:
                return None
            tips.append(tip)
        return idx, tips

    def up(self, start: RobotState, dz: float,
           at_least: float | None = None, allow: tuple[str, ...] = ()) -> tuple[list[RobotTrajectory], float] | None:
        """Straight up by `dz`: with the torso as far as it goes, then with the arm (each part checked, see
        cartesian). (The trajectories in order, how far up they go), or None if that is less than
        `at_least` (all of `dz` by default). `allow`: see torso_up."""
        at_least = dz - 0.005 if at_least is None else at_least
        joints = {**self.joints, **self.joints_of(start)}
        lift = max(0.0, min(dz, TORSO_MAX - joints.get("torso_lift_joint", TORSO_MAX)))
        out, state = [], start
        if lift >= 0.01:
            traj = self.torso_up(start, lift, allow)
            if traj is None:
                lift = 0.0
            else:
                end = dict(zip(traj.joint_trajectory.joint_names, traj.joint_trajectory.points[-1].positions))
                out.append(traj)
                state = self.state(joints={**self.joints_of(start), **end}, gripper=None)
        rest = dz - lift
        here = self.tip(state) if rest > 0.005 else None
        for _ in range(2 if here is not None else 0):   # KDL restarts at random: a second path may go further
            traj, fraction = self.cartesian(state, [Pose(add(here.position, (0, 0, rest)), here.orientation)])
            if traj is not None and lift + fraction * rest >= at_least:
                return out + [traj], lift + fraction * rest
        return (out, lift) if out and lift >= at_least else None

    def torso_up(self, start: RobotState, dz: float, allow: tuple[str, ...] = ()) -> RobotTrajectory | None:
        """Straight up by `dz` with the torso alone: everything above it rises, the gripper keeps its
        orientation and the wrist does not move (straight paths up from a wrist near its limits rolled it
        over). The trajectory is written here, not planned: OMPL refuses to start with the open gripper
        touching what it has just let go of. The raised state must be free of collisions, except with the
        objects in `allow`. None if the torso has not that much travel left."""
        joints = {**self.joints, **self.joints_of(start)}
        z = joints.get("torso_lift_joint")
        if z is None or z + dz > TORSO_MAX or not self.valid(self.state(joints={**self.joints_of(start),
                                                                               "torso_lift_joint": z + dz},
                                                                       gripper=None), allow):
            return None
        traj = RobotTrajectory()
        jt = traj.joint_trajectory
        jt.joint_names = ["torso_lift_joint"]
        duration = max(1.0, 1.5 * dz / TORSO_SPEED)
        for k in range(11):
            s = k / 10
            t = s * duration
            jt.points.append(JointTrajectoryPoint(
                positions=[z + dz * (3 * s * s - 2 * s ** 3)], velocities=[dz * 6 * s * (1 - s) / duration],
                time_from_start=Duration(sec=int(t), nanosec=int((t % 1) * 1e9))))
        return traj

    def valid(self, state: RobotState, allow: tuple[str, ...] = ()) -> bool:
        """`state` is free of collisions, except for contacts with the objects in `allow`."""
        req = GetStateValidity.Request()
        req.robot_state = state
        req.group_name = GROUP
        reply = self._call(self._validity, req)
        if reply is None:
            return False
        return reply.valid or all(c.contact_body_1 in allow or c.contact_body_2 in allow for c in reply.contacts)

    def _follows(self, start: RobotState, poses: list[Pose], trajectory: RobotTrajectory) -> bool:
        """The gripper's poses along the trajectory keep to the straight lines through `poses`
        (targets.follows)."""
        here = self.tip(start)
        got = self._tips(trajectory)
        return here is None or got is None or follows([here] + list(poses), [here] + got[1])

    def upright(self, start: RobotState, goal: Quat | None = None,
                tolerance: float = UPRIGHT_TOLERANCE) -> Constraints | None:
        """Path constraint that keeps a held object upright on the way from `start` to a gripper turned
        about the vertical (`goal`, base frame): the gripper may turn freely about its axis nearest the
        vertical (z in a side grasp, x in a grasp from above), and little about the other two
        (targets.upright_box)."""
        tip = self.tip(start)
        if tip is None:
            return None
        ref, tol = upright_box(tip.orientation, goal if goal is not None else tip.orientation, tolerance)
        oc = OrientationConstraint()
        oc.header.frame_id = FRAME
        oc.link_name = TIP
        oc.orientation = pose_msg(Pose(tip.position, ref)).orientation
        oc.absolute_x_axis_tolerance, oc.absolute_y_axis_tolerance, oc.absolute_z_axis_tolerance = tol
        if hasattr(OrientationConstraint, "ROTATION_VECTOR"):
            # Tolerances on the rotation vector, about the gripper's own axes (the Euler-angle default
            # would mix the free turn into the other two).
            oc.parameterization = OrientationConstraint.ROTATION_VECTOR
        oc.weight = 1.0
        c = Constraints()
        c.orientation_constraints = [oc]
        return c

    def plan(self, start: RobotState, goal: dict[str, float], planning_time: float = 5.0,
             path_constraints: Constraints | None = None) -> tuple[RobotTrajectory | None, float]:
        """OMPL plan to a joint goal of the arm and torso (plan only: move_group publishes it for RViz).
        Returns (trajectory, planning time)."""
        g = MoveGroup.Goal()
        r = g.request
        r.group_name = GROUP
        r.pipeline_id = "ompl"
        r.planner_id = "RRTConnectkConfigDefault"
        r.start_state = start
        r.num_planning_attempts = 2
        r.allowed_planning_time = planning_time
        r.max_velocity_scaling_factor = SPEED
        r.max_acceleration_scaling_factor = SPEED
        r.workspace_parameters.header.frame_id = FRAME
        r.workspace_parameters.min_corner.x = r.workspace_parameters.min_corner.y = -2.0
        r.workspace_parameters.min_corner.z = -0.5
        r.workspace_parameters.max_corner.x = r.workspace_parameters.max_corner.y = 2.0
        r.workspace_parameters.max_corner.z = 2.5
        c = Constraints()
        for name, value in goal.items():
            if name in GRIPPER_JOINTS:
                continue
            c.joint_constraints.append(JointConstraint(joint_name=name, position=float(value),
                                                       tolerance_above=0.005, tolerance_below=0.005, weight=1.0))
        r.goal_constraints = [c]
        if path_constraints is not None:
            r.path_constraints = path_constraints
        g.planning_options.plan_only = True
        res = self._action(self._move, g, timeout=planning_time * 3 + 20)
        if res is None or res.error_code.val != MoveItErrorCodes.SUCCESS:
            return None, 0.0
        return res.planned_trajectory, res.planning_time

    # --- execution ----------------------------------------------------------------------------

    def execute(self, trajectory: RobotTrajectory, timeout: float = 120.0) -> bool:
        res = self._action(self._execute, ExecuteTrajectory.Goal(trajectory=trajectory), timeout)
        return res is not None and res.error_code.val == MoveItErrorCodes.SUCCESS

    def gripper(self, gap: float, duration: float = 1.5) -> bool:
        g = FollowJointTrajectory.Goal()
        g.trajectory.joint_names = list(GRIPPER_JOINTS)
        pt = JointTrajectoryPoint()
        pt.positions = [max(0.0, min(gap, GRIPPER_OPEN)) / 2] * 2
        pt.time_from_start = Duration(sec=int(duration), nanosec=int((duration % 1) * 1e9))
        g.trajectory.points = [pt]
        res = self._action(self._gripper, g, timeout=duration * 4 + 10)
        return res is not None and res.error_code == FollowJointTrajectory.Result.SUCCESSFUL
