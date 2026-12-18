# Simulated Speaker Perception Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An option with which the robot estimates who speaks from simulated voice scores, the sound's direction and its head camera, instead of being told.

**Architecture:** A pure module `perception/hearing.py` builds the three `Evidence` cues from the hidden true speaker, the positions of a `PoseSource` and the head `Camera` (after turning the head toward the measured direction); the existing `SpeakerIdentifier` fuses them and the estimate goes to `DialogueManager.hear` like `/unsure`'s does today. The tablet session uses it when `perceive_speaker=True`; the social node through a parameter.

**Tech Stack:** Python 3.10, pytest; ROS 2 Humble only in `hrai_social/ros/`.

**Spec:** `docs/superpowers/specs/2026-12-18-speaker-perception-design.md`

## Global Constraints

- Branch `speaker-perception`. Run from `exchange/hrai_social` with `.venv/bin/python -m pytest -q`.
- Option off by default: tablet `--perceive-speaker`, node parameter `perceive_speaker`. Off: the 376 existing tests and the validation numbers do not change.
- Voice: true speaker 0.85, the others share 0.15, plus noise from a seeded RNG; `/unsure [names]` = unclear voice: 0.5 to each named candidate (default Nonna and Luca), 0.0 to the others, no noise.
- Sound direction: bearing robot → true speaker plus an error uniform in ±15°; location evidence 1.0 for every person within 25° of the measured bearing (`DIRECTION_TOLERANCE`), else 0.0.
- Face: head turned to a point 2 m along the measured bearing, 1.2 m high; 1.0 for each person the camera sees (walls block, person point 1.0 m above the model), 0.0 for the others; if it sees nobody the face cue is left out.
- Fusion: existing `SpeakerIdentifier` (weights voice 0.5, face 0.3, location 0.2; accept 0.75, margin 0.2). Dialogue, rules, memory unchanged.
- No ROS import outside `hrai_social/ros/`. English only. Commits one line, no trailers, only after the user agrees.

## Review Focus

- **A person at the robot's own position** (distance ≈ 0, e.g. a person moved to the dock while the robot is there): bearing undefined; that person must count as in the sound's direction → test in Task 1.
- **Bearings across ±π** (Nonna behind-left of the robot at the table, bearing ≈ 167°, error pushes past 180°): the 25° check must wrap → test in Task 1.
- **No `home.world`:** the option falls back to voice only and says so once; the tablet still works → test in Task 3.
- **Same seed, same numbers:** two sessions with the same lines give the same `heard:` lines → test in Task 3.
- **Option off:** `/unsure` and `@name` behave exactly as today (the existing tablet tests cover it; run them) → Task 3 suite run.

---

### Task 1: The cues (`perception/hearing.py`)

**Files:**
- Create: `exchange/hrai_social/hrai_social/perception/hearing.py`
- Test: `exchange/hrai_social/tests/test_hearing.py`

**Interfaces:**
- Consumes: `Evidence` (`perception/speaker_id.py`); `Camera` (`scene/camera.py`, `.sees(point, blockers)`), `Box`, `Vec3` (`scene/world_file.py`); `PERSON_HEIGHT` (`scene/poses.py`).
- Produces:
  - constants `VOICE_TRUE = 0.85`, `DIRECTION_ERROR = math.radians(15)`, `DIRECTION_TOLERANCE = math.radians(25)`, `HEAD_DISTANCE = 2.0`, `HEAD_HEIGHT = 1.2`
  - `voice_evidence(speaker: str, users: Sequence[str], rng: random.Random, unclear: Sequence[str] | None = None, noise: float = 0.05) -> Evidence`
  - `measure_bearing(robot: Vec3, speaker: Vec3, rng: random.Random) -> float`
  - `direction_evidence(robot: Vec3, bearing: float, people: Mapping[str, Vec3], tolerance: float = DIRECTION_TOLERANCE) -> Evidence` (a person within 0.3 m of the robot counts as in the direction)
  - `head_target(robot: Vec3, bearing: float) -> Vec3`
  - `face_evidence(camera: Camera, people: Mapping[str, Vec3], walls: Iterable[Box]) -> Evidence | None`
  - `describe(voice: Evidence, bearing_rel: float | None, direction: Evidence | None, face: Evidence | None, estimate) -> str` → `"heard: voice luca 0.85 · sound from 38° right → luca · face luca → luca (0.93)"`; parts missing are left out; uncertain ends with `→ uncertain: luca or nonna (0.64)`

