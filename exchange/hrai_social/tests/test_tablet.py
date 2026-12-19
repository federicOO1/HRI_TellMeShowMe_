import http.client
import json
import re
import socket
import threading
from pathlib import Path

import pytest

from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_history, build_world
from hrai_social.tablet import Style, TabletSession, Voice, inner_view, tablet_view, voice
from hrai_social.tablet.__main__ import Console, follow_inner, main, unsaid
from hrai_social.tablet.voice_host import make_server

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


@pytest.fixture
def serve():
    """Starts voice hosts on free ports (each speaking with the given function); stops them after the test."""
    servers = []

    def start(speak):
        server = make_server(speak, "test-voice", port=0, log=lambda s: None)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"
    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def voice_host(serve):
    """A voice host that writes down what it is asked to say."""
    heard = []
    return serve(heard.append), heard


def test_voice_host_speaks_for_a_tablet_without_sound(monkeypatch, voice_host):
    url, heard = voice_host
    monkeypatch.setenv("HRAI_VOICE_HOST", url)
    v = Voice()
    assert v.engine == f"test-voice on {url}"
    for t in ("Here you are.", "Shall I  go\nahead?"):
        v.say(t)
    v.wait()
    assert heard == ["Here you are.", "Shall I go ahead?"]


def test_without_a_voice_host_the_tablet_says_why_it_is_silent(monkeypatch):
    monkeypatch.setattr(voice.shutil, "which", lambda name: None)
    monkeypatch.setattr(voice.sys, "platform", "linux")
    monkeypatch.delenv("HRAI_VOICE_HOST", raising=False)
    assert voice.detect_engine()[0] == "silent (no voice engine here, and $HRAI_VOICE_HOST is not set)"
    monkeypatch.setenv("HRAI_VOICE_HOST", "http://127.0.0.1:9")   # nothing listens there
    assert voice.detect_engine()[0] == "silent (no voice host answers at http://127.0.0.1:9)"
    # The voice host itself never forwards to another one.
    assert voice.detect_engine(use_host=False)[0] == "silent"


def test_something_that_is_not_a_voice_host_is_not_taken_for_one():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def banner():
        conn, _ = listener.accept()
        conn.sendall(b"SSH-2.0-OpenSSH_9.6\r\n")
        conn.close()
    threading.Thread(target=banner, daemon=True).start()
    try:
        assert voice.host_engine(f"http://127.0.0.1:{listener.getsockname()[1]}") is None
    finally:
        listener.close()


def test_a_sentence_the_voice_host_cannot_say_is_reported_by_voice(monkeypatch, serve):
    def broken(text):
        raise OSError("no sound device")
    monkeypatch.setenv("HRAI_VOICE_HOST", serve(broken))
    v = Voice()
    v.say("Here you are.")
    v.wait()
    assert v.error == "RuntimeError: voice host: OSError: no sound device"
    rows = []
    c = Console(TabletSession(), "tablet", v, None, color=False, out=rows.append)
    c.step("/voice on")
    assert any("the last sentence failed: RuntimeError: voice host: OSError: no sound device" in r for r in rows)


def test_voice_host_refuses_web_pages_and_bad_lengths(voice_host):
    url, heard = voice_host
    port = int(url.rsplit(":", 1)[1])

    def post(headers, body=b"Hello."):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.putrequest("POST", "/say")
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders(body)
        status = conn.getresponse().status
        conn.close()
        return status
    assert post({"Origin": "https://example.com", "Content-Length": "6"}) == 403
    assert post({"Content-Length": "-1"}) == 400
    assert post({"Content-Length": "abc"}) == 400
    assert post({"Content-Length": "6"}) == 200
    assert heard == ["Hello."]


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
