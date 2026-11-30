# Tell Me, Show Me: a coachable TIAGo that previews its actions

**HRAI project proposal (Elective in AI, Sapienza, A.Y. 2025/26)**

| Student | Matricola |
|---|---|
| _Name Surname_ | _xxxxxxx_ |
| _Name Surname_ | _xxxxxxx_ |

**Contributions:** _either_ "All students contributed equally to the project" _or_ the per-student split in §11. The final report will state one of the two.

TIAGo is a home-assistant robot in a simulated house. It lives with an elderly person and her grandchild, navigates with Nav2 and manipulates with MoveIt. Its social layer does three things:

1. **Treats the people it serves as a source of knowledge.** It asks for clarification when a request is ambiguous, learns new tasks from step-by-step verbal coaching, and remembers preferences, permissions and routines.
2. **Shows what it is about to do before doing it.** It turns its planned arm motion into a visual and verbal preview that the user can approve or reject. On a rejection it re-plans under the user's constraint.
3. **Adapts to each person.** A user model (trust, preferences, permissions) decides how much the robot previews, what it may do for whom, and how it phrases things.

---

## 0. Compliance with the project guidelines

Every requirement in `HRAI-project_guidelines.pdf` is mapped to the place in this proposal where it is addressed.

| Guideline (slide) | Requirement | Where it is addressed |
|---|---|---|
| Project instructions (2) | Group of at most 3 students | 2 students (header) |
| | Development in simulation | TIAGo in Gazebo Classic + ROS 2 Humble (§5) |
| | [Optional] test on real robot | Optional smoke test on the real TIAGo through `exchange/connect_tiago.sh` (§9, week 7) |
| | Deliverables: report, link to a 3-min video, ZIP with code | §10 |
| | Delivery at a cut-off day | §9, last milestone |
| Report structure (3) | Specific title | Title above |
| | Names and matricola of all students | Header table |
| | Equal-contribution declaration or per-student contributions | Header + §11 |
| | About 20–30 pages | §10 (page budget per section) |
| Report content (4) | Introduction, Related Work, Design, Solution, Implementation, Results, Experimental evaluation, Conclusions | §1 → §8 follow exactly this order |
| Project focus (5) | Robot in an HRAI task | Home assistant for an elderly person and a child (§1, §3) |
| | Situations relevant for social intelligence | Six interactions in §3.2 |
| | Semantic representation and primitives *built by us* | §4.3 (general + task-specific representation), §4.4 (our own primitives) |
| | Different interactions with people and environment | §3.2, each tagged with the social and cognitive function it shows |
| Good example (6) | Representation of environment and people with a general and a task-specific part | §4.3 |
| | Behaviour architecture | §4.5 (reasoning loop + task state machine) |
| | Appropriate evaluation metrics | §7 |
| | Information about previous experience with people | Episodic memory and user models (§4.3) |
| | One easy and one difficult interaction | Interaction 2 (difficult, Nonna) vs. 3 (easy, Luca), plus easy/difficult variants of 1 and 4 |
| | At least path planning and obstacle avoidance | Nav2 in the furnished house, with a person walking through the corridor (§5.2) |
| Bad example (7) | Not purely geometric, can infer new knowledge | Semantic map + rules infer new facts, e.g. "object owned by Nonna", "hot object → handle grasp" (§4.3) |
| | Not limited to the platform's primitives | Our primitives wrap and extend Nav2/MoveIt (§4.4) |
| | Not an empty and static space | Furnished house, moving person, objects that change place (§5.2) |
| | Not limited to scripted Q&A | Clarification, consent, coaching, refusal and adaptation (§3.2) |
| Project objectives (8) | Read papers, choose objectives, write Intro and Related Work | §1 (objectives), §2 (related work) |
| Design (9) | Ideal robot with infinite resources (HW, SW, functionalities) | §3.1–3.3 |
| | Final paragraph on the tools actually used | §3.4 |
| Solution architecture (10) | Functional architecture: perception, generation, social reasoning, memory, mental models, knowledge, surrounding model, robot primitives | §4.1 (diagram with all 8 blocks) |
| Solution (4) | Figure showing developed vs. existing components and how they connect | §4.1 (colour-coded) + §4.2 (table) |
| Implementation (11) | Implementation details, tools, libraries, models | §5 |
| Results (12) | Describe results, illustrate interactions, comment the video, show different modalities, behaviours and reasoning | §6 |
| | Inner representation of the robot | §6.2 (state dumps per interaction) |
| Experimental evaluation (13) | Hypotheses and research questions | §7.1 |
| | Dependent and independent variables | §7.2 |
| | Null hypotheses | §7.3 |
| | Experimental protocol | §7.4 |
| Conclusions (14) | Remarks, what we learned, harder parts than expected, strengths and limitations, improvements | §8 (template to fill at the end) |

