# Progress log: Tell Me, Show Me

What has been built so far, how to run it, and what is left. The full plan is in [PROJECT_PROPOSAL.md](PROJECT_PROPOSAL.md).

> **Commit rules (also for AI assistants):** NEVER commit or push with Claude (or any AI assistant) as author or co-author: no `Co-Authored-By` lines, no "Generated with" trailers. Commit messages are a single line, written like a person would write them.

## Where we left off (2 December 2026)

Work is on the branch **`sim-world-remote`** (pushed). `main` does not have it yet.

**State**
- Social layer: steps 0–8 done, 198 tests pass.
- Simulation: the TIAGo image builds and runs. `home.world` is populated and checked in Gazebo. The map is generated from the world (SLAM gave phantom walls). The base's wheel odometry is calibrated. The walking person waits for the robot.
- Nav2 round trip dock → table → counter → armchair → dock: 4/4 goals reached with the person walking, but the robot stops 17–42 cm and up to 17° from the approach poses (goal tolerance 0.25 m / 0.25 rad). Details in "Runtime check with TIAGo" below.

**Restart on another PC**
1. `git clone https://github.com/federicOO1/HRI_TellMeShowMe_.git && cd HRI_TellMeShowMe_ && git switch sim-world-remote`
2. Run the tests (first block of "How to run").
3. Build the image (about 20 min on 4 cores, about 10 GB of disk).
4. Start the container: `bash start_tiago.sh` with an NVIDIA GPU (needs `nvidia-container-toolkit`; the container is `hrai_sim`), otherwise `bash start_tiago_cpu.sh` (the container is `tiago_sim`).
5. Inside it, build the `simulation` package and launch `nav.launch.py` and `person_walker` ("How to run"). The launch output must show a `[calibrate_base] mobile_base_controller: ...` line.
6. Check: `python3 /root/exchange/exchange/simulation/tools/nav_round_trip.py` should give 4/4 `SUCCEEDED`. `tools/odom_check.py` should show odometry within about 2 % of ground truth (if not, the calibration did not run).

On the 4-core laptop without GPU the simulation ran at about 0.4× real time with Gazebo, RViz and MoveIt open; a faster PC should get closer to 1×.

**Next steps, in order**
1. Make Nav2 stop on the approach poses: in `exchange/simulation/config/nav2_params_scan_raw.yaml`, set `xy_goal_tolerance` to about 0.08 in both `general_goal_checker` and `FollowPath` (they must match), and `yaw_goal_tolerance` to about 0.1. Re-run `tools/nav_round_trip.py`.
2. Update `PROJECT_PROPOSAL.md`: the map is generated from the world, not built with `slam_toolbox` (§3.4, §5.2, §9). Add the odometry calibration and the waiting walker to the stated simplifications.
3. MoveIt reach and grasp from the table and counter approach poses, then the `RosRobot` backend and the ROS node (step 11).
4. The rest is under "Open points".

When the branch is reviewed, merge `sim-world-remote` into `main`.

## How to run

```bash
cd exchange/hrai_social
python3.10 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                 # all tests (social layer + world checks)
.venv/bin/python -m hrai_social.demo          # scripted interactions with the inner state
```

Simulation (checked on Linux amd64, CPU only, 2 December 2026):

```bash
cd dockerfiles && docker build -t spqr:booster -t hrai-2025:v1 .   # once, about 20 min
cd .. && bash start_tiago_cpu.sh            # or start_tiago.sh with an NVIDIA GPU

# inside the container: build the simulation package outside the repo, then launch
source /root/tiago_public_ws/install/setup.bash
mkdir -p /root/sim_ws/src && ln -sfn /root/exchange/exchange/simulation /root/sim_ws/src/simulation
cd /root/sim_ws && colcon build && source install/setup.bash
ros2 launch simulation nav.launch.py world_name:=home   # TIAGo, MoveIt, Nav2 + AMCL, RViz
ros2 run simulation person_walker                      # in a second shell: docker exec -it tiago_sim bash (hrai_sim with start_tiago.sh)
```

`world_name:=home` must resolve to our world: the package registers itself as `pal_gazebo_worlds_private`, which `pal_gazebo` searches first. PAL ships its own `home.world`, so if the `simulation` package is not built and sourced, PAL's flat loads instead.

## Status

