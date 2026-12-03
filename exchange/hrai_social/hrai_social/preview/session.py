"""Preview and consent: the task state machine for one manipulation request.

    request(action)  -> rule layer -> plan -> gate -> NARRATE: execute
                                                   -> ASK:     preview, WAIT_CONSENT
    respond(reply)   -> STOP               -> stop, interruption        (from anyone)
                        approve            -> execute, approval
                        reject + constraint/fact -> learn, re-plan, preview again
                        reject             -> cancel and ask what to do instead
                        unclear            -> ask again

Every request ends in an episode in memory; every consent event updates trust.
The manager drives the robot only through RobotAPI, so it runs on the mock or in Gazebo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from hrai_social.knowledge import Decision, RuleLayer, Verdict, declare_property, preferred_grasp
from hrai_social.memory import Memory, TrustEvent
from hrai_social.models import (
    Action,
    ActionType,
    GraspType,
    Interaction,
    Outcome,
    Plan,
    User,
)
from hrai_social.perception import SignalKind, interpret
from hrai_social.preview import narration
from hrai_social.preview.gating import GateDecision, GateMode, GatingPolicy, decide
from hrai_social.robot_api import PlanningError, RobotAPI


class Phase(str, Enum):
    WAIT_CONSENT = "wait_consent"
    DONE = "done"
    REFUSED = "refused"
    CANCELLED = "cancelled"
    FAILED = "failed"
    ASK_HELP = "ask_help"
    IDLE = "idle"


@dataclass
class Turn:
    """What happened in one step, for the tablet, the logs and the tests."""
    phase: Phase
    said: list[str] = field(default_factory=list)
    plan: Plan | None = None
    gate: GateDecision | None = None
    verdict: Verdict | None = None
    trust: float | None = None
    learned: list[str] = field(default_factory=list)


@dataclass
class _Pending:
    action: Action
    user: User
    utterance: str
    plan: Plan
    gate: GateDecision
    verdict: Verdict
    replans: int = 0
    replies: list[str] = field(default_factory=list)


class PreviewManager:
    def __init__(self, robot: RobotAPI, memory: Memory, rules: RuleLayer,
                 policy: GatingPolicy = GatingPolicy.ADAPTIVE, max_replans: int = 2):
        self.robot = robot
        self.memory = memory
        self.rules = rules
        self.policy = policy
        self.max_replans = max_replans
        self.pending: _Pending | None = None

    @property
    def world(self):
        return self.robot.world

    # --- entry points -------------------------------------------------------------

    def request(self, action: Action, utterance: str = "", requester: User | None = None) -> Turn:
        if self.pending is not None:
            raise RuntimeError("a preview is already waiting for consent")
        user = requester or self.memory.profiles.get(action.requested_by)
        turn = Turn(Phase.IDLE)
        verdict = self.rules.check(action, self.world, requester)
        turn.verdict = verdict
        if user is None or verdict.decision is Decision.DENY:
            self._say(turn, narration.refusal(verdict, user), to=action.requested_by)
            self._log(action, utterance, Outcome.REFUSED, ",".join(verdict.norms))
            turn.phase = Phase.REFUSED
            return turn

        self._go_to_object(action, turn)
        grasp = preferred_grasp(self.world.obj(action.obj), user) if action.type is ActionType.PICK else None
        try:
            plan = self._plan(action, grasp)
        except PlanningError as err:
            return self._fail(turn, action, utterance, f"I can't plan that: {err}.", Phase.ASK_HELP)

        gate = decide(action, user, self.world, verdict, self.policy)
        turn.plan, turn.gate = plan, gate
        self.robot.look_at(action.obj)
        text = narration.narrate(plan, user, gate, self._used_preference(action, user, plan))
        if gate.mode is GateMode.NARRATE:
            self._say(turn, text, to=user.user_id)
            return self._execute(turn, action, user, utterance, plan, replies=[])

        self.robot.display_preview(plan)
        self._say(turn, text, to=user.user_id)
        self.pending = _Pending(action, user, utterance, plan, gate, verdict)
        turn.phase = Phase.WAIT_CONSENT
        return turn

    def respond(self, utterance: str, speaker: str) -> Turn:
        p = self.pending
        if p is None:
            return Turn(Phase.IDLE)
        turn = Turn(Phase.WAIT_CONSENT, plan=p.plan, gate=p.gate, verdict=p.verdict)
        signal = interpret(utterance)

        if signal.kind is SignalKind.STOP:  # anyone may stop the robot
            self.pending = None
            turn.trust = self._trust(p.user, TrustEvent.INTERRUPTION, f"{speaker}: {utterance}")
            self._say(turn, narration.STOPPED)
            self._log(p.action, p.utterance, Outcome.CANCELLED, f"stopped by {speaker}", p.user)
            turn.phase = Phase.CANCELLED
            return turn

        if speaker != p.user.user_id and not p.user.user_id.startswith("uncertain:"):
            self._say(turn, f"I'm waiting for {p.user.name}'s answer.", to=speaker)
            return turn
        p.replies.append(utterance)

        obj = self.world.obj(p.action.obj)
        for fact in sorted(signal.facts):
            turn.learned.append(f"{obj.name}: {declare_property(obj, fact)}")
            self._say(turn, narration.acknowledge_fact(obj.label, fact), to=speaker)

        wants_change = signal.grasp is not None and signal.grasp != p.plan.grasp
        if signal.kind is SignalKind.APPROVE and not wants_change:
            self.pending = None
            turn.trust = self._trust(p.user, TrustEvent.APPROVAL, utterance)
            self._say(turn, narration.OK_GOING, to=speaker)
            return self._execute(turn, p.action, p.user, p.utterance, p.plan, p.replies)

        if signal.kind is SignalKind.NONE and not wants_change and not signal.facts:
            self._say(turn, narration.ASK_AGAIN, to=speaker)
            return turn

        # A plain "no" means the proposal was wrong; a constraint or a fact ("it's hot, by the
        # handle", "yes, but from above") adds context the robot could not have.
        event = TrustEvent.CORRECTION if (signal.grasp is not None or signal.facts) else TrustEvent.REJECTION
        turn.trust = self._trust(p.user, event, utterance)
        new_grasp = self._new_grasp(p, signal.grasp)
        if new_grasp is None:
            self.pending = None
            self._say(turn, narration.CANCELLED, to=speaker)
            self._log(p.action, p.utterance, Outcome.CANCELLED, " | ".join(p.replies), p.user)
            turn.phase = Phase.CANCELLED
            return turn
        if signal.grasp is not None and self.memory.profiles.get(p.user.user_id) is not None:
            key = f"grasp.{obj.category}"
            self.memory.profiles.learn_preference(p.user.user_id, key, signal.grasp.value)
            turn.learned.append(f"{p.user.user_id}: {key} = {signal.grasp.value}")

        p.replans += 1
        if p.replans > self.max_replans:
            self.pending = None
            return self._fail(turn, p.action, p.utterance,
                              "I can't find a way you are happy with. Could you help me?",
                              Phase.ASK_HELP, p.user, p.replies)
        try:
            p.plan = self._plan(p.action, new_grasp)
        except PlanningError as err:
            self.pending = None
            return self._fail(turn, p.action, p.utterance, f"I can't do it that way: {err}.",
                              Phase.ASK_HELP, p.user, p.replies)
        p.gate = GateDecision(GateMode.ASK, p.gate.reasons, p.gate.risks)  # always re-confirm
        turn.plan, turn.gate = p.plan, p.gate
        self.robot.display_preview(p.plan)
        self._say(turn, narration.replan_intro(p.plan) + " Shall I go ahead?", to=speaker)
        return turn

    # --- helpers -----------------------------------------------------------------------

    def _plan(self, action: Action, grasp: GraspType | None) -> Plan:
        if action.type is ActionType.PICK:
            return self.robot.plan_pick(action.obj, grasp)
        if action.type is ActionType.PLACE:
            return self.robot.plan_place(action.obj, action.target)
        raise PlanningError(f"no preview for {action.type.value}")

    def _new_grasp(self, p: _Pending, asked: GraspType | None) -> GraspType | None:
        if p.action.type is not ActionType.PICK:
            return None
        obj = self.world.obj(p.action.obj)
        candidate = asked or preferred_grasp(obj, p.user)  # facts may change the preference
        if candidate == p.plan.grasp:
            return None
        return candidate

    def _used_preference(self, action: Action, user: User, plan: Plan) -> bool:
        if action.type is not ActionType.PICK:
            return False
        obj = self.world.obj(action.obj)
        return plan.grasp is not None and preferred_grasp(obj, None) != plan.grasp

    def _go_to_object(self, action: Action, turn: Turn) -> None:
        if action.obj is None or action.obj not in self.world.objects:
            return
        if self.world.holding == action.obj and action.target is not None:
            target = self.world.place_of(action.target)
        else:
            target = self.world.place_of(action.obj)
        if target in self.world.places and target != self.world.robot_place:
            self._say(turn, f"I'm going to the {target.replace('_', ' ')}.")
            self.robot.navigate_to(target)

    def _execute(self, turn: Turn, action: Action, user: User, utterance: str, plan: Plan,
                 replies: list[str]) -> Turn:
        result = self.robot.execute(plan)
        if not result.success:
            return self._fail(turn, action, utterance,
                              f"I couldn't {plan.kind.value} the {plan.obj.replace('_', ' ')}.",
                              Phase.FAILED, user, replies)
        self._log(action, utterance, Outcome.SUCCESS, " | ".join(replies) or None, user)
        turn.phase = Phase.DONE
        return turn

    def _fail(self, turn: Turn, action: Action, utterance: str, text: str, phase: Phase,
              user: User | None = None, replies: list[str] | None = None) -> Turn:
        self._say(turn, text, to=action.requested_by)
        self._log(action, utterance, Outcome.FAILURE, " | ".join(replies or []) or None, user)
        turn.phase = phase
        return turn

    def _trust(self, user: User, event: TrustEvent, note: str) -> float | None:
        if self.memory.profiles.get(user.user_id) is None:  # uncertain speaker: no update
            return None
        return self.memory.profiles.record(user.user_id, event, note)

    def _say(self, turn: Turn, text: str, to: str | None = None) -> None:
        turn.said.append(text)
        self.robot.say(text, to=to)

    def _log(self, action: Action, utterance: str, outcome: Outcome, feedback: str | None,
             user: User | None = None) -> None:
        user_id = user.user_id if user is not None else action.requested_by
        self.memory.episodes.add(Interaction(user_id, utterance, action=action, outcome=outcome,
                                             feedback=feedback))
