#!/usr/bin/env python3
"""Nav2 round trip in home.world: dock -> table -> counter -> armchair -> dock (approach poses of scenario.py).

Run inside the container while nav.launch.py world_name:=home is up (and person_walker, if wanted):
    python3 tools/nav_round_trip.py                  # all four legs
    python3 tools/nav_round_trip.py kitchen_table    # only some legs

Per leg: Nav2 result, simulated time, final error vs the goal (ground truth), AMCL error vs ground truth,
and the closest distance between the robot and the walking person (centre to centre).
"""
import math
import sys

import rclpy
from gazebo_msgs.msg import ModelStates
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav2_simple_commander.robot_navigator import BasicNavigator

GOALS_ALL = [("kitchen_table", 3.95, 0.0, 0.0), ("kitchen_counter", 5.0, 1.95, math.pi / 2),
         ("armchair", -1.5, 0.8, 2.4), ("dock", 0.0, 0.0, 0.0)]
GOALS = [g for g in GOALS_ALL if g[0] in sys.argv[1:]] or GOALS_ALL
TIMEOUT = 180.0  # s of simulated time per leg


def yaw_of(q):
    return 2 * math.atan2(q.z, q.w)


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


rclpy.init()
nav = BasicNavigator()
state = {}


def on_models(m):
    for name, p in zip(m.name, m.pose):
        if name in ("tiago", "walking_person"):
            state[name] = (p.position.x, p.position.y, yaw_of(p.orientation))


def on_amcl(m):
    p = m.pose.pose
    state["amcl"] = (p.position.x, p.position.y, yaw_of(p.orientation))


nav.create_subscription(ModelStates, "/model_states", on_models, 10)
nav.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", on_amcl, 10)
nav.waitUntilNav2Active(localizer="amcl")


def now():
    return nav.get_clock().now().nanoseconds * 1e-9


for name, x, y, yaw in GOALS:
    goal = PoseStamped()
    goal.header.frame_id = "map"
    goal.header.stamp = nav.get_clock().now().to_msg()
    goal.pose.position.x, goal.pose.position.y = x, y
    goal.pose.orientation.z, goal.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    t0 = now()
    nav.goToPose(goal)
    closest = float("inf")
    while not nav.isTaskComplete():
        if "tiago" in state and "walking_person" in state:
            closest = min(closest, math.dist(state["tiago"][:2], state["walking_person"][:2]))
        if now() - t0 > TIMEOUT:
            nav.cancelTask()
    result = nav.getResult()
    gx, gy, gyaw = state["tiago"]
    ax, ay, ayaw = state.get("amcl", (float("nan"),) * 3)
    print(f"[nav] {name:16s} {str(result).split('.')[-1]:9s} in {now() - t0:5.1f}s sim | "
          f"goal error {math.hypot(gx - x, gy - y) * 100:4.1f} cm {math.degrees(abs(wrap(gyaw - yaw))):4.1f} deg | "
          f"amcl error {math.hypot(ax - gx, ay - gy) * 100:4.1f} cm {math.degrees(abs(wrap(ayaw - gyaw))):4.1f} deg | "
          f"closest to walker {closest:.2f} m", flush=True)

nav.destroy_node()
rclpy.shutdown()