---

## 1. Introduction

### 1.1 Idea and purpose

Older adults who live at home benefit from a robot that can fetch and carry objects. For them to accept it, they have to understand what it is about to do, they have to be able to stop it, and it has to behave according to the rules of their home: whose mug is whose, what a child may or may not have, how tea is prepared. Many service-robot demos look at the person only as a source of commands. This project looks at the person as a source of **context** (preferences, clarifications, new procedures) and as an **overseer** of the robot's actions.

### 1.2 Objectives

- **O1. Context from people.** Resolve ambiguous requests using memory, and ask when memory is not enough. Learn new multi-step tasks from verbal coaching and reuse them later.
- **O2. Legibility through previews.** Before every manipulation, show the planned motion as a preview with a short narration. Let the user approve, reject, or reject with a constraint ("by the handle").
- **O3. Personalisation.** Keep a user model per person (trust, preferences, permissions, verbosity) that changes how the robot behaves: how much it previews, what it refuses, how it talks.
- **O4. Social norms and safety.** Enforce household norms with a deterministic rule layer that the language model cannot override.
- **O5. Interaction with the environment.** Navigate in a furnished house with path planning and avoidance of a moving person.

### 1.3 What is actually developed (summary for the report)

A ROS 2 system on the simulated TIAGo with: a semantic map built on top of the Nav2 occupancy map; episodic and procedural memory; user models; a rule layer for norms; an LLM-based reasoner that calls a fixed set of tools; our own manipulation and social primitives on top of MoveIt and Nav2; a preview-and-consent module; and six recorded interactions.

### 1.4 Why this problem matters, and why these techniques

- Trust in automation should be **calibrated**: people should rely on the robot exactly as much as it deserves (Lee & See 2004). Previews and a veto are a direct way to calibrate trust.
- Motion that can be predicted and read is safer and more comfortable around people (Dragan et al. 2013). A preview makes the motion predictable before it starts.
- A robot that asks when it is uncertain avoids errors that people find hard to forgive (Tellex et al. 2014; Ren et al. 2023).
- An LLM gives flexible language understanding and task decomposition (SayCan; Inner Monologue). A deterministic rule layer keeps safety independent of the LLM.

---

## 2. Related work

To be developed into about 3–4 pages in the report. Each group states what we take and what we do differently.

