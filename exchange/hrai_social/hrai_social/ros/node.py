"""The social layer driving the simulated TIAGo: the ROS node of step 11.

With `nav.launch.py world_name:=home` up:
    ros2 run hrai_social social_node      # this node
    ros2 run hrai_social tablet           # in another shell: type what people say

In, /hri/utterance (std_msgs/String, JSON), one per line typed on the tablet:
    {"speaker": "nonna", "text": "Bring me my mug"}
    {"speaker": "luca", "text": "Bring me that cup", "pointing": "red_mug"}
    {"voice": {"nonna": 0.5, "luca": 0.5}, "place": "armchair", "text": "Give me the knife"}
        (who speaks is unclear: speaker identification fuses the voice scores with who is at that place)
    {"command": "reset"}                  objects back in place, a new symbolic world (memory is kept)
    {"command": "clock", "time": "16:30"} the time of day the robot believes it is (family rules)

Out, /hri/reply (std_msgs/String, JSON): what was heard, what the robot said, the inner state (events of
the dialogue manager: speaker, reference, rule layer, gate, trust...), and the dialogue state. RosRobot
publishes the preview for RViz and what the robot says (see hrai_social/ros/robot.py).

Parameters: memory_db (SQLite file; empty: a fresh memory with the family's seeded history at each
start), reset (put the objects back at start, default true).

Utterances are queued and handled one at a time, in the main loop: while the robot moves, the next ones
wait (a "stop" during a motion is handled when the motion ends).
"""
from __future__ import annotations

import json
from collections import deque
from datetime import time as daytime

import rclpy
from nav2_simple_commander.robot_navigator import BasicNavigator
from std_msgs.msg import String

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory
from hrai_social.perception import Evidence, SpeakerIdentifier, location_evidence
from hrai_social.reasoning import DialogueManager
from hrai_social.ros.robot import RosRobot
from hrai_social.scenario import build_history, build_norms, build_users, build_world


class SocialNode:
    def __init__(self) -> None:
        self.node = BasicNavigator("hrai_social")
        self.node.declare_parameter("memory_db", "")
        self.node.declare_parameter("reset", True)
        path = self.node.get_parameter("memory_db").value or ":memory:"
        self.memory = Memory.open(path, seed_users=build_users().values())
        if path == ":memory:" or self._fresh():
            for ep in build_history():
                self.memory.episodes.add(ep)
        self.rules = RuleLayer(self.memory.profiles.users, build_norms())
        self.robot = RosRobot(build_world(), self.node)
        self.dialogue = DialogueManager(self.robot, self.memory, self.rules)
        self.ids = SpeakerIdentifier(self.memory.profiles.users)
        self.inbox: deque[str] = deque()
        self.node.create_subscription(String, "/hri/utterance", lambda m: self.inbox.append(m.data), 10)
        self._reply = self.node.create_publisher(String, "/hri/reply", 10)

    def _fresh(self) -> bool:
        return not any(self.memory.episodes.recent(u, 1) for u in self.memory.profiles.users)

    def run(self) -> None:
        log = self.node.get_logger()
        log.info("waiting for Nav2, the arm and Gazebo")
        if not self.robot.start(reset=self.node.get_parameter("reset").value):
            log.warn("the arm could not be tucked: check the robot in Gazebo")
        log.info("ready: listening on /hri/utterance")
        self._publish({"said": [], "events": ["ready"], "state": "idle"})
        while rclpy.ok():
            rclpy.spin_once(self.node, timeout_sec=0.1)
            while self.inbox:
                self.handle(self.inbox.popleft())

    def handle(self, data: str) -> None:
        try:
            msg = json.loads(data)
        except json.JSONDecodeError:
            msg = {"speaker": "", "text": data}
        if "command" in msg:
            self._command(msg)
            return
        text = str(msg.get("text", "")).strip()
        if not text:
            return
        pointing = msg.get("pointing") or None
        if "voice" in msg:
            world = self.robot.world
            evidence = [Evidence("voice", {k: float(v) for k, v in msg["voice"].items()})]
            if msg.get("place") in world.places:
                evidence.append(location_evidence(world, msg["place"]))
            speaker = self.ids.identify(evidence)
            who = "someone"
        else:
            speaker = who = str(msg.get("speaker", "")).strip().lower()
        try:
            reply = self.dialogue.hear(text, speaker, pointing)
        except Exception as err:  # keep the node alive; the tablet shows what went wrong
            self.node.get_logger().error(f"while handling {text!r}: {err!r}")
            self._publish({"heard": text, "speaker": who, "said": [], "events": [f"error: {err}"], "state": "idle"})
            return
        trust = {uid: round(u.trust, 2) for uid, u in self.memory.profiles.users.items()}
        self._publish({"heard": text, "speaker": who, "pointing": pointing, "said": reply.said,
                       "events": reply.events, "state": reply.state.value, "trust": trust,
                       "holding": self.robot.world.holding, "robot_place": self.robot.world.robot_place})

    def _command(self, msg: dict) -> None:
        cmd = msg["command"]
        if cmd == "reset":
            ok = self.robot.reset(build_world())
            self.dialogue = DialogueManager(self.robot, self.memory, self.rules)
            self._publish({"said": [], "events": [f"reset ({'ok' if ok else 'arm not tucked'})"], "state": "idle"})
        elif cmd == "clock":
            h, m = (int(v) for v in str(msg.get("time", "10:00")).split(":"))
            self.robot.world.clock = daytime(h, m)
            self._publish({"said": [], "events": [f"clock {h:02d}:{m:02d}"], "state": "idle"})
        else:
            self._publish({"said": [], "events": [f"unknown command {cmd!r}"], "state": "idle"})

    def _publish(self, payload: dict) -> None:
        self._reply.publish(String(data=json.dumps(payload)))


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SocialNode()
    try:
        node.run()
    except KeyboardInterrupt:
        pass
    finally:
        node.memory.close()
        node.node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