| # | Step | Status | Main files |
|---|---|---|---|
| 0 | Proposal aligned with the course guidelines | Done | `PROJECT_PROPOSAL.md` |
| 1 | Package structure: pure-Python core, ROS 2 `ament_python` package, pytest | Done | `exchange/hrai_social/setup.py`, `package.xml` |
| 2 | Models: users, world (places with approach poses, objects with state, people), actions, plans, episodes | Done | `hrai_social/models/` |
| 3 | Robot interface and mock backend | Done | `hrai_social/robot_api/` |
| 4 | Knowledge, norms, rule layer | Done | `hrai_social/knowledge/` |
| 4+ | Perception: speaker identification, social signals | Done | `hrai_social/perception/` |
| 5 | Memory (SQLite): profiles and trust log, episodes, procedures | Done | `hrai_social/memory/` |
| 6 | Preview: gating, narration, consent, re-plan | Done | `hrai_social/preview/` |
| — | Furnished world, walking person, static world checks | Done; checked in Gazebo with TIAGo (see below) | `exchange/simulation/` |
| 7 | Dialogue manager: requests, reference resolution (words, pointing, ownership, preference, habit), clarification, refusal with offer to call, uncertain speaker, autonomy statements, routines | Done | `hrai_social/reasoning/` |
| 8 | Coaching: teaching a routine step by step, recall, permissions | Done | `hrai_social/coaching/` |
| 9 | Tablet CLI and JSON snapshots | To do | |
| 10 | Validation scripts (report §6.3) | To do | |
| 11 | ROS backend (`RosRobot`, Nav2, MoveIt) and ROS node | To do | `hrai_social/robot_api/`, `hrai_social/ros/` |
| — | Map of `home.world`, `nav.launch.py` per world, base odometry calibration, Nav2 round trip | Done (see below) | `exchange/simulation/` |
| — | Video, report | To do | |

## What each part does

### Scene (`exchange/simulation`)

- `worlds/home.world` is generated by `tools/generate_home_world.py` and made only of simple shapes. It has two rooms joined by a 1.2 m door. The living room has the armchair with Nonna and the robot's dock at the origin. The kitchen has a table (blue and red mug, full teapot, bowl, knife) with Luca beside it, and a counter (tray, pill box, cookie jar).
- `simulation/person_walker.py` moves a person across the living room, between the dock and the door, through `/set_entity_state`, so Nav2 must avoid a moving obstacle. It runs on Gazebo time, and it waits while its next step would bring it within 0.9 m of the robot (otherwise the kinematic model walks through the robot and shoves it).
- `maps/home.pgm` / `home.yaml` are generated from the world by `tools/generate_home_map.py`, not built with SLAM (see the runtime check). Walls, table, counter and armchair are occupied; the whole table top is occupied, so Nav2 never plans under the table. People and graspable objects are left out.
- `launch/nav.launch.py` picks the map and the initial pose from `world_name` (`home`: `maps/home.yaml` at 0, 0, 0; `house`: the old map).
- `scripts/calibrate_base.sh`, run by both launch files, calibrates the wheel odometry of the simulated base (see the runtime check).
- Top view for the report: `docs/figures/home_layout.png`, drawn by `tools/plot_home_layout.py`.
- `hrai_social/tests/test_home_world.py` checks the world without a simulator:
  - the file is in sync with its generator;
  - every symbol used by the code exists in the world;
  - objects rest on their surfaces;
  - nothing overlaps;
  - the door fits the robot;
  - the approach poses are collision-free;
  - objects are within arm reach;
  - no other object stands on the straight reach to each object;
  - the handover distance to each person is comfortable;
  - the walking person crosses the robot's path but not the door;
  - the map is in sync with the world, and every approach pose is free in it.

  These checks found and fixed three problems: Luca was out of handover reach, some objects were beyond arm reach, and the bowl stood right behind the red mug (moved between the two mugs).

### Social layer (`exchange/hrai_social`)

- **Models.** `User` (trust, verbosity, preferences, restrictions); `WorldState` (places with approach poses, objects with category, owner, properties, state and nested location, people, clock); `Action`, `Plan`, `Interaction`.
- **Knowledge.**
  - Object properties, and a derivation rule: a filled mug or teapot is hot.
  - Default grasps: hot → handle.
  - Risk reasons: hot, sharp, fragile, medicine; someone else's object; a bystander.
  - `declare_property` stores a fact told by a person ("it's hot").
- **Norms.**
  - General: no sharp objects or medicine to children; ask before taking someone else's object; do not change another person's routine.
  - Family: Nonna eats no sugary food; tea after 16:00.
  - The rule layer returns ALLOW, CONFIRM or DENY with reasons, and the most restrictive wins.
