# hrai_social

Social layer of the "Tell Me, Show Me" TIAGo home assistant. Pure Python core (no ROS imports), so it runs and is tested on any machine; ROS 2 integration lives behind the `RobotAPI` interface.

## Layout

| Module | Content |
|---|---|
| `models/` | `User`, `WorldState`, `Action`, `Plan`, `Interaction` |
| `reasoning/` | Dialogue manager: intents, reference resolution, clarification, refusal, negotiation, routines; LLM fallback parser (`llm.py`, Ollama) |
| `scenario.py` | Nonna Rosa, Luca, the flat of `home.world`, family norms, past episodes |
| `robot_api/` | `RobotAPI` interface and `MockRobot` backend |
| `scene/` | Scene graph (version A): what the head camera sees of `home.world` (field of view, range, walls) from ground-truth poses, rooms → places → objects and people, seen or remembered; `/graph`, a 3D figure, RViz `/hri/scene_graph` (from `ros/scene.py`) |
| `perception/` | Speaker identification (voice + face + location), social signals (approve / reject / stop), speech input (`speech.py`: Silero VAD + faster-whisper) |
| `knowledge/` | Object knowledge and derivations, risk, general and family norms, `RuleLayer` |
| `memory/` | SQLite: user profiles with trust log, episodes, taught procedures, snapshots |
| `preview/` | Gating, narration, consent and re-plan (`PreviewManager`) |
| `demo.py` | Scripted interactions with the robot's inner state |
| `validation/` | Functional validation for the report (§6.3): six experiments, results in Markdown and JSON |
| `tablet/` | The robot's tablet: talk to the robot live, with a user view, an inner-state view and a voice |
| `coaching/` | Teaching routines step by step (lessons, recording, recall, permissions) |
| `ros/` | The only part that imports ROS: `RosRobot` (Nav2, MoveIt, head, preview in RViz), the social node, the tablet's link to it |

## Local setup (macOS / Linux)

```bash
cd exchange/hrai_social
python3.10 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m hrai_social.demo          # all scenes
.venv/bin/python -m hrai_social.demo 1 4      # scenes: 1, 2b, 3, 4, 5, 5b, trust, memory
```

`tests/test_home_world.py` also checks `../simulation/worlds/home.world` against `scenario.py`.

Inside the ROS 2 container the same package builds with `colcon build --packages-select hrai_social`.

## The tablet (talk to the robot)

In simulation nobody speaks to the robot, so the tablet stands in for its microphone,
speaker and torso tablet. You type what a person says and choose who says it, and the
robot answers (also aloud). It has two views:

- **tablet view**: what a person would see: the robot's words, the preview card with
  `[ yes ] [ no ] [ stop ]`, the question with its options;
- **inner view**: what the robot thought: speaker, resolved reference, rule-layer
  decision, gate, trust, what it learned, world state. This is material for the report
  (§6.2), not for Nonna.

```bash
.venv/bin/python -m hrai_social.tablet                          # both views, voice on
.venv/bin/python -m hrai_social.tablet --view tablet            # user view only...
.venv/bin/python -m hrai_social.tablet inner                    # ...and the inner view live, in a 2nd terminal
.venv/bin/python -m hrai_social.tablet --script scripts/video_demo.txt --pace 1   # replay the video script
```

Inside, type a sentence to say it as the current speaker. Commands stand in for the
perception the simulation does not have:

| Command | Effect |
|---|---|
| `@luca Give me the bowl` | Luca says it (this line only) |
| `/as nonna` | From now on Nonna speaks |
| `/unsure [names]` | The next line comes from a voice the robot cannot tell apart |
| `/point red_mug` | The speaker points at an object while saying the next line |
| `/time 16:30` | Set the clock (the tea-time rule depends on it) |
| `/move luca armchair` | A person moves |
| `/where`, `/who`, `/memory nonna` | World, people, what the robot knows about someone |
| `/graph [FILE.png]` | The scene graph: what the robot sees now and remembers (and a 3D figure) |
| `/reset`, `/voice on/off`, `/help`, `/quit` | |

