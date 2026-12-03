"""The "tablet" of the simulation: type what people say to the robot, read what it answers.

    ros2 run hrai_social tablet

One line per utterance:
    nonna: Bring me my mug
    luca: Bring me that cup -> red_mug           Luca points at the red mug
    nonna|luca @armchair: Give me the knife      an unclear voice (Nonna or Luca), from the armchair
    /reset    /clock 16:30    /quit

It publishes on /hri/utterance and prints /hri/reply (what the robot says, and its inner state).
"""
from __future__ import annotations

import json
import re
import sys
import threading

LINE =re.compile(r"^\s*(?P<who>[\w|]+)\s*(?:@(?P<place>\w+))?\s*:\s*(?P<text>.+?)\s*(?:->\s*(?P<point>\w+))?\s*$")


def parse(line: str) -> dict | None:
    """A typed line -> the JSON message of /hri/utterance (None if it is not one)."""
    line = line.strip()
    if line.startswith("/"):
        cmd, _, arg = line[1:].partition(" ")
        if cmd == "clock":
            return {"command": "clock", "time": arg.strip()}
        return {"command": cmd}
    m = LINE.match(line)
    if not m:
        return None
    who = m["who"].lower()
    msg: dict = {"text": m["text"]}
    if "|" in who:
        names = [w for w in who.split("|") if w]
        msg["voice"] = {w: 1.0 / len(names) for w in names}
        if m["place"]:
            msg["place"] = m["place"]
    else:
        msg["speaker"] = who
    if m["point"]:
        msg["pointing"] = m["point"]
    return msg


def show(data: str) -> None:
    r = json.loads(data)
    for line in r.get("said", []):
        print(f"  [TIAGo]  {line}")
    for e in r.get("events", []):
        print(f"           · {e}")
    extra = []
    if r.get("trust"):
        extra.append("trust " + ", ".join(f"{k} {v:.2f}" for k, v in r["trust"].items()))
    if "holding" in r:
        extra.append(f"holding {r['holding'] or 'nothing'}")
    if r.get("robot_place") is not None:
        extra.append(f"at {r['robot_place'] or 'no place'}")
    if r.get("state") and r["state"] != "idle":
        extra.append(f"waiting: {r['state']}")
    if extra:
        print("           (" + "; ".join(extra) + ")")
    print("> ", end="", flush=True)


def main(args=None) -> None:
    import rclpy  # here, so that parse() can be tested without ROS
    from rclpy.node import Node
    from std_msgs.msg import String

    rclpy.init(args=args)
    node = Node("hrai_tablet")
    pub = node.create_publisher(String, "/hri/utterance", 10)
    node.create_subscription(String, "/hri/reply", lambda m: show(m.data), 10)
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()
    print(__doc__.split("\n\n")[2] if len(__doc__.split("\n\n")) > 2 else "")
    print("> ", end="", flush=True)
    try:
        for line in sys.stdin:
            if line.strip() in ("/quit", "/exit"):
                break
            msg = parse(line)
            if msg is None:
                if line.strip():
                    print("  (who: what they say  -- e.g. nonna: Bring me my mug)")
                print("> ", end="", flush=True)
                continue
            pub.publish(String(data=json.dumps(msg)))
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
