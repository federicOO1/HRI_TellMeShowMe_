"""The LLM fallback parser (reasoning/llm.py): schema, recording, and how the dialogue uses it.
No Ollama needed: answers come from a stub or from the committed recording."""
import json

import pytest

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory
from hrai_social.reasoning import DialogueManager, State
from hrai_social.reasoning import llm
from hrai_social.reasoning.intents import IntentKind
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import LUCA, NONNA, build_alternatives, build_norms, build_users, build_world
from hrai_social.tablet.session import TabletSession

NOTHING = {"object": "none", "color": "none", "my": False, "that": False, "for_person": "none",
           "routine": "none"}


def answer(kind, **fields):
    return {"kind": kind, **NOTHING, **fields}


class StubParser(llm.LLMParser):
    """Answers from a dict instead of Ollama; counts the questions."""

    def __init__(self, answers: dict, tmp_path):
        super().__init__("live", recording=llm.Recording(tmp_path / "rec.json"))
        self.answers, self.asked = answers, []

    def _ask(self, utterance, ctx):
        self.asked.append(utterance)
        if utterance not in self.answers:
            raise OSError("connection refused")
        return self.answers[utterance], 500.0


@pytest.fixture
def ctx():
    users = build_users()
    return llm.context({u: p.name for u, p in users.items()}, build_world(), [])


def dialogue(parser):
    memory = Memory.open(seed_users=build_users().values())
    robot = MockRobot(build_world(), seed=0)
    dm = DialogueManager(robot, memory, RuleLayer(memory.profiles.users, build_norms()),
                         alternatives=build_alternatives(), llm=parser)
    return memory, robot, dm


# --- schema and answers -----------------------------------------------------------------------

def test_context_lists_what_the_house_has(ctx):
    assert set(ctx.people) == {NONNA, LUCA}
    assert "cookies" in ctx.objects["jar"] and "almonds" in ctx.objects["bowl"]
    assert ctx.colors == ("blue", "red") and ctx.routines == {}


def test_schema_allows_only_known_names(ctx):
    props = llm.schema(ctx)["properties"]
    assert props["object"]["enum"][-1] == "none" and "jar" in props["object"]["enum"]
    assert set(props["for_person"]["enum"]) == {NONNA, LUCA, "none"}
    assert "teach" not in props["kind"]["enum"] and "identify" not in props["kind"]["enum"]


def test_answer_becomes_an_intent(ctx):
    it = llm.to_intent(answer("bring", object="mug", color="blue", my=True, for_person=LUCA), "x", ctx)
    assert it.kind is IntentKind.BRING and it.recipient == LUCA
    assert (it.obj.category, it.obj.color, it.obj.possessive) == ("mug", "blue", True)
    assert llm.to_intent(answer("bring"), "x", ctx).obj is None
    assert llm.to_intent(answer("stop"), "x", ctx).kind is IntentKind.STOP


@pytest.mark.parametrize("bad", [
    answer("bring", object="sofa"), answer("fly"), answer("bring", for_person="mamma"),
    answer("bring", my="yes"), {"kind": "bring"}, ["bring"],
])
def test_answers_outside_the_schema_are_rejected(bad, ctx):
    assert llm.to_intent(bad, "x", ctx) is None


def test_routine_needs_a_known_routine(ctx):
    assert llm.to_intent(answer("run_routine"), "x", ctx).kind is IntentKind.UNKNOWN


def test_key_changes_with_the_prompt(ctx):
    other = llm.Context(ctx.people, ctx.objects, ctx.colors, {"nonna_tea": []})
    assert ctx.key() != other.key()
    assert llm.Recording.key("m", ctx, "Bring  ME the cookies") == llm.Recording.key("m", ctx, "bring me the cookies")


# --- recording and modes ----------------------------------------------------------------------

def test_live_records_and_then_replays(tmp_path, ctx):
    p = StubParser({"gimme a biscuit": answer("bring", object="jar")}, tmp_path)
    first = p.parse("gimme a biscuit", ctx)
    assert first.source == "ollama" and first.intent.obj.category == "jar"
    again = llm.LLMParser("replay", recording=llm.Recording(tmp_path / "rec.json")).parse("Gimme a biscuit", ctx)
    assert again.source == "recording" and again.intent.obj.category == "jar" and again.ms == 500
    assert json.loads((tmp_path / "rec.json").read_text())   # one answer per line, still JSON


