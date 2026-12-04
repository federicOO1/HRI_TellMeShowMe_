"""TIAGo's head: look at a point (the object before acting, the person when speaking).

The head controller takes a trajectory on /head_controller/joint_trajectory; the angles come from
targets.head_angles(), with the head's position from Gazebo (head_2_link) and the robot's heading.
"""
from __future__ import annotations

from builtin_interfaces.msg import Duration
from rclpy.node import Node
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

from simulation.grasps import Pose, Vec, q_yaw
from simulation.targets import head_angles

JOINTS = ("head_1_joint", "head_2_joint")
AHEAD = (0.0, -0.3)   # pan, tilt (rad): where the robot drives, a little down


class Head:
    def __init__(self, node: Node) -> None:
        self._pub = node.create_publisher(JointTrajectory, "/head_controller/joint_trajectory", 10)

    def turn(self, pan: float, tilt: float, seconds: float = 1.0) -> None:
        t = JointTrajectory()
        t.joint_names = list(JOINTS)
        p = JointTrajectoryPoint()
        p.positions = [float(pan), float(tilt)]
        p.time_from_start = Duration(sec=int(seconds), nanosec=int((seconds % 1) * 1e9))
        t.points = [p]
        self._pub.publish(t)

    def look_at(self, robot: Pose, head: Vec, target: Vec, seconds: float = 1.0) -> tuple[float, float]:
        """Turn the head (at world position `head`) of the robot at `robot` towards `target` (world)."""
        pan, tilt = head_angles(head, q_yaw(robot.orientation), target)
        self.turn(pan, tilt, seconds)
        return pan, tilt

    def ahead(self, seconds: float = 1.0) -> None:
        """Look where the robot drives: straight ahead, a little down."""
        self.turn(*AHEAD, seconds)