- [ ] **Step 1: Write the failing tests** in `tests/test_hearing.py`:

```python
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
    people = {"nonna": (-2.2, 1.45, 0), "luca": (3.95, 0.1, 0)}
    e = direction_evidence((3.95, 0, 0), math.radians(179), {"nonna": (-2.2, -0.2, 0), **{"luca": people["luca"]}})
    assert e.scores["nonna"] == 1.0          # bearing ≈ −178°, 3° away across ±π
    assert e.scores["luca"] == 1.0           # 0.1 m from the robot

def test_face_sees_through_the_door_not_the_wall(models):   # models = load_world(default_world_path())
    cam = Camera.looking_at((0.5, 0.0, 1.2), (3.0, 0.0, 1.0))
    f = face_evidence(cam, {"luca": (3.0, 0.0, 0.0), "nonna": (3.0, 1.5, 0.0)}, walls(models))
    assert f.scores == {"luca": 1.0, "nonna": 0.0}
    assert face_evidence(Camera((0, 0, 1.2), math.pi, 0.0), {"luca": (3.0, 0.0, 0.0)}, []) is None

def test_head_target_and_describe():
    assert head_target((1.0, 2.0, 0.0), math.pi / 2) == pytest.approx((1.0, 4.0, 1.2))
    est = SpeakerEstimate("luca", 0.93, ("luca",), {"luca": 0.93, "nonna": 0.07})
    line = describe(Evidence("voice", {"luca": 0.85, "nonna": 0.15}), math.radians(-38),
                    Evidence("location", {"luca": 1.0, "nonna": 0.0}), Evidence("face", {"luca": 1.0, "nonna": 0.0}), est)
    assert line == "heard: voice luca 0.85 · sound from 38° right → luca · face luca → luca (0.93)"
```

(Skip the face test with the same `skipif` as `tests/test_scene.py` when `home.world` is missing.)

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_hearing.py` — Expected: FAIL (module missing)
- [ ] **Step 3: Implement** the Produces list. Voice: true speaker `VOICE_TRUE + uniform(-noise, noise)`, the others share the rest equally; clip to [0, 1]. Relative bearing in `describe`: positive = left, negative = right, degrees rounded.
- [ ] **Step 4: Run** the same command — Expected: PASS; then `tests/test_ros_layout.py` — PASS

### Task 2: Turning the head toward a point (mock)

**Files:**
- Modify: `exchange/hrai_social/hrai_social/robot_api/mock.py`, `exchange/hrai_social/hrai_social/scene/poses.py`
- Test: `exchange/hrai_social/tests/test_scene.py`

**Interfaces:**
- Produces: `MockRobot.look_toward(point: tuple[float, float, float]) -> ActionResult` (sets `gaze` to the point, logs `look_toward x,y,z` with 1 decimal, calls `_acted()`); `MockPoses.camera()` accepts a tuple gaze (`Camera.looking_at(eye, point)`).

- [ ] **Step 1: Failing test** `test_look_toward_a_point_points_the_camera`: robot at `kitchen_table`, `look_toward((3.95, 2.0, 1.2))` → `MockPoses(robot, models).camera().yaw == pytest.approx(math.pi / 2)`; `robot.log[-1] == "look_toward 4.0,2.0,1.2"`.
- [ ] **Step 2: Run** — FAIL; **Step 3: Implement**; **Step 4: Run** `tests/test_scene.py tests/test_mock_robot.py` — PASS

### Task 3: The option in the tablet session

**Files:**
- Modify: `exchange/hrai_social/hrai_social/tablet/session.py`, `exchange/hrai_social/hrai_social/tablet/__main__.py`
- Test: `exchange/hrai_social/tests/test_tablet.py`

**Interfaces:**
- Consumes: Task 1 functions, Task 2 `look_toward`, `SpeakerIdentifier.identify`, `TabletSession.poses` / `_models` / `scene`.
- Produces: `TabletSession(..., perceive_speaker: bool = False, seed: int = 0)`; with it on, `_utterance` builds the estimate from the cues (voice always; direction and face when the scene is available and a pose source exists), turns the head with `look_toward` when the robot has it, and puts the `heard:` line first in `rec.events`; the label is the estimate's user id or `"uncertain"`. Without `home.world`: voice only, and the first utterance's events also get `heard: no home.world, voice only`. CLI flag `--perceive-speaker` passes it (mock robot only; with `--robot ros` the node's parameter decides).

- [ ] **Step 1: Failing tests:**

```python
def test_perceived_speaker_from_another_room():
    s = TabletSession(history=False, perceive_speaker=True)
    s.handle("/as luca"); s.handle("Give me the bowl")          # the robot goes to the table
    rec = s.handle("@nonna Bring me my mug")                       # Nonna speaks from the armchair
    assert rec.speaker == "nonna" and rec.events[0].startswith("heard: voice nonna")
    assert "face" not in rec.events[0]                              # the wall: nobody in view

