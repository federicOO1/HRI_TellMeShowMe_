"""The ROS side of hrai_social (step 11), checked without ROS: the core stays free of ROS imports, and
the tablet turns typed lines into the messages the social node reads."""
from __future__ import annotations

import re
from pathlib import Path

from hrai_social.ros.tablet import parse

PACKAGE = Path(__file__).resolve().parents[1] / "hrai_social"
ROS_IMPORT = re.compile(r"^\s*(import|from)\s+(rclpy|nav2_simple_commander|moveit_msgs|std_msgs|simulation)\b", re.M)


def test_only_the_ros_package_imports_ros():
    for f in PACKAGE.rglob("*.py"):
        if f.relative_to(PACKAGE).parts[0] == "ros":
            continue
        assert not ROS_IMPORT.search(f.read_text(encoding="utf-8")), f"{f.relative_to(PACKAGE)} imports ROS"


def test_tablet_lines():
    assert parse("nonna: Bring me my mug") == {"speaker": "nonna", "text": "Bring me my mug"}
    assert parse("Luca: Bring me that cup -> red_mug") == {"speaker": "luca", "text": "Bring me that cup",
                                                           "pointing": "red_mug"}
    assert parse("nonna|luca @armchair: Give me the knife") == {
        "text": "Give me the knife", "voice": {"nonna": 0.5, "luca": 0.5}, "place": "armchair"}
    assert parse("/clock 16:30") == {"command": "clock", "time": "16:30"}
    assert parse("/reset") == {"command": "reset"}
    assert parse("hello there") is None