def test_replay_never_asks_and_errors_do_not_crash(tmp_path, ctx):
    replay = llm.LLMParser("replay", recording=llm.Recording(tmp_path / "none.json"))
    assert replay.parse("anything", ctx).source == "not recorded"
    down = StubParser({}, tmp_path)
    parsed = down.parse("anything", ctx)
    assert parsed.source == "error" and parsed.intent is None and "refused" in parsed.error


def test_make_reads_the_mode(monkeypatch):
    monkeypatch.delenv("HRAI_LLM", raising=False)
    assert llm.make() is None and llm.make("off") is None
    assert llm.make("replay").mode == "replay"
    monkeypatch.setenv("HRAI_LLM", "live")
    assert llm.make().mode == "live"
    with pytest.raises(ValueError):
        llm.make("sometimes")


# --- in the dialogue --------------------------------------------------------------------------

def test_templates_first_llm_only_for_what_they_miss(tmp_path):
    p = StubParser({"could you grab me the cookies?": answer("bring", object="jar")}, tmp_path)
    memory, robot, dm = dialogue(p)
    dm.hear("Bring me the bowl", LUCA)
    assert p.asked == []
    reply = dm.hear("could you grab me the cookies?", LUCA)
    assert p.asked == ["could you grab me the cookies?"]
    assert any(e.startswith("llm parser (ollama") for e in reply.events)


def test_an_llm_request_is_always_previewed(tmp_path):
    p = StubParser({"could you grab me the cookies?": answer("bring", object="jar")}, tmp_path)
    memory, robot, dm = dialogue(p)
    reply = dm.hear("could you grab me the cookies?", LUCA)
    assert "understood by the LLM: preview before acting" in reply.events
    assert reply.state is State.WAIT_CONSENT
    dm.hear("no", LUCA)
    reply = dm.hear("Bring me the cookies", LUCA)              # the same, from the templates:
    assert reply.state is State.IDLE                           # Luca's trust is high, no preview
    assert robot.world.obj("cookie_jar").location == LUCA


def test_an_llm_change_of_autonomy_is_asked_first(tmp_path):
    said = "I want to approve everything you do"
    p = StubParser({said: answer("more_autonomy")}, tmp_path)          # the LLM's real mistake
    memory, robot, dm = dialogue(p)
    before = memory.profiles.get(NONNA).trust
    reply = dm.hear(said, NONNA)
    assert reply.said == ["Do you mean I should ask you less often?"] and reply.state is State.YES_NO
    reply = dm.hear("no", NONNA)
    assert reply.said == ["All right, nothing changes."]
    assert memory.profiles.get(NONNA).trust == before
    dm.hear(said, NONNA)
    dm.hear("yes", NONNA)
    assert memory.profiles.get(NONNA).trust > before


def test_llm_unknown_keeps_the_templates_reading(tmp_path):
    p = StubParser({"che tempo fa?": answer("unknown")}, tmp_path)
    memory, robot, dm = dialogue(p)
    reply = dm.hear("che tempo fa?", NONNA)
    assert reply.said[0].startswith("Sorry, I didn't understand")


def test_an_answer_to_which_one_is_not_sent(tmp_path):
    p = StubParser({}, tmp_path)
    memory, robot, dm = dialogue(p)
    reply = dm.hear("Bring me a mug", LUCA)
    assert reply.state is State.CLARIFY
    dm.hear("the red one", LUCA)
    assert p.asked == []


def test_saying_a_name_does_not_change_the_speaker():
    memory, robot, dm = dialogue(None)
    reply = dm.hear("I'm Nonna", LUCA)
    assert reply.said == ["You sound like Luca to me."]
    assert dm.hear("It's me, Luca", LUCA).said == ["Hello, Luca!"]


def test_the_tablet_replays_the_committed_recording():
    session = TabletSession(llm=llm.LLMParser("replay"))
    rec = session.handle("could you grab me the cookies?")
    assert any(e.startswith("llm parser (recording") for e in rec.events)
    assert any("almonds" in s for s in rec.said)         # understood, refused, negotiated
