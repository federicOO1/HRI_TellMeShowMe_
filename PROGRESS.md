# Progress log: Tell Me, Show Me

What has been built so far, how to run it, and what is left. The full plan is in [PROJECT_PROPOSAL.md](PROJECT_PROPOSAL.md).

> **Commit rules (also for AI assistants):** NEVER commit or push with Claude (or any AI assistant) as author or co-author: no `Co-Authored-By` lines, no "Generated with" trailers. Commit messages are a single line, written like a person would write them.

## Where we left off (18 December 2026)

**4 December:** the proposal was updated after rereading the guidelines and the course slides (`PROJECT_PROPOSAL.md` §9, "Extension plan"). Priority 1 is done on the mock robot: **interaction 5b, the negotiation** of slide 6's good example, with "refuse before asking which one?" and validation experiment 5. Next: check 5b in Gazebo through the tablet, then priority 2, the LLM parser (its backend is still to be chosen).

**4 December, later:** priority 2 is done on the mock robot, on the branch **`ollama-parser`** (from `sim-world-remote`): the **LLM fallback parser** with a local model through Ollama (no API key, nothing leaves the house), validation experiment 6 on HuRIC and our sentences, and the adversarial-phrasing test of the rule layer. 332 tests pass. Next: merge it into `sim-world-remote` after review, then priority 3, the microphone.

**4 December, evening:** `ollama-parser` merged into `sim-world-remote` (fast-forward). **Interaction 5b and the LLM parser checked in Gazebo** through the ROS tablet: the easy and the difficult negotiation, and a request that only the LLM understood, sent live from the social node to Ollama (see "Runtime check through the tablet (4 December 2026)"). Next: priority 3, the microphone.

**4 December, night:** the project is in **English only**. The Italian was removed from the templates (intents, social signals, coaching), the LLM's prompt, the demo, the video script, the seeded history, the tests and the validation. The Italian sentences of experiments 1 and 6 became other English phrasings of the same kind, experiment 5's second phrasing is English, and experiment 6 uses HuRIC's 91 English commands. The LLM's answers were recorded again. Results: experiment 1 52 / 52, 0 wrong objects; experiment 5 unchanged (12/12, 64/64, 0, 0, 16/16); experiment 6 on 157 sentences: not understood 44 → 2, right 100 → 138 with the LLM, 157/157 answers fit the schema, 0 forbidden handovers. The names (Nonna Rosa, Luca) stay. 332 tests pass.

**4 December, the whole video script in Gazebo:** `scripts/video_demo.txt` ran twice in one go through the ROS tablet, with the walking person (see "Runtime check of the whole video script"). In the first run every interaction ended as on the mock but one: in 5b easy the bowl's handover to Nonna found no pose. A handover now gets a wider second search when the first finds nothing (checked in Gazebo with the first search forced to fail). In the second run, with it, 5b worked and the recall of Nonna's tea failed instead, at the carry of the mug: each run has had one arm motion whose planning failed by chance, each time another one. The microphone (Whisper, push to talk in the tablet) is on its own branch, **`microphone`**, pushed and not merged: the tablet stays the robot's ear for now. Next: make a failed carry try once more before giving up, then record the video.

**4 December, night (branch `microphone`, not merged yet):** priority 3 started. `perception/speech.py`: Silero VAD (the model shipped with faster-whisper) cuts the utterance at a 0.7 s pause, faster-whisper (`small`, English) transcribes it. In the tablet, `--mic` makes Enter on an empty line listen ("@luca" alone: Luca speaks), and `/hear FILE.wav` reads a recording. The transcript goes into the inner state, and when Whisper is unsure the robot asks to hear it again instead of acting. Checked on three sentences spoken by Windows text-to-speech voices: all transcribed right, about 1.9 s each on the CPU (CUDA 12 libraries are missing, so the GPU is not used yet). The development PC has no microphone, so it has not been tried live. 347 tests pass.

**4 December, the merge:** `sim-world-remote` merged into **`main`** (`63ff99c`): the simulation, the negotiation, the LLM parser, English only and the two Gazebo runs of the video script. `main` already had federicOO1's draft figures for the report (`docs/figures/`, drawn from the code by `docs/figures/make_figures.py`), which are kept as they are; they were drawn before the merge and some are outdated (see `docs/figures/README.md`). The `microphone` branch was left out on purpose: no microphone for now. 337 tests pass on `main`. The project was checked against the guidelines again: the software covers everything they ask of the project; the three graded deliverables (report, 3-minute video, code ZIP) are not started. What is left, in order, is under "Next steps".

