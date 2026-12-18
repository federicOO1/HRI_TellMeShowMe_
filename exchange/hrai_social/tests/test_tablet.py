import json
import re
from pathlib import Path

import pytest

from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_history, build_world
from hrai_social.tablet import Style, TabletSession, Voice, inner_view, tablet_view
from hrai_social.tablet.__main__ import Console, follow_inner, main, typed, unsaid

NAMES = {"nonna": "Nonna", "luca": "Luca"}
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "video_demo.txt"


@pytest.fixture
def s():
    return TabletSession()


def plain(rows):
    return [re.sub(r"\033\[[0-9;]*m", "", r) for r in rows]


# --- session: utterances and commands -------------------------------------------------

def test_utterance_by_current_speaker_and_preview_card(s):
    rec = s.handle("Bring me my mug")
    assert rec.speaker == "nonna" and rec.state == "wait_consent"
    assert rec.preview["object"] == "blue_mug" and rec.preview["grasp"] == "side"
    assert rec.options == ["yes", "no", "stop"]
    assert rec.trust["nonna"] == 0.3 and rec.world["robot_at"] == "kitchen_table"


def test_at_prefix_speaks_for_one_line(s):
    rec = s.handle("@luca Give me the bowl")
    assert rec.speaker == "luca" and s.speaker == "nonna"
    assert rec.world["objects"]["bowl"] == "luca"


def test_clarification_options(s):
    rec = s.handle("@luca Bring me that cup")
    assert rec.state == "clarify" and rec.options == ["blue mug", "red mug"]


def test_point_applies_to_next_line_only(s):
    s.handle("/point red_mug")
    rec = s.handle("@luca Bring me that cup")
    assert rec.pointing == "red_mug" and rec.world["objects"]["red_mug"] == "luca"
    assert s.pointing is None


def test_unsure_voice(s):
    s.handle("/unsure")
    rec = s.handle("Give me the knife")
    assert rec.speaker == "uncertain" and "not sure who is speaking" in rec.said[0]
    assert s.unsure is None


def test_time_move_where_who_memory(s):
    assert s.handle("/time 11:00").output == ["clock set to 11:00"]
    assert "Luca is now at the armchair" in s.handle("/move luca armchair").output[0]
    assert any("armchair: nonna, luca" in line for line in s.handle("/where").output)
    assert any(line.startswith("Luca (luca)") for line in s.handle("/who").output)
    s.handle("Bring me my mug"); s.handle("no")
    rec = s.handle("/memory nonna")
    assert rec.world["snapshot"]["trust_history"][0]["event"] == "rejection"


def test_reset_keeps_memory(s):
    s.handle("Bring me my mug"); s.handle("No, by the handle"); s.handle("yes")
    s.handle("/reset")
    assert s.world.obj("blue_mug").location == "kitchen_table"
    assert s.memory.profiles.get("nonna").preferences["grasp.mug"] == "handle"


@pytest.mark.parametrize("line", ["/as zorro", "/point spoon", "/time noon", "/move luca garden", "/fly"])
def test_bad_commands_explain(s, line):
    out = s.handle(line).output
    assert out and not out[0].startswith(("now", "next", "clock", "Luca is"))


def test_ros_backend_lives_in_the_social_node():
    with pytest.raises(SystemExit, match="social_node"):
        TabletSession(robot="ros")


class KeptRobot(MockRobot):
    """A robot the session does not own (the social node's RosRobot): /reset asks it to reset."""

    def __init__(self):
        super().__init__(build_world(), seed=0)
        self.resets = 0

    def reset(self, world) -> bool:
        self.resets += 1
        self._world = world
        return False


def test_a_robot_given_to_the_session_is_kept_and_reset():
    robot = KeptRobot()
    s = TabletSession(robot=robot)
    assert s.robot is robot and robot.resets == 0           # the node starts it itself
    s.handle("@luca Give me the bowl")
    out = s.handle("/reset").output
    assert s.robot is robot and robot.resets == 1
    assert "could not be tucked" in out[0]
    assert s.world.obj("bowl").location == "kitchen_table"


def test_heard_comes_before_the_robot_acts(s):
    seen = []
    s.on_heard = lambda rec: seen.append((rec.speaker, rec.utterance, rec.state, len(s.robot.log)))
    s.handle("/point red_mug")
    s.handle("@luca Bring me that cup")
    assert seen == [("luca", "Bring me that cup", "acting", 0)]


def test_db_persists_between_sessions(tmp_path):
    db = tmp_path / "m.db"
    a = TabletSession(db=db)
    a.handle("You can just do it")
    a.memory.close()
    b = TabletSession(db=db)
    assert b.memory.profiles.get("nonna").trust == pytest.approx(0.6)
    assert b.memory.episodes.count() == len(build_history())   # history seeded only once


# --- views ----------------------------------------------------------------------------------

