# hrai_social

Social layer of the "Tell Me, Show Me" TIAGo home assistant. Pure Python core (no ROS imports), so it runs and is tested on any machine; ROS 2 integration lives behind the `RobotAPI` interface.

## Layout

| Module | Content |
|---|---|
| `models/` | `User`, `WorldState`, `Action`, `Plan`, `Interaction` |
| `reasoning/` | Dialogue manager: intents, reference resolution, clarification, refusal, negotiation, routines; LLM fallback parser (`llm.py`, Ollama) |
| `scenario.py` | Nonna Rosa, Luca, the flat of `home.world`, family norms, past episodes |
| `robot_api/` | `RobotAPI` interface and `MockRobot` backend |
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
| `/voiceid nonna=0.87 luca=0.04` | The next line's voice matched these people: the voice decides who speaks (sent by a tablet with `--speaker-id`, see below) |
| `/where`, `/who`, `/memory nonna` | World, people, what the robot knows about someone |
| `/reset`, `/voice on/off`, `/help`, `/quit` | |

Options: `--voice auto|host|piper|say|sapi|espeak|off` (auto: the voice host at `$HRAI_VOICE_HOST` if one
answers there, else Piper if `$PIPER_MODEL` is set, else macOS `say`, else Windows' own voice, else espeak; a tablet
without sound, as in the simulation's container, uses a voice host on the computer:
`python -m hrai_social.tablet.voice_host`), `--db FILE` to keep the memory between sessions, `--log DIR`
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
`--robot ros` the tablet runs in the simulation's container, which has no microphone: there it
hears recordings (`/hear`, see "Speech in the simulation's container" below).

### Speaker identification from the voice (`perception/voice_id.py`)

With `--speaker-id DIR` the tablet tells who is speaking from the voice of each line it hears
(microphone or `/hear`): a speaker embedding (WeSpeaker ResNet34 through sherpa-onnx, 256 numbers)
is compared with each person's enrolled voice, the mean embedding of a few WAVs in `DIR/<user id>/`
(`voices/enroll/`, made by `make_voices.py`). It replaces `/as`, `@name` and `/unsure` for heard
lines; typed lines still use them.

```bash
.venv/bin/python -m hrai_social.tablet --speaker-id voices/enroll --script voices/video_demo_voiced.txt
```

