"""The ROS side of hrai_social (step 11), checked without ROS: the core stays free of ROS imports, and the
messages between the tablet and the social node carry a turn there and back."""
from __future__ import annotations

import json
import re
from pathlib import Path

from hrai_social.ros.tablet import heard, read_request, reply, request
from hrai_social.tablet import TabletSession, TurnRecord

PACKAGE = Path(__file__).resolve().parents[1] / "hrai_social"
ROS_IMPORT = re.compile(r"^\s*(import|from)\s+(rclpy|nav2_simple_commander|moveit_msgs|std_msgs|simulation)\b", re.M)


def test_only_the_ros_package_imports_ros():
    for f in PACKAGE.rglob("*.py"):
        if f.relative_to(PACKAGE).parts[0] == "ros":
            continue
        assert not ROS_IMPORT.search(f.read_text(encoding="utf-8")), f"{f.relative_to(PACKAGE)} imports ROS"


def test_the_ros_tablet_imports_ros_only_when_used():
    text = (PACKAGE / "ros" / "tablet.py").read_text(encoding="utf-8")
    top = [line for line in text.splitlines() if re.match(r"(import|from)\s", line)]
    assert not any(ROS_IMPORT.search(line) for line in top)


def test_requests_carry_the_typed_line():
    assert read_request(request(7, "@luca Give me the bowl")) == (7, "@luca Give me the bowl")
    assert read_request(request(8, "/point red_mug")) == (8, "/point red_mug")
    assert read_request("Bring me my mug") == (None, "Bring me my mug")   # ros2 topic pub, by hand
    assert read_request('{"text": "x"}') == (None, '{"text": "x"}')


def test_a_turn_goes_back_whole():
    s = TabletSession()
    first = []
    s.on_heard = first.append
    rec = s.handle("@luca Bring me that cup")
    back = json.loads(reply(3, rec, s.state()))
    assert back["id"] == 3 and TurnRecord(**back["record"]) == rec
    assert back["session"]["speaker"] == "nonna" and back["session"]["names"]["luca"] == "Luca"
    early = json.loads(heard(3, first[0]))
    assert TurnRecord(**early["heard"]).utterance == "Bring me that cup"
    assert json.loads(reply(4, None, s.state()))["record"] is None
