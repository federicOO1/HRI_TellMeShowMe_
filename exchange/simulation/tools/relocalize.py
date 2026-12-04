#!/usr/bin/env python3
"""Give AMCL the robot's true pose (from Gazebo) as its initial pose.

After many drives AMCL can drift along the flat (4 December: 19 cm along x at the kitchen table, so every
drive there stopped 10 cm past its approach pose). Run it inside the container before a long run or the
video, with the robot standing still:
    python3 tools/relocalize.py
"""
import math
import sys
from pathlib import Path

import rclpy
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from simulation.grasps import q_yaw  # noqa: E402
from simulation.manipulation import Manipulator  # noqa: E402

rclpy.init()
nav = BasicNavigator("relocalize")
m = Manipulator(nav)
m.wait_ready()
m.spin(1.0)
r = m.robot()
p = PoseStamped()
p.header.frame_id = "map"
p.header.stamp = nav.get_clock().now().to_msg()
p.pose.position.x, p.pose.position.y = r.position[0], r.position[1]
(p.pose.orientation.x, p.pose.orientation.y, p.pose.orientation.z, p.pose.orientation.w) = r.orientation
for _ in range(3):
    nav.setInitialPose(p)
    m.spin(1.0)
print(f"AMCL's pose set to {r.position[0]:.2f}, {r.position[1]:.2f}, yaw {math.degrees(q_yaw(r.orientation)):.0f} deg",
      flush=True)
rclpy.shutdown()