- **Perception.**
  - Speaker identification fuses voice, face and location. When unsure, the robot uses a merged profile with the youngest age, the lowest trust, all restrictions and no ownership.
  - Social signals: approve, reject (with a grasp constraint or a fact), stop. English and Italian.
- **Memory (SQLite).**
  - Profiles with every trust event logged, and personal preferences learned.
  - Episodes, with the "usual object" recall, which answers only when there is a clear habit.
  - Procedures with aliases and permissions.
  - A JSON snapshot of what the robot knows about a person, and a week of past episodes seeded at start.
- **Preview.**
  - Gating by trust and risk: low trust → always ask; medium → ask if risky; high → narrate. A CONFIRM from the rule layer always asks. Always/never policies are kept as evaluation baselines.
  - Narration adapted to verbosity.
  - Consent state machine: nothing moves before consent. A constraint or a fact leads to learning and a re-plan. Anyone can say stop, but only the requester can approve. Every step updates trust and the episodic memory.
- **Dialogue manager.**
  - Template intents in English and Italian: bring, routine, teach, more/less autonomy, identify, yes/no, stop.
  - Reference resolution, in this order: explicit words → pointing gesture → ownership ("my mug") → stated preference → habit from episodes → ask "which one?".
  - "Bring me X" becomes pick (with preview), go to the person, hand over.
  - A child denied for safety is offered "Shall I ask Nonna?", which notifies her.
  - With an uncertain speaker, the robot refuses with the strictest profile or asks "who is asking?". After "it's me, Nonna", it re-runs the request if the claim is plausible.
  - Routines: family-rule confirmation (tea before 16:00), one consent for the whole routine, then steps narrated.
- **Coaching.**
  - "Let me teach you Nonna's tea" or "Ti insegno il tè della nonna" open a lesson. Both give the routine `nonna_tea`, owned by Nonna, taught by the speaker, recalled by "the usual tea" or "il solito tè".
  - Each instruction is understood, executed at once (with preview according to trust) and **recorded only if it succeeded**. Examples: "put the mug on the tray", "now the teapot", "bring the tray to Nonna", "go to the counter".
  - "That's it" / "fatto" saves the routine and the robot summarises it. "Forget it" / "lascia stare" discards it.
  - While Luca teaches Nonna's routine, "the mug" is resolved with Nonna's preferences, and the steps are done on her behalf, so the personal-object norm is satisfied. Safety norms still apply to Luca.
  - Changing an existing routine goes through the rule layer: Luca may not change Nonna's routines.
- **Demo.** `python -m hrai_social.demo` runs interactions 1, 2, 3, 4 (coaching, family rule, recall) and 5 from natural sentences, a trust/gating table and the memory snapshot, on the mock robot.

## Runtime check in Gazebo (30 November 2026)

`home.world` was loaded in Gazebo Classic 11 with ROS 2 Humble, in an amd64 container emulated on the Mac. The TIAGo image could not be built there.

| Check | Result |
|---|---|
| World loads, `gazebo_ros_state` plugin | OK, no SDF errors |
| Models present at their SDF poses | 22 / 22 |
| 10 s of physics (real-time factor about 1) | All 8 objects stay on table and counter, 0.0 cm drift |
| `person_walker` | Moves `walking_person` along x = 1 m (y from −2.20 to 0.08 in the test) |

## Runtime check with TIAGo (2 December 2026)

The TIAGo image was built and run on a Linux amd64 laptop (4 cores, no GPU, software rendering). With Gazebo's window, RViz and MoveIt open, the simulation runs at a real-time factor of about 0.4.

