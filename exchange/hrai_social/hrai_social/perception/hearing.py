"""Who is speaking, perceived instead of declared: three simulated cues for perception/speaker_id.py.

With the option on (tablet --perceive-speaker, node parameter perceive_speaker), the speaker the tablet
declares is hidden ground truth, like Gazebo's poses. The robot gets:
- voice:     the true speaker scores about 0.85, the others share the rest (a seeded RNG adds a little
             noise); an unclear voice (/unsure) gives the candidates equal scores;
- location:  the sound's direction, the true bearing plus an error within ±15°; everyone within 25° of
             it counts (a person standing at the robot too);
- face:      the head turns toward the sound and the head camera (scene/camera.py, walls block) says
             who it sees; seeing nobody leaves the cue out rather than voting against anyone.
SpeakerIdentifier fuses them; describe() writes the line the inner state shows.
"""
from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence

from hrai_social.perception.speaker_id import Evidence, SpeakerEstimate
from hrai_social.scene.camera import Camera
from hrai_social.scene.poses import PERSON_HEIGHT
from hrai_social.scene.world_file import Box, Vec3

VOICE_TRUE = 0.85
DIRECTION_ERROR = math.radians(15)
DIRECTION_TOLERANCE = math.radians(25)
HEAD_DISTANCE = 2.0
HEAD_HEIGHT = 1.2
AT_ROBOT = 0.3      # m: a person this close to the robot is in every direction


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def _bearing(frm: Vec3, to: Vec3) -> float:
    return math.atan2(to[1] - frm[1], to[0] - frm[0])


def voice_evidence(speaker: str, users: Sequence[str], rng: random.Random,
                   unclear: Sequence[str] | None = None, noise: float = 0.05) -> Evidence:
    if unclear:
        share = 1.0 / len(unclear)
        return Evidence("voice", {u: (share if u in unclear else 0.0) for u in users})
    true = min(1.0, max(0.0, VOICE_TRUE + rng.uniform(-noise, noise)))
    others = [u for u in users if u != speaker]
    rest = (1.0 - true) / len(others) if others else 0.0
    return Evidence("voice", {u: (true if u == speaker else rest) for u in users})


def measure_bearing(robot: Vec3, speaker: Vec3, rng: random.Random) -> float:
    return _wrap(_bearing(robot, speaker) + rng.uniform(-DIRECTION_ERROR, DIRECTION_ERROR))


def direction_evidence(robot: Vec3, bearing: float, people: Mapping[str, Vec3],
                       tolerance: float = DIRECTION_TOLERANCE) -> Evidence:
    def heard_from(p: Vec3) -> bool:
        if math.dist(robot[:2], p[:2]) < AT_ROBOT:
            return True
        return abs(_wrap(_bearing(robot, p) - bearing)) <= tolerance
    return Evidence("location", {name: 1.0 if heard_from(p) else 0.0 for name, p in people.items()})


def head_target(robot: Vec3, bearing: float) -> Vec3:
    return (robot[0] + HEAD_DISTANCE * math.cos(bearing), robot[1] + HEAD_DISTANCE * math.sin(bearing), HEAD_HEIGHT)


def face_evidence(camera: Camera, people: Mapping[str, Vec3], walls: Iterable[Box]) -> Evidence | None:
    walls = list(walls)
    scores = {name: 1.0 if camera.sees((p[0], p[1], p[2] + PERSON_HEIGHT), walls) else 0.0
              for name, p in people.items()}
    return Evidence("face", scores) if any(scores.values()) else None


def _top(e: Evidence) -> str:
    return max(e.scores, key=e.scores.get)


def _ones(e: Evidence) -> str:
    return " or ".join(n for n, v in e.scores.items() if v >= 1.0) or "nobody"


def describe(voice: Evidence, bearing_rel: float | None, direction: Evidence | None, face: Evidence | None,
             estimate: SpeakerEstimate) -> str:
    """One line for the inner state; bearing_rel is the sound's bearing relative to the robot's heading."""
    if len(set(voice.scores.values())) == 1 or sorted(voice.scores.values())[-1] == sorted(voice.scores.values())[-2]:
        parts = ["voice unclear"]
    else:
        parts = [f"voice {_top(voice)} {voice.scores[_top(voice)]:.2f}"]
    if bearing_rel is not None and direction is not None:
        deg = round(math.degrees(bearing_rel))
        side = "ahead" if deg == 0 else f"{abs(deg)}° {'left' if deg > 0 else 'right'}"
        parts.append(f"sound from {side} → {_ones(direction)}")
    if face is not None:
        parts.append(f"face {_ones(face)}")
    if estimate.identified:
        result = f"{estimate.user_id} ({estimate.confidence:.2f})"
    else:
        result = f"uncertain: {' or '.join(estimate.plausible) or 'nobody'} ({estimate.confidence:.2f})"
    return "heard: " + " · ".join(parts) + " → " + result
