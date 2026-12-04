"""The robot's tablet: talk to the robot and see what it thinks.

    python -m hrai_social.tablet                       # both views in one terminal
    python -m hrai_social.tablet --view tablet         # only what a person would see
    python -m hrai_social.tablet --script demo.txt     # replay a script (one line per turn)
    python -m hrai_social.tablet inner                 # in a 2nd terminal: inner state, live
    python -m hrai_social.tablet --robot ros           # the simulated TIAGo (needs the social node)

Options: --voice auto|say|piper|espeak|off, --db FILE (keep the memory between sessions),
--log DIR (default runs/latest), --pace SECONDS (pause between script lines), --no-color,
--llm off|replay|live (what the templates do not understand goes to a local LLM through Ollama:
replay = recorded answers only, live = ask Ollama; default: $HRAI_LLM, else off).
Type /help inside for the commands.

With --robot ros the session runs in the social node (`ros2 run hrai_social social_node`, in the
simulation's container), which drives TIAGo in Gazebo; this console sends it each line and shows the
robot's words as it says them, while it moves.
"""
from __future__ import annotations

import argparse
import json
import sys
import time as wall
from pathlib import Path

from hrai_social.reasoning import llm as llm_parser
from hrai_social.tablet.session import TabletSession, TurnRecord
from hrai_social.tablet.views import Style, inner_view, said_rows, tablet_view
from hrai_social.tablet.voice import Voice

DEFAULT_LOG = Path("runs") / "latest"


def unsaid(said: list[str], shown: list[str]) -> list[str]:
    """The sentences of a turn not shown yet (a remote robot's are shown as it says them)."""
    rest = list(said)
    for text in shown:
        if text in rest:
            rest.remove(text)
    return rest


class Console:
    """`session`: a TabletSession, or a session in the social node (hrai_social/ros/tablet.py) with the
    same interface, whose robot speaks while it acts (`live`)."""

    def __init__(self, session: TabletSession, view: str, voice: Voice, log_dir: Path | None,
                 color: bool, out=print):
        self.session, self.view, self.voice, self.out = session, view, voice, out
        self.style = Style(color)
        self.log = None
        self._shown: list[str] = []   # the robot's sentences of this turn already shown (live)
        self._heard = False           # who said what already shown (live)
        if getattr(session, "live", False):
            session.on_heard, session.on_said = self._on_heard, self._on_said
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            self.log = (log_dir / "turns.jsonl").open("w", encoding="utf-8")
            self.log_dir = log_dir

    def names(self) -> dict[str, str]:
        return self.session.names()

    def prompt(self) -> str:
        s = self.session
        who = "someone?" if s.unsure else self.names().get(s.speaker, s.speaker)
        extra = f" ↗{s.pointing}" if s.pointing else ""
        return f"[{who}{extra}] > "

    def step(self, line: str) -> bool:
        """Handle one line; False when the session should end."""
        self._shown, self._heard = [], False
        rec = self.session.handle(line)
        if rec is None:
            return True
        if rec.kind == "command" and rec.output and rec.output[0] in ("quit", "q", "exit"):
            return False
        if rec.kind == "command" and rec.output and rec.output[0] == "voice":
            on = self.voice.set_enabled(not line.strip().endswith("off"))
            rec.output = [f"voice {'on' if on else 'off'} ({self.voice.engine})"]
        names = self.names()
        rest = unsaid(rec.said, self._shown)
        if self.view in ("tablet", "both"):
            for row in tablet_view(rec, names, self.style, echo=not self._heard, said=rest):
                self.out(row)
        if self.view in ("inner", "both"):
            for row in inner_view(rec, names, self.style):
                self.out(row)
        for text in rest:
            self.voice.say(text)
        self._log(rec)
        return True

    def _on_heard(self, rec: TurnRecord) -> None:
        """A remote robot heard a line and starts acting: show who said what now."""
        self._heard = True
        if self.view in ("tablet", "both"):
            for row in tablet_view(rec, self.names(), self.style, said=[]):
                self.out(row)

    def _on_said(self, text: str) -> None:
        """A remote robot says something while it acts."""
        self._shown.append(text)
        if self.view in ("tablet", "both"):
            for row in said_rows(text, self.style):
                self.out(row)
        self.voice.say(text)

    def _log(self, rec: TurnRecord) -> None:
        if self.log is not None:
            self.log.write(json.dumps(rec.to_json(), ensure_ascii=False) + "\n")
            self.log.flush()

    def close(self) -> None:
        self.voice.wait()
        if self.log is not None:
            self.log.close()
            snaps = self.session.snapshots()
            (self.log_dir / "memory_snapshot.json").write_text(
                json.dumps(snaps, indent=2, ensure_ascii=False), encoding="utf-8")