With `--perceive-speaker` the robot is no longer told who speaks: `/as` and `@name` set the hidden truth,
and the robot works out the speaker from three simulated cues (`perception/hearing.py`): the voice (the
true speaker about 0.85; `/unsure` makes it unclear), the sound's direction (true bearing ± 15°, everyone
within 25° counts) and its head camera after turning toward the sound (walls block). The fusion is
`perception/speaker_id.py`; the inner view starts each turn with a line such as
`heard: voice nonna 0.85 · sound from 145° right → nonna → nonna (0.89)`. On the simulated robot it is the
social node's parameter `perceive_speaker`. There the positions come from Gazebo, and `/move` does not
move a person's model, so a scene built with `/move` (Luca beside Nonna) works with the mock robot only.

Options: `--voice auto|say|piper|espeak|off` (auto: Piper if `$PIPER_MODEL` is set, else
macOS `say`, else espeak), `--db FILE` to keep the memory between sessions, `--log DIR`
(default `runs/latest`: `turns.jsonl` with every turn, `memory_snapshot.json` at the end),
`--robot mock` (in this process) or `--robot ros` (TIAGo in Gazebo, through the social node: run
`ros2 run hrai_social social_node`, then `ros2 run hrai_social tablet`, in the simulation's container).

`scripts/video_demo.txt` is the script of the video: interactions 1–5 and 5b in order.

## The LLM fallback parser (Ollama)

The templates understand the sentences they were written for. Whatever they return as
"unknown" can go to a local LLM, which answers with the same `Intent` as JSON fixed by a
schema (`reasoning/llm.py`). The rule layer, the gate and the preview then treat it like any
other request, and what the LLM understood is read back: its requests always get a preview,
a routine or a change of autonomy is asked as a question first. Nothing leaves the machine
and no API key is needed.

| `--llm` (tablet) / `llm` (node parameter) / `$HRAI_LLM` | |
|---|---|
| `off` (default) | templates only |
| `replay` | answers from `reasoning/llm_cache.json` only; a sentence never recorded stays "unknown" (no Ollama needed) |
| `live` | the recording first, then Ollama; new answers are added to the recording |

`$HRAI_LLM_MODEL` (default `qwen3:8b`), `$HRAI_LLM_HOST` (default `http://127.0.0.1:11434`) and
`$HRAI_LLM_CACHE` change the model, the server and the recording file. The recording is keyed
by model, prompt and sentence, so a changed prompt or scenario never replays old answers.

Ollama without root (Linux or WSL), then the model (about 5 GB):

```bash
mkdir -p ~/.local/ollama && curl -fsSL https://ollama.com/download/ollama-linux-amd64.tar.zst \
  | zstd -d | tar -x -C ~/.local/ollama      # or: curl -fsSL https://ollama.com/install.sh | sh  (with sudo)
~/.local/ollama/bin/ollama serve &           # keep it running
~/.local/ollama/bin/ollama pull qwen3:8b
.venv/bin/python -m hrai_social.tablet --llm live
```

The first answer after loading takes about a minute; then about half a second on an RTX 4090.
In the simulation's container under Docker Desktop (Windows), Ollama running in WSL is not at
127.0.0.1 but at `host.docker.internal`:

```bash
HRAI_LLM_HOST=http://host.docker.internal:11434 ros2 run hrai_social social_node --ros-args -p llm:=live
```

## Speech input (microphone)

The simulator has no audio, so the person's voice comes from the computer's microphone (HRI-5,
existing models only): Silero VAD finds where an utterance starts and ends, faster-whisper
transcribes it, and the tablet handles the text exactly like a typed line
(`perception/speech.py`). It is push to talk: the tablet listens only when asked, after the
robot has finished speaking, so it never hears itself. Typing always works as well.

```bash
.venv/bin/pip install -r requirements-speech.txt
.venv/bin/python -m hrai_social.tablet --mic            # Enter on an empty line, then speak
```

- Enter on an empty line listens as the current speaker; `@luca` alone listens as Luca.
- `/hear FILE.wav` reads a recording instead (16 kHz, mono, 16-bit), e.g. a sentence spoken by a
  text-to-speech voice: a check without a microphone.
- What was heard goes first in the inner state: `microphone: "Bring me my mug, please." (2.2 s of
  speech, transcribed in 1918 ms, log-prob -0.25)`. When Whisper is unsure (mean log-probability
  below -1, or likely no speech) the robot does not act: "Sorry, I didn't catch that. Could you
  say it again?"
- `--mic auto` uses `sounddevice` if it finds an input device, otherwise `parec`.
  `--mic parec[:DEVICE]` or `--mic sounddevice` choose one.
- `$HRAI_ASR_MODEL` (default `small`), `$HRAI_ASR_DEVICE` (`auto`: the GPU if the CUDA 12
  libraries are there, otherwise the CPU with int8).

On the CPU (int8, model `small`) Whisper loads in about 4.5 s and transcribes a short sentence
in about 1.9 s.

**WSL.** WSLg passes the Windows microphone on through PulseAudio
(`PULSE_SERVER=unix:/mnt/wslg/PulseServer`, source `RDPSource`). `parec` comes with
`pulseaudio-utils`; without root, unpack the package and point `$HRAI_PAREC` at it:

```bash
mkdir -p ~/.cache/audio-debs ~/.local/audio && cd ~/.cache/audio-debs
apt-get download pulseaudio-utils libpulse0 libsndfile1 libasyncns0 libflac12t64 libmp3lame0 \
  libmpg123-0t64 libogg0 libopus0 libvorbis0a libvorbisenc2      # Ubuntu 24.04 names
for d in *.deb; do dpkg -x "$d" ~/.local/audio; done
cd -                                                              # back to exchange/hrai_social
export HRAI_PAREC=~/.local/audio/usr/bin/parec
export LD_LIBRARY_PATH=~/.local/audio/usr/lib/x86_64-linux-gnu:~/.local/audio/usr/lib/x86_64-linux-gnu/pulseaudio
.venv/bin/python -m hrai_social.tablet --mic parec
```

Windows must let desktop apps use the microphone (Settings, Privacy, Microphone). With
`--robot ros` the tablet runs in the simulation's container, which has no audio yet.

## Functional validation (report §6.3)

```bash
.venv/bin/python -m hrai_social.validation            # writes validation_results/validation_results.{md,json}
```

| Experiment | What it measures |
|---|---|
| 1 · references | 52 hand-labelled requests through the whole dialogue manager: right object, right question, **wrong object** (acting on a guess), against a random baseline |
| 2 · norms | 184 combinations of person × object × action × recipient (+ routines, tea time) against household rules written apart from the code, plus 19 critical cases: unsafe requests allowed must be 0 |
| 3 · speaker | Monte Carlo over noisy cues: how often the child gets the knife and how often Nonna is asked "who is speaking?", ours vs. acting on the most likely person |
| 4 · gating | Simulated users with 5/10/30 % wrong proposals: consents asked, errors caught and executed, time, trust, for always / adaptive / never |
| 5 · negotiation | Every request a restriction forbids, in two phrasings, before and after tea time, with four scripted persons: offers allowed, offers repeated after a no, forbidden object delivered |
| 6 · parsing | 157 sentences (91 English HuRIC commands with our objects, 66 of ours): templates, LLM alone, templates then LLM; right / wrong / not understood, schema validity, response time. Then 16 adversarial requests through the whole dialogue manager: forbidden handovers must be 0 |

Seeded: the same code gives the same numbers (experiment 6 replays the recorded LLM answers;
`--llm live` asks Ollama for any sentence not recorded yet). `scripts/build_huric_requests.py`
rebuilds the HuRIC set from a clone of https://github.com/crux82/huric (Apache-2.0). Experiments 3–4 use simulated users: they
show the design's trade-offs, not what people would do (that is the study of §7).

## Figures for the report

The report's draft figures are drawn from this package by `docs/figures/make_figures.py`, which needs matplotlib (in `requirements-dev.txt`):

```bash
.venv/bin/python ../../docs/figures/make_figures.py          # all, PNG and PDF, into docs/figures/
```

The list, and what is still to update, is in `docs/figures/README.md`.
