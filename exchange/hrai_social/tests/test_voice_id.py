"""Who is speaking, from the voice (perception/voice_id.py): the decision on fixed scores, the tablet's
/voiceid and --speaker-id with a fake model, then the real model on the demo's clips where sherpa-onnx,
the model and voices/ are there (scripts/make_voices.py)."""
import os
from pathlib import Path

import pytest

from hrai_social.perception.speech import Heard
from hrai_social.perception.voice_id import (format_scores, open_set_scores, parse_scores, verdict,
                                             voice_estimate)
from hrai_social.tablet.__main__ import Console
from hrai_social.tablet.session import TabletSession
from hrai_social.tablet.voice import Voice

HOME = ["nonna", "luca"]


# --- the decision ------------------------------------------------------------------------------

def test_open_set_scores_leave_room_for_someone_else():
    s = open_set_scores({"nonna": 0.6, "luca": 0.1})
    assert s["nonna"] > 0.9 and s["luca"] < 0.01 and sum(s.values()) < 1
    stranger = open_set_scores({"nonna": 0.0, "luca": 0.02})
    assert max(stranger.values()) < 0.1
    # a short "Yes" matches less well, and is still clear
    assert open_set_scores({"nonna": 0.5, "luca": 0.06})["nonna"] > 0.85


def test_a_clear_voice_is_accepted():
    e = voice_estimate({"nonna": 0.87, "luca": 0.04}, HOME)
    assert e.identified and e.user_id == "nonna" and e.plausible == ("nonna",)
    assert verdict(e) == "accepted: nonna"


def test_a_weak_voice_cannot_rule_anyone_out():
    # from another room: Nonna's match is weak, Luca's weaker; the model has confused them there
    e = voice_estimate({"nonna": 0.38, "luca": 0.03}, HOME)
    assert not e.identified and set(e.plausible) == {"nonna", "luca"}
    assert e.plausible[0] == "nonna" and verdict(e) == "too weak to tell: anyone at home"
    # two close scores are not enough either (margin)
    assert not voice_estimate({"nonna": 0.5, "luca": 0.4}, HOME).identified


def test_a_short_answer_is_from_the_person_asked_if_the_voice_leans_to_them():
    weak = {"luca": 0.57, "nonna": 0.08}                  # Luca's "yes", 0.7 s
    e = voice_estimate(weak, HOME, asked="luca")
    assert e.user_id == "luca" and verdict(e) == "weak, but luca was asked: taken as theirs"
    assert not voice_estimate(weak, HOME, asked="nonna").identified    # never against the voice
    assert not voice_estimate(weak, HOME).identified                   # nobody asked: doubt
    assert voice_estimate({"nonna": 0.04, "luca": 0.05}, HOME, asked="luca").plausible == ()


def test_a_voice_that_matches_no_one_is_a_stranger():
    e = voice_estimate({"nonna": 0.04, "luca": 0.05}, HOME)
    assert not e.identified and e.plausible == () and verdict(e) == "no one I know"


def test_scores_go_through_a_line_of_text():
    scores = {"nonna": 0.874, "luca": 0.041}
    assert format_scores(scores) == "nonna=0.87 luca=0.04"
    assert parse_scores(format_scores(scores).split()) == {"nonna": 0.87, "luca": 0.04}
    for bad in (["nonna"], ["nonna=x"], ["=0.3"], ["nonna=1.5"]):
        with pytest.raises(ValueError):
            parse_scores(bad)


# --- the tablet's session ------------------------------------------------------------------------

@pytest.fixture
def s():
    return TabletSession()


def test_the_voice_decides_not_as(s):
    s.handle("/as luca")
    out = s.handle("/voiceid nonna=0.91 luca=0.02").output
    assert out == ["next line: voice match Nonna 0.91, Luca 0.02"]
    rec = s.handle("Bring me my mug")
    assert rec.speaker == "nonna" and rec.preview["object"] == "blue_mug"
    assert rec.events[0] == "voice match: Nonna 0.91, Luca 0.02 (accepted: nonna)"
    assert s.voice is None and s.speaker == "luca"          # one line only; /as stays for typing


def test_from_another_room_the_child_rules_apply_until_nonna_says_who_she_is(s):
    s.handle("/as nonna")
    s.handle("/voiceid nonna=0.38 luca=0.03")
    rec = s.handle("Give me the knife")
    assert rec.speaker == "uncertain" and "too weak to tell" in rec.events[0]
    assert any("plausible nonna, luca" in e for e in rec.events)
    assert s.world.obj("knife").location == "kitchen_table"
    s.handle("/voiceid nonna=0.29 luca=0.04")
    rec = s.handle("It's me, Nonna")
    assert "speaker confirmed: nonna" in rec.events