def follow_inner(log_dir: Path, color: bool, out=print, poll: float = 0.3, once: bool = False) -> None:
    """Second-terminal view: print the inner state of each turn as the tablet logs it."""
    path = log_dir / "turns.jsonl"
    style = Style(color)
    out(style.head(f"Inner state of the robot (following {path}, Ctrl-C to stop)"))
    while not path.exists():
        if once:
            return
        wall.sleep(poll)
    with path.open(encoding="utf-8") as f:
        while True:
            line = f.readline()
            if not line:
                if once:
                    return
                wall.sleep(poll)
                continue
            rec = TurnRecord(**json.loads(line))
            names = {u: u.capitalize() for u in rec.trust}
            for row in inner_view(rec, names, style):
                out(row)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m hrai_social.tablet", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", nargs="?", choices=["talk", "inner"], default="talk")
    p.add_argument("--view", choices=["both", "tablet", "inner"], default="both")
    p.add_argument("--robot", choices=["mock", "ros"], default="mock",
                   help="mock (in this process) or ros (the simulated TIAGo, through the social node)")
    p.add_argument("--voice", default="auto")
    p.add_argument("--db", default=":memory:", help="SQLite file to keep the memory between sessions")
    p.add_argument("--log", default=str(DEFAULT_LOG), help="directory for turns.jsonl and snapshots")
    p.add_argument("--no-log", action="store_true")
    p.add_argument("--script", help="file with one line per turn ('#' = comment)")
    p.add_argument("--pace", type=float, default=0.0, help="seconds between script lines")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--llm", choices=llm_parser.MODES, default=None,
                   help="LLM fallback parser (Ollama): off, replay (recorded answers) or live")
    a = p.parse_args(argv)
    color = not a.no_color and sys.stdout.isatty()

    if a.mode == "inner":
        try:
            follow_inner(Path(a.log), color)
        except KeyboardInterrupt:
            pass
        return

    if a.robot == "ros":
        from hrai_social.ros.tablet import RemoteSession  # needs ROS 2: run it in the simulation's container
        if a.db != ":memory:":
            print("--db is ignored with --robot ros: the memory is the social node's (parameter memory_db)")
        if a.llm is not None:
            print("--llm is ignored with --robot ros: set the social node's parameter llm")
        session = RemoteSession()
        print("waiting for the social node (ros2 run hrai_social social_node)...", flush=True)
        session.wait_for_node()
    else:
        session = TabletSession(robot=a.robot, db=a.db, llm=llm_parser.make(a.llm))
    voice = Voice(a.voice)
    console = Console(session, a.view, voice, None if a.no_log else Path(a.log), color)
    llm_mode = ("the node's" if a.robot == "ros"        # set by the node's parameter, not here
                else getattr(getattr(session, "llm", None), "mode", "off"))
    print(console.style.head("TIAGo tablet · Tell Me, Show Me") +
          console.style.dim(f"   (voice: {voice.engine}; robot: {a.robot}; "
                            f"llm: {llm_mode}; /help for commands)"))
    try:
        if a.script:
            for raw in Path(a.script).read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                print(console.style.dim(console.prompt()) + line)
                if not console.step(line):
                    break
                if a.pace:
                    voice.wait()
                    wall.sleep(a.pace)
        else:
            while True:
                try:
                    line = input(console.prompt())
                except EOFError:
                    break
                if not console.step(line):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        console.close()
        session.close()
        if not a.no_log:
            print(console.style.dim(f"log: {Path(a.log) / 'turns.jsonl'}, "
                                    f"memory: {Path(a.log) / 'memory_snapshot.json'}"))


if __name__ == "__main__":
    main()
