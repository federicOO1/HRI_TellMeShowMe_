#!/usr/bin/env python3
"""Compare the base's wheel odometry with Gazebo's ground truth, for a pure rotation and a straight drive.

Run inside the container with TIAGo up and room around it (the multipliers in scripts/calibrate_base.sh
come from this test):
    python3 tools/odom_check.py [--w 0.5] [--v 0.25] [--secs 4] [--topic /cmd_vel]
"""
import argparse
import math

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node

ap = argparse.ArgumentParser()
ap.add_argument("--w", type=float, default=0.5)
ap.add_argument("--v", type=float, default=0.25)
ap.add_argument("--secs", type=float, default=4.0)
ap.add_argument("--topic", default="/cmd_vel")
args = ap.parse_args()

rclpy.init()
node = Node("odom_test", parameter_overrides=[rclpy.parameter.Parameter("use_sim_time", value=True)])
pub = node.create_publisher(Twist, args.topic, 10)
st = {}


def cb(key):
    def f(m):
        p, q = m.pose.pose.position, m.pose.pose.orientation
        st[key] = (p.x, p.y, 2 * math.atan2(q.z, q.w), m.header.stamp.sec + m.header.stamp.nanosec * 1e-9)
    return f


node.create_subscription(Odometry, "/mobile_base_controller/odom", cb("odom"), 10)
node.create_subscription(Odometry, "/ground_truth_odom", cb("gt"), 10)
while len(st) < 2:
    rclpy.spin_once(node, timeout_sec=0.1)


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def run(v, w, label):
    a0, b0 = st["odom"], st["gt"]
    t0, yo, yg, lo, lg = b0[3], a0[2], b0[2], 0.0, 0.0
    tw = Twist()
    tw.linear.x, tw.angular.z = v, w
    while st["gt"][3] - t0 < args.secs:
        pub.publish(tw)
        rclpy.spin_once(node, timeout_sec=0.05)
        lo += abs(wrap(st["odom"][2] - yo)); yo = st["odom"][2]
        lg += abs(wrap(st["gt"][2] - yg)); yg = st["gt"][2]
    for _ in range(20):
        pub.publish(Twist())
        rclpy.spin_once(node, timeout_sec=0.05)
    a1, b1 = st["odom"], st["gt"]
    do = math.hypot(a1[0] - a0[0], a1[1] - a0[1])
    dg = math.hypot(b1[0] - b0[0], b1[1] - b0[1])
    print(f"[{label}] cmd v={v} w={w} for {args.secs}s sim: expected dist {v * args.secs:.2f} m, rot {math.degrees(w * args.secs):.0f} deg | "
          f"odom dist {do:.3f} m rot {math.degrees(lo):.1f} deg | truth dist {dg:.3f} m rot {math.degrees(lg):.1f} deg")


run(0.0, args.w, "rotate")
run(0.0, -args.w, "rotate back")
run(args.v, 0.0, "forward")
run(-args.v, 0.0, "backward")
node.destroy_node()
rclpy.shutdown()
