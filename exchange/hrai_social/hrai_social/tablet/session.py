"""One tablet session: the household, the robot and the dialogue, driven one line at a time.

A line is either something a person says, or a command for the operator (simulation
controls that stand in for perception: who is speaking, what they point at, the time):

    Bring me my mug                 the current speaker says it
    @luca Give me the bowl          Luca says it (one line only)
    /as nonna                       from now on Nonna speaks
    /unsure                         the next line comes from a voice the robot can't tell apart
                                    (default: Nonna or Luca); /unsure luca = only Luca plausible
    /point red_mug                  the speaker points at the red mug while saying the next line
    /time 16:30                     set the clock (family rules depend on it)
    /move luca armchair             a person moves (bystanders, who is near whom)
    /where  /who  /memory nonna     show the world, the people, what the robot knows
    /graph [FILE.png]               the scene graph: what the robot sees and remembers
    /hear FILE.wav                  the current speaker says what the recording says
    (Enter on an empty line)        with --mic: listen to the microphone; "@luca" alone: Luca
    /voice on|off   /reset   /help   /quit

Every handled line returns a TurnRecord, which the views render and the log stores.

The robot is the mock by default. The social node of step 11 (hrai_social/ros/node.py) runs the same
session with the simulated TIAGo (`TabletSession(robot=RosRobot(...))`), and the console reaches it
over ROS (`python -m hrai_social.tablet --robot ros`, hrai_social/ros/tablet.py).
"""
from __future__ import annotations

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory
from hrai_social.perception import Evidence, SpeakerEstimate, SpeakerIdentifier
from hrai_social.perception.hearing import (describe, direction_evidence, face_evidence, head_target,
                                            measure_bearing, voice_evidence)
from hrai_social.reasoning import DialogueManager, State
from hrai_social.reasoning.llm import LLMParser
from hrai_social.robot_api import MockRobot, RobotAPI
from hrai_social.scenario import (LUCA, NONNA, build_alternatives, build_history, build_norms,
                                  build_users, build_world)
from hrai_social.scene import SceneGraph, SceneTracker, default_world_path, load_world
from hrai_social.scene.poses import MockPoses, PoseSource, person_spot
from hrai_social.scene.render import draw, graph_lines


@dataclass
class TurnRecord:
    """Everything about one line: what the user view shows and what the robot thought."""
    kind: str                                   # "utterance" | "command"
    line: str
    speaker: str | None = None                  # user id, "uncertain" or None
    utterance: str | None = None
    pointing: str | None = None
    said: list[str] = field(default_factory=list)
    state: str = "idle"
    events: list[str] = field(default_factory=list)
    preview: dict | None = None                 # pending preview: plan shown to the user
    options: list[str] = field(default_factory=list)
    output: list[str] = field(default_factory=list)   # command output (operator only)
    trust: dict[str, float] = field(default_factory=dict)
    world: dict = field(default_factory=dict)
    clock: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_json(self) -> dict:
        return self.__dict__.copy()


HELP = __doc__.split("\n\n", 1)[1].split("Every handled line")[0].rstrip()


def make_robot(kind: str, world) -> RobotAPI:
    if kind == "mock":
        return MockRobot(world, seed=0)
    if kind == "ros":
        raise SystemExit("RosRobot runs inside the social node: start `ros2 run hrai_social social_node`, "
                         "then `python -m hrai_social.tablet --robot ros`.")
    raise SystemExit(f"unknown robot backend '{kind}'")