| Check | Result |
|---|---|
| World only (Gazebo Classic 11, 8 cameras rendering it) | 22/22 models at their SDF poses, 0.00 cm drift in 10 s, walker moves, nothing else does; renders match the layout |
| TIAGo spawn | On the dock at (0.000, 0.000), yaw −0.1°; all 7 controllers active; arm tucked |
| Laser sees the walking person | In 5 of 6 scans, 17 to 61 beams on the person (220° field of view, 666 beams) |
| Wheel odometry, uncalibrated | Reports ~30 % more rotation and ~7 % more distance than ground truth; same in PAL's `empty.world`, so it is the simulated base, not our world |
| Wheel odometry, calibrated (`scripts/calibrate_base.sh`) | Within 2 % in rotation and 0.5 % in distance |
| SLAM (`slam_toolbox`) | Two runs: the first gave rotated, smeared walls; the second (no full spins, no MoveIt or GUI) was better but still had phantom walls. Replaced by the map generated from the world |
| Nav2 round trip, uncalibrated, walker paused | 4/4 goals reached, but 30–47 cm and up to 24° away from the approach poses |
| Nav2 round trip, uncalibrated, walker walking | AMCL lost (3.4 m off): the walker walked through the robot and shoved it. Fixed in `person_walker` |
| Nav2 round trip, calibrated, walker walking (`tools/nav_round_trip.py`) | 4/4 goals reached (dock → table 83 s, → counter 90 s, → armchair 130 s, → dock 45 s of simulated time). The walker waited for the robot 3 times and never touched it (closest 0.70 m, centre to centre). AMCL within 4–26 cm of ground truth. The robot stops 17–42 cm and up to 17° from the approach poses: Nav2's goal tolerance (0.25 m, 0.25 rad) plus the localization error |

Not checked yet: MoveIt reach from the approach poses, grasping. MoveIt logs an error at start for the CHOMP planner, which is not installed (OMPL, the default, loads).

## Decisions taken (and why)

| Decision | Why |
|---|---|
| Pure-Python core, ROS only behind `RobotAPI` | Develop and test the social layer on any laptop, and switch to Gazebo without changes |
| Deterministic rule layer, LLM optional | Safety must not depend on a language model |
| The blue mug starts empty; Nonna tells the robot it is hot | "Tell me": the person provides context the robot cannot perceive |
| What is learned in interaction 2 is a *personal* preference | Shows the general vs. person-specific representation asked by the guidelines |
| Conservative profile for an uncertain speaker | The robot never guesses identity when a child could be asking |
| Approval weighs more than rejection in the trust update | A rejection caught by the preview, then an approved re-plan, is a success of the preview |
| The person can point at an object ("that cup" + gesture) | "Show me" works both ways: the robot shows its plan, the person shows what they mean. It adds a modality (slide 12) |
| A known routine is approved once, then narrated step by step | Asking eight times for one tea would be the opposite of a socially intelligent robot |
| Steps of a lesson are recorded only after they succeed | A stored routine is always one the robot has actually performed |
| Teaching someone else's routine = acting on their behalf | Luca can teach Nonna's tea with Nonna's mug, without the robot asking whose mug it is; safety rules still apply to Luca |
| Two rooms only, every object with a purpose | Short video, reliable simulation, every object triggers a norm, risk or interaction |
| A moving model instead of a Gazebo actor | Actors are invisible to the laser, so Nav2 would not avoid them |
| The walking person waits for the robot | A kinematic model walks through the robot and shoves it, and AMCL gets lost; a real person would wait |
| Map generated from the world instead of SLAM | The world is known exactly; SLAM maps had phantom walls because of the base's slip. The SLAM attempt goes in the report's "harder than expected" |
| Whole table top occupied in the map | The laser sees only the legs; Nav2 would plan under the table, where the torso hits it |
| Calibrate the simulated base's odometry | Uncalibrated, Nav2 stopped 30–50 cm and up to 25° from the approach poses, too far for MoveIt to reach the objects |

## Open points

- **Highest priority:** make Nav2 stop on the approach poses. In `config/nav2_params_scan_raw.yaml`, lower `xy_goal_tolerance` (both `general_goal_checker` and `FollowPath`, which must match, or DWB rotates in place without getting closer) from 0.25 to about 0.08, and `yaw_goal_tolerance` from 0.25 to about 0.1. Check with `tools/nav_round_trip.py`.
- Then MoveIt reach and grasp from the table and counter approach poses (`plan_pick`, attachment), then the `RosRobot` backend.
- `PROJECT_PROPOSAL.md` still says the map is built with `slam_toolbox` (§3.4, §5.2, §9): update it to the generated map.
- Nav2's `robot_radius` is 0.22 m, TIAGo's base is 0.27 m: consider a footprint or a larger radius if the robot brushes the door or the furniture.
- The world name `home` clashes with PAL's `home.world` (see How to run); renaming ours would remove the trap.
- Visual preview in RViz (MoveIt display trajectory): it is the "Show me" of the title.
- Decide whether an LLM is added on top of the templates (optional) and say so in the proposal.
- Piper TTS for the robot's voice.
- Take the exact references of the seminar papers for the Related work.
- Start drafting the Introduction and Related work.
