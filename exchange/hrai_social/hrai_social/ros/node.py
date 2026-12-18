"""The social layer driving the simulated TIAGo: the ROS node of step 11.

With `nav.launch.py world_name:=home` up:
    ros2 run hrai_social social_node      # this node
    ros2 run hrai_social tablet           # in another shell: the tablet (python -m hrai_social.tablet --robot ros)

The node runs the tablet's session (hrai_social/tablet/session.py: dialogue, memory, rules, who speaks
next) with RosRobot instead of the mock. It reads the lines typed on the tablet, as they are typed:
    Bring me my mug        @luca Give me the bowl        /point red_mug        /unsure        /time 16:30
    /as luca   /move luca armchair   /where   /who   /memory nonna   /reset (objects back in Gazebo)
and answers with the turn's record (what the robot said, its inner state). The messages are in
hrai_social/ros/tablet.py. RosRobot publishes the preview for RViz and each sentence as the robot says
it (see hrai_social/ros/robot.py). The scene graph (what the head camera sees, hrai_social/scene/) goes to
/hri/scene_graph after every line and once a second (hrai_social/ros/scene.py).

Parameters: memory_db (SQLite file, kept between runs; empty: a fresh memory with the family's seeded
history at each start), reset (put the objects back at start, default true), perceive_speaker (the robot
works out who speaks from simulated voice, sound direction and its head camera; default false), llm (off, replay or live:
the LLM fallback parser of reasoning/llm.py; default $HRAI_LLM, else off). $HRAI_LLM_HOST says where
Ollama listens: from the simulation's container under Docker Desktop (Windows, Ollama in WSL) it is
http://host.docker.internal:11434, not 127.0.0.1.

Lines are queued and handled one at a time, in the main loop: while the robot moves, the next ones wait
(a "stop" during a motion is handled when the motion ends).
"""
from __future__ import annotations

import json
import os
from collections import deque

import rclpy
from nav2_simple_commander.robot_navigator import BasicNavigator
from std_msgs.msg import String

from hrai_social.reasoning import llm as llm_parser
from hrai_social.ros.robot import RosRobot
from hrai_social.ros.scene import SCENE_GRAPH, RosPoses, to_markers
from hrai_social.ros.tablet import REPLY, STATE, UTTERANCE, heard, read_request, reply, state_qos
from hrai_social.scenario import build_world
from hrai_social.scene.render import marker_specs
from hrai_social.tablet.session import TabletSession, TurnRecord
from simulation.manipulation import world_file
from visualization_msgs.msg import MarkerArray


class SocialNode:
    def __init__(self) -> None:
        self.node = BasicNavigator("hrai_social")
        self.node.declare_parameter("memory_db", "")
        self.node.declare_parameter("reset", True)
        self.node.declare_parameter("llm", os.environ.get("HRAI_LLM", "off"))
        self.node.declare_parameter("perceive_speaker", False)
        self.robot = RosRobot(build_world(), self.node)
        self.session = TabletSession(robot=self.robot, db=self.node.get_parameter("memory_db").value or ":memory:",
                                     llm=llm_parser.make(self.node.get_parameter("llm").value),
                                     poses=RosPoses(self.robot), world_path=world_file(),
                                     perceive_speaker=bool(self.node.get_parameter("perceive_speaker").value))
        self.session.on_heard = self._heard
        self.inbox: deque[str] = deque()
        self._current: int | None = None
        self.node.create_subscription(String, UTTERANCE, lambda m: self.inbox.append(m.data), 10)
        self._reply = self.node.create_publisher(String, REPLY, 10)
        self._state = self.node.create_publisher(String, STATE, state_qos())
        self._scene = self.node.create_publisher(MarkerArray, SCENE_GRAPH, 10)
        self.node.create_timer(1.0, self._publish_scene)   # also during motions: the manipulator spins the node

    def run(self) -> None:
        log = self.node.get_logger()
        log.info("waiting for Nav2, the arm and Gazebo")
        if not self.robot.start(reset=self.node.get_parameter("reset").value):
            log.warn("the arm could not be tucked: check the robot in Gazebo")
        self._publish_state()
        log.info(f"ready: listening on {UTTERANCE}")
        while rclpy.ok():
            rclpy.spin_once(self.node, timeout_sec=0.1)
            while self.inbox:
                self.handle(self.inbox.popleft())

    def handle(self, data: str) -> None:
        self._current, line = read_request(data)
        self.node.get_logger().info(f"tablet: {line}")
        try:
            rec = self.session.handle(line)
        except Exception as err:  # keep the node alive; the tablet shows what went wrong
            self.node.get_logger().error(f"while handling {line!r}: {err!r}")
            rec = TurnRecord("command", line, output=[f"error: {err!r}"], events=[f"error: {err!r}"])
        self._reply.publish(String(data=reply(self._current, rec, self.session.state())))
        self._publish_state()
        self._publish_scene()
        self._current = None

    def _heard(self, rec: TurnRecord) -> None:
        self._reply.publish(String(data=heard(self._current, rec)))

    def _publish_state(self) -> None:
        self._state.publish(String(data=json.dumps(self.session.state())))

    def _publish_scene(self) -> None:
        """The graph as the head camera sees it now (the timer refreshes it between lines too)."""
        if self.session.scene is None:
            return
        try:
            self.session.update_scene()
            graph = self.session.scene.graph
            self._scene.publish(to_markers(marker_specs(graph), self.node.get_clock().now().to_msg()))
        except Exception as err:  # the graph is a view: never let it stop the node
            self.node.get_logger().warn(f"scene graph: {err!r}", throttle_duration_sec=10.0)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SocialNode()
    try:
        node.run()
    except KeyboardInterrupt:
        pass
    finally:
        node.session.close()
        node.node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
