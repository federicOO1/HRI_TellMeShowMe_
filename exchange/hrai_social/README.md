# hrai_social

Social layer of the "Tell Me, Show Me" TIAGo home assistant. Pure Python core (no ROS imports), so it runs and is tested on any machine; ROS 2 integration lives behind the `RobotAPI` interface.

## Layout

| Module | Content |
|---|---|
| `models/` | `User`, `WorldState`, `Action`, `Plan`, `Interaction` |
| `reasoning/` | Dialogue manager: intents (EN/IT), reference resolution, clarification, refusal, routines |
| `scenario.py` | Nonna Rosa, Luca, the flat of `home.world`, family norms, past episodes |
| `robot_api/` | `RobotAPI` interface and `MockRobot` backend |
| `perception/` | Speaker identification (voice + face + location), social signals (approve / reject / stop) |
| `knowledge/` | Object knowledge and derivations, risk, general and family norms, `RuleLayer` |
| `memory/` | SQLite: user profiles with trust log, episodes, taught procedures, snapshots |
| `preview/` | Gating, narration, consent and re-plan (`PreviewManager`) |
| `demo.py` | Scripted interactions with the robot's inner state |
| `coaching/` | Teaching routines step by step (lessons, recording, recall, permissions) |

## Local setup (macOS / Linux)

```bash
cd exchange/hrai_social
python3.10 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m hrai_social.demo          # all scenes
.venv/bin/python -m hrai_social.demo 1 4      # scenes: 1, 2b, 3, 4, 5, trust, memory
```

`tests/test_home_world.py` also checks `../simulation/worlds/home.world` against `scenario.py`.

Inside the ROS 2 container the same package builds with `colcon build --packages-select hrai_social`.
