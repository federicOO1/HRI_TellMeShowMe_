"""Move `walking_person` back and forth across the living room of home.world.

The person crosses the path between the robot's dock and the kitchen door, so Nav2
has to avoid a moving obstacle (course requirement: path planning + obstacle avoidance).
A model is moved instead of a Gazebo <actor> because actors are invisible to the laser.

    ros2 run simulation person_walker
    ros2 run simulation person_walker --ros-args -p speed:=0.3 -p enabled:=false
    ros2 param set /person_walker enabled true      # start walking during the demo
"""
from __future__ import annotations

import math

import rclpy
from gazebo_msgs.msg import EntityState
from gazebo_msgs.srv import SetEntityState
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node


class PersonWalker(Node):
    def __init__(self) -> None:
        super().__init__("person_walker")
        self.declare_parameter("model", "walking_person")
        self.declare_parameter("x", 1.0)
        self.declare_parameter("y_min", -2.2)
        self.declare_parameter("y_max", 2.2)
        self.declare_parameter("speed", 0.4)   # m/s, slow walking
        self.declare_parameter("pause", 2.0)   # s at each end
        self.declare_parameter("enabled", True)
        self.declare_parameter("rate", 20.0)

        self._client = self.create_client(SetEntityState, "/set_entity_state")
        self._y = self.get_parameter("y_min").value
        self._direction = 1.0
        self._pause_left = 0.0
        self._dt = 1.0 / self.get_parameter("rate").value
        self.create_timer(self._dt, self._step)
        self.get_logger().info("waiting for /set_entity_state ...")

    def _step(self) -> None:
        if not self.get_parameter("enabled").value or not self._client.service_is_ready():
            return
        if self._pause_left > 0:
            self._pause_left -= self._dt
            return
        y_min = self.get_parameter("y_min").value
        y_max = self.get_parameter("y_max").value
        self._y += self._direction * self.get_parameter("speed").value * self._dt
        if not y_min <= self._y <= y_max:
            self._y = min(max(self._y, y_min), y_max)
            self._direction *= -1
            self._pause_left = self.get_parameter("pause").value
        self._send(self.get_parameter("x").value, self._y,
                   math.pi / 2 if self._direction > 0 else -math.pi / 2)

    def _send(self, x: float, y: float, yaw: float) -> None:
        state = EntityState()
        state.name = self.get_parameter("model").value
        state.reference_frame = "world"
        state.pose.position.x = x
        state.pose.position.y = y
        state.pose.orientation.z = math.sin(yaw / 2)
        state.pose.orientation.w = math.cos(yaw / 2)
        self._client.call_async(SetEntityState.Request(state=state))


def main() -> None:
    rclpy.init()
    node = PersonWalker()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass  # Ctrl+C or SIGTERM: rclpy's signal handler has already shut the context down
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