def test_perceived_uncertainty_when_together():
    s = TabletSession(history=False, perceive_speaker=True)
    for line in ["/move luca armchair", "/unsure"]: s.handle(line)
    rec = s.handle("Bring me the knife")
    assert rec.speaker == "uncertain" and "uncertain: " in rec.events[0]
    assert s.world.holding != "knife"                                 # the stricter profile applies

def test_perception_is_repeatable():
    lines = ["Bring me my mug", "@luca Give me the bowl"]
    def heard(): s = TabletSession(history=False, perceive_speaker=True); return [s.handle(l).events[0] for l in lines]
    assert heard() == heard()

def test_perception_without_world_file(monkeypatch, tmp_path):
    monkeypatch.setattr("hrai_social.tablet.session.default_world_path", lambda: tmp_path / "none.world")
    rec = TabletSession(history=False, perceive_speaker=True).handle("Bring me my mug")
    assert rec.speaker == "nonna" and "heard: no home.world, voice only" in rec.events
```

- [ ] **Step 2: Run** `tests/test_tablet.py` — the four FAIL
- [ ] **Step 3: Implement**; the RNG is created once per session from `seed` and kept across `/reset`.
- [ ] **Step 4: Run** the whole suite — Expected: PASS (376 + new); then the validation compared with `main`'s reference (`/private/tmp/claude-501/s/560968607459/scratchpad/val_main/validation_results.json`, ignoring `date` and `*_ms` keys) — equal.

### Task 4: The option on the simulated robot

**Files:**
- Modify: `exchange/hrai_social/hrai_social/ros/robot.py`, `exchange/hrai_social/hrai_social/ros/node.py`

**Interfaces:**
- Consumes: Task 3's `perceive_speaker`; `Head.look_at(base, head_position, point)`, `RosRobot._head_to`.
- Produces: `RosRobot.look_toward(point) -> ActionResult` (turn and wait; `ActionResult(False, ...)` without the head link or base pose); node parameter `perceive_speaker` (default False) passed to `TabletSession`.

- [ ] **Step 1: Implement**; **Step 2: Run** `tests/test_ros_layout.py` and the suite — PASS
- [ ] **Step 3 (Linux PC):** `ros2 run hrai_social social_node --ros-args -p perceive_speaker:=true`, tablet `@nonna Bring me my mug` with the robot at the table → the head turns toward the living room, the reply's inner state starts with `heard: voice nonna`.

### Task 5: Documentation

**Files:** `exchange/hrai_social/README.md` (option, `heard:` line), `PROGRESS.md` (entry, status row, decision row: simulated cues, option off by default), `PROJECT_PROPOSAL.md` (§3.5 interaction 5 variant: `/move luca armchair` + `/unsure`; §4.5 perception step).

- [ ] **Step 1: Write**; **Step 2: Run** the suite — PASS; **Step 3: Commit (after the user agrees)**
