# Progress log: Tell Me, Show Me

What has been built so far, how to run it, and what is left. The full plan is in [PROJECT_PROPOSAL.md](PROJECT_PROPOSAL.md).

## How to run

```bash
cd exchange/hrai_social
python3.10 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                 # all tests (social layer + world checks)
.venv/bin/python -m hrai_social.demo          # scripted interactions with the inner state
.venv/bin/python -m hrai_social.tablet        # talk to the robot live (user view + inner state, voice)
.venv/bin/python -m hrai_social.validation    # functional validation, report §6.3 (writes validation_results/)
```

### The demo (`exchange/hrai_social/hrai_social/demo.py`)

**What it is.** A scripted run of the project's interactions on any laptop, with no ROS, Gazebo or GPU. People "speak" with natural sentences in English or Italian. Each sentence goes through the whole social layer: speaker identification, dialogue manager, reference resolution, rule layer, gating, preview and consent, memory and trust update. Only the robot's body is simulated (`MockRobot`): it updates the world model instead of moving.

**How to use it.**

```bash
cd exchange/hrai_social
.venv/bin/python -m hrai_social.demo              # all scenes
.venv/bin/python -m hrai_social.demo 1 4          # only some scenes, in the given order
```

| Scene | What it shows |
|---|---|
| `1` | Interactions 1 and 2: "Bring me my mug" resolved from memory; preview, "No, it's hot, take it by the handle", re-plan, approval. Then "that cup": the robot asks which one, or the person points at it |
| `2b` | The preference learned in scene 1 (Nonna: mugs by the handle) applied to a cold mug |
| `3` | Interaction 3: Luca (high trust) asks for the bowl, no preview |
| `4` | Interaction 4: Luca teaches "Nonna's tea" step by step; at 11:00 the family rule asks for confirmation; at 16:30 the robot runs the routine; Luca may not change it |
| `5` | Interaction 5: knife refused to Luca with an offer to call Nonna; cookies refused because of Nonna's diet; uncertain speaker, then "It's me, Nonna" |
| `trust` | Table of how the gate changes with trust (ask vs. narrate), then "You can just do it" |
| `memory` | What the robot remembers about Nonna: trust history, preferences, episodes, usual mug |

Scenes share one memory, in the order they run, so later scenes see what earlier ones taught: for example, `2b` after `1` uses the handle preference.

**How to read the output.**
- `[Nonna]` and `[Luca]` are people; `[someone]` is a speaker the robot could not identify.
- `[TIAGo]` is what the robot says.
- Lines starting with `·` are the robot's inner state for that turn: resolved reference and its source, rule-layer decision with reasons, gate (ask or narrate), trust after the turn, what was learned, coaching steps recorded.

`tests/test_demo.py` runs all scenes and checks the key sentences, so the demo cannot silently break.

Simulation (inside the ROS 2 container, not yet checked):

```bash
ros2 launch simulation nav.launch.py world_name:=home
ros2 run simulation person_walker
```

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
| — | Furnished world, walking person, static world checks | Done; loaded in Gazebo Classic (see below) | `exchange/simulation/` |
| 7 | Dialogue manager: requests, reference resolution (words, pointing, ownership, preference, habit), clarification, refusal with offer to call, uncertain speaker, autonomy statements, routines | Done | `hrai_social/reasoning/` |
| 8 | Coaching: teaching a routine step by step, recall, permissions | Done | `hrai_social/coaching/` |
| 9 | Tablet: live console with user view, inner-state view, voice, JSONL log and snapshots, video script | Done | `hrai_social/tablet/`, `scripts/video_demo.txt` |
| 10 | Functional validation (report §6.3): references, norms, speaker uncertainty, gating cost; trust calibrated after it | Done | `hrai_social/validation/` |
| 11 | ROS backend (`RosRobot`, Nav2, MoveIt) and ROS node | To do | `hrai_social/robot_api/`, `hrai_social/ros/` |
| — | SLAM map of `home.world`, `nav.launch.py` update | To do | `exchange/simulation/` |
| — | Video, report | To do | |

## What each part does

### Scene (`exchange/simulation`)

