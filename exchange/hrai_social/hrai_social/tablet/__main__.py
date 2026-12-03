"""The robot's tablet: talk to the robot and see what it thinks.

    python -m hrai_social.tablet                       # both views in one terminal
    python -m hrai_social.tablet --view tablet         # only what a person would see
    python -m hrai_social.tablet --script demo.txt     # replay a script (one line per turn)
    python -m hrai_social.tablet inner                 # in a 2nd terminal: inner state, live

Options: --voice auto|say|piper|espeak|off, --db FILE (keep the memory between sessions),
--log DIR (default runs/latest), --pace SECONDS (pause between script lines), --no-color.
Type /help inside for the commands.
"""
from __future__ import annotations

import argparse
import json
import sys
import time as wall
from pathlib import Path

from hrai_social.tablet.session import TabletSession, TurnRecord
from hrai_social.tablet.views import Style, inner_view, tablet_view
from hrai_social.tablet.voice import Voice

DEFAULT_LOG = Path("runs") / "latest"


class Console:
    def __init__(self, session: TabletSession, view: str, voice: Voice, log_dir: Path | None,
                 color: bool, out=print):
        self.session, self.view, self.voice, self.out = session, view, voice, out
        self.style = Style(color)
        self.log = None
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            self.log = (log_dir / "turns.jsonl").open("w", encoding="utf-8")
            self.log_dir = log_dir

    def names(self) -> dict[str, str]:
        return {uid: u.name.split()[0] for uid, u in self.session.memory.profiles.users.items()}

    def prompt(self) -> str:
        s = self.session
        who = "someone?" if s.unsure else self.names().get(s.speaker, s.speaker)
        extra = f" ↗{s.pointing}" if s.pointing else ""
        return f"[{who}{extra}] > "

    def step(self, line: str) -> bool:
        """Handle one line; False when the session should end."""
        rec = self.session.handle(line)
        if rec is None:
            return True
        if rec.kind == "command" and rec.output and rec.output[0] in ("quit", "q", "exit"):
            return False
        if rec.kind == "command" and rec.output and rec.output[0] == "voice":
            on = self.voice.set_enabled(not line.strip().endswith("off"))
            rec.output = [f"voice {'on' if on else 'off'} ({self.voice.engine})"]
        names = self.names()
        if self.view in ("tablet", "both"):
            for row in tablet_view(rec, names, self.style):
                self.out(row)
        if self.view in ("inner", "both"):
            for row in inner_view(rec, names, self.style):
                self.out(row)
        for text in rec.said:
            self.voice.say(text)
        self._log(rec)
        return True

    def _log(self, rec: TurnRecord) -> None:
        if self.log is not None:
            self.log.write(json.dumps(rec.to_json(), ensure_ascii=False) + "\n")
            self.log.flush()

    def close(self) -> None:
        self.voice.wait()
        if self.log is not None:
            self.log.close()
            snaps = {uid: self.session.memory.snapshot(uid) for uid in self.session.memory.profiles.users}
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
    p.add_argument("--robot", default="mock", help="mock (today) or ros (step 11)")
    p.add_argument("--voice", default="auto")
    p.add_argument("--db", default=":memory:", help="SQLite file to keep the memory between sessions")
    p.add_argument("--log", default=str(DEFAULT_LOG), help="directory for turns.jsonl and snapshots")
    p.add_argument("--no-log", action="store_true")
    p.add_argument("--script", help="file with one line per turn ('#' = comment)")
    p.add_argument("--pace", type=float, default=0.0, help="seconds between script lines")
    p.add_argument("--no-color", action="store_true")
    a = p.parse_args(argv)
    color = not a.no_color and sys.stdout.isatty()

    if a.mode == "inner":
        try:
            follow_inner(Path(a.log), color)
        except KeyboardInterrupt:
            pass
        return

    session = TabletSession(robot=a.robot, db=a.db)
    voice = Voice(a.voice)
    console = Console(session, a.view, voice, None if a.no_log else Path(a.log), color)
    print(console.style.head("TIAGo tablet · Tell Me, Show Me") +
          console.style.dim(f"   (voice: {voice.engine}; /help for commands)"))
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
        if not a.no_log:
            print(console.style.dim(f"log: {Path(a.log) / 'turns.jsonl'}, "
                                    f"memory: {Path(a.log) / 'memory_snapshot.json'}"))


if __name__ == "__main__":
    main()