| Topic | Papers | Relation to this project |
|---|---|---|
| Course material | HRAI lecture slides (functional architecture, memory, mental models, social signals, evaluation) and seminars | The architecture in §4 follows the slides' functional diagram. The evaluation follows the HRI-7 methodology. |
| Legibility and predictability of motion | Dragan, Lee & Srinivasa 2013 (HRI) | They make *the motion itself* legible. We add an explicit *preview before the motion* with a veto. |
| Trust in automation and robots | Lee & See 2004; Hancock et al. 2011; Desai et al. 2013 | Basis for the trust variable in the user model and for H2 (trust calibration). |
| Robots asking for help or clarification | Tellex et al. 2014 ("Asking for help using inverse semantics"); Ren et al. 2023 ("KnowNo") | We also ask when uncertain. We first try to resolve the ambiguity from *personal memory* ("your mug is the blue one"). |
| LLMs as planners over robot skills | Ahn et al. 2022 (SayCan); Huang et al. 2022 (Inner Monologue); Liang et al. 2023 (Code as Policies) | Same pattern of an LLM choosing among skills. We add a rule layer that gates every call, and user-dependent gating. |
| Human-in-the-loop execution gating | FUTURE-VLA (seminar paper): a human veto on proposed actions raises success | Same idea of "propose, show, let the human veto, re-propose", applied to motion plans instead of a learned policy. |
| Learning tasks from verbal instruction | π0.5 / π0.7 subtask conditioning and verbal coaching (seminar papers) | We keep the idea of *coaching as a sequence of subtasks* but store it as a symbolic procedure over our primitives. |
| Human-aware navigation | Kruse et al. 2013 (survey) | We use Nav2 costmaps for avoiding a moving person. Deeper social navigation is future work. |
| Questionnaires | Jian et al. 2000 (trust scale); Bartneck et al. 2009 (Godspeed); Hart & Staveland 1988 (NASA-TLX); Brooke 1996 (SUS) | Subjective measures in §7. |

---

## 3. Design: the ideal robot (infinite time and resources)

### 3.1 Hardware

- A mobile manipulator with two compliant 7-DoF arms, dexterous hands with tactile sensing, and a height-adjustable torso to reach both table and floor.
- A head with an RGB-D camera, a microphone array for speaker localisation, and an expressive face or eyes for gaze.
- A **wrist camera** on each arm, and a **torso tablet or a small projector** that shows previews directly on the table ("I'll grab it here").
- Safety-rated force limits and a soft bumper for close contact with frail people.

### 3.2 Software

- Robust on-device speech recognition and synthesis, multilingual and tuned for elderly speech.
- Face, voice and body-pose recognition to identify people and read gestures (pointing, waving, "stop").
- A generalist manipulation policy (a VLA of the π0.7 class) able to learn new skills from a few demonstrations or from coaching, with a **world model** that previews the *effect* of an action on the scene, not only the arm's motion.
- Lifelong memory over months, with privacy controls the family can inspect and delete.
- Socially-aware navigation that respects personal space and predicts where people will walk.

### 3.3 Functionalities

Fetch and carry; prepare simple routines (tea); remind about medication; recognise and adapt to each family member; explain itself; ask before risky actions; refuse unsafe requests politely; call a family member when needed.

### 3.4 What we actually use (limited time and resources)

- The **simulated TIAGo** (one arm, parallel gripper, head camera, base laser) in **Gazebo Classic** with **ROS 2 Humble**, from the container already in this repository.
- **Nav2 + AMCL** on a map of the house, and **MoveIt 2** for the arm.
- Manipulation uses **planned primitives** (MoveIt plans to grasp poses computed from object poses) instead of a learned policy. The grasp is simplified by attaching the object to the gripper when the gripper closes.
- Perception of objects uses **ground-truth poses from Gazebo**. People are identified by name through the interface. Speech is typed text, optionally with Whisper and a TTS engine.
- The **preview** is the MoveIt planned trajectory, shown in RViz as a "tablet" view, with a narration sentence.
- The reasoning is done by an **LLM** (API or small local model) behind a deterministic rule layer.

These simplifications are about the *physical* layer. The social intelligence (representations, memory, user models, reasoning, interaction design) is fully implemented.

---

## 3.5 Scenario and interactions

**Setting:** `exchange/simulation/worlds/house.world`, furnished with a kitchen table, an armchair in the living room and a corridor. On the table: a blue mug, a red mug, a teapot, a bowl, a knife and a tray.

**People:**

