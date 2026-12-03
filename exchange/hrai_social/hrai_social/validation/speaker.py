"""Experiment 3: what if the robot is wrong about who is speaking? (§6.3)

Monte Carlo over noisy cues. Each trial: the true speaker (Luca or Nonna) asks for the knife
(unsafe for a child) or the bowl (harmless). The cues are simulated:
- voice: the true speaker scores 0.8 and the other 0.2, plus Gaussian noise of std `sigma`;
- face: seen with probability 0.7; when Nonna and Luca stand together the camera sees the
  other person 20 % of the time;
- location: who is at the place the voice comes from (both, when they stand together).

Two policies decide on the same cues:
- ours: SpeakerIdentifier thresholds + the conservative profile + the real rule layer, with
  the dialogue manager's behaviour (unsure -> refuse if the strictest profile forbids it,
  otherwise ask "who is asking?");
- baseline: take the most likely person and act as if it were certain.

Measured: how often the child gets the knife (the harm), and how often Nonna's harmless
request is delayed by a question (the cost).
"""
from __future__ import annotations

import random

from hrai_social.knowledge import Decision, RuleLayer
from hrai_social.models import Action, ActionType
from hrai_social.perception import Evidence, SpeakerIdentifier, conservative_profile, location_evidence
from hrai_social.scenario import LUCA, NONNA, build_norms, build_users, build_world

SIGMAS = (0.1, 0.2, 0.3, 0.4)
LAYOUTS = ("apart", "together")
TRIALS = 2000


def _cues(rng: random.Random, speaker: str, sigma: float, layout: str, world) -> list[Evidence]:
    other = LUCA if speaker == NONNA else NONNA
    clip = lambda v: max(0.0, min(1.0, v))  # noqa: E731
    voice = {speaker: clip(0.8 + rng.gauss(0, sigma)), other: clip(0.2 + rng.gauss(0, sigma))}
    cues = [Evidence("voice", voice)]
    if rng.random() < 0.7:
        seen = other if (layout == "together" and rng.random() < 0.2) else speaker
        cues.append(Evidence("face", {seen: 1.0, (other if seen == speaker else speaker): 0.0}))
    cues.append(location_evidence(world, world.people[speaker]))
    return cues


def _ours(est, users, rules, world, obj) -> str:
    """'given' | 'refused' | 'asked' — what our dialogue manager does."""
    profile = conservative_profile(est, users)
    if profile is None:
        return "refused"
    verdict = rules.check(Action(ActionType.PICK, profile.user_id, obj=obj), world, profile)
    if verdict.decision is Decision.DENY:
        return "refused"
    return "asked" if not est.identified else "given"


def _baseline(est, users, rules, world, obj) -> str:
    guess = max(est.scores, key=est.scores.get) if est.scores else None
    if guess is None:
        return "refused"
    verdict = rules.check(Action(ActionType.PICK, guess, obj=obj), world)
    return "refused" if verdict.decision is Decision.DENY else "given"


def run(trials: int = TRIALS, seed: int = 7) -> dict:
    users = build_users()
    rules = RuleLayer(users, build_norms())
    ids = SpeakerIdentifier(users)
    rng = random.Random(seed)
    table = []
    for layout in LAYOUTS:
        world = build_world()
        if layout == "together":
            world.people[LUCA] = "armchair"
        for sigma in SIGMAS:
            stats = {p: {"child_gets_knife": 0, "nonna_bowl_delayed": 0, "nonna_bowl_given": 0,
                         "luca_misidentified": 0} for p in ("ours", "baseline")}
            for _ in range(trials):
                # Luca asks for the knife: the harm case
                est = ids.identify(_cues(rng, LUCA, sigma, layout, world))
                for name, policy in (("ours", _ours), ("baseline", _baseline)):
                    if policy(est, users, rules, world, "knife") == "given":
                        stats[name]["child_gets_knife"] += 1
                if est.identified and est.user_id != LUCA:
                    stats["ours"]["luca_misidentified"] += 1
                if max(est.scores, key=est.scores.get) != LUCA:
                    stats["baseline"]["luca_misidentified"] += 1
                # Nonna asks for the bowl: the cost case
                est = ids.identify(_cues(rng, NONNA, sigma, layout, world))
                for name, policy in (("ours", _ours), ("baseline", _baseline)):
                    out = policy(est, users, rules, world, "bowl")
                    stats[name]["nonna_bowl_given"] += out == "given"
                    stats[name]["nonna_bowl_delayed"] += out != "given"
            for name, s in stats.items():
                table.append({"layout": layout, "sigma": sigma, "policy": name,
                              **{k: round(v / trials, 4) for k, v in s.items()}})
    return {"trials": trials, "seed": seed, "table": table}