- `worlds/home.world` is generated by `tools/generate_home_world.py` and made only of simple shapes. It has two rooms joined by a 1.2 m door. The living room has the armchair with Nonna and the robot's dock at the origin. The kitchen has a table (blue and red mug, full teapot, bowl, knife) with Luca beside it, and a counter (tray, pill box, cookie jar).
- `simulation/person_walker.py` moves a person across the living room, between the dock and the door, through `/set_entity_state`, so Nav2 must avoid a moving obstacle.
- Top view for the report: `docs/figures/home_layout.png`, drawn by `tools/plot_home_layout.py`.
- `hrai_social/tests/test_home_world.py` checks the world without a simulator:
  - the file is in sync with its generator;
  - every symbol used by the code exists in the world;
  - objects rest on their surfaces;
  - nothing overlaps;
  - the door fits the robot;
  - the approach poses are collision-free;
  - objects are within arm reach;
  - the handover distance to each person is comfortable;
  - the walking person crosses the robot's path but not the door.

  These checks found and fixed two problems: Luca was out of handover reach, and some objects were beyond arm reach.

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
  - Changing an existing routine goes through the rule layer: only its owner may change it (a general norm since the validation; before, only Luca was stopped).
- **Demo.** `python -m hrai_social.demo` runs interactions 1, 2, 3, 4 (coaching, family rule, recall) and 5 from natural sentences, a trust/gating table and the memory snapshot, on the mock robot.

### Tablet and functional validation (on `main`, 3 December 2026)