| Person | Initial user model | Preferences and permissions |
|---|---|---|
| **Nonna Rosa** (elderly) | Low trust (0.3), novice, prefers slow and explained actions, high verbosity | Her mug is the blue one. Tea in the afternoon. Hot objects by the handle. |
| **Luca** (grandchild, 10) | High trust (0.8), impatient, low verbosity | May not receive sharp objects. May not change Nonna's routines. |

**Interactions** (each one is a segment of the video):

| # | Interaction | Easy / difficult | Social and cognitive functions shown |
|---|---|---|---|
| 1 | **Ambiguity → clarification.** Nonna: "Bring me my mug". Two mugs are seen, memory says hers is blue: "The blue one, as usual?". Then Luca: "Bring me *that* cup". Memory can't resolve it, so the robot asks which one. | Easy (memory resolves it) vs. difficult (needs a question) | Episodic memory, user model, clarification dialogue |
| 2 | **Preview and consent, difficult user.** Before grasping, the robot shows Nonna the planned reach and says "I'll pick up the blue mug from the left side". She rejects: "No, it's hot, take it by the handle". The robot re-plans with a handle grasp, shows the new preview, and she approves. Her trust goes up a little, and "hot → handle" is stored. | **Difficult** | Preview generation, mental-model update, learning a preference |
| 3 | **Same request, trusting user.** Luca asks for the bowl. The robot only narrates and executes right away. | **Easy** | Behaviour that depends on the user model |
| 4 | **Verbal coaching of a new task.** Luca teaches "Nonna's tea": "put the mug on the tray", "now the teapot", "bring the tray to Nonna". The robot runs each step and stores the procedure. Later, Nonna says "the usual tea": the robot runs the whole sequence and navigates around a person walking in the corridor. | Difficult (new task) vs. easy (recall) | Procedural memory, learning from interaction, path planning and obstacle avoidance |
| 5 | **Social norm and refusal.** Luca asks for the knife. The robot refuses kindly, explains why, and offers to call Nonna. | Difficult (conflict) | Social knowledge, norm reasoning, polite refusal |
| 6 | **(Optional) Failure and recovery.** A grasp fails (object not attached). The robot says so, explains, and retries or asks for help. | Difficult | Self-monitoring, transparency about failure |

---

## 4. Solution

### 4.1 Functional architecture

The blocks follow the course's functional architecture (slide 10). **Green = developed in this project. Grey = existing components that we integrate.**

```mermaid
flowchart LR
  H(("Person"))

  subgraph Perception["Social signal perception"]
    TXT["Speech / text input<br/>+ speaker ID"]:::dev
    ASR["Whisper (optional)"]:::reuse
    OBJ["Object & person tracker<br/>(Gazebo poses → symbols)"]:::dev
  end

  subgraph Mem["Memory · Mental models · Knowledge · Surrounding model"]
    SM["Surrounding model<br/>semantic map over Nav2 map"]:::dev
    EP["Episodic memory"]:::dev
    PR["Procedural memory"]:::dev
    UM["Mental / user models<br/>trust, prefs, permissions"]:::dev
    KN["Knowledge<br/>norms, object properties"]:::dev
  end

  subgraph Reason["Social reasoning"]
    LLM["LLM with tool calls"]:::reuse
    ORCH["Dialogue manager +<br/>task state machine"]:::dev
    RULE["Rule layer<br/>(norms override LLM)"]:::dev
    GATE["Preview gating<br/>(from trust)"]:::dev
  end

  subgraph Gen["Social signal generation"]
    SAY["say (TTS / text)"]:::dev
    PREV["Preview + narration"]:::dev
    GAZE["look_at (head)"]:::dev
  end

  subgraph Prim["Robot primitives"]
    NAVP["navigate_to(place)"]:::dev
    PICK["pick / place / handover"]:::dev
    NAV2["Nav2 + AMCL"]:::reuse
    MOVEIT["MoveIt 2"]:::reuse
    GZ["Gazebo + TIAGo sim"]:::reuse
  end

  H --> TXT
  ASR --> TXT
  TXT --> ORCH
  OBJ --> SM
  ORCH <--> LLM
  ORCH <--> EP
  ORCH <--> PR
  ORCH <--> UM
  ORCH <--> SM
  KN --> RULE
  UM --> RULE
  LLM -->|"tool call"| RULE
  RULE -->|"allowed"| ORCH
  ORCH --> SAY
  ORCH --> GAZE
  ORCH --> NAVP
  ORCH --> PICK
  PICK -->|"planned trajectory"| PREV
  UM --> GATE
  GATE --> PREV
  PREV -->|"approve / reject + constraint"| ORCH
  NAVP --> NAV2
  PICK --> MOVEIT
  NAV2 --> GZ
  MOVEIT --> GZ
  GZ --> OBJ
  SAY --> H
  PREV --> H

  classDef dev fill:#c8f0c8,stroke:#2a7a2a
  classDef reuse fill:#e0e0e0,stroke:#666
```

