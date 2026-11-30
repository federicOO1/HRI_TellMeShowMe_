# hrai_social

Social layer of the "Tell Me, Show Me" TIAGo home assistant. Pure Python core (no ROS imports), so it runs and is tested on any machine; ROS 2 integration lives behind the `RobotAPI` interface.

## Layout

| Module | Content |
|---|---|
| `models/` | `User`, `WorldState`, `Action`, `Plan`, `Interaction` |
| `scenario.py` | Nonna Rosa, Luca and the furnished house |
| `robot_api/` | `RobotAPI` interface and `MockRobot` backend |
| `knowledge/` | Object knowledge, risk assessment, norms, `RuleLayer` |
| `memory/`, `reasoning/`, `preview/`, `coaching/` | Next steps |

## Local setup (macOS / Linux)

```bash
cd exchange/hrai_social
python3.10 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Inside the ROS 2 container the same package builds with `colcon build --packages-select hrai_social`.
