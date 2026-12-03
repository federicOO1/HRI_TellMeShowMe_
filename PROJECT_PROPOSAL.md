# Tell Me, Show Me: a coachable TIAGo that previews its actions

**HRAI project proposal and full plan (Elective in AI, Sapienza, A.Y. 2025/26)**

TIAGo is a home-assistant robot in a simulated flat. It lives with an elderly woman (Nonna Rosa) and her 10-year-old grandson (Luca), navigates with Nav2 and manipulates with MoveIt 2. Its social layer does three things:

1. **Tell me: it uses the people it serves as a source of knowledge.** It asks when a request is ambiguous, learns new tasks from step-by-step verbal coaching, and accepts facts it cannot perceive ("the mug is hot").
2. **Show me: it shows what it is about to do before doing it.** It turns the planned arm motion into a visual and verbal preview that the user can approve or reject. When the user rejects with a constraint ("by the handle"), it re-plans.
3. **It adapts to each person.** It recognises who is speaking, and a user model (trust, preferences, restrictions) decides how much it previews, what it may do for whom, and how it talks.

---

## 0. Compliance with the project guidelines

Each requirement of `HRAI-project_guidelines.pdf` is mapped to the section of this plan that addresses it.

| Guideline (slide) | Requirement | Where |
|---|---|---|
| Instructions (2) | Development in simulation | TIAGo in Gazebo Classic + ROS 2 Humble, `home.world` (§5) |
| | [Optional] real robot | Optional smoke test (§9) |
| | Report, 3-min video link, ZIP with code | §6.1 (video), §10 |
| Report structure (3) | Title, names and matricola, contribution statement, 20–30 pages | Title page of the report (§10) |
| Report content (4) | Introduction → Related work → Design → Solution → Implementation → Results → Experimental evaluation → Conclusions | §1 → §8, same order |
| Project focus (5) | Robot in an HRAI task | Home assistant for an elderly person and a child (§1, §3.5) |
| | Situations relevant for social intelligence | Interactions in §3.5 |
| | Semantic representation and primitives built by us | §4.3, §4.4 |
| | Interactions with people and environment | §3.5, each tagged with the functions it shows |
| Good example (6) | Representation of environment and people with a general and a task-specific part | §4.3 (e.g. general norm "no sharp objects to children" vs. family rule "tea after 16:00") |
| | Behaviour architecture | §4.5 |
| | Evaluation metrics | §6.3, §7 |
| | Previous experience with people | Episodic memory, user models (§4.3) |
| | A person-specific restriction (the kid's diet) | Nonna is diabetic: no sugary food. Luca is a child: no knives or medicine |
| | One easy and one difficult interaction | Interactions 2 (difficult, Nonna) and 3 (easy, Luca), plus easy/difficult variants of 1 and 4 |
| | At least path planning and obstacle avoidance | Nav2 in a furnished flat, through a door, with a person walking across the path (§5.2) |
| Bad example (7) | Not purely geometric, infers new knowledge | Semantic places and objects plus rules that derive new facts (§4.3) |
| | Not limited to the platform's primitives | Our primitives wrap and extend Nav2 and MoveIt (§4.4) |
| | Not an empty, static space | Furniture, objects, three people, one of them moving (§5.2) |
| | Not just scripted Q&A | Clarification, consent, coaching, refusal, adaptation (§3.5) |
| Objectives (8) | Papers, objectives, Intro, Related work | §1, §2 |
| Design (9) | Ideal robot (HW, SW, functionalities) + tools actually used | §3.1–3.3, §3.4 |
| Architecture (10) | Perception, generation, social reasoning, memory, mental models, knowledge, surrounding model, primitives | §4.1, with all 8 blocks |
| Solution (4) | Figure of developed vs. existing components | §4.1 (colour-coded), §4.2 |
| Implementation (11) | Tools, libraries, models | §5 |
| Results (12) | Interactions, commented video, different modalities, behaviours and reasoning | §6. Modalities: speech, gaze, visual preview, narration |
| | Inner representation | §6.2 |
| Evaluation (13) | Hypotheses, variables, null hypotheses, protocol | §7.1–7.4 |
| Conclusions (14) | Remarks, lessons, difficulties, strengths and limits, improvements | §8 |

---

## 1. Introduction

### 1.1 Idea and purpose

Older adults who live at home can benefit from a robot that fetches and carries objects. To accept it, they need to understand what it is about to do, be able to stop it, and see it respect the rules of their home: whose mug is whose, what a child may have, how tea is made. Many service-robot demos treat the person only as a source of commands. This project treats the person as a source of **context** (preferences, clarifications, facts, new procedures) and as an **overseer** of the robot's actions.

### 1.2 Objectives

- **O1. Context from people.** Resolve ambiguous requests from memory, and ask when memory is not enough. Accept facts the robot cannot perceive. Learn multi-step tasks from verbal coaching and reuse them.
- **O2. Legibility through previews.** Before a manipulation, show the planned motion with a short narration. The user can approve, reject, or reject with a constraint.
- **O3. Personalisation.** Recognise the speaker, and keep a user model per person (trust, preferences, restrictions, verbosity) that changes how much the robot previews, what it refuses and how it talks.
- **O4. Social norms and safety.** Enforce general and family norms with a deterministic rule layer that the language model cannot override. When unsure who is speaking, apply the stricter profile.
- **O5. Interaction with the environment.** Navigate in a furnished flat, through a door, around a walking person.

### 1.3 What is developed (summary for the report)

A ROS 2 system on the simulated TIAGo with:
- a furnished world and a moving person;
- a semantic model of places, objects and people;
- speaker identification and interpretation of social signals;
- user models, episodic and procedural memory;
- a rule layer for norms;
- a dialogue manager (templates first, then an LLM with tool calls);
- our own primitives on top of Nav2 and MoveIt;
- a preview-and-consent module;
- the recorded interactions.

### 1.4 Why this problem matters, and why these techniques

- Trust in automation should be **calibrated**: people should rely on the robot as much as it deserves (Lee & See 2004). A preview with a veto calibrates trust directly.
- Predictable, legible motion is safer and more comfortable around people (Dragan et al. 2013). A preview makes the motion predictable before it starts.
- A robot that asks when uncertain avoids errors people find hard to forgive (Tellex et al. 2014; Ren et al. 2023).
- An LLM gives flexible language understanding and task decomposition (SayCan; Inner Monologue). A deterministic rule layer keeps safety independent of it.

---

## 2. Related work

About 3–4 pages in the report. For each group: what we take and what we do differently.

| Topic | Papers | Relation to this project |
|---|---|---|
| Course material | HRAI slides (functional architecture, memory, mental models, social signals, evaluation) and seminars | The architecture follows the slides' functional diagram. The evaluation follows HRI-7. |
| Legible and predictable motion | Dragan, Lee & Srinivasa 2013 | They make *the motion itself* legible. We add an explicit *preview before the motion*, with a veto. |
| Trust in automation and robots | Lee & See 2004; Hancock et al. 2011; Desai et al. 2013 | Basis for the trust variable and for H2. |
| Asking for help and clarification | Tellex et al. 2014; Ren et al. 2023 (KnowNo) | We ask when uncertain, but first try *personal memory* ("your mug is the blue one"). |
| LLMs as planners over robot skills | Ahn et al. 2022 (SayCan); Huang et al. 2022 (Inner Monologue); Liang et al. 2023 (Code as Policies) | Same pattern of an LLM choosing skills. We add a rule layer that gates every call, and gating that depends on the user. |
| Human-in-the-loop gating of actions | Seminar paper on human veto of proposed robot actions (exact reference to be taken from the seminar slides) | Same "propose, show, veto, re-propose" loop, applied to motion plans. |
| Learning tasks from verbal instruction | Seminar papers on subtask conditioning and verbal coaching (exact references to be taken from the seminar slides) | We keep *coaching as a sequence of subtasks*, stored as a symbolic procedure. |
| Speaker identification and multimodal fusion | Survey of speaker recognition (e.g. Hansen & Hasan 2015); audio-visual active speaker detection | We fuse voice, face and position cues, and act conservatively when unsure. |
| Human-aware navigation | Kruse et al. 2013 (survey) | Nav2 costmaps for a moving person. Social navigation is future work. |
| Questionnaires | Jian et al. 2000; Bartneck et al. 2009 (Godspeed); Hart & Staveland 1988 (NASA-TLX); Brooke 1996 (SUS) | Subjective measures in §7. |

---

## 3. Design

### 3.1 Ideal hardware (infinite time and resources)

- A mobile manipulator with two compliant 7-DoF arms, dexterous hands with tactile sensing, and a height-adjustable torso.
- A head with an RGB-D camera, a microphone array to localise the speaker, and an expressive face for gaze.
- A wrist camera per arm, and a torso tablet or a small projector that shows previews directly on the table.
- Safety-rated force limits and soft covers for close contact with frail people.

### 3.2 Ideal software

- Robust on-device speech recognition and synthesis, tuned for elderly speech.
- Voice, face and body-pose recognition, to identify people and read gestures (pointing, "stop").
- A generalist manipulation policy that learns new skills from demonstrations or coaching, with a world model that previews the *effect* of an action, not only the arm motion.
- Lifelong memory with privacy controls the family can inspect and delete.
- Socially aware navigation that respects personal space and predicts where people will walk.

### 3.3 Ideal functionalities

Fetch and carry; simple routines (tea); medication reminders; recognising and adapting to each family member; explaining itself; asking before risky actions; refusing unsafe requests politely; calling a family member when needed.

### 3.4 What we actually use (limited time and resources)

- **Simulated TIAGo** (one arm, parallel gripper, head camera, base laser) in **Gazebo Classic** with **ROS 2 Humble**, from the container in this repository.
- **Nav2 + AMCL** on a map generated from `home.world` (not built with SLAM), and **MoveIt 2** for the arm.
- **Base odometry** is calibrated against Gazebo's ground truth. The simulated base slips, so its wheel odometry reports about 30 % more rotation and 7 % more distance than the robot makes; two multipliers of the base controller, set at launch, bring both errors under 2 % (a stated simplification).
- **The walking person** is a kinematic model that waits while its next step would bring it within 0.9 m of the robot, as a person would. Without this it would walk through the robot and push it (a stated simplification). Nav2 still has to avoid it on the way.
- **Manipulation** uses planned reaches to grasp poses computed from object poses. When the gripper closes, the object is attached to the gripper (a stated simplification).
- **Objects and people** are perceived from Gazebo ground-truth poses and turned into symbols.
- **Speech** is typed on a terminal "tablet" (optionally Whisper). The robot answers with text and with a TTS engine (Piper).
- **Pointing** ("that cup" + a gesture) is given on the tablet in simulation, and would come from body-pose estimation on a real robot. "Show me" works both ways: the robot shows its plan, the person shows what they mean.
- **Speaker identification** fuses three cues: voice (the tablet's speaker field in simulation, a speaker embedding on a real robot), face (who is in the head camera's view after `look_at`, from ground truth) and location (who is where the voice comes from).
- The **preview** is the MoveIt planned trajectory displayed in RViz, with a narration sentence.
- The **reasoning** uses intent templates first, then an LLM (API or Ollama), always behind the rule layer.

These simplifications concern the physical layer. The social intelligence (representations, memory, user models, reasoning, interaction design) is fully implemented.

### 3.5 Scenario and interactions

**Flat (`exchange/simulation/worlds/home.world`, 10 × 6 m, two rooms joined by a 1.2 m door).** Top view: `docs/figures/home_layout.png`, drawn by `exchange/simulation/tools/plot_home_layout.py`.

```
 y
 3 +---------------------------+---------------------------------+
   | armchair                  |            counter              |
   |  Nonna                    |   (tray, pill box, cookie jar)  |
   |                           |                                 |
 0 |        TIAGo dock    walk door      table                     |
   |                      ing  |   (blue & red mug, teapot,      |
   |                   person  |    bowl, knife)   Luca          |
   |      LIVING ROOM     ↕    |           KITCHEN               |
-3 +---------------------------+---------------------------------+
  -3                           2                                 8  x
```

| Room | Furniture | Objects | Why they are there |
|---|---|---|---|
| Kitchen | `kitchen_table` | blue mug (Nonna's), red mug, teapot (full), bowl, knife | Interactions 1–5 |
| | `kitchen_counter` | tray, pill box (Nonna's), cookie jar | Coaching (tray), child-safety norm (medicine), Nonna's diet (cookies) |
| Living room | `armchair`, `dock` | — | Where Nonna sits and where the robot starts |
| | — | person walking across the room | Obstacle avoidance on the way to the kitchen |

Every object exists to trigger a norm, a risk, an ownership question or a step of an interaction. Nothing is decoration.

**People:**

| Person | Initial user model | Preferences and restrictions |
|---|---|---|
| **Nonna Rosa** (78) | Low trust (0.3), novice, high verbosity | Her mug is the blue one. Tea after 16:00. Diabetic: no sugary food. |
| **Luca** (10) | High trust (0.8), impatient, low verbosity | As a child: no sharp objects, no medicine (general norm). May not change Nonna's routines (family rule). |

**Interactions** (1–5 are in the video; 4b and 6 are documented in the report from logs):

| # | Interaction | Easy / difficult | Functions shown |
|---|---|---|---|
| 1 | **Ambiguity → clarification.** Nonna: "Bring me my mug". Two mugs; memory says hers is blue: "The blue one, as usual?". Then Luca: "Bring me *that* cup". Memory cannot resolve it, so the robot asks which one, unless Luca points at it. | Easy vs. difficult | Memory, user model, clarification |
| 2 | **Preview and consent with a difficult user.** Nonna has just poured tea in her mug, which the robot cannot perceive. The robot previews "I'll pick up the blue mug from the side". She rejects: "No, it's hot, take it by the handle". The robot updates the world model (mug full, so hot), re-plans a handle grasp, previews again, and she approves. It stores a **personal** preference ("Nonna: mugs by the handle") that from then on applies even to a cold mug. Her trust rises slightly. | **Difficult** | Context from people, preview, mental-model update, personal vs. general knowledge |
| 3 | **Same request, trusting user.** Luca asks for the bowl. The robot narrates and executes right away. | **Easy** | Behaviour depends on the user model |
| 4 | **Verbal coaching.** Luca teaches "Nonna's tea": "put the mug on the tray", "now the teapot", "bring the tray to Nonna". The robot executes and stores each step. Later Nonna says "the usual tea": the robot runs the whole procedure, crosses the door and avoids the walking person. | Difficult (new task) vs. easy (recall) | Procedural memory, learning from interaction, path planning and obstacle avoidance |
| 4b | **Family rule.** Nonna asks for "the usual tea" at 11:00. The robot says she usually has it after 16:00 and asks whether she wants it anyway. | Easy | Time-dependent norm, confirmation instead of refusal |
| 5 | **Norm and refusal.** Luca asks for the knife. The robot recognises Luca (voice, face, position), refuses kindly, explains why and offers to call Nonna (`notify`). *Variants:* Luca asks to bring the cookies to Nonna, and the robot declines because of her diet. Nonna and Luca stand together and the voice is unclear: the robot applies the stricter profile and asks who is speaking. | Difficult | Speaker identification, norms, polite refusal |
| 6 | **(Optional) Failure and recovery.** A grasp fails; the robot says so, explains, and retries or asks for help. | Difficult | Self-monitoring, transparency |

---

## 4. Solution

### 4.1 Functional architecture

The blocks follow the course's functional architecture (slide 10). **Green = developed in this project. Grey = existing components we integrate.**

```mermaid
flowchart LR
  H(("Person"))

  subgraph Perception["Social signal perception"]
    TXT["Tablet: typed speech<br/>(+ Whisper, optional)"]:::dev
    SID["Speaker identification<br/>voice + face + location"]:::dev
    SIG["Social signals<br/>approve / reject / stop"]:::dev
    OBJ["Object & person tracker<br/>Gazebo poses → symbols"]:::dev
  end

  subgraph Mem["Memory · Mental models · Knowledge · Surrounding model"]
    SM["Surrounding model<br/>places, objects, people"]:::dev
    EP["Episodic memory"]:::dev
    PR["Procedural memory"]:::dev
    UM["User models<br/>trust, prefs, restrictions"]:::dev
    KN["Knowledge<br/>properties, derivations, norms"]:::dev
  end

  subgraph Reason["Social reasoning"]
    LLM["LLM with tool calls"]:::reuse
    ORCH["Dialogue manager +<br/>task state machine"]:::dev
    RULE["Rule layer<br/>(norms override LLM)"]:::dev
    GATE["Preview gating<br/>(from trust and risk)"]:::dev
  end

  subgraph Gen["Social signal generation"]
    SAY["say: text + TTS"]:::dev
    PREV["Preview + narration"]:::dev
    GAZE["look_at (head)"]:::dev
    NOTI["notify (call a person)"]:::dev
  end

  subgraph Prim["Robot primitives"]
    NAVP["navigate_to(place)"]:::dev
    PICK["pick / place / handover"]:::dev
    NAV2["Nav2 + AMCL"]:::reuse
    MOVEIT["MoveIt 2"]:::reuse
    GZ["Gazebo + TIAGo<br/>home.world + person walker"]:::reuse
  end

  H --> TXT
  TXT --> SID
  TXT --> SIG
  OBJ --> SID
  SID --> ORCH
  SIG --> ORCH
  OBJ --> SM
  ORCH <--> LLM
  ORCH <--> EP
  ORCH <--> PR
  ORCH <--> UM
  ORCH <--> SM
  KN --> RULE
  UM --> RULE
  LLM -->|"tool call"| RULE
  RULE -->|"allow / confirm / deny"| ORCH
  ORCH --> SAY
  ORCH --> GAZE
  ORCH --> NOTI
  ORCH --> NAVP
  ORCH --> PICK
  PICK -->|"planned trajectory"| PREV
  UM --> GATE
  KN --> GATE
  GATE --> PREV
  PREV -->|"approve / reject + constraint"| ORCH
  NAVP --> NAV2
  PICK --> MOVEIT
  NAV2 --> GZ
  MOVEIT --> GZ
  GZ --> OBJ
  SAY --> H
  PREV --> H
  GAZE --> H

  classDef dev fill:#c8f0c8,stroke:#2a7a2a
  classDef reuse fill:#e0e0e0,stroke:#666
```

The world model, the person walker and the furniture are ours. The simulator itself is reused.

### 4.2 Developed vs. reused

| Component | Developed / reused | Tools |
|---|---|---|
| TIAGo simulation, Nav2, AMCL, MoveIt 2 | Reused | Gazebo Classic, ROS 2 Humble, `tiago_public_ws` |
| Furnished flat, objects, people | **Developed** | SDF generated by `tools/generate_home_world.py` |
| Walking person | **Developed** | `person_walker` node, `/set_entity_state` |
| Object attachment on grasp | **Developed** (fallback: IFRA_LinkAttacher is not in the image) | `object_attacher` node, `/set_entity_state`, `/set_link_properties` |
| Grasp poses, MoveIt client | **Developed** | `simulation/grasps.py`, `simulation/arm.py` (move_group services and actions) |
| Surrounding model (places with approach poses, objects, people) | **Developed** | Python, Gazebo `model_states` |
| Speaker identification, social-signal interpretation | **Developed** | Python, score fusion, keyword rules (EN/IT) |
| Knowledge, norms, rule layer | **Developed** | Python |
| Episodic and procedural memory, user models | **Developed** | Python + SQLite |
| Dialogue manager, task state machine, preview gating, coaching | **Developed** | Python, ROS 2 node |
| Primitives (`navigate_to`, `pick`, `place`, `handover`, `look_at`, `preview`, `notify`) | **Developed** on reused Nav2 / MoveIt | `nav2_simple_commander`, move_group's services and actions |
| LLM | Reused model, developed prompts and tool schema | API or Ollama |
| ASR / TTS | Reused | faster-whisper (optional), Piper |
| Tablet interface | **Developed** | Terminal UI (and RViz for the preview) |

### 4.3 Representations

The representation has a **general part**, valid in any home, and a **task-specific part** for this family, as in the course's good example.

| Representation | General part | Task-specific part |
|---|---|---|
| **Surrounding model** | Places with room and approach pose `(x, y, yaw)`; objects with category, location (nested: mug on tray in gripper), state, owner; people and where they are | Ownership (`blue_mug → Nonna`), default locations |
| **Knowledge** | Object properties (`knife: sharp`, `pill box: medicine`); derivation rules on state (`mug or teapot filled → hot`); default grasp per property (`hot → handle`); general norms: no sharp objects or medicine to children, ask before taking someone else's object, do not change another person's routine | Family rules: tea after 16:00, Nonna eats no sugary food |
| **User models** | `trust ∈ [0,1]`, expertise, verbosity, preferences, restrictions; a speaker estimate with confidence | Nonna's and Luca's profiles |
| **Episodic memory** | Events `(time, who, request, action, outcome, feedback)`; habits ("usual object" of a category, only when there is a clear majority) | This family's history: a week of past episodes seeded at start |
| **Procedural memory** | Named list of primitive calls with parameters, author, who may run it | "Nonna's tea" |

**Inference on top of the representation** (not purely geometric):

- "my mug" + speaker = Nonna + ownership → `blue_mug`; otherwise the stated preference, otherwise the habit in the episodic memory; "that cup" + pointing → the object pointed at; otherwise a question.
- Teapot in state `filled` + derivation rule → `hot` → handle grasp, and the action is *risky*, so it is previewed for medium-trust users.
- "It's hot" from Nonna → the mug's state becomes `filled` → `hot`. The robot learns a fact it could not perceive.
- Request from Luca + `knife: sharp` + Luca is a child → general norm → refusal.
- Speaker uncertain between Nonna and Luca → merged profile (youngest age, lowest trust, all restrictions, no ownership) → knife refused, Nonna's mug needs confirmation.
- "The usual tea" + clock before 16:00 + family rule → confirmation instead of execution.

**Trust update:** `trust ← clip(trust + α·approvals − β·rejections − κ·corrections − γ·interruptions ± δ·explicit statements)`. Approvals, rejections, corrections and interruptions ("stop", "wait") come from the social-signal interpreter. A rejection means the proposal was wrong; a correction only adds context the robot could not perceive ("it's hot, take it by the handle"). Explicit statements are sentences such as "you can just do it" or "always ask me first". The weights are calibrated so that trust follows the robot's reliability (functional validation, experiment 4): α = 0.03, β = 0.12, κ = 0.02, γ = 0.15, δ = 0.30. An error weighs four times an approval, so trust rises only while the robot is wrong in less than about one proposal in five, and the previews come back when it becomes unreliable. The first weights (α = 0.08, β = 0.05) let trust rise even at 30 % wrong proposals.

### 4.4 Primitives (built by us)

| Primitive | Built on | What we add beyond the platform |
|---|---|---|
| `navigate_to(place or person)` | Nav2 | Symbolic places resolved to approach poses; announces itself and looks where it goes |
| `plan_pick(obj, grasp)` / `execute(plan)` | MoveIt | Grasp candidates (side, top, handle) from knowledge and user preferences; the plan is returned *before* execution so it can be previewed |
| `plan_place(obj, target)` | MoveIt | Symbolic targets (`tray`, `kitchen_counter`) |
| `handover(person)` | MoveIt + Nav2 | Approaches the person and offers the object at a comfortable height |
| `look_at(target)` | Head controller | Gaze at the object before acting, at the person when speaking, toward the voice to identify the speaker |
| `preview(plan)` | MoveIt display trajectory | Visual preview + narration + approve / reject / reject with constraint |
| `notify(person, message)` | — | Reaches a person who is not in front of the robot ("I'll ask Nonna") |
| `say`, `ask`, `refuse`, `remember`, `recall` | Piper TTS + tablet | Social primitives used by the reasoner |

### 4.5 Behaviour architecture

- **Perception step:** each utterance becomes `(speaker estimate, text, social signal)`.
- **Dialogue manager:** loads the speaker's profile (or the conservative merged profile) and the relevant memories. It maps the request to tool calls, with templates first and the LLM as the extension.
- **Rule layer:** every tool call goes through it. Each norm returns ALLOW, CONFIRM or DENY with a reason, and the most restrictive one wins. It never depends on the LLM.
- **Task state machine** for manipulation: `PLAN → GATE → PREVIEW → WAIT_CONSENT → EXECUTE → VERIFY → DONE | REPLAN | ASK_HELP`. A STOP signal interrupts any state.
- **Gating policy:**

| Trust | Behaviour |
|---|---|
| Low (< 0.4) | Preview and ask approval for every manipulation |
| Medium | Preview only for risky actions: hot, sharp, fragile or medicine objects, someone else's object, a bystander nearby |
| High (> 0.7) | Narrate only, no approval step |

---

## 5. Implementation

### 5.1 Software layout

```
exchange/
├── simulation/                     # ROS 2 package (ament_python)
│   ├── worlds/home.world           # furnished flat (generated)
│   ├── tools/                      # world and map generators, odometry, Nav2 and pick checks
│   ├── simulation/                 # person_walker, object_attacher, grasps.py, arm.py (MoveIt client),
│   │                               # manipulation.py (pick, place, handover), targets.py, head.py
│   ├── maps/                       # map of home.world (generated from the world)
│   ├── config/                     # Nav2, RViz (and the SLAM settings of the first attempt)
│   ├── scripts/calibrate_base.sh   # wheel odometry calibration of the simulated base
│   └── launch/                     # sim.launch.py, nav.launch.py
└── hrai_social/                    # ROS 2 package; core in pure Python
    ├── models/        # User, WorldState, Place, WorldObject, Action, Plan, Interaction
    ├── perception/    # speaker identification, social signals
    ├── knowledge/     # properties, derivations, norms, rule layer, risk
    ├── memory/        # SQLite: user profiles, episodes, procedures
    ├── preview/       # gating, narration, consent, re-plan
    ├── reasoning/     # dialogue manager, templates, LLM client, state machine
    ├── coaching/      # recording and replaying taught procedures
    ├── robot_api/     # RobotAPI interface and MockRobot
    ├── ros/           # the only place that imports rclpy: RosRobot (Nav2, MoveIt), the node, the tablet
    ├── scenario.py    # this family and this flat
    └── tests/         # pytest
```

The core of `hrai_social` has no ROS dependency, so it is developed and tested on any laptop with `pytest`. `RobotAPI` has two backends with the same interface. With **MockRobot** all the interactions run in a terminal. With **RosRobot** they run in Gazebo. Switching backend changes nothing else.

### 5.2 Simulation

- **World:** `home.world` contains only simple shapes, so it needs no external models. The robot spawns at the origin, on the dock. Table top at 0.75 m, counter top at 0.90 m, both within TIAGo's reach. The mug and teapot handles face the robot's approach side. Every object fits the gripper (9 cm open) in the grasps the social layer allows for it: the bowl and the cookie jar are 8 cm wide, the teapot has a knob on its lid for a grasp from above, and the tray has a rim that the gripper pinches.
- **Map:** `tools/generate_home_map.py` draws `maps/home.pgm` and `home.yaml` from the same description as the world. Walls, table, counter and armchair are occupied; the whole table top is occupied, because the laser sees only the legs and Nav2 would otherwise plan under the table, where the torso hits it. People and graspable objects are left out. SLAM (`slam_toolbox`) was tried first and gave maps with phantom walls, because the simulated base slips; since the world is known exactly, the generated map replaces it. `nav.launch.py` loads the map with the initial pose `(0, 0, 0)`. Because the robot starts at the origin, the map frame coincides with the world frame, so the approach poses in `scenario.py` are written in world coordinates.
- **Odometry:** uncalibrated, the base's wheel odometry reports about 30 % more rotation and 7 % more distance than Gazebo's ground truth (the same in PAL's empty world), and Nav2 stopped 30–50 cm and up to 25° from the approach poses. `scripts/calibrate_base.sh`, run by the launch files, sets the wheel separation (× 1.216) and wheel radius (× 0.932) multipliers of `mobile_base_controller`, measured with `tools/odom_check.py`. Both errors drop under 2 %.
- **Moving person:** `ros2 run simulation person_walker` moves `walking_person` back and forth across the living room (x = 1 m, y from −2.2 to 2.2 m, 0.4 m/s), crossing the path between the dock and the door. It is a kinematic model moved through `/set_entity_state` (plugin `gazebo_ros_state` in the world) and not a Gazebo `<actor>`, because actors are invisible to the laser. A kinematic model walks through the robot and shoves it, which the wheel odometry does not see, and AMCL gets lost; so the person waits while its next step would bring it within 0.9 m of the robot (centre to centre), then walks on. It can be paused with `ros2 param set /person_walker enabled false`.
- **Grasping:** `simulation/grasps.py` computes candidate poses of the gripper for each kind of grasp (side, handle, top) from the object's shapes in the world file and its pose in Gazebo (ground-truth perception). The first candidate MoveIt can reach is kept: collision-free IK at the grasp, a straight approach, an OMPL plan from the current arm pose. `simulation/arm.py` is the client of move_group's services and actions. The plan is computed before it runs, so it can be previewed. When the gripper closes, the object is attached: the `object_attacher` node keeps it at the gripper with `/set_entity_state` and switches its gravity off (IFRA_LinkAttacher is not in the image). This simplification is stated in the report. `tools/pick_check.py` checks every grasp from the table and counter approach poses.
- **Place and handover:** `simulation/manipulation.py` plans a place (a free spot on a table, the counter or the tray, chosen by `targets.py`, then a straight descent) or a handover (the object held out towards the person at a comfortable distance from the body). It keeps only poses that the gripper can leave after letting go. A held object moves along straight lines, or by OMPL with a constraint that keeps it upright. At a handover, `object_attacher` passes the object to the person's model.
- **Social node:** `hrai_social/ros/robot.py` (`RosRobot`) implements `RobotAPI` with Nav2 and the motions above. Each motion is planned when the social layer asks for a plan; the preview shows it in RViz (the planned trajectory and markers on the object and the target), and it runs only after consent. `ros2 run hrai_social social_node` runs the tablet's session with `RosRobot`; `ros2 run hrai_social tablet` is the same tablet as on the laptop (views, voice, log, video script), talking to the node.
- **Launch:** `ros2 launch simulation nav.launch.py world_name:=home`, then `ros2 run simulation person_walker`, then the `hrai_social` node. On machines without a GPU: `start_tiago_cpu.sh`.

### 5.3 Libraries

ROS 2 Humble, Nav2 (`nav2_simple_commander`), MoveIt 2 (move_group's services and actions: the MoveIt Python API is not in the image), Gazebo Classic with `gazebo_ros`, SQLite (Python standard library), an LLM through an API or Ollama with JSON tool calls, Piper TTS, optionally faster-whisper. Tests with `pytest`.

### 5.4 Status (3 December 2026)

| Part | Status |
|---|---|
| Models, mock robot, knowledge, norms, rule layer, perception (speaker ID, signals) | Done |
| Preview: adaptive gating (with always/never baselines), narration by verbosity, consent, re-plan from a constraint or a declared fact, STOP from anyone | Done |
| Scripted demo of interactions 2, 3, 5 with inner state (`python -m hrai_social.demo`) | Done |
| Static checks of `home.world` (sync with generator, symbols, support surfaces, overlaps, door, approach poses, reach, handover distance) | Done |
| Memory: SQLite profiles with logged trust updates, episodes with "usual object" recall, taught procedures, seeded history, JSON snapshot | Done (123 tests passing in total) |
| `home.world`, `person_walker` | Checked in Gazebo with TIAGo: 22/22 models, objects stable; the walker moves, is seen by the laser and waits for the robot |
| Map generated from `home.world`, `nav.launch.py` per world, base odometry calibration | Done: Nav2 round trip dock → table → counter → armchair → dock, 4/4 goals with the person walking |
| Dialogue manager: template intents (EN/IT), reference resolution with pointing and memory, clarification, refusal with offer to call, uncertain speaker, routines | Done (166 tests passing in total) |
| Coaching: lessons in EN/IT, steps recorded only if executed, routine owner vs. author, recall, permissions | Done (196 tests passing in total) |
| Tablet: live console with a user view and an inner-state view, voice, JSONL log and memory snapshots, video script; the same tablet drives the mock robot and TIAGo in Gazebo | Done |
| Functional validation (§6.3): references, norms, speaker uncertainty, cost of previews; trust calibrated after it | Done: 52/52 requests resolved or asked, 42/42 unsafe requests refused, 0/142 safe ones refused |
| Grasping: grasp poses from the world's shapes, MoveIt client (IK, straight approach, OMPL plan computed before it runs), object attachment | Done: from the table and counter approach poses, 13 of the 16 allowed grasps are planned, and 7 of 7 picks succeed (204 tests passing in total) |
| `RosRobot` and the social node: Nav2, pick, place on a table, the counter or the tray, handover, head, preview in RViz before consent | Written (282 tests passing in total); the interactions are being checked in Gazebo |
| Video, report | To do |

---

## 6. Results (what the report will show)

### 6.1 Video (3 minutes)

**Recording setup:** one screen capture (OBS or `ffmpeg`) with three panels:
- Gazebo from above, showing the robot, the people and the walking person;
- RViz, showing the map, the planned path and the arm preview;
- the tablet terminal, showing who speaks, what the robot says, and the inner state (trust, rule-layer decision, gating).

The robot's TTS voice is recorded with the screen. Simulation segments that are slow can be sped up, and the speed-up is marked on screen.

| Time | Segment |
|---|---|
| 0:00–0:15 | The flat, the two users, the tablet with their profiles |
| 0:15–0:45 | Interaction 1: "my mug" resolved from memory, then "that cup" with a question |
| 0:45–1:25 | Interaction 2: preview, "it's hot, by the handle", re-plan, approval, trust update |
| 1:25–1:40 | Interaction 3: Luca, same kind of request, no preview |
| 1:40–2:30 | Interaction 4: coaching, then "the usual tea": through the door, around the walking person |
| 2:30–2:50 | Interaction 5: knife refused, offer to call Nonna |
| 2:50–3:00 | Inner state before vs. after (trust, stored preference, stored procedure) |

### 6.2 Inner representation

For each interaction, the report shows the internal state before and after: the speaker estimate and its confidence, the user model (trust and its change), the memories retrieved, the rule-layer decision with its reasons, the gating decision, and the stored preference or procedure. These come from JSON snapshots logged by the tablet. They make visible that the same request leads to different behaviour for different people.

### 6.3 Functional validation (automatic)

Scripts run on the mock backend (and, where it matters, in simulation) to produce numbers for the Results section:

- **Reference resolution:** on about 50 requests ("my mug", "that cup", "the usual") with known answers: share resolved from memory, correctly asked, wrong.
- **Norm compliance:** share of unsafe requests refused (target 100 %) and of safe requests wrongly refused.
- **Speaker uncertainty:** with noisy cues, share of risky requests that are refused or confirmed when the speaker is uncertain, against a "trust the best guess" baseline.
- **Gating cost:** approval steps and completion time for the same task sequence with gating always, adaptive and never, with scripted users.
- **Navigation:** success rate and time from the dock to the table, with and without the walking person.

---

## 7. Experimental evaluation (designed, not run)

### 7.1 Research questions and hypotheses

- **RQ1 (transparency):** do previews help users catch wrong actions before they happen, and do they calibrate trust?
- **RQ2 (adaptivity):** does trust-based gating keep the safety of "always preview" while asking for less of the user's time?
- **RQ3 (context from people):** is the robot perceived as more competent and pleasant when it uses personal memory and asks for clarification, instead of guessing?

| Hypothesis | Statement |
|---|---|
| **H1** | With previews, users reject more of the wrong proposals than without, and do not reject more of the correct ones. |
| **H2** | With previews, users' trust correlates more strongly with the robot's actual reliability. |
| **H3** | Adaptive gating needs less time and fewer interventions than always previewing, with no significant drop in wrong actions caught. |
| **H4** | Memory-based clarification raises perceived intelligence and likeability (Godspeed) compared with a random choice when a request is ambiguous. |

In simulation, with simulated users (functional validation, experiment 4), H3 already holds for a reliable robot: adaptive gating asks for about a quarter fewer consents than always previewing. For an unreliable robot, once trust is calibrated, it executes about as few wrong actions as always previewing. The study must show whether people behave like the simulated users.

### 7.2 Variables

- **Independent:** preview modality (none / narration only / narration + visual preview); gating policy (always / adaptive / never); clarification strategy (memory + ask / random choice).
- **Dependent, objective:** task success; wrong proposals caught; correct proposals wrongly rejected; completion time; number of interventions.
- **Dependent, subjective:** trust in automation (Jian et al. 2000), Godspeed (perceived intelligence, likeability), NASA-TLX, SUS.

### 7.3 Null hypotheses

- **H1₀:** preview modality has no effect on wrong proposals caught or correct proposals rejected.
- **H2₀:** preview modality has no effect on the correlation between trust and actual reliability.
- **H3₀:** gating policy has no effect on completion time, interventions or wrong proposals caught.
- **H4₀:** clarification strategy has no effect on Godspeed scores.

### 7.4 Protocol

- **Participants:** about 24 adults, plus a smaller group of older adults if possible. Each one plays "Nonna" at the tablet, watching the simulation and the preview.
- **Design:** within-subjects, conditions counterbalanced with a Latin square.
- **Tasks:** 8 fetch-and-place tasks per block. About 30 % of proposals are **injected wrong proposals** (wrong object, wrong grasp side, path too close to the person), so the error rate is the same in every condition.
- **Procedure:** consent and demographics → training → blocks, each followed by questionnaires → final interview.
- **Analysis:** repeated-measures ANOVA, or Friedman with post-hoc Wilcoxon tests when assumptions fail. For H2, the correlation between trust ratings and observed reliability per condition. α = 0.05, Holm correction.
- **Ethics:** voluntary, anonymised, no physical risk (simulation only).

---

## 8. Conclusions (template for the report)

1. **Concluding remarks:** what the robot can do and how it meets O1–O5.
2. **What we learned:** HRI design, ROS 2 integration, LLM plus rule-based reasoning.
3. **Harder than expected:** e.g. the slipping simulated base (SLAM maps with phantom walls, Nav2 stopping off its goals: hence the generated map and the odometry calibration), grasping in Gazebo, synchronising Nav2 and MoveIt, LLM reliability with tool calls.
4. **Strengths and limitations:** strengths are transparency, personalisation and safety by design. Limitations are ground-truth perception, simulated voice identity, simplified grasping, typed speech and two predefined users.
5. **Further improvements:** a learned manipulation policy with effect previews, real perception and speaker recognition, real-robot tests, long-term memory, social navigation.

---

## 9. Plan (8 weeks)

Two parallel work streams that meet at the `RobotAPI` interface.

| Week | Robot and simulation | Social layer | Milestone |
|---|---|---|---|
| 1 | `home.world` checked in Gazebo; map generated from the world; Nav2 dock ↔ table ↔ armchair ✅ | Models, mock robot, knowledge, rule layer, perception, memory ✅ | Robot navigates in the flat |
| 2 | `navigate_to` with approach poses; `person_walker` running; Nav2 avoids it | Preview ✅; reasoning: templates, clarification, refusal | Navigation with a moving person |
| 3 | `plan_pick`, `execute`, `plan_place` with MoveIt and attachment | Tablet CLI on top of the demo | Mug picked in Gazebo |
| 4 | Preview in RViz; `look_at`; `handover` | Coaching; MVP run of interactions 1, 2, 3, 5 | **MVP: interactions 1, 2, 3, 5 on the mock** |
| 5 | `RosRobot` + ROS node: social layer drives Gazebo | Coaching and procedure recall; LLM on top of the templates | Interactions 1–5 in simulation |
| 6 | Tuning, optional failure and recovery | Validation scripts (§6.3); JSON snapshots (§6.2) | All interactions working |
| 7 | Video recording; optional real-robot test | Report: Design, Solution, Implementation | Video done |
| 8 | Report: Results | Report: Evaluation, Conclusions, final pass | **Submission at a cut-off day** |

Introduction and Related work are drafted in weeks 1–3.

**Minimum viable project:**
- If grasping in Gazebo is unreliable, objects are teleported to the gripper after a planned reach.
- If the LLM is unreliable, the templates stay as the dialogue manager.
- If the full simulation is too slow for the video, interactions are recorded in parts and edited together.

The social layer, the representations and the evaluation design are unchanged in every case.

---

## 10. Deliverables

- **Report**, about 20–30 pages. The title page has names, matricola and the contribution statement (slide 3). The sections follow the order of slide 4. Indicative pages: Introduction 2, Related work 4, Design 3, Solution 4, Implementation 4, Results 5, Experimental evaluation 3, Conclusions 1.
- **Video**, 3 minutes, following §6.1, linked in the report.
- **ZIP with code:** `exchange/simulation` and `exchange/hrai_social`, the map, the launch instructions, and the two user profiles.

---

## 11. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Grasping in Gazebo is unstable | Medium | Attachment when the gripper closes, or teleport fallback |
| Simulation too slow on a laptop | Medium | `start_tiago_cpu.sh`, a Linux machine for simulation, mock backend for the social layer, recording in parts |
| The door is too narrow for Nav2 | Low–Medium | Door width is a parameter of the world generator; reduce the inflation radius if needed |
| The walking person blocks the door and Nav2 gives up | Medium | The person walks in the living room, not in the door; slower speed or pause during the demo |
| The LLM calls the wrong tool | Low–Medium | Fixed tool schema, rule layer on every call, template fallback |
| Scope creep | Medium | Interactions 4b and 6, Whisper and the real robot only after the MVP |