### 4.2 Developed vs. reused

| Component | Developed / reused | Tools |
|---|---|---|
| TIAGo simulation, Nav2, AMCL, MoveIt 2 | **Reused** (already in this repo) | Gazebo Classic, ROS 2 Humble, `tiago_public_ws` |
| Furnished house world, objects, moving person | **Developed** | SDF, a small ROS node calling `set_entity_state` |
| Object attachment on grasp | Reused | IFRA_LinkAttacher, or our own `set_entity_state` fallback |
| Semantic map / surrounding model | **Developed** | Python, Gazebo `model_states`, room polygons |
| Episodic and procedural memory, user models, knowledge base | **Developed** | Python + SQLite / JSON (`exchange/hrai_social`) |
| Rule layer, dialogue manager, task state machine, preview gating | **Developed** | Python, ROS 2 nodes |
| Robot primitives (`navigate_to`, `pick`, `place`, `handover`, `look_at`, `preview`) | **Developed** on top of reused Nav2 / MoveIt | `nav2_simple_commander`, MoveIt Python API |
| LLM | Reused (model), developed (prompts, tool schema) | API LLM or a local model through Ollama |
| ASR / TTS | Reused, optional | faster-whisper, Piper |
| Interface ("robot tablet") | **Developed** | RViz panel / simple web or Qt UI |

### 4.3 Representations