class TabletSession:
    """`robot`: "mock", or a RobotAPI that lives as long as the session (the social node's RosRobot).
    Such a robot is not replaced on /reset: its reset(world) puts the objects back (in Gazebo).

    `on_heard`, if set, is called with a first TurnRecord (speaker, utterance, gesture) before the robot
    acts on an utterance: a remote tablet shows who was heard while the robot is still moving."""

    live = False   # whether the robot speaks while a line is handled (see ros/tablet.py)

    def __init__(self, robot: str | RobotAPI = "mock", db: str | Path = ":memory:", history: bool = True,
                 llm: LLMParser | None = None, poses: PoseSource | None = None, world_path: Path | None = None,
                 perceive_speaker: bool = False, seed: int = 0):
        self.robot_kind = robot if isinstance(robot, str) else type(robot).__name__
        self.llm = llm   # None: templates only (reasoning/llm.py)
        self._backend = None if isinstance(robot, str) else robot
        fresh = str(db) == ":memory:" or not Path(db).expanduser().exists()
        self.memory = Memory.open(db, seed_users=build_users().values())
        if history and fresh:
            for ep in build_history():
                self.memory.episodes.add(ep)
        self.rules = RuleLayer(self.memory.profiles.users, build_norms())
        self.speaker = NONNA
        self.pointing: str | None = None
        self.unsure: tuple[str, ...] | None = None
        self.on_heard: Callable[[TurnRecord], None] | None = None
        # The scene graph (hrai_social/scene/): what the head camera sees, from ground-truth poses.
        # `poses`: where things are (the social node gives Gazebo's); None: the mock robot's.
        self.poses = poses
        path = Path(world_path) if world_path is not None else default_world_path()
        self._models = load_world(path) if path.exists() else None
        self.scene: SceneTracker | None = None
        self.turn = 0
        # perceive_speaker: the declared speaker is hidden truth; the robot estimates it from simulated
        # voice, sound direction and its head camera (perception/hearing.py). Off: it is told.
        self.perceive_speaker = perceive_speaker
        self._rng = random.Random(seed)
        self._voice_only_said = False
        if self._backend is not None:
            self.robot = self._backend   # already in its world; the node starts and resets it
            self._new_dialogue()
        else:
            self.reset_world()

    def reset_world(self) -> bool:
        """A new world (memory kept). False if the robot could not put everything back."""
        ok = True
        if self._backend is None:
            self.robot = make_robot(self.robot_kind, build_world())
        else:
            reset = getattr(self._backend, "reset", None)
            ok = bool(reset(build_world())) if reset is not None else True
            self.robot = self._backend
        self._new_dialogue()
        return ok

    def _new_dialogue(self) -> None:
        self.dialogue = DialogueManager(self.robot, self.memory, self.rules,
                                        alternatives=build_alternatives(), llm=self.llm)
        self.ids = SpeakerIdentifier(self.memory.profiles.users)
        self.scene = SceneTracker(self._models) if self._models is not None else None
        if self.scene is not None and isinstance(self.robot, MockRobot):
            # the graph looks again after every robot action, during the turn being handled
            self.robot.after_action = lambda: self.update_scene(self.turn + 1)

    @property
    def world(self):
        return self.robot.world

    # --- one line -----------------------------------------------------------------------

    def handle(self, line: str) -> TurnRecord | None:
        line = line.strip()
        if not line:
            return None
        if line.startswith("/"):
            return self._command(line)
        speaker = self.speaker
        if m := re.match(r"@(\w+)\s+(.*)", line):
            who, line = m.group(1).lower(), m.group(2)
            speaker = self._user_id(who) or speaker
        return self._utterance(line, speaker)

    def _utterance(self, text: str, speaker: str) -> TurnRecord:
        who: str | SpeakerEstimate = speaker
        heard: list[str] = []
        if self.perceive_speaker:
            who, heard = self._perceive(speaker, self.unsure)
        elif self.unsure is not None:
            who = self.ids.identify([Evidence("voice", {u: 0.5 for u in self.unsure})])
        pointing, self.pointing, self.unsure = self.pointing, None, None
        label = speaker if isinstance(who, str) else (
            (who.user_id or "uncertain") if self.perceive_speaker else "uncertain")
        if self.on_heard is not None:
            self.on_heard(self._stamp(TurnRecord("utterance", text, utterance=text, pointing=pointing,
                                                 speaker=label, state="acting")))
        reply = self.dialogue.hear(text, who, pointing)
        rec = TurnRecord("utterance", text, utterance=text, pointing=pointing, speaker=label,
                         said=reply.said, state=reply.state.value, events=heard + reply.events)
        if reply.state is State.WAIT_CONSENT and self.dialogue.preview.pending is not None:
            plan = self.dialogue.preview.pending.plan
            rec.preview = {"action": plan.kind.value, "object": plan.obj, "grasp":
                           plan.grasp.value if plan.grasp else None, "description": plan.description}
            rec.options = ["yes", "no", "stop"]
        elif reply.state is State.CLARIFY and self.dialogue.question is not None:
            rec.options = [o.replace("_", " ") for o in self.dialogue.question.options]
        elif reply.state is State.YES_NO:
            rec.options = ["yes", "no"]
        return self._stamp(rec)

    # --- operator commands ------------------------------------------------------------

    def _command(self, line: str) -> TurnRecord:
        parts = line[1:].split()
        cmd, args = (parts[0].lower(), parts[1:]) if parts else ("help", [])
        rec = TurnRecord("command", line)
        out = rec.output
        if cmd in ("help", "h", "?"):
            out.extend(HELP.splitlines())
        elif cmd == "as" and args:
            uid = self._user_id(args[0])
            if uid:
                self.speaker = uid
                out.append(f"now speaking: {self._name(uid)}")
            else:
                out.append(f"unknown person '{args[0]}'")
        elif cmd == "unsure":
            cands = tuple(u for u in (self._user_id(a) for a in args) if u) or (NONNA, LUCA)
            self.unsure = cands
            out.append(f"next line: voice unclear between {', '.join(self._name(c) for c in cands)}")
        elif cmd == "point" and args:
            if args[0] in self.world.objects:
                self.pointing = args[0]
                out.append(f"next line: the speaker points at the {args[0].replace('_', ' ')}")
            else:
                out.append(f"no object '{args[0]}'; objects: {', '.join(sorted(self.world.objects))}")
        elif cmd == "time" and args:
            try:
                h, m = (int(x) for x in args[0].split(":"))
                self.world.clock = time(h, m)
                out.append(f"clock set to {self.world.clock.strftime('%H:%M')}")
            except ValueError:
                out.append("use /time HH:MM")
        elif cmd == "move" and len(args) == 2:
            uid = self._user_id(args[0])
            if uid and args[1] in self.world.places:
                self.world.people[uid] = args[1]
                out.append(f"{self._name(uid)} is now at the {args[1].replace('_', ' ')}")
                move = getattr(self.robot, "move_person", None)   # the simulator moves the person's model too
                if move is not None and self._models is not None:
                    move(uid, person_spot(self.world, self._models, args[1]))
            else:
                out.append(f"use /move <person> <place>; places: {', '.join(self.world.places)}")
        elif cmd == "where":
            out.extend(self._world_lines())
        elif cmd == "who":
            for uid, u in self.memory.profiles.users.items():
                out.append(f"{u.name} ({uid}): age {u.age}, trust {u.trust:.2f} ({u.trust_level.value}), "
                           f"verbosity {u.verbosity.value}, at the {self.world.people.get(uid, '?')}")
        elif cmd == "memory":
            uid = self._user_id(args[0]) if args else self.speaker
            snap = self.memory.snapshot(uid or self.speaker)
            out.append(f"preferences {snap.get('preferences')}")
            for r in snap.get("trust_history", []):
                out.append(f"trust {r['event']:<14} {r['delta']:+.2f} -> {r['trust_after']:.2f}  \"{r['note']}\"")
            for e in snap.get("recent_episodes", []):
                out.append(f"episode \"{e['utterance']}\" -> {e['action']} {e['object']}: {e['outcome']}")
            out.append(f"procedures owned: {snap.get('procedures_owned')}")
            rec.world["snapshot"] = snap
        elif cmd == "graph":
            graph = self.scene_graph()
            if graph is None:
                out.append("scene graph unavailable: no home.world")
            else:
                out.extend(graph_lines(graph))
                if args:
                    draw(graph, args[0])
                    out.append(f"figure: {args[0]}")
        elif cmd == "reset":
            ok = self.reset_world()
            out.append("world reset (memory kept)" if ok else
                       "world reset (memory kept), but the arm could not be tucked: check the robot")
        elif cmd in ("voice", "quit", "q", "exit"):
            out.append(cmd)  # handled by the console, which owns the voice and the loop
        else:
            out.append(f"unknown command '/{cmd}' (/help)")
        return self._stamp(rec)

    # --- what the console needs (also from a remote session) ------------------------------

    def names(self) -> dict[str, str]:
        """First names by user id, for the views."""
        return {uid: u.name.split()[0] for uid, u in self.memory.profiles.users.items()}

    def snapshots(self) -> dict[str, dict]:
        """What the robot knows about each person (written next to the log at the end)."""
        return {uid: self.memory.snapshot(uid) for uid in self.memory.profiles.users}

    def state(self) -> dict:
        """Who speaks next, and what the next line carries: the console's prompt."""
        return {"speaker": self.speaker, "pointing": self.pointing,
                "unsure": list(self.unsure) if self.unsure is not None else None, "names": self.names()}

    def close(self) -> None:
        self.memory.close()

    def _perceive(self, speaker: str, unclear: tuple[str, ...] | None) -> tuple[SpeakerEstimate, list[str]]:
        """Estimate who speaks from the simulated cues; the true speaker only shapes the cues."""
        users = list(self.memory.profiles.users)
        voice = voice_evidence(speaker, users, self._rng, unclear)
        poses = self.poses
        if poses is None and isinstance(self.robot, MockRobot) and self._models is not None:
            poses = MockPoses(self.robot, self._models)
        if poses is None or self.scene is None:
            est = self.ids.identify([voice])
            lines = [describe(voice, None, None, None, est)]
            if not self._voice_only_said:
                self._voice_only_said = True
                lines.append("heard: no home.world, voice only")
            return est, lines
        pos = poses.positions()
        people = {u: pos[u] for u in users if u in pos}
        if speaker not in people or "robot" not in pos:      # no position to hear the sound from
            est = self.ids.identify([voice])
            return est, [describe(voice, None, None, None, est).replace("heard: ", "heard: sound: speaker not located · ", 1)]
        robot = pos["robot"]
        heading = poses.camera().yaw                     # where the head looked when the sound came
        bearing = measure_bearing(robot, people[speaker], self._rng)
        direction = direction_evidence(robot, bearing, people)
        turn = getattr(self.robot, "look_toward", None)
        if turn is not None:
            turn(head_target(robot, bearing))
        face = face_evidence(poses.camera(), people, self.scene.walls)
        est = self.ids.identify([voice, direction] + ([face] if face is not None else []))
        rel = (bearing - heading + math.pi) % (2 * math.pi) - math.pi
        return est, [describe(voice, rel, direction, face, est)]

    def scene_graph(self) -> SceneGraph | None:
        """The scene graph after the last turn (None without home.world)."""
        if self.scene is None:
            return None
        if not self.scene.graph.nodes:
            self.update_scene()
        return self.scene.graph

    def update_scene(self, turn: int | None = None) -> None:
        """Look again; `turn`: the turn the sightings belong to (default: the last one handled)."""
        if self.scene is None:
            return
        poses = self.poses
        if poses is None and isinstance(self.robot, MockRobot):
            poses = MockPoses(self.robot, self._models)
        if poses is not None:
            self.scene.update(self.world, poses, self.turn if turn is None else turn)

    # --- helpers --------------------------------------------------------------------------

    def _stamp(self, rec: TurnRecord) -> TurnRecord:
        self.turn += 1
        self.update_scene()
        rec.trust = {uid: round(u.trust, 3) for uid, u in self.memory.profiles.users.items()}
        rec.clock = self.world.clock.strftime("%H:%M")
        rec.world.update({
            "robot_at": self.world.robot_place,
            "holding": self.world.holding,
            "people": dict(self.world.people),
            "objects": {o.name: o.location for o in self.world.objects.values()},
        })
        if self.dialogue.coaching is not None:
            c = self.dialogue.coaching
            rec.world["coaching"] = {"routine": c.name, "author": c.author, "steps": len(c.steps)}
        return rec

    def _world_lines(self) -> list[str]:
        w = self.world
        lines = [f"clock {w.clock.strftime('%H:%M')}; robot at the {w.robot_place}, "
                 f"holding {w.holding or 'nothing'}"]
        for place in w.places:
            things = [o.name for o in w.objects_at(place) if o.location != "robot_gripper"]
            people = w.people_at(place)
            if things or people:
                lines.append(f"{place}: {', '.join(people + things)}")
        return lines

    def _user_id(self, who: str) -> str | None:
        who = who.lower()
        for uid, u in self.memory.profiles.users.items():
            if who == uid or who in (n.lower() for n in u.name.split()):
                return uid
        return None

    def _name(self, uid: str) -> str:
        u = self.memory.profiles.get(uid)
        return u.name.split()[0] if u else uid
