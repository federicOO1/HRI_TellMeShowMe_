"""The two views of a turn.

- tablet view: what a person would see on the robot's torso tablet: what the robot says,
  the preview card with its buttons, the question with its options. No internals.
- inner view: what the robot thought, for the report (§6.2) and for whoever evaluates it:
  speaker estimate, reference resolution, rule layer, gate, trust, what it learned, world.
"""
from __future__ import annotations

import textwrap

from hrai_social.tablet.session import TurnRecord

WIDTH = 78


class Style:
    def __init__(self, color: bool):
        self.color = color

    def _c(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def robot(self, t): return self._c("1;36", t)        # noqa: E704
    def person(self, t): return self._c("1;33", t)       # noqa: E704
    def dim(self, t): return self._c("2", t)             # noqa: E704
    def card(self, t): return self._c("1;35", t)         # noqa: E704
    def good(self, t): return self._c("32", t)           # noqa: E704
    def bad(self, t): return self._c("31", t)            # noqa: E704
    def head(self, t): return self._c("1", t)            # noqa: E704


def _wrap(text: str, label: str, paint=None, width: int = WIDTH) -> list[str]:
    """Wrap after a plain-text label, then colour only the label (ANSI codes have no width)."""
    rows = textwrap.wrap(text, width=width, initial_indent=label,
                         subsequent_indent=" " * len(label)) or [label]
    if paint is not None:
        rows[0] = paint(label) + rows[0][len(label):]
    return rows


def speaker_label(rec: TurnRecord, names: dict[str, str]) -> str:
    if rec.speaker == "uncertain":
        return "someone"
    return names.get(rec.speaker, rec.speaker or "?")


def said_rows(text: str, s: Style) -> list[str]:
    """One sentence of the robot."""
    return _wrap(text, "  TIAGo: ", s.robot)


def tablet_view(rec: TurnRecord, names: dict[str, str], s: Style, echo: bool = True,
                said: list[str] | None = None) -> list[str]:
    """`echo`: repeat who said what; `said`: the robot's sentences to show (all of them by default). A
    remote tablet has already shown both while the robot was acting."""
    if rec.kind == "command":
        return [s.dim(f"  {line}") for line in rec.output]
    lines = []
    gesture = f"  (points at the {rec.pointing.replace('_', ' ')})" if rec.pointing else ""
    if echo:
        lines += _wrap(f"{rec.utterance}{gesture}", f"  {speaker_label(rec, names)}: ", s.person)
    for text in rec.said if said is None else said:
        lines += said_rows(text, s)
    if rec.preview:
        p = rec.preview
        grasp = f", {p['grasp']} grasp" if p.get("grasp") else ""
        box = f" PREVIEW · {p['action']} {p['object'].replace('_', ' ')}{grasp} "
        lines.append(s.card(f"  ┌{box:─<{WIDTH - 4}}┐"))
        for row in textwrap.wrap(p["description"], WIDTH - 6):
            lines.append(s.card("  │ ") + f"{row:<{WIDTH - 5}}" + s.card("│"))
        lines.append(s.card(f"  └{'':─<{WIDTH - 4}}┘"))
    if rec.options:
        lines.append("  " + "  ".join(s.card(f"[ {o} ]") for o in rec.options))
    return lines


def inner_view(rec: TurnRecord, names: dict[str, str], s: Style) -> list[str]:
    if rec.kind == "command":
        return []
    lines = [s.head(f"  ── inner state · {rec.clock} · {speaker_label(rec, names)}: "
                    f"\"{_short(rec.utterance)}\" ──")]
    for e in rec.events:
        bad = "deny" in e or "refused" in e
        lines += _wrap(e, f"   {'✗' if bad else '·'} ", s.bad if bad else s.good)
    trust = "  ".join(f"{names.get(u, u)} {t:.2f}" for u, t in rec.trust.items())
    lines.append(s.dim(f"     trust: {trust}"))
    w = rec.world
    lines.append(s.dim(f"     robot at the {w.get('robot_at')}, holding {w.get('holding') or 'nothing'}; "
                       f"state: {rec.state}"))
    if "coaching" in w:
        c = w["coaching"]
        lines.append(s.dim(f"     coaching {c['routine']} by {names.get(c['author'], c['author'])}: "
                           f"{c['steps']} steps recorded"))
    return lines


def _short(text: str | None, n: int = 40) -> str:
    text = text or ""
    return text if len(text) <= n else text[: n - 1] + "…"
