"""Keep a grasped object in TIAGo's gripper (Gazebo), the fallback of the proposal for a link attacher.

Grasping by friction in Gazebo is unreliable, so when the gripper closes the object is attached: from
then on it follows `tiago::arm_7_link` (the gripper's link in Gazebo) with the offset it had at that
moment. Each /link_states message (20 Hz) moves it there with /set_entity_state, with the link's
velocity, and its gravity is switched off (gazebo_ros_properties) so it does not sag in between.

    ros2 run simulation object_attacher
    ros2 topic pub --once /object_attacher/attach std_msgs/msg/String "{data: blue_mug}"   # attach
    ros2 topic pub --once /object_attacher/attach std_msgs/msg/String "{data: ''}"         # release

The attached model (empty if none) is published on /object_attacher/attached (latched).
"""
from __future__ import annotations

import time

import rclpy
from gazebo_msgs.msg import EntityState, LinkStates, ModelStates
from gazebo_msgs.srv import GetLinkProperties, SetEntityState, SetLinkProperties
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

from simulation.grasps import Pose, add


def _pose(p) -> Pose:
    return Pose((p.position.x, p.position.y, p.position.z),
                (p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class ObjectAttacher(Node):
    def __init__(self) -> None:
        super().__init__("object_attacher")
        self.set_parameters([Parameter("use_sim_time", Parameter.Type.BOOL, True)])
        self.declare_parameter("link", "tiago::arm_7_link")
        self._link = self.get_parameter("link").value
        self._set_state = self.create_client(SetEntityState, "/set_entity_state")
        self._get_props = self.create_client(GetLinkProperties, "/get_link_properties")
        self._set_props = self.create_client(SetLinkProperties, "/set_link_properties")
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self._status = self.create_publisher(String, "/object_attacher/attached", latched)
        self.create_subscription(String, "/object_attacher/attach", self._on_command, 10)
        self.create_subscription(ModelStates, "/model_states", self._on_models, 10)
        self.create_subscription(LinkStates, "/link_states", self._on_links, 10)
        self._models: dict[str, Pose] = {}
        self._attached: str | None = None
        self._offset: Pose | None = None   # object pose in the link frame
        self._pending = None
        self._pending_since = 0.0
        self._status.publish(String(data=""))

    def _on_models(self, m: ModelStates) -> None:
        self._models = {n: _pose(p) for n, p in zip(m.name, m.pose)}

    def _link_state(self, m: LinkStates):
        if self._link in m.name:
            i = m.name.index(self._link)
            return _pose(m.pose[i]), m.twist[i]
        return None, None

    def _on_command(self, msg: String) -> None:
        name = msg.data.strip()
        if self._attached:
            self._release()
        if name:
            if name not in self._models:
                self.get_logger().error(f"no model '{name}' in Gazebo")
            else:
                self._attached, self._offset = name, None   # the offset is taken at the next /link_states
                self._gravity(name, False)
                self.get_logger().info(f"attached {name}")
        self._status.publish(String(data=self._attached or ""))

    def _release(self) -> None:
        name = self._attached
        self._attached, self._offset = None, None
        self._gravity(name, True)
        if name in self._models:   # let it go at rest
            self._send(name, self._models[name], None)
        self.get_logger().info(f"released {name}")

    def _gravity(self, model: str, on: bool) -> None:
        """Switch gravity of the model's link (all graspable objects of home.world have one link, `link`)."""
        link = f"{model}::link"
        if not self._get_props.wait_for_service(timeout_sec=2.0):
            self.get_logger().warn("/get_link_properties not available: is gazebo_ros_properties in the world?")
            return
        get = self._get_props.call_async(GetLinkProperties.Request(link_name=link))

        def then(f):
            p = f.result()
            if p is None or not p.success:
                self.get_logger().warn(f"cannot read the properties of {link}")
                return
            req = SetLinkProperties.Request(link_name=link, com=p.com, gravity_mode=on, mass=p.mass,
                                            ixx=p.ixx, ixy=p.ixy, ixz=p.ixz, iyy=p.iyy, iyz=p.iyz, izz=p.izz)
            self._set_props.call_async(req)

        get.add_done_callback(then)

    def _on_links(self, m: LinkStates) -> None:
        if not self._attached or self._attached not in self._models:
            return
        link, twist = self._link_state(m)
        if link is None:
            return
        if self._offset is None:
            self._offset = link.inverse() * self._models[self._attached]
            return
        if self._pending is not None and not self._pending.done() and time.monotonic() - self._pending_since < 0.5:
            return  # the previous update has not been answered yet (a lost reply is given up after 0.5 s)
        target = link * self._offset
        w = (twist.angular.x, twist.angular.y, twist.angular.z)
        r = add(target.position, link.position, -1)
        v = add((twist.linear.x, twist.linear.y, twist.linear.z), _cross(w, r))
        self._send(self._attached, target, (v, w))

    def _send(self, name: str, pose: Pose, velocity) -> None:
        s = EntityState()
        s.name = name
        s.reference_frame = "world"
        s.pose.position.x, s.pose.position.y, s.pose.position.z = pose.position
        (s.pose.orientation.x, s.pose.orientation.y,
         s.pose.orientation.z, s.pose.orientation.w) = pose.orientation
        if velocity is not None:
            (s.twist.linear.x, s.twist.linear.y, s.twist.linear.z), (s.twist.angular.x, s.twist.angular.y,
                                                                    s.twist.angular.z) = velocity
        self._pending = self._set_state.call_async(SetEntityState.Request(state=s))
        self._pending_since = time.monotonic()


def main() -> None:
    rclpy.init()
    node = ObjectAttacher()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
