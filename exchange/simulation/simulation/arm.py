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
                             MoveItErrorCodes, PlanningScene, RobotState, RobotTrajectory)
from moveit_msgs.srv import ApplyPlanningScene, GetCartesianPath, GetPositionFK, GetPositionIK
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState
from shape_msgs.msg import SolidPrimitive
from std_msgs.msg import String
from trajectory_msgs.msg import JointTrajectoryPoint

from simulation.grasps import Part, Pose

FRAME = "base_footprint"
GROUP = "arm_torso"
TIP = "gripper_grasping_frame"
GRIPPER_JOINTS = ("gripper_left_finger_joint", "gripper_right_finger_joint")
TOUCH_LINKS = ["gripper_link", "gripper_left_finger_link", "gripper_right_finger_link",
               "gripper_grasping_frame", "arm_tool_link", "arm_7_link"]
GRIPPER_OPEN = 0.09
SPEED = 0.4  # velocity and acceleration scaling of the arm's motions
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
        self._cartesian = node.create_client(GetCartesianPath, "/compute_cartesian_path")
        self._scene = node.create_client(ApplyPlanningScene, "/apply_planning_scene")
        self._move = ActionClient(node, MoveGroup, "/move_action")
        self._execute = ActionClient(node, ExecuteTrajectory, "/execute_trajectory")
        self._gripper = ActionClient(node, FollowJointTrajectory, "/gripper_controller/follow_joint_trajectory")
        self._attacher = node.create_publisher(String, "/object_attacher/attach", 10)
        self.joints: dict[str, float] = {}
        node.create_subscription(JointState, "/joint_states", self._on_joints, 10)
        self._scene_ids: set[str] = set()
        self.attached: str | None = None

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
        for old in self._scene_ids - new - {self.attached}:
            rm = CollisionObject()
            rm.header.frame_id = FRAME
            rm.id, rm.operation = old, CollisionObject.REMOVE
            scene.world.collision_objects.append(rm)
        scene.world.collision_objects.extend(o for o in objects if o.id != self.attached)
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        if reply is not None and reply.success:
            self._scene_ids = new
            return True
        return False

    def attach(self, obj: CollisionObject) -> bool:
        """Attach a collision object to the gripper, in MoveIt and in Gazebo (object_attacher).

        MoveIt moves the world object of the same id onto the gripper by itself (removing it from the
        world as well would fail the whole request). The object counts as attached even if the reply
        is lost, so that detach() always releases it."""
        scene = PlanningScene()
        scene.is_diff = True
        scene.robot_state.is_diff = True
        aco = AttachedCollisionObject()
        aco.link_name = TIP
        aco.object = obj
        aco.object.operation = CollisionObject.ADD
        aco.touch_links = TOUCH_LINKS
        scene.robot_state.attached_collision_objects.append(aco)
        self.attached = obj.id
        self._attacher.publish(String(data=obj.id))
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        return reply is not None and reply.success

    def detach(self, put_back: CollisionObject | None = None) -> bool:
        """Release the attached object in Gazebo and in MoveIt (MoveIt puts it back in the world where the
        gripper left it; `put_back` replaces it with its collision object at its new pose)."""
        self._attacher.publish(String(data=""))
        if self.attached is None:
            return True
        scene = PlanningScene()
        scene.is_diff = True
        scene.robot_state.is_diff = True
        aco = AttachedCollisionObject()
        aco.object.id, aco.object.operation = self.attached, CollisionObject.REMOVE
        scene.robot_state.attached_collision_objects.append(aco)
        if put_back is not None:
            scene.world.collision_objects.append(put_back)
        reply = self._call(self._scene, ApplyPlanningScene.Request(scene=scene))
        self.attached = None
        return reply is not None and reply.success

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

    def cartesian(self, start: RobotState, poses: list[Pose], speed: float = SPEED) -> tuple[RobotTrajectory | None, float]:
        """Straight-line motion of the grasping frame through `poses`: (trajectory, fraction achieved)."""
        req = GetCartesianPath.Request()
        req.header.frame_id = FRAME
        req.start_state = start
        req.group_name = GROUP
        req.link_name = TIP
        req.waypoints = [pose_msg(p) for p in poses]
        req.max_step = 0.01
        req.jump_threshold = 0.0
        req.avoid_collisions = True
        req.max_velocity_scaling_factor = speed
        req.max_acceleration_scaling_factor = speed
        reply = self._call(self._cartesian, req, timeout=15.0)
        if reply is None or reply.error_code.val != MoveItErrorCodes.SUCCESS:
            return None, 0.0
        return reply.solution, reply.fraction

    def plan(self, start: RobotState, goal: dict[str, float], planning_time: float = 5.0) -> tuple[RobotTrajectory | None, float]:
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