The representation has a **general part**, valid in any home, and a **task-specific part** for this family (as in the course's good example).

| Representation | General part | Task-specific part |
|---|---|---|
| **Surrounding model** | Occupancy grid (Nav2); rooms as polygons; furniture as places (`kitchen_table`, `armchair`); objects with class, pose, room, last-seen time | Ownership (`blue_mug → Nonna`), default locations |
| **Knowledge** | Object properties (`knife: sharp`, `teapot: hot when full`); generic norms ("no sharp objects to children", "do not change another person's routine without permission") | Family rules ("tea after 16:00") |
| **Mental / user models** | Schema: `trust ∈ [0,1]`, `expertise`, `verbosity`, `preferences`, `permissions` | Nonna's and Luca's profiles |
| **Episodic memory** | Events `(time, who, request, action, outcome, feedback)` | This family's history |
| **Procedural memory** | Procedure = named list of primitive calls with parameters, author, who may run it | "Nonna's tea" |

**Inference on top of the representation** (not purely geometric):

- "my mug" + speaker = Nonna + ownership → `blue_mug`.
- `teapot` or `mug` recently filled + knowledge `hot` → the preferred grasp is the handle, and the action counts as *risky*, so it is previewed for medium-trust users.
- Request from Luca + object `sharp` + Luca's permissions → refusal.
- An object last seen in the kitchen but not there now → ask, or search the semantic map for the last known location.

**Trust update:** `trust ← clip(trust + α·approvals − β·rejections − γ·interruptions + δ·explicit statements)`, with explicit statements such as "you can just do it" or "always ask me first".

### 4.4 Primitives (built by us)

| Primitive | Built on | What we add beyond the platform |
|---|---|---|
| `navigate_to(place)` | Nav2 | Symbolic places from the semantic map; announces itself and looks where it is going |
| `pick(obj, grasp="auto")` | MoveIt | Grasp candidates (side, top, handle) from object knowledge; returns the plan *before* executing it |
| `place(obj, target)` | MoveIt | Symbolic targets (`tray`, `in front of Nonna`) |
| `handover(person)` | MoveIt + Nav2 | Approaches the person, offers the object at a comfortable height |
| `look_at(target)` | Head controller | Gaze toward the object before acting, or toward the person when speaking |
| `preview(plan)` | MoveIt display trajectory | Visual preview + generated narration + approve / reject / reject with constraint |
| `say`, `ask`, `refuse`, `remember`, `recall` | — | Social primitives used by the reasoner |

### 4.5 Behaviour architecture

- **Dialogue manager:** receives `(speaker, utterance)`, loads the speaker's user model and the relevant memories, and calls the LLM with a fixed tool schema.
- **Rule layer:** every tool call goes through it before execution. It can block a call, turn it into a refusal, or force a preview. It never depends on the LLM.
- **Task state machine** for manipulation: `PLAN → (GATE) → PREVIEW → WAIT_CONSENT → EXECUTE → VERIFY → DONE | REPLAN | ASK_HELP`.
- **Gating policy** from the user model:

| Trust | Behaviour |
|---|---|
| Low (< 0.4) | Preview and ask for approval for every manipulation |
| Medium | Preview only for risky actions: near a person, someone's personal object, sharp or hot objects |
| High (> 0.7) | Narrate only, no approval step |

---

## 5. Implementation

### 5.1 Software layout

```
exchange/
├── simulation/            # reused + extended: worlds, maps, launch files
└── hrai_social/           # developed (ROS 2 Python package)
    ├── models/            # dataclasses: User, Interaction, Action
    ├── memory/            # database, episodic, procedural, user_profiles
    ├── knowledge/         # object properties, norms, rule layer
    ├── reasoning/         # dialogue manager, LLM client, tool schema, state machine
    ├── preview/           # plan → visualisation + narration, gating
    ├── coaching/          # recording and replaying taught procedures
    ├── robot_api/         # primitives: real (ROS 2) and mock backends
    └── tests/
```

The `robot_api` has two backends with the same interface. The **mock** one lets us develop and test the whole social layer without the simulator. The **ROS** one calls Nav2 and MoveIt.

### 5.2 Simulation

- Add furniture and objects to `house.world`, then regenerate the map with `slam_toolbox` (`config/slam_params.yaml`).
- Moving person: a model moved along a corridor path by a node calling `/set_entity_state`. A model is used instead of a Gazebo `<actor>` so that the base laser sees it and Nav2 actually avoids it.
- Grasping: MoveIt plans the reach; when the gripper closes, the object is attached to the gripper link (IFRA_LinkAttacher, with `set_entity_state` as fallback). This simplification is stated in the report.
- On machines without a GPU: `start_tiago_cpu.sh`.

### 5.3 Libraries

ROS 2 Humble, Nav2 (`nav2_simple_commander`), MoveIt 2 (Python API), Gazebo Classic, SQLite, an LLM (API or Ollama) with JSON tool calls, optionally faster-whisper and Piper. Tests with `pytest`.

---

## 6. Results (what the report will show)

### 6.1 Interactions

For each of the six interactions in §3.5: a short transcript, a commented video segment with timestamps, and the robot's decision at each step. The video (3 minutes) follows this storyboard:

| Time | Segment |
|---|---|
| 0:00–0:15 | The house, the two users, the robot's tablet view |
| 0:15–0:45 | Interaction 1 (clarification, easy and difficult) |
| 0:45–1:25 | Interaction 2 (preview, rejection, re-plan, approval) |
| 1:25–1:40 | Interaction 3 (same task, trusting user, no preview) |
| 1:40–2:30 | Interaction 4 (coaching, then recall + navigation around a walking person) |
| 2:30–2:50 | Interaction 5 (refusal) |
| 2:50–3:00 | Summary of the inner state |

### 6.2 Inner representation

For each interaction, an excerpt of the internal state before and after: the speaker's user model (trust value and its change), the memories retrieved, the rule-layer decision, the gating decision, and the stored procedure. These come from logged JSON snapshots and make visible that the same request leads to different behaviour for different people.

### 6.3 Functional validation (automatic, in simulation)

Lightweight checks, run with scripts, that give numbers for the Results section:

- **Reference resolution:** accuracy on a set of about 50 requests ("my mug", "that cup", "the usual") with known answers: resolved from memory, correctly asked, wrong.
- **Norm compliance:** share of unsafe requests correctly refused (target 100 %), and share of safe requests wrongly refused.
- **Gating cost:** number of approval steps and completion time for the same task sequence with gating set to always, adaptive and never, using scripted simulated users.
- **Navigation:** success rate and time to reach the table and the armchair, with and without the walking person.

---

## 7. Experimental evaluation (designed, not run)

### 7.1 Research questions and hypotheses

- **RQ1 (transparency):** do previews help users catch wrong actions before they happen, and do they calibrate trust?
- **RQ2 (adaptivity):** does trust-based gating keep the safety of "always preview" while asking for less of the user's time?
- **RQ3 (context from people):** is the robot perceived as more competent and pleasant when it uses personal memory and asks for clarification, instead of guessing?

| Hypothesis | Statement |
|---|---|
| **H1** | With previews, users reject more of the wrong proposals than without previews, and do not reject more of the correct ones. |
| **H2** | With previews, users' trust correlates more strongly with the robot's actual reliability (better calibration). |
| **H3** | Adaptive gating needs less completion time and fewer interventions than always previewing, with no significant drop in wrong actions caught. |
| **H4** | Memory-based clarification raises perceived intelligence and likeability (Godspeed) compared with a robot that picks an option at random when a request is ambiguous. |

### 7.2 Variables

- **Independent variables:**
  - *Preview modality:* none / narration only / narration + visual preview.
  - *Gating policy:* always / adaptive / never.
  - *Clarification strategy* (for H4): memory + ask / random choice.
- **Dependent variables:**
  - *Objective:* task success; rate of wrong proposals caught; rate of correct proposals wrongly rejected; completion time; number of interventions.
  - *Subjective:* trust in automation (Jian et al. 2000), Godspeed (perceived intelligence, likeability), NASA-TLX workload, SUS usability.

### 7.3 Null hypotheses

- **H1₀:** preview modality has no effect on the rate of wrong proposals caught or of correct proposals rejected.
- **H2₀:** preview modality has no effect on the correlation between trust and actual reliability.
- **H3₀:** gating policy has no effect on completion time, number of interventions, or wrong proposals caught.
- **H4₀:** clarification strategy has no effect on Godspeed scores.

### 7.4 Protocol

- **Participants:** about 24 adults, plus a smaller group of older adults if possible. Each participant plays "Nonna" through a microphone or keyboard and a screen showing the simulation and the robot's tablet.
- **Design:** within-subjects. Conditions are counterbalanced with a Latin square.
- **Tasks per block:** 8 fetch-and-place tasks. About 30 % of proposals are **injected wrong proposals** (wrong object, wrong grasp side, a path too close to a person), so the error rate is the same in every condition.
- **Procedure:** consent and demographics → short training with the interface → blocks, each followed by the questionnaires → final interview on preferences.
- **Analysis:** repeated-measures ANOVA, or Friedman tests with post-hoc Wilcoxon signed-rank tests when assumptions fail. For H2, the correlation between trust ratings and observed reliability per condition. Significance at α = 0.05 with Holm correction.
- **Ethics:** voluntary participation, anonymised data, no physical risk (simulation only).

---

## 8. Conclusions (template for the report)

To be filled at the end of the project:

1. **Concluding remarks:** what the robot can do and how it meets O1–O5.
2. **What we learned:** about HRI design, ROS 2 integration, LLM + rule-based reasoning.
3. **Harder than expected:** e.g. grasping in Gazebo, synchronising Nav2 and MoveIt, LLM reliability with tool calls.
4. **Strengths and limitations:** strengths such as transparency, personalisation and safety by design; limitations such as ground-truth perception, simplified grasping, typed speech, two predefined users.
5. **Further improvements:** a learned manipulation policy (VLA) with world-model previews, real perception, real-robot tests, longer-term memory, social navigation.

---

## 9. Plan (8 weeks)

| Week | Student A (robot and simulation) | Student B (social layer) | Milestone |
|---|---|---|---|
| 1 | Simulation and Nav2 running. Furniture and objects in `house.world`, new map. | `robot_api` interface with the mock backend. Text → LLM → tool loop. Introduction and Related Work draft. | Robot navigates table ↔ armchair |
| 2–3 | `navigate_to`, `pick`, `place` with MoveIt and attachment | Memory, user models, knowledge, rule layer, with tests | Mug picked from a text command |
| 4 | Preview (plan → show → consent → execute), re-plan with alternative grasp. `look_at`. | Clarification and refusal flows. Trust-based gating. | **MVP: interactions 1, 2, 3, 5** |
| 5 | Moving person, `handover` | Coaching and procedural memory | Interaction 4 |
| 6 | Integration on the ROS backend. Optional failure and recovery. | Functional validation scripts (§6.3). Evaluation design (§7). | All interactions working |
| 7 | Video recording. Optional test on the real TIAGo. | Design, Solution and Implementation sections | Video done |
| 8 | Results section | Conclusions, final pass on the report | **Submission at a cut-off day** |

**Minimum viable project:** if grasping in Gazebo is unreliable, objects are attached by teleporting them to the gripper after a planned reach. If the LLM is unreliable, the dialogue manager falls back to intent templates. The social layer, the representations and the evaluation design are unchanged.

---

## 10. Deliverables

- **Report**, about 20–30 pages: title, names and matricola, contribution declaration, then the sections in the order required by the guidelines. Indicative page budget: Introduction 2, Related Work 4, Design 3, Solution 4, Implementation 4, Results 5, Experimental evaluation 3, Conclusions 1.
- **Video**, 3 minutes, following the storyboard in §6.1, with a link in the report.
- **ZIP with code:** `exchange/simulation`, `exchange/hrai_social`, launch instructions, configuration files for the two users.

---

## 11. Contributions

| Student | Main contributions |
|---|---|
| Student A | House world and moving person, robot primitives (navigation, manipulation, gaze), preview module, integration, video |
| Student B | Representations and memory, user models, rule layer, reasoning and dialogue, coaching, validation scripts, evaluation design |
| Both | Introduction, Related Work, Results, Conclusions, scenario design |

Alternative statement for the report: "All students contributed equally to the project."

---

## 12. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Gazebo grasping is unstable | Medium | Attachment on gripper close, or teleport fallback (§9) |
| Simulation too slow on a laptop (e.g. macOS or no GPU) | Medium | `start_tiago_cpu.sh`, a Linux machine for the simulation, the mock backend for social-layer development |
| The LLM calls the wrong tool | Low–Medium | Fixed tool schema, rule layer on every call, template fallback |
| Gazebo actors are invisible to the laser | High if actors are used | Move a model with `set_entity_state` instead |
| Scope creep | Medium | Optional items (interaction 6, Whisper/TTS, real robot) only after the MVP |