def test_a_weak_yes_answers_the_question_of_the_one_asked(s):
    s.handle("/voiceid luca=0.99 nonna=0.00")
    assert s.handle("Give me the knife").said[-1] == "Shall I ask Nonna?"
    s.handle("/voiceid luca=0.57 nonna=0.08")
    rec = s.handle("yes")
    assert rec.speaker == "luca" and "taken as theirs" in rec.events[0]
    assert "I've told Nonna Rosa." in rec.said


def test_a_weak_yes_in_someone_elses_voice_does_not_answer(s):
    s.handle("/voiceid luca=0.99 nonna=0.00")
    s.handle("Give me the knife")
    s.handle("/voiceid nonna=0.57 luca=0.08")
    rec = s.handle("yes")
    assert rec.speaker == "uncertain" and "I've told Nonna Rosa." not in rec.said


def test_a_stranger_gets_nothing(s):
    s.handle("/voiceid nonna=0.04 luca=0.05")
    rec = s.handle("Bring me the pills")
    assert rec.speaker == "uncertain" and "no one I know" in rec.events[0]
    assert s.world.holding is None and rec.state != "wait_consent"


def test_the_voice_wins_over_unsure(s):
    s.handle("/unsure")
    s.handle("/voiceid nonna=0.9 luca=0.01")
    assert s.handle("Bring me my mug").speaker == "nonna" and s.unsure is None


def test_bad_voiceid(s):
    assert s.handle("/voiceid nonna").output[0].startswith("use /voiceid")
    assert s.handle("/voiceid marco=0.5").output == ["unknown person 'marco'"]
    assert s.voice is None


# --- the console: the scores of what it heard go before the line ----------------------------------

class FakeEars:
    last_audio = [0.0] * 1600

    def __init__(self, text):
        self.heard = Heard(text, -0.2, 0.01, 1.2, 800)

    def listen(self, source=None):
        return self.heard


class FakeVoiceID:
    def __init__(self, scores):
        self.scores_, self.calls = scores, 0

    def scores(self, audio):
        self.calls += 1
        return self.scores_


def test_console_sends_the_voice_before_the_line():
    rows = []
    ids = FakeVoiceID({"nonna": 0.88, "luca": 0.03})
    console = Console(TabletSession(), "both", Voice("off"), None, False, out=rows.append,
                      ears=FakeEars("Bring me my mug"), speaker_id=ids)
    console.listen(who="luca")                     # "@luca": the voice says Nonna
    assert ids.calls == 1
    assert any("Nonna: Bring me my mug" in r for r in rows)
    assert any("voice match: Nonna 0.88" in r for r in rows)


def test_console_without_speaker_id_keeps_at_name():
    rows = []
    console = Console(TabletSession(), "both", Voice("off"), None, False, out=rows.append,
                      ears=FakeEars("Give me the bowl"))
    console.listen(who="luca")
    assert any("Luca: Give me the bowl" in r for r in rows)


# --- the real model on the demo's voices -----------------------------------------------------------

VOICES = Path(__file__).resolve().parents[1] / "voices"


@pytest.fixture(scope="module")
def model():
    pytest.importorskip("sherpa_onnx")
    from hrai_social.perception import voice_id
    path = Path(os.environ.get("HRAI_SPEAKER_MODEL",
                               Path.home() / ".local/share/speaker-models" / voice_id.MODEL))
    if not path.exists() or not (VOICES / "enroll").is_dir():
        pytest.skip("no speaker model or no voices/ (scripts/make_voices.py)")
    return voice_id.VoiceID(VOICES / "enroll", model=path)


def test_the_demo_clips_give_the_speaker_the_script_means(model):
    from hrai_social.perception.voice_id import read_wav
    clips = sorted((VOICES / "lines").glob("*.wav")) + sorted((VOICES / "visitor").glob("*.wav"))
    assert clips
    for clip in clips:
        scores = model.scores(read_wav(clip))
        if clip.parent.name == "visitor":
            assert verdict(voice_estimate(scores, HOME)) == "no one I know", clip.name
        elif clip.stem.endswith("_far"):
            e = voice_estimate(scores, HOME)
            assert not e.identified and e.plausible, clip.name
        else:   # nearby: theirs, at least as the answer of the one asked
            who = clip.stem.split("_")[1]
            assert voice_estimate(scores, HOME, asked=who).user_id == who, clip.name