**Tablet** (`hrai_social/tablet/`, step 9). In simulation nobody speaks to the robot, so the tablet stands in for its microphone, speaker and torso tablet. You type what a person says and choose who says it; the robot answers, also aloud.
- Two views: the **tablet view** is what a person would see (the robot's words, a preview card with `[ yes ] [ no ] [ stop ]`, questions with their options); the **inner view** is what the robot thought (speaker, resolved reference, rule-layer decision, gate, trust, what it learned, world). They can run in one terminal or in two (`python -m hrai_social.tablet inner` follows the log live), which suits the video.
- Commands stand in for the perception the simulation lacks: `@luca …` (who speaks), `/unsure` (a voice the robot cannot tell apart), `/point red_mug` (a gesture), `/time 16:30`, `/move luca armchair`, `/where`, `/who`, `/memory nonna`, `/reset`.
- Voice: Piper if installed (`$PIPER_MODEL`), otherwise macOS `say`, otherwise espeak; on its own thread, so the console never waits.
- Every turn is logged to `runs/latest/turns.jsonl`, with a memory snapshot at the end: material for the report's inner representation (§6.2).
- `scripts/video_demo.txt` replays interactions 1–5 in the order of the video (`--script … --pace 1`).
- The robot behind it is a parameter: `--robot mock` today, `--robot ros` once `RosRobot` exists (step 11).

**Functional validation** (`hrai_social/validation/`, step 10, `python -m hrai_social.validation`). Seeded, under a second; writes `validation_results/validation_results.md` (tables for the report) and `.json`.

| Experiment | Result |
|---|---|
| 1 · Which object a request means: 52 hand-labelled requests (EN/IT) through the whole dialogue manager | 52 / 52 correct (39 right objects, 13 right questions), **0 wrong objects**; a random guess among the matching objects is wrong 31 % of the time |
| 2 · Norms: 184 combinations of person × object × action × recipient (+ routines, tea time), against household rules written apart from the code, plus 19 critical cases | **42 / 42 unsafe requests refused**, 0 / 142 safe requests wrongly refused, 19 / 19 critical cases |
| 3 · Unsure who is speaking (Monte Carlo, noisy cues) | With Nonna and Luca side by side: the child gets the knife in 0.1–2.5 % of trials with our conservative profile, 7–12 % when acting on the most likely person; the price is a "who is asking?" in 16–37 % of Nonna's requests. Not zero: if the camera sees the wrong person, the robot can be confidently wrong |
| 4 · What previews cost (simulated users, 5 / 10 / 30 % wrong proposals) | After the trust calibration, adaptive gating executes about as few errors as always asking for an unreliable robot (Nonna at 30 %: 2.9 against 3.6 per 100 tasks, before calibration 10.8), and saves about a quarter of the consents for a reliable one |

What the validation found, and what was changed:
- **Gesture without object words** ("bring me that" + pointing) led to an unnecessary question, and **a request without a verb** ("my cup, please") was not understood: 46 / 52 before, fixed in the dialogue manager.
- **A visiting child could change Nonna's routine**, because the rule lived only in Luca's profile. Now a general norm, as the proposal says: only its owner changes a routine.
- **Trust rose with approvals even when the robot was often wrong**, so the adaptive gating stopped previewing an unreliable robot. Trust was recalibrated (`memory/user_profiles.py`): approval +0.03, rejection (a wrong proposal) −0.12, **correction** that only adds context ("it's hot, by the handle") −0.02, stop −0.15. Trust now rises only below about one wrong proposal in five. The first rule is kept as `LEGACY_TRUST`, and the results show both. Trust still starts from each profile (Luca 0.8), so it takes a few tasks to come down.

Limits: experiments 3–4 use simulated users and cue models (they show the design's trade-offs, not what people would do: that is the study of §7); the household rules of experiment 2 are restated by the same team, so they catch slips in the code, not mistakes in the rules.

To update in `PROJECT_PROPOSAL.md` at the next merge: the trust formula of §4.3 (with the correction event) and hypothesis H3, now supported in simulation for a reliable robot.

## Runtime check in Gazebo (30 November 2026)

`home.world` was loaded in Gazebo Classic 11 with ROS 2 Humble, in an amd64 container emulated on the Mac. The TIAGo image could not be built there.

| Check | Result |
|---|---|
| World loads, `gazebo_ros_state` plugin | OK, no SDF errors |
| Models present at their SDF poses | 22 / 22 |
| 10 s of physics (real-time factor about 1) | All 8 objects stay on table and counter, 0.0 cm drift |
| `person_walker` | Moves `walking_person` along x = 1 m (y from −2.20 to 0.08 in the test) |

Not checked yet, because it needs the TIAGo image on a Linux amd64 machine: robot spawn, laser seeing the person, SLAM map, Nav2 through the door, MoveIt reach.

## Decisions taken (and why)

| Decision | Why |
|---|---|
| Pure-Python core, ROS only behind `RobotAPI` | Develop and test the social layer on any laptop, and switch to Gazebo without changes |
| Deterministic rule layer, LLM optional | Safety must not depend on a language model |
| The blue mug starts empty; Nonna tells the robot it is hot | "Tell me": the person provides context the robot cannot perceive |
| What is learned in interaction 2 is a *personal* preference | Shows the general vs. person-specific representation asked by the guidelines |
| Conservative profile for an uncertain speaker | The robot never guesses identity when a child could be asking |
| Trust is calibrated: an error weighs four times an approval, a correction that only adds context weighs little | Trust must follow the robot's reliability, otherwise the adaptive gating stops previewing an unreliable robot (validation experiment 4). Interaction 2 still ends with Nonna's trust slightly higher: "it's hot, by the handle" is context, not a robot error |
| The person can point at an object ("that cup" + gesture) | "Show me" works both ways: the robot shows its plan, the person shows what they mean. It adds a modality (slide 12) |
| A known routine is approved once, then narrated step by step | Asking eight times for one tea would be the opposite of a socially intelligent robot |
| Steps of a lesson are recorded only after they succeed | A stored routine is always one the robot has actually performed |
| Teaching someone else's routine = acting on their behalf | Luca can teach Nonna's tea with Nonna's mug, without the robot asking whose mug it is; safety rules still apply to Luca |
| Two rooms only, every object with a purpose | Short video, reliable simulation, every object triggers a norm, risk or interaction |
| A moving model instead of a Gazebo actor | Actors are invisible to the laser, so Nav2 would not avoid them |

## Open points

- **Highest priority:** open `home.world` in Gazebo, build the map, update `nav.launch.py` (map and initial pose 0, 0, 0). Navigation, obstacle avoidance, the visual preview and the video all depend on it.
- Visual preview in RViz (MoveIt display trajectory): it is the "Show me" of the title.
- Decide whether an LLM is added on top of the templates (optional) and say so in the proposal.
- Piper TTS for the robot's voice.
- Take the exact references of the seminar papers for the Related work.
- Start drafting the Introduction and Related work.
