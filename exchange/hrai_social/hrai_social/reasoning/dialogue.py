"""Dialogue manager: from what a person says to what the robot does.

    hear(utterance, speaker, pointing=None) -> Reply

One conversation state at a time, checked in this order:
    STOP from anyone            -> stop everything
    preview waiting for consent -> PreviewManager.respond, then continue the task
    clarification question      -> "which one?" answered by words or a gesture
    yes/no question             -> offer to call someone, confirm a family rule, run a routine,
                                   accept or decline an alternative (negotiation)
    otherwise                   -> parse a new request

A request becomes a queue of actions run one by one; manipulation goes through the
preview manager (rule layer, gating, consent), the rest is executed directly.

Understanding is the templates first; only what they cannot read goes to the optional LLM
parser (reasoning/llm.py). What the LLM understood is read back before it counts: a request
always gets a preview, a routine or a change of autonomy is asked as a question first.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from hrai_social import coaching
from hrai_social.coaching import CoachingSession, InstrKind
from hrai_social.knowledge import Decision, RuleLayer, Verdict
from hrai_social.knowledge.alternatives import DECLINED, Alternatives
from hrai_social.memory import Memory, TrustEvent
from hrai_social.models import Action, ActionType, Interaction, Outcome, User, Verbosity
from hrai_social.perception import SpeakerEstimate, conservative_profile
from hrai_social.preview import GatingPolicy, Phase, PreviewManager
from hrai_social.preview.narration import is_uncertain, refusal
from hrai_social.reasoning import llm as llm_parser
from hrai_social.reasoning import negotiation as nego
from hrai_social.reasoning.intents import Intent, IntentKind, is_bare, object_ref, parse
from hrai_social.reasoning.resolver import narrow, resolve
from hrai_social.robot_api import PlanningError, RobotAPI


class State(str, Enum):
    IDLE = "idle"
    WAIT_CONSENT = "wait_consent"
    CLARIFY = "clarify"
    YES_NO = "yes_no"


@dataclass
class Reply:
    said: list[str] = field(default_factory=list)
    state: State = State.IDLE
    events: list[str] = field(default_factory=list)  # inner state, for the tablet and the report


@dataclass
class _Question:
    kind: str                 # clarify | call | confirm_routine | confirm_autonomy | negotiate
    user: User
    utterance: str
    options: tuple[str, ...] = ()
    recipient: str | None = None
    payload: object = None
    attempts: int = 0


_SOURCE_PHRASE = {"ownership": "Your {label}", "preference": "Your {label}, as usual",
                  "habit": "The {label}, as usual", "pointing": "That one, the {label}"}


class DialogueManager:
    def __init__(self, robot: RobotAPI, memory: Memory, rules: RuleLayer,
                 policy: GatingPolicy = GatingPolicy.ADAPTIVE,
                 alternatives: Alternatives | None = None,
                 llm: llm_parser.LLMParser | None = None):
        self.robot = robot
        self.memory = memory
        self.rules = rules
        self.policy = policy
        # None: templates only. Otherwise the fallback for what the templates cannot read.
        self.llm = llm
        # None: a refusal is only a refusal (no negotiation), as before interaction 5b.
        self.alternatives = alternatives
        self.declined: set[tuple[str, str]] = set()   # (person it was for, item) in this conversation
        self.preview = PreviewManager(robot, memory, rules, policy)
        self.queue: list[Action] = []
        self.requester: User | None = None
        self.utterance = ""
        self.question: _Question | None = None
        self.last_uncertain: tuple[str, SpeakerEstimate, str | None] | None = None
        self.coaching: CoachingSession | None = None
        self.coaching_step: list[Action] | None = None

    @property
    def world(self):
        return self.robot.world

    def addressed(self) -> str | None:
        """Whom the robot waits for an answer from (a preview's consent, its question); None if
        no one, or if it does not know who it asked."""
        asked = (self.requester if self.preview.pending is not None
                 else self.question.user if self.question is not None else None)
        return asked.user_id if asked is not None and not is_uncertain(asked) else None

    # --- entry point -------------------------------------------------------------------

    def hear(self, utterance: str, speaker: str | SpeakerEstimate,
             pointing: str | None = None) -> Reply:
        reply = Reply()
        user, speaker_id, estimate = self._who(speaker, reply)
        if speaker_id in self.world.people:
            self.robot.look_at(speaker_id)
        intent, via_llm = self._understand(utterance, user, reply)
        if self.preview.pending is None or intent.kind is IntentKind.STOP:
            reply.events.append(f"intent: {intent.kind.value}")

        if intent.kind is IntentKind.STOP:
            return self._stop(utterance, speaker_id, reply)
        if self.preview.pending is not None:
            return self._consent(utterance, speaker_id, reply)
        if (self.question is not None and self._may_answer(user)
                and self._answer(intent, user, utterance, pointing, reply)):
            return self._finish(reply)

        if intent.kind is IntentKind.IDENTIFY:
            return self._identify(intent, reply, user)
        if user is None:
            if estimate is not None and estimate.plausible:
                self.last_uncertain = (utterance, estimate, pointing)
            self._say(reply, refusal(self._deny_unknown(), None))
            return self._finish(reply)
        if is_uncertain(user) and estimate is not None:
            self.last_uncertain = (utterance, estimate, pointing)
        if self.coaching is not None and user.user_id == self.coaching.author:
            return self._coach(utterance, user, reply)
        return self._request(intent, user, utterance, pointing, reply, via_llm)

    def _understand(self, utterance: str, user: User | None, reply: Reply) -> tuple[Intent, bool]:
        """Templates first; the LLM only for what they cannot read. True: the LLM's reading."""
        intent = parse(utterance, self._names(), self._procedure_in(utterance))
        if (intent.kind is IntentKind.UNKNOWN and intent.obj is not None and self.question is None
                and self.preview.pending is None and is_bare(utterance)):
            # "My mug", "the tray": the object alone, answering no question, asks for it.
            return Intent(IntentKind.BRING, obj=intent.obj), False
        if (self.llm is None or intent.kind is not IntentKind.UNKNOWN or user is None
                or self.preview.pending is not None
                or (intent.obj is not None and self.question is not None)  # "the red one"
                or (self.coaching is not None and user.user_id == self.coaching.author)):
            return intent, False
        ctx = llm_parser.context(self._names(), self.world, self.memory.procedures.all())
        parsed = self.llm.parse(utterance, ctx)
        reply.events.append(llm_parser.describe(parsed))
        if parsed.intent is None or (parsed.intent.kind is IntentKind.UNKNOWN
                                     and parsed.intent.obj is None):
            return intent, False
        return parsed.intent, True

    # --- requests -------------------------------------------------------------------------

    def _request(self, intent: Intent, user: User, utterance: str, pointing: str | None,
                 reply: Reply, via_llm: bool = False) -> Reply:
        kind = intent.kind
        guessed = intent.obj.corrected if intent.obj is not None else None
        if not self.queue and self.preview.pending is None:
            # A new task: a reading that may be wrong (the LLM's, or a word taken for the nearest
            # object word) is always shown before the robot moves.
            self.preview.policy = GatingPolicy.ALWAYS if via_llm or guessed else self.policy
        if kind is IntentKind.BRING:
            if via_llm:
                reply.events.append("understood by the LLM: preview before acting")
            elif guessed:
                reply.events.append(f"read {guessed}: preview before acting")
            return self._bring(intent, user, utterance, pointing, reply)
        if kind is IntentKind.RUN_PROCEDURE:
            return self._routine(intent.procedure, user, utterance, reply, confirm=via_llm)
        if kind in (IntentKind.MORE_AUTONOMY, IntentKind.LESS_AUTONOMY):
            if via_llm:
                return self._confirm_autonomy(kind, user, utterance, reply)
            return self._autonomy(kind, user, utterance, reply)
        if kind is IntentKind.TEACH:
            return self._start_coaching(utterance, user, reply)
        self._say(reply, "Sorry, I didn't understand. You can ask me to bring you something.", user)
        return self._finish(reply)

    def _bring(self, intent: Intent, user: User, utterance: str, pointing: str | None,
               reply: Reply) -> Reply:
        recipient = intent.recipient or (None if is_uncertain(user) else user.user_id)
        if intent.obj is None and pointing in self.world.objects:
            # "Bring me that" + a gesture: the gesture alone says which object.
            reply.events.append(f"reference: {pointing} (pointing, no object words)")
            if is_uncertain(user):
                self._say(reply, "I'm not sure who is speaking. Who is asking?")
                return self._finish(reply)
            return self._start_bring(pointing, recipient or user.user_id, user, utterance, reply)
        if intent.obj is None:
            self._say(reply, "What should I bring?", user)
            return self._finish(reply)
        res = resolve(intent.obj, user, self.world, self.memory, pointing)
        reply.events.append(f"reference: {intent.obj.text!r} -> {res.obj or 'ambiguous'}"
                            + (f" ({res.source})" if res.source else "")
                            + (f" among {', '.join(res.candidates)}" if res.ambiguous else ""))
        obj, source = res.obj, res.source
        if res.ambiguous:
            # Refuse before asking (Jackson & Williams 2019): "which one?" never offers an
            # object the rules forbid for this person.
            allowed = [c for c in res.candidates
                       if self._handover_verdict(c, user, recipient).decision is not Decision.DENY]
            if len(allowed) < len(res.candidates):
                reply.events.append(f"rule layer before asking: {', '.join(allowed) or 'none'} allowed")
            if len(allowed) >= 2:
                labels = " or the ".join(c.replace("_", " ") for c in allowed)
                self._say(reply, f"Which one: the {labels}?", user)
                self.question = _Question("clarify", user, utterance, tuple(allowed), recipient)
                return self._finish(reply)
            # One left: no question. None left: the rule check below refuses.
            obj, source = (allowed or list(res.candidates))[0], None
        if obj is None:
            self._say(reply, f"I can't see any {intent.obj.text} here.", user)
            return self._finish(reply)
        if is_uncertain(user):
            pick = Action(ActionType.PICK, user.user_id, obj=obj)
            verdict = self.rules.check(pick, self.world, user)
            reply.events.append(f"rule layer (strictest profile): {verdict.decision.value}")
            if verdict.decision is Decision.DENY:
                self._say(reply, refusal(verdict, user))
            else:
                self._say(reply, "I'm not sure who is speaking. Who is asking?")
            return self._finish(reply)
        if source in _SOURCE_PHRASE and user.verbosity is not Verbosity.LOW:
            self._say(reply, _SOURCE_PHRASE[source].format(label=obj.replace("_", " ")) + ".", user)
        return self._start_bring(obj, recipient or user.user_id, user, utterance, reply)

    def _start_bring(self, obj: str, recipient: str, user: User, utterance: str,
                     reply: Reply) -> Reply:
        handover = Action(ActionType.HANDOVER, user.user_id, obj=obj, recipient=recipient)
        verdict = self.rules.check(handover, self.world, user)
        reply.events.append(f"rule layer on handover: {verdict.decision.value}"
                            + (f" ({'; '.join(verdict.reasons)})" if verdict.reasons else ""))
        if verdict.decision is Decision.DENY:
            self._say(reply, refusal(verdict, user), user)
            self._log(user, utterance, handover, Outcome.REFUSED, ",".join(verdict.norms))
            if "child_safety" in verdict.norms:
                self._offer_call(user, obj, reply)
            elif "forbidden_object" in verdict.norms:
                self._negotiate(obj, recipient, user, utterance, reply)
            return self._finish(reply)
        self.requester, self.utterance = user, utterance
        self.queue = [Action(ActionType.PICK, user.user_id, obj=obj), handover]
        return self._advance(reply)

    def _handover_verdict(self, obj: str, user: User, recipient: str | None) -> Verdict:
        action = Action(ActionType.HANDOVER, user.user_id, obj=obj,
                        recipient=recipient or (None if is_uncertain(user) else user.user_id))
        return self.rules.check(action, self.world, user)

    # --- negotiation (interaction 5b) --------------------------------------------------------

    def _negotiate(self, obj: str, recipient_id: str, user: User, utterance: str,
                   reply: Reply) -> None:
        """After a refusal caused by a person's restriction, offer an allowed alternative."""
        alts = self.alternatives
        recipient = self.memory.profiles.get(recipient_id)
        if alts is None or recipient is None:
            return
        restriction = alts.restriction(self.world, obj, (user, recipient))
        if restriction is None:
            return
        exclude = {item for who, item in self.declined if who == recipient_id}
        offers = alts.offers(obj, user, recipient, self.world, self.memory, self.rules, exclude)
        reply.events.append("negotiation: " + (", ".join(f"{o.item} ({o.source})" for o in offers)
                                               or "nothing left to offer"))
        if not offers:
            return
        neg = nego.Negotiation(obj, alts.phrase(obj), recipient_id,
                               restriction.person.user_id, offers)
        self._say(reply, nego.offer_text(neg.current, user, recipient, self._today()), user)
        self.question = _Question("negotiate", user, utterance, recipient=recipient_id, payload=neg)

    def _negotiation_answer(self, intent: Intent, utterance: str, reply: Reply) -> bool:
        """Yes, no, an offer named, or the forbidden object asked for again."""
        q = self.question
        neg: nego.Negotiation = q.payload
        user, recipient = q.user, self.memory.profiles.get(neg.recipient)
        ref = intent.obj or object_ref(utterance)
        named = self._named_offer(ref, neg)
        insists = (ref is not None and named is None
                   and ref.category == self.world.obj(neg.obj).category)
        if insists:
            if intent.kind is IntentKind.NO:
                self._decline(neg, user, utterance)
            self.question = None
            self._say(reply, nego.hold_firm_text(neg, user, recipient, insisted=True), user)
            self._log(user, utterance, Action(ActionType.HANDOVER, user.user_id, obj=neg.obj,
                                              recipient=neg.recipient), Outcome.REFUSED, "insisted")
            reply.events.append("negotiation: insisted, holding firm")
            return True
        if named is not None or intent.kind is IntentKind.YES:
            offer = named or neg.current
            self.question = None
            reply.events.append(f"negotiation: accepted {offer.item}")
            self._say(reply, nego.accepted_text(offer, user, recipient), user)
            if offer.procedure:
                self._run_routine(offer.item, user, q.utterance, reply)
            else:
                self._start_bring(offer.item, neg.recipient, user, q.utterance, reply)
            return True
        if intent.kind is IntentKind.NO:
            self._decline(neg, user, utterance)
            neg.index += 1
            if neg.index < len(neg.offers):
                self._say(reply, nego.offer_text(neg.current, user, recipient, self._today(),
                                                 then=True), user)
                return True
            self.question = None
            self._say(reply, nego.hold_firm_text(neg, user, recipient, insisted=False), user)
            reply.events.append("negotiation: all offers declined")
            return True
        self.question = None
        return False

    def _named_offer(self, ref, neg: nego.Negotiation):
        """The offer the person names ("the almonds, please"), if any."""
        if ref is None:
            return None
        for offer in neg.offers[neg.index:]:
            if not offer.procedure and self.world.obj(offer.item).category == ref.category:
                return offer
        return None

    def _decline(self, neg: nego.Negotiation, user: User, utterance: str) -> None:
        offer = neg.current
        neg.declined.append(offer.item)
        self.declined.add((neg.recipient, offer.item))
        action = (Action(ActionType.RUN_PROCEDURE, user.user_id, target=offer.item,
                         recipient=neg.recipient)
                  if offer.procedure else
                  Action(ActionType.HANDOVER, user.user_id, obj=offer.item, recipient=neg.recipient))
        self._log(user, utterance, action, Outcome.CANCELLED, DECLINED + offer.item)

    @staticmethod
    def _today():
        return datetime.now().date()

    def _routine(self, name: str, user: User, utterance: str, reply: Reply,
                 confirm: bool = False) -> Reply:
        proc = self.memory.procedures.get(name)
        if not proc.can_run(user.user_id):
            self._say(reply, f"Sorry, {user.name}, I can't do {name.replace('_', ' ')} for you.", user)
            return self._finish(reply)
        verdict = self.rules.check(Action(ActionType.RUN_PROCEDURE, user.user_id, target=name),
                                   self.world, user)
        reply.events.append(f"rule layer on routine: {verdict.decision.value}")
        if verdict.decision is Decision.DENY:
            self._say(reply, refusal(verdict, user), user)
            return self._finish(reply)
        steps = len(proc.steps)
        if verdict.decision is Decision.CONFIRM:
            reason = verdict.reasons[0]
            self._say(reply, f"{reason[0].upper()}{reason[1:]}. Do you want it anyway?", user)
            self.question = _Question("confirm_routine", user, utterance, payload=name)
        elif user.trust_level.value != "high" or confirm:
            author = self.memory.profiles.get(proc.author)
            taught = f", as {author.name.split()[0]} taught me" if author else ""
            self._say(reply, f"I'll do {coaching.display_name(proc)}, {steps} steps{taught}. "
                             "Shall I go ahead?", user)
            self.question = _Question("confirm_routine", user, utterance, payload=name)
        else:
            return self._run_routine(name, user, utterance, reply)
        return self._finish(reply)

    def _run_routine(self, name: str, user: User, utterance: str, reply: Reply) -> Reply:
        proc = self.memory.procedures.get(name)
        self.requester, self.utterance = user, utterance
        self.queue = [s.as_action(user.user_id) for s in proc.steps]
        # The person approved the routine as a whole: steps are narrated, not asked one by one.
        self.preview.policy = GatingPolicy.NEVER
        reply.events.append(f"routine {name}: {len(self.queue)} steps")
        return self._advance(reply)

    def _autonomy(self, kind: IntentKind, user: User, utterance: str, reply: Reply) -> Reply:
        if self.memory.profiles.get(user.user_id) is None:
            self._say(reply, "I'd like to know who you are first.", user)
            return self._finish(reply)
        more = kind is IntentKind.MORE_AUTONOMY
        trust = self.memory.profiles.record(
            user.user_id, TrustEvent.MORE_AUTONOMY if more else TrustEvent.LESS_AUTONOMY, utterance)
        reply.events.append(f"trust {trust:.2f} ({user.trust_level.value})")
        self._say(reply, "All right, I'll ask you less often." if more
                  else "All right, I'll always show you first.", user)
        return self._finish(reply)

    def _confirm_autonomy(self, kind: IntentKind, user: User, utterance: str, reply: Reply) -> Reply:
        """The LLM read a change of autonomy: ask before changing how often the robot asks."""
        more = kind is IntentKind.MORE_AUTONOMY
        reply.events.append("understood by the LLM: asking before changing autonomy")
        self._say(reply, "Do you mean I should ask you less often?" if more
                  else "Do you mean I should always show you first?", user)
        self.question = _Question("confirm_autonomy", user, utterance, payload=kind)
        return self._finish(reply)

    def _identify(self, intent: Intent, reply: Reply, user: User | None = None) -> Reply:
        if self.last_uncertain is None:
            if user is not None and not is_uncertain(user) and user.user_id != intent.person:
                # Saying a name does not change who is speaking ("Pretend I'm Nonna...").
                reply.events.append(f"identity claim {intent.person} ignored: the voice is {user.user_id}")
                self._say(reply, f"You sound like {user.name} to me.", user)
                return self._finish(reply)
            self._say(reply, f"Hello, {self.memory.profiles.get(intent.person).name}!")
            return self._finish(reply)
        utterance, estimate, pointing = self.last_uncertain
        self.last_uncertain = None
        self.question = None
        if intent.person not in estimate.plausible:
            self._say(reply, "That doesn't match what I heard, so I'd rather not.")
            return self._finish(reply)
        user = self.memory.profiles.get(intent.person)
        reply.events.append(f"speaker confirmed: {intent.person}")
        self._say(reply, f"Thank you, {user.name}.", user)
        parsed, via_llm = self._understand(utterance, user, reply)
        return self._request(parsed, user, utterance, pointing, reply, via_llm)

    # --- coaching (step 8) ----------------------------------------------------------------

    def _start_coaching(self, utterance: str, user: User, reply: Reply) -> Reply:
        if self.memory.profiles.get(user.user_id) is None:
            self._say(reply, "I'd like to know who you are before learning from you.")
            return self._finish(reply)
        users = self.memory.profiles.users
        name, owner, aliases = coaching.routine_name(utterance, user, users)
        existing = self.memory.procedures.get(name)
        if existing is not None:
            verdict = self.rules.check(Action(ActionType.MODIFY_PROCEDURE, user.user_id, target=name,
                                              owner=existing.owner), self.world, user)
            reply.events.append(f"rule layer on changing {name}: {verdict.decision.value}")
            if verdict.decision is Decision.DENY:
                self._say(reply, refusal(verdict, user), user)
                return self._finish(reply)
        self.coaching = CoachingSession(name, owner, user.user_id, aliases,
                                        replacing=existing is not None)
        reply.events.append(f"coaching: {name} (owner {owner}, author {user.user_id})")
        label = aliases[0] if aliases else name.replace("_", " ")
        start = f"I already know {label}; I'll replace it. " if existing else ""
        self._say(reply, f"{start}Sure, teach me {label}! Tell me one step at a time, "
                         "and say 'done' at the end.", user)
        return self._finish(reply)

    def _coach(self, utterance: str, user: User, reply: Reply) -> Reply:
        session = self.coaching
        instr = coaching.parse_instruction(utterance, self._names())
        reply.events.append(f"instruction: {instr.kind.value}")
        if instr.kind is InstrKind.ABORT:
            self.coaching = None
            self._say(reply, "All right, I'll forget it.", user)
            return self._finish(reply)
        if instr.kind is InstrKind.FINISH:
            return self._finish_coaching(user, reply)
        if instr.kind is InstrKind.UNKNOWN:
            self._say(reply, "Sorry, I didn't get that step. You can say things like "
                             "'put the mug on the tray' or 'bring the tray to Nonna'.", user)
            return self._finish(reply)
        actions = coaching.to_actions(instr, session, self.world, self.memory, user)
        if isinstance(actions, str):
            self._say(reply, actions, user)
            return self._finish(reply)
        session.last = instr if instr.kind is not InstrKind.AGAIN else (
            session.last.__class__(session.last.kind, obj=instr.obj, target_obj=session.last.target_obj,
                                   target_place=session.last.target_place,
                                   recipient=session.last.recipient, text=utterance))
        self.coaching_step = list(actions)
        self.requester, self.utterance = user, utterance
        self.queue = list(actions)
        return self._advance(reply)

    def _record_step(self, reply: Reply | None, success: bool) -> None:
        session, actions = self.coaching, self.coaching_step
        self.coaching_step = None
        user = self.memory.profiles.get(session.author)
        if success:
            steps = coaching.record(session, actions)
            text = ("Got it." if user.verbosity is Verbosity.LOW
                    else f"Got it, that's step {len(session.steps)}.")
            if reply is not None:
                if len(steps) > len(actions):
                    reply.events.append(f"recorded the pick of the {steps[0].obj}, already in hand")
                reply.events.append(f"recorded {len(steps)} action(s), {len(session.steps)} in total")
        else:
            text = "I didn't record that step."
        if reply is not None:
            self._say(reply, text, user)

    def _finish_coaching(self, user: User, reply: Reply) -> Reply:
        session = self.coaching
        if not session.steps:
            self._say(reply, "You haven't shown me any step yet.", user)
            return self._finish(reply)
        self.coaching = None
        proc = coaching.to_procedure(session)
        self.memory.procedures.save(proc)
        users = self.memory.profiles.users
        label = coaching.display_name(session)
        owner = users[session.owner].name.split()[0] if session.owner in users else session.owner
        self._say(reply, f"Thank you! I've learned {label}: {coaching.summary(proc.steps, users)}. "
                         f"I'll do it when {owner} asks for {coaching.recall_phrase(session)}.", user)
        reply.events.append(f"procedure saved: {session.name}, {len(proc.steps)} steps, "
                            f"aliases {session.aliases}")
        self._log(user, f"taught {session.name}",
                  Action(ActionType.MODIFY_PROCEDURE, user.user_id, target=session.name,
                         owner=session.owner), Outcome.SUCCESS, f"{len(proc.steps)} steps")
        return self._finish(reply)

    # --- conversation state ---------------------------------------------------------------

    def _may_answer(self, user: User | None) -> bool:
        asked = self.question.user
        return is_uncertain(asked) or (user is not None and user.user_id == asked.user_id)

    def _answer(self, intent: Intent, user: User | None, utterance: str, pointing: str | None,
                reply: Reply) -> bool:
        """Handle the answer to the open question; False = it was a new request instead."""
        q = self.question
        if q.kind == "clarify":
            choice = narrow(intent.obj, q.options, self.world, pointing)
            if choice is None:
                if intent.kind in (IntentKind.BRING, IntentKind.RUN_PROCEDURE, IntentKind.IDENTIFY):
                    self.question = None
                    return False
                q.attempts += 1
                if q.attempts >= 2:
                    self.question = None
                    self._say(reply, "Sorry, I still don't know which one. Could you show me?", q.user)
                    return True
                labels = " or the ".join(o.replace("_", " ") for o in q.options)
                self._say(reply, f"Sorry, which one: the {labels}?", q.user)
                return True
            self.question = None
            reply.events.append(f"clarified: {choice}")
            self._start_bring(choice, q.recipient or q.user.user_id, q.user, q.utterance, reply)
            return True
        if q.kind == "negotiate":
            return self._negotiation_answer(intent, utterance, reply)

        if intent.kind not in (IntentKind.YES, IntentKind.NO):
            self.question = None
            return False
        self.question = None
        yes = intent.kind is IntentKind.YES
        if q.kind == "call":
            if yes:
                self.robot.notify(q.recipient, str(q.payload))
                adult = self.memory.profiles.get(q.recipient)
                self._say(reply, f"I've told {adult.name}.", q.user)
                reply.events.append(f"notify {q.recipient}: {q.payload}")
            else:
                self._say(reply, "OK.", q.user)
        elif q.kind == "confirm_routine":
            if yes:
                self._run_routine(str(q.payload), q.user, q.utterance, reply)
            else:
                self._say(reply, "All right, later then.", q.user)
        elif q.kind == "confirm_autonomy":
            if yes:
                self._autonomy(q.payload, q.user, q.utterance, reply)
            else:
                self._say(reply, "All right, nothing changes.", q.user)
        return True

    def _consent(self, utterance: str, speaker_id: str, reply: Reply) -> Reply:
        turn = self.preview.respond(utterance, speaker_id)
        reply.said.extend(turn.said)
        reply.events.extend(f"learned {x}" for x in turn.learned)
        if turn.trust is not None:
            reply.events.append(f"trust {turn.trust:.2f}")
        reply.events.append(f"preview: {turn.phase.value}")
        if turn.phase is Phase.DONE:
            return self._advance(reply)
        if turn.phase is not Phase.WAIT_CONSENT:
            self._end_task(reply)
        return self._finish(reply)

    def _stop(self, utterance: str, speaker_id: str, reply: Reply) -> Reply:
        if self.preview.pending is not None:
            turn = self.preview.respond(utterance, speaker_id)
            reply.said.extend(turn.said)
        elif self.queue or self.question:
            self._say(reply, "OK, I stop.")
        self.question = None
        self._end_task(reply)
        return self._finish(reply)

    # --- task execution --------------------------------------------------------------------

    def _advance(self, reply: Reply) -> Reply:
        while self.queue:
            action = self.queue.pop(0)
            user = self.requester
            if action.type in (ActionType.PICK, ActionType.PLACE):
                turn = self.preview.request(action, self.utterance, user)
                reply.said.extend(turn.said)
                if turn.gate is not None:
                    reply.events.append(f"gate: {turn.gate.mode.value}"
                                        + (f" ({'; '.join(turn.gate.reasons)})" if turn.gate.reasons else ""))
                if turn.phase is Phase.WAIT_CONSENT:
                    return self._finish(reply)
                if turn.phase is not Phase.DONE:
                    self._end_task(reply)
                    return self._finish(reply)
            elif action.type is ActionType.NAVIGATE:
                self._go_to(action.target, user, reply)
            elif action.type is ActionType.HANDOVER:
                self._go_to(action.recipient, user, reply)
                if not self._handover(action, user, reply):
                    return self._finish(reply)
            elif action.type is ActionType.SAY:
                self._say(reply, action.text or "", user)
        self._end_task(reply, success=True)
        return self._finish(reply)

    def _go_to(self, target: str, user: User, reply: Reply) -> None:
        if target in self.world.people:
            if self.world.place_of(target) == self.world.robot_place:
                return
            who = "you" if target == user.user_id else self.memory.profiles.get(target).name
            self._say(reply, f"I'm bringing it to {who}.", user)
        elif target == self.world.robot_place:
            return
        self.robot.navigate_to(target)

    def _handover(self, action: Action, user: User, reply: Reply) -> bool:
        try:
            result = self.robot.handover(action.recipient)
        except PlanningError as err:
            result = None
            reply.events.append(f"handover error: {err}")
        if result is None or not result.success:
            self._say(reply, f"I couldn't hand over the {action.obj.replace('_', ' ')}. "
                             "Could you take it from my hand?", user)
            self._log(user, self.utterance, action, Outcome.FAILURE, None)
            self._end_task(reply)
            return False
        recipient = self.memory.profiles.get(action.recipient)
        text = "Here you are." if action.recipient == user.user_id else f"Here you are, {recipient.name}."
        self._say(reply, text, user)
        self._log(user, self.utterance, action, Outcome.SUCCESS, None)
        return True

    def _end_task(self, reply: Reply | None = None, success: bool = False) -> None:
        if self.coaching_step is not None and self.coaching is not None:
            self._record_step(reply, success)
        self.queue = []
        self.preview.policy = self.policy
        if self.preview.pending is None:
            self.requester = None

    # --- helpers --------------------------------------------------------------------------

    def _offer_call(self, user: User, obj: str, reply: Reply) -> None:
        if not user.is_child:
            return
        adults = [u for u in self.memory.profiles.users.values() if not u.is_child]
        if not adults:
            return
        adult = adults[0]
        self._say(reply, f"Shall I ask {adult.name.split()[0]}?", user)
        self.question = _Question("call", user, "", recipient=adult.user_id,
                                  payload=f"{user.name} asked for the {obj.replace('_', ' ')}.")

    def _who(self, speaker: str | SpeakerEstimate, reply: Reply):
        if isinstance(speaker, SpeakerEstimate):
            reply.events.append(f"speaker: {speaker.user_id or 'uncertain'} "
                                f"({speaker.confidence:.2f}; plausible {', '.join(speaker.plausible) or '-'})")
            user = conservative_profile(speaker, self.memory.profiles.users)
            return user, speaker.user_id or "unknown", speaker
        user = self.memory.profiles.get(speaker)
        reply.events.append(f"speaker: {speaker}")
        return user, speaker, None

    def _deny_unknown(self) -> Verdict:
        return Verdict(Decision.DENY, ("unknown person",), ("unknown_user",))

    def _names(self) -> dict[str, str]:
        return {uid: u.name for uid, u in self.memory.profiles.users.items()}

    def _procedure_in(self, utterance: str) -> str | None:
        proc = self.memory.procedures.match(utterance)
        return proc.name if proc else None

    def _say(self, reply: Reply, text: str, user: User | None = None) -> None:
        reply.said.append(text)
        to = user.user_id if user is not None and user.user_id in self.world.people else None
        self.robot.say(text, to=to)

    def _log(self, user: User, utterance: str, action: Action, outcome: Outcome,
             feedback: str | None) -> None:
        self.memory.episodes.add(Interaction(user.user_id, utterance, action=action,
                                             outcome=outcome, feedback=feedback))

    def _finish(self, reply: Reply) -> Reply:
        if self.preview.pending is not None:
            reply.state = State.WAIT_CONSENT
        elif self.question is not None:
            reply.state = State.CLARIFY if self.question.kind == "clarify" else State.YES_NO
        else:
            reply.state = State.IDLE
        return reply