- The cosines go through an open-set softmax (temperature 0.1, with "someone else" at cosine 0.3),
  then one of three conclusions: **accepted** (a score of at least 0.75, 0.2 above the next),
  **doubt** (someone at least 0.1, nobody accepted: every family member at home is plausible and
  the rule layer gets the conservative profile, a child's restrictions if a child is at home) or
  **stranger** (nobody reaches 0.1: refused as an unknown person).
- Why doubt includes everyone at home: a weak voice cannot rule anyone out. From another room the
  model confused the two (Nonna's "Yes" matched Luca better than Nonna; Luca's "Bring me the bowl"
  matched both the same).
- Turn-taking: a one-word answer ("Yes", "No", 0.5 s) carries little of the voice and often stays
  in doubt even nearby. If the robot has just asked someone (a preview's consent, its question)
  and the weak voice leans to them, it is their answer: `voice match: Luca 0.57, Nonna 0.08 (weak,
  but luca was asked: taken as theirs)`. It never goes against the voice, and when nobody was asked
  nothing changes. Without it, the voiced video script lost three answers (Nonna's "Yes" to the
  tea, Luca's "Yes" to "Shall I ask Nonna?", Nonna's "No" in 5b).
- The tablet sends the scores before the line (`/voiceid nonna=0.87 luca=0.04`), so with
  `--robot ros` the social node needs neither the model nor the audio. The inner state shows
  `voice match: Nonna 0.87, Luca 0.04 (accepted: nonna)`.
- The model (26 MB) is downloaded once to `~/.local/share/speaker-models/` (`$HRAI_SPEAKER_MODEL`).
  An embedding takes about 50 ms on the CPU.

`scripts/eval_speaker_id.py` says the same 24 sentences (the video script's and the visitor's) in
each voice, nearby and from another room, with no second take, cut by the VAD as the tablet does
(18 December, enrolment 4 sentences each, no question pending):

| where | who speaks | n | right person | wrong person | doubt (anyone at home) | stranger | own cosine, median |
|---|---|---|---|---|---|---|---|
| nearby | nonna | 24 | **22 (92%)** | 0 (0%) | 2 (8%) | 0 (0%) | 0.77 |
| nearby | luca | 24 | **24 (100%)** | 0 (0%) | 0 (0%) | 0 (0%) | 0.77 |
| nearby | visitor | 24 | 0 (0%) | 0 (0%) | 6 (25%) | **18 (75%)** | - |
| another room | nonna | 24 | **2 (8%)** | 0 (0%) | 22 (92%) | 0 (0%) | 0.32 |
| another room | luca | 24 | **1 (4%)** | 0 (0%) | 22 (92%) | 1 (4%) | 0.27 |
| another room | visitor | 24 | 0 (0%) | 0 (0%) | 8 (33%) | **16 (67%)** | - |

No one was taken for someone else (0 of 144). The two nearby doubts are Nonna's "Yes" and "No":
as answers to a question put to her both are taken as hers, and put to Luca neither would be taken
for him. The other errors are on the safe side: a visitor in doubt gets the restrictions of the
youngest person at home, and from another room the family is asked "who is asking?" or gets a
child's limits (Luca once came out a stranger: refused). The voices are synthetic and more
different from each other than real family members' voices, so the nearby numbers are optimistic.

With `--speaker-id` the voiced video script (no `/as` taken into account for heard lines) makes
the mock robot say the same 67 sentences as the typed script.

### Synthetic voices for the demo (`scripts/make_voices.py`)

Instead of recording the family, each line of a tablet script can be spoken by a text-to-speech
voice (Piper, offline), so a demo or the video gets the same audio every time:

```bash
.venv/bin/pip install -r requirements-voices.txt -r requirements-speech.txt
.venv/bin/python scripts/make_voices.py --check      # scripts/video_demo.txt -> voices/ (about 1.5 min)
.venv/bin/python -m hrai_social.tablet --script voices/video_demo_voiced.txt
```

- Three different speakers: Nonna (`en_GB-jenny_dioco-medium`, a little slower and lower), Luca
  (`en_US-hfc_female-medium` raised by 3 semitones: Piper has no child's voice) and a visitor the
  family does not know (`en_US-ryan-medium`). The voices are downloaded once to
  `~/.local/share/piper-voices` (`$PIPER_VOICES`).
- `voices/lines/` has each line of the script; `voices/video_demo_voiced.txt` is the script with
  each line replaced by `/hear` of its clip (run it from `exchange/hrai_social`). A line after
  `/unsure` is said from another room (`lines/NN_<person>_far.wav`: a room echo of 0.6 s, the band
  300-3400 Hz, background noise 12 dB below): Whisper still reads the words, speaker identification
  can no longer tell who it is. (Noise alone did not do it: at 12 dB Nonna was still clearly Nonna.)
- `voices/enroll/<person>/` has sentences that are not in the script, to register each voice for
  speaker identification; `voices/visitor/` has lines by the unknown voice.
- `--check` reads every clip back with Whisper, with the tablet's own pipeline and vocabulary, and
  checks its voice (where sherpa-onnx is installed): a line said nearby must be accepted as its
  speaker, a line from another room must not be accepted as anyone, the visitor must be a stranger.
  A clip that fails is made again, up to 3 times (Piper's output and the room vary a little), so
  the clips show what the script means; the table above gives how often each case happens without
  a second take. On 18 December all 37 clips were read back exactly and all 29 gave the speaker the
  script means (2 of them at the third take).
- `voices/` is not in git: run the script again to get it. The voices are synthetic, which makes
  them easier to tell apart than real people: say so wherever the clips are used.

### Speech in the simulation's container

The container has no microphone, but the tablet there can hear recordings (`/hear`, the voiced
scripts) and tell who speaks. ROS Humble's Python has apt's numpy 1.21.5, and onnxruntime (which
faster-whisper needs) wants 1.21.6 or later, so the tablet gets its own environment: a venv that
still sees ROS and the workspace (`--system-site-packages`), with numpy 1.26 (below 2). The social
node, the walker and the rest of ROS keep apt's numpy. Once per new container (a few minutes;
safe to run again):

```bash
docker exec -it tiago_sim bash /root/exchange/exchange/hrai_social/scripts/setup_container_speech.sh
```

It installs `python3-pip` and `python3.10-venv` with apt if they are missing, makes the venv
`/root/speech-venv` (`$HRAI_SPEECH_VENV`), installs numpy below 2, faster-whisper and sherpa-onnx
(wheels only), downloads Whisper `small` and the speaker model, and prints the versions of both
Pythons' numpy. The venv and the models live in the container, not in the repo: a new container
needs the script again. With `--no-models` the models download themselves on first use instead.

Without internet in the container, copy the models from WSL instead (`-h`: the Hugging Face cache
is made of links):

```bash
docker exec tiago_sim mkdir -p /root/.cache/huggingface/hub /root/.local/share/speaker-models
tar -h -C ~/.cache/huggingface/hub -cf - models--Systran--faster-whisper-small \
  | docker exec -i tiago_sim tar -C /root/.cache/huggingface/hub -xf -
tar -C ~/.local/share/speaker-models -cf - . | docker exec -i tiago_sim tar -C /root/.local/share/speaker-models -xf -
```

Then, with the social node running, from the package folder (the clips' paths are relative to it):

```bash
docker exec -it tiago_sim bash
source /root/sim_ws/install/setup.bash && cd /root/exchange/exchange/hrai_social
/root/speech-venv/bin/python -m hrai_social.tablet --robot ros --speaker-id voices/enroll \
  --script voices/video_demo_voiced.txt          # or without --script, and type /hear voices/lines/...
```

The container has no GPU: Whisper `small` on the CPU takes about 1.8 s per line there.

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
