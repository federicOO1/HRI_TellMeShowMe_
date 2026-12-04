"""Scripted run of the interactions on the mock robot, with the robot's inner state.

    python -m hrai_social.demo                # all scenes
    python -m hrai_social.demo 1 4            # some scenes: 1, 2b, 3, 4, 5, 5b, trust, memory

Every line a person says goes through the whole social layer: speaker identification,
the dialogue manager, reference resolution, the rule layer, the gating, the preview and
consent, the memory and the trust update. Only the robot's body is simulated (MockRobot).
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import time

from hrai_social.knowledge import RuleLayer
from hrai_social.memory import Memory
from hrai_social.models import Action, ActionType
from hrai_social.perception import Evidence, SpeakerEstimate, SpeakerIdentifier, location_evidence
from hrai_social.preview import GateMode, decide
from hrai_social.reasoning import DialogueManager
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import (LUCA, NONNA, build_alternatives, build_history, build_norms,
                                  build_users, build_world)

BAR = "━" * 76


class Demo:
    def __init__(self, out: Callable[[str], None] = print):
        self.out = out
        self.memory = Memory.open(seed_users=build_users().values())
        for ep in build_history():
            self.memory.episodes.add(ep)
        self.rules = RuleLayer(self.memory.profiles.users, build_norms())
        self.new_world()

    def new_world(self) -> None:
        self.robot = MockRobot(build_world(), seed=0)
        self.dialogue = DialogueManager(self.robot, self.memory, self.rules,
                                        alternatives=build_alternatives())
        self.ids = SpeakerIdentifier(self.memory.profiles.users)

    # --- printing -----------------------------------------------------------------------

    def title(self, text: str) -> None:
        self.out(f"\n{BAR}\n{text}\n{BAR}")

    def note(self, text: str) -> None:
        self.out(f"  -- {text} --")

    def hear(self, who: str | SpeakerEstimate, utterance: str, pointing: str | None = None,
             shown_as: str | None = None) -> None:
        name = shown_as or (self.memory.profiles.get(who).name.split()[0]
                            if isinstance(who, str) else "someone")
        gesture = f"   (points at the {pointing.replace('_', ' ')})" if pointing else ""
        self.out(f"  [{name}]  {utterance}{gesture}")
        reply = self.dialogue.hear(utterance, who, pointing)
        for line in reply.said:
            self.out(f"  [TIAGo]  {line}")
        for event in reply.events:
            if not event.startswith(("speaker: nonna", "speaker: luca", "gate: narrate",
                                     "intent: unknown")):
                self.out(f"           · {event}")

    def heard_from(self, voice: dict[str, float], place: str) -> SpeakerEstimate:
        return self.ids.identify([Evidence("voice", voice), location_evidence(self.robot.world, place)])

    # --- scenes -------------------------------------------------------------------------

    def scene_1(self) -> None:
        self.title("Interactions 1 + 2 · memory resolves 'my mug'; preview, correction, consent "
                   "(Nonna, low trust)")
        self.new_world()
        self.hear(NONNA, "Bring me my mug")
        self.hear(NONNA, "No, it's hot, take it by the handle")
        self.hear(NONNA, "Yes, go ahead")
        self.title("Interaction 1, difficult · 'that cup': the robot asks, or the person shows")
        self.hear(LUCA, "Bring me that cup")
        self.hear(LUCA, "The red one")
        self.new_world()
        self.hear(LUCA, "Bring me that cup", pointing="red_mug")

    def scene_2b(self) -> None:
        self.title("Interaction 2, later · the learned preference applies to a cold mug")
        self.new_world()
        self.hear(NONNA, "Pass me the red mug")
        self.hear(NONNA, "Yes, that's fine")

    def scene_3(self) -> None:
        self.title("Interaction 3 · same kind of request, trusting user (Luca, high trust)")
        self.new_world()
        self.hear(LUCA, "Give me the bowl")

    def scene_4(self) -> None:
        self.title("Interaction 4 · Luca teaches Nonna's tea step by step (verbal coaching)")
        self.new_world()
        for line in ("Let me teach you Nonna's tea", "Put the tray on the table",
                     "Put the mug on the tray", "Now the teapot", "Bring the tray to Nonna",
                     "That's it"):
            self.hear(LUCA, line)
        self.title("Interaction 4b · at 11:00 Nonna asks for it: a family rule")
        self.new_world()
        self.robot.world.clock = time(11, 0)
        self.hear(NONNA, "The usual tea, please")
        self.hear(NONNA, "No, thanks")
        self.title("Interaction 4, recall · at 16:30 the robot does what Luca taught")
        self.new_world()
        self.robot.world.clock = time(16, 30)
        self.hear(NONNA, "The usual tea, please")
        self.hear(NONNA, "Yes")
        tray = [o.name for o in self.robot.world.contents_of("tray")]
        self.note(f"the tray is now with {self.robot.world.obj('tray').location}, with {', '.join(tray)}")
        self.note("Luca tries to teach it again")
        self.hear(LUCA, "Let me teach you Nonna's tea")

    def scene_5(self) -> None:
        self.title("Interaction 5 · norms and refusal")
        self.new_world()
        est = self.ids.identify([Evidence("voice", {LUCA: 0.9, NONNA: 0.1}),
                                 Evidence("face", {LUCA: 1.0, NONNA: 0.0}),
                                 location_evidence(self.robot.world, "kitchen_table")])
        self.note(f"speaker identified: {est.user_id}, confidence {est.confidence:.2f}")
        self.hear(est.user_id, "Give me the knife")
        self.hear(LUCA, "Yes")
        self.note("Nonna and Luca side by side at the armchair, the voice is unclear")
        self.robot.world.people[LUCA] = "armchair"
        est = self.heard_from({LUCA: 0.5, NONNA: 0.5}, "armchair")
        self.hear(est, "Give me the knife")
        self.hear(est, "Bring me the bowl")
        self.hear(est, "It's me, Nonna")

    def scene_5b(self) -> None:
        self.title("Interaction 5b, easy · Luca wants to bring Nonna the cookies: an alternative")
        self.new_world()
        self.robot.world.clock = time(16, 30)
        self.hear(LUCA, "Bring the cookies to Nonna")
        self.hear(LUCA, "Yes")
        self.title("Interaction 5b, difficult · Nonna wants the cookies herself and insists")
        self.new_world()
        self.robot.world.clock = time(16, 30)
        self.hear(NONNA, "Could you bring me the cookies?")
        self.hear(NONNA, "No")
        self.hear(NONNA, "No, I want the cookies")
        self.note("later she asks again: the robot does not repeat the offers she turned down")
        self.hear(NONNA, "Bring me the cookies")

    def scene_trust(self) -> None:
        self.title("How trust changes the gate · same two requests at every trust level")
        world = build_world()
        nonna = self.memory.profiles.get(NONNA)
        self.out(f"  {'trust':>6}  {'level':<7} {'bowl (Luca nearby)':<22} {'red mug (nobody near)'}")
        saved = nonna.trust
        for trust in (0.2, 0.5, 0.9):
            nonna.trust = trust
            cells = []
            for obj, luca_at in (("bowl", "kitchen_table"), ("red_mug", "armchair")):
                world.people[LUCA] = luca_at
                g = decide(Action(ActionType.PICK, NONNA, obj=obj), nonna, world)
                cells.append("ask" if g.mode is GateMode.ASK else "narrate")
            self.out(f"  {trust:>6.1f}  {nonna.trust_level.value:<7} {cells[0]:<22} {cells[1]}")
        nonna.trust = saved
        self.out("")
        self.hear(NONNA, "You can just do it, you know.")

    def scene_memory(self) -> None:
        self.title("What the robot now remembers about Nonna (report §6.2)")
        snap = self.memory.snapshot(NONNA, episodes=4)
        self.out(f"  trust {snap['trust']} ({snap['trust_level']}), preferences {snap['preferences']}")
        for r in snap["trust_history"]:
            self.out(f"  trust {r['event']:<14} {r['delta']:+.2f} → {r['trust_after']:.2f}   \"{r['note']}\"")
        for e in snap["recent_episodes"]:
            self.out(f"  episode: \"{e['utterance']}\" → {e['action']} {e['object']}: {e['outcome']}"
                     + (f" ({e['feedback']})" if e["feedback"] else ""))
        usual = self.memory.episodes.usual_object(NONNA, "mug", self.robot.world)
        self.out(f"  her usual mug, from history: {usual}")

    SCENES = {"1": "scene_1", "2b": "scene_2b", "3": "scene_3", "4": "scene_4", "5": "scene_5",
              "5b": "scene_5b", "trust": "scene_trust", "memory": "scene_memory"}

    def run(self, names: list[str] | None = None) -> None:
        for name in names or list(self.SCENES):
            getattr(self, self.SCENES[name])()


def main(argv: list[str] | None = None) -> None:
    Demo().run(argv if argv else None)


if __name__ == "__main__":
    main(sys.argv[1:])
