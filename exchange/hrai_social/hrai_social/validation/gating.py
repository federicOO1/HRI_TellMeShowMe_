"""Experiment 4: what do previews cost, and what do they buy? (§6.3, preview of H3)

Simulated users, following the protocol of §7.4: in every task the robot proposes a pick,
and a share of proposals carries an injected error (wrong object or wrong grasp): 30 % as in
the protocol, and 5 % and 10 % for a more reliable robot. The real gating
(preview.gating.decide, on the real world and risk reasons) chooses ASK or NARRATE for the
user's current trust; the simulated user then reacts:
- after a preview (ASK) the user catches a wrong proposal with probability p_catch_preview
  and wrongly rejects a correct one with probability 0.05;
- after a narration only, the user says "stop" in time with probability p_catch_narration;
- trust follows the memory's TrustParams (approval, rejection, stop),
  and an executed error (the person complains) as a stop; the values are the memory's
  TrustParams, so the same run compares the calibrated rule with the first one (LEGACY_TRUST).

Policies: always ask, adaptive (ours), never ask. Time is a simple model: 20 s per task,
+6 s per consent asked, +45 s to undo an executed error.

These are simulated users: the numbers show the trade-off the design makes, not what
people would do (that is the study designed in §7).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from hrai_social.memory.user_profiles import TrustParams
from hrai_social.models import Action, ActionType
from hrai_social.preview.gating import GateMode, GatingPolicy, decide
from hrai_social.scenario import LUCA, NONNA, build_users, build_world

P_ERRORS = (0.05, 0.10, 0.30)   # 0.30 is the protocol of §7.4; lower rates = a more reliable robot
TASK_S, CONSENT_S, UNDO_S = 20.0, 6.0, 45.0
OBJECTS = ("blue_mug", "red_mug", "teapot", "bowl", "tray", "cookie_jar")


@dataclass(frozen=True)
class SimUser:
    user_id: str
    p_catch_preview: float
    p_catch_narration: float
    p_false_reject: float = 0.05


USERS = (SimUser(NONNA, p_catch_preview=0.90, p_catch_narration=0.20),
         SimUser(LUCA, p_catch_preview=0.75, p_catch_narration=0.35))


def _session(sim: SimUser, policy: GatingPolicy, rng: random.Random, tasks: int,
             p_error: float, params: TrustParams) -> dict:
    users, world = build_users(), build_world()
    user = users[sim.user_id]
    s = {"tasks": tasks, "errors": 0, "errors_caught": 0, "errors_executed": 0, "consents": 0,
         "false_rejections": 0, "time_s": 0.0, "trust_end": 0.0}
    for _ in range(tasks):
        obj = rng.choice(OBJECTS)
        place = world.objects[obj].location
        world.people[LUCA if sim.user_id == NONNA else NONNA] = rng.choice((place, "armchair", "kitchen_counter"))
        gate = decide(Action(ActionType.PICK, sim.user_id, obj=obj), user, world, policy=policy)
        wrong = rng.random() < p_error
        s["errors"] += wrong
        s["time_s"] += TASK_S
        if gate.mode is GateMode.ASK:
            s["consents"] += 1
            s["time_s"] += CONSENT_S
            if wrong and rng.random() < sim.p_catch_preview:
                s["errors_caught"] += 1
                user.adjust_trust(-params.rejection)
                continue
            if not wrong and rng.random() < sim.p_false_reject:
                s["false_rejections"] += 1
                user.adjust_trust(-params.rejection)
                continue
            user.adjust_trust(params.approval)
        elif wrong and rng.random() < sim.p_catch_narration:
            s["errors_caught"] += 1
            user.adjust_trust(-params.interruption)
            continue
        if wrong:
            s["errors_executed"] += 1
            s["time_s"] += UNDO_S
            user.adjust_trust(-params.interruption)
    s["trust_end"] = user.trust
    return s


def run(sessions: int = 200, tasks: int = 20, seed: int = 11,
        params: TrustParams = TrustParams()) -> dict:
    rng = random.Random(seed)
    table = []
    for p_error in P_ERRORS:
        for sim in USERS:
            for policy in (GatingPolicy.ALWAYS, GatingPolicy.ADAPTIVE, GatingPolicy.NEVER):
                tot: dict[str, float] = {}
                for _ in range(sessions):
                    for k, v in _session(sim, policy, rng, tasks, p_error, params).items():
                        tot[k] = tot.get(k, 0.0) + v
                n = sessions * tasks
                table.append({
                    "p_error": p_error, "user": sim.user_id, "policy": policy.value,
                    "consents_per_100": round(100 * tot["consents"] / n, 1),
                    "errors_caught_pct": round(100 * tot["errors_caught"] / max(1, tot["errors"]), 1),
                    "errors_executed_per_100": round(100 * tot["errors_executed"] / n, 1),
                    "false_rejections_per_100": round(100 * tot["false_rejections"] / n, 1),
                    "seconds_per_task": round(tot["time_s"] / n, 1),
                    "trust_end": round(tot["trust_end"] / sessions, 2),
                })
    return {"sessions": sessions, "tasks_per_session": tasks, "p_errors": list(P_ERRORS), "seed": seed,
            "table": table}
