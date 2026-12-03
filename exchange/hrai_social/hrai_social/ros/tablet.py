"""The tablet on the simulated robot: the console of `hrai_social.tablet` talking to the social node.

    ros2 run hrai_social tablet [options]                  (= python -m hrai_social.tablet --robot ros)

The session (dialogue, memory, rules, who speaks next) runs in the social node, with TIAGo in Gazebo;
the console sends it each typed line, exactly as with the mock robot, and shows what comes back. The
robot's sentences are shown and spoken as it says them, while it moves.

Topics (std_msgs/String, JSON):
  /hri/utterance     console -> node   {"id": 7, "line": "@luca Give me the bowl"}  (a plain string is a line too)
  /hri/reply         node -> console   {"id": 7, "heard": TurnRecord}  when the node starts acting on a line
                                       {"id": 7, "record": TurnRecord, "session": state}  when it is done
  /hri/tablet_state  node -> console   the session's state: who speaks next, gesture, names (latched)
  /hri/robot_says    RosRobot          {"to", "text"}: each sentence as the robot says it

rclpy is imported only when a RemoteSession is made, so the messages can be tested without ROS.
"""
from __future__ import annotations

import json
import sys
import threading
import time

from hrai_social.tablet.session import TurnRecord

UTTERANCE, REPLY, STATE, SAYS = "/hri/utterance", "/hri/reply", "/hri/tablet_state", "/hri/robot_says"


def request(rid: int, line: str) -> str:
    return json.dumps({"id": rid, "line": line}, ensure_ascii=False)


def read_request(data: str) -> tuple[int | None, str]:
    """(id, line) of a message on /hri/utterance; anything else is a line without id."""
    try:
        msg = json.loads(data)
    except json.JSONDecodeError:
        return None, data
    if isinstance(msg, dict) and "line" in msg:
        return msg.get("id"), str(msg["line"])
    return None, data


def reply(rid: int | None, record: TurnRecord | None, state: dict) -> str:
    return json.dumps({"id": rid, "record": record.to_json() if record is not None else None,
                       "session": state}, ensure_ascii=False)


def heard(rid: int | None, record: TurnRecord) -> str:
    return json.dumps({"id": rid, "heard": record.to_json()}, ensure_ascii=False)


def state_qos():
    from rclpy.qos import DurabilityPolicy, QoSProfile
    return QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class RemoteSession:
    """What the console needs from a TabletSession, served by the social node."""

    live = True

    def __init__(self, node_name: str = "hrai_tablet") -> None:
        import rclpy
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from std_msgs.msg import String

        if not rclpy.ok():
            rclpy.init()
        self._rclpy, self._String = rclpy, String
        self.node = Node(node_name)
        self._pub = self.node.create_publisher(String, UTTERANCE, 10)
        self.node.create_subscription(String, REPLY, self._on_reply, 10)
        self.node.create_subscription(String, SAYS, self._on_says, 10)
        self.node.create_subscription(String, STATE, lambda m: self._set_state(json.loads(m.data)), state_qos())
        self.speaker, self.pointing, self.unsure = "nonna", None, None
        self._names: dict[str, str] = {}
        self._state_seen = False
        self.on_heard = self.on_said = None
        self._cond = threading.Condition()
        self._next, self._waiting, self._result = 0, None, None
        # An executor of our own, so that close() can stop it before the node goes: destroying
        # a node while rclpy.spin waits on it aborts the process.
        self._executor = SingleThreadedExecutor()
        self._executor.add_node(self.node)
        self._spin = threading.Thread(target=self._executor.spin, daemon=True)
        self._spin.start()

    def wait_for_node(self, timeout: float | None = None) -> bool:
        """Until the social node listens and has said who speaks (it starts after Nav2 and MoveIt)."""
        t0 = time.monotonic()
        while not (self._state_seen and self._pub.get_subscription_count() > 0):
            if timeout is not None and time.monotonic() - t0 > timeout:
                return False
            time.sleep(0.2)
        return True

    def handle(self, line: str) -> TurnRecord | None:
        """Send a line and wait until the node has handled it (minutes, if the robot moves)."""
        line = line.strip()
        if not line:
            return None
        with self._cond:
            self._next += 1
            rid, self._waiting, self._result = self._next, self._next, None
        self._pub.publish(self._String(data=request(rid, line)))
        with self._cond:
            while self._result is None and self._rclpy.ok():
                self._cond.wait(0.5)
            result, self._waiting = self._result, None
        record = (result or {}).get("record")
        return TurnRecord(**record) if record else None

    def names(self) -> dict[str, str]:
        return dict(self._names)

    def snapshots(self) -> dict[str, dict]:
        out = {}
        for uid in self._names:
            rec = self.handle(f"/memory {uid}")
            if rec is not None and "snapshot" in rec.world:
                out[uid] = rec.world["snapshot"]
        return out

    def close(self) -> None:
        self._executor.shutdown(timeout_sec=2.0)
        self._spin.join(timeout=2.0)
        self.node.destroy_node()
        self._rclpy.try_shutdown()

    # --- callbacks (the spin thread) ----------------------------------------------------------

    def _set_state(self, state: dict) -> None:
        self.speaker = state.get("speaker", self.speaker)
        self.pointing = state.get("pointing")
        self.unsure = tuple(state["unsure"]) if state.get("unsure") is not None else None
        self._names = state.get("names", self._names)
        self._state_seen = True

    def _on_reply(self, msg) -> None:
        data = json.loads(msg.data)
        if data.get("session"):
            self._set_state(data["session"])
        if self._waiting is None or data.get("id") != self._waiting:
            return
        if "heard" in data:
            if self.on_heard is not None:
                self.on_heard(TurnRecord(**data["heard"]))
        elif "record" in data:
            with self._cond:
                self._result = data
                self._cond.notify_all()

    def _on_says(self, msg) -> None:
        if self._waiting is None or self.on_said is None:
            return
        text = json.loads(msg.data).get("text")
        if text:
            self.on_said(text)


def main(args=None) -> None:
    """`ros2 run hrai_social tablet`: the console with --robot ros."""
    from hrai_social.tablet.__main__ import main as console
    console(["--robot", "ros", *(sys.argv[1:] if args is None else args)])


if __name__ == "__main__":
    main()