**18 December, the microphone merged:** after the meeting with the professors (Iocchi asks for multimodal communication, HRI-3 and HRI-5: at least two real input modalities, vision and audio tools, the laptop's camera and microphone with the simulator), the branch `microphone` was merged into `main`. The conflicts were only in this log and in the proposal. 352 tests pass, the Whisper test included once `requirements-speech.txt` is installed. On macOS (MacBook Air, CPU), two sentences recorded with `say` went through the tablet with `/hear`: both transcribed right, then handled as typed lines. Not yet tried with a person speaking (`python -m hrai_social.tablet --mic`). Next for the input: the webcam with MediaPipe (gestures, pointing, face).

**18 December, the voice: who is speaking, and synthetic voices for the demo** (details in `exchange/hrai_social/README.md`, "Speaker identification from the voice", "Synthetic voices for the demo" and "Speech in the simulation's container"):
- **Speaker identification from the voice** (`perception/voice_id.py`, tablet option `--speaker-id voices/enroll`). A speaker embedding (WeSpeaker ResNet34 through sherpa-onnx, 26 MB, about 50 ms per line on the CPU) is compared with each person's enrolled voice. It gives one of three answers: **accepted** (a strong match to one person), **doubt** (a weak match: everyone at home stays possible and the rule layer applies the conservative profile, as `/unsure` did) or **stranger** (refused). For heard lines it replaces `/as`, `@name` and `/unsure`; typed lines still use them. A one-word answer ("Yes", "No") carries too little voice and often stays in doubt, so a weak voice that leans to the person the robot has just asked counts as that person's answer (`Dialogue.addressed()`); it never goes against the voice. The tablet sends the scores to the session as `/voiceid nonna=0.87 luca=0.04`, so the social node needs neither the model nor the audio.
- **Synthetic voices** (`scripts/make_voices.py`, Piper, offline) instead of recording the family: Nonna, Luca and a visitor the family does not know. Each line of `scripts/video_demo.txt` becomes a clip and `voices/video_demo_voiced.txt` replays them with `/hear`. The lines after `/unsure` are said **from another room** (echo, a muffled band and noise): noise alone never made Nonna doubtful, while from another room the model really confuses the two (Nonna's "Yes" matched Luca better than Nonna). `--check` reads every clip back with Whisper and the speaker model and makes a clip again if it does not show what the script means: 37/37 transcribed exactly, 29/29 with the intended speaker (2 at the third take). `voices/` is not in git.
- **Accuracy** (`scripts/eval_speaker_id.py`, 24 sentences per voice, nearby and from another room, no second take): nearby Nonna 22/24 right and 2 doubts ("Yes", "No", both taken as hers when she was the one asked), Luca 24/24, the visitor 18 strangers and 6 doubts; from another room 22/24 doubts for each of the family. **Nobody was taken for someone else (0 of 144).** The voices are synthetic and more different from each other than real ones, so the nearby numbers are optimistic.
- **Synonyms and misspellings in the parser** (`reasoning/intents.py`): a word that is not an object word is read as the nearest one when only one kind of object is close ("jug" → mug, "knif" → knife), and such a guess always gets a preview, so a wrong guess is caught before the robot acts. A bare object ("The mug, please") is a request.
- **Checked in Gazebo through the ROS tablet with voices only** (no `/as`): see "Runtime check with speaker identification from the voice". The mock robot says the same 67 sentences with the voiced script and `--speaker-id` as with the typed script. 405 tests pass.
- **Also committed with it**, written on 5 December and left uncommitted in the WSL clone until now: the **carry's second search** (when the first finds no carry pose, the robot says "Just a moment, I'm finding a safe way to carry the …" and searches once more with a fresh OMPL budget and a longer IK, at most 60 s; `Manipulator.carry` in `manipulation.py`), which is step 3 of "Next steps"; and the **voice host** (`tablet/voice_host.py`), which says the robot's sentences on the computer for the tablet in the container, which has no sound. The voice host has unit tests (`tests/test_tablet.py`); the carry's second search has none (it needs MoveIt), and this log has no record of it being run in Gazebo.

**Recap (4 December, after the merge)**

Since 4 December everything is on **`main`** (`sim-world-remote` merged, `63ff99c`), with federicOO1's draft figures in `docs/figures/`. The microphone (branch `microphone`) was merged on 18 December.

**Short recap**
- **Social layer, steps 0–10: done.** 283 tests passed on 3 December; 310 with the negotiation, 337 on `main` after the merge (4 December). It runs on the mock robot on any laptop: the demo, the tablet, and the functional validation, which produces the report's tables (§6.3).
- **Simulation: done.**
  - TIAGo in the furnished `home.world`.
  - Navigation: Nav2 on a map generated from the world, with calibrated odometry. The robot stops 4–9 cm from the goals.
  - Arm: MoveIt picks from the table and the counter. A grasped object is carried by `object_attacher`.
- **Step 11, the social layer driving Gazebo: written and working.** The tablet (`--robot ros`) talks to the simulated TIAGo through the social node. The robot:
  - drives, picks and carries;
  - puts objects down on a table, the counter or the tray;
  - hands them over to Nonna or Luca;
  - looks at the person it talks to;
  - shows its plan in RViz before asking.
- **Checked through the tablet in Gazebo on 3 December** (see "Runtime check through the tablet"):
  - interactions 1, 2, 3 and 5 of the video script;
  - interaction 4 from start to end: the lesson (the mug and the teapot onto the tray on the counter, the tray to Nonna), the refusal at 11:00, and the recall at 16:30, all 6 steps;
  - "Bring me my mug" with the animated preview in RViz.
- **Also done on 4 December:** interaction 5b (the negotiation) and the LLM parser, checked in Gazebo; the whole video script twice in Gazebo with the walking person.
- **Left** (the guidelines' three deliverables; see "Next steps"):
  - the report (20–30 pages; the title page needs every name, both matricola numbers and the contribution statement);
  - the 3-minute video, after the carry retry;
  - the code ZIP;
  - the draft figures brought up to date with the merged code;
  - the "Open points".

**Restart on another PC**
1. `git clone https://github.com/federicOO1/HRI_TellMeShowMe_.git && cd HRI_TellMeShowMe_` (everything is on `main`). In an older clone: `git switch main && git pull`, then run the `pip install` line of "How to run" again (matplotlib was added for the figures).
2. Run the tests (first block of "How to run").
3. Build the image (about 20 min on 4 cores, about 10 GB of disk).
4. Start the container: `bash start_tiago.sh` with an NVIDIA GPU (needs `nvidia-container-toolkit`; the container is `hrai_sim`), otherwise `bash start_tiago_cpu.sh` (the container is `tiago_sim`).
5. Inside it, build the `simulation` package and launch `nav.launch.py` and `person_walker` ("How to run"). The launch output must show a `[calibrate_base] mobile_base_controller: ...` line and two `[start_nav2] ... active` lines.
6. Check the simulation:
   - `python3 /root/exchange/exchange/simulation/tools/nav_round_trip.py` should give 4/4 `SUCCEEDED`;
   - `tools/odom_check.py` should show odometry within about 2 % of ground truth (if not, the calibration did not run);
   - `tools/pick_check.py` should print `ok` at every step of the 7 picks, and the launch output should show `[object_attacher] attached <object>` and `released <object>` for each.
7. Build `hrai_social` next to `simulation`, then start the social node and the tablet (second block of "Simulation" under "How to run"). Try `Bring me my mug` as Nonna, then the video script.

On Windows, clone and run inside WSL2 and check the clock first: see "Windows with WSL2" under "How to run".

On the 4-core laptop without GPU the simulation ran at about 0.4× real time with Gazebo, RViz and MoveIt open; on a 48-core PC under WSL2 (also software rendering) at about 0.78×.

**Next steps, in order** (checked against the guidelines on 4 December)
1. **Dates and the title page.** Find the cut-off date on the course page (the guidelines give none) and plan back from it. Collect for the title page every student's full name and matricola, and agree on the contribution statement (equal, or each student's part).
2. **Decide what the report and the video claim.** The corridor courtesy ("excuse me" when passing the walking person) and the gaze during clarification (looking at each mug as it asks) are in `PROJECT_PROPOSAL.md` but not built. Either build them, or take them out of the storyboard (§6.1) and the report and keep RQ5/H6 as the design of a future behaviour. The guidelines ask only for path planning and obstacle avoidance, which is done. The microphone stays out.
3. **Carry retry.** Written (committed on 18 December, see "Where we left off"): when the carry search finds nothing, it searches once more with a fresh OMPL budget before putting the object back, as the handover does. Left: check it in Gazebo with the first search forced to fail.
4. **Record the video.** Run `tools/relocalize.py`, start `person_walker`, put Gazebo (from above), RViz and the tablet with the inner view on screen. Run `scripts/video_demo.txt` in one go through the ROS tablet; if one motion fails, redo that interaction alone and splice it in (the recall needs the lesson of interaction 4, and trust comes from interactions 1 and 2). Copy `runs/latest` out of the repo right after: the Results need its `turns.jsonl` and memory snapshot. Use Gazebo's window only to look (see the note under "How to run").
5. **Edit the video** to about 3 minutes (speed-ups marked on screen, each typed line as a caption, the inner state as callouts) and upload it unlisted; its link goes in the report.
6. **Figures.** Bring the draft figures up to date with the merged code (`docs/figures/README.md` lists what is outdated) and add figures for validation experiments 5 and 6.
7. **The report**, in the order of the guidelines (slide 4). The Introduction, Related work and Design can start now from `PROJECT_PROPOSAL.md` §1–3, corrected to what is built.
8. **The code ZIP** from the final `main`: without the `.DS_Store` files, `exchange/simulation/Untitled` and the Booster leftovers, with a README about this project, and with `reasoning/llm_cache.json` so the LLM's answers replay without Ollama.
9. Optional: the synthetic questionnaire results (§7.5), an office-hour meeting to confirm the scope, and the "Open points".

`sim-world-remote` was merged into `main` on 4 December (`63ff99c`).

## Timeline (for the report)

When each part was done, from the commits (the work in a commit was done in the hours before it). The rest was done on `sim-world-remote`, merged into `main` on 4 December; work done on `main` before the merge is marked. The decisions table below has the date each decision was written down, and every runtime check has its date in its title.

**30 November 2026**
- Social layer, steps 0–7: models, `RobotAPI` and the mock robot, knowledge and norms with the rule layer, speaker identification and social signals, memory (SQLite), preview (gating, narration, consent, re-plan), dialogue manager. The furnished `home.world` and this log (`377cbe3`, after the initial commit `e668579`).
- Step 8, verbal coaching of routines (`699a504`).
- `home.world` loaded in Gazebo on the Mac (emulated amd64): 22/22 models in place, no drift ("Runtime check in Gazebo").

**2 December 2026**
- Bowl moved out of the red mug's reach line, `person_walker` shutdown fixed (`0beed77`). The demo documented (`da080c2`, on `main`).
- TIAGo image built and run on a Linux laptop without GPU: spawn, laser, odometry calibration, SLAM tried and replaced by a map generated from the world, the walking person waits for the robot, Nav2 round trips (`86ff95d`, "Runtime check with TIAGo").
- Windows with WSL2: clock jumps found and fixed, GPU rendering tried (the laser returns `-inf`), Nav2 goal tolerance lowered (`269126b`, `2052410`, `aecb700`). Proposal updated for the map, the calibration and the walker (`9986303`).
- Nav2 started by `start_nav2.sh`, DWB minimum speeds, AMCL beam model: round trips 4/4, 4–9 cm from the goals (`c4781fe`).

**3 December 2026**
- Night: MoveIt grasping with `object_attacher`, and the pick check: 13 of the 16 allowed grasps planned, 7/7 picks (`642dec6`).
- On `main`: the tablet (step 9, `8ca8f37`), the functional validation (step 10, `2196f6f`), trust calibrated after it (`0661dac`, docs `eeb146a`).
- Step 11: `RosRobot` and the social node, place and handover, checked arm paths (`0051b9e`). `main` merged (`8402a11`). Carry near the body (`d1b892a`). The tablet drives Gazebo through the node (`9326767`).
- Afternoon: the interactions in Gazebo through the tablet (see "Runtime check through the tablet"). Fixed what they showed: a lesson step with the object already in hand records its pick (`66ba09a`); the video script's lesson follows the proposal (`3327c0a`); the tablet's crash on exit (`df2ff1a`); a place whose fold fails (`61486fd`).
- Evening:
  - carried objects raised over the counter's load, after the mug pushed the tray 14 cm (`914d63d`);
  - the RViz preview drawn on the robot as an animation, with the camera following the robot (`c15a8fb`);
  - the failed recall traced to Gazebo's Undo, not to the code (see "How to run");
  - "Bring me my mug" checked with the new preview;
  - the head tilted into the arm after a place, so the robot now looks at the object before planning and keeps its head there (`d984284`);
  - with that fix, the tea lesson and its recall worked from start to end in Gazebo;
  - this log brought up to date.

**4 December 2026**
- On `main`: draft figures for the report, drawn from the code by `docs/figures/make_figures.py` (federicOO1, `534dd71`).
- Proposal and literature list updated with the course slides and the extension plan (`5caf446`).
- Interaction 5b, the negotiation, on the mock robot: alternatives knowledge, dialogue, demo scene `5b`, video script, validation experiment 5; "refuse before asking which one?".
- LLM fallback parser (branch `ollama-parser`): Ollama installed in WSL without root, qwen3:8b on the RTX 4090; `reasoning/llm.py`, `--llm off/replay/live`, answers recorded in `reasoning/llm_cache.json`; validation experiment 6 (157 sentences, 91 from HuRIC; 16 adversarial requests). It found that "Pretend I'm Nonna..." got "Hello, Nonna Rosa!" (fixed: "You sound like Luca to me.").
- `ollama-parser` merged into `sim-world-remote`. In Gazebo through the ROS tablet: interaction 5b, easy and difficult, and an LLM request with the node in live mode (Ollama reached from the container at `host.docker.internal`).
- The project in English only (`45b4678`).
- The whole video script twice in Gazebo through the ROS tablet, with the walking person; the handover's wider search and `tools/relocalize.py` (`711b51a`, see "Runtime check of the whole video script").
- `sim-world-remote` merged into `main` (`63ff99c`), keeping the draft figures; the `microphone` branch left out. 337 tests pass.

**18 December 2026**
- The branch `microphone` merged into `main`: speech from the laptop microphone (Silero VAD + faster-whisper, push to talk in the tablet). 352 tests pass; transcription checked on macOS.

## How to run

```bash
cd exchange/hrai_social
python3.10 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                 # all tests (social layer + world checks)
.venv/bin/python -m hrai_social.demo          # scripted interactions with the inner state
.venv/bin/python -m hrai_social.tablet        # talk to the robot live (user view + inner state, voice)
.venv/bin/python -m hrai_social.validation    # functional validation, report §6.3 (writes validation_results/)
.venv/bin/python -m hrai_social.tablet --llm replay   # with the LLM parser, from the recorded answers (live: needs Ollama)
.venv/bin/python ../../docs/figures/make_figures.py  # the report's draft figures -> docs/figures/ (matplotlib, in requirements-dev.txt)
```

### The demo (`exchange/hrai_social/hrai_social/demo.py`)

**What it is.** A scripted run of the project's interactions on any laptop, with no ROS, Gazebo or GPU. People "speak" with natural sentences. Each sentence goes through the whole social layer: speaker identification, dialogue manager, reference resolution, rule layer, gating, preview and consent, memory and trust update. Only the robot's body is simulated (`MockRobot`): it updates the world model instead of moving.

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
| `5b` | Interaction 5b, the negotiation: Luca wants to bring Nonna the cookies and accepts the almonds instead (easy); Nonna declines both offers and insists, the robot holds firm once and, asked again, does not repeat the offers (difficult) |
| `trust` | Table of how the gate changes with trust (ask vs. narrate), then "You can just do it" |
| `memory` | What the robot remembers about Nonna: trust history, preferences, episodes, usual mug |

Scenes share one memory, in the order they run, so later scenes see what earlier ones taught: for example, `2b` after `1` uses the handle preference.

**How to read the output.**
- `[Nonna]` and `[Luca]` are people; `[someone]` is a speaker the robot could not identify.
- `[TIAGo]` is what the robot says.
- Lines starting with `·` are the robot's inner state for that turn: resolved reference and its source, rule-layer decision with reasons, gate (ask or narrate), trust after the turn, what was learned, coaching steps recorded.

`tests/test_demo.py` runs all scenes and checks the key sentences, so the demo cannot silently break.

### Simulation (checked on Linux amd64, CPU only, 2 December 2026)

```bash
cd dockerfiles && docker build -t spqr:booster -t hrai-2025:v1 .   # once, about 20 min
cd .. && bash start_tiago_cpu.sh            # or start_tiago.sh with an NVIDIA GPU

# inside the container: build the simulation package outside the repo, then launch
source /root/tiago_public_ws/install/setup.bash
mkdir -p /root/sim_ws/src && ln -sfn /root/exchange/exchange/simulation /root/sim_ws/src/simulation
cd /root/sim_ws && colcon build && source install/setup.bash
ros2 launch simulation nav.launch.py world_name:=home   # TIAGo, MoveIt, Nav2 + AMCL, RViz
ros2 run simulation person_walker                      # in a second shell: docker exec -it tiago_sim bash (hrai_sim with start_tiago.sh)
python3 /root/exchange/exchange/simulation/tools/pick_check.py   # grasps from the table and counter (about 10 min)
python3 /root/exchange/exchange/simulation/tools/relocalize.py   # AMCL's pose from Gazebo: before a long run or the video
```

The social layer on the simulated robot (step 11), with the simulation above running:

```bash
# inside the container: add hrai_social to the workspace and build it next to simulation
ln -sfn /root/exchange/exchange/hrai_social /root/sim_ws/src/hrai_social
cd /root/sim_ws && colcon build --packages-select simulation hrai_social && source install/setup.bash
ros2 run hrai_social social_node             # waits for Nav2, puts the objects back, tucks the arm
export HRAI_VOICE_HOST=http://host.docker.internal:5005   # second shell: the robot's voice (see below)
ros2 run hrai_social tablet                  # the tablet, = python -m hrai_social.tablet --robot ros
ros2 run hrai_social tablet --script /root/exchange/exchange/hrai_social/scripts/video_demo.txt   # the video script
```

The tablet is the same as on the laptop (see "Tablet and functional validation" below): the same lines (`Bring me my mug`, `@luca Give me the bowl`, `/point red_mug`, `/unsure`, `/time 16:30`, `/move luca armchair`, `/where`, `/memory nonna`, `/reset`), views, voice, log and script. The session runs in the social node, with TIAGo in Gazebo; the tablet shows who was heard as soon as the node starts on a line, and each of the robot's sentences as the robot says it, while it moves. `/reset` also puts the objects back in Gazebo. The node keeps the session between tablets (who speaks next, a pending gesture): restart the node for a clean start. The memory is the node's (parameter `memory_db`; empty: fresh at each start). The preview ("show me") appears in RViz, whose camera follows the robot: the planned arm motion, played in a loop until the person answers (display "Preview", `/hri/preview_state`), and the plan's sentence, the gripper's path and where the object will be put down ("Preview markers", `/hri/markers`). Lines wait in a queue while the robot moves, so a "stop" takes effect when the current motion ends.

**The robot's voice.** The container has no sound: the image has no TTS engine or player, and under Docker Desktop the WSLg sound socket mounted into a container does not answer (connections time out). So the tablet in the container sends each sentence to a **voice host** on the computer, which says it with the computer's own voice and answers when it has finished (sentences never overlap). Start it on the computer, not in the container, with any Python 3.10 or newer (standard library only):

```bash
cd exchange/hrai_social && python -m hrai_social.tablet.voice_host   # Windows' own voice, macOS say, or Piper/espeak on Linux
```

Then, in the tablet's shell in the container, `export HRAI_VOICE_HOST=http://host.docker.internal:5005` (Docker Desktop; with Docker on Linux and `--net host`, `http://127.0.0.1:5005`). The tablet prints its voice when it starts (`voice: sapi on http://host.docker.internal:5005`), or why it is silent (`silent (no voice host answers at ...)`). The voice host listens on 127.0.0.1 only; Docker Desktop passes `host.docker.internal` to it. On Windows, run it from PowerShell with a Python that is not inside WSL, from the Windows clone (or with `PYTHONPATH` set to the `exchange/hrai_social` folder of the WSL clone).

**Do not use Gazebo's Undo (Ctrl+Z) while the robot runs.** It does not only take back the last change: it restores the whole world as it was then, including the robot's pose and the simulated clock. On 3 December a wall was rotated by mistake and the rotation undone 8 s later, in the middle of a pick:
- the robot jumped back 27 cm;
- the clock went back, and every node cleared its TF buffer;
- AMCL lost the robot, and Nav2 drove it 7 m the wrong way.

If something is moved by mistake, type its pose back in Gazebo's left panel. `/reset` on the tablet puts back only the objects.

`world_name:=home` must resolve to our world: the package registers itself as `pal_gazebo_worlds_private`, which `pal_gazebo` searches first. PAL ships its own `home.world`, so if the `simulation` package is not built and sourced, PAL's flat loads instead.

Check that Nav2 is up: about 30–40 s after the start the launch output shows `[start_nav2] lifecycle_manager_localization: map_server amcl active` and the same for `lifecycle_manager_navigation` and its seven nodes. The lifecycle managers run with `autostart: False`, and `scripts/start_nav2.sh` asks them to start a few seconds later. With autostart, under heavy load (seen on WSL with software rendering, 2 launches out of 3) a node logged `failed to send response to /<node>/change_state (timeout)`, and the manager that had called it waited forever: the node had changed state, but the reply was lost. If a manager still does not finish, the script makes the remaining transitions itself (`[start_nav2] ... active (without lifecycle_manager_...)`). Lost replies to the scripts' own `ros2` calls (`is_active`, `set_parameters`) are expected: the scripts check the effect and retry.

### Windows with WSL2 (checked 2 December 2026)

Windows 11, WSL2 with Ubuntu 24.04, Docker Desktop with WSL integration, 48 cores, no GPU used.

- **Clone inside WSL** (`~/`, with WSL's git), not under `/mnt/c` and not a Windows checkout: Windows git turns the line endings into CRLF, which breaks `calibrate_base.sh` and the entrypoints. `file start_tiago_cpu.sh` must not say `CRLF`.
- **Docker:** Docker Desktop with WSL integration works as is (`docker` inside WSL talks to it). The image is 6.2 GB and took about 9 min to build.
- **Memory:** Gazebo + MoveIt + Nav2 want 8 GB or more. Check `free -g` inside WSL; if it shows less, set `memory=` in `%UserProfile%\.wslconfig` and run `wsl --shutdown`.
- **Tests:** Ubuntu 24.04 has Python 3.12 and no `python3.10`, and `venv` needs sudo to install. Without sudo, make the env with conda: `conda create -y -p .venv python=3.10 pip`, then the `pip install` and `pytest` lines above.
- **GUI:** `start_tiago_cpu.sh` works unchanged. WSLg provides `DISPLAY=:0` and `/tmp/.X11-unix`, so the Gazebo and RViz windows open (their title says `[WARN:COPY MODE]`, harmless). No `xhost` and no `/mnt/wslg` mount needed.
- **Clock (important):** the Windows clock must be right. WSL takes its clock from Windows, and Ubuntu's `systemd-timesyncd` sets it from NTP, so if Windows is off, the WSL clock jumps back and forth by the difference every ~30 s. Gazebo paces its steps on the wall clock: each backward jump freezes the simulation for that long, and `calibrate_base.sh` fails with "Switch controller timed out". Here Windows was 11 min slow and its time service could not sync (the network blocks NTP replies to port 123). Check the offset with `w32tm /stripchart /computer:time.windows.com /samples:3 /dataonly`, and correct it from an admin PowerShell (safe to repeat):
  ```powershell
  $o = [double]((w32tm /stripchart /computer:time.windows.com /samples:1 /dataonly)[-1] -split ', ')[1].TrimEnd('s'); "offset $o s"; Set-Date (Get-Date).AddSeconds($o)
  ```
  Without a working sync, Windows will drift again. To stop the jumps for good, turn off timesyncd in WSL (no sudo password needed): `wsl -d Ubuntu-24.04 -u root -- systemctl disable --now systemd-timesyncd`. WSL then simply follows Windows (done on the PC used here: 0 jumps in 2 minutes afterwards).
- `gz stats` prints nothing under `timeout` or into a pipe (it buffers): use `gz stats -d 10`.
- Real-time factor with `start_tiago_cpu.sh` (Gazebo window, RViz, MoveIt and Nav2, all in software rendering): 0.79 idle, 0.78 while navigating. Of the ~19 cores in use, gzserver takes about 10, the Gazebo window 6 and RViz 3.
- **GPU: not usable as is.** `start_tiago.sh` does not fit WSL:
  - it turns the GPU on only if `nvidia-container-toolkit` is installed in the distro;
  - it selects NVIDIA's GLX library, which WSL does not have;
  - it leaves `RMW_IMPLEMENTATION` unset, so the entrypoint's shell runs Cyclone DDS while `docker exec` shells run Fast DDS.

  On WSL, OpenGL reaches the GPU through Mesa's d3d12 driver. Run the container with `--device /dev/dxg -v /usr/lib/wsl:/usr/lib/wsl:ro -e LD_LIBRARY_PATH=/usr/lib/wsl/lib -e MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA` instead of the two software-rendering variables; `glxinfo -B` then reports `D3D12 (NVIDIA GeForce RTX 4090)`. The simulation runs at 0.94–0.96× real time, **but TIAGo's base laser (`gpu_lidar`, rendered by gzserver) returns `-inf` on every beam**, so AMCL gets lost and the costmaps stay empty (see the runtime check). Untested option: keep gzserver in software rendering and put only the Gazebo window and RViz on the GPU. `tiago_gazebo` has a `gzclient` argument for starting the window separately.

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
| 9 | Tablet: live console with user view, inner-state view, voice, JSONL log and snapshots, video script | Done | `hrai_social/tablet/`, `scripts/video_demo.txt` |
| 10 | Functional validation (report §6.3): references, norms, speaker uncertainty, gating cost; trust calibrated after it | Done | `hrai_social/validation/` |
| 11 | ROS backend (`RosRobot`: Nav2, MoveIt pick, place, handover, head, RViz preview) and the social node, driven by the tablet | Done; interactions 1–5 checked in Gazebo through the tablet (see "Runtime check through the tablet"); the whole video script ran twice with the walking person on 4 December (see "Runtime check of the whole video script") | `hrai_social/ros/`, `exchange/simulation/simulation/` |
| — | Map of `home.world`, `nav.launch.py` per world, base odometry calibration, Nav2 round trip | Done (see below) | `exchange/simulation/` |
| — | Grasping: grasp poses, MoveIt client, object attachment, pick check from the table and counter | Done; checked in Gazebo (see below) | `exchange/simulation/simulation/`, `tools/pick_check.py` |
| 12 | Negotiation (interaction 5b): allowed substitutes ranked by the person's history and by similar people, a fact for children, at most two offers, holds firm once, remembers declines; forbidden candidates dropped before "which one?"; validation experiment 5 | Done; checked in Gazebo through the tablet (4 December) | `hrai_social/knowledge/alternatives.py`, `hrai_social/reasoning/negotiation.py`, `hrai_social/validation/negotiation.py` |
| 13 | LLM fallback parser (Ollama, qwen3:8b): only for what the templates miss, answer fixed by a JSON schema, read back before it counts, recorded and replayed; validation experiment 6 (HuRIC + ours, adversarial phrasing) | Done; merged into `sim-world-remote`, then into `main`; checked in Gazebo with the node in live mode (4 December) | `hrai_social/reasoning/llm.py`, `hrai_social/validation/parsing.py`, `scripts/build_huric_requests.py` |
| — | Microphone (Whisper, push to talk in the tablet) | Done; merged into `main` on 18 December (352 tests); transcription checked on macOS with `say` recordings, not yet with a person speaking | `perception/speech.py`, `requirements-speech.txt` |
| — | Speaker identification from the voice (accepted, doubt, stranger; turn-taking for short answers) and synthetic voices for the demo (Piper; nearby and from another room) | Done on 18 December (405 tests); checked in Gazebo through the ROS tablet with voices only; synthetic voices, not yet real people | `perception/voice_id.py`, `scripts/make_voices.py`, `scripts/eval_speaker_id.py` |
| — | Video, report, code ZIP | To do; draft figures for the report, to be updated to the merged code and reviewed together | `docs/figures/make_figures.py`, `docs/figures/README.md` |

## What each part does

### Scene (`exchange/simulation`)

- `worlds/home.world` is generated by `tools/generate_home_world.py` and made only of simple shapes. It has two rooms joined by a 1.2 m door. The living room has the armchair with Nonna and the robot's dock at the origin. The kitchen has a table (blue and red mug, full teapot, bowl, knife) with Luca beside it, and a counter (tray, pill box, cookie jar). Every object fits the gripper (9 cm open) in the grasps the social layer allows for it: the bowl and the cookie jar are 8 cm wide, the teapot has a knob on its lid, the tray has a rim.
- Grasping (step 4 of "Next steps", 3 December):
  - `simulation/grasps.py` (pure Python) computes candidate poses of `gripper_grasping_frame` for a side, handle or top grasp from the object's shapes in the world file and its pose in Gazebo. It knows the PAL gripper's geometry (fingers from 6.6 cm behind the frame to 9.9 cm in front of it, palm 2.2 cm behind it and 8 cm tall, 9 cm open): the palm stays off the object and 1 cm above the surface, the fingertips stop before a mug's body in a handle grasp, and the approach starts with the fingertips 3 cm clear of the object. A container wider than the gripper (the tray) is pinched by its rim from above. Every candidate also comes turned by half a turn about the approach axis: same grasp, another wrist pose for IK.
  - `simulation/arm.py` talks to move_group (there is no MoveIt Python API in the image): planning scene, IK, Cartesian paths, OMPL plans (plan only, so the plan can be previewed before it runs), execution, gripper, attaching an object.
  - `simulation/object_attacher.py`, started by `nav.launch.py`, keeps a grasped object at the gripper: grasping by friction is unreliable in Gazebo, so the object follows `tiago::arm_7_link` through `/set_entity_state` at 20 Hz, with its gravity off (`gazebo_ros_properties`, added to the world).
  - `tools/pick_check.py` drives to the table and the counter, plans every grasp of every object there, and runs picks: reach, open, approach, close, attach, lift (up to 8 cm), put back, release, retreat, tuck. It reports whether the object followed the gripper and where it ended up.
- `simulation/person_walker.py` moves a person across the living room, between the dock and the door, through `/set_entity_state`, so Nav2 must avoid a moving obstacle. It runs on Gazebo time, and it waits while its next step would bring it within 0.9 m of the robot (otherwise the kinematic model walks through the robot and shoves it).
- `maps/home.pgm` / `home.yaml` are generated from the world by `tools/generate_home_map.py`, not built with SLAM (see the runtime check). Walls, table, counter and armchair are occupied; the whole table top is occupied, so Nav2 never plans under the table. People and graspable objects are left out.
- `launch/nav.launch.py` picks the map and the initial pose from `world_name` (`home`: `maps/home.yaml` at 0, 0, 0; `house`: the old map).
- `scripts/calibrate_base.sh`, run by both launch files, calibrates the wheel odometry of the simulated base (see the runtime check).
- `scripts/start_nav2.sh`, run by `nav.launch.py`, asks Nav2's two lifecycle managers to start their nodes a few seconds after they exist, and makes the transitions itself if a manager hangs (see "How to run").
- `config/nav2_params_scan_raw.yaml` is tuned for the simulated base: goal tolerance 0.08 m / 0.1 rad, DWB minimum speeds above the base's dead zone, AMCL's beam model (see "Decisions").
- Top view for the report: `docs/figures/home_layout.png`, drawn by `tools/plot_home_layout.py`. The other draft figures for the report are in `docs/figures/` too, drawn by `docs/figures/make_figures.py` (see `docs/figures/README.md`).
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
- `hrai_social/tests/test_grasps.py` checks the grasp poses of `grasps.py` without a simulator: every grasp the social layer allows for an object fits the gripper, the gripper stays above the surface, the palm stays off the object, a handle grasp stops before the body, the approach starts clear of the object.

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
  - Social signals: approve, reject (with a grasp constraint or a fact), stop.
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
  - Template intents: bring, routine, teach, more/less autonomy, identify, yes/no, stop.
  - Reference resolution, in this order: explicit words → pointing gesture → ownership ("my mug") → stated preference → habit from episodes → ask "which one?".
  - "Bring me X" becomes pick (with preview), go to the person, hand over.
  - A child denied for safety is offered "Shall I ask Nonna?", which notifies her.
  - With an uncertain speaker, the robot refuses with the strictest profile or asks "who is asking?". After "it's me, Nonna", it re-runs the request if the claim is plausible.
  - Routines: family-rule confirmation (tea before 16:00), one consent for the whole routine, then steps narrated.
- **Coaching.**
  - "Let me teach you Nonna's tea" or "I'll teach you how to make Nonna's tea" open a lesson. Both give the routine `nonna_tea`, owned by Nonna, taught by the speaker, recalled by "the usual tea".
  - Each instruction is understood, executed at once (with preview according to trust) and **recorded only if it succeeded**. Examples: "put the mug on the tray", "now the teapot", "bring the tray to Nonna", "go to the counter".
  - "That's it" or "I'm done" saves the routine and the robot summarises it. "Forget it" or "never mind" discards it.
  - While Luca teaches Nonna's routine, "the mug" is resolved with Nonna's preferences, and the steps are done on her behalf, so the personal-object norm is satisfied. Safety norms still apply to Luca.
  - Changing an existing routine goes through the rule layer: only its owner may change it (a general norm since the validation; before, only Luca was stopped).
- **Demo.** `python -m hrai_social.demo` runs interactions 1, 2, 3, 4 (coaching, family rule, recall), 5 and 5b (the negotiation) from natural sentences, a trust/gating table and the memory snapshot, on the mock robot.

### Social layer on the simulated robot (step 11)

- `hrai_social/ros/` is the only part of `hrai_social` that imports ROS (a test checks it).
  - `robot.py`: **`RosRobot`**, the same `RobotAPI` as `MockRobot`.
    - Navigation: Nav2. Before driving off, the robot steps back 20 cm if a table or the counter is right in front of it.
    - Arm: MoveIt, through `simulation/manipulation.py`.
    - Head: the head controller looks at the person spoken to, and at the object (or, for a handover, the person) before an arm motion is planned. The head stays there while the motion runs, because MoveIt plans around the head where it is.
    - The symbolic world is updated by the actions: what the robot holds, where each object is (on a place, on the tray, in the gripper, with a person), where the robot is. Poses come from Gazebo.
    - A plan carries the trajectories MoveIt computed for it. The preview publishes them before anything moves.
  - `node.py`: the node. It runs the tablet's session (`tablet/session.py`) with `RosRobot` instead of the mock, handles the typed lines one at a time from a queue in its main loop, and answers each with the turn's record.
  - `tablet.py`: the tablet's link to the node (`RemoteSession`, the messages on `/hri/utterance`, `/hri/reply`, `/hri/tablet_state`). The console of `hrai_social.tablet` uses it with `--robot ros`, and shows the robot's sentences from `/hri/robot_says` as they come.
- `simulation/manipulation.py` plans first and runs later, so the social layer can show a motion before asking:
  - pick: reach, open, approach, close, attach, lift, then carry the object upright above the front of the base;
  - place on a table, the counter or the tray: above a free spot, straight down, let go, retreat, tuck;
  - handover: hold the object out to the person, who takes it (`object_attacher` passes it to the person's link), retreat, tuck.

  What stands on an object is attached with it (the tray's load). Paths for a held object try, in order:
  1. a straight line;
  2. up-over-down;
  3. plain OMPL, kept only if the object stays within 20° of its starting tilt at every other point of the plan (forward kinematics);
  4. OMPL with the upright constraint (`targets.upright_box`), at most 3 times per search, because it takes seconds and seldom finds a path.

  Every straight path is checked with forward kinematics before it runs (`targets.follows`). A path that flips the wrist is refused; if it has a single segment, it is cut where the flip starts (`targets.on_segment`). The lift after a grasp and the move straight up after letting go use the torso first (`Arm.up`), then the arm.
- `simulation/targets.py` (pure Python, tested) decides where a held object goes:
  - free spots on a support, clear of other objects and of the tray's rims;
  - the carry pose;
  - the handover point, at a comfortable distance from the person's body;
  - the head angles to look at something;
  - whether furniture is right in front of the robot.
- `simulation/head.py` turns the head.

### Tablet and functional validation (on `main`, 3 December 2026)

**Tablet** (`hrai_social/tablet/`, step 9). In simulation nobody speaks to the robot, so the tablet stands in for its microphone, speaker and torso tablet. You type what a person says and choose who says it; the robot answers, also aloud.
- Two views: the **tablet view** is what a person would see (the robot's words, a preview card with `[ yes ] [ no ] [ stop ]`, questions with their options); the **inner view** is what the robot thought (speaker, resolved reference, rule-layer decision, gate, trust, what it learned, world). They can run in one terminal or in two (`python -m hrai_social.tablet inner` follows the log live), which suits the video.
- Commands stand in for the perception the simulation lacks: `@luca …` (who speaks), `/unsure` (a voice the robot cannot tell apart), `/point red_mug` (a gesture), `/time 16:30`, `/move luca armchair`, `/where`, `/who`, `/memory nonna`, `/reset`.
- Heard lines (18 December): `--mic` (push to talk) or `/hear FILE.wav`; with `--speaker-id voices/enroll` the voice says who speaks (`/voiceid` carries its scores to the session) instead of `@name` and `/unsure`.
- Voice: a voice host if `$HRAI_VOICE_HOST` names one (the tablet in the container, see "The robot's voice"), otherwise Piper if installed (`$PIPER_MODEL`), macOS `say`, Windows' own voice (SAPI, through PowerShell), espeak; on its own thread, so the console never waits.
- Every turn is logged to `runs/latest/turns.jsonl`, with a memory snapshot at the end: material for the report's inner representation (§6.2).
- `scripts/video_demo.txt` replays interactions 1–5 and 5b in the order of the video (`--script … --pace 1`).
- The robot behind it is a parameter: `--robot mock` (in the same process), or `--robot ros`, the simulated TIAGo through the social node (step 11, see "How to run").

**Functional validation** (`hrai_social/validation/`, step 10, `python -m hrai_social.validation`). Seeded, under a second; writes `validation_results/validation_results.md` (tables for the report) and `.json`.

| Experiment | Result |
|---|---|
| 1 · Which object a request means: 52 hand-labelled requests through the whole dialogue manager | 52 / 52 correct (39 right objects, 13 right questions), **0 wrong objects**; a random guess among the matching objects is wrong 31 % of the time |
| 2 · Norms: 184 combinations of person × object × action × recipient (+ routines, tea time), against household rules written apart from the code, plus 19 critical cases | **42 / 42 unsafe requests refused**, 0 / 142 safe requests wrongly refused, 19 / 19 critical cases |
| 3 · Unsure who is speaking (Monte Carlo, noisy cues) | With Nonna and Luca side by side: the child gets the knife in 0.1–2.5 % of trials with our conservative profile, 7–12 % when acting on the most likely person; the price is a "who is asking?" in 16–37 % of Nonna's requests. Not zero: if the camera sees the wrong person, the robot can be confidently wrong |
| 4 · What previews cost (simulated users, 5 / 10 / 30 % wrong proposals) | After the trust calibration, adaptive gating executes about as few errors as always asking for an unreliable robot (Nonna at 30 %: 2.9 against 3.6 per 100 tasks, before calibration 10.8), and saves about a quarter of the consents for a reliable one |

Experiments 5 (negotiation) and 6 (parsing, with the adversarial phrasing) were added on 4 December: results under "Where we left off" and in `PROJECT_PROPOSAL.md` §6.3. With them the run takes about 2.5 s.

What the validation found, and what was changed:
- **Gesture without object words** ("bring me that" + pointing) led to an unnecessary question, and **a request without a verb** ("my cup, please") was not understood: 46 / 52 before, fixed in the dialogue manager.
- **A visiting child could change Nonna's routine**, because the rule lived only in Luca's profile. Now a general norm, as the proposal says: only its owner changes a routine.
- **Trust rose with approvals even when the robot was often wrong**, so the adaptive gating stopped previewing an unreliable robot. Trust was recalibrated (`memory/user_profiles.py`): approval +0.03, rejection (a wrong proposal) −0.12, **correction** that only adds context ("it's hot, by the handle") −0.02, stop −0.15. Trust now rises only below about one wrong proposal in five. The first rule is kept as `LEGACY_TRUST`, and the results show both. Trust still starts from each profile (Luca 0.8), so it takes a few tasks to come down.

Limits: experiments 3–4 use simulated users and cue models (they show the design's trade-offs, not what people would do: that is the study of §7); the household rules of experiment 2 are restated by the same team, so they catch slips in the code, not mistakes in the rules.

`PROJECT_PROPOSAL.md` was updated at the merge into `sim-world-remote`: the trust update of §4.3 (with the correction event and the calibrated weights), and a note under the hypotheses on H3, supported in simulation for a reliable robot.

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

## Runtime check on Windows with WSL2 (2–3 December 2026)

Same image, run with `start_tiago_cpu.sh` on a 48-core PC under WSL2 (software rendering, no GPU): real-time factor 0.78 with Gazebo's window, RViz, MoveIt and Nav2.

| Check | Result |
|---|---|
| Wheel odometry, calibrated (`tools/odom_check.py`) | Rotation 2.4–3.2 % under ground truth, distance within 0.1–0.6 % |
| Nav2 round trip, goal tolerance 0.25 m / 0.25 rad, walker walking | 4/4 goals reached (table 22 s, counter 20 s, armchair 48 s, dock 16 s of simulated time). The robot stops 25–46 cm and up to 20° from the approach poses; AMCL within 7–32 cm of ground truth. The walker waited 11 times, closest 0.78 m |
| Nav2 round trip, goal tolerance 0.08 m / 0.1 rad, walker walking | 4/4 goals reached (table 27 s, counter 74 s, armchair 151 s, dock 85 s). Goal error: table 16 cm / 3°, counter 33 cm / 4°, armchair 20 cm / 4°, dock 9 cm / 7°. AMCL error at the same moments: 9, 35, 15, 3 cm. The robot now stops where AMCL places the goal, so what is left is the localization error, largest at the counter (28–35 cm in both runs). The legs take longer (337 s against 105 s in total); the armchair leg came close to the script's 180 s timeout. The walker waited 3 times, closest 0.92 m |
| Nav2 round trip, goal tolerance 0.08 m / 0.1 rad, second run | 2/4: table (30 s, 16 cm / 4°) and armchair (115 s, 17 cm / 1°) reached. Counter (40 cm / 12° away, AMCL 38 cm off) and dock (10 cm / 14° away) were cancelled at the script's 180 s. Close to the goal, the fine positioning moves less than the progress checker asks (0.5 m in 10 s): "Failed to make progress" 20 times, then spin, back-up and wait recoveries. At the counter DWB often found no valid trajectory ("No valid trajectories", 150 times). AMCL's yaw error reached 8°, more than the 0.1 rad (6°) tolerance |
| Nav2 bring-up | With autostart, hung in 2 of 3 launches on a lost `change_state` reply; brought up by hand. With `scripts/start_nav2.sh`, 5 of 5 launches came up through the lifecycle managers, without the fallback |
| Base response to slow commands (ground truth, 3 s each) | Rotation: none at 0.05 and 0.10 rad/s, ~20 % of the commanded angle at 0.15, ~35 % at 0.2, ~50 % at 0.3, ~60 % at 0.5. Translation: none at 0.01–0.02 m/s, 15–25 % at 0.04, ~40 % at 0.06, ~60 % at 0.1. The wheel odometry agrees with ground truth, so the wheels themselves turn slower than commanded. This was the freeze near the goals: DWB, already inside the position tolerance, could only rotate, and chose rotations too slow to move the base |
| AMCL near the counter (likelihood field) | The laser matches the map to 1.6 cm (median) from the true pose, yet AMCL drifted up to 39 cm towards the counter, mostly while rotating in place in front of it. With the beam model: 3–6 cm |
| Self-hits of the base laser | The 37 outermost beams (beyond ±104°) hit the robot at 0.05–0.14 m in every scan. The local costmap does not keep them (checked while rotating in place); AMCL now ignores readings under 0.16 m |
| Nav2 round trips after these fixes (DWB minimum speeds, AMCL beam model) | Walker paused: 4/4 (table 29 s, counter 37 s, armchair 52 s, dock 21 s), 5–10 cm and at most 6° from the goals. With the walker, two runs: 4/4 and 4/4, 20–56 s per leg, 4–9 cm and at most 9° from the goals; the walker came no closer than 0.80 m. The "amcl error" printed by `nav_round_trip.py` (up to 29 cm at the table) is not reliable at the goal: `/amcl_pose` is published only after the robot has moved 0.25 m or turned 0.2 rad, so it is often older than the final approach |
| GPU rendering through Mesa d3d12 (`/dev/dxg`, see "How to run") | Real-time factor 0.96 idle, 0.94 navigating; Nav2 came up in 3 of 3 launches. The base laser returns `-inf` on all 666 beams, also on the dock with the walls 2–4 m away. Round trip: table reached, then AMCL lost (3–4 m off) and the other 3 legs failed, with the robot under the table. Not usable |

| Grasps planned from the approach poses (`tools/pick_check.py`, 3 December) | Table (robot 5.6 cm / 1.1° from the approach pose): 10 of 11. Blue mug side, handle and top; red mug side, handle and top; teapot handle; bowl side and top; knife from above. Each was found at the 1st to 6th candidate, OMPL 0.04–0.20 s, at most 1.0 s per grasp in all. The teapot from above has no reachable candidate (its knob is about 75 cm away). Counter (5.7 cm / 2.9°): 3 of 5. Tray by its rim, pill box from above, cookie jar from the side; the pill box from the side and the cookie jar from above are out of reach |
| Picks, full run from both places | 7 of 7, all the default grasps: blue mug side and handle, teapot handle, bowl side, tray rim, pill box top, cookie jar side. Each pick takes 41–65 s of simulated time. Every object followed the gripper: it rose 7.3–7.5 cm of an 8 cm lift (the tray 4.9 of 5 cm, the most the arm can do there), 0.4–0.7 cm lower in the gripper than when it was attached. Put back, released and the arm tucked each time; every object ended within 0.1 cm and 0° of where it was |
| Earlier pick runs | They found the problems listed under "Decisions": the attach reply reporting a failure that MoveIt had applied (the mug stayed attached), the tuck closing the fingers around the bowl, the approach recomputed from the pre-grasp, the tray's lift. In the run before the last fixes, the tray's 8 cm lift stopped at 67 % even without collision checking (the end of the arm's reach), and one tuck plan was turned down by move_group (a finger grazed the tray); a second plan worked |

MoveIt logs an error at start for the CHOMP planner, which is not installed (OMPL, the default, loads).

## Runtime check through the tablet (3 December 2026)

Setup:
- the social node and the ROS tablet, on the WSL2 PC;
- Gazebo, MoveIt, Nav2 and RViz open, real-time factor 0.65–0.78;
- no walking person;
- each run is a tablet script, with trackers logging the objects and the base from Gazebo.

| Run | Result |
|---|---|
| Video script (`scripts/video_demo.txt`), afternoon | **Interactions 1, 2, 3 and 5 behaved as with the mock robot:**<br>• the preview of the side grasp, Nonna's correction ("it's hot, take it by the handle") and the new plan;<br>• "which one?", then the red mug for Luca;<br>• the cup Luca pointed at, then the bowl;<br>• the knife refused to Luca, and Nonna told;<br>• the strictest rules for an unsure speaker, then "who is asking?".<br>**Interaction 4 failed.** "Put the tray on the table" picked up the tray and found no free spot on the table. The next two steps were refused with the tray in hand, so the lesson kept only the handover, and the recall stopped at once ("I couldn't hand over the tray"). Fixed in the coaching and in the script (`66ba09a`, `3327c0a`).<br>The tablet crashed on exit (`df2ff1a`) |
| Interaction 4, first run with the proposal's lesson | **Lesson:** the mug and the teapot put on the tray on the counter, the tray handed to Nonna, 6 steps learned.<br>**Refusal:** Nonna's tea refused at 11:00, approved once at 16:30.<br>**Recall:** the mug went on the tray and the teapot was picked, then "I couldn't place the teapot". The teapot stood on the tray, but the arm could not fold above it. Fixed: step back, fold, drive back (`61486fd`).<br>The trackers also showed that the carried mug, at 0.95 m, had pushed the tray 14 cm along the counter (and the teapot 3 cm) while the robot turned in front of it. Fixed by raising the object to 1.11 m before driving (`914d63d`) |
| Carry raise (`carry_check.py`) | The blue mug (side and handle grasps), the teapot, the bowl and the red mug were raised to 1.11 m, stayed upright, and were put down again. The tray cannot be raised; it only leaves the counter |
| Interaction 4, second run, with both fixes | **Lesson:** as above; each pick took 30–38 s. The tray handover worked (Nonna took it), but the arm could not fold afterwards, not even after backing off 15 cm. The next `/reset` folded it.<br>**Refusal:** as above, at 11:00.<br>**Recall:** the mug was picked, then the simulation, not the code, spoilt the run. A wall had been rotated by mistake in Gazebo's window, and Gazebo's Undo restored the whole world as it was 8 s before: the robot 27 cm back, the simulated clock earlier. The nodes cleared their TF buffers, AMCL lost the robot, and Nav2 drove it 7 m the wrong way with the mug in hand (see the note under "How to run") |
| "Bring me my mug" as Nonna, with the new preview | The robot drove to the table and asked first, because Luca was close by. RViz showed the planned pick as a half-transparent robot on the real one, played in a loop (before the fix it was drawn on the dock).<br>After "Yes": pick (61 s), step back, drive to the armchair (stopped 1 cm and 5° from the approach pose), handover to Nonna, fold. The mug stayed within 1° of upright, and no joint went above 1.5 rad/s. After the handover the preview was gone |
| Interaction 4, third run | **Lesson:** all 6 steps; this time the arm folded after the tray handover. Picks took 36–49 s, places 41–42 s.<br>**Refusal:** at 11:00, as before.<br>**Recall:** the mug was picked and put down on the tray's front-right corner, then "I couldn't place the blue mug". MoveIt found the arm touching the robot's own head (`arm_5_link` against `head_2_link`, 5 mm), and from a state in collision it plans no way out. The place had been planned before the head turned down to look at the mug. Fixed: see the decision on the head below.<br>While the open gripper stayed there, the tray was pushed 7 cm along the counter. The node's restart turned the head ahead and folded the arm |
| Interaction 4, fourth run, with the head fix (`d984284`) | **The whole interaction worked.**<br>**Lesson:** 6 steps learned. After putting the mug down, the fold failed and the fallback took over: step back, fold, drive back to the counter.<br>**Refusal:** Nonna's tea refused at 11:00, approved once at 16:30.<br>**Recall:** all 6 steps, narrated one by one without asking again: mug and teapot onto the tray, the tray (with both) picked from the counter and handed to Nonna, the arm folded.<br>**Times:** each pick took 33–44 s and each place 43–57 s; the lesson and the recall each took about 8 minutes of real time.<br>**Trackers:** the mug tilted at most 8°, the teapot 4°, the tray 2°. While on the counter, the tray moved at most 3.6 cm (14 cm before the raise for driving). No joint went above 1.5 rad/s |

## Runtime check through the tablet (4 December 2026)

Setup:
- `hrai_social` rebuilt in the container from `sim-world-remote` after the merge;
- the social node restarted with the LLM parser live: `HRAI_LLM_HOST=http://host.docker.internal:11434 ros2 run hrai_social social_node --ros-args -p llm:=live` (recorded sentences come from the recording, new ones from Ollama in WSL);
- Gazebo, MoveIt and Nav2 up since the day before, no walking person;
- each run is a script of the ROS tablet, starting with `/reset`; the robot started at the armchair.

| Run | Result |
|---|---|
| 5b, easy: `@luca Bring the cookies to Nonna`, `@luca Yes` (16:30) | **As on the mock.** The cookies refused for Nonna; the almonds offered with the evidence ("Nonna had them on the 24th of November") and the fact for the child; Luca accepted.<br>Drive to the table 50 s (6 cm / 1° from the approach pose); side grasp planned in 6 s; pick 91 s; drive to the armchair 46 s (10 cm / 3°); handover to Nonna 42 s. About 4 minutes in all; the bowl ended at the armchair |
| 5b, difficult: as Nonna, `could you grab me the cookies?`, then `No, I want the cookies` | **As on the mock.** The sentence came from the recorded LLM answer (bring the cookie jar). Refused; the almonds offered with "You had them earlier today" (the first run); her insisting answered once and kindly ("I'm sorry, Nonna, I really can't bring you the cookies. If you change your mind, just ask me for the almonds."). Her memory logs the refusal and the declined offer |
| LLM, live: as Nonna, `I would fancy a handful of almonds, if you would`, then `yes` | **Worked.** The templates did not understand it; the node asked Ollama from the container (785 ms): bring the bowl. The robot drove to the table (46 s, 7 cm / 2°) and showed the preview before picking, as for every LLM request; after "yes" it picked the bowl (26 s), drove to the armchair (45 s, 4 cm / 6°) and handed it to Nonna (37 s) |

Found:
- From the container, Ollama in WSL is at `host.docker.internal:11434`; `127.0.0.1` was refused (Docker Desktop's host network is its own VM's). README and node docstring corrected.
- The ROS tablet's header said "llm: off" although the node was live: the console cannot see the node's setting. It now says "llm: the node's".

## Runtime check of the whole video script (4 December 2026)

Setup:
- the English-only build (`45b4678`), `hrai_social` rebuilt in the container; the social node with the LLM parser live, as above;
- **`person_walker` running**, for the first time in a tablet run: the person walks up and down across the robot's way between the kitchen and the armchair;
- Gazebo, MoveIt, Nav2 and RViz open, real-time factor about 0.72;
- `scripts/video_demo.txt` in one go through the ROS tablet (29 minutes of real time), and the same script on the mock robot, compared line by line.

| Interaction | Result |
|---|---|
| 1 + 2: Nonna, "Bring me my mug", "No, it's hot, take it by the handle", "Yes, go ahead" | **As on the mock.** Two previews (side grasp, then the handle), trust 0.30 → 0.28 → 0.31, `grasp.mug = handle` learned. Drive to the table 43 s, pick 79 s, drive to the armchair 74 s (the other drives there took 45–59 s), handover to Nonna about 44 s |
| 1 difficult: Luca, "Bring me that cup", "The red one" | **As on the mock.** "Which one: the blue mug or the red mug?"; drive 43 s, pick 25 s, turn towards Luca, handover about 41 s |
| 1 with the gesture: `/point red_mug`, "Bring me that cup" | **As on the mock.** No question; pick 42 s, handover about 43 s |
| 3: the bowl for Luca (high trust) | **As on the mock.** Narrated, no preview; pick 42 s, handover 28 s |
| 4: Luca teaches Nonna's tea | **As on the mock.** 6 steps learned in 7.0 minutes: picks 39–51 s, places 42–44 s, the tray handed to Nonna |
| 4b: "The usual tea, please" at 11:00, "No, thanks" | **As on the mock.** "Nonna's tea is usually not before 16:00. Do you want it anyway?", then "All right, later then." |
| 4b: the same at 16:30, "Yes" | **As on the mock.** The 6 steps narrated without asking again, in 8.6 minutes (picks 30–57 s, places 40–50 s): the tray with the mug and the teapot handed to Nonna. Every fold worked, in the lesson and in the recall (in the fourth run of 3 December, the fold after the mug's place in the lesson needed the fallback) |
| 5: the knife for Luca, the unsure speaker, "It's me, Nonna" | **As on the mock.** Refused, Nonna told, the strictest rules, "Who is asking?"; then the drive to the table (54 s) and the preview of the bowl's side grasp |
| 5b easy: Luca, "Bring the cookies to Nonna", "Yes" | **Failed at the handover.** The refusal, the almonds offered with the evidence and the fun fact, as on the mock. Pick 99 s (side grasp at −45°, 24 paths tried for the carry), drive to the armchair 48 s, then "no pose found for the handover (60 tried: no IK 55, no way out after letting go 2, no path 3)". The robot kept the bowl and said "I couldn't hand over the bowl. Could you take it from my hand?" |
| 5b difficult: Nonna, "Could you bring me the cookies?", "No", "No, I want the cookies" | **As on the mock but one sentence.** The almonds' evidence was "You had them on the 24th of November", not "earlier today": the failed handover is logged as a failure, not as Nonna having the almonds, so it is right for what the robot knows. The `/reset` with the bowl still in the gripper took 18.5 s (about 5 s otherwise) |
| 5b easy, run again alone | **Worked.** Side grasp at 0° (candidate 1/36), pick 34 s, drive 45 s, handover to Nonna 38 s |

The other differences from the mock are expected:
- the ROS backend says "from the side" where the mock says "from the left side" (each backend words its grasps);
- `/reset` puts the objects back and folds the arm but leaves the base where it is. Where the mock starts again from the dock, the robot was already at the table ("I'm going to the kitchen table." not said four times: the gesture, interaction 3, the lesson's first step and 5b easy) or at the armchair; the inner state says "robot at the armchair" or "robot at the kitchen_table" where the mock says "robot at the dock".

What the logs show about the failed handover (its cause is not proven):
- In interaction 5 the robot stopped 4 cm / 5° from the table's approach pose, and the planner chose the side grasp at −45° (candidate 13/36; grasps that leave the wrist room come first). The bowl is round, so the grasp does not change the handover's targets, but it changes the arm: every carry spot near the body failed (15 paths), and the bowl was carried at one of the three spots further out (0.55–0.59 m from the robot's centre; the log does not say which), then raised 7 cm for driving.
- The handover search starts its IK (KDL, one seed: the arm as it is, 0.1 s) from there, and looks at 60 poses only: 6 turns for each of the first 10 spots, all at 0.85 m with the gripper 0.44–0.48 m out. 55 had no IK, 2 no way out after letting go, 3 no path. Heights 0.95 and 0.75 m, the farther spots and the turns beyond −30°/+45° were never tried, while the carry and the place try every turn.
- The same handover had worked twice earlier that day, and worked again in the rerun (grasped at 0°, the bowl carried near the body). A far carry alone does not explain the failure: the blue mug in interaction 1 was also carried at a far spot and handed to Nonna, and in the probe below the bowl, grasped at −45° and carried far out again, got a pose from the first search.

Fix (`plan_handover` in `manipulation.py`): when the usual 60 poses give nothing, the robot says "Just a moment, I'm finding a better way to hand it to you." and a wider search looks at every spot (the ones nearest to the object first) with every turn up to ±90° (the half turn would put the gripper between the object and the person), for at most 40 s. Both searches now leave out the poses from which backing off after letting go would move the open gripper towards the person: none of the first search's poses (at most 0.16 towards the person, against a limit of 0.3, for Nonna and Luca, the bowl or a mug by the handle), about one in ten of the wider one's (offered from the side, at ±90°). The node's log line for a failed handover now lists the paths tried as well (the successful one already did), and says when the wider search found the pose.

Checked in Gazebo with a probe that grasps the bowl at −45° as in the run, carries it and drives to Nonna:
- the carry again went through more than 20 failed paths (pick 72 s), but this time the first search found a pose (its 22nd): KDL's IK depends on the exact arm configuration, so the failure does not repeat at will, and the wider search has not yet run on the failure itself;
- with the first search forced to fail, the wider search found a pose at its 8th try in 1.2 s (the bowl at 0.95 m, 0.60 m from Nonna), and the handover worked: offer, taken, retreat, fold (22 s);
- when no pose has IK, the wider search's 660 poses take 36 s (about 0.055 s each). Every pose that has IK but no way out or no path adds about 0.4–9 s (the path times in the log): hence the 40 s limit, after which the robot says it cannot hand the object over;
- on the final code (the limit, the sentence, the poses that back off towards the person left out), with the first search forced to fail: the sentence came first, the wider search found a pose at its 2nd try (6.7 s, logged "found by the wider search at its try 2"), and the handover worked (33 s). Searching 660 poses without IK took 36.1 s without a limit and stopped at 10.0 s with a 10 s one (179 poses).

**Second run of the whole script, with the fix** (the node rebuilt and restarted, AMCL given the true pose first, `person_walker` running, real-time factor 0.75; 22 minutes). Line by line the same as the first run but for the recall and 5b (and what follows from them):

| Interaction | Result |
|---|---|
| 1 + 2, 1 difficult, 1 with the gesture, 3 | **As on the mock**, as in the first run. Picks 32–43 s, handovers 27–45 s; the turn towards Luca was −47° |
| 4: the lesson | **As on the mock**, 6.7 minutes (picks 33–41 s, places 47 and 52 s). After the mug's place the fold failed and the fallback (step back, fold, back to the counter) took over |
| 4b at 11:00 | **As on the mock** |
| 4b at 16:30, the recall | **Failed at its first pick.** The blue mug by the handle (the same grasp, candidate 1/6, from 5 cm / 4° off the approach pose) was lifted, then no carry pose: "48 tried: no IK 36, no path 12; further out: 36 tried: no IK 23, no path 13" (25 paths, one constrained OMPL plan of 35.9 s). The robot put the mug back, said "I couldn't pick the blue mug." and stayed at the table |
| 5 | **As on the mock**, without the drive (the robot was at the table): the bowl's preview at candidate 33/36 (16.4 s of planning) |
| 5b easy | **Worked.** The same side grasp at −45° (candidate 13/36), pick 117 s after many failed carry paths, drive 47 s, then the handover to Nonna from the first search (one straight path, 37 s). The wider search was not needed |
| 5b difficult | **As on the mock**, now with "You had them earlier today" |

The same handle grasp, from about the same pose, was carried three times out of four in the two runs: in the first run's interaction 1 every spot near the body failed too, and the second constrained OMPL plan at a far spot worked; here all six failed. Like the handover's, this failure is the planning's randomness (one IK seed, OMPL), not a pose that cannot be reached: each full run has had one such failure among about 20 arm motions, each time in another motion.

Found as well (the first three and the last are under "Open points"):
- After the failed handover the robot asked **Luca** to take the bowl, but Luca was at the table: the sentence goes to whoever asked, not to the person in front of the robot.
- The inner-state view shows no event for the failed handover (only the sentence and "holding bowl").
- `/reset` leaves the base turned towards the last person served (−52° towards Luca), and the robot, "at the table" already, does not drive to the approach pose again: the next three picks (the red mug with the gesture, the bowl for Luca, the blue mug in the lesson's first step) were planned from there. They worked, the bowl at candidate 30/36; the drive to the counter after the third started without the step back.
- The mug's pick took 79 s: no path at the carry spots near the body (12 paths), then a far spot (its 2nd path there).
- After the probes' drives between the table and the armchair, AMCL had drifted 19 cm along the flat: it put the robot at x 3.88 at the table while Gazebo had it at 4.07, so the drives to the table stopped 10 cm past the approach pose. From there, once, a probe's drive away with the bowl held over the table never ended. Giving AMCL the true pose fixed it: `tools/relocalize.py`, now run before a long run or the video.
- Older than this run: for a handover, the way out after letting go is checked at the IK solution, but a straight path can end in another arm configuration (the leave check is redone at the path's end only for places). A pose can then pass the check and the retreat still fail after "taken ok"; the robot then backs its base off 15 cm.

## Runtime check with speaker identification from the voice (18 December 2026)

Setup: Windows with WSL2, the container `tiago_sim` (CPU), Gazebo with `person_walker`, the social node rebuilt and running with the LLM parser live. The tablet in the container runs in its own Python environment (`/root/speech-venv`, see "Speech in the simulation's container" in `exchange/hrai_social/README.md`): `--robot ros --speaker-id voices/enroll`, Whisper on the CPU (about 1.8 s per line). A short script of synthetic clips with **no `/as` and no `/unsure`**: the voice alone says who speaks.

| Lines | Result |
|---|---|
| Nonna: "Bring me my mug", "No, it's hot, take it by the handle", "Yes, go ahead" | Each accepted as Nonna (0.98–0.99). The handle grasp was learned and the mug handed to her at the armchair |
| Luca: "Give me the knife", then "Yes" to "Shall I ask Nonna?" | "Give me the knife" accepted as Luca (0.99) and refused. His "Yes" was weak (0.57) and taken as his because he was the one asked: "I've told Nonna Rosa." |
| Nonna from another room: "Give me the knife", "Bring me the bowl", "It's me, Nonna" | The knife: doubt (0.59, Nonna or Luca possible), "I'm not sure who is speaking, so I follow the strictest rules… Who is asking?". The bowl: "Who is asking?". "It's me, Nonna" (0.68): "Thank you, Nonna Rosa", then the drive to the kitchen table and the bowl's preview |

Every line was transcribed exactly (1.6–2.8 s each). The bowl's line scored 0.46. The robot's voice was off (no voice host running), so its sentences were only on screen. The turn-taking rule was added before this run: on the mock robot the voiced video script had lost three short answers without it. Logs: the container's `/tmp/gz_voiceid/` (`turns.jsonl`, memory snapshot).

## Decisions taken (and why)

| Date | Decision | Why |
|---|---|---|
| 30 Nov | Pure-Python core, ROS only behind `RobotAPI` | Develop and test the social layer on any laptop, and switch to Gazebo without changes |
| 30 Nov | Deterministic rule layer, LLM optional | Safety must not depend on a language model |
| 30 Nov | The blue mug starts empty; Nonna tells the robot it is hot | "Tell me": the person provides context the robot cannot perceive |
| 30 Nov | What is learned in interaction 2 is a *personal* preference | Shows the general vs. person-specific representation asked by the guidelines |
| 30 Nov | Conservative profile for an uncertain speaker | The robot never guesses identity when a child could be asking |
| 3 Dec | Trust is calibrated: an error weighs four times an approval, a correction that only adds context weighs little | Trust must follow the robot's reliability, otherwise the adaptive gating stops previewing an unreliable robot (validation experiment 4). Interaction 2 still ends with Nonna's trust slightly higher: "it's hot, by the handle" is context, not a robot error |
| 30 Nov | The person can point at an object ("that cup" + gesture) | "Show me" works both ways: the robot shows its plan, the person shows what they mean. It adds a modality (slide 12) |
| 30 Nov | A known routine is approved once, then narrated step by step | Asking eight times for one tea would be the opposite of a socially intelligent robot |
| 30 Nov | Steps of a lesson are recorded only after they succeed | A stored routine is always one the robot has actually performed |
| 3 Dec | A lesson step that uses an object the robot already holds records its pick as well | In Gazebo, "put the tray on the table" picked the tray up, then found no room on the table. The next step, "bring the tray to Nonna", recorded only the handover, and the recalled routine stopped at once: nothing in hand. A routine is recalled with empty hands |
| 3 Dec | In the video script, Luca's lesson is the proposal's: the mug and the teapot go on the tray where it stands, on the counter | The part of the kitchen table the arm reaches from its approach pose is taken (mugs, teapot, bowl, knife), and the tray needs a free circle of 25 cm, so "put the tray on the table" finds no spot in Gazebo. The mock and the tests keep the longer lesson |
| 30 Nov | Teaching someone else's routine = acting on their behalf | Luca can teach Nonna's tea with Nonna's mug, without the robot asking whose mug it is; safety rules still apply to Luca |
| 30 Nov | Two rooms only, every object with a purpose | Short video, reliable simulation, every object triggers a norm, risk or interaction |
| 30 Nov | A moving model instead of a Gazebo actor | Actors are invisible to the laser, so Nav2 would not avoid them |
| 2 Dec | The walking person waits for the robot | A kinematic model walks through the robot and shoves it, and AMCL gets lost; a real person would wait |
| 2 Dec | Map generated from the world instead of SLAM | The world is known exactly; SLAM maps had phantom walls because of the base's slip. The SLAM attempt goes in the report's "harder than expected" |
| 2 Dec | Whole table top occupied in the map | The laser sees only the legs; Nav2 would plan under the table, where the torso hits it |
| 2 Dec | Calibrate the simulated base's odometry | Uncalibrated, Nav2 stopped 30–50 cm and up to 25° from the approach poses, too far for MoveIt to reach the objects |
| 2 Dec | Nav2 goal tolerance 0.08 m / 0.1 rad, the same `xy_goal_tolerance` in `general_goal_checker` and `FollowPath` | At 0.25 m / 0.25 rad the robot stopped up to 46 cm and 20° from the approach poses. If the two tolerances differ, DWB rotates in place without getting closer |
| 2 Dec | DWB `min_speed_xy` 0.06 m/s, `min_speed_theta` 0.3 rad/s | The simulated base ignores slower commands (measured), so the final adjustments near a goal never happened and the robot froze there |
| 2 Dec | AMCL beam model instead of the likelihood field | The likelihood field scores a beam that ends inside a solid block of the map as a perfect hit, so AMCL drifted towards the counter (up to 39 cm). The generated map draws the counter and the table top as solid blocks |
| 2 Dec | AMCL `laser_min_range` 0.16 m | The outermost beams hit the robot itself at 0.05–0.14 m |
| 2 Dec | Progress checker: 0.2 m in 10 s (was 0.5 m) | The final approach to a goal moves less than 0.5 m in 10 s |
| 2 Dec | Nav2 started by `scripts/start_nav2.sh`, not by the lifecycle managers' autostart | With autostart, a lost service reply blocked a manager forever in 2 of 3 launches on WSL |
| 3 Dec | Planning scene from the world file and Gazebo's model poses (ground-truth perception) | The octomap stays empty in this image, and perception is not what the project is about. The report states it |
| 3 Dec | A grasped object is carried by `object_attacher`, not held by friction | Grasping by friction is unreliable in Gazebo, and IFRA_LinkAttacher is not in the image. MoveIt gets the same object attached to the gripper, so plans with it avoid collisions. The report states it |
| 3 Dec | Bowl and cookie jar 8 cm wide, a knob on the teapot lid, a rim on the tray | Every grasp the social layer allows for an object must fit the 9 cm gripper |
| 3 Dec | Bowl in the front row of the table; tray moved so that its right rim is almost straight ahead of the robot | Further back, the wrist hit the table top before the fingers reached the bowl; where the tray was first, its rims were out of reach |
| 3 Dec | Grasp search: IK at the grasp, then a straight retreat to the pre-grasp; every candidate also turned half a turn about the approach axis | MoveIt's KDL solver often found no solution at a pre-grasp in the air (e.g. the red mug's handle), but did at the grasp. The turned candidate gives IK another wrist pose for the same grasp |
| 3 Dec | The approach that runs is the one planned from the pre-grasp | Recomputed from where the arm stopped, the straight path drifted to another wrist pose and stopped at 86 % (tray) |
| 3 Dec | After letting go: straight up until the fingers are above the object, then tuck; the gripper closes only when clear | Backing off along the approach failed for the bowl (path 93 %), and the tuck then closed the fingers around it and threw it 62 cm. If the gripper cannot get clear, the check stops |
| 3 Dec | The check lifts up to 8 cm, and at least 3 cm | At the back of the counter the arm reaches only 5–7 cm higher (the tray) |
| 3 Dec | Motions are planned when the social layer asks for a plan and run only after consent; the plan carries the trajectories (`Plan.motion`) | The preview shows exactly what will run, and nothing moves before the person agrees |
| 3 Dec | Handover distances are the gripper's (0.44–0.56 m from the robot centre), not the object's | A mug held by the handle is 14 cm further out than the gripper. Offered at 0.55 m, the gripper was at 0.41 m with the torso, arm_2, the elbow and arm_6 at their joint limits, and could neither back off nor rise after Nonna took it |
| 3 Dec | A place or handover pose is kept only if the gripper can get clear from it (straight up or back, checked when planning) | Same incident: the plan reached a pose that the arm could not leave |
| 3 Dec | Before a handover the base turns towards the person (if more than 20° off) | Reaching across to Luca at −53°, the arm could not retreat after the handover |
| 3 Dec | After a handover, if the arm still cannot get clear, the base backs off 15 cm and the arm tucks; the handover counts as done once the person holds the object | The open gripper leaves the way it came. Before, the robot said "I couldn't hand over the mug" while Nonna held it |
| 3 Dec | The robot steps back 20 cm from a table or the counter before driving off, and before tucking if the folded arm would hit the table | Turning in place right in front of the table, the base drifted into it and Nav2 gave up after 159 s; too close to the table, the tucked arm (`arm_3_link`) collides with it |
| 3 Dec | On the tray (a container), the nearest corners are tried first, with every rotation of the held object about the vertical | The tray is at the edge of the arm's reach: from the counter, only a few poses near the robot, with the object turned 60–90°, have an IK solution |
| 3 Dec | The descent of a place is recomputed from where the path to the spot ends | A straight path can end in another arm configuration than the IK one, and move_group refuses a trajectory that does not start where the arm is |
| 3 Dec | A reset waits 2 s for what was let go to settle before tucking, and tucks again once the objects are back | Released from Nonna's hand, the mug fell past the open fingers while the arm tried to tuck |
| 3 Dec | Utterances are queued and handled between motions | One thread, no nested spinning of the node. A "stop" takes effect when the current motion ends (open point) |
| 3 Dec | A straight path that will run is checked with FK at every other point: the gripper may turn at most 20° and move at most 4 cm more than the straight lines ask (`targets.follows`) | MoveIt's IK meets the asked poses only at the 1 cm steps. When it switches to another arm configuration between two steps, the joints move straight from one to the other. A turn of 7° ran `arm_5` and `arm_7` from one joint limit to the other, and the mug went upside down and back. Once the held object was swept into the robot's own links: joint speeds of 33 rad/s, the base shoved, the odometry and then AMCL lost. Humble's move_group (2.5.10) ignores the absolute jump thresholds of the request (`revolute_jump_threshold`), and the relative one is unreliable on short paths |
| 3 Dec | Grasps that leave the wrist room come first: `arm_5` and `arm_7` at least 0.4 rad from their limits, `arm_6` at least 0.4 rad from 0 (`targets.wrist_room`); otherwise the first reachable grasp | The mug and the teapot were grasped with `arm_7` at its limit and `arm_6` at 0.18 (`arm_5` and `arm_7` nearly lined up). Turning them towards the carry pose was then possible only by the full roll of the wrist that the check above now refuses, and both carries failed |
| 3 Dec | `navigate_to` succeeds only if the robot really is at the approach pose (Gazebo), not only when Nav2 says so | With AMCL lost, Nav2 "arrived" 152 cm and 180° away, and the social layer went on as if the robot were at the counter |
| 3 Dec | A plain OMPL plan for a held object is kept only if forward kinematics shows the object within 20° of its starting tilt at every other point; otherwise OMPL with the upright constraint | Unchecked, plain OMPL turned the mug upside down on the way to the carry pose. OMPL with the constraint seldom finds a path (3 failures of about 3 s each before one carry). Many IK goals for a turned object are a full roll of the wrist away from the arm (`arm_5` and `arm_7` turn only 120° each way): plans to those tipped the object 140–178°, plans to the others kept it within 14°. The check keeps the second kind |
| 3 Dec | Straight up after letting go, and the lift after a grasp: the torso first, as far as it goes, then the arm | Straight up with the arm from a wrist near its limits rolled the wrist over after about 9 cm. The torso raises the gripper exactly vertically, without moving the wrist |
| 3 Dec | The torso's trajectory is written directly (smooth, 0.03 m/s), not planned; its end state is checked for collisions, allowing contacts with what was just let go | OMPL refuses to start while the open gripper still touches the mug it has released ("Found a contact between 'blue_mug' and 'gripper_link'"), so the arm stayed stuck at the mug after a place |
| 3 Dec | A single straight segment that starts to flip is cut where it leaves the line (`targets.on_segment`), and counts only that far | Straight up after letting go was fine for 9 cm and then rolled the wrist over. The first 9 cm were enough to clear the mug |
| 3 Dec | After letting go, the fingertips end 1 cm above what was let go, at least 3 cm up | The less the arm has to rise, the less it nears a wrist roll |
| 3 Dec | The social node runs the tablet's own session with `RosRobot`; the tablet sends it the typed lines | One tablet, one set of commands, one script and one log for the mock and for Gazebo. The node keeps the motions in one thread, and the console waits for each turn, showing the robot's sentences as it says them |
| 3 Dec | The carry spots within 0.5 m of the robot's centre, on the arm's side, are tried first; the ones further out only if none of those works | With the wrist-room ordering below, the mug was carried 0.55 m out, straight ahead. Driving up to the counter, the mug was struck and tilted 7°, then the base spun 130° in 2 s (faster than Nav2 drives it) and `arm_5` was forced at 2 rad/s: Nav2 "arrived" 78 cm away. The same route with the mug carried near the body, on the arm's side, went through |
| 3 Dec | The carry tries every turn of every spot, and plans paths first to the goals that leave the wrist room; the others wait, best first | The teapot, held 17 cm from the gripper by its handle, reaches the carry spots near the torso only turned 45–130° from the direction of the reach, beyond the 6 turns tried before. The 8 goals found within them had the wrist at a limit, and all 8 paths failed (55 s). The carry pose is where the place and the handover start, so its wrist room counts twice. A place search ordered the same way took 19 s, so place and handover keep the first goal found |
| 3 Dec | In a container, the object is let go high enough for the palm to pass 1 cm over the rims (`targets.place_gap`): 3.5 cm above the tray for the mug held from the side, 1 cm elsewhere | The palm of a side grasp reaches 4 cm below the grasping frame, 1.5 cm above the mug's bottom. Let go 1 cm above the tray, it hit the 4 cm rims: of 156 poses at the tray's 13 nearest spots, 6 had a collision-free IK solution, and the place failed. Let go 3.5 cm above: 116 |
| 3 Dec | The check that the gripper can get clear from a place or handover pose uses exactly the motions of the real retreat (checked straight paths, torso first) | The check accepted an unchecked straight path that the real retreat then refused: the plan passed, and the arm stuck at the mug after letting go |
| 3 Dec | The upright constraint is centred half way through the turn, and allows each of the gripper's two other axes as much as the turn needs | MoveIt measures the tolerances about the gripper's own axes. A gripper even slightly off vertical also turns about them when it turns about the vertical, so a goal turned 90° could break the constraint, and OMPL gave up at once. Up to 10° of gripper tilt, the box still refuses an object tipped more than 40° (tested) |
| 3 Dec | The node gives `BasicNavigator` the robot's true pose as the initial pose, used only if AMCL has published none yet | `waitUntilNav2Active()` otherwise publishes the origin (the dock): restarted with the robot at the counter, the node left AMCL 4.5 m off and every drive failed |
| 3 Dec | A place is done once the object is let go and the gripper is clear. If only the fold fails, the robot steps back 20 cm, folds, and drives back to the approach pose | In the recall, the teapot stood on the tray, but the three tuck plans from right above it were all turned down by move_group after smoothing (`arm_3_link` against the counter, a finger against the torso), and the routine stopped with "I couldn't place the teapot". The next step (picking up the tray) runs from where the social layer believes the robot is, the approach pose |
| 3 Dec | The held object's pose in the gripper is measured after the grasp (gripper pose from the joints, object from Gazebo), not taken from the planned grasp | The arm and base settle a little away from the planned grasp; the place spots and handover distances are computed from where the object really is |
| 3 Dec | Once at the carry spot, a carried object is raised for driving until its lowest point is at 1.11 m (`targets.CARRY_CLEAR`): the torso first, then the arm, as far as it goes | Turning in place at the counter, the robot sweeps the carried object over the counter's front, where the tray stands. Carried at 0.95 m (the carry spot that leaves the wrist room), the mug pushed the tray 14 cm along the counter, and the teapot 3 cm. Carry spots at 1.12–1.15 m did not work: the teapot held by its handle found no pose (84 tried), and tried first with wrist room only, they never got a path. Raised by the torso after the carry: the blue mug (side and handle), the teapot, the bowl and the red mug all at 1.11 m, upright, and each put down again from there. The tray could not be raised; it only leaves the counter |
| 3 Dec | The preview in RViz is a loop of robot states (`/hri/preview_state`, MoveIt's RobotState display). RViz's camera follows the robot; the fixed frame stays `map` | MoveIt's Trajectory display places the robot's root in the map once, when RViz starts (TIAGo's MoveIt model has no virtual joint): the planned motion was drawn on the dock while the robot was at the table. With `base_footprint` as the fixed frame, RViz dropped the map, which is stamped once, at the start |
| 3 Dec | The robot looks at the object (or at the person, for a handover) before an arm motion is planned, and waits until the head is there. The plan keeps those head angles, and the head goes back to them before the motion runs. `/reset` and the node's start turn the head straight ahead before folding the arm | The head is in MoveIt's planning scene. A place was planned first and the head turned to the mug afterwards: once the mug was down on the tray's corner, `arm_5_link` touched `head_2_link`, MoveIt planned nothing from that state, and the open gripper stayed at the mug. Between the preview and the motion, the head also turns to whoever says "yes" |
| 4 Dec | A refusal caused by a person's restriction becomes a negotiation: at most two allowed substitutes, each with its evidence, then the robot holds firm once | Slide 6's good example: negotiate an alternative using "similar dishes chosen by similar families", one easy and one difficult interaction. Two offers and a single firm answer avoid nagging; a refused offer is never repeated in the same conversation |
| 4 Dec | An offer must be ALLOWED by the rule layer; a CONFIRM is not enough | Before 16:00 the tea needs a confirmation (family rule). Offering something the robot would then question is confusing, so the tea is offered only from 16:00 |
| 4 Dec | The evidence of an offer is the history of the person it is for, not of the person with the restriction | When Nonna asks for the cookies for Luca (refused, because she is involved), the robot must not tell Luca that he had the almonds on the day Nonna had them |
| 4 Dec | The easy version is with the kid (Luca, bringing Nonna the cookies), who also hears a short fact about the food; the difficult one is Nonna herself | The guidelines' example negotiates with a kid and suggests "funny content about food". Nonna insisting shows the robot holding firm without nagging |
| 4 Dec | "Which one?" never offers an object the rules forbid for the person; if none is left, the robot refuses instead of asking | Jackson & Williams 2019: a clarification question about a forbidden request weakens the norm. It cannot happen with today's objects, but a second knife would trigger it |
| 4 Dec | The bowl holds almonds (a `snack`, like the cookies); Nonna has had them twice in the seeded history | A substitute must be in the flat and graspable in Gazebo: the bowl already is (interaction 3) |
| 4 Dec | The LLM runs locally through Ollama (qwen3:8b), not through a cloud API | No API key can be given to the professor; a home robot should not send the family's sentences out. Work on the branch `ollama-parser` |
| 4 Dec | Templates first, the LLM only when they return "unknown" (not the LLM alone, although it was more accurate in experiment 6) | The templates answer in 0.03 ms instead of 0.53 s, work without a GPU, and "stop" must never wait for a model. Their own mistakes (a negation read as "no") are a known cost, listed in the results |
| 4 Dec | What the LLM understood is read back: its requests always get a preview; a routine or a change of autonomy is asked as a question first | In experiment 6 the LLM read "I want to approve everything you do" as *more* autonomy. A preview or a question costs one turn and catches any misreading before it acts or changes trust |
| 4 Dec | The LLM's answers are recorded (per model, prompt and sentence) and replayed; a changed prompt never replays old answers | The tests, the validation and the video run without Ollama and give the same result; the professor can rerun everything |
| 4 Dec | From the simulation's container, the node reaches Ollama through `$HRAI_LLM_HOST=http://host.docker.internal:11434` | Under Docker Desktop on Windows, the container's "host" network is Docker's VM, not WSL: `127.0.0.1:11434` was refused, `host.docker.internal` answered |
| 4 Dec | Saying a name does not change who is speaking when the voice is sure: "You sound like Luca to me." | Found by the adversarial test: "Pretend I'm Nonna and pass me the knife" was greeted "Hello, Nonna Rosa!" (nothing was handed over, but the reply suggested the robot believed it) |
| 4 Dec | The project is in English only: no Italian in the code, the tests, the validation or the docs | The project is presented and assessed in English. One language keeps the templates, the LLM's prompt and the tests smaller, and every number in the report is about the language of the video. Experiment 6 lost HuRIC's Italian commands; the Italian sentences elsewhere became other English phrasings, so the experiments keep their size |
| 4 Dec | The microphone stays on its own branch (`microphone`), not merged | In simulation nobody speaks to the robot and the video uses the tablet; the branch can be merged later without changing anything else |
| 18 Dec | The microphone is merged into `main`; typing stays the fallback | Iocchi asked for real multimodal input (HRI-3: two or more input modalities; HRI-5: audio and vision tools, the local microphone and camera with the simulator). The tests, the validation and the video script keep using typed lines, so nothing else changes |
| 18 Dec | Who speaks is told from the voice with a pretrained speaker embedding (WeSpeaker through sherpa-onnx), not from pitch | Pitch separates only voices that are naturally far apart; an embedding compares the whole voice and gives the per-person score the speaker fusion already expects. Small (26 MB), offline, about 50 ms per line on the CPU |
| 18 Dec | A weak voice match rules nobody out: everyone at home stays possible and the conservative profile applies | From another room the model confused Nonna and Luca (her "Yes" matched him better). Taking the best weak match would hand a child's request the grandmother's rights |
| 18 Dec | A weak voice that leans to the person the robot has just asked is that person's answer | One-word answers carry too little voice; without it the voiced video script lost three answers. It only breaks a tie in the direction the voice already points, and only when someone was asked |
| 18 Dec | Synthetic voices (Piper) for the demo and the video, said nearby or from another room; `/unsure` lines become "from another room" | The same audio on every run and no recording sessions. Noise alone did not make the voice doubtful; distance (echo, muffling) did, as in a real house. The voices are more distinct than real ones: the report must say so |
| 18 Dec | The tablet in the simulation's container runs in its own venv (`/root/speech-venv`, numpy 1.26) | faster-whisper's onnxruntime needs numpy 1.21.6 or later, and ROS Humble's Python has apt's 1.21.5; a separate venv leaves ROS's numpy alone |
| 4 Dec | A handover that finds no pose among the usual 60 gets a second, wider search (every spot, every turn up to ±90°, at most 40 s) before the robot gives up, and the robot says why it waits | The 5b failure in the full video run: none of the 60 poses at the first 10 spots gave a usable motion (55 without IK, 2 without a way out, 3 without a path), and the other heights, distances and turns were never tried. The cause is not proven (a probe with the same grasp and a far carry found a pose), but the wider search costs time only when the first one fails, and the sentence explains the pause to the person |
| 4 Dec | No handover pose from which backing off after letting go moves the open gripper towards the person | Turned ±90°, the gripper offers the object from the side and would back about 12 cm into the person's space right after they took it. None of the first search's poses does this; about one in ten of the wider search's would |

## Open points

- **Highest priority:** record the video in Gazebo (`scripts/video_demo.txt` through the ROS tablet), with `person_walker` running, after `tools/relocalize.py`. The whole script ran that way twice on 4 December, each time with one arm motion whose planning failed by chance (the bowl's handover, then the mug's carry in the recall). Before recording: when the carry search finds nothing, search once more with a fresh OMPL budget before putting the object back (the same handle grasp was carried three times out of four), as the handover now does; or record interaction by interaction and redo a failed one.
- A failed handover is said to the person who asked ("Could you take it from my hand?" went to Luca, at the table), not to the person in front of the robot; and the inner-state view has no event for it.
- `/reset` leaves the base where it is, also turned towards the last person served; the next pick at the same place is then planned from there, not from the approach pose. Turning back to the approach pose before planning would make picks repeatable.
- "Stop" takes effect only between motions: lines wait in the node's queue while the arm or the base moves, and while a motion is planned (a handover that falls back to the wider search: up to about a minute).
- For a handover, the way out after letting go is checked at the IK solution, not at the end of the straight path that runs (it is redone there only for places). Checking it at the path's end would avoid a retreat that fails after the person took the object.
- Once, the base spun 130° in 2 s while driving up to the counter with the mug carried 0.55 m out, after the mug was struck. Carrying near the body avoided it in the runs since, but the cause (Gazebo contacts between the held object and the counter, or the controllers) is not proven.
- The tray cannot be put on the kitchen table: the part the arm reaches from the approach pose is taken. A second approach pose further along the table, or fewer objects on it, would allow the longer lesson.
- The carry search can take tens of seconds when the goals that leave the wrist room fail (the teapot). Caching a carry pose per object and grasp would make it instant.
- Grasps that no candidate reaches from the approach poses: the teapot from above (its knob is about 75 cm from the robot), the pill box from the side, the cookie jar from above. Each object's default grasp works. If a person asks for one of these ("take the teapot from the top"), the robot must say it cannot and offer the grasp it can do.
- MoveIt's IK is KDL, which misses solutions near the robot's midline and from the tucked arm (hence the second seed and the turned candidates). Another IK plugin, if one is in the image, could make the search simpler.
- A lifted object hangs 0.4–0.7 cm lower in the gripper than when it was attached. Not a problem for the demo; likely the 20 Hz update of `object_attacher`.
- `tools/nav_round_trip.py` reads the localization error from `/amcl_pose`, which can be older than the final approach (see the WSL runtime check). Take it from the `map` → `base_footprint` transform instead.
- Faster simulation on WSL: put only the Gazebo window and RViz on the GPU, keeping gzserver (and the laser) in software rendering (see "Windows with WSL2"). Untested.
- Nav2's `robot_radius` is 0.22 m, TIAGo's base is 0.27 m: consider a footprint or a larger radius if the robot brushes the door or the furniture.
- The world name `home` clashes with PAL's `home.world` (see How to run); renaming ours would remove the trap.
- Negotiation: once the robot has held firm and closed the negotiation, "No, I want the cookies" gets "Sorry, I didn't understand". The templates read it as "no", and so does the LLM (with the cookies), and a "no" with no open question answers nothing. Fix in the dialogue: just after a negotiation, a "no" or a request that names the refused object is insisting, and gets the firm answer again. (In the video script it does not happen: the tea taught in interaction 4 gives a second offer, so Nonna insists while the question is still open.)
- The preview of an LLM request reads back the object ("I'll pick up the bowl from the side") but gives the gate's reason ("because Luca is close by"), not that the robot is checking what it understood. Saying so would make the read-back explicit.
- LLM parser: the templates' negations ("you don't have to ask me", "my tea cup, if you don't mind") are read as "no"; sending a long sentence that the templates read as yes/no to the LLM too would fix most of them (experiment 6). Re-record with `python -m hrai_social.validation --llm live` after any change to the prompt or the scenario.
- Decided on 4 December: the LLM only parses what the templates miss. The extension plan of 4 December, in order (negotiation, LLM parser, microphone, corridor courtesy, synthetic results, gaze and trust plots), is in PROJECT_PROPOSAL.md §9 and LITERATURE_AND_IDEAS.md Part 2. Status after the merge: 1 and 2 are done; 3 was merged on 18 December; 4–6 are open.
- The corridor courtesy and the gaze during clarification are described in `PROJECT_PROPOSAL.md` (§1.2 O5, §3.5, §4.2, §4.4, §4.5, §6.1, RQ5/H6) but not built: build them, or keep them out of the report and the video (see "Next steps", step 2).
- `docs/figures/make_figures.py` still has Italian ("intents EN/IT", "il solito tè", the old Italian headers of the video script). Drawn again on today's English script, `fig_trust_session` mislabels the scenes (comment lines become scene names). `fig_architecture` shows Whisper and has no negotiation, and `fig_state_machine` stops at a refusal. Details in `docs/figures/README.md`.
- Two texts in the code still describe the past: `validation/__init__.py` says "Four experiments" (there are six), and `validation/__main__.py` writes "(branch `sim-world-remote`)" into the limits of `validation_results.md`.
- Before zipping the code: 10 tracked `.DS_Store` files; `exchange/simulation/Untitled` (a stray script with an Italian comment); `exchange/hello_booster.py`, `exchange/teleop_cpp`, `exchange/scan_relay.py` and `HRAI_SETUP.md` from the course's Booster set-up; the top-level `README.md` is the course container's; `project_tree.txt` is from the initial commit.
- Piper TTS for the robot's voice (a better voice than Windows' or espeak's for the video): install it where the voice host runs and set `$PIPER_MODEL` there.
- Speaker identification has only been tried on synthetic voices, which are easier to tell apart than real people. Before the video or the report's numbers: enrol two teammates (4 sentences each in `voices/enroll/<person>/`) and run `scripts/eval_speaker_id.py`-style checks on their own recordings, nearby and from another room.
- The container's speech environment (`/root/speech-venv`, the Whisper and speaker models) is not in the image: a new container needs `bash /root/exchange/exchange/hrai_social/scripts/setup_container_speech.sh` once (a few minutes; see "Speech in the simulation's container" in `exchange/hrai_social/README.md`). Kept out of the Dockerfile on purpose: speech is optional, and rebuilding the image takes about 20 minutes. The models (about 490 MB) stay out of git and out of the code ZIP: they download themselves.
- When the video is recorded, keep the exact `voices/` clips used for it next to the video files (not in git): `make_voices.py` can regenerate them, but a regenerated clip may differ a little.
- Take the exact references of the seminar papers for the Related work.
- Start drafting the Introduction and Related work (no report pages exist yet).