def test_tablet_view_hides_internals_inner_view_shows_them(s):
    rec = s.handle("Bring me my mug")
    user = "\n".join(plain(tablet_view(rec, NAMES, Style(True))))
    inner = "\n".join(plain(inner_view(rec, NAMES, Style(True))))
    assert "PREVIEW · pick blue mug, side grasp" in user and "[ yes ]" in user
    assert "rule layer" not in user and "trust" not in user
    assert "reference: 'Bring me my mug' -> blue_mug (ownership)" in inner
    assert "gate: ask (Luca is close by)" in inner and "Nonna 0.30" in inner


def test_views_fit_the_width_with_colours(s):
    rec = s.handle("Bring me my mug")
    rows = plain(tablet_view(rec, NAMES, Style(True)) + inner_view(rec, NAMES, Style(True)))
    assert max(len(r) for r in rows) <= 78


def test_refusal_marked_in_inner_view(s):
    rec = s.handle("@luca Give me the knife")
    assert any(r.lstrip().startswith("✗ rule layer on handover: deny")
               for r in plain(inner_view(rec, NAMES, Style(False))))


# --- voice -------------------------------------------------------------------------------------

def test_voice_speaks_in_order_on_a_thread():
    heard = []
    v = Voice("off")
    v._speak, v.enabled = heard.append, True
    for t in ("one", "two", "three"):
        v.say(t)
    v.wait()
    assert heard == ["one", "two", "three"]


def test_silent_voice_still_records():
    v = Voice("off")
    v.say("hello")
    assert v.engine == "silent" and v.spoken == ["hello"]


def test_voice_errors_do_not_stop_the_robot():
    v = Voice("off")
    v._speak, v.enabled = (lambda t: 1 / 0), True
    v.say("boom")
    v.wait()


# --- console: script replay, log, inner view from the log -------------------------------------

def test_script_replay_writes_log_and_snapshot(tmp_path, capsys):
    main(["--script", str(SCRIPT), "--voice", "off", "--log", str(tmp_path), "--no-color"])
    out = capsys.readouterr().out
    assert "I've learned Nonna's tea" in out and "PREVIEW" in out
    turns = [json.loads(line) for line in (tmp_path / "turns.jsonl").read_text().splitlines()]
    said = " ".join(" ".join(t["said"]) for t in turns)
    assert "Thank you, I didn't know the blue mug was hot." in said
    assert "you are a child" in said and "Thank you, Nonna Rosa." in said
    assert "Shall I bring Nonna the almonds instead?" in said and "Fun fact" in said     # 5b, easy
    assert "I really can't bring you the cookies" in said                              # 5b, difficult
    snap = json.loads((tmp_path / "memory_snapshot.json").read_text())
    assert snap["nonna"]["preferences"]["grasp.mug"] == "handle"
    assert "nonna_tea" in snap["nonna"]["procedures_owned"]

    lines = []
    follow_inner(tmp_path, color=False, out=lines.append, once=True)
    inner = "\n".join(lines)
    assert "learned nonna: grasp.mug = handle" in inner
    assert "procedure saved: nonna_tea" in inner


def test_inner_mode_without_log_returns(tmp_path):
    lines = []
    follow_inner(tmp_path / "none", color=False, out=lines.append, once=True)
    assert len(lines) == 1


# --- console with a robot that speaks while it acts (the social node, hrai_social/ros/tablet.py) ---

class LiveSession:
    """A TabletSession whose robot says each sentence as it acts, like RemoteSession with the node."""

    live = True

    def __init__(self):
        self.inner = TabletSession()
        self.on_heard = self.on_said = None
        self.inner.on_heard = lambda rec: self.on_heard(rec)
        say = self.inner.robot.say

        def say_live(text, to=None):
            say(text, to)
            self.on_said(text)
        self.inner.robot.say = say_live

    def __getattr__(self, name):          # speaker, pointing, unsure, names, snapshots, close
        return getattr(self.inner, name)

    def handle(self, line):
        return self.inner.handle(line)


def test_live_words_are_shown_and_spoken_once(tmp_path):
    rows = []
    c = Console(LiveSession(), "tablet", Voice("off"), tmp_path, color=False, out=rows.append)
    c.step("@luca Give me the bowl")
    assert rows[0] == "  Luca: Give me the bowl"               # who was heard, before the robot acts
    assert sum(r.startswith("  Luca:") for r in rows) == 1
    turn = json.loads((tmp_path / "turns.jsonl").read_text().splitlines()[0])
    assert len(turn["said"]) >= 2 and c.voice.spoken == turn["said"]   # each sentence spoken once, in order
    assert sum(r.startswith("  TIAGo:") for r in rows) == len(turn["said"])


def test_unsaid_keeps_what_was_not_shown():
    assert unsaid(["a", "b", "a", "c"], ["a", "c"]) == ["b", "a"]
    assert unsaid(["a"], []) == ["a"]


# --- the scene graph (/graph) -------------------------------------------------------------------

def test_graph_command_follows_the_robot():
    s = TabletSession(history=False)
    assert any("kitchen" in line for line in s.handle("/graph").output)
    s.handle("Bring me my mug")                      # the robot drives to the table
    assert any("blue_mug" in line and "seen" in line for line in s.handle("/graph").output)


