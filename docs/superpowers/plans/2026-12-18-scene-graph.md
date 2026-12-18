# 3D Scene Graph (version A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A 3D scene graph of what TIAGo's head camera can see (house → rooms → places → objects and people), built from ground-truth poses, shown on the tablet (`/graph`), in a matplotlib figure and in RViz (`/hri/scene_graph`).

**Architecture:** A new pure-Python package `hrai_social/scene/` reads `home.world`, decides what the head camera sees (frustum, range, walls) and keeps a graph with seen/remembered nodes. Poses come from a `PoseSource`: `MockPoses` (world file + `WorldState` + the mock robot's gaze) on the Mac, `RosPoses` (Gazebo poses + head joints) in the simulation. The tablet session updates the graph after every turn; the social node also publishes it as markers. Nothing in the dialogue, rules or preview reads the graph.

**Tech Stack:** Python 3.10, pytest, `xml.etree` for the SDF, matplotlib (already in `requirements-dev.txt`) for the figure, ROS 2 Humble `visualization_msgs/MarkerArray` for RViz.

**Spec:** `docs/superpowers/specs/2026-12-18-scene-graph-design.md`

## Global Constraints

- Branch `scene-graph`. Run everything from `exchange/hrai_social` with `.venv/bin/python -m pytest -q`.
- No `rclpy`, `nav2_simple_commander`, `moveit_msgs`, `std_msgs` or `simulation` import outside `hrai_social/ros/` (`tests/test_ros_layout.py` enforces it).
- English only in code, tests and docs.
- Ground truth only; no image processing.
- Camera: horizontal FOV 58°, vertical FOV 45°, range 4.0 m (parameters with these defaults). Only walls (models named `wall_*`) block the view.
- Mock head: height 1.2 m, tilt −0.3 rad after a drive; after `look_at` it points at the target until the next drive. A person's visible point is 1.0 m above the model position.
- States: `seen` (green), `remembered` (grey), map nodes `known`. Remembered nodes carry `last_seen = "HH:MM, turn N"` (world clock + tablet turn number, not the wall clock).
- RViz topic `/hri/scene_graph`, `visualization_msgs/MarkerArray`, frame `map`.
- The existing 352 tests, the validation numbers and the video script must not change; `TurnRecord` gets no new field.
- Commits: one line, no `Co-Authored-By` or "Generated with" trailers, and only after the user agrees.

## Review Focus

- **No world file** (an installed package without `../simulation`): the tablet must start and work; `/graph` answers `scene graph unavailable: no home.world` → test in Task 5.
- **Nested carry** (the tray holding the mug and the teapot, in the gripper or handed to Nonna): every item follows the chain to the robot or the person → test in Task 3.
- **Angles across ±π** (the armchair pose has yaw 2.4 rad; a target behind-left): the bearing must be wrapped before the FOV check → test in Task 2.
- **A moved person as gaze target** (`/move luca armchair`, then Luca speaks): the camera points at the new position → test in Task 3.
- **`/reset` after moving things:** the graph goes back to map-only plus what the robot sees from where it is; no remembered node from the old world → test in Task 5.

---

### Task 1: Read the world file

**Files:**
- Create: `exchange/hrai_social/hrai_social/scene/__init__.py`
- Create: `exchange/hrai_social/hrai_social/scene/world_file.py`
- Test: `exchange/hrai_social/tests/test_scene.py`

**Interfaces:**
- Produces:
  - `Vec3 = tuple[float, float, float]`
  - `@dataclass(frozen=True) class Box: center: Vec3; size: Vec3` with `lo -> Vec3`, `hi -> Vec3` properties (world-frame axis-aligned bounds; cylinders and spheres become their bounding boxes; parts in `home.world` are not rotated)
  - `@dataclass(frozen=True) class Model: name: str; position: Vec3; boxes: tuple[Box, ...]` with `top -> float` (highest `hi[2]`, or `position[2]` without boxes)
  - `load_world(path: Path | str) -> dict[str, Model]` (skips `ground_plane`)
  - `default_world_path() -> Path` = `Path(hrai_social.__file__).resolve().parents[2] / "simulation" / "worlds" / "home.world"`
  - `walls(models: dict[str, Model]) -> list[Box]` (every box of every model whose name starts with `wall_`)
  - `scene/__init__.py` re-exports these and, from later tasks, `Camera`, `PoseSource`, `MockPoses`, `SceneGraph`, `SceneTracker`, `Node`, `Edge`, `graph_lines`, `marker_specs`, `draw`.

- [ ] **Step 1: Write the failing tests**

```python
import math
import pytest
from hrai_social.scene.world_file import default_world_path, load_world, walls

WORLD = default_world_path()
pytestmark = pytest.mark.skipif(not WORLD.exists(), reason="simulation package not present")

@pytest.fixture(scope="module")
def models():
    return load_world(WORLD)

def test_world_models_and_positions(models):
    assert "ground_plane" not in models
    assert models["blue_mug"].position == pytest.approx((4.6, 0.15, 0.75))
    assert models["luca"].position == pytest.approx((4.55, -0.75, 0.0))
    assert {"kitchen_table", "kitchen_counter", "armchair", "dock", "nonna", "walking_person"} <= set(models)

def test_walls_and_door_gap(models):
    ws = walls(models)
    assert len(ws) >= 6
    mid = [b for b in ws if abs(b.center[0] - 2.0) < 0.2]
    assert all(b.lo[1] >= 0.59 or b.hi[1] <= -0.59 for b in mid)   # the door: |y| < 0.6 is free

def test_table_top_is_under_the_mugs(models):
    assert models["kitchen_table"].top == pytest.approx(0.75, abs=0.05)
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py`
Expected: FAIL, `ModuleNotFoundError: hrai_social.scene`

- [ ] **Step 3: Implement `scene/world_file.py` and `scene/__init__.py`**

Parse like `tests/test_home_world.py::load_models` (model `<pose>`, each `<collision>`'s `<pose>` offset and `<box>/<cylinder>/<sphere>`), but keep full 3D boxes.

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py tests/test_ros_layout.py`
Expected: PASS

- [ ] **Step 5: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/scene exchange/hrai_social/tests/test_scene.py
git commit -m "Read home.world for the scene graph: model positions, shapes and walls"
```

### Task 2: What the head camera sees

**Files:**
- Create: `exchange/hrai_social/hrai_social/scene/camera.py`
- Test: `exchange/hrai_social/tests/test_scene.py`

**Interfaces:**
- Consumes: `Box`, `Vec3`, `walls()` (Task 1)
- Produces: `@dataclass(frozen=True) class Camera: position: Vec3; yaw: float; pitch: float; hfov: float = math.radians(58); vfov: float = math.radians(45); max_range: float = 4.0` with
  - `in_view(self, point: Vec3) -> bool` (distance ≤ `max_range`, `|wrap(bearing − yaw)| ≤ hfov/2`, `|elevation − pitch| ≤ vfov/2`; pitch positive = up, as `simulation/targets.head_angles`)
  - `sees(self, point: Vec3, blockers: Iterable[Box]) -> bool` (`in_view` and the segment camera→point crosses no box: slab test)
  - `Camera.looking_at(position: Vec3, target: Vec3, **fov) -> Camera` (yaw and pitch towards `target`)

- [ ] **Step 1: Write the failing tests**

```python
from hrai_social.scene.camera import Camera

def test_frustum_and_range():
    cam = Camera((3.95, 0.0, 1.2), yaw=0.0, pitch=-0.3)
    assert cam.in_view((4.6, 0.15, 0.75))          # blue mug, from the table's approach pose
    assert not cam.in_view((4.55, -0.75, 1.0))     # Luca, ~51° to the side
    assert not cam.in_view((4.75, 2.5, 0.9))       # tray on the counter, ~72° to the side
    assert not Camera((0, 0, 1.2), 0.0, -0.3).in_view((4.6, 0.15, 0.75))   # 4.6 m: too far

def test_bearing_wraps_across_pi():
    cam = Camera((-1.5, 0.8, 1.2), yaw=2.4, pitch=-0.3)       # armchair approach pose
    assert cam.in_view((-2.2, 1.45, 1.0))                      # Nonna
    assert Camera((0, 0, 1.2), yaw=3.1, pitch=0.0).in_view((-2.0, -0.1, 1.2))   # bearing ≈ −3.09

def test_walls_block_the_view_but_not_the_door(models):
    ws = walls(models)
    assert not Camera.looking_at((0.5, 1.5, 1.2), (3.0, 1.5, 1.0)).sees((3.0, 1.5, 1.0), ws)
    assert Camera.looking_at((0.5, 0.0, 1.2), (3.0, 0.0, 1.0)).sees((3.0, 0.0, 1.0), ws)
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py -k "frustum or wraps or walls_block"`
Expected: FAIL, `ModuleNotFoundError: hrai_social.scene.camera`

- [ ] **Step 3: Implement `scene/camera.py`**

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py`
Expected: PASS

- [ ] **Step 5: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/scene/camera.py exchange/hrai_social/tests/test_scene.py
git commit -m "Decide what the head camera sees: field of view, range and walls"
```

### Task 3: Poses on the Mac (`MockPoses`)

**Files:**
- Create: `exchange/hrai_social/hrai_social/scene/poses.py`
- Modify: `exchange/hrai_social/hrai_social/robot_api/mock.py` (`navigate_to` sets `self.gaze = None` after arriving)
- Test: `exchange/hrai_social/tests/test_scene.py`

**Interfaces:**
- Consumes: `Model`, `Camera` (Tasks 1–2); `MockRobot` (`.world`, `.gaze`); `WorldState` (`places[...].pose`, `objects[...].location`, `people`, `robot_place`); `GRIPPER` from `hrai_social.models`
- Produces:
  - `class PoseSource(Protocol)`: `camera(self) -> Camera`, `positions(self) -> dict[str, Vec3]` (every object and person the source knows, plus `"robot"`)
  - `class MockPoses: __init__(self, robot: MockRobot, models: dict[str, Model], head_height: float = 1.2, tilt: float = -0.3)` implementing `PoseSource`
  - `PERSON_HEIGHT = 1.0` (the visible point of a person, above the model position)

Rules: the robot is at its place's approach pose `(x, y, yaw)`; the camera is at `(x, y, head_height)`. Without gaze it looks along `yaw` with `tilt`; with `robot.gaze` set, `Camera.looking_at` the gaze target's position (object, person at `PERSON_HEIGHT`, or place model position). An object at its `home.world` place keeps its model position; on another place, the place's `(x, y, top)`; in a container, the container's position + `(0, 0, 0.05)`; in `GRIPPER`, robot `(x, y)` at z 1.0; with a person, that person's position at z 1.0 (chains resolved, as `WorldState.place_of` does). A person at their scenario place keeps the model position; after `/move`, the new place's approach pose `(x, y, 0)`.

- [ ] **Step 1: Write the failing tests**

```python
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_world
from hrai_social.scene.poses import MockPoses, PERSON_HEIGHT

def test_robot_camera_and_static_positions(models):
    robot = MockRobot(build_world()); robot.navigate_to("kitchen_table")
    p = MockPoses(robot, models)
    cam = p.camera()
    assert cam.position == pytest.approx((3.95, 0.0, 1.2)) and cam.yaw == pytest.approx(0.0)
    assert cam.pitch == pytest.approx(-0.3)
    assert p.positions()["blue_mug"] == pytest.approx((4.6, 0.15, 0.75))

def test_gaze_points_the_camera_and_a_drive_resets_it(models):
    robot = MockRobot(build_world()); robot.navigate_to("kitchen_table"); robot.look_at("luca")
    p = MockPoses(robot, models)
    assert p.camera().in_view((4.55, -0.75, PERSON_HEIGHT))
    robot.navigate_to("kitchen_counter")
    assert robot.gaze is None and p.camera().yaw == pytest.approx(math.pi / 2)

def test_moved_person_as_gaze_target(models):
    world = build_world(); world.people["luca"] = "armchair"
    robot = MockRobot(world); robot.navigate_to("dock"); robot.look_at("luca")
    p = MockPoses(robot, models)
    assert p.positions()["luca"][:2] == pytest.approx((-1.5, 0.8))
    assert p.camera().in_view((-1.5, 0.8, PERSON_HEIGHT))

def test_nested_carry_follows_the_chain(models):
    world = build_world()
    world.objects["blue_mug"].location = "tray"; world.objects["teapot"].location = "tray"
    world.objects["tray"].location = "robot_gripper"; world.robot_place = "armchair"
    pos = MockPoses(MockRobot(world), models).positions()
    assert pos["tray"][:2] == pytest.approx((-1.5, 0.8)) and pos["blue_mug"][:2] == pytest.approx((-1.5, 0.8))
    world.objects["tray"].location = "nonna"
    pos = MockPoses(MockRobot(world), models).positions()
    assert pos["teapot"][:2] == pytest.approx((-2.2, 1.45))
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py -k "camera_and_static or gaze or moved_person or nested"`
Expected: FAIL, `ModuleNotFoundError: hrai_social.scene.poses`

- [ ] **Step 3: Implement `scene/poses.py`; in `MockRobot.navigate_to` add `self.gaze = None`**

- [ ] **Step 4: Run the whole suite** (the mock change must not move any existing test)

Run: `.venv/bin/python -m pytest -q`
Expected: PASS, 352 + the new tests

- [ ] **Step 5: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/scene/poses.py exchange/hrai_social/hrai_social/robot_api/mock.py exchange/hrai_social/tests/test_scene.py
git commit -m "Give the scene graph its poses on the mock robot, with the head following the gaze"
```

### Task 4: The graph and its memory

**Files:**
- Create: `exchange/hrai_social/hrai_social/scene/graph.py`
- Test: `exchange/hrai_social/tests/test_scene.py`

**Interfaces:**
- Consumes: `Model`, `walls()`, `Camera.sees`, `PoseSource`, `PERSON_HEIGHT` (Tasks 1–3); `WorldState`
- Produces:
  - `@dataclass class Node: id: str; kind: str; position: Vec3 | None; state: str; last_seen: str | None = None` — `kind` ∈ `house | room | place | object | person | robot`; `state` ∈ `known | seen | remembered`
  - `@dataclass(frozen=True) class Edge: source: str; relation: str; target: str` — `relation` ∈ `in_room | door | on | in | held_by | near | owned_by`
  - `@dataclass class SceneGraph: nodes: dict[str, Node]; edges: list[Edge]` with `edges_of(self, node_id: str) -> list[Edge]` and `to_dict(self) -> dict`
  - `class SceneTracker: __init__(self, models: dict[str, Model], near: float = 1.2)`, `update(self, world: WorldState, poses: PoseSource, turn: int) -> SceneGraph`, `graph: SceneGraph` (last result)

Rules: map nodes are always there, `known`: `house`; one `room` per distinct `Place.room`; one `place` per `WorldState.places` (position from the model of the same name); `robot` (position from `poses`). Edges: room `in_room` house, place `in_room` its room, `living_room` `door` `kitchen`, robot `in_room` its place's room. An object/person is `seen` when the camera sees its point (people at `PERSON_HEIGHT`) or when the robot holds it (directly or in a held container); seen nodes get their relations from `world`: `on` place, `in` container, `held_by` robot (`GRIPPER`) or person, `owned_by` owner, and people `near` every place within `near` m (2D). A node seen before and not now becomes `remembered`, keeps the position and relations of its last sighting and `last_seen = f"{world.clock:%H:%M}, turn {turn}"` of that sighting. Never seen → absent. People in `poses.positions()` but not in `world.people` (the walking person) are `person` nodes without `owned_by`/`held_by`.

- [ ] **Step 1: Write the failing tests**

```python
from datetime import time
from hrai_social.scene.graph import Edge, SceneTracker

def track(models, place, look=None, turn=1):
    world = build_world(); robot = MockRobot(world); robot.navigate_to(place)
    if look: robot.look_at(look)
    return world, robot, SceneTracker(models)

def test_map_only_at_the_dock(models):
    world, robot, t = track(models, "dock")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert {n.kind for n in g.nodes.values()} == {"house", "room", "place", "robot"}
    assert Edge("living_room", "door", "kitchen") in g.edges
    assert Edge("kitchen_table", "in_room", "kitchen") in g.edges

def test_table_seen_with_relations(models):
    world, robot, t = track(models, "kitchen_table")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert {"blue_mug", "red_mug", "teapot", "bowl", "knife"} <= {i for i, n in g.nodes.items() if n.state == "seen"}
    assert "tray" not in g.nodes and "luca" not in g.nodes
    assert Edge("blue_mug", "on", "kitchen_table") in g.edges and Edge("blue_mug", "owned_by", "nonna") in g.edges
    robot.look_at("luca"); g = t.update(world, MockPoses(robot, models), turn=2)
    assert g.nodes["luca"].state == "seen" and Edge("luca", "near", "kitchen_table") in g.edges

def test_seen_then_remembered(models):
    world, robot, t = track(models, "kitchen_table"); world.clock = time(16, 30)
    t.update(world, MockPoses(robot, models), turn=3)
    robot.navigate_to("armchair"); g = t.update(world, MockPoses(robot, models), turn=4)
    mug = g.nodes["red_mug"]
    assert mug.state == "remembered" and mug.last_seen == "16:30, turn 3"
    assert mug.position == pytest.approx((4.6, -0.15, 0.75))
    assert g.nodes["nonna"].state == "seen"

def test_held_object_is_seen_and_held(models):
    world, robot, t = track(models, "kitchen_table")
    robot.execute(robot.plan_pick("bowl")); robot.navigate_to("armchair")
    g = t.update(world, MockPoses(robot, models), turn=1)
    assert g.nodes["bowl"].state == "seen" and Edge("bowl", "held_by", "robot") in g.edges
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py -k "map_only or table_seen or remembered or held_object"`
Expected: FAIL, `ModuleNotFoundError: hrai_social.scene.graph`

- [ ] **Step 3: Implement `scene/graph.py`**

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py`
Expected: PASS

- [ ] **Step 5: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/scene/graph.py exchange/hrai_social/tests/test_scene.py
git commit -m "Build the scene graph from what the camera sees, and remember what it saw"
```

### Task 5: Show it on the Mac (`/graph`, text and figure)

**Files:**
- Create: `exchange/hrai_social/hrai_social/scene/render.py`
- Modify: `exchange/hrai_social/hrai_social/tablet/session.py` (docstring command list, `__init__`, `reset_world`, `_command`, `_stamp`)
- Test: `exchange/hrai_social/tests/test_scene.py`, `exchange/hrai_social/tests/test_tablet.py`

**Interfaces:**
- Consumes: `SceneGraph`, `SceneTracker`, `MockPoses`, `PoseSource`, `load_world`, `default_world_path` (Tasks 1–4)
- Produces:
  - `graph_lines(graph: SceneGraph) -> list[str]`: one line per room, place, object and person, indented by hierarchy, with state and relations, e.g. `    blue_mug  seen  on kitchen_table, owned_by nonna` and `    red_mug  remembered (16:30, turn 3)  on kitchen_table`
  - `@dataclass(frozen=True) class MarkerSpec: id: int; kind: str; points: tuple[Vec3, ...]; color: tuple[float, float, float, float]; text: str = ""` — `kind` ∈ `sphere | line | text`; `marker_specs(graph: SceneGraph) -> list[MarkerSpec]` (a sphere and a text per positioned node, a line per edge between positioned nodes; seen `(0.2, 0.9, 0.3, 0.9)`, remembered `(0.6, 0.6, 0.6, 0.7)`, known `(0.3, 0.5, 1.0, 0.8)`)
  - `draw(graph: SceneGraph, path: Path | str) -> None`: a 3D matplotlib figure (imported inside the function), same colours
  - `TabletSession.__init__(..., poses: PoseSource | None = None, world_path: Path | None = None)` (`world_path` defaults to `default_world_path()`, called at init and imported into `tablet/session.py`'s namespace); attribute `scene: SceneTracker | None` (None when the world file is missing); `TabletSession.turn: int` counting handled lines
  - command `/graph` → `rec.output = graph_lines(...)`; `/graph FILE.png` → also `draw(...)` and `figure: FILE.png`; without a world file → `scene graph unavailable: no home.world`
  - `TabletSession.scene_graph() -> SceneGraph | None` (the last graph; Task 6 publishes it)

Rules: `_stamp` updates the tracker on every turn with `self.poses or MockPoses(self.robot, models)` (for a mock robot); `reset_world` makes a new tracker. Add `/graph [FILE.png]  the scene graph: what the robot sees and remembers` to the module docstring's command list (that is where `HELP` comes from).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_scene.py
from hrai_social.scene.render import draw, graph_lines, marker_specs

def test_lines_and_markers(models):
    world, robot, t = track(models, "kitchen_table")
    g = t.update(world, MockPoses(robot, models), turn=1)
    lines = graph_lines(g)
    assert any("blue_mug" in l and "seen" in l and "on kitchen_table" in l for l in lines)
    specs = marker_specs(g)
    assert len({s.id for s in specs}) == len(specs)
    assert any(s.kind == "line" for s in specs) and any(s.text == "blue_mug" for s in specs)

def test_figure(models, tmp_path):
    world, robot, t = track(models, "kitchen_table")
    draw(t.update(world, MockPoses(robot, models), turn=1), tmp_path / "g.png")
    assert (tmp_path / "g.png").stat().st_size > 0

# tests/test_tablet.py
def test_graph_command_follows_the_robot():
    s = TabletSession(history=False)
    assert any("kitchen" in l for l in s.handle("/graph").output)
    s.handle("Bring me my mug")                      # the robot drives to the table
    assert any("blue_mug" in l and "seen" in l for l in s.handle("/graph").output)

def test_graph_after_reset_forgets_the_old_world():
    s = TabletSession(history=False); s.handle("Bring me my mug"); s.handle("/reset")
    assert not any("remembered" in l for l in s.handle("/graph").output)

def test_graph_without_world_file(monkeypatch, tmp_path):
    monkeypatch.setattr("hrai_social.tablet.session.default_world_path", lambda: tmp_path / "none.world")
    s = TabletSession(history=False)
    assert s.handle("Bring me my mug").said                     # the tablet still works
    assert s.handle("/graph").output == ["scene graph unavailable: no home.world"]
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest -q tests/test_scene.py tests/test_tablet.py -k "lines_and_markers or figure or graph"`
Expected: FAIL (`render` missing, `/graph` unknown)

- [ ] **Step 3: Implement `scene/render.py` and the session changes**

- [ ] **Step 4: Run the whole suite and the validation**

Run: `.venv/bin/python -m pytest -q`, then `.venv/bin/python -m hrai_social.validation --out <scratch>/val_branch`, and compare its `validation_results.json` with the reference run from `main` (same code as the branch's start), saved at `/private/tmp/claude-501/s/560968607459/scratchpad/val_main/validation_results.json`, ignoring the `date` key (if that file is gone, produce it from a clean checkout of `main` in a scratch worktree).
Expected: all tests PASS; the two JSON files are equal but for `date`.

- [ ] **Step 5: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/scene/render.py exchange/hrai_social/hrai_social/tablet/session.py exchange/hrai_social/tests
git commit -m "Show the scene graph on the tablet with /graph, as text and as a 3D figure"
```

### Task 6: Publish it in the simulation (RViz)

**Files:**
- Create: `exchange/hrai_social/hrai_social/ros/scene.py`
- Modify: `exchange/hrai_social/hrai_social/ros/node.py`
- Modify: `exchange/simulation/config/mapping.rviz`
- Test: `exchange/hrai_social/tests/test_ros_layout.py` (unchanged, must pass); manual check on the Linux PC

**Interfaces:**
- Consumes: `PoseSource`, `Camera`, `PERSON_HEIGHT`, `marker_specs`, `MarkerSpec`, `TabletSession(poses=...)`, `TabletSession.scene_graph()` (Tasks 2–5); `RosRobot.man.gz` (`dict[str, Pose]`, includes `"tiago"`), `RosRobot.man.links[HEAD_LINK]`, `RosRobot.man.arm.joints` (`head_1_joint` = pan, `head_2_joint` = tilt), `simulation.grasps.q_yaw`, `simulation.manipulation.world_file()`
- Produces:
  - `SCENE_GRAPH = "/hri/scene_graph"`
  - `class RosPoses: __init__(self, robot: RosRobot)` implementing `PoseSource`: camera at the head link's position, `yaw = q_yaw(gz["tiago"].orientation) + pan`, `pitch = tilt`; positions from `gz` for every object and person of the world plus `walking_person`, people at `PERSON_HEIGHT`
  - `to_markers(specs: list[MarkerSpec], stamp) -> MarkerArray` (frame `map`, namespace `scene_graph`, a `DELETEALL` first)
  - In `SocialNode`: the session is built with `poses=RosPoses(self.robot)` and `world_path=world_file()` (the installed package's `home.world`); a publisher on `SCENE_GRAPH`; publish after every handled line and from a 1 s timer (the timer also fires during motions, since the manipulator spins the node)

- [ ] **Step 1: Implement `ros/scene.py` and the node changes; add to `mapping.rviz`, after "Preview markers", a `rviz_default_plugins/MarkerArray` display named `Scene graph` on `/hri/scene_graph`, with the same QoS block**

- [ ] **Step 2: Check the layout test on the Mac**

Run: `.venv/bin/python -m pytest -q tests/test_ros_layout.py && .venv/bin/python -m pytest -q`
Expected: PASS

- [ ] **Step 3: Check in Gazebo on the Linux/WSL PC** (inside the container, after `colcon build --packages-select simulation hrai_social`)

Run: `ros2 launch simulation nav.launch.py world_name:=home`, then `ros2 run hrai_social social_node`, then `ros2 topic echo /hri/scene_graph --once | grep -c "ns: scene_graph"`
Expected: a count > 0; in RViz the "Scene graph" display shows the rooms and places; after `Bring me my mug` on the ROS tablet the table's objects turn green, and grey once the robot is at the armchair.

- [ ] **Step 4: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/hrai_social/ros/scene.py exchange/hrai_social/hrai_social/ros/node.py exchange/simulation/config/mapping.rviz
git commit -m "Publish the scene graph to RViz from the social node, with Gazebo's poses and the real head"
```

### Task 7: Documentation

**Files:**
- Modify: `exchange/hrai_social/README.md` (layout table: `scene/`; tablet commands: `/graph`)
- Modify: `PROGRESS.md` (an 18 December entry, a status row, a decision row: ground truth filtered by the head camera, version A; the RViz check marked as pending until Task 6 Step 3 is done)
- Modify: `PROJECT_PROPOSAL.md` (§4.3 representations: the scene graph as the perceived part of the surrounding model)

- [ ] **Step 1: Write the three updates**
- [ ] **Step 2: Run the suite once more**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS

- [ ] **Step 3: Commit (after the user agrees)**

```bash
git add exchange/hrai_social/README.md PROGRESS.md PROJECT_PROPOSAL.md docs/superpowers
git commit -m "Document the scene graph: layout, /graph, status and the version A decision"
```
