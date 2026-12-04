import pytest

from hrai_social.knowledge import Decision
from hrai_social.models import Action, ActionType, GraspType
from hrai_social.perception import (
    Evidence,
    SignalKind,
    SpeakerIdentifier,
    conservative_profile,
    interpret,
    location_evidence,
)


@pytest.fixture
def speaker_id(users):
    return SpeakerIdentifier(users)


def voice(**scores):
    return Evidence("voice", scores)


def face(**scores):
    return Evidence("face", scores)


# --- speaker identification -------------------------------------------------

def test_all_cues_agree_on_luca(speaker_id, world):
    est = speaker_id.identify([
        voice(luca=0.9, nonna=0.1),
        face(luca=1.0, nonna=0.0),
        location_evidence(world, "kitchen_table"),
    ])
    assert est.user_id == "luca"
    assert est.confidence > 0.9


def test_luca_asks_for_knife_is_refused(speaker_id, users, rules, world):
    """The full chain: cues -> 'it is Luca' -> profile says child -> norm denies."""
    est = speaker_id.identify([voice(luca=0.9, nonna=0.1), location_evidence(world, "kitchen_table")])
    requester = conservative_profile(est, users)
    verdict = rules.check(Action(ActionType.PICK, est.user_id, obj="knife"), world, requester)
    assert verdict.decision is Decision.DENY
    assert "child" in verdict.reasons[0]


def test_ambiguous_speaker_gets_most_restrictive_profile(speaker_id, users, rules, world):
    """Nonna and Luca side by side, voice unclear: the robot does not guess."""
    world.people["luca"] = "armchair"
    est = speaker_id.identify([voice(luca=0.5, nonna=0.5), location_evidence(world, "armchair")])
    assert not est.identified
    assert set(est.plausible) == {"luca", "nonna"}
    requester = conservative_profile(est, users)
    assert requester.is_child
    assert requester.forbidden_properties == {"sugary"}
    assert requester.trust == users["nonna"].trust
    knife = rules.check(Action(ActionType.PICK, requester.user_id, obj="knife"), world, requester)
    assert knife.decision is Decision.DENY
    # Even Nonna's own mug needs a confirmation: we are not sure it is Nonna asking.
    mug = rules.check(Action(ActionType.PICK, requester.user_id, obj="blue_mug"), world, requester)
    assert mug.decision is Decision.CONFIRM


def test_single_plausible_but_unconfirmed_loses_ownership(speaker_id, users, rules, world):
    est = speaker_id.identify([voice(nonna=0.6, luca=0.0)])
    assert not est.identified and est.plausible == ("nonna",)
    requester = conservative_profile(est, users)
    verdict = rules.check(Action(ActionType.PICK, requester.user_id, obj="blue_mug"), world, requester)
    assert verdict.decision is Decision.CONFIRM


def test_unknown_voice_is_unknown_person(speaker_id, users, rules, world):
    est = speaker_id.identify([voice(luca=0.05, nonna=0.1), face(luca=0.0, nonna=0.0)])
    assert conservative_profile(est, users) is None
    verdict = rules.check(Action(ActionType.PICK, "visitor", obj="bowl"), world)
    assert verdict.decision is Decision.DENY


def test_no_evidence(speaker_id):
    est = speaker_id.identify([])
    assert not est.identified and est.confidence == 0.0


# --- social signals -----------------------------------------------------------

@pytest.mark.parametrize("utterance, kind, grasp, facts", [
    ("Yes, go ahead", SignalKind.APPROVE, None, set()),
    ("ok", SignalKind.APPROVE, None, set()),
    ("Sure, that's fine", SignalKind.APPROVE, None, set()),
    ("No, it's hot, take it by the handle", SignalKind.REJECT, GraspType.HANDLE, {"hot"}),
    ("It's hot, take it by the handle", SignalKind.REJECT, GraspType.HANDLE, {"hot"}),
    ("No, careful, it's hot, use the handle", SignalKind.REJECT, GraspType.HANDLE, {"hot"}),
    ("Stop!", SignalKind.STOP, None, set()),
    ("Wait", SignalKind.STOP, None, set()),
    ("Yes, but from above", SignalKind.APPROVE, GraspType.TOP, set()),
    ("the weather is nice", SignalKind.NONE, None, set()),
])
def test_interpret(utterance, kind, grasp, facts):
    sig = interpret(utterance)
    assert sig.kind is kind
    assert sig.grasp is grasp
    assert sig.facts == facts