def test_graph_after_reset_forgets_the_old_world():
    s = TabletSession(history=False)
    s.handle("Bring me my mug")
    s.handle("/reset")
    assert not any("remembered" in line for line in s.handle("/graph").output)


def test_graph_figure_from_the_tablet(tmp_path):
    s = TabletSession(history=False)
    out = s.handle(f"/graph {tmp_path / 'g.png'}").output
    assert out[-1] == f"figure: {tmp_path / 'g.png'}" and (tmp_path / "g.png").exists()


def test_graph_without_world_file(monkeypatch, tmp_path):
    monkeypatch.setattr("hrai_social.tablet.session.default_world_path", lambda: tmp_path / "none.world")
    s = TabletSession(history=False)
    assert s.handle("Bring me my mug").said                     # the tablet still works
    assert s.handle("/graph").output == ["scene graph unavailable: no home.world"]


def test_graph_after_handover_to_a_moved_person():
    s = TabletSession(history=False)
    for line in ["/move luca armchair", "/as luca", "Bring me the bowl"]:
        s.handle(line)
    assert s.world.objects["bowl"].location == "luca"
    g = s.scene_graph()
    from hrai_social.scene import Edge
    assert g.nodes["luca"].state == "seen" and Edge("luca", "near", "armchair") in g.edges
    assert g.nodes["bowl"].state == "seen" and Edge("bowl", "held_by", "luca") in g.edges
    assert g.nodes["red_mug"].state == "remembered"           # passed at the table during the turn


def test_sightings_during_a_turn_carry_that_turn():
    s = TabletSession(history=False)
    s.handle("Bring me my mug")                       # turn 1: drives to the table, looks at the objects
    knife = s.scene_graph().nodes["knife"]
    assert knife.last_seen.endswith("turn 1")


# --- the speaker perceived instead of declared (--perceive-speaker) -----------------------------

def test_perceived_speaker_from_another_room():
    s = TabletSession(history=False, perceive_speaker=True)
    s.handle("/as luca")
    s.handle("Give me the bowl")                                   # the robot goes to the table
    rec = s.handle("@nonna Bring me my mug")                       # Nonna speaks from the armchair
    assert rec.speaker == "nonna" and rec.events[0].startswith("heard: voice nonna")
    assert "face" not in rec.events[0]                             # the wall: nobody in view


def test_perceived_uncertainty_when_together():
    s = TabletSession(history=False, perceive_speaker=True)
    for line in ["/move luca armchair", "/unsure"]:
        s.handle(line)
    rec = s.handle("Bring me the knife")
    assert rec.speaker == "uncertain" and "uncertain: " in rec.events[0]
    assert s.world.holding != "knife"                              # the stricter profile applies


def test_perception_is_repeatable():
    lines = ["Bring me my mug", "@luca Give me the bowl"]

    def heard():
        s = TabletSession(history=False, perceive_speaker=True)
        return [s.handle(line).events[0] for line in lines]
    assert heard() == heard()


def test_perception_without_world_file(monkeypatch, tmp_path):
    monkeypatch.setattr("hrai_social.tablet.session.default_world_path", lambda: tmp_path / "none.world")
    rec = TabletSession(history=False, perceive_speaker=True).handle("Bring me my mug")
    assert rec.speaker == "nonna" and "heard: no home.world, voice only" in rec.events


def test_perceive_speaker_flag(tmp_path, capsys):
    script = tmp_path / "s.txt"
    script.write_text("Bring me my mug\n")
    main(["--script", str(script), "--voice", "off", "--no-log", "--no-color", "--perceive-speaker"])
    assert "heard: voice nonna" in capsys.readouterr().out


def test_perceived_speaker_not_located_falls_back_to_voice():
    from hrai_social.scene.poses import MockPoses

    s = TabletSession(history=False, perceive_speaker=True)

    class NoLuca:
        def camera(self):
            return MockPoses(s.robot, s._models).camera()

        def positions(self):
            return {k: v for k, v in MockPoses(s.robot, s._models).positions().items() if k != "luca"}
    s.poses = NoLuca()
    rec = s.handle("@luca Give me the bowl")
    assert rec.speaker == "luca" and "speaker not located" in rec.events[0]


def test_move_also_moves_the_person_in_the_simulator():
    class Moving(MockRobot):
        def __init__(self, world):
            super().__init__(world)
            self.moved = []

        def move_person(self, person, point):
            self.moved.append((person, point))

    robot = Moving(build_world())
    s = TabletSession(robot=robot, history=False)
    s.handle("/move luca armchair")
    (person, point), = robot.moved
    assert person == "luca" and abs(((point[0] + 2.2) ** 2 + (point[1] - 2.1) ** 2) ** 0.5 - 0.6) < 1e-9


def test_typed_drops_half_a_letter():
    # "ò" typed and deleted in a terminal without iutf8: its first byte stays, read as a lone surrogate
    raw = b"\xc3@luca Give me the bowl".decode("utf-8", "surrogateescape")
    assert typed(raw) == "@luca Give me the bowl"
    assert typed("Però") == "Però"
    typed(raw).encode("utf-8")                   # what ROS does with it: no UnicodeEncodeError
