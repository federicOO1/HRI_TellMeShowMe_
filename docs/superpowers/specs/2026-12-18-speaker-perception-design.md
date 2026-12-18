# Simulated speaker perception: who speaks, from voice, sound direction and the head camera

Status: approved 18 December 2026. Branch `speaker-perception`, from `scene-graph`.

## Intent

Today the tablet tells the robot who speaks (`/as luca`, `@luca ...`) and the robot believes it; `/unsure` is the only way to make it uncertain. Iocchi's HRI-5 asks for multimodal social signal processing. With this option the declared speaker becomes hidden ground truth, like Gazebo's poses: the robot estimates who speaks from three simulated cues and fuses them with the existing `SpeakerIdentifier` (`perception/speaker_id.py`). Uncertainty then comes from the situation (two people in the same direction, an unclear voice, nobody in view), and the inner state shows how the robot decided. It is for the video and the report.

## Goals

- Option, off by default: tablet `--perceive-speaker` (mock robot) and social node parameter `perceive_speaker` (ROS). With it off, behaviour is byte-for-byte today's.
- Three simulated cues per utterance:
  - **voice:** the true speaker scores 0.85, the others share the rest, plus small noise from a seeded RNG (same session, same numbers). `/unsure [names]` means an unclear voice: the named candidates (default Nonna and Luca) get equal scores (0.5 each), no noise.
  - **sound direction:** the bearing from the robot to the true speaker (ground-truth positions from the scene graph's `PoseSource`), plus an error drawn uniformly in ±15°. Location evidence: 1.0 for every person whose bearing is within 25° of the measured one, 0.0 for the others (25° = the 15° error plus 10°, so the true speaker always counts and so does anyone within 10° of them, whatever the error drawn).
  - **face:** the robot turns its head to the measured direction (`look_at` a point, see below); the head camera (`scene/camera.py`, walls block) gives 1.0 to every person it sees, 0.0 to the others. If it sees nobody, the face cue is left out (it does not vote against anyone).
- Fusion with the existing `SpeakerIdentifier` and its thresholds (accept 0.75, margin 0.2); the estimate goes to `DialogueManager.hear` as today's `/unsure` estimate does. The dialogue already applies the conservative profile and asks "Who is asking?" when uncertain.
- One line first in the turn's events, e.g. `heard: voice luca 0.85 · sound from 38° right → luca · face luca → luca (0.93)`; it is in the inner view and the turn log.

## Non-goals

- No real speaker recognition from the microphone (the same person voices both characters); no real sound localization.
- No change to the dialogue, rules, memory, preview, validation or video script defaults.
- `@name` and `/as` keep saying who speaks; with the option they set the hidden truth only.

## Anti-goals

- With the option off, the 376 tests and the validation numbers change.
- The robot identifies someone it could not perceive in principle: the face cue must respect walls and the field of view; the direction cue uses real positions.

## Constraints

- Pure Python outside `hrai_social/ros/`; reuse `PoseSource` (`MockPoses`, `RosPoses`) and `Camera`.
- Without `home.world` (no scene models) the option falls back to voice only, and says so once.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Option, off by default; used in the demo and the video | Tests and validation untouched; by default the robot still "knows" who speaks |
| B | Always on | More honest everywhere; tests and validation to realign, numbers may change |

## Design decisions

- Turning to the sound: the measured bearing gives a head target point (2 m along it, 1.2 m high). Both backends get a `look_toward(point)` method, outside the `RobotAPI` protocol (the session calls it when the robot has it): `MockRobot` stores the point as its gaze and `MockPoses.camera()` points at it; `RosRobot` turns the head with the existing `Head.look_at(base, head_position, point)` and waits until it is there (`_head_to`), so the camera read from the joints is the turned one. The dialogue's own `look_at(speaker)` afterwards is unchanged.
- Worked cases (at the thresholds above): Nonna at the armchair speaking to the robot at the table: voice 0.85, sound → Nonna only, face out (the wall) → Nonna ≈ 0.89, identified. Variant 5 (Luca moved beside the armchair, `/unsure`): their bearings differ by about 6°, so both count for the sound (within 25°), voice 0.5 each, face out or both seen → ≈ 0.64 each, uncertain, both plausible → the robot asks. Voice only (no `home.world`): 0.85, identified.
- The video's variant 5 becomes `/move luca armchair` then `/unsure`: the two are close, the voice is unclear, the robot asks who is speaking.

## Left to the builder

- Exact noise size for the voice (small enough that a clear voice alone passes the threshold when the face cue is missing).
- Where the `heard:` line and the cues are assembled (a small `perception/hearing.py` with pure functions is the expected shape).
- Formatting of the `heard:` line (degrees left/right, rounding).
