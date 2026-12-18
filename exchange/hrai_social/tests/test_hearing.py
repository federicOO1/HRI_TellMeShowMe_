"""Simulated speaker perception: voice, sound direction and the head camera (perception/hearing.py)."""
from __future__ import annotations

import math
import random

import pytest

from hrai_social.perception import Evidence, SpeakerEstimate
from hrai_social.perception.hearing import (describe, direction_evidence, face_evidence, head_target,
                                            measure_bearing, voice_evidence)
from hrai_social.scene.camera import Camera
from hrai_social.scene.world_file import default_world_path, load_world, walls


def test_voice_clear_and_unclear():
    rng = random.Random(0)
    v = voice_evidence("luca", ["nonna", "luca"], rng)
    assert v.source == "voice" and v.scores["luca"] == pytest.approx(0.85, abs=0.05) and v.scores["nonna"] < 0.25
    u = voice_evidence("luca", ["nonna", "luca"], rng, unclear=["nonna", "luca"])
    assert u.scores == {"nonna": 0.5, "luca": 0.5}


def test_bearing_error_is_bounded():
    rng = random.Random(1)
    for _ in range(200):
        b = measure_bearing((0, 0, 0), (1, 1, 0), rng)
        assert abs(b - math.pi / 4) <= math.radians(15) + 1e-9


def test_direction_wraps_and_counts_a_person_at_the_robot():
    people = {"nonna": (-2.2, -0.2, 0.0), "luca": (3.95, 0.1, 0.0), "other": (3.95, 3.0, 0.0)}
    e = direction_evidence((3.95, 0.0, 0.0), math.radians(179), people)
    assert e.scores["nonna"] == 1.0          # bearing ≈ −178°, 3° away across ±π
    assert e.scores["luca"] == 1.0           # 0.1 m from the robot
    assert e.scores["other"] == 0.0          # 90° away


@pytest.mark.skipif(not default_world_path().exists(), reason="simulation package not present")
def test_face_sees_through_the_door_not_the_wall():
    ws = walls(load_world(default_world_path()))
    cam = Camera.looking_at((0.5, 0.0, 1.2), (3.0, 0.0, 1.0))
    f = face_evidence(cam, {"luca": (3.0, 0.0, 0.0), "nonna": (3.0, 1.5, 0.0)}, ws)
    assert f.scores == {"luca": 1.0, "nonna": 0.0}
    assert face_evidence(Camera((0, 0, 1.2), math.pi, 0.0), {"luca": (3.0, 0.0, 0.0)}, []) is None


def test_head_target_and_describe():
    assert head_target((1.0, 2.0, 0.0), math.pi / 2) == pytest.approx((1.0, 4.0, 1.2))
    est = SpeakerEstimate("luca", 0.93, ("luca",), {"luca": 0.93, "nonna": 0.07})
    line = describe(Evidence("voice", {"luca": 0.85, "nonna": 0.15}), math.radians(-38),
                    Evidence("location", {"luca": 1.0, "nonna": 0.0}), Evidence("face", {"luca": 1.0, "nonna": 0.0}),
                    est)
    assert line == "heard: voice luca 0.85 · sound from 38° right → luca · face luca → luca (0.93)"
    unsure = SpeakerEstimate(None, 0.64, ("nonna", "luca"), {"nonna": 0.64, "luca": 0.64})
    assert describe(Evidence("voice", {"luca": 0.5, "nonna": 0.5}), None, None, None, unsure).endswith(
        "→ uncertain: nonna or luca (0.64)")
